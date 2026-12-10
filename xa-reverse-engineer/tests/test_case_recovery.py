"""Interrupted-process regressions for conservative, copy-only case recovery."""
from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import errno
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import case_recovery as recovery
import telemetry
import xa_re as core


INTERRUPTED_IMPORT = r'''
import os
from pathlib import Path
import sys
sys.path.insert(0, sys.argv[1])
import xa_re as core
import telemetry
case, capture, phase = Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4]
actual_write, actual_summary = core.write_json, core._summary
coverage_writes = 0
def write(path, value):
    global coverage_writes
    name = Path(path).relative_to(case).as_posix()
    if phase == "raw" and name == "index/evidence.json":
        os._exit(77)
    actual_write(path, value)
    if name == "index/coverage.json":
        coverage_writes += 1
    targets = {
        "journal": "index/telemetry-import.pending.json",
        "evidence": "index/evidence.json",
        "telemetry": "index/telemetry.json",
        "imports": "index/telemetry-imports.json",
        "case-status": "case.json",
    }
    if targets.get(phase) == name:
        os._exit(77)
    if name == "index/coverage.json" and ((phase == "coverage" and coverage_writes == 1) or (phase == "status-coverage" and coverage_writes == 2)):
        os._exit(77)
def summary(case):
    actual_summary(case)
    if phase == "summary":
        os._exit(77)
core.write_json, core._summary = write, summary
telemetry.import_capture(case, capture, provenance="authored-scenario")
raise SystemExit("Interruption phase not reached")
'''


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="xa-recovery-test-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.source = self.root / "source"
        self.source.mkdir()
        (self.source / "input.txt").write_text("Authored static target; never executed.\n", encoding="utf-8")
        self.capture = self.root / "capture.jsonl"
        self.capture.write_text('{"destination":"https://example.invalid/path?token=SYNTHETIC-SECRET","count":2}\ninvalid-json\n', encoding="utf-8")
        self.worker = self.root / "interrupted-import.py"
        self.worker.write_text(INTERRUPTED_IMPORT, encoding="utf-8")

    def case(self, complete=False):
        case = core.init_case(self.source, "Authored recovery fixture", self.root / "cases", "fixture")
        if complete:
            core.set_status(case, "complete", analysis={"scope": "Authored fixture inventory", "status": "complete", "complete": True, "limitations": [], "counts": {"files": 1}})
        return case

    def crash(self, phase, complete=True):
        case = self.case(complete)
        process = subprocess.run([sys.executable, "-B", str(self.worker), str(SCRIPTS), str(case), str(self.capture), phase], capture_output=True, text=True, timeout=30)
        self.assertEqual(process.returncode, 77, process.stderr)
        self.assertTrue((case / ".case.lock").exists())
        self.assertTrue((case / telemetry.JOURNAL).exists())
        return case

    def recover(self, case, action):
        report = recovery.inspect_case(case)
        output = self.root / ("recovered-" + action + "-" + str(len(list(self.root.iterdir()))))
        result = recovery.recover_copy(case, output, report["snapshot_sha256"], action)
        return output, result

    def test_real_process_exit_at_each_commit_phase_recovers_and_preserves_original(self):
        phases = ("journal", "raw", "evidence", "telemetry", "coverage", "imports", "status-coverage", "case-status", "summary")
        for phase in phases:
            with self.subTest(phase=phase):
                case = self.crash(phase)
                before = recovery.snapshot(case)
                journal = core.read_json(case / telemetry.JOURNAL)
                report = recovery.inspect_case(case)
                self.assertTrue(report["stable"])
                self.assertEqual(report["lock"]["state"], "dead")
                self.assertIn("rollback", report["candidate_actions"])
                rollback, result = self.recover(case, "rollback")
                self.assertTrue(core.validate_case(rollback, True)["valid"])
                self.assertEqual(core._array(rollback, "telemetry"), journal["originals"]["index/telemetry.json"])
                self.assertEqual(core._array(rollback, "evidence"), journal["originals"]["index/evidence.json"])
                self.assertEqual(core.load_case(rollback)["status"], "in_progress")
                self.assertFalse(core.read_json(rollback / "index/coverage.json")["analysis"]["complete"])
                self.assertFalse((rollback / ".case.lock").exists())
                self.assertFalse((rollback / telemetry.JOURNAL).exists())
                self.assertNotEqual(core.load_case(rollback)["case_id"], core.load_case(case)["case_id"])
                self.assertTrue(Path(result["receipt"]).exists())
                if phase == "journal":
                    self.assertNotIn("finish", report["candidate_actions"])
                else:
                    self.assertIn("finish", report["candidate_actions"])
                    finished, _ = self.recover(case, "finish")
                    self.assertTrue(core.validate_case(finished, True)["valid"])
                    self.assertEqual(core._array(finished, "telemetry"), journal["planned"]["index/telemetry.json"])
                    self.assertEqual(core._array(finished, "evidence"), journal["planned"]["index/evidence.json"])
                    event = core._array(finished, "telemetry")[0]
                    self.assertEqual((event["provenance"], event["status"]), ("authored-scenario", "simulated"))
                    receipt = core.read_json(finished / "index/telemetry-imports.json")[-1]
                    self.assertEqual((receipt["records_parsed"], receipt["records_rejected"]), (1, 1))
                self.assertEqual(recovery.snapshot(case), before)

    def test_partial_raw_can_roll_back_but_never_finish(self):
        case = self.crash("journal")
        journal = core.read_json(case / telemetry.JOURNAL)
        raw = case / journal["raw_path"]
        raw.write_bytes(b'{"destination":')
        before = recovery.snapshot(case)
        report = recovery.inspect_case(case)
        self.assertEqual(report["pending"]["raw_state"], "incomplete-or-changed")
        self.assertEqual(report["candidate_actions"], ["rollback"])
        output, _ = self.recover(case, "rollback")
        self.assertEqual((output / journal["raw_path"]).read_bytes(), raw.read_bytes())
        self.assertEqual(recovery.snapshot(case), before)

    def test_capture_contents_must_reproduce_planned_events(self):
        case = self.crash("raw")
        journal = core.read_json(case / telemetry.JOURNAL)
        journal["planned"]["index/telemetry.json"][0]["destination"] = "fabricated.invalid"
        core.write_json(case / telemetry.JOURNAL, journal)
        report = recovery.inspect_case(case)
        self.assertEqual(report["candidate_actions"], ["rollback"])
        with self.assertRaises(recovery.RecoveryError):
            recovery.recover_copy(case, self.root / "bad-finish", report["snapshot_sha256"], "finish")

    def test_boolean_counter_cannot_masquerade_as_reproduced_integer(self):
        case = self.crash("raw")
        journal = core.read_json(case / telemetry.JOURNAL)
        journal["planned"]["index/telemetry-imports.json"][-1]["records_parsed"] = True
        journal["planned"]["index/coverage.json"]["telemetry_imports"][-1]["records_parsed"] = True
        core.write_json(case / telemetry.JOURNAL, journal)
        self.assertEqual(recovery.inspect_case(case)["candidate_actions"], ["rollback"])

    def test_unknown_live_and_reused_live_pid_locks_are_not_removed(self):
        for lock in ({"pid": os.getpid(), "created_utc": core.utc_now()}, {"pid": True, "created_utc": core.utc_now()}, {"pid": 0, "created_utc": core.utc_now()}, {"pid": os.getpid(), "created_utc": "1900-01-01T00:00:00+00:00"}, {"unsupported": "SYNTHETIC-SECRET"}):
            with self.subTest(lock=lock):
                case = self.case()
                core.write_json(case / ".case.lock", lock)
                before = recovery.snapshot(case)
                report = recovery.inspect_case(case)
                self.assertEqual(report["candidate_actions"], [])
                self.assertNotIn("SYNTHETIC-SECRET", json.dumps(report))
                with self.assertRaises(recovery.RecoveryError):
                    recovery.recover_copy(case, self.root / "refused", report["snapshot_sha256"], "reopen")
                self.assertEqual(recovery.snapshot(case), before)

    @unittest.skipUnless(os.name == "nt", "Windows-only nonterminating liveness contract")
    def test_windows_liveness_never_calls_os_kill(self):
        with mock.patch.object(os, "kill", side_effect=AssertionError("Windows os.kill must not be used")):
            self.assertEqual(recovery._process_state(os.getpid()), "live")

    def test_unrecognized_journal_paths_and_index_divergence_refuse(self):
        for mutation in ("write-path", "raw-path", "divergence", "duplicate-key"):
            with self.subTest(mutation=mutation):
                case = self.crash("journal")
                journal = core.read_json(case / telemetry.JOURNAL)
                if mutation == "write-path":
                    journal["originals"]["../outside.json"] = {"value": "SYNTHETIC-SECRET"}
                elif mutation == "raw-path":
                    journal["raw_path"] = "../outside.json"
                elif mutation == "divergence":
                    core.write_json(case / "index/evidence.json", [{"id": "E-unrelated"}])
                else:
                    (case / telemetry.JOURNAL).write_text('{"schema_version":1,"schema_version":1}', encoding="utf-8")
                if mutation != "duplicate-key":
                    core.write_json(case / telemetry.JOURNAL, journal)
                before = recovery.snapshot(case)
                report = recovery.inspect_case(case)
                self.assertEqual(report["candidate_actions"], [])
                self.assertNotIn("SYNTHETIC-SECRET", json.dumps(report))
                self.assertEqual(recovery.snapshot(case), before)

    def test_stale_inspection_and_overlapping_existing_outputs_refuse(self):
        case = self.crash("raw")
        report = recovery.inspect_case(case)
        (case / "work" / "later.txt").write_text("Changed after inspection", encoding="utf-8")
        with self.assertRaisesRegex(recovery.RecoveryError, "stale"):
            recovery.recover_copy(case, self.root / "stale", report["snapshot_sha256"], "finish")
        report = recovery.inspect_case(case)
        for output in (case / "nested", self.source / "nested", case, self.root):
            with self.subTest(output=output), self.assertRaises(recovery.RecoveryError):
                recovery.recover_copy(case, output, report["snapshot_sha256"], "finish")

    def test_source_change_cannot_become_a_current_recovered_case(self):
        case = self.crash("raw")
        (self.source / "input.txt").write_text("Changed target", encoding="utf-8")
        before = recovery.snapshot(case)
        report = recovery.inspect_case(case)
        output = self.root / "changed-source"
        with self.assertRaises(recovery.RecoveryError):
            recovery.recover_copy(case, output, report["snapshot_sha256"], "finish")
        self.assertFalse(output.exists())
        self.assertEqual(recovery.snapshot(case), before)
        stages = list(self.root.glob(".recovery-incomplete-*"))
        self.assertEqual(len(stages), 1)
        self.assertTrue((stages[0] / ".recovery-failed.json").exists())

    def test_no_journal_reopen_preserves_orphans_and_archives_prior_reports(self):
        case = self.case(complete=True)
        (case / "Summary.md").write_text("# Stale authored summary\n", encoding="utf-8")
        (case / "viewer.html").write_text("<p>Historical</p>", encoding="utf-8")
        (case / "restricted/raw/orphan.bin").write_bytes(b"interrupted unindexed output")
        (case / "index/.xa-write-orphan").write_bytes(b"unfinished replacement")
        before = recovery.snapshot(case)
        report = recovery.inspect_case(case)
        self.assertEqual(report["candidate_actions"], ["reopen"])
        self.assertIn("restricted/raw/orphan.bin", report["orphan_raw_paths"])
        self.assertIn("index/.xa-write-orphan", report["temporary_paths"])
        output, result = self.recover(case, "reopen")
        self.assertTrue(core.validate_case(output, True)["valid"])
        self.assertFalse((output / "viewer.html").exists())
        self.assertIn("in_progress", (output / "Summary.md").read_text(encoding="utf-8"))
        receipt = core.read_json(Path(result["receipt"]))
        archived = output / receipt["historical_directory"] / "original"
        self.assertEqual((archived / "Summary.md").read_text(encoding="utf-8"), "# Stale authored summary\n")
        self.assertTrue((archived / "viewer.html").exists())
        self.assertEqual((archived / "case.json").read_bytes(), (case / "case.json").read_bytes())
        self.assertEqual((archived / "index/coverage.json").read_bytes(), (case / "index/coverage.json").read_bytes())
        self.assertEqual((output / "restricted/raw/orphan.bin").read_bytes(), b"interrupted unindexed output")
        self.assertEqual(recovery.snapshot(case), before)

    def test_no_journal_invalid_indexes_cannot_be_guessed(self):
        case = self.case()
        core.write_json(case / "index/telemetry.json", [{"id": "T-dangling", "evidence_id": "E-missing", "count": 1}])
        report = recovery.inspect_case(case)
        self.assertEqual(report["candidate_actions"], [])
        with self.assertRaises(recovery.RecoveryError):
            recovery.recover_copy(case, self.root / "invalid", report["snapshot_sha256"], "reopen")

    def test_copy_mutation_refuses_publication_and_retains_diagnostics(self):
        case = self.crash("raw")
        report = recovery.inspect_case(case)
        original_copy = recovery._copy_snapshot
        def changed(source, target, state):
            original_copy(source, target, state)
            (source / "work/new.txt").write_text("External concurrent mutation", encoding="utf-8")
        with mock.patch.object(recovery, "_copy_snapshot", side_effect=changed), self.assertRaises(recovery.RecoveryError):
            recovery.recover_copy(case, self.root / "not-published", report["snapshot_sha256"], "finish")
        self.assertFalse((self.root / "not-published").exists())
        self.assertTrue((case / ".case.lock").exists())
        self.assertTrue(list(self.root.glob(".recovery-incomplete-*/.recovery-failed.json")))

    def test_failure_details_retain_os_paths_chain_and_phase_without_cli_disclosure(self):
        case = self.case()
        before = recovery.snapshot(case)
        report = recovery.inspect_case(case)
        output = self.root / "unpublished"
        secret_path = str(self.root / "SYNTHETIC-SECRET-PATH.bin")

        def denied(*args):
            try:
                raise OSError(errno.EIO, "SYNTHETIC-SECRET-CAUSE", secret_path)
            except OSError as cause:
                raise PermissionError(errno.EACCES, "SYNTHETIC-SECRET-FAILURE", secret_path) from cause

        stdout, stderr = io.StringIO(), io.StringIO()
        with mock.patch.object(recovery, "_reopen", side_effect=denied), redirect_stdout(stdout), redirect_stderr(stderr):
            status = recovery.main(["recover-copy", "--case", str(case), "--out", str(output), "--snapshot-sha256", report["snapshot_sha256"], "--action", "reopen"])
        self.assertEqual(status, 2)
        self.assertNotIn("SYNTHETIC-SECRET", stdout.getvalue() + stderr.getvalue())
        self.assertNotIn("Traceback", stderr.getvalue())
        self.assertFalse(output.exists())
        self.assertEqual(recovery.snapshot(case), before)
        stage = next(self.root.glob(".recovery-incomplete-*"))
        marker = core.read_json(stage / ".recovery-failed.json")
        self.assertTrue(marker["diagnostic_saved"])
        self.assertEqual(marker["phase"], "reopen-copied-case")
        self.assertNotIn("SYNTHETIC-SECRET", json.dumps(marker))
        self.assertTrue(marker["diagnostic_path"].startswith("restricted/recovery/"))
        detail = core.read_json(stage / marker["diagnostic_path"])
        self.assertEqual(detail["sensitivity"], "restricted")
        self.assertEqual(detail["exceptions"][0]["errno"], errno.EACCES)
        self.assertEqual(detail["exceptions"][0]["filename"], secret_path)
        self.assertEqual(detail["exceptions"][0]["next_relation"], "cause")
        self.assertEqual(detail["exceptions"][1]["errno"], errno.EIO)
        self.assertIn("SYNTHETIC-SECRET-CAUSE", detail["traceback"])
        self.assertIn("SYNTHETIC-SECRET-FAILURE", detail["traceback"])

    def test_unprintable_exception_retains_type_and_traceback_diagnostics(self):
        class UnprintableError(Exception):
            def __str__(self):
                raise RuntimeError("SYNTHETIC-RENDER-ERROR")

        case = self.case()
        before = recovery.snapshot(case)
        report = recovery.inspect_case(case)
        original_error = UnprintableError()
        with mock.patch.object(recovery, "_reopen", side_effect=original_error), self.assertRaises(recovery.RecoveryError) as caught:
            recovery.recover_copy(case, self.root / "unprintable", report["snapshot_sha256"], "reopen")
        self.assertIs(caught.exception.__cause__, original_error)
        self.assertEqual(recovery.snapshot(case), before)
        stage = next(self.root.glob(".recovery-incomplete-*"))
        marker = core.read_json(stage / ".recovery-failed.json")
        self.assertTrue(marker["diagnostic_saved"])
        detail = core.read_json(stage / marker["diagnostic_path"])
        self.assertIn("UnprintableError", detail["exceptions"][0]["type"])
        self.assertIn("__str__ raised RuntimeError", detail["exceptions"][0]["message"])
        self.assertIn("UnprintableError", detail["traceback"])

    def test_partial_copy_failure_retains_private_diagnostic_and_original(self):
        case = self.case()
        before = recovery.snapshot(case)
        report = recovery.inspect_case(case)
        output = self.root / "copy-failed"

        def partial_copy(source, stage, expected):
            stage.mkdir()
            (stage / "partial.bin").write_bytes(b"retained incomplete copy")
            raise OSError(errno.EIO, "SYNTHETIC-READ-ERROR", str(source / "case.json"))

        with mock.patch.object(recovery, "_copy_snapshot", side_effect=partial_copy), self.assertRaises(recovery.RecoveryError) as caught:
            recovery.recover_copy(case, output, report["snapshot_sha256"], "reopen")
        self.assertIsInstance(caught.exception.__cause__, OSError)
        self.assertEqual(recovery.snapshot(case), before)
        self.assertFalse(output.exists())
        stage = next(self.root.glob(".recovery-incomplete-*"))
        self.assertEqual((stage / "partial.bin").read_bytes(), b"retained incomplete copy")
        marker = core.read_json(stage / ".recovery-failed.json")
        self.assertEqual(marker["phase"], "copy-snapshot")
        detail = core.read_json(stage / marker["diagnostic_path"])
        self.assertEqual(detail["exceptions"][0]["filename"], str(case / "case.json"))

    def test_unwritable_failure_diagnostics_do_not_hide_original_error_or_claim_saved(self):
        for reject_marker in (False, True):
            with self.subTest(reject_marker=reject_marker):
                case = self.case()
                before = recovery.snapshot(case)
                report = recovery.inspect_case(case)
                actual_write = core.write_json
                original_error = PermissionError(errno.EACCES, "SYNTHETIC-ORIGINAL-ERROR", "SYNTHETIC-PRIVATE-PATH")

                def blocked_write(path, value):
                    if Path(path).name == "failure.json" or reject_marker and Path(path).name == ".recovery-failed.json":
                        raise OSError(errno.ENOSPC, "SYNTHETIC-DIAGNOSTIC-ERROR")
                    return actual_write(path, value)

                existing_stages = set(self.root.glob(".recovery-incomplete-*"))
                with mock.patch.object(recovery, "_reopen", side_effect=original_error), mock.patch.object(core, "write_json", side_effect=blocked_write), self.assertRaises(recovery.RecoveryError) as caught:
                    recovery.recover_copy(case, self.root / ("unpublished-" + str(reject_marker)), report["snapshot_sha256"], "reopen")
                self.assertIs(caught.exception.__cause__, original_error)
                self.assertNotIn("SYNTHETIC-", str(caught.exception))
                self.assertIn("could not be saved", str(caught.exception))
                self.assertEqual(recovery.snapshot(case), before)
                stage, = set(self.root.glob(".recovery-incomplete-*")) - existing_stages
                marker_path = stage / ".recovery-failed.json"
                if reject_marker:
                    self.assertFalse(marker_path.exists())
                else:
                    marker = core.read_json(marker_path)
                    self.assertFalse(marker["diagnostic_saved"])
                    self.assertNotIn("diagnostic_path", marker)
                    self.assertEqual(marker["diagnostic_write_error_type"], "OSError")

    def test_crash_during_recovery_never_publishes_or_changes_original(self):
        case = self.crash("raw")
        before = recovery.snapshot(case)
        report = recovery.inspect_case(case)
        output = self.root / "never-published"
        script = 'import sys,os; from pathlib import Path; sys.path.insert(0,sys.argv[1]); import case_recovery as r; r._reopen=lambda *args: os._exit(79); r.recover_copy(Path(sys.argv[2]),Path(sys.argv[3]),sys.argv[4],"finish")'
        result = subprocess.run([sys.executable, "-B", "-c", script, str(SCRIPTS), str(case), str(output), report["snapshot_sha256"]], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 79, result.stderr)
        self.assertFalse(output.exists())
        self.assertEqual(recovery.snapshot(case), before)
        self.assertTrue(list(self.root.glob(".recovery-incomplete-*/.case.lock")))

    def test_symlink_or_reparse_case_entries_are_rejected(self):
        case = self.case()
        link = case / "work/link"
        try:
            link.symlink_to(self.source, target_is_directory=True)
        except OSError:
            if os.name != "nt":
                self.skipTest("Host cannot create a test link")
            quote = lambda text: "'" + str(text).replace("'", "''") + "'"
            command = "New-Item -ItemType Junction -Path " + quote(link) + " -Value " + quote(self.source) + " -ErrorAction Stop | Out-Null"
            result = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", command], capture_output=True, text=True)
            if result.returncode:
                self.skipTest("Host cannot create a test junction")
        with self.assertRaises(core.CaseError):
            recovery.inspect_case(case)

    def test_cli_inspection_is_json_and_never_exposes_raw_capture(self):
        case = self.crash("raw")
        result = subprocess.run([sys.executable, "-B", str(SCRIPTS / "case_recovery.py"), "inspect", "--case", str(case)], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("finish", json.loads(result.stdout)["candidate_actions"])
        self.assertNotIn("SYNTHETIC-SECRET", result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
