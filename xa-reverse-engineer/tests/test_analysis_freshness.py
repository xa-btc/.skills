"""Current-case binding checks with authored bytes and a mocked static engine."""
import importlib.util
from pathlib import Path
import shutil
import unittest


SPEC = importlib.util.spec_from_file_location("analysis_freshness_fixtures", Path(__file__).with_name("test_analysis_run.py"))
fixtures = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fixtures)


class CurrentCaseFreshnessTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.AnalysisRunTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.core = fixtures.adapter.core

    def reasons(self, path):
        result = self.fixture.check(path)
        self.assertFalse(result["fresh"])
        return {row["reason"] for row in result["issues"]}

    def test_unchanged_registered_and_unregistered_runs_remain_fresh(self):
        for register in (False, True):
            with self.subTest(register=register):
                _, path, _ = self.fixture.run_fixture(register=register)
                self.assertTrue(self.fixture.check(path)["fresh"])

    def test_equal_bytes_at_a_new_source_path_do_not_rebind_historical_run(self):
        _, path, _ = self.fixture.run_fixture()
        alternate = self.fixture.root / "alternate-source"
        shutil.copytree(self.fixture.source, alternate)
        record = self.core.read_json(self.fixture.case / "case.json")
        record["source_root"] = str(alternate)
        self.core.write_json(self.fixture.case / "case.json", record)
        # Current inventory/source can be internally valid while the run still
        # refers to a different source location and selected artifact path.
        self.assertTrue(self.core.validate_case(self.fixture.case, check_source=True)["valid"])
        reasons = self.reasons(path)
        self.assertIn("case_source_binding_changed", reasons)
        self.assertIn("artifact_binding_changed", reasons)

    def test_damaged_current_inventory_invalidates_an_unchanged_run(self):
        _, path, _ = self.fixture.run_fixture()
        inventory = self.core.read_json(self.fixture.case / "index/artifacts.json")
        inventory[0]["sha256"] = "0" * 64
        self.core.write_json(self.fixture.case / "index/artifacts.json", inventory)
        self.assertIn("case_integrity_or_source_changed", self.reasons(path))

    def test_corrupt_registered_capture_invalidates_an_unchanged_run(self):
        _, path, _ = self.fixture.run_fixture()
        evidence = self.core.read_json(self.fixture.case / "index/evidence.json")
        (self.fixture.case / evidence[0]["path"]).write_bytes(b"authored saved-evidence corruption")
        self.assertIn("case_integrity_or_source_changed", self.reasons(path))

    def test_receipt_artifact_must_resolve_in_current_inventory(self):
        _, path, receipt = self.fixture.run_fixture(register=False)
        receipt["request"]["artifact_id"] = "A-missing-authored-artifact"
        receipt["dependency_key"] = fixtures.adapter._digest({name: receipt[name] for name in ("request", "dependencies", "host")})
        self.core.write_json(path, receipt)
        self.assertIn("artifact_binding_changed", self.reasons(path))

    def test_unreadable_current_inventory_is_not_fresh(self):
        _, path, _ = self.fixture.run_fixture()
        (self.fixture.case / "index/artifacts.json").write_text("[invalid authored JSON", encoding="utf-8")
        self.assertIn("case_binding_unreadable_or_invalid", self.reasons(path))


if __name__ == "__main__":
    unittest.main()
