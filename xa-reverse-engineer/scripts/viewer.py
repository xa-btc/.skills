#!/usr/bin/env python3
"""Render a private, offline viewer from case indexes; never read raw evidence."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path, PurePosixPath
import secrets
import sys

import xa_re as core
import endpoint_details

INDEXES = ("artifacts", "evidence", "findings", "telemetry")
FIELDS = {
    "artifacts": ("id", "relative_path", "size", "sha256", "kind", "status", "error"),
    "evidence": ("id", "kind", "label", "path", "sha256", "artifact_ids", "tool", "tool_version", "created_utc", "scope", "status"),
    "findings": ("id", "category", "title", "summary", "status", "evidence_ids", "artifact_ids", "confidence", "sensitivity", "value", "locator"),
    "telemetry": ("id", "timestamp", "process", "destination", "port", "protocol", "direction", "count", "provenance", "evidence_id", "status"),
}


def build_payload(case: Path, redact: bool = False) -> dict:
    metadata = core.load_case(case)
    if any(not isinstance(value, str) for value in metadata["limitations"]):
        raise ValueError("Case limitations must contain text")
    if core.safe_destination(case, "index/telemetry-import.pending.json").exists():
        raise ValueError("Incomplete telemetry transaction; resolve before rendering")
    selected = {key: metadata.get(key) for key in ("schema_version", "case_id", "title", "goal", "created_utc", "source_root", "mode", "status", "limitations")}
    if redact:
        selected["goal"] = "Goal omitted in redacted view"
        selected["source_root"] = "Source location omitted"
    payload = {"case": selected, "redacted": redact, "rendered_utc": datetime.now(timezone.utc).isoformat(), "index_hashes": {}}
    for name in INDEXES:
        path = core.safe_destination(case, f"index/{name}.json")
        data = core.read_json(path)
        if not isinstance(data, list) or any(not isinstance(row, dict) for row in data):
            raise ValueError(f"Invalid {name} index")
        rows = []
        for row in data:
            out = {key: row[key] for key in FIELDS[name] if key in row}
            if redact and name == "findings" and (row.get("sensitivity") == "restricted" or row.get("category") == "credentials"):
                out = {key: row.get(key) for key in ("id", "category", "status", "evidence_ids", "artifact_ids", "confidence", "sensitivity")}
                out.update({"title": "Restricted finding", "summary": "Sensitive content omitted from this view"})
            if redact and name == "evidence" and str(row.get("path", "")).replace("\\", "/").startswith("restricted/"):
                out = {key: row.get(key) for key in ("id", "kind", "sha256", "artifact_ids", "status")}
                out.update({"label": "Restricted evidence", "path": "[restricted]"})
            rows.append(out)
        payload[name] = rows
        payload["index_hashes"][name] = core.sha256_file(path)
    payload["telemetry_overview"] = core.telemetry_overview(payload["findings"], payload["telemetry"])
    coverage = core.read_json(core.safe_destination(case, "index/coverage.json"))
    if not isinstance(coverage, dict):
        raise ValueError("Invalid coverage index")
    # Coverage has no raw contents by contract. Restrict nested import errors to fixed diagnostics.
    payload["coverage"] = coverage
    receipt = core.read_json(core.safe_destination(case, "index/inventory-receipt.json"))
    if not isinstance(receipt, dict) or receipt.get("sha256") != payload["index_hashes"]["artifacts"]:
        raise ValueError("Artifact inventory differs from its immutable receipt")
    ids = {str(e.get("id")) for e in payload["evidence"]}
    artifact_ids = {str(a.get("id")) for a in payload["artifacts"]}
    for name in INDEXES:
        identifiers = [row.get("id") for row in payload[name]]
        if any(not isinstance(value, str) or not value for value in identifiers) or len(set(identifiers)) != len(identifiers):
            raise ValueError(f"Invalid or duplicate {name} IDs")
    for finding in payload["findings"]:
        for key, available in (("evidence_ids", ids), ("artifact_ids", artifact_ids)):
            references = finding.get(key)
            if not isinstance(references, list) or any(not isinstance(value, str) or value not in available for value in references):
                raise ValueError("Finding references missing or invalid evidence/artifacts")
        if finding.get("status") == "observed" and not finding.get("evidence_ids"):
            raise ValueError("Observed finding has no evidence")
        if any(not isinstance(finding.get(key), str) or not finding[key] for key in ("title", "summary", "status", "category", "confidence", "sensitivity")):
            raise ValueError("Finding required text fields are invalid")
        if finding["category"] not in core.CATEGORIES or finding["status"] not in core.FINDING_STATUSES or finding["confidence"] not in core.CONFIDENCES or finding["sensitivity"] not in {"public", "restricted"}:
            raise ValueError("Finding classification is invalid")
        if finding["category"] == "credentials" and finding["sensitivity"] != "restricted":
            raise ValueError("Credential finding must be classified restricted")
        if any(key in finding and not isinstance(finding[key], str) for key in ("value", "locator")):
            raise ValueError("Finding value and locator must be text")
    for artifact in payload["artifacts"]:
        if any(not isinstance(artifact.get(key), str) or not artifact[key] for key in ("relative_path", "kind", "status")):
            raise ValueError("Artifact required metadata is invalid")
        if not _relative_path(artifact["relative_path"]):
            raise ValueError("Unsafe artifact relative path")
        if artifact["status"] == "indexed" and (type(artifact.get("size")) is not int or artifact["size"] < 0 or not _hash(artifact.get("sha256"))):
            raise ValueError("Artifact identity metadata is invalid")
    for evidence in payload["evidence"]:
        references = evidence.get("artifact_ids")
        if not isinstance(references, list) or any(not isinstance(value, str) or value not in artifact_ids for value in references):
            raise ValueError("Evidence references missing or invalid artifacts")
        if not _hash(evidence.get("sha256")) or evidence.get("status") not in {"captured", "historical", "unverified", "stale"}:
            raise ValueError("Evidence identity/status is invalid")
        # Redacted restricted records intentionally omit sensitive display metadata.
        if not (redact and evidence.get("path") == "[restricted]"):
            if any(not isinstance(evidence.get(key), str) or not evidence[key] for key in ("kind", "label", "path", "tool", "tool_version", "scope", "created_utc")) or not _timestamp(evidence.get("created_utc")):
                raise ValueError("Evidence required metadata is invalid")
            if not _relative_path(evidence["path"]):
                raise ValueError("Unsafe evidence relative path")
    if any(event.get("evidence_id") not in ids for event in payload["telemetry"]):
        raise ValueError("Telemetry references missing evidence")
    for event in payload["telemetry"]:
        count = event.get("count")
        if isinstance(count, bool) or not isinstance(count, int) or not 0 <= count <= 9007199254740991:
            raise ValueError("Invalid telemetry count")
        if any(not isinstance(event.get(key), str) or not event[key] for key in ("process", "destination", "protocol", "direction", "provenance", "status")):
            raise ValueError("Telemetry required text fields are invalid")
        if event.get("port") is not None and (type(event["port"]) is not int or not 0 <= event["port"] <= 65535):
            raise ValueError("Invalid telemetry port")
        if event.get("timestamp") is not None and not _timestamp(event["timestamp"]):
            raise ValueError("Invalid telemetry timestamp")
        expected = {"supplied-log": "observed-record", "supplied-har": "observed-record", "source-static": "source-only", "authored-scenario": "simulated", "unknown": "unresolved"}
        if event["direction"] not in {"inbound", "outbound", "unknown", "listener"} or expected.get(event["provenance"]) != event["status"]:
            raise ValueError("Invalid telemetry provenance/status")
    if sum(event["count"] for event in payload["telemetry"]) > 9007199254740991:
        raise ValueError("Combined telemetry count exceeds exact browser integer range")
    endpoint_index = endpoint_details.load_index(case, redact=redact)
    payload["endpoints"] = endpoint_index["endpoints"]
    payload["endpoint_scope"] = endpoint_index.get("scope", "No endpoint report indexed")
    if core.safe_destination(case, "index/endpoints.json").exists():
        payload["index_hashes"]["endpoints"] = core.sha256_file(core.safe_destination(case, "index/endpoints.json"))
    return payload


def _hash(value) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def _relative_path(value: str) -> bool:
    normalized = value.replace("\\", "/")
    return bool(normalized) and not normalized.startswith("/") and ":" not in normalized and "\x00" not in normalized and ".." not in PurePosixPath(normalized).parts


def _timestamp(value) -> bool:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.tzinfo is not None and parsed.utcoffset() is not None
    except (TypeError, ValueError, AttributeError):
        return False


def render_case(case: Path, redact: bool = False) -> Path:
    case = case.absolute()
    with core.case_lock(case):
        payload = build_payload(case, redact)
        template = Path(__file__).resolve().parent.parent / "assets" / "viewer.html"
        text = template.read_text(encoding="utf-8")
        if text.count("__XA_DATA__") != 1 or "__XA_NONCE__" not in text:
            raise ValueError("Invalid viewer template")
        encoded = json.dumps(payload, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
        # Escape script delimiters and HTML entities before placing JSON inside a script node.
        encoded = encoded.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
        nonce = secrets.token_hex(24)
        text = text.replace("__XA_NONCE__", nonce).replace("__XA_DATA__", encoded)
        destination = core.safe_destination(case, "viewer-redacted.html" if redact else "viewer.html")
        core._atomic_bytes(destination, text.encode("utf-8"))
    return destination


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, type=Path)
    parser.add_argument("--redact", action="store_true", help="Omit classified restricted finding details; arbitrary public text still needs review before sharing")
    args = parser.parse_args(argv)
    try:
        output = render_case(args.case, args.redact)
    except (OSError, ValueError, TypeError) as error:
        print(json.dumps({"status": "error", "error": str(error)}), file=sys.stderr)
        return 2
    print(json.dumps({"status": "rendered", "path": str(output), "mode": "redacted" if args.redact else "private-sensitive", "sha256": hashlib.sha256(output.read_bytes()).hexdigest()}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
