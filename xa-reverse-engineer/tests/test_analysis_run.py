"""Behavioral receipt/fallback tests; fake engine outputs and authored Python only."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "analysis_run.py"
SPEC = importlib.util.spec_from_file_location("analysis_run_tests", SCRIPT)
adapter = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(adapter)


class AnalysisRunTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "source"
        self.source.mkdir()
        self.target = self.source / "authored.dll"
        self.target.write_bytes(b"authored inert test bytes, not a PE")
        self.case = adapter.core.init_case(self.source, "Check static receipt behavior", self.root / "reviews")
        self.artifact = adapter.core.read_json(self.case / "index/artifacts.json")[0]["id"]
        self.tool = self.root / "ilspycmd.exe"
        self.tool.write_bytes(b"inert tool identity")
        self.host = self.root / "dotnet.exe"
        self.host.write_bytes(b"inert host identity")
        self.dist = self.root / "distribution"
        self.dist.mkdir()
        (self.dist / "ilspycmd.dll").write_bytes(b"inert dependency")
        self.runtime = self.root / "runtime"
        self.runtime.mkdir()
        (self.runtime / "coreclr.dll").write_bytes(b"inert runtime")
        self.refs = self.root / "references"
        self.refs.mkdir()
        (self.refs / "ref.dll").write_bytes(b"reference one")
        self.helper = self.root / "helper.py"
        self.helper.write_text("# authored helper", encoding="utf-8")
        self.config = self.root / "config.json"
        self.config.write_text("{}", encoding="utf-8")
        self.commands = []
        self.fail_csharp = False
        self.fail_il = False
        self.has_member = False

    def capture(self, argv, cwd, stem, timeout):
        argv = [str(value) for value in argv]
        self.commands.append(argv)
        code = 0
        err = b""
        if "--version" in argv:
            out = b"ilspycmd: 10.0.1.8346\nICSharpCode.Decompiler: 10.0.1.8346\n"
        elif "--help" in argv:
            out = b"--ilcode --type --list --referencepath --disable-updatecheck --ilspy-settingsfile"
            if self.has_member:
                out += b" --member"
        elif "--info" in argv:
            out = b"authored host info\n"
        elif "--ilcode" in argv:
            out = b"// whole-assembly IL\n.class A\n.class B\n"
            if self.fail_il:
                code, err = 1, b"authored IL parse failure\n"
        else:
            out = b"public class A {}\n"
            if self.fail_csharp:
                code, err = 1, b"authored decompiler failure: keep exact bytes \xff\n"
        stdout, stderr = cwd / (stem + ".stdout.bin"), cwd / (stem + ".stderr.bin")
        stdout.write_bytes(out)
        stderr.write_bytes(err)
        return {"argv": argv, "cwd": str(cwd), "stdout": stdout.name, "stderr": stderr.name,
                "status": "succeeded" if code == 0 else "failed", "returncode": code,
                "timeout_seconds": timeout, "duration_seconds": 0.001}

    def run_fixture(self, operation="csharp", **kwargs):
        options = dict(references=[self.refs], helpers=[self.helper], configs=[self.config])
        options.update(kwargs)
        with mock.patch.object(adapter, "_capture", side_effect=self.capture):
            result = adapter.run_analysis(self.case, self.artifact, self.tool, operation,
                                          self.dist, self.host, [self.runtime], **options)
        path = Path(result["receipt"])
        return result, path, adapter.core.read_json(path)

    def check(self, receipt, host_output=b"authored host info\n"):
        def capture(argv, cwd, stem, timeout):
            result = self.capture(argv, cwd, stem, timeout)
            (cwd / result["stdout"]).write_bytes(host_output)
            return result
        with mock.patch.object(adapter, "_capture", side_effect=capture):
            return adapter.check_run(self.case, receipt, self.host)

    def test_missing_member_falls_back_to_real_il_command_with_unresolved_scope(self):
        result, path, receipt = self.run_fixture(member="M:Authored.A.Foo(System.Int32)")
        self.assertEqual(result["state"], "degraded")
        self.assertNotIn("--member", self.commands[-1])
        self.assertIn("--ilcode", self.commands[-1])
        self.assertEqual(receipt["coverage"]["produced"], "whole_assembly_il")
        self.assertEqual(receipt["coverage"]["unresolved_selector"], "M:Authored.A.Foo(System.Int32)")
        self.assertFalse(receipt["coverage"]["requested_representation_recovered"])
        self.assertTrue(self.check(path)["fresh"])

    def test_csharp_failure_retained_before_successful_il_fallback(self):
        self.fail_csharp = True
        _, path, receipt = self.run_fixture(type_name="Authored.A")
        attempts = receipt["attempts"]
        self.assertEqual([row["status"] for row in attempts[-2:]], ["failed", "succeeded"])
        self.assertEqual((path.parent / attempts[-2]["stderr"]).read_bytes(), b"authored decompiler failure: keep exact bytes \xff\n")
        self.assertNotIn("--type", attempts[-1]["argv"])
        self.assertTrue(receipt["coverage"]["expanded_scope"])

    def test_failed_fallback_is_not_reusable_and_keeps_every_raw_stream(self):
        self.fail_csharp = self.fail_il = True
        result, path, receipt = self.run_fixture()
        self.assertEqual(result["state"], "failed")
        self.assertFalse(self.check(path)["fresh"])
        self.assertEqual(len(receipt["outputs"]), len(receipt["attempts"]) * 2)
        self.assertTrue(adapter.core.read_json(path.parent / "registration.json")["complete"])

    def test_referencepath_order_and_actual_settings_are_preserved(self):
        second = self.root / "references two"
        second.mkdir()
        _, _, receipt = self.run_fixture(references=[self.refs, second], settings=self.config)
        command = receipt["attempts"][-1]["argv"]
        self.assertEqual(command[2:6], ["--referencepath", str(self.refs), "--referencepath", str(second)])
        self.assertEqual(command[6:8], ["--ilspy-settingsfile", str(self.config)])
        self.assertTrue(any(row["role"] == "ilspy_settings" for row in receipt["dependencies"]))

    def test_mutating_any_declared_role_invalidates_reuse(self):
        _, path, _ = self.run_fixture()
        changes = [(self.target, "target"), (self.helper, "helper"), (self.config, "config"),
                   (self.refs / "ref.dll", "referencepath"), (self.dist / "ilspycmd.dll", "tool_distribution"),
                   (self.tool, "tool_executable"), (self.host, "runtime_host"),
                   (self.runtime / "coreclr.dll", "runtime_dependencies")]
        for file, role in changes:
            with self.subTest(role=role):
                old = file.read_bytes()
                file.write_bytes(old + b"changed")
                result = self.check(path)
                self.assertFalse(result["fresh"])
                self.assertIn(role, {row["role"] for row in result["issues"]})
                file.write_bytes(old)
        self.assertTrue(self.check(path)["fresh"])

    def test_added_dependency_and_empty_directory_invalidate_tree_membership(self):
        _, path, _ = self.run_fixture()
        added = self.refs / "new.dll"
        added.write_bytes(b"new resolution candidate")
        self.assertFalse(self.check(path)["fresh"])
        added.unlink()
        (self.dist / "new-runtime").mkdir()
        self.assertFalse(self.check(path)["fresh"])

    def test_runtime_resolution_drift_and_environment_drift_invalidate_reuse(self):
        _, path, _ = self.run_fixture()
        result = self.check(path, b"new runtime selected\n")
        self.assertIn("host_resolution", {row["role"] for row in result["issues"]})
        with mock.patch.dict(adapter.os.environ, {"DOTNET_ROLL_FORWARD": "Major"}):
            self.assertFalse(self.check(path)["fresh"])

    def test_output_corruption_and_added_output_are_detected(self):
        _, path, receipt = self.run_fixture()
        output = path.parent / receipt["outputs"][-1]["path"]
        original = output.read_bytes()
        output.write_bytes(original + b"corruption")
        self.assertFalse(self.check(path)["fresh"])
        output.write_bytes(original)
        (path.parent / "unexpected.bin").write_bytes(b"extra output")
        self.assertFalse(self.check(path)["fresh"])

    def test_mutated_effective_options_and_registered_receipt_are_detected(self):
        _, path, receipt = self.run_fixture()
        receipt["request"]["type"] = "Other.Type"
        adapter.core.write_json(path, receipt)
        reasons = {row["reason"] for row in self.check(path)["issues"]}
        self.assertIn("dependency_key_mismatch", reasons)
        self.assertIn("registered_receipt_changed", reasons)

    def test_output_overlap_refused_before_launch_or_run_creation(self):
        with mock.patch.object(adapter, "_capture") as capture:
            with self.assertRaisesRegex(adapter.core.CaseError, "overlaps"):
                adapter.run_analysis(self.case, self.artifact, self.tool, "il", self.dist,
                                     self.host, [self.runtime], dependencies=[self.root])
        capture.assert_not_called()
        self.assertFalse((self.case / "work/analysis").exists())

    def test_input_change_refused_before_engine_runs(self):
        self.target.write_bytes(b"changed target")
        with mock.patch.object(adapter, "_capture") as capture:
            with self.assertRaisesRegex(adapter.core.CaseError, "changed"):
                adapter.run_analysis(self.case, self.artifact, self.tool, "il", self.dist, self.host, [self.runtime])
        capture.assert_not_called()

    def test_other_original_source_change_requires_new_case_and_invalidates_reuse(self):
        _, path, _ = self.run_fixture()
        nested = self.source / "nested"
        nested.mkdir()
        (nested / "other.bin").write_bytes(b"new input in the original source scope")
        self.assertIn("case_source", {row["role"] for row in self.check(path)["issues"]})
        with mock.patch.object(adapter, "_capture") as capture:
            with self.assertRaisesRegex(adapter.core.CaseError, "source scope changed"):
                adapter.run_analysis(self.case, self.artifact, self.tool, "il", self.dist, self.host, [self.runtime])
        capture.assert_not_called()

    def test_imported_executable_cannot_be_selected_as_engine(self):
        target_exe = self.source / "imported.exe"
        target_exe.write_bytes(b"never execute this")
        self.case = adapter.core.init_case(self.source, "Check imported-tool refusal", self.root / "reviews")
        with self.assertRaisesRegex(adapter.core.CaseError, "imported target"):
            adapter.run_analysis(self.case, self.artifact, target_exe, "il", self.dist, self.host, [self.runtime])

    def test_interrupted_registration_can_resume_without_duplicate_evidence(self):
        _, path, _ = self.run_fixture(register=False)
        original = adapter.core.add_evidence
        calls = 0
        def stop_after_two(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 3:
                raise OSError("authored interrupted write")
            return original(*args, **kwargs)
        with mock.patch.object(adapter.core, "add_evidence", side_effect=stop_after_two):
            with self.assertRaises(OSError):
                adapter.register_run(self.case, path)
        self.assertFalse(adapter.core.read_json(path.parent / "registration.json")["complete"])
        result = adapter.register_run(self.case, path)
        repeated = adapter.register_run(self.case, path)
        self.assertEqual(result["evidence_ids"], repeated["evidence_ids"])
        self.assertTrue(adapter.core.validate_case(self.case)["valid"])

    def test_incomplete_or_interrupted_receipt_is_never_fresh_or_registered(self):
        _, path, receipt = self.run_fixture(register=False)
        receipt["state"] = "interrupted"
        adapter.core.write_json(path, receipt)
        self.assertFalse(self.check(path)["fresh"])
        with self.assertRaisesRegex(adapter.core.CaseError, "unfinished"):
            adapter.register_run(self.case, path)

    def test_subprocess_capture_preserves_bytes_nonzero_and_timeout(self):
        directory = self.root / "capture"
        directory.mkdir()
        result = adapter._capture([sys.executable, "-B", "-c", "import sys; sys.stdout.buffer.write(b'\\x00\\xff'); sys.stderr.write('authored failure'); sys.exit(7)"], directory, "failure", 5)
        self.assertEqual(result["returncode"], 7)
        self.assertEqual((directory / result["stdout"]).read_bytes(), b"\x00\xff")
        self.assertEqual((directory / result["stderr"]).read_bytes(), b"authored failure")
        # A fresh interpreter need not reach any output before this real deadline.
        result = adapter._capture([sys.executable, "-B", "-c", "import time; time.sleep(30)"], directory, "timeout", 0.2)
        self.assertEqual(result["status"], "timed_out")

    def _capture_with_ready_child(self, directory, stem, code, children, readiness_timeout=20):
        """Gate only real Popen return; run/communicate still enforce the timeout."""
        ready = directory / (stem + ".ready")
        self.assertFalse(ready.exists())
        real_popen = subprocess.Popen

        def reap(process):
            if process.poll() is None:
                process.kill()
            process.wait(timeout=5)
            for stream in (process.stdout, process.stderr):
                if stream is not None:
                    stream.close()

        def ready_popen(*args, **kwargs):
            process = real_popen(*args, **kwargs)
            children.append(process)
            deadline = time.monotonic() + readiness_timeout
            try:
                while not ready.exists():
                    if process.poll() is not None:
                        raise AssertionError("Authored child exited before readiness")
                    if time.monotonic() >= deadline:
                        raise AssertionError("Authored child did not establish readiness in the bounded startup window")
                    time.sleep(0.005)
                self.assertIsNone(process.poll(), "Authored child exited immediately after readiness")
                return process
            except BaseException:
                reap(process)
                raise

        try:
            # The marker is authored only after both real streams have flushed.
            # This tests emitted-byte preservation, not production wall duration.
            with mock.patch.object(adapter.subprocess, "Popen", side_effect=ready_popen):
                result = adapter._capture([sys.executable, "-B", "-c", code, ready], directory, stem, 0.2)
            self.assertEqual(len(children), 1)
            self.assertIsNotNone(children[0].poll(), "Capture returned while its child was still alive")
            return result
        finally:
            # Cleanup must also run on readiness errors and failed assertions.
            for process in children:
                reap(process)

    def test_subprocess_timeout_preserves_flushed_bytes_after_delayed_startup(self):
        directory = self.root / "ready-capture"
        directory.mkdir()
        children = []
        code = ("import sys,time; from pathlib import Path; time.sleep(0.35); "
                "sys.stdout.buffer.write(b'\\x00\\xffbefore timeout\\n'); sys.stdout.buffer.flush(); "
                "sys.stderr.buffer.write(b'known stderr\\xfe'); sys.stderr.buffer.flush(); "
                "Path(sys.argv[1]).write_bytes(b'ready'); time.sleep(30)")
        result = self._capture_with_ready_child(directory, "flushed", code, children)
        self.assertEqual(result["status"], "timed_out")
        self.assertEqual((directory / result["stdout"]).read_bytes(), b"\x00\xffbefore timeout\n")
        self.assertEqual((directory / result["stderr"]).read_bytes(), b"known stderr\xfe")
        self.assertIsNotNone(children[0].poll())

    def test_subprocess_readiness_timeout_fails_and_reaps_its_child(self):
        directory = self.root / "never-ready-capture"
        directory.mkdir()
        children = []
        with self.assertRaisesRegex(AssertionError, "bounded startup window"):
            self._capture_with_ready_child(directory, "never-ready", "import time; time.sleep(30)",
                                           children, readiness_timeout=0.05)
        self.assertEqual(len(children), 1)
        self.assertIsNotNone(children[0].poll())

    def test_subprocess_early_exit_before_readiness_fails_and_reaps_its_child(self):
        directory = self.root / "early-exit-capture"
        directory.mkdir()
        children = []
        with self.assertRaisesRegex(AssertionError, "exited before readiness"):
            self._capture_with_ready_child(directory, "early-exit", "import sys; sys.exit(9)", children)
        self.assertEqual(len(children), 1)
        self.assertEqual(children[0].returncode, 9)


if __name__ == "__main__":
    unittest.main()
