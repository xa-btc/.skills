"""Authored capture tests; no network collection or target execution."""
from pathlib import Path
import json
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import telemetry
import xa_re as core


class TelemetryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="xa-telemetry-test-")
        self.root = Path(self.temp.name)
        self.source = self.root / "source"
        self.source.mkdir()
        (self.source / "sample.txt").write_text("Authored fixture only", encoding="utf-8")
        self.case = core.init_case(self.source, "Review authored capture", self.root / "reviews", mode="telemetry")

    def tearDown(self):
        self.temp.cleanup()

    def capture(self, name, content):
        path = self.root / name
        path.write_text(content, encoding="utf-8")
        return path

    def test_jsonl_reconciliation_and_destination_redaction(self):
        rows = [
            json.dumps({"destination": "https://" + "user:synthetic-password@example.invalid/path?token=synthetic-token#fragment", "timestamp": "2026-10-25T12:00:00-05:00", "count": 2}),
            "",
            json.dumps({"destination": "192.0.2.1", "port": 443}),
            json.dumps({"destination": "example.invalid", "port": 99999}),
            "{ malformed synthetic-secret-should-not-be-in-errors",
        ]
        path = self.capture("capture.jsonl", "\n".join(rows))
        receipt = telemetry.import_capture(self.case, path)
        self.assertEqual(core.load_case(self.case)["status"], "in_progress")
        self.assertEqual((receipt["records_total"], receipt["records_parsed"], receipt["records_rejected"]), (4, 2, 2))
        self.assertEqual(receipt["represented_count"], 3)
        self.assertEqual(receipt["blank_lines"], 1)
        events = core.read_json(self.case / "index/telemetry.json")
        self.assertEqual(events[0]["destination"], "example.invalid")
        self.assertEqual(events[0]["timestamp"], "2026-10-25T17:00:00+00:00")
        public = json.dumps(events) + json.dumps(receipt)
        for value in ("synthetic-password", "synthetic-token", "fragment", "synthetic-secret"):
            self.assertNotIn(value, public)
        evidence = core.read_json(self.case / "index/evidence.json")
        self.assertEqual((self.case / evidence[0]["path"]).read_bytes(), path.read_bytes())

    def test_duplicate_capture_is_refused_without_mutation(self):
        path = self.capture("capture.json", '[{"destination":"example.invalid"}]')
        telemetry.import_capture(self.case, path)
        before = (self.case / "index/telemetry.json").read_bytes()
        with self.assertRaisesRegex(ValueError, "already imported"):
            telemetry.import_capture(self.case, path)
        self.assertEqual(before, (self.case / "index/telemetry.json").read_bytes())
        self.assertEqual(len(list((self.case / "restricted/raw").iterdir())), 1)

    def test_har_headers_bodies_and_credentials_stay_in_raw_evidence(self):
        har = {"log": {"entries": [{"startedDateTime": "2026-10-25T00:00:00Z", "request": {"url": "https://" + "synthetic-user:synthetic-pass@example.invalid/private/key/abc?access_token=synthetic-value", "headers": [{"name": "Authorization", "value": "Bearer synthetic-har-secret"}], "postData": {"text": "synthetic-private-body"}}}]}}
        path = self.capture("capture.har", json.dumps(har))
        receipt = telemetry.import_capture(self.case, path)
        event = core.read_json(self.case / "index/telemetry.json")[0]
        self.assertEqual(event["provenance"], "supplied-har")
        self.assertEqual(event["status"], "observed-record")
        self.assertEqual(event["destination"], "example.invalid")
        self.assertNotIn("synthetic", json.dumps(event))
        self.assertEqual(receipt["records_total"], 1)

    def test_bad_numeric_fields_and_naive_timestamp_are_rejected(self):
        rows = [
            {"destination": "example.invalid", "count": -1},
            {"destination": "example.invalid", "count": 1.5},
            {"destination": "example.invalid", "count": True},
            {"destination": "example.invalid", "count": 9007199254740992},
            {"destination": "example.invalid", "timestamp": "2026-10-25T10:00:00"},
            {"destination": "example.invalid", "count": 0},
        ]
        events, receipt = telemetry.parse_records(json.dumps(rows).encode(), "json", "E-test")
        self.assertEqual((len(events), receipt["records_total"], receipt["records_rejected"]), (1, 6, 5))
        self.assertEqual(events[0]["count"], 0)
        with self.assertRaises(ValueError):
            telemetry.parse_records(b'[{"destination":"example.invalid","count":NaN}]', "json", "E-test")
        with self.assertRaises(ValueError):
            telemetry.parse_records(b'[{"destination":"one.invalid","destination":"two.invalid"}]', "json", "E-test")

    def test_csv_shapes_and_zero_counts(self):
        raw = b"destination,count,port\nexample.invalid,0,443\nexample.invalid,1,80,extra\nexample.invalid,not-a-number,443\n"
        events, receipt = telemetry.parse_records(raw, "csv", "E-test")
        self.assertEqual((len(events), receipt["records_total"], receipt["records_rejected"]), (1, 3, 2))
        with self.assertRaises(ValueError):
            telemetry.parse_records(b"destination,destination\na,b\n", "csv", "E-test")

    def test_authored_scenario_is_not_labeled_runtime(self):
        path = self.capture("scenario.json", '[{"destination":"example.invalid","count":3}]')
        telemetry.import_capture(self.case, path, provenance="authored-scenario")
        event = core.read_json(self.case / "index/telemetry.json")[0]
        self.assertEqual(event["provenance"], "authored-scenario")
        self.assertEqual(event["status"], "simulated")

    def test_write_failure_rolls_back_all_indexes(self):
        path = self.capture("capture.json", '[{"destination":"example.invalid"}]')
        originals = {name: (self.case / name).read_bytes() for name in telemetry.INDEX_PATHS if (self.case / name).exists()}
        actual_write = core.write_json
        fail_once = [True]

        def write(destination, data):
            if Path(destination).name == "telemetry.json" and fail_once[0]:
                fail_once[0] = False
                raise OSError("Authored write failure")
            return actual_write(destination, data)

        with mock.patch.object(core, "write_json", side_effect=write):
            with self.assertRaises(OSError):
                telemetry.import_capture(self.case, path)
        for name, original in originals.items():
            self.assertEqual((self.case / name).read_bytes(), original)
        self.assertFalse((self.case / telemetry.JOURNAL).exists())
        self.assertEqual(list((self.case / "restricted/raw").iterdir()), [])

    def test_pending_transaction_and_input_symlinks_refused(self):
        path = self.capture("capture.json", '[{"destination":"example.invalid"}]')
        core.write_json(self.case / telemetry.JOURNAL, {"pending": True})
        with self.assertRaises(ValueError):
            telemetry.import_capture(self.case, path)
        (self.case / telemetry.JOURNAL).unlink()
        link = self.root / "link.json"
        try:
            link.symlink_to(path)
        except OSError:
            self.skipTest("Host cannot create an authored symlink")
        with self.assertRaisesRegex(ValueError, "reparse|symlink"):
            telemetry.import_capture(self.case, link)


if __name__ == "__main__":
    unittest.main()
