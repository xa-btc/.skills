#!/usr/bin/env python3
"""Build explicit endpoint reports from source findings and retained captures.

Only build reads captured request/response content. Rendering loads the derived
index and verifies its input identities; no service or target is contacted.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit, urlunsplit
import uuid

import telemetry
import xa_re as core

INDEX_PATH = "index/endpoints.json"
RECEIPT_PATH = "index/endpoint-receipt.json"
INDEX_NAMES = ("findings", "telemetry", "evidence")
CAPTURE_PROVENANCE = {"supplied-log", "supplied-har"}
SOURCE_STATUSES = {"source-supported", "candidate"}
NO_CAPTURE = "No imported runtime capture matches this endpoint. Source fields are recovered-code evidence; request/response content, status, timing and actual transmission are unobserved."
SCOPE = "Source-derived endpoint assessments and exact retained supplied-record details, linked by route and method when available. No live collection, endpoint queries, runtime acceptance or exhaustive endpoint coverage is established. Authored scenarios remain separate in the normalized capture table."
SOURCE_FIELDS = {"id", "title", "url", "url_template", "source_url_sensitivity", "route_status", "method", "purpose", "provenance", "status", "sensitivity", "finding_ids", "evidence_ids", "data_fields", "headers", "triggers", "conditions", "transport", "locators", "limitations"}
DERIVED_FIELDS = {"source_url", "destination", "port", "protocol", "capture_details", "capture_count", "represented_capture_count", "no_capture"}


class EndpointError(core.CaseError):
    """A fixed, content-free diagnostic safe to display."""


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _strings(value):
    return isinstance(value, list) and all(_text(item) for item in value)


def _hash(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _route(value):
    """Canonical origin/path only; exact raw URL remains restricted."""
    if not _text(value) or len(value) > 16384 or any(ord(char) < 32 for char in value):
        raise EndpointError("Missing or invalid endpoint URL")
    try:
        parsed = urlsplit(value)
        if parsed.scheme.lower() not in {"http", "https", "ws", "wss"}:
            raise EndpointError("Endpoint URL requires an HTTP or WebSocket scheme")
        host, port, scheme = telemetry.endpoint(value)
        authority = "[" + host + "]" if ":" in host else host
        if port != {"http": 80, "https": 443, "ws": 80, "wss": 443}[scheme]:
            authority += ":" + str(port)
        return urlunsplit((scheme, authority, parsed.path or "/", "", "")), host, port, scheme
    except (ValueError, UnicodeError, TypeError):
        raise EndpointError("Invalid endpoint URL") from None


def _method(value):
    if not _text(value) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,31}", value):
        raise EndpointError("Invalid endpoint method")
    return value.upper()


def _references(row, findings, evidence):
    for key, valid in (("finding_ids", findings), ("evidence_ids", evidence)):
        values = row.get(key)
        if not _strings(values) or len(set(values)) != len(values) or not set(values).issubset(valid):
            raise EndpointError("Endpoint finding/evidence references are missing, duplicate or invalid")


def _source_row(row, findings, evidence):
    if not isinstance(row, dict) or set(row) - SOURCE_FIELDS:
        raise EndpointError("Invalid source endpoint fields")
    if not _text(row.get("id")) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}", row["id"]):
        raise EndpointError("Invalid endpoint identity")
    if row["id"].startswith("EP-CAP-"):
        raise EndpointError("Source endpoint identity uses a reserved capture prefix")
    if any(not _text(row.get(key)) for key in ("title", "purpose")):
        raise EndpointError("Endpoint title and purpose are required")
    if row.get("provenance") != "source-static" or row.get("status") not in SOURCE_STATUSES or row.get("sensitivity") not in {"public", "restricted"}:
        raise EndpointError("Invalid source endpoint classification")
    _references(row, findings, evidence)
    if row["status"] == "source-supported" and not row["evidence_ids"]:
        raise EndpointError("A supported source endpoint requires evidence")
    out = deepcopy(row)
    if "url_template" in out and not _text(out["url_template"]):
        raise EndpointError("Dynamic endpoint URL template must be text")
    if "url" not in row:
        raise EndpointError("Source endpoint requires an explicit URL or null dynamic route")
    if row.get("source_url_sensitivity", "restricted") != "restricted":
        raise EndpointError("Exact source URLs must be classified restricted")
    out["source_url"] = row["url"]
    out["source_url_sensitivity"] = "restricted"
    if row["url"] is None:
        out.update(url=None, destination=None, port=None, protocol="unknown", route_status="unresolved-dynamic")
    else:
        out["url"], out["destination"], out["port"], out["protocol"] = _route(row["url"])
        out["route_status"] = "resolved"
    if "route_status" in row and row["route_status"] != out["route_status"]:
        raise EndpointError("Source endpoint route status is inconsistent")
    out["method"] = _method(row.get("method"))
    for key in ("triggers", "conditions", "locators", "limitations"):
        value = out.setdefault(key, [])
        if not _strings(value):
            raise EndpointError("Endpoint notes must be string arrays")
    out.setdefault("transport", "Unspecified; inspect linked evidence")
    if not _text(out["transport"]):
        raise EndpointError("Endpoint transport description must be text")
    out.setdefault("data_fields", [])
    if not isinstance(out["data_fields"], list) or any(not isinstance(field, dict) or set(field) != {"name", "description"} or not all(_text(field.get(key)) for key in ("name", "description")) for field in out["data_fields"]):
        raise EndpointError("Endpoint data fields require name and description")
    out.setdefault("headers", [])
    if not isinstance(out["headers"], list):
        raise EndpointError("Endpoint headers must be an array")
    for header in out["headers"]:
        if not isinstance(header, dict) or set(header) - {"name", "source", "sensitivity", "finding_id", "value"} or not _text(header.get("name")) or not _text(header.get("source")) or header.get("sensitivity") not in {"public", "restricted"}:
            raise EndpointError("Invalid endpoint header metadata")
        if "finding_id" in header and header["finding_id"] not in findings:
            raise EndpointError("Endpoint header references unknown finding")
        if "value" in header and (not isinstance(header["value"], str) or header["sensitivity"] != "restricted"):
            raise EndpointError("Exact header values must be classified restricted")
    out.update(capture_details=[], capture_count=0, represented_capture_count=0, no_capture=NO_CAPTURE)
    return out


def _manifest(value, findings, evidence):
    if not isinstance(value, dict) or set(value) - {"schema_version", "scope", "endpoints"} or value.get("schema_version") != 1 or not _text(value.get("scope")) or not isinstance(value.get("endpoints"), list):
        raise EndpointError("Invalid endpoint manifest structure")
    rows = [_source_row(row, findings, evidence) for row in value["endpoints"]]
    identifiers = [row["id"] for row in rows]
    if len(set(identifiers)) != len(identifiers):
        raise EndpointError("Duplicate endpoint identities")
    return rows, value["scope"]


def _original_rows(raw, format_name):
    """Map the importer ordinal to the original object, preserving missing data."""
    text = raw.decode("utf-8-sig")
    if format_name == "har":
        data = telemetry._strict_json(text)
        entries = data.get("log", {}).get("entries") if isinstance(data, dict) else None
        if not isinstance(entries, list):
            raise EndpointError("Retained HAR structure is invalid")
        return dict(enumerate(entries, 1))
    if format_name == "json":
        data = telemetry._strict_json(text)
        if isinstance(data, dict):
            data = data.get("events")
        if not isinstance(data, list):
            raise EndpointError("Retained JSON capture structure is invalid")
        return dict(enumerate(data, 1))
    if format_name == "jsonl":
        out = {}
        for number, line in enumerate(text.splitlines(), 1):
            if not line.strip():
                continue
            try:
                out[number] = telemetry._strict_json(line)
            except ValueError:
                pass  # Importer rejected this original row; never invent a replacement.
        return out
    if format_name == "csv":
        reader = csv.DictReader(io.StringIO(text, newline=""), strict=True)
        return {reader.line_num: row for row in reader}
    return {}


def _capture_detail(event, original, format_name, ordinal):
    detail = {"row_id": event["id"], "evidence_id": event["evidence_id"], "provenance": event["provenance"], "status": "observed-record", "timestamp": event.get("timestamp"), "count": event["count"], "row_ordinal": ordinal, "source_format": format_name, "sensitivity": "restricted", "detail_status": "normalized-only"}
    method = None
    candidates = []
    if isinstance(original, dict):
        try:
            if format_name == "har":
                request = original.get("request")
                row = {"timestamp": original.get("startedDateTime"), "destination": request.get("url") if isinstance(request, dict) else None, "process": "unknown", "direction": "outbound", "count": 1}
            else:
                row = original
            reconstructed = telemetry.normalize(row, event["evidence_id"], ordinal, event["provenance"])
            if reconstructed != event:
                raise EndpointError("Retained capture row does not match its normalized identity")
        except (ValueError, TypeError, UnicodeError):
            raise EndpointError("Retained capture row does not match its normalized identity") from None
        detail["detail_status"] = "retained-capture-detail"
        if format_name == "har":
            for key in ("request", "response", "startedDateTime", "time", "timings", "serverIPAddress", "connection"):
                if key in original:
                    detail[key] = deepcopy(original[key])
            request = original.get("request")
            if isinstance(request, dict):
                candidates.append(request.get("url"))
                method = request.get("method")
            detail["missing_details"] = [key for key in ("request", "response", "time", "timings") if key not in original]
        else:
            detail["raw_record"] = deepcopy(original)
            candidates.append(original.get("destination"))
            request = original.get("request")
            if isinstance(request, dict):
                candidates.append(request.get("url"))
                method = request.get("method")
            method = method or original.get("method")
            detail["missing_details"] = [key for key in ("request", "response") if key not in original]
    else:
        detail["missing_details"] = ["original row could not be resolved; normalized metadata only", "request", "response"]
    routes = set()
    for value in candidates:
        try:
            route, host, port, scheme = _route(value)
        except EndpointError:
            continue
        if host == event["destination"] and port == event.get("port") and scheme == event["protocol"]:
            routes.add(route)
    route = routes.pop() if len(routes) == 1 else None
    try:
        method = _method(method) if method is not None else None
    except EndpointError:
        method = None
        route = None  # An invalid method must not be guessed into a source route.
    return detail, route, method


def _captured_endpoint(event, route, method):
    key = (route, method) if route is not None else (event["id"],)
    identifier = "EP-CAP-" + hashlib.sha256(json.dumps(key).encode()).hexdigest()[:20]
    route_status = "resolved" if route and method else "unresolved-method" if route else "unresolved-capture"
    return {"id": identifier, "title": "Supplied capture endpoint" if route and method else "Supplied capture route; method unresolved" if route else "Unresolved supplied capture route", "url": route, "route_status": route_status, "method": method or "UNKNOWN", "purpose": "Historical supplied record; runtime purpose is not inferred from an address alone.", "provenance": event["provenance"], "status": "capture-supported" if route and method else "capture-unresolved", "sensitivity": "restricted", "finding_ids": [], "evidence_ids": [], "data_fields": [], "headers": [], "triggers": [], "conditions": [], "transport": "Recorded URL scheme only; handshake/security not independently verified.", "locators": [], "limitations": ["No source-to-runtime identity or intent conclusion is implied."], "destination": event["destination"], "port": event.get("port"), "protocol": event["protocol"], "capture_details": [], "capture_count": 0, "represented_capture_count": 0, "no_capture": None}


def _materialization_receipt(path, created_utc):
    return {"schema_version": 1, "index_path": INDEX_PATH, "sha256": core.sha256_file(path), "size": path.stat().st_size, "created_utc": created_utc, "scope": "Exact derived endpoint-index byte identity at materialization. This detects accidental mutation; it is not authentication against forged indexes/receipts or proof of semantic truth."}


def _validate_materialization(case, path):
    receipt_path = core.safe_destination(case, RECEIPT_PATH)
    if not receipt_path.exists():
        raise EndpointError("Endpoint materialization receipt is missing; rebuild the endpoint report")
    receipt = core.read_json(receipt_path)
    if not isinstance(receipt, dict) or receipt.get("schema_version") != 1 or receipt.get("index_path") != INDEX_PATH or not _hash(receipt.get("sha256")) or type(receipt.get("size")) is not int or receipt["size"] < 0 or not core._timestamp(receipt.get("created_utc")):
        raise EndpointError("Endpoint materialization receipt is invalid")
    if receipt["size"] != path.stat().st_size or receipt["sha256"] != core.sha256_file(path):
        raise EndpointError("Endpoint materialization bytes changed; rebuild and review the endpoint report")
    return receipt


def _snapshot(case, evidence_ids):
    hashes = {name: core.sha256_file(core.safe_destination(case, "index/" + name + ".json")) for name in INDEX_NAMES}
    evidence = {row["id"]: row for row in core._array(case, "evidence")}
    sources = {}
    for identifier in sorted(evidence_ids):
        row = evidence[identifier]
        if core.sha256_file(core.safe_destination(case, row["path"])) != row["sha256"]:
            raise EndpointError("Referenced endpoint evidence hash changed")
        sources[identifier] = row["sha256"]
    return hashes, sources


def build(case, input_manifest=None, replace=False):
    case = core.check_path(case, must_exist=True)
    core.load_case(case)
    path = core.safe_destination(case, INDEX_PATH)
    receipt_path = core.safe_destination(case, RECEIPT_PATH)
    if (path.exists() or receipt_path.exists()) and not replace:
        raise EndpointError("Endpoint report already exists; explicit replacement is required")
    manifest_raw = None
    manifest_id = None
    if input_manifest is not None:
        manifest_path = core.check_path(input_manifest, must_exist=True)
        if not manifest_path.is_file() or manifest_path.stat().st_size > telemetry.MAX_INPUT_BYTES:
            raise EndpointError("Endpoint manifest must be a regular file below 64 MiB")
        manifest_hash = core.sha256_file(manifest_path)
        manifest_raw = manifest_path.read_bytes()
        if hashlib.sha256(manifest_raw).hexdigest() != manifest_hash or core.sha256_file(manifest_path) != manifest_hash:
            raise EndpointError("Endpoint manifest changed while reading")
        document = telemetry._strict_json(manifest_raw.decode("utf-8-sig"))
    elif path.exists():
        old = core.read_json(path)
        manifest_id = old.get("manifest_evidence_id") if isinstance(old, dict) else None
        evidence = {row["id"]: row for row in core._array(case, "evidence")}
        if manifest_id:
            if manifest_id not in evidence:
                raise EndpointError("Existing endpoint manifest evidence is missing")
            retained = evidence[manifest_id]
            retained_path = core.safe_destination(case, retained["path"])
            if core.sha256_file(retained_path) != retained["sha256"]:
                raise EndpointError("Existing endpoint manifest evidence hash changed")
            document = core.read_json(retained_path)
        else:
            document = {"schema_version": 1, "scope": SCOPE, "endpoints": []}
    else:
        document = {"schema_version": 1, "scope": SCOPE, "endpoints": []}
    with core.case_lock(case):
        if (path.exists() or receipt_path.exists()) and not replace:
            raise EndpointError("Endpoint report already exists; explicit replacement is required")
        findings = {row["id"]: row for row in core._array(case, "findings")}
        evidence = {row["id"]: row for row in core._array(case, "evidence")}
        endpoints, manifest_scope = _manifest(document, findings, evidence)
        events = core._array(case, "telemetry")
        receipts_path = core.safe_destination(case, "index/telemetry-imports.json")
        receipts = core.read_json(receipts_path) if receipts_path.exists() else []
        if not isinstance(receipts, list) or any(not isinstance(row, dict) for row in receipts):
            raise EndpointError("Invalid capture import receipts")
        formats = {row.get("evidence_id"): row.get("format") for row in receipts}
        originals = {}
        used_evidence = {eid for row in endpoints for eid in row["evidence_ids"]}
        captured_rows = []
        for event in events:
            if event.get("provenance") not in CAPTURE_PROVENANCE:
                continue
            eid = event.get("evidence_id")
            if eid not in evidence:
                raise EndpointError("Capture references missing evidence")
            retained = evidence[eid]
            retained_path = core.safe_destination(case, retained["path"])
            if core.sha256_file(retained_path) != retained["sha256"]:
                raise EndpointError("Retained capture evidence hash changed")
            if eid not in originals:
                fmt = formats.get(eid)
                if fmt not in {"har", "json", "jsonl", "csv"}:
                    originals[eid] = ({}, "unknown")
                else:
                    originals[eid] = (_original_rows(retained_path.read_bytes(), fmt), fmt)
            mapping, fmt = originals[eid]
            try:
                ordinal = int(event["id"].rsplit("-", 1)[-1])
            except (KeyError, ValueError):
                raise EndpointError("Capture row identity has no original ordinal") from None
            detail, route, method = _capture_detail(event, mapping.get(ordinal), fmt, ordinal)
            candidates = [row for row in endpoints if row["url"] == route and route is not None and method is not None and row["method"] == method]
            if len(candidates) == 1:
                endpoint = candidates[0]
            else:
                endpoint = _captured_endpoint(event, route, method)
                existing = next((row for row in endpoints if row["id"] == endpoint["id"]), None)
                if existing is not None:
                    endpoint = existing
                else:
                    endpoints.append(endpoint)
            endpoint["capture_details"].append(detail)
            endpoint["capture_count"] += 1
            endpoint["represented_capture_count"] += event["count"]
            endpoint["no_capture"] = None
            if eid not in endpoint["evidence_ids"]:
                endpoint["evidence_ids"].append(eid)
            used_evidence.add(eid)
            captured_rows.append(event["id"])
        if len(set(captured_rows)) != len(captured_rows):
            raise EndpointError("Duplicate normalized capture row identities")
        originals_evidence = core._array(case, "evidence")
        evidence_path = core.safe_destination(case, "index/evidence.json")
        old_evidence_bytes = evidence_path.read_bytes()
        old_index = path.read_bytes() if path.exists() else None
        old_receipt = receipt_path.read_bytes() if receipt_path.exists() else None
        created_raw = None
        created_raw_was_created = False
        try:
            if manifest_raw is not None:
                manifest_id = "E-" + uuid.uuid4().hex[:20]
                relative = "restricted/raw/" + manifest_id + ".json"
                created_raw = core.safe_destination(case, relative)
                with created_raw.open("xb") as stream:
                    created_raw_was_created = True
                    stream.write(manifest_raw)
                    stream.flush()
                    os.fsync(stream.fileno())
                digest = hashlib.sha256(manifest_raw).hexdigest()
                if core.sha256_file(created_raw) != digest:
                    raise EndpointError("Retained endpoint manifest hash differs")
                record = {"id": manifest_id, "kind": "endpoint-manifest", "label": "Source endpoint report manifest", "path": relative, "sha256": digest, "artifact_ids": [], "tool": "xa-re-endpoint-details", "tool_version": "1.0", "created_utc": core.utc_now(), "scope": "Analyst-authored source endpoint assessment; source findings and raw captures remain distinct", "status": "captured"}
                core.write_json(core.safe_destination(case, "index/evidence.json"), [*originals_evidence, record])
            if manifest_id:
                used_evidence.add(manifest_id)
            source_index_hashes, source_evidence_hashes = _snapshot(case, used_evidence)
            output = {"schema_version": 1, "created_utc": core.utc_now(), "scope": manifest_scope + " " + SCOPE, "source_index_hashes": source_index_hashes, "source_evidence_hashes": source_evidence_hashes, "import_receipt_sha256": core.sha256_file(receipts_path) if receipts_path.exists() else None, "manifest_evidence_id": manifest_id, "capture_row_ids": sorted(captured_rows), "counts": {"source_endpoints": sum(row["provenance"] == "source-static" for row in endpoints), "capture_rows": len(captured_rows), "represented_capture_count": sum(row["represented_capture_count"] for row in endpoints), "unresolved_capture_rows": sum(len(row["capture_details"]) for row in endpoints if row["status"] == "capture-unresolved"), "authored_scenario_rows_not_attached": sum(row.get("provenance") == "authored-scenario" for row in events)}, "endpoints": endpoints}
            if old_index is not None:
                archive = core.safe_destination(case, "work/endpoint-history/endpoints-" + hashlib.sha256(old_index).hexdigest() + ".json")
                if not archive.exists():
                    core._atomic_bytes(archive, old_index)
            if old_receipt is not None:
                archive = core.safe_destination(case, "work/endpoint-history/endpoint-receipt-" + hashlib.sha256(old_receipt).hexdigest() + ".json")
                if not archive.exists():
                    core._atomic_bytes(archive, old_receipt)
            core.write_json(path, output)
            core.write_json(receipt_path, _materialization_receipt(path, output["created_utc"]))
        except Exception:
            rollback_failed = False
            for target, original in ((evidence_path, old_evidence_bytes), (path, old_index), (receipt_path, old_receipt)):
                try:
                    if original is None:
                        if target.exists():
                            target.unlink()
                    else:
                        core._atomic_bytes(target, original)
                except Exception:
                    rollback_failed = True
            try:
                if created_raw_was_created and created_raw is not None and created_raw.exists():
                    created_raw.unlink()
            except Exception:
                rollback_failed = True
            if rollback_failed:
                raise EndpointError("Endpoint report write failed and rollback is incomplete; inspect the private case") from None
            raise
    return {"status": "endpoint-report-built", "path": str(path), "receipt_path": str(receipt_path), "endpoint_count": len(endpoints), "capture_rows": len(captured_rows), "manifest_evidence_id": manifest_id}


def load_index(case, redact=False):
    case = core.check_path(case, must_exist=True)
    core.load_case(case)
    path = core.safe_destination(case, INDEX_PATH)
    if not path.exists():
        if core.safe_destination(case, RECEIPT_PATH).exists():
            raise EndpointError("Endpoint materialization is incomplete; its index is missing")
        return {"schema_version": 1, "scope": "No endpoint detail report has been built for this case.", "endpoints": [], "counts": {"source_endpoints": 0, "capture_rows": 0, "represented_capture_count": 0, "unresolved_capture_rows": 0, "authored_scenario_rows_not_attached": 0}}
    _validate_materialization(case, path)
    index = core.read_json(path)
    if not isinstance(index, dict) or index.get("schema_version") != 1 or not core._timestamp(index.get("created_utc")) or not _text(index.get("scope")) or not isinstance(index.get("endpoints"), list):
        raise EndpointError("Invalid endpoint detail index")
    expected = index.get("source_index_hashes")
    if not isinstance(expected, dict) or set(expected) != set(INDEX_NAMES) or any(not _hash(value) for value in expected.values()):
        raise EndpointError("Endpoint source index identities are invalid")
    if any(core.sha256_file(core.safe_destination(case, "index/" + name + ".json")) != expected[name] for name in INDEX_NAMES):
        raise EndpointError("Endpoint report is stale; source indexes changed")
    receipt_path = core.safe_destination(case, "index/telemetry-imports.json")
    if index.get("import_receipt_sha256") != (core.sha256_file(receipt_path) if receipt_path.exists() else None):
        raise EndpointError("Endpoint report is stale; capture import receipts changed")
    evidence = {row["id"]: row for row in core._array(case, "evidence")}
    findings = {row["id"]: row for row in core._array(case, "findings")}
    source_hashes = index.get("source_evidence_hashes")
    if not isinstance(source_hashes, dict) or any(eid not in evidence or not _hash(value) or evidence[eid]["sha256"] != value or core.sha256_file(core.safe_destination(case, evidence[eid]["path"])) != value for eid, value in source_hashes.items()):
        raise EndpointError("Endpoint referenced evidence is missing or changed")
    ids = set()
    captured = []
    normalized = {row["id"]: row for row in core._array(case, "telemetry") if row.get("provenance") in CAPTURE_PROVENANCE}
    for row in index["endpoints"]:
        if not isinstance(row, dict) or set(row) - (SOURCE_FIELDS | DERIVED_FIELDS) or not _text(row.get("id")) or row["id"] in ids:
            raise EndpointError("Invalid or duplicate endpoint identities")
        ids.add(row["id"])
        if row.get("provenance") == "source-static":
            source = {key: row[key] for key in SOURCE_FIELDS if key in row}
            if "source_url" not in row or row.get("source_url_sensitivity") != "restricted":
                raise EndpointError("Exact source endpoint URL provenance is missing or invalid")
            source["url"] = row["source_url"]
            checked = _source_row(source, findings, evidence)
            for key in ("url", "source_url", "source_url_sensitivity", "route_status", "method", "destination", "port", "protocol"):
                if row.get(key) != checked[key]:
                    raise EndpointError("Endpoint route metadata does not reconcile")
        elif row.get("provenance") not in CAPTURE_PROVENANCE or row.get("status") not in {"capture-supported", "capture-unresolved"} or row.get("sensitivity") != "restricted":
            raise EndpointError("Invalid capture endpoint classification")
        else:
            _method(row.get("method"))
            if row.get("url") is not None:
                route, host, port, scheme = _route(row["url"])
                unresolved_method = row.get("route_status") == "unresolved-method" and row["method"] == "UNKNOWN"
                expected_status, expected_route_status = ("capture-unresolved", "unresolved-method") if unresolved_method else ("capture-supported", "resolved")
                if (row["url"], row.get("destination"), row.get("port"), row.get("protocol"), row.get("status"), row.get("route_status")) != (route, host, port, scheme, expected_status, expected_route_status):
                    raise EndpointError("Capture endpoint route metadata does not reconcile")
            elif row.get("status") != "capture-unresolved" or row.get("route_status") != "unresolved-capture":
                raise EndpointError("Capture endpoint unresolved route status is invalid")
        _references(row, findings, evidence)
        if not set(row["evidence_ids"]).issubset(source_hashes):
            raise EndpointError("Endpoint evidence identities are incomplete")
        details = row.get("capture_details")
        if not isinstance(details, list):
            raise EndpointError("Endpoint capture details must be an array")
        for detail in details:
            if not isinstance(detail, dict) or detail.get("row_id") not in normalized or detail.get("sensitivity") != "restricted":
                raise EndpointError("Endpoint capture detail identity/classification is invalid")
            event = normalized[detail["row_id"]]
            if any(detail.get(key) != event.get(key) for key in ("evidence_id", "provenance", "timestamp", "count")) or detail.get("status") != "observed-record":
                raise EndpointError("Endpoint capture metadata differs from the supplied record")
            if detail["evidence_id"] not in row["evidence_ids"] or type(detail.get("row_ordinal")) is not int or detail["row_ordinal"] < 1 or detail.get("detail_status") not in {"normalized-only", "retained-capture-detail"}:
                raise EndpointError("Endpoint capture provenance is incomplete")
            if event["id"].rsplit("-", 1)[-1] != f"{detail['row_ordinal']:08d}":
                raise EndpointError("Endpoint capture original ordinal is inconsistent")
            captured.append(detail["row_id"])
        if type(row.get("capture_count")) is not int or row["capture_count"] != len(details) or row.get("represented_capture_count") != sum(detail["count"] for detail in details):
            raise EndpointError("Endpoint capture counts do not reconcile")
        if row.get("no_capture") != (NO_CAPTURE if not details else None):
            raise EndpointError("Endpoint capture absence statement does not reconcile")
    if len(set(captured)) != len(captured) or set(captured) != set(normalized) or index.get("capture_row_ids") != sorted(captured):
        raise EndpointError("Endpoint report does not account for every supplied capture row exactly once")
    counts = index.get("counts")
    expected_counts = {"capture_rows": len(captured), "source_endpoints": sum(row["provenance"] == "source-static" for row in index["endpoints"]), "represented_capture_count": sum(row["represented_capture_count"] for row in index["endpoints"]), "unresolved_capture_rows": sum(len(row["capture_details"]) for row in index["endpoints"] if row["status"] == "capture-unresolved"), "authored_scenario_rows_not_attached": sum(row.get("provenance") == "authored-scenario" for row in core._array(case, "telemetry"))}
    if not isinstance(counts, dict) or counts != expected_counts or any(type(value) is not int for value in counts.values()):
        raise EndpointError("Endpoint totals do not reconcile")
    manifest_id = index.get("manifest_evidence_id")
    if manifest_id is not None and manifest_id not in source_hashes:
        raise EndpointError("Endpoint manifest provenance is missing")
    out = deepcopy(index)
    if redact:
        for row in out["endpoints"]:
            row.pop("source_url", None)
            for header in row["headers"]:
                header.pop("value", None)
                if header.get("sensitivity") == "restricted":
                    header["source"] = "Restricted header source; exact details omitted"
            row["capture_details"] = [{key: detail[key] for key in ("row_id", "evidence_id", "provenance", "status", "timestamp", "count", "row_ordinal", "source_format", "detail_status") if key in detail} | {"content": "Restricted capture request/response content omitted"} for detail in row["capture_details"]]
            if row["sensitivity"] == "restricted":
                for key in ("title", "purpose", "url", "url_template", "destination", "transport"):
                    row[key] = "Restricted endpoint details omitted"
                for key in ("data_fields", "headers", "triggers", "conditions", "locators", "limitations"):
                    row[key] = []
        out["scope"] = "Redacted endpoint report. Restricted source details and all raw capture content are omitted; normalized row references remain."
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("build", help="Build source endpoint details and enrich retained supplied captures")
    command.add_argument("--case", required=True, type=Path)
    command.add_argument("--input", type=Path, help="Source endpoint manifest; omit to reuse its retained copy")
    command.add_argument("--replace", action="store_true", help="Archive and replace a stale prior derived report")
    command = commands.add_parser("validate", help="Validate endpoint detail structure and input identities")
    command.add_argument("--case", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        result = build(args.case, args.input, args.replace) if args.command == "build" else {"status": "valid", "endpoint_count": len(load_index(args.case)["endpoints"])}
    except (OSError, ValueError, TypeError, KeyError, UnicodeError, csv.Error):
        print(json.dumps({"status": "error", "error": "Endpoint report input, identity or structure is invalid; inspect the private case and manifest"}), file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
