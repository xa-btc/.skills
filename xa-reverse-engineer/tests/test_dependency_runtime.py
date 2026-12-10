"""Opt-in compiled dependency-probe checks; default discovery never builds targets."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


PROBE = os.environ.get("XA_RE_DEPENDENCY_PROBE_DLL")
FIXTURES = os.environ.get("XA_RE_DEPENDENCY_FIXTURE_MANIFEST")


@unittest.skipUnless(PROBE and FIXTURES, "Explicit authored dependency probe and fixture manifest required")
class DependencyRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.probe = Path(PROBE).resolve(strict=True)
        cls.manifest_path = Path(FIXTURES).resolve(strict=True)
        cls.manifest = json.loads(cls.manifest_path.read_text(encoding="utf-8-sig"))
        cls.cases = cls.manifest["cases"]
        for row in cls.manifest["files"]:
            path = Path(row["path"])
            if hashlib.sha256(path.read_bytes()).hexdigest() != row["sha256"] or path.stat().st_size != row["bytes"]:
                raise AssertionError("Authored dependency fixture differs from its explicit manifest")

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="xa-dependency-runtime-")
        self.addCleanup(self.temporary.cleanup)
        self.work = Path(self.temporary.name)

    def invoke(self, arguments, cwd=None):
        return subprocess.run([os.environ.get("XA_RE_DOTNET", "dotnet"), str(self.probe), "dependencies", *arguments], capture_output=True, text=True, timeout=45, cwd=cwd)

    def analyze(self, name):
        fixture = self.cases[name]
        output = self.work / (name + ".json")
        result = self.invoke(["--input", fixture["input"], "--dependency-root", fixture["root"], "--out", str(output)])
        self.assertIn(result.returncode, (0, 1), result.stdout + result.stderr)
        receipt = json.loads(result.stdout)
        self.assertEqual(receipt["sha256"], hashlib.sha256(output.read_bytes()).hexdigest())
        report = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(receipt["source_snapshot_sha256"], report["source_snapshot_sha256"])
        self.assertEqual(report["search"]["implicit_paths"], [])
        self.assertEqual(report["coverage"]["dynamic_closure"], "unproven")
        return report

    def edge(self, report, requested, source="ClosedBridge"):
        return next(row for row in report["assembly_edges"] if row["requested"]["name"] == requested and row["source"]["identity"]["name"] == source)

    def member(self, report, fragment):
        return next(row for row in report["member_references"] if row["source"]["identity"]["name"] == "ClosedBridge" and fragment in row["signature"])

    def test_exact_identity_and_transitive_metadata_references(self):
        report = self.analyze("full")
        edge = self.edge(report, "ClosedPolicy")
        self.assertEqual(edge["status"], "resolved")
        self.assertEqual(edge["requested"]["version"], "1.2.0.0")
        self.assertEqual(self.edge(report, "LeafPolicy", "ClosedPolicy")["status"], "resolved")
        method = self.member(report, "ClosedPolicy.Policy::Select(System.Int32)")
        self.assertEqual(method["availability"], "declared")
        self.assertTrue(method["has_managed_body"])
        self.assertTrue(method["definition_token"].startswith("0x06"))
        self.assertEqual(self.member(report, "ClosedPolicy.Policy::Counter")["availability"], "declared")
        self.assertEqual(self.member(report, "ClosedPolicy.Policy::Wrap")["availability"], "declared")

    def test_missing_and_transitive_gap_do_not_borrow_other_universes(self):
        missing = self.analyze("missing")
        self.assertEqual(self.edge(missing, "ClosedPolicy")["status"], "missing")
        self.assertEqual(self.member(missing, "ClosedPolicy.Policy::Select")["availability"], "assembly-missing")
        gap = self.analyze("transitive_gap")
        self.assertEqual(self.edge(gap, "ClosedPolicy")["status"], "resolved")
        self.assertEqual(self.edge(gap, "LeafPolicy", "ClosedPolicy")["status"], "missing")

    def test_same_filename_wrong_version_is_incompatible(self):
        report = self.analyze("incompatible")
        edge = self.edge(report, "ClosedPolicy")
        self.assertEqual(edge["status"], "incompatible")
        self.assertEqual(edge["candidates"][0]["identity"]["version"], "9.0.0.0")
        self.assertEqual(self.member(report, "ClosedPolicy.Policy::Select")["availability"], "assembly-incompatible")

    def test_same_identity_different_implementations_are_ambiguous(self):
        report = self.analyze("ambiguous")
        edge = self.edge(report, "ClosedPolicy")
        self.assertEqual(edge["status"], "ambiguous")
        self.assertEqual(len({candidate["sha256"] for candidate in edge["candidates"]}), 2)
        method = self.member(report, "ClosedPolicy.Policy::Select")
        self.assertEqual(method["availability"], "assembly-ambiguous")
        self.assertIsNone(method["selected_assembly"])

    def test_identical_byte_aliases_resolve_without_filename_assumption(self):
        report = self.analyze("aliases")
        edge = self.edge(report, "ClosedPolicy")
        self.assertEqual(edge["status"], "resolved")
        self.assertEqual(len(edge["candidates"]), 2)
        self.assertEqual(len({candidate["sha256"] for candidate in edge["candidates"]}), 1)
        self.assertTrue(any(Path(candidate["path"]).name == "not-the-assembly-name.dll" for candidate in edge["candidates"]))

    def test_exact_assembly_identity_does_not_invent_type_or_member(self):
        wrong_type = self.analyze("wrong_type")
        self.assertEqual(self.edge(wrong_type, "ClosedPolicy")["status"], "resolved")
        self.assertEqual(self.member(wrong_type, "ClosedPolicy.Policy::Select")["availability"], "type-not-declared")
        wrong_member = self.analyze("wrong_member")
        self.assertEqual(self.member(wrong_member, "ClosedPolicy.Policy::Select(System.Int32)")["availability"], "member-not-declared")
        self.assertEqual(self.member(wrong_member, "ClosedPolicy.Policy::Wrap")["availability"], "declared")

    def identity_members(self, case):
        if case not in self.cases:
            self.skipTest('Explicit --cecil metadata-identity fixtures required')
        report = self.analyze(case)
        return [row for row in report['member_references'] if row['source']['identity']['name'] == ('IdentityControl' if case == 'identity_control' else 'IdentityCollision')]

    def test_metadata_name_separators_do_not_bind_distinct_owners_or_signatures(self):
        rows = self.identity_members('identity_collision')
        self.assertEqual(len(rows), 10)
        target = [row for row in rows if '::Target(' in row['signature']]
        self.assertEqual(len(target), 2)
        self.assertTrue(all(row['availability'] == 'type-not-declared' for row in target))
        signatures = [row for row in rows if 'Sink::' in row['signature']]
        self.assertEqual(len(signatures), 7)
        self.assertTrue(all(row['availability'] == 'member-not-declared' for row in signatures))
        self.assertTrue(all(row['definition_token'] is None for row in target + signatures))
        echo = next(row for row in rows if '::Echo' in row['signature'])
        self.assertEqual(echo['availability'], 'declared')

    def test_structural_names_preserve_exact_nested_generic_and_scoped_controls(self):
        rows = self.identity_members('identity_control')
        self.assertEqual(len(rows), 8)
        self.assertEqual(sum(row['availability'] == 'declared' for row in rows), 7)
        misses = [row for row in rows if row['availability'] != 'declared']
        self.assertEqual(len(misses), 1)
        self.assertIn('Sink::Parameter', misses[0]['signature'])
        self.assertEqual(misses[0]['availability'], 'member-not-declared')
        self.assertIsNone(misses[0]['definition_token'])

    def test_forwarder_is_explicitly_unresolved_without_ambient_resolution(self):
        report = self.analyze("forwarder")
        self.assertEqual(self.edge(report, "ClosedPolicy")["status"], "resolved")
        self.assertEqual(self.member(report, "ClosedPolicy.Policy::Select")["availability"], "forwarded-or-exported-type")

    def loader_candidates(self, report):
        rows = report["runtime_dependencies"]
        candidates = [row for row in rows if row["kind"] == "loader-name-candidate"]
        self.assertFalse(any(row["kind"] == "dynamic-resolution-call" for row in rows))
        self.assertEqual(report["coverage"]["runtime_declarations_or_calls"], len(rows))
        self.assertEqual(report["coverage"]["loader_name_candidates"], len(candidates))
        self.assertEqual(report["coverage"]["counters"].get("runtime_loader_name_candidate", 0), len(candidates))
        self.assertTrue(all(row["status"] == "syntactic-candidate" and row["framework_binding"] == "unproven" and row["dynamic_loading_behavior"] == "unproven" for row in candidates))
        return candidates

    def test_native_declarations_and_loader_name_candidates_remain_unresolved(self):
        report = self.analyze("full")
        rows = report["runtime_dependencies"]
        self.assertTrue(any(row["kind"] == "pinvoke" and row["module"] == "OwnedNative" and row["status"] == "declared-not-resolved" for row in rows))
        candidates = self.loader_candidates(report)
        loader = next(row for row in candidates if "System.Reflection.Assembly::Load" in row["called"])
        self.assertEqual(loader["called_declaring_scope"]["kind"], "assembly-reference")
        self.assertIsNotNone(loader["called_declaring_scope"]["assembly_identity"])
        self.assertIsNone(loader["called_declaring_scope"]["module_identity"])

    def test_local_loader_name_lookalike_retains_owning_module_without_binding_claim(self):
        report = self.analyze("local_lookalike")
        candidates = self.loader_candidates(report)
        self.assertEqual(len(candidates), 1)
        candidate = candidates[0]
        self.assertEqual(candidate["called"], "System.Int32 System.Reflection.Assembly::Load()")
        scope = candidate["called_declaring_scope"]
        self.assertEqual(scope["kind"], "module-definition")
        self.assertEqual(scope["assembly_identity"]["name"], "LocalLookalike")
        self.assertEqual(scope["module_identity"]["name"], "LocalLookalike.dll")
        self.assertEqual(scope["module_identity"]["mvid"], report["primary"]["mvid"])

    def test_external_loader_name_lookalike_retains_declared_owner_without_binding_claim(self):
        report = self.analyze("external_lookalike")
        candidates = self.loader_candidates(report)
        self.assertEqual(len(candidates), 1)
        candidate = candidates[0]
        self.assertEqual(candidate["called"], "System.Int32 System.Reflection.Assembly::Load()")
        scope = candidate["called_declaring_scope"]
        self.assertEqual(scope["kind"], "assembly-reference")
        self.assertEqual(scope["assembly_identity"]["name"], "OwnedLookalikeLibrary")
        self.assertEqual(scope["assembly_identity"]["version"], "2.3.4.5")
        self.assertIsNone(scope["module_identity"])
        self.assertEqual(self.edge(report, "OwnedLookalikeLibrary", "ExternalLookalike")["status"], "resolved")
        member = next(row for row in report["member_references"] if row["signature"] == candidate["called"])
        self.assertEqual(member["availability"], "declared")

    def test_malformed_candidate_and_duplicate_config_keys_are_retained(self):
        report = self.analyze("malformed")
        self.assertEqual(report["state"], "partial-static-inventory")
        self.assertTrue(any(row["stage"] == "read-metadata" and Path(row["path"]).name == "Broken.dll" for row in report["diagnostics"]))
        self.assertTrue(any(row["stage"] == "configuration" for row in report["diagnostics"]))
        self.assertEqual(report["configuration"][0]["status"], "unparsed")
        self.assertTrue(any(Path(row["path"]).name == "Broken.dll" for row in report["files"]))

    def test_repeat_scan_has_same_source_identity_and_semantic_results(self):
        first = self.analyze("full")
        (self.work / "full.json").rename(self.work / "first.json")
        second = self.analyze("full")
        for key in ("source_snapshot_sha256", "files", "assembly_edges", "member_references", "runtime_dependencies", "coverage"):
            self.assertEqual(first[key], second[key], key)

    def test_existing_and_source_overlapping_outputs_are_preserved(self):
        fixture = self.cases["full"]
        output = self.work / "existing.json"
        output.write_bytes(b"user-owned-sentinel")
        result = self.invoke(["--input", fixture["input"], "--dependency-root", fixture["root"], "--out", str(output)])
        self.assertEqual(result.returncode, 2)
        self.assertEqual(output.read_bytes(), b"user-owned-sentinel")
        overlap = Path(fixture["root"]) / "must-not-publish.json"
        result = self.invoke(["--input", fixture["input"], "--dependency-root", fixture["root"], "--out", str(overlap)])
        self.assertEqual(result.returncode, 2)
        self.assertFalse(overlap.exists())

    def test_explicit_roots_required(self):
        output = self.work / "no-roots.json"
        result = self.invoke(["--input", self.cases["full"]["input"], "--out", str(output)])
        self.assertEqual(result.returncode, 2)
        self.assertFalse(output.exists())

    def test_ambient_current_directory_cannot_fill_a_missing_dependency(self):
        fixture = self.cases["missing"]
        output = self.work / "ambient-shadow.json"
        result = self.invoke(["--input", fixture["input"], "--dependency-root", fixture["root"], "--out", str(output)], cwd=self.cases["full"]["root"])
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        report = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(self.edge(report, "ClosedPolicy")["status"], "missing")
        self.assertFalse(any(row["artifact"]["identity"]["name"] == "ClosedPolicy" for row in report["assemblies"]))

    def test_reparse_dependency_root_is_refused_without_publication(self):
        link = self.work / "linked-universe"
        target = Path(self.cases["full"]["root"])
        try:
            link.symlink_to(target, target_is_directory=True)
            link_kind = "directory-symlink"
        except OSError:
            if os.name != "nt":
                self.skipTest("Host cannot create an authored test link")
            quote = lambda value: "'" + str(value).replace("'", "''") + "'"
            command = "New-Item -ItemType Junction -Path " + quote(link) + " -Value " + quote(target) + " -ErrorAction Stop | Out-Null"
            creation = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", command], capture_output=True, text=True, timeout=30)
            if creation.returncode:
                self.skipTest("Host cannot create an authored test junction")
            link_kind = "junction"
        self.addCleanup(lambda: link.unlink() if link.is_symlink() else link.rmdir() if link.exists() else None)
        output = self.work / "linked-report.json"
        result = self.invoke(["--input", self.cases["full"]["input"], "--dependency-root", str(link), "--out", str(output)])
        self.assertEqual(result.returncode, 2)
        self.assertFalse(output.exists())
        print("dependency_reparse_fixture=" + link_kind)


if __name__ == "__main__":
    unittest.main()
