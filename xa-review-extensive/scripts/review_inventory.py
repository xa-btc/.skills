#!/usr/bin/env python3
"""Print a read-only candidate source inventory for an extensive XA review."""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SOURCE_EXTENSIONS = {
    ".c",
    ".cc",
    ".cpp",
    ".cxx",
    ".h",
    ".hh",
    ".hpp",
    ".hxx",
    ".cs",
    ".fs",
    ".fsx",
    ".vb",
    ".py",
    ".pyi",
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".ts",
    ".tsx",
    ".java",
    ".kt",
    ".kts",
    ".go",
    ".rs",
    ".swift",
    ".m",
    ".mm",
    ".rb",
    ".php",
    ".lua",
    ".sql",
    ".html",
    ".htm",
    ".css",
    ".scss",
    ".sass",
    ".less",
    ".vue",
    ".svelte",
    ".razor",
    ".ps1",
    ".psm1",
    ".sh",
    ".bash",
    ".zsh",
}

EXCLUDED_DIRECTORY_NAMES = {
    ".git",
    ".hg",
    ".svn",
    ".cache",
    ".gradle",
    ".mypy_cache",
    ".next",
    ".nuxt",
    ".pytest_cache",
    ".scratch",
    ".svelte-kit",
    ".tox",
    ".venv",
    "__pycache__",
    "backups",
    "bin",
    "build",
    "coverage",
    "dist",
    "github_release",
    "node_modules",
    "obj",
    "out",
    "previous releases",
    "target",
    "third_party",
    "third-party",
    "vendor",
    "venv",
    "x64",
}

TIMESTAMPED_COPY_RE = re.compile(
    r"\s-\s20\d{2}(?:[-_. ]\d{1,2}){0,5}.*\.(?:c|cc|cpp|cxx|h|hh|hpp|hxx|cs)$",
    re.IGNORECASE,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Inventory candidate first-party source without writing to the project. "
            "Generic exclusions and extensions must be reviewed against the actual layout."
        )
    )
    parser.add_argument("project", type=Path, help="Project root to inventory")
    parser.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="Output format (default: markdown)",
    )
    parser.add_argument(
        "--top",
        type=int,
        default=20,
        help="Number of largest files to show (default: 20)",
    )
    parser.add_argument(
        "--no-file-list",
        action="store_true",
        help="Omit the complete candidate file list",
    )
    return parser.parse_args()


def is_excluded_directory(name: str) -> bool:
    lowered = name.casefold()
    return lowered in EXCLUDED_DIRECTORY_NAMES or lowered.startswith("vcpkg")


def is_excluded_file(name: str) -> bool:
    lowered = name.casefold()
    return ".bak-" in lowered or bool(TIMESTAMPED_COPY_RE.search(name))


def is_link_or_mount(path: Path, *, check_mount: bool = False) -> bool:
    if path.is_symlink():
        return True
    if os.name == "nt":
        attributes = getattr(os.lstat(path), "st_file_attributes", 0)
        reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
        if attributes & reparse_flag:
            return True
        is_junction = getattr(path, "is_junction", None)
        return bool(is_junction and is_junction())
    return bool(check_mount and path.is_mount())


def stat_signature(info: os.stat_result) -> tuple[int, int, int, int, int]:
    return (
        info.st_dev,
        info.st_ino,
        info.st_mode,
        info.st_size,
        info.st_mtime_ns,
    )


def read_stable_line_snapshot(
    path: Path, attempts: int = 2
) -> tuple[int | None, int | None, str | None]:
    last_reason = "file changed during inventory"
    for attempt in range(1, attempts + 1):
        lines = 0
        last_byte = b""
        with path.open("rb") as handle:
            before = os.fstat(handle.fileno())
            while chunk := handle.read(1024 * 1024):
                lines += chunk.count(b"\n")
                last_byte = chunk[-1:]
            after = os.fstat(handle.fileno())
        current = path.stat()
        if (
            stat_signature(before)
            == stat_signature(after)
            == stat_signature(current)
        ):
            if before.st_size and last_byte != b"\n":
                lines += 1
            return lines, before.st_size, None
        last_reason = f"file changed during inventory attempt {attempt}/{attempts}"
    return None, None, last_reason


