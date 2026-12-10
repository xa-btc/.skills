"""Observable process, retention and identity contracts; authored Python children."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "invocation.py"
SPEC = importlib.util.spec_from_file_location("invocation_tests", SCRIPT)
capture = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(capture)


class InvocationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def run_code(self, code, name="command", **kwargs):
        return capture.capture_command([sys.executable, "-B", "-c", code], self.root, self.root, name, 10, **kwargs)

    def test_binary_streams_identity_nonzero_and_exclusive_generation(self):
        result = self.run_code("import sys; sys.stdout.buffer.write(b'\\x00\\xff'); sys.stderr.write('diagnostic'); sys.exit(7)")
        self.assertEqual("failed", result["status"])
        self.assertEqual(7, result["returncode"])
        self.assertEqual(b"\x00\xff", (self.root / result["stdout"]).read_bytes())
        self.assertEqual(result["streams"]["stdout"], capture.file_identity(self.root / result["stdout"]))
        self.assertEqual(result, json.loads((self.root / result["receipt"]).read_text()))
        for key in ("started_utc", "finished_utc", "duration_seconds", "executable", "cwd", "environment"):
            self.assertIn(key, result)
        before = (self.root / result["receipt"]).read_bytes()
        with self.assertRaises(Exception):
            self.run_code("print('replacement')")
        self.assertEqual(before, (self.root / result["receipt"]).read_bytes())

    def test_missing_launcher_and_missing_declared_input_are_recorded(self):
        absent = capture.capture_command([str(self.root / "absent.exe")], self.root, self.root, "absent", 2)
        self.assertEqual("launch_error", absent["status"])
        self.assertIsNone(absent["returncode"])
        existing = self.root / "existing.input"
        existing.write_bytes(b"original")
        missing = self.run_code("raise Exception('must not run')", "missing", inputs=[existing, self.root / "missing.input"])
        self.assertEqual("launch_error", missing["status"])
        self.assertNotIn("pid", missing)
        self.assertEqual([capture.file_identity(existing)], missing["declared_inputs"])
        self.assertEqual(2, len(missing["requested_inputs"]))

    def test_inherited_writer_is_drained_before_stream_identity_is_final(self):
        child = "import sys,time; time.sleep(0.2); print('child-after-parent')"
        code = "import subprocess,sys; print('parent',flush=True); subprocess.Popen([sys.executable,'-B','-c'," + repr(child) + "])"
        result = self.run_code(code)
        self.assertEqual("succeeded", result["status"])
        self.assertEqual({"stdout": True, "stderr": True}, result["stream_eof"])
        self.assertIn(b"child-after-parent", (self.root / result["stdout"]).read_bytes())
        self.assertEqual(result["streams"]["stdout"], capture.file_identity(self.root / result["stdout"]))

    def test_allowlist_excludes_unrelated_secret_and_input_drift_fails(self):
        source = self.root / "source.txt"
        source.write_text("before")
        with mock.patch.dict(os.environ, {"UNRELATED_SECRET": "not-collected"}):
            result = self.run_code("from pathlib import Path; Path('source.txt').write_text('changed')", inputs=[source])
        self.assertNotIn("UNRELATED_SECRET", result["environment"])
        self.assertEqual("identity_failed", result["status"])
        self.assertEqual("changed_during_invocation", result["identity_errors"][0]["error"])

    def test_declared_outputs_are_hashed_and_missing_output_is_not_success(self):
        output = self.root / "generated.bin"
        result = self.run_code("from pathlib import Path; Path('generated.bin').write_bytes(b'output')", outputs=[output])
        self.assertEqual([capture.file_identity(output)], result["outputs"])
        missing = self.run_code("pass", "missing-output", outputs=iter([self.root / "absent-output"]))
        self.assertEqual("identity_failed", missing["status"])

    def test_fresh_api_directory_and_descriptive_cli_purpose_work(self):
        destination = self.root / "fresh" / "nested"
        result = capture.capture_command([sys.executable, "-B", "-c", "print('created')"], self.root, destination, "api", 10)
        self.assertEqual("succeeded", result["status"])
        self.assertEqual(result["core_helper"], capture.file_identity(Path(capture.core.__file__)))
        command = [sys.executable, "-B", str(SCRIPT), "--out", str(self.root / "cli"), "--cwd", str(self.root), "--purpose", "Inspect the selected authored tool", "--", sys.executable, "-B", "-c", "print('descriptive purpose')"]
        observed = self.run_code("import subprocess; subprocess.run(" + repr(command) + ",check=True)", "purpose-cli")
        self.assertEqual("succeeded", observed["status"])
        self.assertEqual("Inspect the selected authored tool", json.loads((self.root / "cli/purpose.json").read_text())["purpose"])

    def test_forced_recorder_death_leaves_known_incomplete_command_and_raw_bytes(self):
        runner = self.root / "runner.py"
        runner.write_text("import sys\nfrom pathlib import Path\nsys.path.insert(0, sys.argv[1])\nimport invocation\nroot=Path(sys.argv[2])\ninvocation.capture_command([sys.executable,'-B','-c',\"import sys,time; sys.stdout.write('partial'); sys.stdout.flush(); time.sleep(30)\"],root,root,'death',60)\n")
        diagnostics = (self.root / "runner.stderr").open("wb")
        self.addCleanup(diagnostics.close)
        process = subprocess.Popen([sys.executable, "-B", str(runner), str(SCRIPT.parent), str(self.root)], stdout=subprocess.DEVNULL, stderr=diagnostics)
        record_path = self.root / "death.invocation.json.bin"
        try:
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    self.fail("Recorder exited before death boundary: " + (self.root / "runner.stderr").read_text(errors="replace") + (record_path.read_text() if record_path.exists() else "no receipt"))
                if record_path.exists() and (self.root / "death.stdout.bin").exists():
                    try:
                        record = json.loads(record_path.read_text())
                        if "pid" in record and (self.root / "death.stdout.bin").read_bytes() == b"partial":
                            break
                    except json.JSONDecodeError:
                        pass
                time.sleep(0.02)
            else:
                self.fail("Recorder did not reach the live boundary")
            process.kill()
            process.wait(timeout=5)
            saved = json.loads(record_path.read_text())
            self.assertEqual("running", saved["status"])
            self.assertFalse(saved["completed"])
            self.assertIsNone(saved["returncode"])
            self.assertEqual(b"partial", (self.root / saved["stdout"]).read_bytes())
            self.assertIn("executable", saved)
            self.assertIn("started_utc", saved)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)
            if record_path.exists():
                saved = json.loads(record_path.read_text())
                if "pid" in saved:
                    # This PID belongs to the still-live authored sleeper observed above.
                    try:
                        os.kill(saved["pid"], 9)
                    except OSError:
                        pass
                    time.sleep(0.05)


if __name__ == "__main__":
    unittest.main()
