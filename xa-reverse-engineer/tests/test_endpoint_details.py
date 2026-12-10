"""Authored endpoint/capture fixtures: no network collection or target execution."""
from contextlib import redirect_stderr
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import endpoint_details as endpoints
import telemetry
import xa_re as core


class EndpointDetailTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="xa-endpoint-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        source = self.root / "source"
        source.mkdir()
        (source / "fixture.txt").write_text("Authored static fixture", encoding="utf-8")
        self.case = core.init_case(source, "Inspect authored endpoint fixtures", self.root / "reviews")
        proof = self.root / "source-proof.txt"
        proof.write_text("Authored collect/serialize/POST source chain", encoding="utf-8")
        self.proof = core.add_evidence(self.case, proof, "source-static", "Authored source chain")
        self.finding = core.add_finding(self.case, {"id": "F-fixture", "category": "telemetry", "title": "Authored reporting", "summary": "Authored endpoint fixture only", "status": "observed", "confidence": "high", "sensitivity": "public", "evidence_ids": [self.proof["id"]], "artifact_ids": []})
        self.manifest = self.root / "endpoints.json"
        self.document = {"schema_version": 1, "scope": "Authored source endpoint fixture, not runtime proof.", "endpoints": [self.source_endpoint("EP-a", "https://example.invalid/a") ]}
        self.write_manifest()

    def source_endpoint(self, identifier, url, method="POST"):
        return {"id": identifier, "title": "Authored report endpoint", "url": url, "method": method, "purpose": "Authored identity report", "provenance": "source-static", "status": "source-supported", "sensitivity": "public", "finding_ids": ["F-fixture"], "evidence_ids": [self.proof["id"]], "data_fields": [{"name": "content_id", "description": "Authored character identifier field"}], "headers": [{"name": "Authorization", "source": "Authored restricted token", "sensitivity": "restricted", "value": "synthetic-source-header-secret"}], "triggers": ["Authored timer"], "conditions": ["Authored validity guard"], "transport": "HTTPS configured; not independently observed", "locators": ["fixture.txt:1"], "limitations": ["Actual runtime state unobserved"]}

    def write_manifest(self):
        self.manifest.write_text(json.dumps(self.document), encoding="utf-8")

    def import_har(self, entries):
        path = self.root / "fixture.har"
        path.write_text(json.dumps({"log": {"entries": entries}}), encoding="utf-8")
        return telemetry.import_capture(self.case, path)

    def entry(self, url="https://example.invalid/a", method="POST", response=True):
        entry = {"startedDateTime": "2026-10-25T12:00:00-05:00", "time": 17.5, "timings": {"send": 1, "wait": 15, "receive": 1.5}, "serverIPAddress": "192.0.2.30", "request": {"url": url, "method": method, "queryString": [{"name": "token", "value": "synthetic-query-secret"}], "headers": [{"name": "Authorization", "value": "Bearer synthetic-capture-secret"}], "cookies": [{"name": "session", "value": "synthetic-cookie-secret"}], "postData": {"mimeType": "application/json", "text": '{"cid":"synthetic-body-secret"}'}}}
        if response:
            entry["response"] = {"status": 201, "headers": [{"name": "Set-Cookie", "value": "synthetic-response-cookie"}], "cookies": [], "content": {"mimeType": "application/json", "text": "synthetic-response-body"}}
        return entry

    def build(self):
        return endpoints.build(self.case, self.manifest)

    def test_absent_legacy_index_is_graceful(self):
        self.assertEqual(endpoints.load_index(self.case)["endpoints"], [])

    def test_static_only_report_has_no_fabricated_capture(self):
        self.build()
        result = endpoints.load_index(self.case)
        row = result["endpoints"][0]
        self.assertEqual(row["capture_details"], [])
        self.assertEqual(row["capture_count"], 0)
        self.assertIn("No imported runtime capture", row["no_capture"])
        self.assertNotIn("timestamp", row)
        self.assertEqual(result["counts"]["capture_rows"], 0)
        self.assertIn(result["manifest_evidence_id"], result["source_evidence_hashes"])

    def test_exact_source_query_and_userinfo_are_preserved_privately_without_changing_route_match(self):
        original_url = "https://" + "synthetic-source-user:synthetic-source-password" + "@example.invalid/a?per_page=100&page={page}&token=synthetic-source-query-secret#synthetic-source-fragment"
        self.document["endpoints"][0]["url"] = original_url
        self.write_manifest()
        self.import_har([self.entry("https://example.invalid/a?different=synthetic-captured-query")])
        self.build()
        private = endpoints.load_index(self.case)
        source = private["endpoints"][0]
        self.assertEqual(source["url"], "https://example.invalid/a")
        self.assertEqual(source["source_url"], original_url)
        self.assertEqual(source["source_url_sensitivity"], "restricted")
        self.assertEqual(source["capture_count"], 1)
        redacted = endpoints.load_index(self.case, redact=True)
        self.assertNotIn("source_url", redacted["endpoints"][0])
        for secret in ("synthetic-source-user", "synthetic-source-password", "synthetic-source-query-secret", "synthetic-source-fragment", "synthetic-captured-query"):
            self.assertNotIn(secret, json.dumps(redacted))

    def test_retained_manifest_replacement_keeps_exact_source_url_and_null_dynamic_route(self):
        original_url = "https://example.invalid/a?per_page=100&page={page}"
        self.document["endpoints"][0]["url"] = original_url
        dynamic = self.source_endpoint("EP-dynamic", "https://example.invalid/unused", "GET")
        dynamic.update(url=None, url_template="response Files[backup.zip].RawURL")
        self.document["endpoints"].append(dynamic)
        self.write_manifest()
        self.build()
        self.manifest.unlink()
        endpoints.build(self.case, replace=True)
        source, dynamic = endpoints.load_index(self.case)["endpoints"]
        self.assertEqual(source["source_url"], original_url)
        self.assertEqual(source["url"], "https://example.invalid/a")
        self.assertIsNone(dynamic["url"])
        self.assertIsNone(dynamic["source_url"])
        self.assertEqual(dynamic["url_template"], "response Files[backup.zip].RawURL")

    def test_dynamic_source_route_is_supported_without_inventing_a_hostname(self):
        self.document["endpoints"][0].update(url=None, url_template="response Files[backup.zip].RawURL", method="GET")
        self.write_manifest()
        self.import_har([self.entry("https://example.invalid/a", "GET")])
        self.build()
        result = endpoints.load_index(self.case)
        source = result["endpoints"][0]
        self.assertIsNone(source["url"])
        self.assertIsNone(source["destination"])
        self.assertIsNone(source["port"])
        self.assertEqual(source["protocol"], "unknown")
        self.assertEqual(source["route_status"], "unresolved-dynamic")
        self.assertEqual(source["url_template"], "response Files[backup.zip].RawURL")
        self.assertEqual(source["status"], "source-supported")
        self.assertEqual(source["capture_count"], 0)
        self.assertEqual(result["endpoints"][1]["capture_count"], 1)

    def test_restricted_dynamic_template_is_omitted_from_redacted_details(self):
        self.document["endpoints"][0].update(url=None, url_template="synthetic-private-template", sensitivity="restricted")
        self.write_manifest()
        self.build()
        self.assertNotIn("synthetic-private-template", json.dumps(endpoints.load_index(self.case, True)))

    def test_har_same_host_routes_remain_separate_and_full_details_survive(self):
        self.document["endpoints"].append(self.source_endpoint("EP-b", "https://example.invalid/b"))
        self.write_manifest()
        a = self.entry("https://" + "synthetic-user:synthetic-password" + "@example.invalid/a?token=synthetic-url-secret#fragment")
        b = self.entry("https://example.invalid/b")
        self.import_har([a, b])
        self.build()
        result = endpoints.load_index(self.case)
        self.assertEqual(len(result["endpoints"]), 2)
        self.assertEqual([row["capture_count"] for row in result["endpoints"]], [1, 1])
        detail = result["endpoints"][0]["capture_details"][0]
        self.assertEqual(detail["request"], a["request"])
        self.assertEqual(detail["response"], a["response"])
        self.assertEqual(detail["time"], 17.5)
        self.assertEqual(detail["timings"], a["timings"])
        self.assertEqual(detail["serverIPAddress"], "192.0.2.30")
        self.assertEqual(detail["timestamp"], "2026-10-25T17:00:00+00:00")
        self.assertEqual(result["endpoints"][0]["url"], "https://example.invalid/a")

    def test_redacted_report_excludes_every_raw_capture_and_header_value(self):
        self.import_har([self.entry("https://example.invalid/a?token=synthetic-url-secret")])
        self.build()
        private = endpoints.load_index(self.case)
        redacted = endpoints.load_index(self.case, redact=True)
        raw = json.dumps(redacted)
        for secret in ("synthetic-source-header-secret", "synthetic-query-secret", "synthetic-url-secret", "synthetic-capture-secret", "synthetic-cookie-secret", "synthetic-body-secret", "synthetic-response-cookie", "synthetic-response-body"):
            self.assertIn(secret, json.dumps(private))
            self.assertNotIn(secret, raw)
        detail = redacted["endpoints"][0]["capture_details"][0]
        self.assertNotIn("request", detail)
        self.assertNotIn("response", detail)
        self.assertEqual(detail["row_ordinal"], 1)
        self.assertEqual(detail["provenance"], "supplied-har")

    def test_missing_response_and_timing_are_not_invented(self):
        entry = self.entry(response=False)
        del entry["time"]
        del entry["timings"]
        self.import_har([entry])
        self.build()
        detail = endpoints.load_index(self.case)["endpoints"][0]["capture_details"][0]
        self.assertNotIn("response", detail)
        self.assertNotIn("time", detail)
        self.assertNotIn("timings", detail)
        self.assertIn("response", detail["missing_details"])

    def test_method_is_part_of_matching_when_available(self):
        self.document["endpoints"].append(self.source_endpoint("EP-get", "https://example.invalid/a", "GET"))
        self.write_manifest()
        self.import_har([self.entry(method="GET")])
        self.build()
        rows = endpoints.load_index(self.case)["endpoints"]
        self.assertEqual([row["capture_count"] for row in rows], [0, 1])

    def test_missing_method_does_not_guess_between_two_source_methods(self):
        self.document["endpoints"].append(self.source_endpoint("EP-get", "https://example.invalid/a", "GET"))
        self.write_manifest()
        entry = self.entry()
        del entry["request"]["method"]
        self.import_har([entry])
        self.build()
        rows = endpoints.load_index(self.case)["endpoints"]
        self.assertEqual([row["capture_count"] for row in rows[:2]], [0, 0])
        self.assertEqual(rows[2]["capture_count"], 1)
        self.assertEqual(rows[2]["method"], "UNKNOWN")
        self.assertEqual(rows[2]["status"], "capture-unresolved")
        self.assertEqual(rows[2]["route_status"], "unresolved-method")

    def test_missing_har_method_does_not_infer_the_only_source_method(self):
        entry = self.entry()
        del entry["request"]["method"]
        self.import_har([entry])
        self.build()
        rows = endpoints.load_index(self.case)["endpoints"]
        self.assertEqual(rows[0]["method"], "POST")
        self.assertEqual(rows[0]["capture_count"], 0)
        self.assertEqual(rows[1]["capture_count"], 1)
        self.assertEqual(rows[1]["method"], "UNKNOWN")
        self.assertEqual(rows[1]["route_status"], "unresolved-method")
        self.assertEqual(rows[1]["status"], "capture-unresolved")
        self.assertNotIn("method", rows[1]["capture_details"][0]["request"])

    def test_missing_json_method_does_not_infer_the_only_source_method(self):
        path = self.root / "capture.json"
        path.write_text('[{"destination":"https://example.invalid/a","payload":"authored"}]', encoding="utf-8")
        telemetry.import_capture(self.case, path)
        self.build()
        rows = endpoints.load_index(self.case)["endpoints"]
        self.assertEqual(rows[0]["capture_count"], 0)
        self.assertEqual(rows[1]["method"], "UNKNOWN")
        self.assertEqual(rows[1]["status"], "capture-unresolved")
        self.assertEqual(rows[1]["capture_details"][0]["raw_record"]["payload"], "authored")

    def test_source_static_import_rows_and_scenarios_are_not_captures(self):
        source = self.root / "source-endpoints.json"
        source.write_text('[{"destination":"https://example.invalid/a","count":0}]', encoding="utf-8")
        telemetry.import_capture(self.case, source, provenance="source-static")
        scenario = self.root / "scenario.json"
        scenario.write_text('[{"destination":"https://example.invalid/a","count":12}]', encoding="utf-8")
        telemetry.import_capture(self.case, scenario, provenance="authored-scenario")
        self.build()
        result = endpoints.load_index(self.case)
        self.assertEqual(result["counts"]["capture_rows"], 0)
        self.assertEqual(result["counts"]["authored_scenario_rows_not_attached"], 1)

    def test_jsonl_ordinals_keep_blanks_and_rejections_without_guessing_routes(self):
        path = self.root / "record.jsonl"
        path.write_text('\n{ malformed\n' + json.dumps({"destination": "example.invalid", "port": 443, "protocol": "https", "payload": "synthetic-log-secret"}) + '\n' + json.dumps({"destination": "https://example.invalid/a", "method": "POST", "count": 3}), encoding="utf-8")
        telemetry.import_capture(self.case, path)
        self.build()
        result = endpoints.load_index(self.case)
        source = result["endpoints"][0]
        unmatched = result["endpoints"][1]
        self.assertEqual(source["capture_details"][0]["row_ordinal"], 4)
        self.assertEqual(source["represented_capture_count"], 3)
        self.assertEqual(unmatched["status"], "capture-unresolved")
        self.assertIsNone(unmatched["url"])
        self.assertEqual(unmatched["capture_details"][0]["row_ordinal"], 3)
        self.assertEqual(unmatched["capture_details"][0]["raw_record"]["payload"], "synthetic-log-secret")
        self.assertNotIn("synthetic-log-secret", json.dumps(endpoints.load_index(self.case, True)))

    def test_same_route_duplicate_rows_are_all_retained(self):
        self.import_har([self.entry(), self.entry()])
        self.build()
        row = endpoints.load_index(self.case)["endpoints"][0]
        self.assertEqual(row["capture_count"], 2)
        self.assertEqual([detail["row_ordinal"] for detail in row["capture_details"]], [1, 2])

    def test_capture_without_source_manifest_gets_restricted_standalone_route(self):
        self.import_har([self.entry("https://example.invalid/private/synthetic-path-secret")])
        endpoints.build(self.case)
        private = endpoints.load_index(self.case)
        redacted = endpoints.load_index(self.case, True)
        self.assertEqual(private["counts"]["capture_rows"], 1)
        self.assertEqual(private["endpoints"][0]["status"], "capture-supported")
        self.assertNotIn("synthetic-path-secret", json.dumps(redacted))

    def test_csv_rows_keep_original_line_numbers(self):
        path = self.root / "record.csv"
        path.write_text('destination,method,count\nhttps://example.invalid/a,POST,2\nhttps://example.invalid/b,GET,1\n', encoding="utf-8")
        telemetry.import_capture(self.case, path)
        self.build()
        rows = endpoints.load_index(self.case)["endpoints"]
        self.assertEqual(rows[0]["capture_details"][0]["row_ordinal"], 2)
        self.assertEqual(rows[1]["capture_details"][0]["row_ordinal"], 3)

    def test_stale_findings_and_new_captures_are_rejected(self):
        self.build()
        findings = core.read_json(self.case / "index/findings.json")
        core.write_json(self.case / "index/findings.json", [*findings, dict(findings[0], id="F-new")])
        with self.assertRaisesRegex(endpoints.EndpointError, "stale"):
            endpoints.load_index(self.case)

    def test_changed_retained_capture_hash_is_rejected_on_build_and_load(self):
        receipt = self.import_har([self.entry()])
        self.build()
        record = next(row for row in core._array(self.case, "evidence") if row["id"] == receipt["evidence_id"])
        raw = core.safe_destination(self.case, record["path"])
        raw.write_text('{"changed":true}', encoding="utf-8")
        with self.assertRaisesRegex(endpoints.EndpointError, "evidence"):
            endpoints.load_index(self.case)
        with self.assertRaisesRegex(endpoints.EndpointError, "evidence"):
            endpoints.build(self.case, replace=True)

    def test_derived_duplicate_endpoint_ids_and_capture_omissions_are_rejected(self):
        self.import_har([self.entry()])
        self.build()
        path = self.case / endpoints.INDEX_PATH
        original = core.read_json(path)
        changed = deepcopy(original)
        changed["endpoints"].append(changed["endpoints"][0])
        core.write_json(path, changed)
        with self.assertRaisesRegex(endpoints.EndpointError, "materialization bytes changed"):
            endpoints.load_index(self.case)
        changed = deepcopy(original)
        changed["endpoints"][0].update(capture_details=[], capture_count=0, represented_capture_count=0, no_capture=endpoints.NO_CAPTURE)
        core.write_json(path, changed)
        with self.assertRaisesRegex(endpoints.EndpointError, "materialization bytes changed"):
            endpoints.load_index(self.case)

    def test_receipt_rejects_route_transplant_response_and_source_mutation(self):
        self.document["endpoints"].append(self.source_endpoint("EP-b", "https://example.invalid/b"))
        self.write_manifest()
        self.import_har([self.entry()])
        self.build()
        self.assertTrue(core.validate_case(self.case)["valid"])
        path = self.case / endpoints.INDEX_PATH
        original = core.read_json(path)
        variants = []
        transplant = deepcopy(original)
        source, other = transplant["endpoints"]
        other.update(capture_details=source["capture_details"], capture_count=1, represented_capture_count=1, no_capture=None)
        other["evidence_ids"] = source["evidence_ids"][:]
        source.update(capture_details=[], capture_count=0, represented_capture_count=0, no_capture=endpoints.NO_CAPTURE)
        variants.append(("route transplant", transplant))
        response = deepcopy(original)
        response["endpoints"][0]["capture_details"][0]["response"]["status"] = 599
        variants.append(("changed response", response))
        source_fields = deepcopy(original)
        source_fields["endpoints"][0]["purpose"] = "Invented source behavior"
        variants.append(("changed source", source_fields))
        for description, changed in variants:
            with self.subTest(description=description):
                core.write_json(path, changed)
                with self.assertRaisesRegex(endpoints.EndpointError, "materialization bytes changed"):
                    endpoints.load_index(self.case)
                validation = core.validate_case(self.case)
                self.assertFalse(validation["valid"])
                self.assertTrue(any("Endpoint detail index" in item for item in validation["errors"]))

    def test_missing_receipt_requires_explicit_rebuild(self):
        self.build()
        (self.case / endpoints.RECEIPT_PATH).unlink()
        with self.assertRaisesRegex(endpoints.EndpointError, "receipt is missing"):
            endpoints.load_index(self.case)
        self.assertFalse(core.validate_case(self.case)["valid"])
        endpoints.build(self.case, replace=True)
        self.assertEqual(len(endpoints.load_index(self.case)["endpoints"]), 1)

    def test_orphan_receipt_is_not_treated_as_an_empty_legacy_case(self):
        self.build()
        (self.case / endpoints.INDEX_PATH).unlink()
        with self.assertRaisesRegex(endpoints.EndpointError, "index is missing"):
            endpoints.load_index(self.case)
        self.assertFalse(core.validate_case(self.case)["valid"])
        with self.assertRaisesRegex(endpoints.EndpointError, "replacement"):
            endpoints.build(self.case)

    def test_partial_write_failure_restores_receipt_index_evidence_and_raw_files(self):
        self.build()
        paths = [self.case / name for name in (endpoints.INDEX_PATH, endpoints.RECEIPT_PATH, "index/evidence.json")]
        before = {path: path.read_bytes() for path in paths}
        raw_before = set((self.case / "restricted/raw").iterdir())
        actual = core.write_json
        for relative in (endpoints.INDEX_PATH, endpoints.RECEIPT_PATH):
            fail_path = self.case / relative
            def fail_after_write(path, value):
                actual(path, value)
                if path == fail_path:
                    raise OSError("Authored partial write failure")
            with self.subTest(relative=relative), mock.patch.object(core, "write_json", side_effect=fail_after_write):
                with self.assertRaisesRegex(OSError, "Authored partial write"):
                    endpoints.build(self.case, self.manifest, replace=True)
            self.assertEqual({path: path.read_bytes() for path in paths}, before)
            self.assertEqual(set((self.case / "restricted/raw").iterdir()), raw_before)
            self.assertTrue(core.validate_case(self.case)["valid"])

    def test_initial_receipt_write_failure_removes_new_index_and_manifest(self):
        before = (self.case / "index/evidence.json").read_bytes()
        raw_before = set((self.case / "restricted/raw").iterdir())
        actual = core.write_json
        def fail_receipt(path, value):
            actual(path, value)
            if path == self.case / endpoints.RECEIPT_PATH:
                raise OSError("Authored receipt write failure")
        with mock.patch.object(core, "write_json", side_effect=fail_receipt):
            with self.assertRaisesRegex(OSError, "Authored receipt write"):
                self.build()
        self.assertFalse((self.case / endpoints.INDEX_PATH).exists())
        self.assertFalse((self.case / endpoints.RECEIPT_PATH).exists())
        self.assertEqual((self.case / "index/evidence.json").read_bytes(), before)
        self.assertEqual(set((self.case / "restricted/raw").iterdir()), raw_before)

    def test_exclusive_manifest_collision_preserves_preexisting_raw_file(self):
        fixed = mock.Mock(hex="a" * 32)
        existing = self.case / ("restricted/raw/E-" + "a" * 20 + ".json")
        existing.write_text("Authored preexisting evidence", encoding="utf-8")
        with mock.patch.object(endpoints.uuid, "uuid4", return_value=fixed):
            with self.assertRaises(FileExistsError):
                self.build()
        self.assertEqual(existing.read_text(encoding="utf-8"), "Authored preexisting evidence")

    def test_manifest_duplicate_ids_unknown_references_and_public_values_refused(self):
        variants = []
        duplicate = deepcopy(self.document)
        duplicate["endpoints"].append(duplicate["endpoints"][0])
        variants.append(duplicate)
        unknown = deepcopy(self.document)
        unknown["endpoints"][0]["evidence_ids"] = ["E-unknown"]
        variants.append(unknown)
        public = deepcopy(self.document)
        public["endpoints"][0]["headers"][0]["sensitivity"] = "public"
        variants.append(public)
        for document in variants:
            with self.subTest(document=document["endpoints"][0]["id"]):
                self.manifest.write_text(json.dumps(document), encoding="utf-8")
                before = (self.case / "index/evidence.json").read_bytes()
                with self.assertRaises(endpoints.EndpointError):
                    self.build()
                self.assertEqual(before, (self.case / "index/evidence.json").read_bytes())

    def test_unsafe_url_and_retained_path_traversal_are_refused(self):
        self.document["endpoints"][0]["url"] = "javascript:synthetic-secret"
        self.write_manifest()
        with self.assertRaises(endpoints.EndpointError):
            self.build()
        self.document["endpoints"][0]["url"] = "https://example.invalid/a"
        self.write_manifest()
        self.build()
        records = core._array(self.case, "evidence")
        records[0]["path"] = "../outside"
        core.write_json(self.case / "index/evidence.json", records)
        with self.assertRaises(core.CaseError):
            endpoints.build(self.case, self.manifest, replace=True)

    def test_replacement_archives_and_reuses_retained_manifest(self):
        self.build()
        path = self.case / endpoints.INDEX_PATH
        digest = core.sha256_file(path)
        receipt_digest = core.sha256_file(self.case / endpoints.RECEIPT_PATH)
        with self.assertRaisesRegex(endpoints.EndpointError, "replacement"):
            self.build()
        endpoints.build(self.case, replace=True)
        archive = self.case / ("work/endpoint-history/endpoints-" + digest + ".json")
        self.assertEqual(core.sha256_file(archive), digest)
        receipt_archive = self.case / ("work/endpoint-history/endpoint-receipt-" + receipt_digest + ".json")
        self.assertEqual(core.sha256_file(receipt_archive), receipt_digest)
        self.assertEqual(len(endpoints.load_index(self.case)["endpoints"]), 1)

    def test_render_load_does_not_parse_or_embed_raw_capture_files(self):
        self.import_har([self.entry()])
        self.build()
        actual = Path.read_text
        def safe_read(path, *args, **kwargs):
            if "restricted" in path.parts:
                raise AssertionError("Renderer attempted raw text parsing")
            return actual(path, *args, **kwargs)
        with mock.patch.object(Path, "read_text", safe_read):
            self.assertEqual(endpoints.load_index(self.case)["counts"]["capture_rows"], 1)

    def test_cli_errors_do_not_echo_sensitive_input_values(self):
        self.manifest.write_text('{"synthetic-secret-key":1,"synthetic-secret-key":2}', encoding="utf-8")
        error = StringIO()
        with redirect_stderr(error):
            status = endpoints.main(["build", "--case", str(self.case), "--input", str(self.manifest)])
        self.assertEqual(status, 2)
        self.assertNotIn("synthetic-secret", error.getvalue())


if __name__ == "__main__":
    unittest.main()
