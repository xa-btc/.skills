"""Native receipt behavior with inert tool doubles; real engines are opt-in work evidence."""
from __future__ import annotations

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
import native_run as native
import case_recovery


class NativeRunTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        source = self.root / "source"
        source.mkdir()
        self.target = source / "authored.exe"
        self.target.write_bytes(b"MZ inert authored fixture, not executable")
        self.case = native.core.init_case(source, "Native adapter contract fixture", self.root / "cases")
        self.artifact = native.core.read_json(self.case / "index/artifacts.json")[0]["id"]
        self.dist = self.root / "llvm"
        self.dist.mkdir()
        self.tool = self.dist / "llvm-readobj.exe"
        self.tool.write_bytes(b"inert tool")
        self.ghidra = self.root / "ghidra"
        utility = self.ghidra / "Ghidra/Framework/Utility/lib/Utility.jar"
        utility.parent.mkdir(parents=True)
        utility.write_bytes(b"inert utility jar")
        (self.ghidra / "Ghidra/application.properties").write_text("application.version=12.2\napplication.java.min=25\napplication.java.max=\n", encoding="utf-8")
        self.jdk = self.root / "jdk"
        (self.jdk / "bin").mkdir(parents=True)
        self.java = self.jdk / "bin/java.exe"
        self.java.write_bytes(b"inert Java")
        (self.jdk / "bin" / ("javac.exe" if os.name == "nt" else "javac")).write_bytes(b"inert compiler")
        self.commands = []
        self.fail_operation = False
        self.export_sha = None
        self.write_export = True
        self.decompile_failed = False
        self.decompile_warning = False

    def capture(self, argv, cwd, stem, timeout):
        argv = [str(value) for value in argv]
        self.commands.append(argv)
        status, code, out, err = "succeeded", 0, b"", b""
        if "--version" in argv:
            out = b"LLVM version 23.1.3\n"
        elif "--help" in argv:
            out = b"--file-header --sections --symbols --relocations --coff-imports --coff-exports --needed-libs --dyn-symbols --disassemble --reloc --print-imm-hex --start-address --stop-address"
        elif "-version" in argv:
            err = b'openjdk version "25.0.4.1"\n'
        elif "ghidra.app.util.headless.AnalyzeHeadless" in argv and "-import" not in argv:
            code, status = 1, "failed"
            out = b"Headless Analyzer Usage -scriptPath -preScript -postScript -analysisTimeoutPerFile -max-cpu"
        elif "-import" in argv:
            before = argv.index("-preScript")
            after = argv.index("-postScript")
            Path(argv[before + 3]).write_text(json.dumps({"record_type": "analysis_options", "schema_version": 1}), encoding="utf-8")
            if self.write_export:
                program = {"record_type": "program", "schema_version": 1, "engine_version": "12.2", "executable_sha256": self.export_sha or native.core.sha256_file(self.target), "functions_selected": 1, "functions_discovered": 1, "language_id": "x86:LE:64:default", "compiler_spec_id": "windows", "executable_format": "Portable Executable (PE)", "image_base": "140000000", "address_bits": 64, "big_endian": False}
                function = {"record_type": "function", "entry": "140001000", "decompilation_status": "timed_out" if self.decompile_failed else "completed", "c": "unsigned entry(unsigned n) { return n + 3; }", "diagnostic": "", "pseudocode_warnings": ["/* WARNING: Authored unresolved branch */"] if self.decompile_warning else []}
                coverage = {"record_type": "coverage", "functions_selected": 1, "functions_discovered": 1, "function_records": 1, "decompiled": 0 if self.decompile_failed else 1, "failed_or_external": 1 if self.decompile_failed else 0, "defined_data_records": 0, "pseudocode_warning_functions": int(self.decompile_warning), "diagnostic_functions": 0, "export_complete": True, "analysis_timed_out": False, "selection_ambiguous": False, "semantic_complete": False}
                Path(argv[after + 3]).write_text("\n".join(json.dumps(row) for row in (program, function, coverage)) + "\n", encoding="utf-8")
        else:
            out = b"raw metadata/disassembly\n"
        if self.fail_operation and ("-import" in argv or (str(self.target) in argv and "--version" not in argv)):
            status, code, err = "failed", 1, b"SYNTHETIC private malformed artifact details\xff"
        stdout, stderr = cwd / (stem + ".stdout.bin"), cwd / (stem + ".stderr.bin")
        stdout.write_bytes(out)
        stderr.write_bytes(err)
        return {"argv": argv, "cwd": str(cwd), "stdout": stdout.name, "stderr": stderr.name, "status": status,
                "returncode": code, "timeout_seconds": timeout, "duration_seconds": 0.001}

    def execute(self, engine="llvm-readobj", **options):
        tool, root, runtime = (self.java, self.ghidra, self.jdk) if engine == "ghidra" else (self.tool, self.dist, None)
        operation = {"ghidra": "decompile", "llvm-readobj": "metadata", "llvm-objdump": "disassemble"}[engine]
        with mock.patch.object(native.runs, "_capture", side_effect=self.capture):
            result = native.run_native_analysis(self.case, self.artifact, engine, tool, root, operation, runtime_root=runtime, **options)
        path = Path(result["receipt"])
        return result, path, native.core.read_json(path)

    def check(self, path, tool=None):
        with mock.patch.object(native.runs, "_capture", side_effect=self.capture):
            return native.runs.check_run(self.case, path, tool=tool or self.tool)

    def test_metadata_keeps_pe_imports_and_native_evidence_identity(self):
        result, path, receipt = self.execute()
        self.assertEqual(result["state"], "succeeded")
        self.assertIn("--coff-imports", self.commands[-1])
        self.assertIn("--coff-exports", self.commands[-1])
        self.assertEqual(receipt["schema_version"], 2)
        self.assertEqual(receipt["adapter"], "llvm")
        evidence = native.core.read_json(self.case / "index/evidence.json")
        self.assertTrue(evidence)
        self.assertEqual({row["kind"] for row in evidence}, {"native-static-run"})
        original_ids = [row["id"] for row in evidence]
        again = native.runs.register_run(self.case, path)
        self.assertEqual(again["evidence_ids"], original_ids)
        self.assertTrue(self.check(path)["fresh"])
        self.assertTrue(all(command[0] != str(self.target) for command in self.commands))

    def test_requested_disassembly_range_is_preserved_without_shell(self):
        _, _, receipt = self.execute("llvm-objdump", start=0x140001000, stop=0x140001080)
        command = receipt["attempts"][-1]["argv"]
        self.assertIn("--start-address=5368713216", command)
        self.assertIn("--stop-address=5368713344", command)
        self.assertEqual(receipt["coverage"]["requested_stop_exclusive"], 0x140001080)

    def test_invalid_range_and_imported_tool_refused_before_capture(self):
        with mock.patch.object(native.runs, "_capture") as capture:
            for start, stop in ((1, None), (2, 1), (True, 4), (-1, 4)):
                with self.subTest(start=start, stop=stop), self.assertRaises(native.core.CaseError):
                    native.run_native_analysis(self.case, self.artifact, "llvm-objdump", self.tool, self.dist, "disassemble", start=start, stop=stop)
            with self.assertRaises(native.core.CaseError):
                native.run_native_analysis(self.case, self.artifact, "llvm-readobj", self.target, self.dist, "metadata")
        capture.assert_not_called()

    def test_failed_engine_retains_exact_private_streams_and_cannot_be_fresh(self):
        self.fail_operation = True
        result, path, receipt = self.execute()
        self.assertEqual(result["state"], "failed")
        last = receipt["attempts"][-1]
        self.assertEqual((path.parent / last["stderr"]).read_bytes(), b"SYNTHETIC private malformed artifact details\xff")
        self.assertFalse(self.check(path)["fresh"])

    def test_native_freshness_checks_dependency_membership_and_explicit_launcher(self):
        _, path, _ = self.execute()
        (self.dist / "new-loader.dll").write_bytes(b"new dependency candidate")
        self.assertFalse(self.check(path)["fresh"])
        (self.dist / "new-loader.dll").unlink()
        self.assertTrue(self.check(path)["fresh"])
        other = self.root / "other.exe"
        other.write_bytes(self.tool.read_bytes())
        with mock.patch.object(native.runs, "_capture") as capture:
            result = native.runs.check_run(self.case, path, tool=other)
        self.assertFalse(result["fresh"])
        capture.assert_not_called()

    def test_unknown_adapter_identity_is_never_treated_as_legacy_ilspy(self):
        _, path, receipt = self.execute()
        receipt["adapter"] = "untrusted-engine"
        native.core.write_json(path, receipt)
        with self.assertRaises(native.core.CaseError):
            native.runs.read_analysis_receipt(self.case, path)
        with self.assertRaises(native.core.CaseError):
            native.runs.registration_plan(self.case, path)

    def test_missing_or_rewritten_native_identity_cannot_register_as_ilspy(self):
        _, path, receipt = self.execute()
        for identity in (None, "ilspy"):
            altered = dict(receipt)
            if identity is None:
                altered.pop("adapter")
            else:
                altered["adapter"] = identity
            native.core.write_json(path, altered)
            with self.subTest(identity=identity), self.assertRaises(native.core.CaseError):
                native.runs.registration_plan(self.case, path)

    def test_native_schema_boundary_rejects_prototype_and_unknown_versions(self):
        _, path, receipt = self.execute()
        for schema in (1, True, 2.0, 3, "2"):
            altered = {**receipt, "schema_version": schema}
            native.core.write_json(path, altered)
            with self.subTest(schema=schema), self.assertRaises(native.core.CaseError):
                native.runs.read_analysis_receipt(self.case, path)
        native.core.write_json(path, receipt)
        self.assertEqual(native.runs.read_analysis_receipt(self.case, path)[1], receipt)

    def test_ghidra_exports_exact_identity_counts_and_uses_only_fixed_script(self):
        result, path, receipt = self.execute("ghidra")
        self.assertEqual(result["state"], "succeeded")
        self.assertEqual(receipt["coverage"]["decompiled"], 1)
        self.assertFalse(receipt["coverage"]["semantic_complete"])
        command = receipt["attempts"][-1]["argv"]
        self.assertEqual(command[0], str(self.java))
        self.assertEqual(command[command.index("-postScript") + 1], native.EXPORT_SCRIPT.name)
        self.assertTrue(any(value.startswith("-Dapplication.settingsdir=" + str(path.parent)) for value in command))
        self.assertTrue(self.check(path, self.java)["fresh"])

    def test_ghidra_function_timeout_is_degraded_and_preserves_output(self):
        self.decompile_failed = True
        result, path, receipt = self.execute("ghidra")
        self.assertEqual(result["state"], "degraded")
        self.assertEqual(receipt["coverage"]["failed_or_external"], 1)
        self.assertIn("timed_out", (path.parent / "native-export.jsonl.bin").read_text())

    def test_completed_ghidra_function_with_warning_remains_degraded(self):
        self.decompile_warning = True
        result, _, receipt = self.execute("ghidra")
        self.assertEqual(result["state"], "degraded")
        self.assertEqual(receipt["coverage"]["decompiled"], 1)
        self.assertEqual(receipt["coverage"]["pseudocode_warning_functions"], 1)

    def test_ghidra_zero_exit_without_export_or_with_wrong_input_hash_fails(self):
        for missing in (True, False):
            with self.subTest(missing=missing):
                self.write_export = not missing
                self.export_sha = "0" * 64
                result, path, receipt = self.execute("ghidra")
                self.assertEqual(result["state"], "failed")
                self.assertIn("error_details", receipt)
                self.assertTrue((path.parent / "registration.json").exists())

    def test_ambient_java_injection_is_refused_without_launch(self):
        with mock.patch.dict(os.environ, {"JAVA_TOOL_OPTIONS": "-javaagent:SYNTHETIC.jar"}), mock.patch.object(native.runs, "_capture") as capture:
            result = native.run_native_analysis(self.case, self.artifact, "ghidra", self.java, self.ghidra, "decompile", runtime_root=self.jdk)
        self.assertEqual(result["state"], "failed")
        capture.assert_not_called()

    def test_partial_export_without_coverage_footer_is_rejected(self):
        _, path, _ = self.execute("ghidra")
        export = path.parent / "native-export.jsonl.bin"
        export.write_text("\n".join(export.read_text().splitlines()[:-1]) + "\n")
        with self.assertRaises(native.core.CaseError):
            native.read_ghidra_export(export, native.core.sha256_file(self.target), "12.2")

    def test_boolean_export_counter_cannot_masquerade_as_integer(self):
        _, path, _ = self.execute("ghidra")
        export = path.parent / "native-export.jsonl.bin"
        rows = [json.loads(line) for line in export.read_text().splitlines()]
        rows[-1]["decompiled"] = True
        export.write_text("\n".join(json.dumps(row) for row in rows) + "\n")
        with self.assertRaises(native.core.CaseError):
            native.read_ghidra_export(export, native.core.sha256_file(self.target), "12.2")

    def test_dot_path_staging_is_owned_preserved_and_archived(self):
        self.case = native.core.init_case(self.target.parent, "Dot-path native fixture", self.root / ".cases")
        staging_parent = self.root / "staging"
        staging_parent.mkdir()
        with mock.patch.object(native.tempfile, "gettempdir", return_value=str(staging_parent)):
            result, path, receipt = self.execute("ghidra")
        self.assertEqual(result["state"], "succeeded")
        storage = receipt["engine_project_storage"]
        self.assertEqual(storage["mode"], "external_run_owned_staging")
        self.assertTrue(Path(storage["path"]).is_relative_to(staging_parent))
        self.assertTrue((Path(storage["path"]) / "xa-owner.json").exists())
        self.assertTrue(storage["archive_verified"])
        manifest = native.core.read_json(path.parent / "ghidra-project-manifest.json.bin")
        self.assertEqual(manifest["source"]["path"], storage["path"])
        self.assertEqual(manifest["archive_sha256"], native.core.sha256_file(path.parent / storage["archive"]))
        self.assertTrue(manifest["original_staging_preserved"])

    def test_native_registration_process_death_recovers_into_copy_without_duplicates(self):
        _, path, _ = self.execute(register=False)
        worker = self.root / "interrupt-native-registration.py"
        worker.write_text('''import os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import analysis_run
original = analysis_run.core.add_evidence
def stop_after_one(*args, **kwargs):
    original(*args, **kwargs)
    os._exit(71)
analysis_run.core.add_evidence = stop_after_one
analysis_run.register_run(Path(sys.argv[2]), Path(sys.argv[3]))
''', encoding="utf-8")
        process = subprocess.run([sys.executable, "-B", str(worker), str(SCRIPTS), str(self.case), str(path)], capture_output=True, text=True, timeout=30)
        self.assertEqual(process.returncode, 71, process.stderr)
        before = case_recovery.snapshot(self.case)
        inspection = case_recovery.inspect_case(self.case)
        self.assertEqual(inspection["candidate_actions"], ["resume-registration"])
        recovered = self.root / "recovered-native"
        case_recovery.recover_copy(self.case, recovered, inspection["snapshot_sha256"], "resume-registration")
        evidence = native.core.read_json(recovered / "index/evidence.json")
        self.assertEqual(len(evidence), len({row["id"] for row in evidence}))
        self.assertEqual({row["kind"] for row in evidence}, {"native-static-run"})
        relative = path.relative_to(self.case)
        registration = native.runs.register_run(recovered, recovered / relative)
        self.assertEqual(len(registration["evidence_ids"]), len(evidence))
        self.assertEqual(case_recovery.snapshot(self.case), before)


if __name__ == "__main__":
    unittest.main()