def gitignore_docs_rules(root: Path) -> list[str]:
    path = root / ".gitignore"
    if not path.is_file():
        return []
    rules: list[str] = []
    try:
        for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
            rule = raw.strip()
            if not rule or rule.startswith("#"):
                continue
            normalized = rule.lstrip("!").lstrip("/").casefold()
            if normalized == "docs" or normalized.startswith("docs/"):
                rules.append(rule)
    except OSError:
        return ["<unreadable .gitignore>"]
    return rules


def collect_inventory(root: Path, include_files: bool) -> dict[str, Any]:
    files: list[dict[str, Any]] = []
    skipped_links_or_mounts: list[str] = []
    unstable_files: list[dict[str, str]] = []
    unreadable: list[dict[str, str]] = []
    excluded_directories: set[str] = set()
    excluded_files: list[str] = []

    def on_walk_error(exc: OSError) -> None:
        unreadable.append(
            {"path": str(exc.filename or "<directory walk>"), "error": str(exc)}
        )

    for current, directory_names, file_names in os.walk(
        root, followlinks=False, onerror=on_walk_error
    ):
        current_path = Path(current)
        try:
            resolved_current = current_path.resolve(strict=True)
            resolved_current.relative_to(root)
        except (OSError, ValueError) as exc:
            unreadable.append(
                {
                    "path": str(current_path),
                    "error": f"walk escaped canonical project root or could not resolve: {exc}",
                }
            )
            directory_names[:] = []
            continue
        retained_directories: list[str] = []
        for name in directory_names:
            candidate = current_path / name
            relative = candidate.relative_to(root).as_posix()
            try:
                linked = is_link_or_mount(candidate, check_mount=True)
            except OSError as exc:
                unreadable.append({"path": relative + "/", "error": str(exc)})
                continue
            if linked:
                skipped_links_or_mounts.append(relative + "/")
            elif is_excluded_directory(name):
                excluded_directories.add(relative + "/")
            else:
                retained_directories.append(name)
        directory_names[:] = sorted(retained_directories, key=str.casefold)

        for name in sorted(file_names, key=str.casefold):
            path = current_path / name
            relative = path.relative_to(root).as_posix()
            try:
                linked = is_link_or_mount(path)
            except OSError as exc:
                unreadable.append({"path": relative, "error": str(exc)})
                continue
            if linked:
                skipped_links_or_mounts.append(relative)
                continue
            if is_excluded_file(name):
                excluded_files.append(relative)
                continue
            extension = path.suffix.casefold()
            if extension not in SOURCE_EXTENSIONS:
                continue
            try:
                line_count, size, unstable_reason = read_stable_line_snapshot(path)
            except OSError as exc:
                unreadable.append({"path": relative, "error": str(exc)})
                continue
            if unstable_reason is not None or line_count is None or size is None:
                unstable_files.append(
                    {"path": relative, "error": unstable_reason or "unstable snapshot"}
                )
                continue
            files.append(
                {
                    "path": relative,
                    "extension": extension or "<none>",
                    "lines": line_count,
                    "bytes": size,
                }
            )

    files.sort(key=lambda item: item["path"].casefold())
    by_extension: dict[str, dict[str, int]] = defaultdict(
        lambda: {"files": 0, "lines": 0, "bytes": 0}
    )
    for item in files:
        bucket = by_extension[item["extension"]]
        bucket["files"] += 1
        bucket["lines"] += item["lines"]
        bucket["bytes"] += item["bytes"]

    result: dict[str, Any] = {
        "project": str(root),
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "candidate_scope_warning": (
            "Extension/exclusion based inventory; verify first-party ownership and unusual layouts manually."
        ),
        "totals": {
            "files": len(files),
            "lines": sum(item["lines"] for item in files),
            "bytes": sum(item["bytes"] for item in files),
            "unstable_files_excluded": len(unstable_files),
        },
        "by_extension": dict(sorted(by_extension.items())),
        "largest_files": sorted(
            files, key=lambda item: (-item["lines"], item["path"].casefold())
        ),
        "root_gitignore_docs_rules": gitignore_docs_rules(root),
        "excluded_directories": sorted(excluded_directories, key=str.casefold),
        "excluded_files": sorted(excluded_files, key=str.casefold),
        "skipped_links_or_mounts": sorted(skipped_links_or_mounts, key=str.casefold),
        "unstable_files": sorted(
            unstable_files, key=lambda item: item["path"].casefold()
        ),
        "unreadable": unreadable,
    }
    if include_files:
        result["files"] = files
    return result


