#!/usr/bin/env python3
"""Local evidence case indexing. Reads files; never loads or executes target code."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fnmatch
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys
import tempfile
import uuid

SCHEMA_VERSION = 1
DEFAULT_ROOT = r".\.Reviews"
ARRAY_INDEXES = ("artifacts", "evidence", "findings", "telemetry")
CATEGORIES = {"signatures", "telemetry", "encryption", "authentication", "credentials", "dependencies", "source", "reconstruction", "general"}
FINDING_STATUSES = {"observed", "inferred", "unresolved", "rejected", "stale"}
CONFIDENCES = {"unknown", "low", "medium", "high"}
CASE_STATUSES = {"inventory_only", "in_progress", "complete", "partial", "blocked"}
MODES = {"static", "telemetry", "reconstruction", "preview", "comparison"}


class CaseError(ValueError):
    """Expected input, scope, integrity, or state failure."""


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _timestamp(value):
    if not isinstance(value, str):
        return False
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).utcoffset() is not None
    except ValueError:
        return False


def _reparse(path):
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))


def check_path(path, must_exist=False):
    """Reject links/reparse points in every existing component, including ancestors."""
    path = Path(os.path.abspath(os.fspath(path)))
    for component in [*reversed(path.parents), path]:
        if os.path.lexists(component):
            if _reparse(component):
                raise CaseError("Symlink or reparse path refused: " + str(component))
    if must_exist and not path.exists():
        raise CaseError("Path does not exist: " + str(path))
    return path


def _within(path, root):
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def safe_destination(case, relative):
    case = check_path(case, must_exist=True)
    raw = os.fspath(relative)
    normalized = raw.replace("\\", "/")
    parts = PurePosixPath(normalized).parts
    if not raw or normalized.startswith("/") or not parts or any(p in ("..", ".") for p in parts) or ":" in normalized or "\x00" in normalized:
        raise CaseError("Expected a nonempty case-relative path without traversal")
    result = check_path(case.joinpath(*parts))
    if not _within(result, case) or result == case:
        raise CaseError("Destination escapes case")
    return result


safe_case_path = safe_destination


def _reject_constant(value):
    raise CaseError("Nonfinite JSON value refused")


def _unique_keys(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise CaseError("Duplicate JSON key refused: " + key)
        out[key] = value
    return out


def read_json(path):
    path = check_path(path, must_exist=True)
    with path.open("r", encoding="utf-8-sig") as stream:
        return json.load(stream, parse_constant=_reject_constant, object_pairs_hook=_unique_keys)


def _atomic_bytes(path, data):
    path = check_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    check_path(path.parent, must_exist=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(prefix=".xa-write-", dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        check_path(path)
        os.replace(temporary, path)
        temporary = None
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def write_json(path, data):
    _atomic_bytes(path, (json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8"))


atomic_json = write_json


def sha256_file(path):
    path = check_path(path, must_exist=True)
    if not path.is_file():
        raise CaseError("Expected regular file: " + str(path))
    before = path.stat()
    digest = hashlib.sha256()
    read_size = 0
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        while block := stream.read(1024 * 1024):
            digest.update(block)
            read_size += len(block)
        finished = os.fstat(stream.fileno())
    after = path.stat()
    identities = [(s.st_size, s.st_mtime_ns, s.st_ino, s.st_dev) for s in (before, opened, finished, after)]
    if len(set(identities)) != 1 or read_size != before.st_size:
        raise CaseError("File changed during read: " + str(path))
    return digest.hexdigest()


def snapshot_path(path, recursive=True):
    """Public snapshot API v1: checked file/tree bytes, never link traversal.

    Owns the existing analysis dependency algorithm. Callers project roles or
    their receipt shape; they must not replace byte hashes with timestamp caches.
    CaseError/OSError means the snapshot is unavailable, never an empty tree.
    """
    path = check_path(path, must_exist=True)
    if path.is_file():
        entries = [{"path": ".", "size": path.stat().st_size, "sha256": sha256_file(path)}]
        kind = "file"
    elif path.is_dir():
        entries = []
        pending = [path]
        while pending:
            directory = check_path(pending.pop(), must_exist=True)
            for child in sorted(directory.iterdir(), key=lambda value: value.name):
                relative = child.relative_to(path).as_posix()
                info = child.lstat()
                if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400):
                    raise CaseError("Linked dependency entry refused")
                if stat.S_ISDIR(info.st_mode):
                    entries.append({"path": relative, "kind": "directory"})
                    if recursive:
                        pending.append(child)
                elif stat.S_ISREG(info.st_mode):
                    # sha256_file validates all ancestors and pre/open/post
                    # identity; do not repeat those walks immediately before it.
                    digest = sha256_file(child)
                    after = child.stat()
                    if (info.st_size, info.st_mtime_ns, info.st_ino, info.st_dev) != (after.st_size, after.st_mtime_ns, after.st_ino, after.st_dev):
                        raise CaseError("Dependency changed while snapshotting")
                    entries.append({"path": relative, "size": info.st_size, "sha256": digest})
                else:
                    raise CaseError("Nonregular dependency entry refused")
        entries.sort(key=lambda value: value["path"])
        kind = "directory"
    else:
        raise CaseError("Dependency must be a file or directory")
    return {"path": str(path), "kind": kind, "recursive": recursive, "entries": entries}


def load_case(path):
    root = check_path(path, must_exist=True)
    if not root.is_dir():
        raise CaseError("Case must be a directory")
    data = read_json(safe_destination(root, "case.json"))
    if not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION:
        raise CaseError("Unsupported case schema")
    for key in ("case_id", "title", "goal", "created_utc", "source_root", "mode", "status"):
        if not isinstance(data.get(key), str) or not data[key]:
            raise CaseError("Invalid case field: " + key)
    if not isinstance(data.get("limitations"), list):
        raise CaseError("Case limitations must be an array")
    if not _timestamp(data["created_utc"]) or data["mode"] not in MODES or data["status"] not in CASE_STATUSES:
        raise CaseError("Invalid case timestamp, mode or status")
    return data


@contextmanager
def case_lock(case, allow_pending=False):
    load_case(case)
    if not allow_pending and safe_destination(case, "index/telemetry-import.pending.json").exists():
        raise CaseError("Pending telemetry transaction requires review/recovery before case mutation")
    lock = safe_destination(case, ".case.lock")
    try:
        descriptor = os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError as exc:
        raise CaseError("Case is locked; preserve the original .case.lock and use case_recovery.py inspect, then recover-copy when supported") from exc
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(json.dumps({"pid": os.getpid(), "created_utc": utc_now()}))
        yield
    finally:
        if os.path.lexists(lock):
            check_path(lock, must_exist=True)
            lock.unlink()


def _array(case, name):
    value = read_json(safe_destination(case, "index/" + name + ".json"))
    if not isinstance(value, list) or any(not isinstance(row, dict) for row in value):
        raise CaseError("Expected object array: " + name)
    return value


def _kind(path):
    with path.open("rb") as stream:
        head = stream.read(4096)
        if head.startswith(b"MZ"):
            if len(head) < 64:
                return "mz-unverified"
            offset = int.from_bytes(head[0x3C:0x40], "little")
            if offset > path.stat().st_size - 24:
                return "mz-unverified"
            stream.seek(offset)
            pe = stream.read(264)
            if not pe.startswith(b"PE\0\0") or len(pe) < 26:
                return "mz-unverified"
            optional_size = int.from_bytes(pe[20:22], "little")
            magic = int.from_bytes(pe[24:26], "little")
            directory = 96 if magic == 0x10B else 112 if magic == 0x20B else None
            if directory is None:
                return "pe"
            clr = 24 + directory + 14 * 8
            if optional_size >= directory + 15 * 8 and len(pe) >= clr + 8:
                if int.from_bytes(pe[clr:clr+4], "little") and int.from_bytes(pe[clr+4:clr+8], "little"):
                    return "pe-cli-candidate"
            return "pe-native-or-unresolved"
    if head.startswith(b"\x7fELF"):
        return "elf"
    if head[:4] in (b"\xfe\xed\xfa\xce", b"\xce\xfa\xed\xfe", b"\xfe\xed\xfa\xcf", b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca"):
        return "mach-o-or-java-candidate"
    if head.startswith((b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")):
        return "zip-container"
    if head.startswith(b"SQLite format 3\0"):
        return "sqlite"
    if b"\0" not in head:
        try:
            head.decode("utf-8-sig")
            return "text"
        except UnicodeDecodeError:
            pass
    return "binary-or-unknown"


def _artifact_id(relative):
    return "A-" + hashlib.sha256(relative.encode("utf-8")).hexdigest()[:20]


def _inventory_source(source, excludes=()):
    source = check_path(source, must_exist=True)
    if not source.is_dir() and not source.is_file():
        raise CaseError("Source must be a regular file or directory")
    rows, excluded, errors = [], [], []

    def accept(path, relative):
        if any(fnmatch.fnmatchcase(relative, pattern) for pattern in excludes):
            excluded.append({"path": relative, "reason": "explicit-pattern"})
            return False
        try:
            if _reparse(path):
                excluded.append({"path": relative, "reason": "symlink-or-reparse"})
                return False
        except OSError as exc:
            errors.append({"path": relative, "error": type(exc).__name__})
            return False
        return True

    def regular_file(path, relative):
        row = {"id": _artifact_id(relative), "relative_path": relative, "size": None, "sha256": None, "kind": "unknown", "status": "error"}
        try:
            check_path(path, must_exist=True)
            row["size"] = path.stat().st_size
            before = path.stat()
            row["kind"] = _kind(path)
            row["sha256"] = sha256_file(path)
            after = path.stat()
            if (before.st_size, before.st_mtime_ns, before.st_ino) != (after.st_size, after.st_mtime_ns, after.st_ino):
                raise CaseError("File changed during inventory")
            row["status"] = "indexed"
        except (OSError, CaseError) as exc:
            row["sha256"] = None
            row["error"] = type(exc).__name__
            errors.append({"path": relative, "error": type(exc).__name__})
        rows.append(row)

    def walk(directory):
        try:
            check_path(directory, must_exist=True)
            children = sorted(directory.iterdir(), key=lambda p: (p.name.casefold(), p.name))
        except (OSError, CaseError) as exc:
            errors.append({"path": directory.relative_to(source).as_posix(), "error": type(exc).__name__})
            return
        for child in children:
            relative = child.relative_to(source).as_posix()
            if not accept(child, relative):
                continue
            try:
                if child.is_dir():
                    walk(child)
                elif child.is_file():
                    regular_file(child, relative)
                else:
                    excluded.append({"path": relative, "reason": "not-regular-file"})
            except OSError as exc:
                errors.append({"path": relative, "error": type(exc).__name__})

    if source.is_file():
        if accept(source, source.name):
            regular_file(source, source.name)
    else:
        walk(source)
    rows.sort(key=lambda row: row["relative_path"])
    coverage = {
        "inventory": {"created_utc": utc_now(), "source_kind": "file" if source.is_file() else "directory", "indexed_files": sum(row["status"] == "indexed" for row in rows), "error_files": sum(row["status"] != "indexed" for row in rows), "excluded_entries": len(excluded), "exclusions": excluded, "errors": errors, "exclude_patterns": list(excludes), "complete": not excluded and not errors},
        "analysis": {"status": "not_started", "complete": False, "limitations": ["File inventory and format hints do not establish semantic analysis coverage."]},
    }
    return rows, coverage


def _md(value):
    return str(value).replace("\r", " ").replace("\n", " ").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("|", "\\|").replace("`", "'").replace("[", "\\[").replace("]", "\\]")


def telemetry_overview(findings, rows):
    """Count assessment records separately from source/capture endpoint records."""
    active = [r for r in findings if r.get("category") == "telemetry" and r.get("status") not in {"rejected", "stale"}]
    return {
        "finding_ids": [r["id"] for r in active],
        "assessed_findings": sum(r.get("status") in {"observed", "inferred"} for r in active),
        "unresolved_findings": sum(r.get("status") == "unresolved" for r in active),
        "source_endpoint_rows": sum(r.get("provenance") == "source-static" for r in rows),
        "supplied_capture_rows": sum(r.get("provenance") in {"supplied-log", "supplied-har"} for r in rows),
        "authored_scenario_rows": sum(r.get("provenance") == "authored-scenario" for r in rows),
        "unknown_provenance_rows": sum(r.get("provenance") == "unknown" for r in rows),
    }


def _summary(case):
    data = load_case(case)
    artifacts = _array(case, "artifacts")
    findings = _array(case, "findings")
    evidence = _array(case, "evidence")
    telemetry = _array(case, "telemetry")
    network = telemetry_overview(findings, telemetry)
    coverage = read_json(safe_destination(case, "index/coverage.json"))
    inv = coverage.get("inventory", {})
    lines = ["# " + _md(data["title"]), "", "Goal: " + _md(data["goal"]), "", "Case: `" + _md(data["case_id"]) + "`. Mode: `" + _md(data["mode"]) + "`. Status: `" + _md(data["status"]) + "`.", "", f"Inventory: {len(artifacts)} file records; {inv.get('indexed_files', 0)} hashed; {inv.get('error_files', 0)} file errors; {inv.get('excluded_entries', 0)} excluded entries. Evidence: {len(evidence)} records. Findings: {len(findings)}. Source-derived endpoint rows: {network['source_endpoint_rows']}; supplied-capture rows: {network['supplied_capture_rows']}; authored-scenario rows: {network['authored_scenario_rows']}; unknown-provenance rows: {network['unknown_provenance_rows']}.", "", "This summary describes indexed evidence. Inventory completeness is separate from semantic, decompilation and runtime coverage.", "", "| Finding | Category | Status | Confidence | Summary |", "| --- | --- | --- | --- | --- |"]
    position = lines.index("| Finding | Category | Status | Confidence | Summary |")
    lead = [f"Telemetry findings recorded: {len(network['finding_ids'])}; observed/inferred assessments: {network['assessed_findings']}; unresolved: {network['unresolved_findings']}. Capture row totals do not establish telemetry presence or absence.", ""]
    if not network['supplied_capture_rows']:
        lead += ["No imported runtime-capture records. Source evidence must be assessed separately; this count is not a no-telemetry conclusion.", ""]
    for finding in findings:
        if finding.get('id') not in network['finding_ids']:
            continue
        if finding.get('sensitivity') == 'restricted':
            lead += ["- Restricted telemetry assessment; details retained in the private case."]
        else:
            lead += ["- **" + _md(finding['title']) + "** (" + _md(finding['status']) + "): " + _md(finding['summary'])]
    if network['finding_ids']:
        lead.append("")
    lines[position:position] = lead
    for row in findings:
        restricted = row.get("sensitivity") == "restricted"
        summary = "Restricted details retained locally; omitted here." if restricted else row.get("title", "") + ": " + row.get("summary", "")
        lines.append("| " + " | ".join(_md(value) for value in [row.get("id", ""), row.get("category", ""), row.get("status", ""), row.get("confidence", ""), summary]) + " |")
    if not findings:
        lines.append("| None recorded | - | unresolved | unknown | No analysis findings have been recorded. |")
    lines += ["", "Indexes: [artifacts](index/artifacts.json), [evidence](index/evidence.json), [findings](index/findings.json), [coverage](index/coverage.json), [telemetry](index/telemetry.json).", "", "Limitations: " + "; ".join(_md(item) for item in data.get("limitations", [])), ""]
    if safe_destination(case, "viewer.html").is_file():
        lines += ["Local visualization: [open viewer](viewer.html). The viewer contains private case data, including exact sensitive findings when recorded.", ""]
    if safe_destination(case, "Endpoint Report.md").is_file():
        lines += ["Endpoint report: [full routes, request fields and capture/evidence details](Endpoint%20Report.md). Select Endpoints in the offline viewer for expandable records.", ""]
    analysis = coverage.get("analysis", {})
    lines += ["Analysis declaration: status `" + _md(analysis.get("status", "not_started")) + "`; scope: " + _md(analysis.get("scope", "not declared")) + ". A declared completion is an analyst statement, not an automated semantic or runtime verdict.", ""]
    _atomic_bytes(safe_destination(case, "Summary.md"), "\n".join(lines).encode("utf-8"))


def init_case(source, goal, root=DEFAULT_ROOT, name=None, mode="static", excludes=()):
    source = check_path(source, must_exist=True)
    root = check_path(root)
    if not isinstance(goal, str) or not goal.strip():
        raise CaseError("A concrete goal is required")
    if source.is_dir() and _within(root, source):
        raise CaseError("Review root is inside the source; choose --root outside the read-only input tree")
    title = (name or source.stem or source.name).strip()
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", title).strip("-_")[:64] or "review"
    case_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + slug + "-" + uuid.uuid4().hex[:8]
    root.mkdir(parents=True, exist_ok=True)
    case = check_path(root / case_id)
    case.mkdir(exist_ok=False)
    for directory in ("index", "restricted", "restricted/raw", "restricted/findings", "work", "exports"):
        safe_destination(case, directory).mkdir(exist_ok=True)
    record = {"schema_version": SCHEMA_VERSION, "case_id": case_id, "title": title, "goal": goal.strip(), "created_utc": utc_now(), "source_root": str(source), "mode": mode, "status": "inventory_only", "limitations": ["Targets were not loaded or executed.", "Format labels are lightweight hints, not complete parser validation.", "Restricted storage is separated but is not encrypted or an operating-system access-control guarantee."]}
    write_json(safe_destination(case, "case.json"), record)
    with case_lock(case):
        artifacts, coverage = _inventory_source(source, excludes)
        write_json(safe_destination(case, "index/artifacts.json"), artifacts)
        write_json(safe_destination(case, "index/coverage.json"), coverage)
        for name in ("evidence", "findings", "telemetry"):
            write_json(safe_destination(case, "index/" + name + ".json"), [])
        write_json(safe_destination(case, "index/inventory-receipt.json"), {"sha256": sha256_file(safe_destination(case, "index/artifacts.json")), "created_utc": utc_now(), "immutable": True})
        _summary(case)
    return case


def inventory_case(case):
    load_case(case)
    raise CaseError("Inventory is immutable. Use validate --check-source; create a new case for changed inputs.")


def mark_in_progress(case):
    """Promote initial status after adding analysis evidence; caller holds case_lock."""
    record = load_case(case)
    if record["status"] in {"inventory_only", "complete"}:
        coverage = read_json(safe_destination(case, "index/coverage.json"))
        analysis = coverage.setdefault("analysis", {})
        analysis["complete"] = False
        analysis["status"] = "in_progress"
        if record["status"] == "complete":
            analysis["limitations"] = list(dict.fromkeys([*analysis.get("limitations", []), "Records were added after earlier completion; reconfirm analysis coverage."]))
            if record.get("status_declaration"):
                record.setdefault("status_history", []).append(record.pop("status_declaration"))
        write_json(safe_destination(case, "index/coverage.json"), coverage)
        record["status"] = "in_progress"
        write_json(safe_destination(case, "case.json"), record)


def _ids(rows, label):
    identifiers = []
    for row in rows:
        value = row.get("id")
        if not isinstance(value, str) or not value:
            raise CaseError("Invalid " + label + " id")
        identifiers.append(value)
    if len(identifiers) != len(set(identifiers)):
        raise CaseError("Duplicate " + label + " id")
    return set(identifiers)


def _references(values, existing, label):
    if not isinstance(values, list) or any(not isinstance(v, str) for v in values):
        raise CaseError(label + " must be a string array")
    missing = set(values) - existing
    if missing:
        raise CaseError("Unknown " + label + ": " + ", ".join(sorted(missing)))


def add_evidence(case, file, kind, label, artifact_ids=(), tool="manual", tool_version="unrecorded", scope="unspecified"):
    source = check_path(file, must_exist=True)
    if not source.is_file():
        raise CaseError("Evidence input must be a regular file")
    for key, value in {"kind": kind, "label": label, "tool": tool, "tool_version": tool_version, "scope": scope}.items():
        if not isinstance(value, str) or not value.strip():
            raise CaseError("Evidence " + key + " is required")
    with case_lock(case):
        _references(list(artifact_ids), _ids(_array(case, "artifacts"), "artifact"), "artifact_ids")
        evidence = _array(case, "evidence")
        eid = "E-" + uuid.uuid4().hex[:20]
        suffix = source.suffix if re.fullmatch(r"\.[A-Za-z0-9]{1,12}", source.suffix) else ".bin"
        relative = "restricted/raw/" + eid + suffix
        destination = safe_destination(case, relative)
        original_hash = sha256_file(source)
        with source.open("rb") as incoming, destination.open("xb") as outgoing:
            while block := incoming.read(1024 * 1024):
                outgoing.write(block)
            outgoing.flush()
            os.fsync(outgoing.fileno())
        if sha256_file(source) != original_hash or sha256_file(destination) != original_hash:
            raise CaseError("Evidence input changed while copying; retained unindexed raw copy for inspection")
        row = {"id": eid, "kind": kind, "label": label, "path": relative, "sha256": original_hash, "artifact_ids": list(artifact_ids), "tool": tool, "tool_version": tool_version, "created_utc": utc_now(), "scope": scope, "status": "captured"}
        evidence.append(row)
        write_json(safe_destination(case, "index/evidence.json"), evidence)
        mark_in_progress(case)
        _summary(case)
        return row


def add_finding(case, finding):
    if not isinstance(finding, dict):
        raise CaseError("Finding must be an object")
    allowed = {"id", "category", "title", "summary", "status", "evidence_ids", "artifact_ids", "confidence", "sensitivity", "value", "locator"}
    if set(finding) - allowed:
        raise CaseError("Unexpected finding fields: " + ", ".join(sorted(set(finding) - allowed)))
    row = dict(finding)
    for key in ("category", "title", "summary", "status", "confidence", "sensitivity"):
        if not isinstance(row.get(key), str) or not row[key].strip():
            raise CaseError("Finding " + key + " is required")
    if row["category"] not in CATEGORIES or row["status"] not in FINDING_STATUSES or row["confidence"] not in CONFIDENCES or row["sensitivity"] not in ("public", "restricted"):
        raise CaseError("Invalid finding category, status, confidence or sensitivity")
    if row["category"] == "credentials" and row["sensitivity"] != "restricted":
        raise CaseError("Credential findings must be restricted")
    for key in ("value", "locator"):
        if key in row and not isinstance(row[key], str):
            raise CaseError("Finding " + key + " must be a string")
    if "id" in row and not re.fullmatch(r"F-[A-Za-z0-9_-]{1,64}", str(row["id"])):
        raise CaseError("Finding id must use F- plus letters, numbers, underscore or hyphen")
    row.setdefault("id", "F-" + uuid.uuid4().hex[:20])
    with case_lock(case):
        findings = _array(case, "findings")
        if row["id"] in _ids(findings, "finding"):
            raise CaseError("Finding id already exists; records are append-only")
        _references(row.get("artifact_ids"), _ids(_array(case, "artifacts"), "artifact"), "artifact_ids")
        _references(row.get("evidence_ids"), _ids(_array(case, "evidence"), "evidence"), "evidence_ids")
        if row["status"] == "observed" and not row["evidence_ids"]:
            raise CaseError("Observed findings require captured evidence")
        findings.append(row)
        write_json(safe_destination(case, "index/findings.json"), findings)
        mark_in_progress(case)
        _summary(case)
    return row


def search(case, query, limit=100, include_sensitive=False):
    load_case(case)
    if limit < 1 or limit > 10000:
        raise CaseError("Limit must be between 1 and 10000")
    query = query.casefold()
    matches = []
    for name in ("artifacts", "findings", "evidence"):
        for row in _array(case, name):
            if name == "findings" and row.get("sensitivity") == "restricted" and not include_sensitive:
                display = {key: row.get(key) for key in ("id", "category", "status", "sensitivity")}
            elif name == "artifacts":
                display = {key: row.get(key) for key in ("id", "relative_path", "kind", "status", "sha256")}
            else:
                display = row
            if query in json.dumps(row, ensure_ascii=False).casefold():
                matches.append({"index": name, **display})
    return {"matches": matches[:limit], "total_matches": len(matches), "displayed": min(len(matches), limit), "truncated": len(matches) > limit, "scope": "indexed records including private finding values; raw contents not searched", "sensitive_values_displayed": include_sensitive}


def validate_case(case, check_source=False):
    case = check_path(case, must_exist=True)
    data = load_case(case)
    errors = []
    if safe_destination(case, "index/telemetry-import.pending.json").exists():
        errors.append("Pending telemetry transaction requires review/recovery")
    indexes = {name: _array(case, name) for name in ARRAY_INDEXES}
    ids = {name: _ids(rows, name) for name, rows in indexes.items()}
    receipt = read_json(safe_destination(case, "index/inventory-receipt.json"))
    if receipt.get("sha256") != sha256_file(safe_destination(case, "index/artifacts.json")):
        errors.append("Artifact inventory differs from its immutable receipt")
    coverage = read_json(safe_destination(case, "index/coverage.json"))
    analysis = coverage.get("analysis", {}) if isinstance(coverage, dict) else {}
    if not isinstance(analysis, dict) or analysis.get("status") not in {"not_started", "in_progress", "partial", "complete", "blocked"} or type(analysis.get("complete")) is not bool:
        errors.append("Analysis coverage status/complete fields invalid")
    elif analysis["complete"] != (analysis["status"] == "complete"):
        errors.append("Analysis coverage status and complete flag disagree")
    elif analysis["complete"] and (not isinstance(analysis.get("scope"), str) or not analysis["scope"].strip()):
        errors.append("Complete analysis has no declared scope")
    for row in indexes["artifacts"]:
        relative = row.get("relative_path", "")
        normalized = str(relative).replace("\\", "/")
        if not normalized or normalized.startswith("/") or ":" in normalized or ".." in PurePosixPath(normalized).parts:
            errors.append("Artifact has unsafe relative path: " + row["id"])
        if row.get("status") == "indexed" and (not re.fullmatch(r"[0-9a-f]{64}", str(row.get("sha256", ""))) or type(row.get("size")) is not int or row["size"] < 0):
            errors.append("Artifact has invalid identity: " + row["id"])
    for row in indexes["evidence"]:
        try:
            if not _timestamp(row.get("created_utc")) or row.get("status") not in {"captured", "historical", "unverified", "stale"}:
                errors.append("Evidence timestamp or status invalid: " + row["id"])
            if any(not isinstance(row.get(key), str) or not row[key] for key in ("kind", "label", "tool", "tool_version", "scope")):
                errors.append("Evidence metadata invalid: " + row["id"])
            _references(row.get("artifact_ids"), ids["artifacts"], "artifact_ids")
            path = safe_destination(case, row.get("path", ""))
            if not path.is_file() or sha256_file(path) != row.get("sha256"):
                errors.append("Evidence missing or changed: " + row["id"])
        except (CaseError, OSError) as exc:
            errors.append("Invalid evidence reference: " + row["id"] + " (" + type(exc).__name__ + ")")
    for row in indexes["findings"]:
        try:
            if row.get("category") not in CATEGORIES or row.get("status") not in FINDING_STATUSES or row.get("confidence") not in CONFIDENCES or row.get("sensitivity") not in ("public", "restricted"):
                errors.append("Finding classification invalid: " + row["id"])
            if any(key in row and not isinstance(row[key], str) for key in ("value", "locator")):
                errors.append("Finding value/locator type invalid: " + row["id"])
            if row.get("category") == "credentials" and row.get("sensitivity") != "restricted":
                errors.append("Credential finding must have restricted sensitivity: " + row["id"])
            if row.get("status") == "observed" and not row.get("evidence_ids"):
                errors.append("Observed finding has no evidence: " + row["id"])
            _references(row.get("artifact_ids"), ids["artifacts"], "artifact_ids")
            _references(row.get("evidence_ids"), ids["evidence"], "evidence_ids")
        except (CaseError, OSError) as exc:
            errors.append("Invalid finding reference: " + row["id"] + " (" + type(exc).__name__ + ")")
    for row in indexes["telemetry"]:
        if row.get("evidence_id") not in ids["evidence"]:
            errors.append("Telemetry evidence missing: " + row["id"])
        if type(row.get("count")) is not int or row["count"] < 0:
            errors.append("Telemetry count invalid: " + row["id"])
        if row.get("port") is not None and (type(row["port"]) is not int or not 0 <= row["port"] <= 65535):
            errors.append("Telemetry port invalid: " + row["id"])
    if safe_destination(case, "index/endpoints.json").exists() or safe_destination(case, "index/endpoint-receipt.json").exists():
        try:
            import endpoint_details
            endpoint_details.load_index(case)
        except (ValueError, OSError, TypeError, KeyError):
            errors.append("Endpoint detail index invalid or stale; rebuild its reviewed snapshot")
    source_result = "not_checked"
    if check_source:
        current, current_coverage = _inventory_source(data["source_root"], coverage.get("inventory", {}).get("exclude_patterns", []))
        old_map = {r["relative_path"]: (r.get("sha256"), r.get("size"), r.get("status")) for r in indexes["artifacts"]}
        new_map = {r["relative_path"]: (r.get("sha256"), r.get("size"), r.get("status")) for r in current}
        prior_exclusions = coverage.get("inventory", {}).get("exclusions", [])
        same_scope = prior_exclusions == current_coverage["inventory"]["exclusions"]
        source_result = "matches" if old_map == new_map and same_scope and not current_coverage["inventory"]["errors"] else "changed_or_unreadable"
        if source_result != "matches":
            errors.append("Source snapshot changed or became unreadable; create a new case and re-evaluate dependent findings")
    return {"valid": not errors, "errors": errors, "source_status": source_result, "scope": "index references, saved evidence hashes and optional source inventory; not semantic or runtime verification", "counts": {name: len(rows) for name, rows in indexes.items()}}


def summarize(case):
    with case_lock(case):
        _summary(case)
    return safe_destination(case, "Summary.md")


def set_status(case, status, limitations=(), analysis=None):
    if status not in CASE_STATUSES:
        raise CaseError("Invalid case status")
    if not isinstance(limitations, (tuple, list)) or any(not isinstance(value, str) or not value.strip() for value in limitations):
        raise CaseError("Limitations must be nonempty strings")
    with case_lock(case):
        record = load_case(case)
        coverage = read_json(safe_destination(case, "index/coverage.json"))
        previous_analysis = coverage.get("analysis", {})
        declared = dict(previous_analysis)
        if analysis is not None:
            if not isinstance(analysis, dict) or set(analysis) - {"scope", "status", "complete", "limitations", "counts"}:
                raise CaseError("Analysis declaration accepts scope, status, complete, limitations and counts only")
            declared.update(analysis)
            if not isinstance(declared.get("scope"), str) or not declared["scope"].strip():
                raise CaseError("Analysis declaration requires a nonempty scope")
            if declared.get("status") not in {"not_started", "in_progress", "partial", "complete", "blocked"} or type(declared.get("complete")) is not bool:
                raise CaseError("Analysis status/complete fields invalid")
            if declared["complete"] != (declared["status"] == "complete"):
                raise CaseError("Analysis status and complete flag disagree")
            if not isinstance(declared.get("limitations"), list) or any(not isinstance(value, str) or not value.strip() for value in declared["limitations"]):
                raise CaseError("Analysis limitations must be a string array")
            counts = declared.get("counts", {})
            if not isinstance(counts, dict) or any(not isinstance(key, str) or type(value) is not int or value < 0 for key, value in counts.items()):
                raise CaseError("Analysis counts must be named nonnegative integers")
            declared["limitations"] = list(dict.fromkeys([*previous_analysis.get("limitations", []), *declared["limitations"]]))
            declared["declared_utc"] = utc_now()
            declared["declaration_kind"] = "analyst_assertion"
        validation = validate_case(case)
        if status == "complete":
            if not validation["valid"]:
                raise CaseError("Complete status requires passing structural integrity validation")
            if declared.get("complete") is not True or not declared.get("scope"):
                raise CaseError("Complete status requires an explicit complete analysis scope via --analysis-json")
        record["status"] = status
        record["limitations"] = list(dict.fromkeys([*record["limitations"], *limitations]))
        record["status_declaration"] = {"created_utc": utc_now(), "status": status, "kind": "analyst_assertion", "structural_validation": "pass" if validation["valid"] else "failed", "source_freshness": "not_checked", "limits": "No automatic semantic, decompilation or runtime acceptance"}
        if analysis is not None:
            coverage["analysis"] = declared
            write_json(safe_destination(case, "index/coverage.json"), coverage)
        write_json(safe_destination(case, "case.json"), record)
        _summary(case)
        return {"case_id": record["case_id"], "status": status, "analysis": declared, "declaration": record["status_declaration"]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("init", help="Create a unique case and immutable file inventory")
    p.add_argument("--source", required=True)
    p.add_argument("--goal", required=True)
    p.add_argument("--root", default=DEFAULT_ROOT)
    p.add_argument("--name")
    p.add_argument("--mode", choices=["static", "telemetry", "reconstruction", "preview", "comparison"], default="static")
    p.add_argument("--exclude", action="append", default=[], help="Case-sensitive relative path glob; every omitted entry is accounted for")
    for command in ("inventory", "search", "add-evidence", "add-finding", "validate", "summarize", "set-status"):
        p = sub.add_parser(command)
        p.add_argument("--case", required=True)
        if command == "search":
            p.add_argument("--query", required=True)
            p.add_argument("--limit", type=int, default=100)
            p.add_argument("--include-sensitive", action="store_true", help="Print exact restricted finding fields, including values")
        elif command == "add-evidence":
            p.add_argument("--file", required=True)
            p.add_argument("--kind", required=True)
            p.add_argument("--label", required=True)
            p.add_argument("--artifact-id", action="append", default=[])
            p.add_argument("--tool", default="manual")
            p.add_argument("--tool-version", default="unrecorded")
            p.add_argument("--scope", required=True)
        elif command == "add-finding":
            p.add_argument("--json", required=True, dest="json_file")
        elif command == "validate":
            p.add_argument("--check-source", action="store_true")
        elif command == "set-status":
            p.add_argument("--status", required=True, choices=sorted(CASE_STATUSES))
            p.add_argument("--limitation", action="append", default=[])
            p.add_argument("--analysis-json", help="Scoped analyst declaration; does not replace inventory or telemetry coverage")
    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            result = {"case": str(init_case(args.source, args.goal, args.root, args.name, args.mode, args.exclude))}
        elif args.command == "inventory":
            result = inventory_case(args.case)
        elif args.command == "search":
            result = search(args.case, args.query, args.limit, args.include_sensitive)
        elif args.command == "add-evidence":
            result = add_evidence(args.case, args.file, args.kind, args.label, args.artifact_id, args.tool, args.tool_version, args.scope)
        elif args.command == "add-finding":
            row = add_finding(args.case, read_json(args.json_file))
            result = {key: row[key] for key in ("id", "category", "status", "sensitivity")}
        elif args.command == "validate":
            # Lock ensures we do not read another cooperating writer's partial multi-file mutation.
            with case_lock(args.case, allow_pending=True):
                result = validate_case(args.case, args.check_source)
        elif args.command == "set-status":
            result = set_status(args.case, args.status, args.limitation, read_json(args.analysis_json) if args.analysis_json else None)
        else:
            result = {"summary": str(summarize(args.case))}
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
        return 1 if isinstance(result, dict) and result.get("valid") is False else 0
    except (CaseError, OSError, json.JSONDecodeError) as exc:
        # Do not echo source lines, supplied finding objects, or raw JSON decoder excerpts.
        message = str(exc) if isinstance(exc, CaseError) else type(exc).__name__
        print(json.dumps({"error": message}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
