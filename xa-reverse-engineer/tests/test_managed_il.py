import importlib.util
import json
import os
import sys
from pathlib import Path
import tempfile
import unittest
import uuid
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "managed_il.py"
SPEC = importlib.util.spec_from_file_location("test_managed_il_module", SCRIPT)
managed = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(managed)


@unittest.skipUnless(os.environ.get("XA_RE_TOKEN_IL_PROJECT") and os.environ.get("XA_RE_TOKEN_IL_FIXTURE"), "Requires captured authored TokenIL build and owned fixture; never builds imported projects")
class ManagedIlRuntime(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.project = Path(os.environ["XA_RE_TOKEN_IL_PROJECT"])
        cls.target = Path(os.environ["XA_RE_TOKEN_IL_FIXTURE"])
        cls.dotnet = Path(os.environ.get("XA_RE_DOTNET", r"C:\Program Files\dotnet\dotnet.exe"))
        cls.root = Path(os.environ.get("XA_RE_TOKEN_IL_TEST_ROOT", tempfile.gettempdir())) / ("token-il-tests-" + uuid.uuid4().hex)
        cls.root.mkdir(parents=True, exist_ok=False)
        cls.digest = managed.core.sha256_file(cls.target)
        result = managed.run(cls.project, cls.dotnet, cls.target, cls.digest, cls.root / "inventory", inventory=True)
        if result["state"] != "succeeded":
            raise AssertionError(result)
        cls.rows = [json.loads(row) for row in (cls.root / "inventory" / "token-il.stdout.bin").read_text().splitlines()]

    def tokens(self, name):
        return [row["token"] for row in self.rows[1:] if row["name"] == name]

    def invoke(self, name, tokens, digest=None, target=None):
        destination = self.root / name
        result = managed.run(self.project, self.dotnet, target or self.target, digest or self.digest, destination, tokens)
        receipt = json.loads((destination / "token-il.invocation.json.bin").read_text())
        output = (destination / "token-il.stdout.bin").read_text()
        return result, receipt, output

    def test_inventory_accounts_for_every_method(self):
        self.assertEqual(self.rows[0]["method_count"], len(self.rows) - 1)
        self.assertEqual(self.rows[0]["artifact_sha256"], self.digest)
        self.assertEqual(len({row["token"] for row in self.rows[1:]}), len(self.rows) - 1)

    def test_incomplete_exit_three_capture_is_not_no_body_success(self):
        original = managed.invocation.capture_command
        child = "import time; time.sleep(0.5)"
        code = "import subprocess,sys; subprocess.Popen([sys.executable,'-B','-c'," + repr(child) + "]); sys.exit(3)"
        def incomplete(argv, cwd, directory, stem, timeout, **kwargs):
            return original([sys.executable, "-B", "-c", code], cwd, directory, stem, 0.15, **kwargs)
        with mock.patch.object(managed.invocation, "capture_command", side_effect=incomplete):
            result, receipt, _ = self.invoke("incomplete-exit3", self.tokens("Absent"))
        self.assertEqual(receipt["status"], "timed_out")
        self.assertEqual(receipt["returncode"], 3)
        self.assertEqual(result["state"], "failed")

    def test_selected_exception_regions_are_retained(self):
        result, receipt, output = self.invoke("exception-regions", self.tokens("Transform"))
        self.assertEqual(result["state"], "succeeded")
        self.assertIn(".try", output)
        self.assertIn("catch", output)
        self.assertIn("finally", output)
        self.assertIn("mul.ovf", output)
        self.assertIn("completed_methods=1", output)
        self.assertEqual(receipt["status"], "succeeded")
        self.assertIn(self.digest, output)
        self.assertNotIn("Duplicate (", output)

    def test_exact_overload_tokens_remain_distinct_in_one_run(self):
        tokens = self.tokens("Duplicate")
        self.assertEqual(len(tokens), 2)
        result, receipt, output = self.invoke("overloads", tokens)
        self.assertEqual(result["state"], "succeeded")
        self.assertIn("integer-value:", output)
        self.assertIn("string-value:", output)
        for token in tokens:
            self.assertIn("token=" + token, output)
        self.assertIn("completed_methods=2", output)

    def test_no_body_cannot_report_body_success(self):
        for name in ("Absent", "NativeDeclaration"):
            result, receipt, output = self.invoke(name, self.tokens(name))
            self.assertEqual(result["state"], "degraded")
            self.assertEqual(receipt["returncode"], 3)
            self.assertIn("body_status=no_managed_body", output)

    def test_missing_method_is_failed_without_full_assembly_fallback(self):
        result, receipt, output = self.invoke("missing-method", ["0x06FFFFFF"])
        self.assertEqual(result["state"], "failed")
        self.assertEqual(receipt["returncode"], 2)
        self.assertEqual(output, "")

    def test_wrong_artifact_hash_cannot_select_same_token(self):
        result, receipt, output = self.invoke("wrong-hash", self.tokens("Transform"), "0" * 64)
        self.assertEqual(result["state"], "failed")
        self.assertEqual(output, "")
        self.assertEqual(receipt["returncode"], 2)

    def test_wrong_kind_zero_and_duplicate_tokens_rejected(self):
        for index, tokens in enumerate((["0x04000001"], ["0x06000000"], ["0x06000001", "0x06000001"])):
            with self.assertRaises(managed.core.CaseError):
                managed.run(self.project, self.dotnet, self.target, self.digest, self.root / f"rejected-{index}", tokens)

    def test_malformed_metadata_is_failed(self):
        inputs = self.root / "malformed-inputs"
        inputs.mkdir()
        target = inputs / "broken.dll"
        target.write_bytes(b"not a managed artifact")
        result, receipt, output = self.invoke("malformed-result", ["0x06000001"], managed.core.sha256_file(target), target)
        self.assertEqual(result["state"], "failed")
        self.assertEqual(receipt["returncode"], 2)
        self.assertEqual(output, "")

    def test_existing_invocation_is_preserved(self):
        destination = self.root / "already-used"
        destination.mkdir()
        marker = destination / "partial.bin"
        marker.write_bytes(b"preserve")
        with self.assertRaises(FileExistsError):
            managed.run(self.project, self.dotnet, self.target, self.digest, destination, self.tokens("Transform"))
        self.assertEqual(marker.read_bytes(), b"preserve")

    def test_build_generation_cannot_be_rebuilt_in_place(self):
        before = managed.invocation.path_identity(self.project / "artifacts")
        with self.assertRaises(FileExistsError):
            managed.build(self.project, self.dotnet)
        self.assertEqual(managed.invocation.path_identity(self.project / "artifacts"), before)


if __name__ == "__main__":
    unittest.main()