def markdown_escape(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def render_markdown(data: dict[str, Any], top: int) -> str:
    totals = data["totals"]
    output = [
        "# Candidate Source Inventory",
        "",
        f"- Project: `{data['project']}`",
        f"- Generated UTC: `{data['generated_utc']}`",
        f"- Candidate files: {totals['files']}",
        f"- Candidate lines: {totals['lines']}",
        f"- Candidate bytes: {totals['bytes']}",
        f"- Unstable candidate files excluded from totals: {totals['unstable_files_excluded']}",
        f"- Scope warning: {data['candidate_scope_warning']}",
        "",
        "## By extension",
        "",
        "| Extension | Files | Lines | Bytes |",
        "|---|---:|---:|---:|",
    ]
    for extension, values in data["by_extension"].items():
        output.append(
            f"| `{markdown_escape(extension)}` | {values['files']} | "
            f"{values['lines']} | {values['bytes']} |"
        )

    output.extend(
        [
            "",
            f"## Largest files (top {min(top, len(data['largest_files']))})",
            "",
            "| Path | Lines | Bytes |",
            "|---|---:|---:|",
        ]
    )
    for item in data["largest_files"][:top]:
        output.append(
            f"| `{markdown_escape(item['path'])}` | {item['lines']} | {item['bytes']} |"
        )

    output.extend(["", "## Root .gitignore docs rules", ""])
    rules = data["root_gitignore_docs_rules"]
    output.extend(f"- `{markdown_escape(rule)}`" for rule in rules)
    if not rules:
        output.append("- None detected in the root `.gitignore`; verify nested/global rules separately.")

    output.extend(["", "## Exclusions and read limits", ""])
    for label, key in (
        ("Excluded directories", "excluded_directories"),
        ("Excluded files", "excluded_files"),
        ("Skipped links, junctions, and mounts", "skipped_links_or_mounts"),
    ):
        values = data[key]
        output.append(f"### {label} ({len(values)})")
        output.append("")
        output.extend(f"- `{markdown_escape(value)}`" for value in values)
        if not values:
            output.append("- None")
        output.append("")

    output.append(f"### Unreadable candidate files ({len(data['unreadable'])})")
    output.append("")
    for item in data["unreadable"]:
        output.append(
            f"- `{markdown_escape(item['path'])}`: {markdown_escape(item['error'])}"
        )
    if not data["unreadable"]:
        output.append("- None")

    output.extend(
        [
            "",
            f"### Concurrently changing candidate files excluded ({len(data['unstable_files'])})",
            "",
        ]
    )
    for item in data["unstable_files"]:
        output.append(
            f"- `{markdown_escape(item['path'])}`: {markdown_escape(item['error'])}"
        )
    if not data["unstable_files"]:
        output.append("- None")

    if "files" in data:
        output.extend(
            [
                "",
                "## Complete candidate file inventory",
                "",
                "| Path | Extension | Lines | Bytes |",
                "|---|---|---:|---:|",
            ]
        )
        for item in data["files"]:
            output.append(
                f"| `{markdown_escape(item['path'])}` | `{item['extension']}` | "
                f"{item['lines']} | {item['bytes']} |"
            )

    return "\n".join(output) + "\n"


def main() -> int:
    args = parse_args()
    try:
        root = args.project.resolve(strict=True)
    except OSError as exc:
        print(f"ERROR: cannot resolve project path: {exc}", file=sys.stderr)
        return 2
    if not root.is_dir():
        print(f"ERROR: project is not a directory: {root}", file=sys.stderr)
        return 2
    if args.top < 0:
        print("ERROR: --top must be zero or greater", file=sys.stderr)
        return 2

    data = collect_inventory(root, include_files=not args.no_file_list)
    data["largest_files"] = data["largest_files"][: args.top]
    if args.format == "json":
        print(json.dumps(data, indent=2, ensure_ascii=False))
    else:
        print(render_markdown(data, args.top), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
