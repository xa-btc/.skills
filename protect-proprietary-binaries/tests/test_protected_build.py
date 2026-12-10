from __future__ import annotations

import contextlib
import copy
import io
import json
import os
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest.mock import patch


SKILL_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_ROOT / "scripts"))

import protected_build  # noqa: E402


PRIVATE_SAMPLE = "PRIVATE_LITERAL_SAMPLE_42"


HELPER_SOURCE = textwrap.dedent(
    f"""
    import hashlib
    import json
    import os
    import stat
    import sys
    import time
    import zipfile
    from datetime import datetime, timezone
    from pathlib import Path

    op = sys.argv[1]
    args = sys.argv[2:]

    if op == "sleep":
        time.sleep(float(args[0]))
    elif op == "compile":
        path = Path(args[0])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"UNPROTECTED-{PRIVATE_SAMPLE}")
    elif op == "protect":
        source, target, mode = Path(args[0]), Path(args[1]), args[2]
        target.parent.mkdir(parents=True, exist_ok=True)
        if mode == "same":
            target.write_bytes(source.read_bytes())
        elif mode == "leak":
            target.write_bytes(b"PROTECTED-{PRIVATE_SAMPLE}")
        else:
            target.write_bytes(b"PROTECTED-BINARY-CONTENT")
    elif op == "archive":
        receipt, profile_id = Path(args[0]), args[1]
        receipt.parent.mkdir(parents=True, exist_ok=True)
        receipt.write_text(json.dumps({{
            "schema_version": 1,
            "profile_id": profile_id,
            "created_utc": datetime.now(timezone.utc).isoformat(),
            "archive_reference": "restricted-store://fixture",
            "archived_map_count": 1,
            "map_sha256": [hashlib.sha256(b"fixture-map").hexdigest()]
        }}), encoding="utf-8")
    elif op == "package":
        protected, package, mode, unprotected = Path(args[0]), Path(args[1]), args[2], Path(args[3])
        package.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(package, "w", compression=zipfile.ZIP_STORED) as archive:
            archive.writestr("Project/Project.dll", protected.read_bytes())
            archive.writestr("Project/LICENSE.txt", b"fixture license notice")
            if mode == "extra_source":
                archive.writestr("Project/leak.py", b"print('source leak')")
            if mode == "unprotected_duplicate":
                archive.writestr("Project/duplicate.bin", unprotected.read_bytes())
            if mode == "symlink":
                link = zipfile.ZipInfo("Project/link.bin")
                link.create_system = 3
                link.external_attr = (stat.S_IFLNK | 0o777) << 16
                archive.writestr(link, b"Project/Project.dll")
            if mode == "comment_leak":
                archive.comment = b"COMMENT-{PRIVATE_SAMPLE}-END"
    elif op == "capture_env":
        output, allowed_name, blocked_name = Path(args[0]), args[1], args[2]
        output.write_text(json.dumps({{
            "allowed": os.environ.get(allowed_name),
            "blocked_present": blocked_name in os.environ
        }}), encoding="utf-8")
    """
)


class ProtectedBuildTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.project = self.base / "project"
        self.project.mkdir()
        (self.project / "docs").mkdir()
        (self.project / "docs" / "encryption.md").write_text("fixture license review\n", encoding="utf-8")
        (self.project / "xapr").mkdir()
        (self.project / "xapr" / "protector-config.xml").write_text("<fixture />\n", encoding="utf-8")
        self.helper = self.project / "fixture_helper.py"
        self.helper.write_text(HELPER_SOURCE, encoding="utf-8")
        self.profile_path = self.project / "protection-profile.json"
        self.probe_path = self.base / "private-probes.json"

    def tearDown(self) -> None:
        self.temp.cleanup()

    def command(self, operation: str, *arguments: str) -> dict[str, object]:
        return {
            "argv": [sys.executable, str(self.helper), operation, *arguments],
            "cwd": ".",
            "timeout_seconds": 30,
        }

    def profile(self, protect_mode: str = "normal", package_mode: str = "normal") -> dict[str, object]:
        commands = {
            "restore": self.command("noop"),
            "compile": self.command("compile", "{unprotected}"),
            "pre_test": self.command("noop"),
            "protect": self.command("protect", "{unprotected}", "{protected}", protect_mode),
            "archive_maps": self.command("archive", "{project_root}/artifacts/evidence/map-receipt.json", "fixture-profile-v1"),
            "post_test": self.command("noop"),
            "package": self.command("package", "{protected}", "{package}", package_mode, "{unprotected}"),
            "release_verify": self.command("noop"),
        }
        allowed = ["Project/Project.dll", "Project/LICENSE.txt"]
        if package_mode == "extra_source":
            allowed.append("Project/leak.py")
        if package_mode == "unprotected_duplicate":
            allowed.append("Project/duplicate.bin")
        if package_mode == "symlink":
            allowed.append("Project/link.bin")
        return {
            "schema_version": 1,
            "profile_id": "fixture-profile-v1",
            "protection_model": "client_obfuscation",
            "project_root": ".",
            "environment": {"required": [], "optional": [], "secret": []},
            "artifacts": {
                "unprotected": "artifacts/unprotected/Project.dll",
                "protected": "artifacts/protected/Project.dll",
                "package": "artifacts/release/Project.zip",
                "evidence": "artifacts/evidence/protected-build.json",
            },
            "package": {
                "protected_entry": "Project/Project.dll",
                "allowed_entries": allowed,
                "required_notice_entries": ["Project/LICENSE.txt"],
                "forbidden_globs": [],
            },
            "private_probes": {"path_environment_variable": "PROTECTION_PRIVATE_PROBES_FILE"},
            "license_review": {"status": "passed", "evidence": "docs/encryption.md"},
            "map_archive": {"required": True, "receipt": "artifacts/evidence/map-receipt.json"},
            "signing": {"required": False},
            "private_inputs": ["xapr/protector-config.xml"],
            "commands": commands,
        }

    def write_profile(self, profile: dict[str, object]) -> None:
        self.profile_path.write_text(json.dumps(profile, indent=2), encoding="utf-8")

    def write_probes(self, *classes: str) -> None:
        probes = []
        for classification in classes:
            if classification == "key_material":
                probes.append({"class": classification, "encoding": "hex", "value": "00112233445566778899aabbccddeeff"})
            else:
                probes.append({"class": classification, "encoding": "utf8", "value": PRIVATE_SAMPLE})
        self.probe_path.write_text(json.dumps({"schema_version": 1, "probes": probes}), encoding="utf-8")

    def run_profile(self, profile: dict[str, object], *probe_classes: str, authorize_signing: bool = False) -> tuple[int, str, str]:
        self.write_profile(profile)
        self.write_probes(*probe_classes)
        stdout = io.StringIO()
        stderr = io.StringIO()
        with patch.dict(os.environ, {"PROTECTION_PRIVATE_PROBES_FILE": str(self.probe_path)}, clear=False):
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                result = protected_build.execute(self.profile_path, authorize_signing, validate_only=False)
        return result, stdout.getvalue(), stderr.getvalue()

    def test_client_obfuscation_pipeline_passes_with_bounded_claim(self) -> None:
        result, stdout, stderr = self.run_profile(self.profile(), "literal")
        self.assertEqual(0, result)
        self.assertEqual("", stderr)
        self.assertNotIn(PRIVATE_SAMPLE, stdout)
        evidence = json.loads((self.project / "artifacts/evidence/protected-build.json").read_text(encoding="utf-8"))
        self.assertEqual("protected build verified offline", evidence["status"])
        self.assertEqual("pending", evidence["runtime_acceptance"])
        self.assertFalse(evidence["release_artifact_confirmed"])
        self.assertTrue(evidence["verifications"]["package"]["exact_inventory"])

    def test_offline_aead_requires_and_runs_decrypt_and_tamper_checks(self) -> None:
        profile = self.profile()
        profile["protection_model"] = "offline_aead"
        commands = profile["commands"]
        commands["encrypt"] = self.command("noop")
        commands["authorized_decrypt"] = self.command("noop")
        commands["tamper_reject"] = self.command("noop")
        result, _, _ = self.run_profile(profile, "plaintext", "key_material")
        self.assertEqual(0, result)
        evidence = json.loads((self.project / "artifacts/evidence/protected-build.json").read_text(encoding="utf-8"))
        passed = {item["name"] for item in evidence["stages"] if item["status"] == "passed"}
        self.assertTrue({"encrypt", "authorized_decrypt", "tamper_reject"}.issubset(passed))

    def test_offline_aead_profile_fails_without_required_checks(self) -> None:
        profile = self.profile()
        profile["protection_model"] = "offline_aead"
        self.write_profile(profile)
        with self.assertRaisesRegex(protected_build.RunnerError, "offline_aead requires"):
            protected_build.validate_profile(self.profile_path, False)

    def test_byte_identical_protected_artifact_fails_closed(self) -> None:
        with self.assertRaisesRegex(protected_build.RunnerError, "byte-identical"):
            self.run_profile(self.profile(protect_mode="same"), "literal")
        evidence = json.loads((self.project / "artifacts/evidence/protected-build.json").read_text(encoding="utf-8"))
        self.assertFalse(evidence["success"])
        self.assertEqual("source integrated", evidence["status"])

    def test_private_probe_match_is_suppressed(self) -> None:
        with self.assertRaises(protected_build.RunnerError) as caught:
            self.run_profile(self.profile(protect_mode="leak"), "literal")
        self.assertNotIn(PRIVATE_SAMPLE, str(caught.exception))
        evidence_text = (self.project / "artifacts/evidence/protected-build.json").read_text(encoding="utf-8")
        self.assertNotIn(PRIVATE_SAMPLE, evidence_text)

    def test_allowlisted_source_file_is_still_rejected(self) -> None:
        with self.assertRaisesRegex(protected_build.RunnerError, "forbidden source"):
            self.run_profile(self.profile(package_mode="extra_source"), "literal")

    def test_unprotected_duplicate_in_package_is_rejected(self) -> None:
        with self.assertRaisesRegex(protected_build.RunnerError, "unprotected artifact duplicate"):
            self.run_profile(self.profile(package_mode="unprotected_duplicate"), "literal")

    def test_symbolic_link_package_member_is_rejected(self) -> None:
        with self.assertRaisesRegex(protected_build.RunnerError, "symbolic link"):
            self.run_profile(self.profile(package_mode="symlink"), "literal")

    def test_unchanged_preexisting_artifacts_are_rejected(self) -> None:
        profile = self.profile()
        unprotected = self.project / "artifacts/unprotected/Project.dll"
        protected = self.project / "artifacts/protected/Project.dll"
        package = self.project / "artifacts/release/Project.zip"
        unprotected.parent.mkdir(parents=True)
        protected.parent.mkdir(parents=True)
        package.parent.mkdir(parents=True)
        unprotected.write_bytes(b"STALE-UNPROTECTED")
        protected.write_bytes(b"STALE-PROTECTED")
        package.write_bytes(b"STALE-PACKAGE")
        profile["commands"]["compile"] = self.command("noop")
        profile["commands"]["protect"] = self.command("noop")
        profile["commands"]["package"] = self.command("noop")
        with self.assertRaisesRegex(protected_build.RunnerError, "unchanged from the pre-run"):
            self.run_profile(profile, "literal")

    def test_required_signing_needs_explicit_authorization(self) -> None:
        profile = self.profile()
        profile["signing"]["required"] = True
        profile["commands"]["sign"] = self.command("noop")
        profile["commands"]["signature_verify"] = self.command("noop")
        self.write_profile(profile)
        with self.assertRaisesRegex(protected_build.RunnerError, "lacks explicit"):
            protected_build.validate_profile(self.profile_path, False)

    def test_optional_signing_is_recorded_as_skipped_without_authority(self) -> None:
        profile = self.profile()
        profile["commands"]["sign"] = self.command("noop")
        profile["commands"]["signature_verify"] = self.command("noop")
        result, _, _ = self.run_profile(profile, "literal")
        self.assertEqual(0, result)
        evidence = json.loads((self.project / "artifacts/evidence/protected-build.json").read_text(encoding="utf-8"))
        skipped = {item["name"] for item in evidence["stages"] if item["status"] == "skipped_not_authorized"}
        self.assertEqual({"sign", "signature_verify"}, skipped)

    def test_publish_command_and_inline_secret_argument_are_rejected(self) -> None:
        publish_profile = self.profile()
        publish_profile["commands"]["package"] = {"argv": ["git", "push"], "cwd": "."}
        self.write_profile(publish_profile)
        with self.assertRaisesRegex(protected_build.RunnerError, "prohibited"):
            protected_build.validate_profile(self.profile_path, False)

        secret_profile = self.profile()
        secret_profile["commands"]["protect"]["argv"].extend(["--token", "not-a-real-token"])
        self.write_profile(secret_profile)
        with self.assertRaisesRegex(protected_build.RunnerError, "secret-bearing option"):
            protected_build.validate_profile(self.profile_path, False)

    def test_validate_only_does_not_require_runtime_secrets_or_probe_file(self) -> None:
        profile = self.profile()
        profile["environment"] = {
            "required": ["FIXTURE_RUNTIME_SECRET"],
            "optional": [],
            "secret": ["FIXTURE_RUNTIME_SECRET"],
        }
        self.write_profile(profile)
        with patch.dict(os.environ, {}, clear=True):
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                result = protected_build.execute(self.profile_path, False, validate_only=True)
        self.assertEqual(0, result)
        self.assertIn("PROFILE_VALIDATION=PASS", stdout.getvalue())

    def test_child_environment_is_restricted_to_the_allowlist(self) -> None:
        output = self.project / "captured-environment.json"
        command = {
            "argv": [
                sys.executable,
                str(self.helper),
                "capture_env",
                str(output),
                "FIXTURE_ALLOWED_ENV",
                "FIXTURE_BLOCKED_ENV",
            ],
            "cwd": self.project,
            "timeout_seconds": 30,
            "required_environment": ["FIXTURE_ALLOWED_ENV"],
        }
        with patch.dict(
            os.environ,
            {"FIXTURE_ALLOWED_ENV": "allowed-value", "FIXTURE_BLOCKED_ENV": "must-not-pass"},
            clear=False,
        ):
            result = protected_build.run_command(
                "environment_fixture",
                command,
                {},
                {"FIXTURE_ALLOWED_ENV"},
            )
        captured = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual("passed", result["status"])
        self.assertEqual("allowed-value", captured["allowed"])
        self.assertFalse(captured["blocked_present"])

    def test_profile_rejects_unknown_fields_and_project_local_probe_file(self) -> None:
        profile = self.profile()
        profile["password"] = "not-a-real-password"
        self.write_profile(profile)
        with self.assertRaisesRegex(protected_build.RunnerError, "unsupported fields"):
            protected_build.validate_profile(self.profile_path, False)

        profile = self.profile()
        self.write_profile(profile)
        local_probe = self.project / "private-probes.json"
        local_probe.write_text(json.dumps({"schema_version": 1, "probes": []}), encoding="utf-8")
        with patch.dict(os.environ, {"PROTECTION_PRIVATE_PROBES_FILE": str(local_probe)}, clear=False):
            with self.assertRaisesRegex(protected_build.RunnerError, "outside the project root"):
                protected_build.load_probes("PROTECTION_PRIVATE_PROBES_FILE", self.project, {"literal"})

    def test_profile_rejects_unresolved_template_placeholders(self) -> None:
        profile = self.profile()
        profile["profile_id"] = "replace-with-real-profile-id"
        self.write_profile(profile)
        with self.assertRaisesRegex(protected_build.RunnerError, "template placeholders"):
            protected_build.validate_profile(self.profile_path, False)

    def test_main_validate_only_uses_the_safe_cli_path(self) -> None:
        profile = self.profile()
        self.write_profile(profile)
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            result = protected_build.main(["--profile", str(self.profile_path), "--validate-only"])
        self.assertEqual(0, result)
        self.assertEqual("", stderr.getvalue())
        self.assertIn("PROTECTED_BUILD_STATUS=design only", stdout.getvalue())

    def test_shell_abbreviations_and_transfer_commands_are_forbidden(self) -> None:
        forbidden = [
            ["powershell.exe", "-NoProfile", "-enc", "ZQBjAGgAbwA="],
            ["powershell", "-En", "ZQBjAGgAbwA="],
            ["pwsh.exe", "-com", "Get-Date"],
            ["pwsh", "-CommandWithArgs", "Get-Date"],
            ["powershell.exe", "-e", "ZQBjAGgAbwA="],
            ["cmd.exe", "/r", "echo hi"],
            ["curl", "https://release.example.invalid/upload"],
            ["wget", "https://release.example.invalid/file"],
            ["rsync", "artifact.dll", "host:/srv/"],
            ["ssh", "host", "deploy"],
            ["wsl", "ls"],
        ]
        for argv in forbidden:
            with self.subTest(argv=" ".join(argv[:2])):
                self.assertTrue(protected_build.command_is_forbidden(argv))
        allowed = [
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "build.ps1"],
            ["dotnet", "build", "-c", "Release"],
            ["signtool", "sign", "/fd", "SHA256", "artifact.dll"],
            ["python", str(self.helper), "noop"],
        ]
        for argv in allowed:
            with self.subTest(argv=" ".join(argv[:2])):
                self.assertFalse(protected_build.command_is_forbidden(argv))

    def test_project_paths_reject_absolute_rooted_and_drive_relative_forms(self) -> None:
        cases = [str(self.base / "outside.dll"), "/evil.dll"]
        if os.name == "nt":
            cases.extend(["C:evil.dll", "\\evil.dll"])
        for raw in cases:
            with self.subTest(raw=raw):
                with self.assertRaisesRegex(protected_build.RunnerError, "must be relative"):
                    protected_build.resolve_inside(self.project, raw, "artifacts.protected")

    def test_map_receipt_with_undeclared_fields_is_rejected(self) -> None:
        receipt = self.base / "receipt.json"
        receipt.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "profile_id": "fixture-profile-v1",
                    "created_utc": "2026-08-04T00:00:00+00:00",
                    "archive_reference": "restricted-store://fixture",
                    "archived_map_count": 1,
                    "map_sha256": ["0" * 64],
                    "map_names": ["Namespace.Renamed.map"],
                }
            ),
            encoding="utf-8",
        )
        with self.assertRaisesRegex(protected_build.RunnerError, "unsupported fields"):
            protected_build.validate_map_receipt(receipt, "fixture-profile-v1")

    def test_probe_split_across_stream_chunks_is_detected(self) -> None:
        probe = protected_build.Probe("literal", b"BOUNDARY_PROBE_VALUE")
        payload = b"A" * (1024 * 1024 - 8) + probe.value + b"B" * 32
        found = protected_build.scan_stream(io.BytesIO(payload), [probe])
        self.assertEqual({0}, found)

    def test_probe_hidden_in_zip_comment_is_rejected(self) -> None:
        with self.assertRaisesRegex(protected_build.RunnerError, "contains one or more private probes"):
            self.run_profile(self.profile(package_mode="comment_leak"), "literal")

    def test_stage_timeout_fails_closed_without_echoing_the_command(self) -> None:
        profile = self.profile()
        slow = self.command("sleep", "30")
        slow["timeout_seconds"] = 1
        profile["commands"]["restore"] = slow
        with self.assertRaises(protected_build.RunnerError) as caught:
            self.run_profile(profile, "literal")
        message = str(caught.exception)
        self.assertIn("exceeded its timeout", message)
        self.assertNotIn("sleep", message)
        self.assertNotIn(str(self.helper), message)

    def test_secret_environment_value_in_argv_is_rejected_without_echo(self) -> None:
        secret_value = "fixture-secret-value-1234567890"
        profile = self.profile()
        profile["environment"] = {
            "required": ["FIXTURE_SECRET_TOKEN"],
            "optional": [],
            "secret": ["FIXTURE_SECRET_TOKEN"],
        }
        profile["commands"]["protect"]["argv"].append("--endpoint=" + secret_value)
        self.write_profile(profile)
        with patch.dict(os.environ, {"FIXTURE_SECRET_TOKEN": secret_value}, clear=False):
            with self.assertRaises(protected_build.RunnerError) as caught:
                protected_build.validate_profile(self.profile_path, False)
        message = str(caught.exception)
        self.assertIn("secret environment value", message)
        self.assertNotIn(secret_value, message)

    def test_probe_path_variable_cannot_enter_the_child_environment_allowlist(self) -> None:
        for bucket in ("required", "optional"):
            with self.subTest(bucket=bucket):
                profile = self.profile()
                environment = {"required": [], "optional": [], "secret": []}
                environment[bucket] = ["PROTECTION_PRIVATE_PROBES_FILE"]
                profile["environment"] = environment
                self.write_profile(profile)
                self.write_probes("literal")
                with patch.dict(os.environ, {"PROTECTION_PRIVATE_PROBES_FILE": str(self.probe_path)}, clear=False):
                    with self.assertRaises(protected_build.RunnerError) as caught:
                        protected_build.validate_profile(self.profile_path, False)
                message = str(caught.exception)
                self.assertIn("private probe path variable", message)
                self.assertNotIn(str(self.probe_path), message)
                self.assertNotIn("PROTECTION_PRIVATE_PROBES_FILE", message)

    def test_blocked_evidence_write_does_not_mask_the_original_failure(self) -> None:
        profile = self.profile(protect_mode="same")
        profile["artifacts"]["evidence"] = "artifacts/evidence-blocked/protected-build.json"
        blocker = self.project / "artifacts" / "evidence-blocked"
        blocker.parent.mkdir(parents=True, exist_ok=True)
        blocker.write_bytes(b"not a directory")
        with self.assertRaisesRegex(protected_build.RunnerError, "byte-identical"):
            self.run_profile(profile, "literal")


if __name__ == "__main__":
    unittest.main()
