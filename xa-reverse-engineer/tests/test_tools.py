"""Synthetic discovery and catalog tests; no external engine is launched."""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("xa_tool_inventory", ROOT / "scripts" / "tool_inventory.py")
assert SPEC is not None and SPEC.loader is not None
inventory = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(inventory)


class ToolCatalogTests(unittest.TestCase):
    def test_catalog_has_unique_classified_entries_and_no_engine_claim(self):
        data = inventory.load_catalog()
        self.assertEqual(len(data["tools"]), len({entry["id"] for entry in data["tools"]}))
        ids = {entry["id"] for entry in data["tools"]}
        self.assertTrue({"rea", "leanrea", "mono-cecil", "ilspy", "ghidra", "capa", "detect-it-easy"} <= ids)
        lean = inventory.select_tools(data, ids=["leanrea"])[0]
        self.assertEqual(lean["kind"], "workflow")
        self.assertEqual(lean["executable_names"], [])

    def test_search_is_case_insensitive_and_all_terms_are_required(self):
        data = inventory.load_catalog()
        found = inventory.select_tools(data, query="ILSPY metadata", kind="application")
        self.assertEqual([entry["id"] for entry in found], ["ilspy"])
        self.assertEqual(inventory.select_tools(data, query="nonexistent-needle"), [])
        with self.assertRaises(ValueError):
            inventory.select_tools(data, ids=["not-a-real-tool"])

    def test_untrusted_catalog_cannot_specify_a_launcher_path(self):
        data = inventory.load_catalog()
        data["tools"][0]["executable_names"] = ["../run-me"]
        with tempfile.TemporaryDirectory() as temp:
            file = Path(temp) / "catalog.json"
            file.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "unsafe launcher"):
                inventory.load_catalog(file)

    def test_duplicate_catalog_identity_is_rejected(self):
        data = inventory.load_catalog()
        data["tools"].append(dict(data["tools"][0]))
        with tempfile.TemporaryDirectory() as temp:
            file = Path(temp) / "catalog.json"
            file.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate tool"):
                inventory.load_catalog(file)

    def test_missing_library_is_not_reported_as_uninstalled(self):
        entry = inventory.select_tools(inventory.load_catalog(), ids=["mono-cecil"])[0]
        result = inventory.discover(entry, [])
        self.assertEqual(result["status"], "not_path_discoverable")
        self.assertEqual(result["matches"], [])


class ToolDiscoveryTests(unittest.TestCase):
    def test_discovery_reads_paths_without_executing_a_wrapper(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            marker = folder / "must-not-exist.txt"
            launcher = folder / "rea.cmd"
            launcher.write_text(f'@echo off\necho executed > "{marker}"\n', encoding="utf-8")
            entry = inventory.select_tools(inventory.load_catalog(), ids=["rea"])[0]
            found = inventory.discover(entry, [folder], windows=True)
            self.assertEqual(found["status"], "path_candidate_found")
            self.assertEqual(len(found["matches"]), 1)
            match = found["matches"][0]
            self.assertEqual(match["candidate_kind"], "script_wrapper")
            self.assertFalse(match["launch_verified"])
            self.assertFalse(match["version_verified"])
            self.assertFalse(marker.exists())

    def test_empty_and_relative_path_entries_do_not_search_working_directory(self):
        paths, issues = inventory.search_directories([], True, {"PATH": os.pathsep + "relative-bin"})
        self.assertEqual(paths, [])
        self.assertTrue(any(row["reason"] == "relative_search_directory_ignored" for row in issues))

    def test_explicit_paths_can_exclude_environment_and_are_deduplicated(self):
        with tempfile.TemporaryDirectory() as first, tempfile.TemporaryDirectory() as second:
            paths, issues = inventory.search_directories([first, first], False, {"PATH": second})
            self.assertEqual(paths, [Path(first)])
            self.assertEqual(issues, [])

    def test_missing_directory_is_visible_without_preventing_other_searches(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            paths, issues = inventory.search_directories([str(folder / "absent"), str(folder)], False)
            self.assertEqual(paths, [folder])
            self.assertEqual(len(issues), 1)

    def test_launcher_symlinks_are_not_followed(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            real = folder / "real.exe"
            real.write_bytes(b"synthetic, not executable")
            link = folder / "capa.exe"
            try:
                link.symlink_to(real)
            except (OSError, NotImplementedError):
                self.skipTest("Host does not permit creating a symlink fixture")
            entry = inventory.select_tools(inventory.load_catalog(), ids=["capa"])[0]
            found = inventory.discover(entry, [folder], windows=True)
            self.assertEqual(found["matches"], [])
            self.assertEqual(found["issues"][0]["reason"], "reparse_launcher_ignored")

    def test_cli_doctor_handles_an_absent_optional_engine_as_a_successful_inventory(self):
        with tempfile.TemporaryDirectory() as temp:
            result = subprocess.run([sys.executable, "-B", str(ROOT / "scripts" / "tool_inventory.py"),
                                     "doctor", "--tool", "ilspy", "--ignore-env-path", "--path", temp],
                                    capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 0, result.stderr)
            data = json.loads(result.stdout)
            self.assertFalse(data["executed_tools"])
            self.assertEqual(data["tools"][0]["discovery"]["status"], "not_found_on_search_path")

    def test_cli_unknown_tool_is_an_error_without_an_execution_attempt(self):
        result = subprocess.run([sys.executable, "-B", str(ROOT / "scripts" / "tool_inventory.py"),
                                 "doctor", "--tool", "unknown", "--ignore-env-path"],
                                capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("unknown tool id", json.loads(result.stderr)["message"])


if __name__ == "__main__":
    unittest.main()
