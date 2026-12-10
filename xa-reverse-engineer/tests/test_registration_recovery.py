"""Real process-death recovery of authored static-run registration, no engines."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import analysis_run as adapter
import case_recovery as recovery
import test_analysis_run as fixtures

CRASH = r'''
import os,sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
import analysis_run as a
case,path,phase=Path(sys.argv[2]),Path(sys.argv[3]),sys.argv[4]
write=a.core.write_json
def stopped_write(file,data):
    relative=Path(file).relative_to(case).as_posix()
    if phase=='raw' and relative=='index/evidence.json': os._exit(81)
    write(file,data)
    if phase=='evidence' and relative=='index/evidence.json': os._exit(81)
    if phase=='coverage' and relative=='index/coverage.json': os._exit(81)
    if phase=='registration' and Path(file).name=='registration.json' and not data['complete']: os._exit(81)
    if phase=='complete' and Path(file).name=='registration.json' and data['complete']: os._exit(81)
a.core.write_json=stopped_write
summary=a.core._summary
def stopped_summary(*args):
    result=summary(*args)
    if phase=='summary': os._exit(81)
    return result
a.core._summary=stopped_summary
if phase=='lock': a._register_completed=lambda *args: os._exit(81)
a.register_run(case,path)
'''


class RegistrationRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.AnalysisRunTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.case = self.fixture.case
        self.root = self.fixture.root
        _, self.receipt, _ = self.fixture.run_fixture(register=False)
        self.relative = self.receipt.relative_to(self.case)

    def crash(self, phase):
        result = subprocess.run([sys.executable, "-B", "-c", CRASH, str(SCRIPTS), str(self.case), str(self.receipt), phase], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 81, result.stderr)
        self.assertTrue((self.receipt.parent / ".registration.lock").exists())

    def resume(self, suffix="recovered"):
        report = recovery.inspect_case(self.case)
        self.assertEqual(report["candidate_actions"], ["resume-registration"], report)
        before = recovery.snapshot(self.case)
        output = self.root / suffix
        result = recovery.recover_copy(self.case, output, report["snapshot_sha256"], "resume-registration")
        self.assertEqual(recovery.snapshot(self.case), before)
        return output, result

    def test_abrupt_registration_death_at_all_write_boundaries(self):
        # Separate fixture scopes prevent later phases from reusing prior evidence.
        for phase in ("lock", "raw", "evidence", "coverage", "summary", "registration", "complete"):
            with self.subTest(phase=phase):
                trial = RegistrationRecoveryTests()
                trial.setUp()
                try:
                    trial.crash(phase)
                    old_bytes = trial.receipt.read_bytes()
                    old_evidence = adapter.core.read_json(trial.case / "index/evidence.json")
                    output, result = trial.resume()
                    new_receipt = output / trial.relative
                    self.assertEqual(new_receipt.read_bytes(), old_bytes)
                    self.assertFalse((new_receipt.parent / ".registration.lock").exists())
                    self.assertTrue(adapter.core.validate_case(output, True)["valid"])
                    record = adapter.core.load_case(output)
                    self.assertEqual(record["status"], "in_progress")
                    self.assertNotEqual(record["case_id"], adapter.core.load_case(trial.case)["case_id"])
                    rows = adapter.core.read_json(output / "index/evidence.json")
                    self.assertEqual(len(rows), len(adapter.core.read_json(new_receipt)["outputs"]) + 1)
                    self.assertEqual(rows[:len(old_evidence)], old_evidence)
                    repeated = adapter.register_run(output, new_receipt)
                    self.assertTrue(repeated["complete"])
                    self.assertEqual(adapter.core.read_json(output / "index/evidence.json"), rows)
                    history = adapter.core.read_json(Path(result["receipt"]))["historical_directory"]
                    self.assertTrue((output / history / "original" / trial.relative.parent / ".registration.lock").exists())
                    for name in recovery.inspect_case(trial.case)["orphan_raw_paths"]:
                        self.assertEqual((output / name).read_bytes(), (trial.case / name).read_bytes())
                finally:
                    trial.doCleanups()

    def test_live_unknown_and_incomplete_registration_refuse_without_mutation(self):
        self.crash("lock")
        lock = self.receipt.parent / ".registration.lock"
        for value in ({"pid": os.getpid(), "created_utc": adapter.core.utc_now()}, {"pid": True, "created_utc": adapter.core.utc_now()}, {"private": "SYNTHETIC-PRIVATE"}):
            with self.subTest(value=value):
                adapter.core.write_json(lock, value)
                before = recovery.snapshot(self.case)
                report = recovery.inspect_case(self.case)
                self.assertEqual(report["candidate_actions"], [])
                self.assertNotIn("SYNTHETIC-PRIVATE", json.dumps(report))
                self.assertEqual(recovery.snapshot(self.case), before)

    def test_drifted_output_or_registered_capture_blocks_copy(self):
        self.crash("registration")
        path = self.receipt.parent / adapter.core.read_json(self.receipt)["outputs"][0]["path"]
        original = path.read_bytes()
        path.write_bytes(original + b"changed")
        self.assertEqual(recovery.inspect_case(self.case)["candidate_actions"], [])
        path.write_bytes(original)
        indexed = adapter.core.read_json(self.case / "index/evidence.json")
        (self.case / indexed[0]["path"]).write_bytes(b"corrupt registered capture")
        self.assertEqual(recovery.inspect_case(self.case)["candidate_actions"], [])

    def test_incomplete_receipt_and_malformed_registration_prefix_refuse(self):
        self.crash("registration")
        original = self.receipt.read_bytes()
        receipt = adapter.core.read_json(self.receipt)
        receipt["state"] = "interrupted"
        adapter.core.write_json(self.receipt, receipt)
        self.assertEqual(recovery.inspect_case(self.case)["candidate_actions"], [])
        self.receipt.write_bytes(original)
        registration = self.receipt.parent / "registration.json"
        value = adapter.core.read_json(registration)
        value["evidence_ids"] = ["E-unrelated"]
        adapter.core.write_json(registration, value)
        self.assertEqual(recovery.inspect_case(self.case)["candidate_actions"], [])

    def test_malformed_index_rows_refuse_inspection_without_raw_details(self):
        self.crash("lock")
        for name in ("artifacts", "evidence"):
            with self.subTest(index=name):
                path = self.case / "index" / (name + ".json")
                original = path.read_bytes()
                adapter.core.write_json(path, ["SYNTHETIC-PRIVATE-MALFORMED-ROW"])
                before = recovery.snapshot(self.case)
                report = recovery.inspect_case(self.case)
                self.assertEqual(report["candidate_actions"], [])
                self.assertNotIn("SYNTHETIC-PRIVATE", json.dumps(report))
                self.assertEqual(recovery.snapshot(self.case), before)
                path.write_bytes(original)

    def test_exact_adoption_cannot_renew_changed_or_unrelated_receipts(self):
        self.crash("lock")
        output, _ = self.resume()
        copied = output / self.relative
        raw = copied.read_bytes()
        value = adapter.core.read_json(copied)
        value["coverage"]["semantic_complete"] = True
        adapter.core.write_json(copied, value)
        with self.assertRaisesRegex(ValueError, "byte-bound"):
            adapter.read_analysis_receipt(output, copied)
        copied.write_bytes(raw)
        reopened = recovery.inspect_case(output)
        twice = self.root / "twice"
        recovery.recover_copy(output, twice, reopened["snapshot_sha256"], "reopen")
        self.assertTrue(adapter.register_run(twice, twice / self.relative)["complete"])

    def test_stale_snapshot_and_active_lock_appearing_during_copy_refuse(self):
        self.crash("lock")
        report = recovery.inspect_case(self.case)
        (self.case / "work/changed.txt").write_bytes(b"changed")
        with self.assertRaisesRegex(recovery.RecoveryError, "stale"):
            recovery.recover_copy(self.case, self.root / "stale", report["snapshot_sha256"], "resume-registration")
        report = recovery.inspect_case(self.case)
        copy = recovery._copy_snapshot
        def acquire_after_copy(source, destination, state):
            copy(source, destination, state)
            adapter.core.write_json(self.receipt.parent / ".registration.lock", {"pid": os.getpid(), "created_utc": adapter.core.utc_now()})
        with mock.patch.object(recovery, "_copy_snapshot", side_effect=acquire_after_copy), self.assertRaises(recovery.RecoveryError):
            recovery.recover_copy(self.case, self.root / "blocked", report["snapshot_sha256"], "resume-registration")
        self.assertFalse((self.root / "blocked").exists())

    def test_crash_during_resumption_does_not_publish_or_modify_original(self):
        self.crash("lock")
        report = recovery.inspect_case(self.case)
        before = recovery.snapshot(self.case)
        output = self.root / "unpublished"
        script = 'import os,sys;from pathlib import Path;sys.path.insert(0,sys.argv[1]);import case_recovery as r;r.analysis_run.register_run=lambda *args:os._exit(82);r.recover_copy(Path(sys.argv[2]),Path(sys.argv[3]),sys.argv[4],"resume-registration")'
        result = subprocess.run([sys.executable, "-B", "-c", script, str(SCRIPTS), str(self.case), str(output), report["snapshot_sha256"]], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 82, result.stderr)
        self.assertFalse(output.exists())
        self.assertTrue(list(self.root.glob(".recovery-incomplete-*")))
        self.assertEqual(recovery.snapshot(self.case), before)


if __name__ == "__main__":
    unittest.main()
