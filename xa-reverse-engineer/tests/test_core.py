"""Authored-fixture checks for indexing, isolation, identity and findings."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "xa_re.py"
spec = importlib.util.spec_from_file_location("xa_re", SCRIPT)
core = importlib.util.module_from_spec(spec)
spec.loader.exec_module(core)


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.source = self.base / "input"
        self.source.mkdir()
        (self.source / ".hidden.txt").write_text("authored hidden fixture\n", encoding="utf-8")
        (self.source / "visible.cs").write_text("class Example { }\n", encoding="utf-8")
        self.root = self.base / "reviews"

    def case(self):
        return core.init_case(self.source, "Inspect authored fixture", self.root, "fixture")

    def fixture_finding(self, evidence_id, artifact_id):
        return {"category": "credentials", "title": "Authored credential fixture", "summary": "Synthetic value for output handling tests", "value": "EXAMPLE-ONLY-DO-NOT-USE", "locator": "visible.cs:1", "status": "observed", "evidence_ids": [evidence_id], "artifact_ids": [artifact_id], "confidence": "high", "sensitivity": "restricted"}

    def test_hashes_hidden_files_and_preserves_input(self):
        before = {p.name: p.read_bytes() for p in self.source.iterdir()}
        case = self.case()
        rows = core.read_json(case / "index/artifacts.json")
        self.assertEqual({r["relative_path"] for r in rows}, set(before))
        for row in rows:
            self.assertEqual(row["sha256"], hashlib.sha256(before[row["relative_path"]]).hexdigest())
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.source.iterdir()})
        self.assertTrue(core.validate_case(case, True)["valid"])
        self.assertFalse(core.read_json(case / "index/coverage.json")["analysis"]["complete"])

    def test_unique_cases_and_immutable_inventory(self):
        first, second = self.case(), self.case()
        self.assertNotEqual(first, second)
        rows1, rows2 = [core.read_json(c / "index/artifacts.json") for c in (first, second)]
        self.assertEqual(rows1, rows2)
        with self.assertRaises(core.CaseError):
            core.inventory_case(first)

    def test_changes_additions_and_removals_are_detected(self):
        case = self.case()
        (self.source / "added.txt").write_text("new", encoding="utf-8")
        self.assertEqual(core.validate_case(case, True)["source_status"], "changed_or_unreadable")
        (self.source / "added.txt").unlink()
        (self.source / "visible.cs").write_text("changed", encoding="utf-8")
        self.assertFalse(core.validate_case(case, True)["valid"])
        (self.source / "visible.cs").unlink()
        self.assertFalse(core.validate_case(case, True)["valid"])

    def test_overlap_and_traversal_refused(self):
        with self.assertRaises(core.CaseError):
            core.init_case(self.source, "goal", self.source / "results")
        case = self.case()
        for path in ("../outside", "..\\outside", "/absolute", "C:\\absolute", "file:stream", ""):
            with self.subTest(path=path), self.assertRaises(core.CaseError):
                core.safe_destination(case, path)

    def test_links_are_not_followed_and_output_links_refused(self):
        outside = self.base / "outside"
        outside.mkdir()
        (outside / "private.txt").write_text("unselected", encoding="utf-8")
        link = self.source / "linked"
        def create_link(path):
            try:
                path.symlink_to(outside, target_is_directory=True)
            except OSError:
                if os.name != "nt":
                    self.skipTest("Creating symlinks unavailable on this host")
                quote = lambda value: "'" + str(value).replace("'", "''") + "'"
                command = "New-Item -ItemType Junction -Path " + quote(path) + " -Value " + quote(outside) + " -ErrorAction Stop | Out-Null"
                result = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", command], capture_output=True, text=True)
                if result.returncode:
                    self.skipTest("Creating links or junctions unavailable on this host")
        create_link(link)
        case = self.case()
        coverage = core.read_json(case / "index/coverage.json")
        self.assertEqual(coverage["inventory"]["excluded_entries"], 1)
        self.assertFalse(coverage["inventory"]["complete"])
        self.assertFalse(any("private.txt" in r["relative_path"] for r in core.read_json(case / "index/artifacts.json")))
        target = case / "exports" / "linked"
        create_link(target)
        with self.assertRaises(core.CaseError):
            core.safe_destination(case, "exports/linked/write.txt")

    def test_exclusion_scope_is_recorded(self):
        case = core.init_case(self.source, "goal", self.root, excludes=["*.cs"])
        coverage = core.read_json(case / "index/coverage.json")["inventory"]
        self.assertEqual(coverage["excluded_entries"], 1)
        self.assertEqual(coverage["exclude_patterns"], ["*.cs"])
        self.assertTrue(core.validate_case(case, True)["valid"])

    def test_reader_detects_mid_read_change(self):
        path = self.source / "visible.cs"
        real_open = Path.open

        class ChangingRead:
            def __init__(self, stream):
                self.stream = stream
                self.changed = False

            def __enter__(self):
                return self

            def __exit__(self, *args):
                self.stream.close()

            def fileno(self):
                return self.stream.fileno()

            def read(self, size):
                value = self.stream.read(size)
                if not self.changed:
                    self.changed = True
                    with real_open(path, "ab") as writer:
                        writer.write(b"changed during read")
                return value

        def changed_open(p, *args, **kwargs):
            stream = real_open(p, *args, **kwargs)
            return ChangingRead(stream) if p == path and args and args[0] == "rb" else stream

        with mock.patch.object(Path, "open", changed_open):
            with self.assertRaises(core.CaseError):
                core.sha256_file(path)

    def test_exclusive_lock_and_pending_import(self):
        case = self.case()
        with core.case_lock(case):
            with self.assertRaises(core.CaseError):
                with core.case_lock(case):
                    pass
        self.assertFalse((case / ".case.lock").exists())
        core.write_json(case / "index/telemetry-import.pending.json", {"state": "authored-test"})
        with self.assertRaises(core.CaseError):
            core.summarize(case)
        self.assertFalse(core.validate_case(case)["valid"])

    def test_evidence_is_copied_and_hash_checked(self):
        case = self.case()
        artifact = core.read_json(case / "index/artifacts.json")[0]
        file = self.base / "evidence.txt"
        file.write_text("authored analysis evidence", encoding="utf-8")
        row = core.add_evidence(case, file, "source-static", "fixture", [artifact["id"]], "fixture", "1", "authored single file")
        self.assertTrue(row["path"].startswith("restricted/raw/"))
        self.assertEqual(core.sha256_file(file), row["sha256"])
        self.assertTrue(core.validate_case(case)["valid"])
        (case / row["path"]).write_text("modified", encoding="utf-8")
        self.assertFalse(core.validate_case(case)["valid"])

    def test_unknown_evidence_artifact_is_refused_before_copy(self):
        case = self.case()
        with self.assertRaises(core.CaseError):
            core.add_evidence(case, self.source / "visible.cs", "source", "fixture", ["A-missing"], scope="authored")
        self.assertEqual(list((case / "restricted/raw").iterdir()), [])

    def test_exact_restricted_values_indexed_but_not_printed_by_default(self):
        case = self.case()
        artifact = core.read_json(case / "index/artifacts.json")[0]
        evidence = core.add_evidence(case, self.source / ".hidden.txt", "source-static", "fixture", [artifact["id"]], scope="authored")
        finding = self.fixture_finding(evidence["id"], artifact["id"])
        row = core.add_finding(case, finding)
        self.assertEqual(core.read_json(case / "index/findings.json")[0]["value"], finding["value"])
        self.assertNotIn(finding["value"], (case / "Summary.md").read_text(encoding="utf-8"))
        results = core.search(case, finding["value"])
        self.assertEqual(results["total_matches"], 1)
        self.assertNotIn("value", results["matches"][0])
        full = core.search(case, finding["value"], include_sensitive=True)
        self.assertEqual(full["matches"][0]["value"], finding["value"])
        self.assertTrue(core.validate_case(case)["valid"])
        with self.assertRaises(core.CaseError):
            core.add_finding(case, row)

    def test_finding_input_references_and_types_enforced(self):
        case = self.case()
        row = self.fixture_finding("E-unknown", "A-unknown")
        with self.assertRaises(core.CaseError):
            core.add_finding(case, row)
        row.update(evidence_ids=[], artifact_ids=[])
        with self.assertRaises(core.CaseError):
            core.add_finding(case, row)
        row.update(status="unresolved", value=42)
        with self.assertRaises(core.CaseError):
            core.add_finding(case, row)
        row.update(value="EXAMPLE", sensitivity="public")
        with self.assertRaises(core.CaseError):
            core.add_finding(case, row)

    def test_tampered_inventory_and_finding_classification_fail(self):
        case = self.case()
        artifacts = core.read_json(case / "index/artifacts.json")
        artifacts[0]["sha256"] = "0" * 64
        core.write_json(case / "index/artifacts.json", artifacts)
        self.assertFalse(core.validate_case(case)["valid"])
        core.write_json(case / "index/findings.json", [{"id": "F-synthetic", "category": "general", "status": "bogus", "confidence": "high", "sensitivity": "public", "artifact_ids": [], "evidence_ids": [], "value": 3}])
        result = core.validate_case(case)
        self.assertTrue(any("classification" in message for message in result["errors"]))
        self.assertTrue(any("value/locator" in message for message in result["errors"]))

    def test_strict_json_and_controlled_cli_error(self):
        file = self.base / "bad.json"
        for text in ('{"x":NaN}', '{"x":1,"x":2}'):
            file.write_text(text, encoding="utf-8")
            with self.assertRaises(core.CaseError):
                core.read_json(file)
        result = subprocess.run([sys.executable, "-B", str(SCRIPT), "validate", "--case", str(self.base / "absent")], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertNotIn("Traceback", result.stderr)
        self.assertIn("error", json.loads(result.stderr))

    def test_formats_are_hints_and_not_extension_based(self):
        (self.source / "pretend.dll").write_text("ordinary text", encoding="utf-8")
        (self.source / "elf.data").write_bytes(b"\x7fELF" + bytes(20))
        (self.source / "truncated.exe").write_bytes(b"MZ" + bytes(10))
        rows = {r["relative_path"]: r for r in core.read_json(self.case() / "index/artifacts.json")}
        self.assertEqual(rows["pretend.dll"]["kind"], "text")
        self.assertEqual(rows["elf.data"]["kind"], "elf")
        self.assertEqual(rows["truncated.exe"]["kind"], "mz-unverified")

    def test_status_transitions_preserve_inventory_and_limits(self):
        case = self.case()
        inventory = (case / "index/artifacts.json").read_bytes()
        limitations = core.load_case(case)["limitations"]
        self.assertEqual(core.load_case(case)["status"], "inventory_only")
        core.add_finding(case, {"category": "general", "title": "Open question", "summary": "Authored input requires investigation", "status": "unresolved", "evidence_ids": [], "artifact_ids": [], "confidence": "unknown", "sensitivity": "public"})
        self.assertEqual(core.load_case(case)["status"], "in_progress")
        core.set_status(case, "partial", ["Authored additional limitation"], {"scope": "Two fixture files", "status": "partial", "complete": False, "limitations": ["No runtime analysis"], "counts": {"files_reviewed": 1}})
        record = core.load_case(case)
        self.assertEqual(record["status"], "partial")
        self.assertTrue(set(limitations).issubset(record["limitations"]))
        self.assertIn("Authored additional limitation", record["limitations"])
        self.assertEqual(inventory, (case / "index/artifacts.json").read_bytes())
        self.assertEqual(core.read_json(case / "index/telemetry.json"), [])

    def test_completion_requires_declaration_and_integrity_then_reopens(self):
        case = self.case()
        with self.assertRaises(core.CaseError):
            core.set_status(case, "complete")
        declaration = {"scope": "Authored fixture file inventory only", "status": "complete", "complete": True, "limitations": ["No behavioral claims"], "counts": {"files_reviewed": 2}}
        core.set_status(case, "complete", analysis=declaration)
        self.assertEqual(core.load_case(case)["status"], "complete")
        self.assertEqual(core.load_case(case)["status_declaration"]["source_freshness"], "not_checked")
        evidence = core.add_evidence(case, self.source / "visible.cs", "source-static", "fixture", scope="authored")
        self.assertEqual(core.load_case(case)["status"], "in_progress")
        self.assertFalse(core.read_json(case / "index/coverage.json")["analysis"]["complete"])
        (case / evidence["path"]).write_text("changed", encoding="utf-8")
        with self.assertRaises(core.CaseError):
            core.set_status(case, "complete", analysis=declaration)
        self.assertEqual(core.load_case(case)["status"], "in_progress")

    def test_analysis_types_and_viewer_link(self):
        case = self.case()
        for declaration in [
            {"scope": "fixture", "status": "complete", "complete": False, "limitations": []},
            {"scope": "fixture", "status": "partial", "complete": False, "limitations": [], "counts": {"files": True}},
            {"scope": "fixture", "status": "partial", "complete": False, "limitations": [], "counts": {"files": -1}},
        ]:
            with self.assertRaises(core.CaseError):
                core.set_status(case, "partial", analysis=declaration)
        (case / "viewer.html").write_text("<!doctype html><p>authored viewer fixture</p>", encoding="utf-8")
        core.summarize(case)
        self.assertIn("[open viewer](viewer.html)", (case / "Summary.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
