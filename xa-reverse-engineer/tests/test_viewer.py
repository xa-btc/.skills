"""Rendering tests use only authored case data and synthetic credentials."""
from html.parser import HTMLParser
from pathlib import Path
import json
import re
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import viewer
import xa_re as core


class ScriptCounter(HTMLParser):
    def __init__(self):
        super().__init__()
        self.scripts = []
        self.remote_attributes = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "script":
            self.scripts.append(attrs)
        for key in ("src", "href", "action"):
            if attrs.get(key, "").startswith(("http:", "https:", "//")):
                self.remote_attributes.append((tag, key, attrs[key]))


class ViewerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="xa-viewer-test-")
        self.root = Path(self.temp.name)
        source = self.root / "source"
        source.mkdir()
        (source / "sample.txt").write_text("Authored fixture", encoding="utf-8")
        self.case = core.init_case(source, "Inspect authored evidence", self.root / "reviews")
        self.fixture_value = "synthetic-viewer-value-7a9c"
        self.hostile = "</script><script>window.syntheticXss=true</script><img src=https://example.invalid/collect>"
        finding = {"id": "F-authored", "category": "credentials", "title": "Authored restricted title", "summary": "Authored restricted summary", "status": "unresolved", "evidence_ids": [], "artifact_ids": [], "confidence": "unknown", "sensitivity": "restricted", "value": self.fixture_value + self.hostile, "locator": "sample.txt:1"}
        core.write_json(self.case / "index/findings.json", [finding])

    def tearDown(self):
        self.temp.cleanup()

    def test_private_view_preserves_values_as_inert_json(self):
        output = viewer.render_case(self.case)
        html = output.read_text(encoding="utf-8")
        self.assertIn(self.fixture_value, html)
        self.assertNotIn(self.hostile, html)
        self.assertIn("\\u003c/script\\u003e", html)
        data = re.search(r'<script id="case-data"[^>]*>(.*?)</script>', html, re.S).group(1)
        parsed = json.loads(data)
        self.assertEqual(parsed["findings"][0]["value"], self.fixture_value + self.hostile)
        parser = ScriptCounter()
        parser.feed(html)
        self.assertEqual(len(parser.scripts), 2)
        self.assertFalse(parser.remote_attributes)
        self.assertTrue(all("nonce" in attributes for attributes in parser.scripts))
        self.assertIn("connect-src 'none'", html)
        self.assertNotIn("innerHTML", html)
        self.assertNotIn("eval(", html)

    def test_redacted_view_excludes_exact_sensitive_values(self):
        output = viewer.render_case(self.case, redact=True)
        html = output.read_text(encoding="utf-8")
        for content in (self.fixture_value, "Authored restricted title", "Authored restricted summary", "sample.txt:1", "syntheticXss"):
            self.assertNotIn(content, html)
        self.assertIn("Restricted finding", html)
        self.assertEqual(output.name, "viewer-redacted.html")

    def test_template_sentinel_text_is_preserved_in_exact_values(self):
        findings = core.read_json(self.case / "index/findings.json")
        value = "__XA_NONCE__ __XA_DATA__ </script> authored value"
        findings[0]["value"] = value
        core.write_json(self.case / "index/findings.json", findings)
        html = viewer.render_case(self.case).read_text(encoding="utf-8")
        encoded = re.search(r'<script id="case-data"[^>]*>(.*?)</script>', html, re.S).group(1)
        self.assertEqual(json.loads(encoded)["findings"][0]["value"], value)

    def test_raw_evidence_is_never_loaded(self):
        raw = self.case / "restricted/raw/raw.txt"
        raw.write_text("synthetic-raw-only-never-embedded", encoding="utf-8")
        core.write_json(self.case / "index/evidence.json", [{"id": "E-authored", "kind": "capture", "path": "restricted/raw/raw.txt", "label": "Authored capture", "sha256": core.sha256_file(raw), "status": "captured", "artifact_ids": [], "tool": "authored-test", "tool_version": "1", "scope": "fixture only", "created_utc": "2026-10-25T00:00:00Z"}])
        actual = Path.read_text

        def read_text(path, *args, **kwargs):
            if "restricted" in Path(path).parts:
                raise AssertionError("Renderer tried to read raw evidence")
            return actual(path, *args, **kwargs)

        with mock.patch.object(Path, "read_text", read_text):
            output = viewer.render_case(self.case)
        self.assertNotIn("synthetic-raw-only", output.read_text(encoding="utf-8"))

    def test_reference_gaps_and_pending_transaction_refused(self):
        core.write_json(self.case / "index/telemetry.json", [{"id": "T-1", "count": 1, "evidence_id": "E-missing"}])
        with self.assertRaisesRegex(ValueError, "missing evidence"):
            viewer.render_case(self.case)
        core.write_json(self.case / "index/telemetry.json", [])
        core.write_json(self.case / "index/telemetry-import.pending.json", {})
        with self.assertRaises(ValueError):
            viewer.render_case(self.case)

    def test_full_index_is_retained_for_pagination(self):
        findings = core.read_json(self.case / "index/findings.json")
        for number in range(153):
            findings.append({"id": f"F-{number}", "category": "source", "title": f"Authored row {number}", "summary": "Authored summary", "status": "unresolved", "sensitivity": "public", "confidence": "unknown", "evidence_ids": [], "artifact_ids": []})
        core.write_json(self.case / "index/findings.json", findings)
        payload = viewer.build_payload(self.case)
        self.assertEqual(len(payload["findings"]), 154)
        self.assertEqual(payload["findings"][-1]["id"], "F-152")

    def test_inventory_and_reference_tampering_is_rejected(self):
        artifacts = core.read_json(self.case / "index/artifacts.json")
        changed = [dict(artifacts[0], size=999)]
        core.write_json(self.case / "index/artifacts.json", changed)
        with self.assertRaisesRegex(ValueError, "immutable receipt"):
            viewer.build_payload(self.case)
        core.write_json(self.case / "index/artifacts.json", artifacts)
        findings = core.read_json(self.case / "index/findings.json")
        findings[0]["artifact_ids"] = ["A-missing"]
        core.write_json(self.case / "index/findings.json", findings)
        with self.assertRaisesRegex(ValueError, "missing or invalid"):
            viewer.build_payload(self.case)
        findings[0]["artifact_ids"] = []
        core.write_json(self.case / "index/findings.json", findings * 2)
        with self.assertRaisesRegex(ValueError, "duplicate findings IDs"):
            viewer.build_payload(self.case)


if __name__ == "__main__":
    unittest.main()
