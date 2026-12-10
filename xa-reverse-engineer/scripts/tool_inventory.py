#!/usr/bin/env python3
"""Search the bundled tool catalog and locate launchers without executing them."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import stat
import sys
from typing import Any

CATALOG = Path(__file__).resolve().parents[1] / "assets" / "tool-catalog.json"
KINDS = {"application", "library", "workflow", "bridge", "benchmark"}
SELECTIONS = {"primary", "optional", "conditional", "deferred", "reference"}
LAUNCHER_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
MAX_CATALOG_BYTES = 4 * 1024 * 1024


def load_catalog(path: Path = CATALOG) -> dict[str, Any]:
    if path.stat().st_size > MAX_CATALOG_BYTES:
        raise ValueError("catalog exceeds the 4 MiB limit")
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise ValueError("unsupported catalog schema")
    entries = data.get("tools")
    if not isinstance(entries, list):
        raise ValueError("catalog tools must be an array")
    seen: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("each tool must be an object")
        key = entry.get("id")
        if not isinstance(key, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", key):
            raise ValueError("invalid tool id")
        if key in seen:
            raise ValueError("duplicate tool id")
        seen.add(key)
        if entry.get("kind") not in KINDS or entry.get("selection") not in SELECTIONS:
            raise ValueError(f"invalid classification for {key}")
        for field in ("name", "role", "repository_url", "execution_boundary", "reviewed_date"):
            if not isinstance(entry.get(field), str) or not entry[field]:
                raise ValueError(f"missing {field} for {key}")
        if not entry["repository_url"].startswith("https://"):
            raise ValueError(f"invalid repository URL for {key}")
        for field in ("formats", "capabilities", "limitations", "executable_names", "sources"):
            if not isinstance(entry.get(field), list) or any(not isinstance(x, str) for x in entry[field]):
                raise ValueError(f"invalid {field} for {key}")
        if any(not LAUNCHER_NAME.fullmatch(x) for x in entry["executable_names"]):
            raise ValueError(f"unsafe launcher name for {key}")
        if any(not url.startswith("https://") for url in entry["sources"]):
            raise ValueError(f"invalid source URL for {key}")
    return data


def select_tools(catalog: dict[str, Any], query: str = "", kind: str | None = None,
                 ids: list[str] | None = None) -> list[dict[str, Any]]:
    entries = catalog["tools"]
    wanted = set(ids or [])
    unknown = wanted - {x["id"] for x in entries}
    if unknown:
        raise ValueError("unknown tool id: " + ", ".join(sorted(unknown)))
    words = query.casefold().split()
    result = []
    for entry in entries:
        if wanted and entry["id"] not in wanted:
            continue
        if kind and entry["kind"] != kind:
            continue
        haystack = json.dumps(entry, ensure_ascii=False).casefold()
        if all(word in haystack for word in words):
            result.append(entry)
    return sorted(result, key=lambda item: item["id"])


def is_reparse(path: Path) -> bool:
    info = path.lstat()
    return path.is_symlink() or bool(getattr(info, "st_file_attributes", 0) &
                                    getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))


def safe_existing_path(path: Path) -> bool:
    """Do not follow launcher/directory reparse points to discover their targets."""
    for part in (path, *path.parents):
        if is_reparse(part):
            return False
    return True


def search_directories(explicit: list[str], include_environment: bool,
                       environment: dict[str, str] | None = None) -> tuple[list[Path], list[dict[str, str]]]:
    env = os.environ if environment is None else environment
    raw = list(explicit)
    if include_environment:
        raw.extend(env.get("PATH", "").split(os.pathsep))
    paths: list[Path] = []
    issues: list[dict[str, str]] = []
    seen: set[str] = set()
    for entry in raw:
        if not entry.strip():
            continue  # Empty PATH entries must not implicitly search the current directory.
        path = Path(entry.strip().strip('"')).expanduser()
        if not path.is_absolute():
            issues.append({"path": str(path), "reason": "relative_search_directory_ignored"})
            continue
        key = os.path.normcase(str(path))
        if key in seen:
            continue
        seen.add(key)
        try:
            if not safe_existing_path(path):
                issues.append({"path": str(path), "reason": "reparse_directory_ignored"})
            elif not path.is_dir():
                issues.append({"path": str(path), "reason": "not_a_directory"})
            else:
                paths.append(path)
        except OSError:
            issues.append({"path": str(path), "reason": "unavailable_search_directory"})
    return paths, issues


def launcher_variants(name: str, windows: bool) -> list[str]:
    if not windows or Path(name).suffix:
        return [name]
    # Fixed extensions avoid interpreting arbitrary PATHEXT values as shell commands.
    return [name + ext for ext in (".exe", ".com", ".cmd", ".bat", ".ps1", "")]


def discover(entry: dict[str, Any], directories: list[Path], windows: bool | None = None) -> dict[str, Any]:
    win = os.name == "nt" if windows is None else windows
    names = entry["executable_names"]
    matches: list[dict[str, Any]] = []
    issues: list[dict[str, str]] = []
    seen: set[str] = set()
    for directory in directories:
        for name in names:
            for variant in launcher_variants(name, win):
                path = directory / variant
                key = os.path.normcase(str(path))
                if key in seen:
                    continue
                seen.add(key)
                try:
                    if not path.exists() and not path.is_symlink():
                        continue
                    if not safe_existing_path(path):
                        issues.append({"path": str(path), "reason": "reparse_launcher_ignored"})
                        continue
                    if not path.is_file():
                        continue
                    wrapper = path.suffix.casefold() in {".cmd", ".bat", ".ps1", ".sh", ".py"}
                    matches.append({"name": variant, "path": str(path),
                                    "candidate_kind": "script_wrapper" if wrapper else "executable_candidate",
                                    "executable_bit": None if win else os.access(path, os.X_OK),
                                    "launch_verified": False, "version_verified": False})
                except OSError:
                    issues.append({"path": str(path), "reason": "unavailable_launcher"})
    return {"status": "path_candidate_found" if matches else "not_found_on_search_path" if names else "not_path_discoverable",
            "matches": matches, "issues": issues,
            "meaning": "Path discovery only; neither version, origin, compatibility nor operation was verified."}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("list", "doctor"))
    parser.add_argument("--query", default="", help="Case-insensitive AND search over catalog fields")
    parser.add_argument("--kind", choices=sorted(KINDS))
    parser.add_argument("--tool", action="append", default=[], help="Exact tool id; repeat to select several")
    parser.add_argument("--catalog", type=Path, default=CATALOG, help="Explicit catalog JSON; never executed")
    parser.add_argument("--path", action="append", default=[], help="Explicit absolute launcher directory; repeat as needed")
    parser.add_argument("--ignore-env-path", action="store_true", help="Search only explicit directories")
    args = parser.parse_args(argv)
    if args.command == "list" and (args.path or args.ignore_env_path):
        parser.error("--path and --ignore-env-path apply only to doctor")
    try:
        catalog = load_catalog(args.catalog)
        tools = select_tools(catalog, args.query, args.kind, args.tool)
        output: dict[str, Any] = {"schema_version": 1, "catalog_reviewed_date": catalog.get("reviewed_date"),
                                  "command": args.command, "count": len(tools), "tools": tools}
        if args.command == "doctor":
            directories, issues = search_directories(args.path, not args.ignore_env_path)
            output["search_directories"] = [str(p) for p in directories]
            output["search_issues"] = issues
            output["executed_tools"] = False
            output["tools"] = [dict(entry, discovery=discover(entry, directories)) for entry in tools]
        print(json.dumps(output, indent=2, ensure_ascii=True))
        return 0
    except (OSError, ValueError, TypeError) as error:
        print(json.dumps({"error": type(error).__name__, "message": str(error)}, ensure_ascii=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
