#!/usr/bin/env python3
"""Import supplied connection evidence without collecting or executing traffic."""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import hashlib
import io
import ipaddress
import json
import os
from pathlib import Path
import re
import stat
import sys
from urllib.parse import urlsplit
import uuid

import xa_re as core

VERSION = "1.0"
MAX_INPUT_BYTES = 64 * 1024 * 1024
PROVENANCE = {"supplied-log", "supplied-har", "source-static", "authored-scenario", "unknown"}
FORMATS = {"auto", "json", "jsonl", "csv", "har"}
INDEX_PATHS = ("index/evidence.json", "index/telemetry.json", "index/coverage.json", "index/telemetry-imports.json")
JOURNAL = "index/telemetry-import.pending.json"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _regular_input(path: Path) -> Path:
    absolute = path.absolute()
    for part in (absolute, *absolute.parents):
        info = part.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError("Input symlink or reparse point refused")
    if not absolute.is_file():
        raise ValueError("Input must be a regular file")
    return absolute


def _strict_json(text: str):
    def invalid_constant(_):
        raise ValueError("Non-finite JSON number")
    def unique_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON object key")
            result[key] = value
        return result
    return json.loads(text, parse_constant=invalid_constant, object_pairs_hook=unique_keys)


def _integer(value, name: str, minimum: int = 0, maximum: int | None = None, optional: bool = False):
    if optional and value in (None, ""):
        return None
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise ValueError(f"Invalid {name}")
    if isinstance(value, str) and not re.fullmatch(r"[0-9]+", value):
        raise ValueError(f"Invalid {name}")
    result = int(value)
    if result < minimum or maximum is not None and result > maximum:
        raise ValueError(f"Invalid {name}")
    return result


def endpoint(value) -> tuple[str, int | None, str | None]:
    """Keep hostname/IP only. Paths, userinfo, queries and fragments stay raw-only."""
    if not isinstance(value, str) or not value.strip() or len(value) > 16384:
        raise ValueError("Missing or invalid destination")
    value = value.strip()
    if any(ord(c) < 32 for c in value):
        raise ValueError("Invalid destination characters")
    try:
        address = ipaddress.ip_address(value)
        return str(address), None, None
    except ValueError:
        pass
    parsed = urlsplit(value if "://" in value else "//" + value)
    if parsed.scheme and parsed.scheme.lower() not in {"http", "https", "ws", "wss", "tcp", "udp", "ftp"}:
        raise ValueError("Unsupported destination scheme")
    hostname = parsed.hostname
    if not hostname:
        raise ValueError("Missing destination hostname")
    try:
        hostname = str(ipaddress.ip_address(hostname))
    except ValueError:
        hostname = hostname.encode("idna").decode("ascii").lower().rstrip(".")
        if len(hostname) > 253 or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part) for part in hostname.split(".")):
            raise ValueError("Invalid destination hostname")
    port = parsed.port
    scheme = parsed.scheme.lower() or None
    if port is None and scheme in {"https", "wss"}:
        port = 443
    elif port is None and scheme in {"http", "ws"}:
        port = 80
    return hostname, port, scheme


def _process(value) -> str:
    if value in (None, ""):
        return "unknown"
    if not isinstance(value, str) or len(value) > 4096 or any(ord(c) < 32 for c in value):
        raise ValueError("Invalid process identity")
    # This field is an executable/path identity, never a command line.
    name = value.replace("\\", "/").rsplit("/", 1)[-1]
    if not re.fullmatch(r"[\w .-]{1,128}", name, re.UNICODE):
        raise ValueError("Process field must be a name/path, not arguments")
    if re.search(r"\.(?:exe|dll|py|js|sh|cmd|bat)\s+\S", name, re.I):
        raise ValueError("Process arguments are not display fields")
    return name


