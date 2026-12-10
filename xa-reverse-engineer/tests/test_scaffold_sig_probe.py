from __future__ import annotations

import contextlib
import importlib.util
import io
import hashlib
import json
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock


SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = SKILL_ROOT / "scripts" / "scaffold_sig_probe.py"
SPEC = importlib.util.spec_from_file_location("scaffold_sig_probe", SCRIPT_PATH)
assert SPEC is not None and SPEC.loader is not None
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class ScaffoldSigProbeTests(unittest.TestCase):
    def run_main(self, *args: str) -> tuple[int, str, str]:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = MODULE.main(list(args))
        return code, stdout.getvalue(), stderr.getvalue()

    def test_parse_sdk_versions(self) -> None:
        rows = MODULE.parse_sdk_versions(
            "8.0.412 [C:\\dotnet\\sdk]\n"
            "10.0.100-preview.3 [C:\\dotnet\\sdk]\n"
            "not-an-sdk\n"
        )
        self.assertEqual([(8, 0), (10, 0)], [(major, minor) for major, minor, _ in rows])

    def test_active_skill_surfaces_are_install_relative(self) -> None:
        legacy = str(Path.home())
        active_files = [
            SKILL_ROOT / "SKILL.md",
            *sorted((SKILL_ROOT / "references").glob("*.md")),
            *sorted((SKILL_ROOT / "scripts").glob("*.py")),
            *sorted((SKILL_ROOT / "agents").glob("*.yaml")),
        ]
        offenders = [
            str(path.relative_to(SKILL_ROOT))
            for path in active_files
            if legacy in path.read_text(encoding="utf-8")
        ]
        self.assertEqual([], offenders)

    def test_skill_frontmatter_has_only_required_keys(self) -> None:
        text = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
        frontmatter = text.split("---", 2)[1]
        keys = [
            line.split(":", 1)[0]
            for line in frontmatter.splitlines()
            if line and not line.startswith((" ", "\t"))
        ]
        self.assertEqual(["name", "description"], keys)

    def test_sdk_preflight_requires_compatible_sdk(self) -> None:
        def supplied(text):
            def capture(argv, cwd, directory, stem, timeout):
                (directory / "stdout.bin").write_text(text, encoding="utf-8")
                return {"status": "succeeded", "stdout": "stdout.bin"}
            return capture
        with tempfile.TemporaryDirectory() as temporary:
            with mock.patch.object(MODULE.invocation, "capture_command", side_effect=supplied("")):
                with self.assertRaisesRegex(RuntimeError, "no .NET SDK"):
                    MODULE.check_dotnet_sdk("dotnet", "net10.0", Path(temporary) / "missing")
            with mock.patch.object(MODULE.invocation, "capture_command", side_effect=supplied("8.0.412 [C:\\dotnet\\sdk]\n10.0.100 [C:\\dotnet\\sdk]\n")):
                self.assertEqual(["10.0.100 [C:\\dotnet\\sdk]"], MODULE.check_dotnet_sdk("dotnet", "net10.0", Path(temporary) / "present"))

    def test_preflight_failure_writes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            out = Path(temporary) / "Probe"
            with mock.patch.object(MODULE, "check_dotnet_sdk", side_effect=RuntimeError("no SDK")):
                code, _, stderr = self.run_main("--out", str(out), "--name", "Probe")
            self.assertEqual(2, code)
            self.assertIn("SDK preflight failed", stderr)
            self.assertFalse(out.exists())

    def test_generation_is_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            first = Path(temporary) / "first"
            second = Path(temporary) / "second"
            for out in (first, second):
                code, _, stderr = self.run_main(
                    "--out",
                    str(out),
                    "--name",
                    "Probe",
                    "--framework",
                    "net10.0",
                    "--skip-dotnet-check",
                )
                self.assertEqual(0, code, stderr)

            self.assertEqual(
                (first / "Probe.csproj").read_bytes(),
                (second / "Probe.csproj").read_bytes(),
            )
            self.assertEqual(
                (first / "Program.cs").read_bytes(),
                (second / "Program.cs").read_bytes(),
            )
            self.assertEqual({p.name: p.read_bytes() for p in first.iterdir()}, {p.name: p.read_bytes() for p in second.iterdir()})

    def test_generation_receipt_binds_all_optional_and_default_inputs(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            for with_flow in (False, True):
                with self.subTest(with_flow=with_flow):
                    out = Path(temporary) / ("Flow" if with_flow else "Default")
                    optional = ("--with-flow",) if with_flow else ()
                    code, _, stderr = self.run_main("--out", str(out), "--name", "Probe", *optional, "--skip-dotnet-check")
                    self.assertEqual(0, code, stderr)
                    receipt = json.loads((out / "generation.json").read_text())
                    self.assertEqual(with_flow, receipt["with_flow"])
                    self.assertEqual({"Probe.csproj", "Program.cs", "ManagedFlow.cs", "ManagedDependencies.cs", "NuGet.Config"}, set(receipt["generated_files"]))
                    for name, identity in receipt["generated_files"].items():
                        data = (out / name).read_bytes()
                        self.assertEqual(len(data), identity["bytes"], name)
                        self.assertEqual(hashlib.sha256(data).hexdigest(), identity["sha256"], name)
                    project = ET.parse(out / "Probe.csproj").getroot()
                    self.assertEqual("false", project.findtext(".//EnableDefaultCompileItems"))
                    self.assertEqual({"Program.cs", "ManagedDependencies.cs", "ManagedFlow.cs"}, {node.attrib["Include"] for node in project.findall(".//Compile")})
                    references = project.findall(".//PackageReference")
                    versions = {node.attrib["Include"]: node.attrib["Version"] for node in references}
                    expected = {"Mono.Cecil": "[0.11.6]"}
                    if with_flow:
                        expected.update({name: "[1.0.0-master.378]" for name in ("Echo", "Echo.ControlFlow", "Echo.DataFlow", "Echo.Platforms.Dnlib")})
                        expected["dnlib"] = "[4.5.0]"
                    self.assertEqual(expected, versions)

    def test_existing_generated_asset_is_preserved_before_other_writes(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            out = Path(temporary) / "Probe"
            out.mkdir()
            asset = out / "ManagedFlow.cs"
            asset.write_bytes(b"user-owned source")
            code, _, _ = self.run_main("--out", str(out), "--name", "Probe", "--skip-dotnet-check")
            self.assertEqual(2, code)
            self.assertEqual(b"user-owned source", asset.read_bytes())
            self.assertEqual(["ManagedFlow.cs"], [p.name for p in out.iterdir()])

    def test_refuses_overwrite_without_force(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            out = Path(temporary) / "Probe"
            args = ("--out", str(out), "--name", "Probe", "--skip-dotnet-check")
            code, _, stderr = self.run_main(*args)
            self.assertEqual(0, code, stderr)

            program = out / "Program.cs"
            program.write_text("user-owned sentinel\n", encoding="utf-8")
            code, _, stderr = self.run_main(*args)
            self.assertEqual(2, code)
            self.assertIn("Refusing to overwrite", stderr)
            self.assertEqual("user-owned sentinel\n", program.read_text(encoding="utf-8"))

            code, _, stderr = self.run_main(*args, "--force")
            self.assertEqual(0, code, stderr)
            self.assertEqual(MODULE.PROGRAM_TEMPLATE, program.read_text(encoding="utf-8"))

    def test_generated_contract_separates_evidence_and_diagnostics(self) -> None:
        source = MODULE.PROGRAM_TEMPLATE
        self.assertIn('const string SchemaVersion = "2.0";', source)
        self.assertIn('$"{outputStem} Errors.csv"', source)
        self.assertIn('$"{outputStem}.manifest.json"', source)
        self.assertIn("artifact_sha256", source)
        self.assertIn("evidence_id", source)
        self.assertIn("runtime_reflection = false", source)
        self.assertIn("excluded_directories =", source)
        self.assertIn("HasExcludedDirectory(root, path, excludedDirectories)", source)
        self.assertIn("(?<![0-9A-Fa-f?])", source)
        self.assertIn(".Distinct()", source)
        self.assertNotIn("assembly-metadata-scan-skipped", source)

    def test_atomic_writer_leaves_no_temp_files(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            target = directory / "file.txt"
            MODULE.atomic_write_text(target, "first\n")
            MODULE.atomic_write_text(target, "second\n")
            self.assertEqual(b"second\n", target.read_bytes())
            self.assertEqual([], list(directory.glob("*.tmp")))


if __name__ == "__main__":
    unittest.main()
