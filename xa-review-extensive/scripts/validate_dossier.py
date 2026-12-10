#!/usr/bin/env python3
"""Validate the structural manifest of an extensive XA review dossier."""

from __future__ import annotations

import argparse
import json
import os
import stat
import sys
from pathlib import Path
from typing import Any


REQUIRED_FILES = (
    "README.md",
    "01-overview.md",
    "02-architecture.md",
    "03-errors.md",
    "04-suggestions.md",
    "05-security.md",
    "06-tests-build.md",
    "07-codex-crosscheck.md",
    "08-action-plan.md",
    "09-workloads-baselines.md",
    "10-experiments-evidence.md",
    "11-ai-engineering-system.md",
)

SUBSTANTIVE_WARNING_BYTES = 100
SUBSTANTIVE_WARNING_NONBLANK_LINES = 5
CONCISE_STATUS_MARKERS = ("CLEAN", "NOT APPLICABLE", "INSUFFICIENT EVIDENCE")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Check the 12-file extensive XA review manifest and basic non-empty structure. "
            "This does not validate claims, citations, coverage, or evidence quality."
        )
    )
    parser.add_argument("review_directory", type=Path)
    parser.add_argument("--json", action="store_true", help="Emit JSON")
    return parser.parse_args()


def is_link_like(path: Path) -> bool:
    try:
        if path.is_symlink():
            return True
        if os.name == "nt":
            attributes = getattr(os.lstat(path), "st_file_attributes", 0)
            reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
            if attributes & reparse_flag:
                return True
        is_junction = getattr(path, "is_junction", None)
        return bool(is_junction and is_junction())
    except FileNotFoundError:
        return False
    except OSError:
        return True


def first_link_like_component(path: Path) -> Path | None:
    absolute = path.absolute()
    current = Path(absolute.anchor)
    for part in absolute.parts[1:]:
        current /= part
        if is_link_like(current):
            return current
        if not current.exists():
            break
    return None


def validate(root: Path) -> dict[str, Any]:
    files: list[dict[str, Any]] = []
    errors: list[str] = []
    warnings: list[str] = []

    requested_root = root.absolute()
    unsafe_component = first_link_like_component(requested_root)
    if unsafe_component is not None:
        return {
            "review_directory": str(requested_root),
            "valid": False,
            "files": [],
            "errors": [
                "Review directory path must not traverse a symlink, Windows junction, "
                f"reparse point, or inaccessible component: {unsafe_component}"
            ],
            "warnings": [],
        }
    try:
        root = requested_root.resolve(strict=False)
    except OSError as exc:
        return {
            "review_directory": str(requested_root),
            "valid": False,
            "files": [],
            "errors": [f"Cannot resolve review directory: {exc}"],
            "warnings": [],
        }

    if not root.exists():
        return {
            "review_directory": str(root),
            "valid": False,
            "files": [],
            "errors": ["Review directory does not exist."],
            "warnings": [],
        }
    if not root.is_dir():
        return {
            "review_directory": str(root),
            "valid": False,
            "files": [],
            "errors": ["Review path is not a directory."],
            "warnings": [],
        }

    for name in REQUIRED_FILES:
        path = root / name
        if is_link_like(path):
            errors.append(f"Required file must not be a symlink or junction: {name}")
            files.append({"name": name, "present": True, "safe_path": False})
            continue
        if not path.is_file():
            errors.append(f"Missing required file: {name}")
            files.append({"name": name, "present": False})
            continue
        try:
            raw = path.read_bytes()
        except OSError as exc:
            errors.append(f"Cannot read {name}: {exc}")
            files.append({"name": name, "present": True, "readable": False})
            continue
        text = raw.decode("utf-8-sig", errors="replace")
        nonblank_lines = sum(1 for line in text.splitlines() if line.strip())
        record = {
            "name": name,
            "present": True,
            "readable": True,
            "bytes": len(raw),
            "lines": len(text.splitlines()),
            "nonblank_lines": nonblank_lines,
        }
        files.append(record)
        if not raw or not nonblank_lines:
            errors.append(f"Required file is empty: {name}")
            continue
        upper_text = text.upper()
        concise_status = any(marker in upper_text for marker in CONCISE_STATUS_MARKERS)
        if (
            len(raw) < SUBSTANTIVE_WARNING_BYTES
            or nonblank_lines < SUBSTANTIVE_WARNING_NONBLANK_LINES
        ) and not concise_status:
            warnings.append(
                f"Required file is concise ({len(raw)} bytes, {nonblank_lines} nonblank lines): "
                f"{name}. This is allowed; verify it states audited scope/evidence rather than a placeholder."
            )
        first_nonblank = next((line.strip() for line in text.splitlines() if line.strip()), "")
        if not first_nonblank.startswith("#"):
            warnings.append(f"Required Markdown file does not begin with a heading: {name}")

    expected = set(REQUIRED_FILES)
    extra_markdown = sorted(
        path.name
        for path in root.glob("*.md")
        if path.is_file() and path.name not in expected
    )
    if extra_markdown:
        warnings.append(
            "Additional top-level Markdown files are not part of the canonical manifest: "
            + ", ".join(extra_markdown)
        )
    scratch = root / ".scratch"
    if scratch.exists():
        warnings.append(
            "A .scratch directory remains; remove the run-owned scratch after verified transfer "
            "or disclose why it was retained."
        )

    return {
        "review_directory": str(root),
        "valid": not errors,
        "required_file_count": len(REQUIRED_FILES),
        "files": files,
        "errors": errors,
        "warnings": warnings,
    }


def render_text(result: dict[str, Any]) -> str:
    output = [f"Review directory: {result['review_directory']}"]
    if "required_file_count" in result:
        output.append(f"Required files: {result['required_file_count']}")
    for item in result.get("files", []):
        if not item.get("present"):
            output.append(f"MISSING  {item['name']}")
        elif item.get("safe_path") is False:
            output.append(f"ERROR    {item['name']} (symlink/junction not allowed)")
        elif not item.get("readable", True):
            output.append(f"ERROR    {item['name']} (unreadable)")
        else:
            output.append(
                f"PRESENT  {item['name']:<36} "
                f"{item['lines']:>5} lines  {item['bytes']:>7} bytes"
            )
    for warning in result.get("warnings", []):
        output.append(f"WARNING: {warning}")
    for error in result.get("errors", []):
        output.append(f"ERROR: {error}")
    output.append("VALID" if result.get("valid") else "INVALID")
    return "\n".join(output) + "\n"


def main() -> int:
    args = parse_args()
    result = validate(args.review_directory)
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(render_text(result), end="")
    return 0 if result.get("valid") else 1


if __name__ == "__main__":
    raise SystemExit(main())