def _timestamp(value):
    if value in (None, ""):
        return None
    if not isinstance(value, str) or len(value) > 50:
        raise ValueError("Invalid timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("Timestamp must be ISO 8601") from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("Timestamp requires an explicit timezone")
    return parsed.astimezone(timezone.utc).isoformat()


def normalize(row: dict, evidence_id: str, row_number: int, default_provenance: str) -> dict:
    if not isinstance(row, dict):
        raise ValueError("Record must be an object")
    host, inferred_port, scheme = endpoint(row.get("destination"))
    port = _integer(row.get("port", inferred_port), "port", maximum=65535, optional=True)
    protocol = row.get("protocol") or scheme or "unknown"
    if not isinstance(protocol, str) or not re.fullmatch(r"[A-Za-z0-9.+_-]{1,32}", protocol):
        raise ValueError("Invalid protocol")
    direction = row.get("direction") or "unknown"
    if direction not in {"inbound", "outbound", "unknown", "listener"}:
        raise ValueError("Invalid direction")
    provenance = row.get("provenance") or default_provenance
    if provenance not in PROVENANCE:
        raise ValueError("Invalid provenance")
    status = {"source-static": "source-only", "authored-scenario": "simulated", "unknown": "unresolved"}.get(provenance, "observed-record")
    return {
        "id": f"T-{evidence_id[2:]}-{row_number:08d}",
        "timestamp": _timestamp(row.get("timestamp")),
        "process": _process(row.get("process")),
        "destination": host,
        "port": port,
        "protocol": protocol.lower(),
        "direction": direction,
        "count": _integer(row.get("count", 1), "count", maximum=9007199254740991),
        "provenance": provenance,
        "evidence_id": evidence_id,
        "status": status,
    }


def parse_records(raw: bytes, format_name: str, evidence_id: str, provenance: str | None = None):
    text = raw.decode("utf-8-sig")
    records = []
    failures = []
    blanks = 0
    if format_name in {"json", "har"}:
        data = _strict_json(text)
        if format_name == "har":
            if not isinstance(data, dict) or not isinstance(data.get("log"), dict) or not isinstance(data["log"].get("entries"), list):
                raise ValueError("HAR requires log.entries array")
            for number, entry in enumerate(data["log"]["entries"], 1):
                if not isinstance(entry, dict) or not isinstance(entry.get("request"), dict):
                    records.append((number, None))
                else:
                    records.append((number, {"timestamp": entry.get("startedDateTime"), "destination": entry["request"].get("url"), "process": "unknown", "direction": "outbound", "count": 1}))
        else:
            if isinstance(data, dict):
                data = data.get("events")
            if not isinstance(data, list):
                raise ValueError("JSON requires an array or an events array")
            records = list(enumerate(data, 1))
    elif format_name == "jsonl":
        for number, line in enumerate(text.splitlines(), 1):
            if not line.strip():
                blanks += 1
                continue
            try:
                records.append((number, _strict_json(line)))
            except (ValueError, json.JSONDecodeError):
                failures.append({"row": number, "reason": "Malformed JSON record"})
    elif format_name == "csv":
        reader = csv.DictReader(io.StringIO(text, newline=""), strict=True)
        if not reader.fieldnames or "destination" not in reader.fieldnames or len(reader.fieldnames) != len(set(reader.fieldnames)):
            raise ValueError("CSV needs unique columns including destination")
        # An irrecoverably malformed CSV aborts the import rather than guessing row boundaries.
        for row in reader:
            number = reader.line_num
            if None in row or any(value is None for value in row.values()):
                failures.append({"row": number, "reason": "CSV column count mismatch"})
            else:
                records.append((number, row))
    else:
        raise ValueError("Unsupported import format")
    normalized = []
    default = provenance or ("supplied-har" if format_name == "har" else "supplied-log")
    for number, row in records:
        try:
            normalized.append(normalize(row, evidence_id, number, default))
        except (ValueError, TypeError, UnicodeError):
            # Never copy source values or exception messages into public diagnostics.
            failures.append({"row": number, "reason": "Invalid connection fields; inspect restricted source"})
    total = len(records) + len([r for r in failures if r["reason"] in {"Malformed JSON record", "CSV column count mismatch"}])
    assert total == len(normalized) + len(failures)
    return normalized, {"records_total": total, "records_parsed": len(normalized), "records_rejected": len(failures), "blank_lines": blanks, "represented_count": sum(r["count"] for r in normalized), "missing_timestamps": sum(r["timestamp"] is None for r in normalized), "errors": sorted(failures, key=lambda r: r["row"])}


def import_capture(case: Path, input_path: Path, format_name: str = "auto", provenance: str | None = None) -> dict:
    case = case.absolute()
    core.load_case(case)
    source = _regular_input(input_path)
    if source.is_relative_to(case / "index") or source.is_relative_to(case / "restricted"):
        raise ValueError("Input cannot be a case index or previously retained raw evidence")
    before = source.stat()
    if before.st_size > MAX_INPUT_BYTES:
        raise ValueError("Input exceeds 64 MiB; split into documented capture parts first")
    raw = source.read_bytes()
    after = source.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns) or len(raw) != before.st_size:
        raise ValueError("Input changed while being captured")
    sha256 = hashlib.sha256(raw).hexdigest()
    if core.sha256_file(source) != sha256:
        raise ValueError("Input changed while being captured")
    if format_name == "auto":
        format_name = {".json": "json", ".jsonl": "jsonl", ".ndjson": "jsonl", ".csv": "csv", ".har": "har"}.get(source.suffix.lower(), "")
        if not format_name:
            raise ValueError("Specify --format for this extension")
    if provenance is not None and provenance not in PROVENANCE:
        raise ValueError("Invalid provenance")
    evidence_id = "E-" + uuid.uuid4().hex
    events, receipt = parse_records(raw, format_name, evidence_id, provenance)
    created = utc_now()
    receipt.update({"id": "I-" + uuid.uuid4().hex, "evidence_id": evidence_id, "sha256": sha256, "format": format_name, "created_utc": created, "scope": "Supplied records only; no live collection or cross-capture reconciliation", "status": "partial" if receipt["records_rejected"] else "parsed"})
    raw_relative = f"restricted/raw/{evidence_id}.{format_name}"
    with core.case_lock(case):
        journal_path = core.safe_destination(case, JOURNAL)
        if journal_path.exists():
            raise ValueError("Incomplete telemetry transaction requires review before importing")
        paths = {relative: core.safe_destination(case, relative) for relative in (*INDEX_PATHS, "case.json")}
        originals = {relative: core.read_json(path) if path.exists() else None for relative, path in paths.items()}
        summary_path = core.safe_destination(case, "Summary.md")
        old_summary = summary_path.read_bytes() if summary_path.exists() else None
        evidence = originals["index/evidence.json"] or []
        telemetry = originals["index/telemetry.json"] or []
        coverage = originals["index/coverage.json"] or {}
        imports = originals["index/telemetry-imports.json"] or []
        if not all(isinstance(x, list) for x in (evidence, telemetry, imports)) or not isinstance(coverage, dict):
            raise ValueError("Invalid case index shape")
        if any(r.get("sha256") == sha256 for r in imports) or any(r.get("sha256") == sha256 and r.get("kind") == "telemetry-capture" for r in evidence):
            raise ValueError("This exact capture is already imported")
        if sum(_integer(r.get("count"), "existing count", maximum=9007199254740991) for r in telemetry) + receipt["represented_count"] > 9007199254740991:
            raise ValueError("Combined represented count exceeds exact browser integer range")
        artifacts = core.read_json(core.safe_destination(case, "index/artifacts.json"))
        artifact_ids = [a["id"] for a in artifacts if a.get("sha256") == sha256]
        record = {"id": evidence_id, "kind": "telemetry-capture", "label": f"Supplied {format_name.upper()} capture", "path": raw_relative, "sha256": sha256, "artifact_ids": artifact_ids, "tool": "xa-re-telemetry", "tool_version": VERSION, "created_utc": created, "scope": receipt["scope"], "status": "captured"}
        coverage = dict(coverage)
        coverage["telemetry_imports"] = [*coverage.get("telemetry_imports", []), receipt]
        planned = {"index/evidence.json": [*evidence, record], "index/telemetry.json": [*telemetry, *events], "index/coverage.json": coverage, "index/telemetry-imports.json": [*imports, receipt]}
        raw_path = core.safe_destination(case, raw_relative)
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        core.write_json(journal_path, {"schema_version": 1, "created_utc": created, "evidence_id": evidence_id, "raw_path": raw_relative, "originals": originals, "summary_before": old_summary.decode("utf-8") if old_summary is not None else None, "planned": planned, "recovery": "Under case_lock(allow_pending=True), inspect raw/hash and restore originals plus summary, or finish planned indexes then call mark_in_progress and regenerate summary. Do not merely delete this journal."})
        try:
            # Exclusive creation prevents replacement of any prior capture.
            with raw_path.open("xb") as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            try:
                raw_path.chmod(0o600)
            except OSError:
                pass
            if core.sha256_file(raw_path) != sha256:
                raise ValueError("Raw capture verification failed")
            for relative in INDEX_PATHS:
                core.write_json(paths[relative], planned[relative])
            core.mark_in_progress(case)
            core._summary(case)
        except Exception:
            rollback_ok = True
            for relative, original in originals.items():
                try:
                    if original is None:
                        if paths[relative].exists():
                            paths[relative].unlink()
                    else:
                        core.write_json(paths[relative], original)
                except Exception:
                    rollback_ok = False
            try:
                if old_summary is None:
                    if summary_path.exists():
                        summary_path.unlink()
                else:
                    core._atomic_bytes(summary_path, old_summary)
            except Exception:
                rollback_ok = False
            if rollback_ok:
                if raw_path.exists():
                    raw_path.unlink()
                journal_path.unlink()
            raise
        journal_path.unlink()
    return receipt


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    command = sub.add_parser("import", help="Index a supplied capture; never collect traffic")
    command.add_argument("--case", required=True, type=Path)
    command.add_argument("--input", required=True, type=Path)
    command.add_argument("--format", choices=sorted(FORMATS), default="auto")
    command.add_argument("--provenance", choices=sorted(PROVENANCE))
    args = parser.parse_args(argv)
    try:
        receipt = import_capture(args.case, args.input, args.format, args.provenance)
    except (ValueError, OSError, UnicodeError, csv.Error, json.JSONDecodeError) as error:
        # Fixed errors contain no source values; arbitrary OSError text can reveal paths only.
        print(json.dumps({"status": "error", "error": str(error)}), file=sys.stderr)
        return 2
    print(json.dumps(receipt, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
