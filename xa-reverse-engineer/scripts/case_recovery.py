#!/usr/bin/env python3
"""Inspect interrupted cases and recover into a new, verified copy.

The original case and its lock are never changed. This is a narrow adapter for
the existing telemetry rollback journal, not a transactional database or a
semantic repair engine. All case data is private, untrusted input.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import traceback
import uuid

import xa_re as core
import telemetry
import analysis_run

VERSION = "1.2"
HASH = re.compile(r"[0-9a-f]{64}")
JOURNAL_KEYS = {"schema_version", "created_utc", "evidence_id", "raw_path", "originals", "summary_before", "planned", "recovery"}
ORIGINAL_PATHS = (*telemetry.INDEX_PATHS, "case.json")
BOUNDARY = "Recovered byte/index state only; semantic completeness, runtime behavior and prior report approval are not renewed."


class RecoveryError(core.CaseError):
    """Fixed diagnostics that do not expose raw journal or capture values."""


def _digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()


def _same(left, right):
    """JSON value identity distinguishes booleans, integers and floats."""
    return _digest(left) == _digest(right)


def snapshot(case):
    """Hash all regular case files, including hidden files; never follow links."""
    case = core.check_path(case, must_exist=True)
    if not case.is_dir():
        raise RecoveryError("Case must be a directory")
    files, directories = {}, []

    def visit(directory):
        core.check_path(directory, must_exist=True)
        for path in sorted(directory.iterdir(), key=lambda item: item.name):
            core.check_path(path, must_exist=True)
            relative = path.relative_to(case).as_posix()
            info = path.lstat()
            if stat.S_ISDIR(info.st_mode):
                directories.append(relative)
                visit(path)
            elif stat.S_ISREG(info.st_mode):
                files[relative] = {"sha256": core.sha256_file(path), "size": info.st_size}
            else:
                raise RecoveryError("Case contains a nonregular filesystem entry")

    visit(case)
    state = {"files": files, "directories": directories}
    return {**state, "sha256": _digest(state)}


def _process_state(pid):
    """Read-only liveness check; os.kill is deliberately never used on Windows."""
    if type(pid) is not int or pid <= 0 or pid > 0xFFFFFFFF:
        return "unknown"
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel.GetExitCodeProcess.restype = wintypes.BOOL
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel.CloseHandle.restype = wintypes.BOOL
        handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return "dead" if ctypes.get_last_error() == 87 else "unknown"  # ERROR_INVALID_PARAMETER
        try:
            code = wintypes.DWORD()
            if not kernel.GetExitCodeProcess(handle, ctypes.byref(code)):
                return "unknown"
            return "live" if code.value == 259 else "dead"  # STILL_ACTIVE
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return "live"
    except ProcessLookupError:
        return "dead"
    except (PermissionError, OSError, OverflowError):
        return "unknown"


def lock_state(case, relative=".case.lock"):
    path = core.safe_destination(case, relative)
    if not path.exists():
        return {"state": "absent"}
    digest = core.sha256_file(path)
    try:
        value = core.read_json(path)
        if not isinstance(value, dict) or set(value) != {"pid", "created_utc"} or not core._timestamp(value.get("created_utc")):
            raise RecoveryError("Unsupported lock record")
        state = _process_state(value.get("pid"))
        return {"state": state, "pid": value.get("pid") if type(value.get("pid")) is int else None, "sha256": digest, "identity": "legacy-local-pid-only", "limit": "No host or process-start identity; a dead local PID permits copy recovery only."}
    except (ValueError, OSError, TypeError):
        return {"state": "unknown", "sha256": digest, "limit": "Malformed, unsupported or unreadable lock; original retained."}


def _analysis_state(case, state):
    """Inspect run locks and exact receipts; no dependency executable is launched."""
    locks, adopted = [], {}
    for name in state["files"]:
        parts = Path(name).parts
        if parts[:2] != ("work", "analysis"):
            continue  # Archived recovery locks are historical files, not writers.
        if len(parts) == 4 and parts[:2] == ("work", "analysis") and parts[-1] == "receipt.json":
            try:
                path, receipt = analysis_run.read_analysis_receipt(case, core.safe_destination(case, name))
                adopted[name] = {"case_id": receipt["case_id"], "sha256": state["files"][name]["sha256"]}
            except (ValueError, OSError, TypeError, KeyError):
                pass  # Unrecognized historical work is preserved without adoption.
        if parts[-1] != ".registration.lock":
            continue
        row = {"path": name, "lock": lock_state(case, name), "resumable": False}
        if len(parts) == 4 and parts[:2] == ("work", "analysis"):
            receipt_name = str(Path(name).with_name("receipt.json")).replace("\\", "/")
            row["receipt"] = receipt_name
            try:
                _, receipt, plan = analysis_run.registration_plan(case, core.safe_destination(case, receipt_name))
                row.update(resumable=True, run_state=receipt["state"], output_count=len(plan), already_indexed=sum(item["existing"] is not None for item in plan))
            except (ValueError, OSError, TypeError, KeyError):
                row["diagnostic"] = "Completed receipt, outputs or indexed registration prefix do not verify."
        else:
            row["diagnostic"] = "Registration lock is outside the supported run layout."
        locks.append(row)
    return locks, adopted


def _promoted(record, coverage):
    """Mirror the existing journal's two possible mark_in_progress states."""
    record, coverage = copy.deepcopy(record), copy.deepcopy(coverage)
    if record.get("status") in {"inventory_only", "complete"}:
        analysis = coverage.setdefault("analysis", {})
        analysis["complete"], analysis["status"] = False, "in_progress"
        if record["status"] == "complete":
            analysis["limitations"] = list(dict.fromkeys([*analysis.get("limitations", []), "Records were added after earlier completion; reconfirm analysis coverage."]))
            if record.get("status_declaration"):
                record.setdefault("status_history", []).append(record.pop("status_declaration"))
        record["status"] = "in_progress"
    return record, coverage


def _load_journal(case):
    path = core.safe_destination(case, telemetry.JOURNAL)
    journal = core.read_json(path)
    if not isinstance(journal, dict) or set(journal) != JOURNAL_KEYS or journal.get("schema_version") != 1 or not core._timestamp(journal.get("created_utc")):
        raise RecoveryError("Unsupported or malformed telemetry journal")
    if not re.fullmatch(r"E-[0-9a-f]{32}", str(journal.get("evidence_id", ""))):
        raise RecoveryError("Invalid journal evidence identity")
    originals, planned = journal.get("originals"), journal.get("planned")
    if not isinstance(originals, dict) or set(originals) != set(ORIGINAL_PATHS) or not isinstance(planned, dict) or set(planned) != set(telemetry.INDEX_PATHS):
        raise RecoveryError("Journal has unsupported write paths")
    if journal["summary_before"] is not None and not isinstance(journal["summary_before"], str):
        raise RecoveryError("Journal summary has invalid type")
    for name in ("index/evidence.json", "index/telemetry.json", "index/telemetry-imports.json"):
        before = originals[name]
        if before is None and name != "index/telemetry-imports.json":
            raise RecoveryError("Journal is missing a required original index")
        if before is not None and (not isinstance(before, list) or any(not isinstance(row, dict) for row in before)):
            raise RecoveryError("Journal original index shape is invalid")
        after = planned[name]
        if not isinstance(after, list) or any(not isinstance(row, dict) for row in after) or not _same(after[:len(before or [])], before or []):
            raise RecoveryError("Journal does not preserve existing index rows")
    if not isinstance(originals["case.json"], dict) or not isinstance(originals["index/coverage.json"], dict) or not isinstance(planned["index/coverage.json"], dict):
        raise RecoveryError("Journal metadata or coverage shape is invalid")
    before_evidence = originals["index/evidence.json"]
    before_imports = originals["index/telemetry-imports.json"] or []
    if len(planned["index/evidence.json"]) != len(before_evidence) + 1 or len(planned["index/telemetry-imports.json"]) != len(before_imports) + 1:
        raise RecoveryError("Journal must describe exactly one import")
    record = planned["index/evidence.json"][-1]
    receipt = planned["index/telemetry-imports.json"][-1]
    format_name = receipt.get("format")
    if format_name not in telemetry.FORMATS - {"auto"}:
        raise RecoveryError("Journal capture format is unsupported")
    expected_path = f"restricted/raw/{journal['evidence_id']}.{format_name}"
    if journal.get("raw_path") != expected_path or record.get("path") != expected_path:
        raise RecoveryError("Journal raw path does not match its evidence identity")
    core.safe_destination(case, expected_path)
    if not HASH.fullmatch(str(record.get("sha256", ""))) or receipt.get("sha256") != record["sha256"]:
        raise RecoveryError("Journal raw identity is invalid")
    if record.get("id") != journal["evidence_id"] or receipt.get("evidence_id") != journal["evidence_id"] or record.get("kind") != "telemetry-capture" or record.get("tool") != "xa-re-telemetry" or record.get("tool_version") != telemetry.VERSION or record.get("status") != "captured":
        raise RecoveryError("Journal capture provenance is unsupported")
    if record.get("created_utc") != journal["created_utc"] or receipt.get("created_utc") != journal["created_utc"] or not re.fullmatch(r"I-[0-9a-f]{32}", str(receipt.get("id", ""))):
        raise RecoveryError("Journal import identity is invalid")
    expected_coverage = copy.deepcopy(originals["index/coverage.json"])
    previous_receipts = expected_coverage.get("telemetry_imports", [])
    if not isinstance(previous_receipts, list):
        raise RecoveryError("Journal original import coverage is invalid")
    expected_coverage["telemetry_imports"] = [*previous_receipts, receipt]
    if not _same(planned["index/coverage.json"], expected_coverage):
        raise RecoveryError("Journal changes unrelated coverage")
    events = planned["index/telemetry.json"][len(originals["index/telemetry.json"]):]
    if any(row.get("evidence_id") != journal["evidence_id"] for row in events):
        raise RecoveryError("Journal includes unrelated telemetry rows")
    promoted_record, promoted_coverage = _promoted(originals["case.json"], planned["index/coverage.json"])
    for name in ORIGINAL_PATHS:
        current_path = core.safe_destination(case, name)
        current = core.read_json(current_path) if current_path.exists() else None
        choices = [originals[name]]
        if name in planned:
            choices.append(planned[name])
        choices.append(promoted_record if name == "case.json" else promoted_coverage if name == "index/coverage.json" else originals[name])
        if not any(_same(current, choice) for choice in choices):
            raise RecoveryError("Current index state is outside the journal transaction")
    return journal


def _raw_state(case, journal):
    path = core.safe_destination(case, journal["raw_path"])
    if not path.exists():
        return "missing"
    if core.sha256_file(path) != journal["planned"]["index/evidence.json"][-1]["sha256"]:
        return "incomplete-or-changed"
    return "verified"


def _verify_finish(case, journal):
    if _raw_state(case, journal) != "verified":
        raise RecoveryError("Finish requires the complete hash-matching raw capture")
    raw_path = core.safe_destination(case, journal["raw_path"])
    if raw_path.stat().st_size > telemetry.MAX_INPUT_BYTES:
        raise RecoveryError("Capture exceeds the supported importer size")
    receipt = journal["planned"]["index/telemetry-imports.json"][-1]
    before = journal["originals"]["index/telemetry.json"]
    expected_events = journal["planned"]["index/telemetry.json"][len(before):]
    raw = raw_path.read_bytes()
    matches = False
    # The legacy journal did not save the selected default provenance. Accept
    # only a supported default that reproduces every event and parser counter.
    for provenance in [None, *sorted(telemetry.PROVENANCE)]:
        events, measured = telemetry.parse_records(raw, receipt["format"], journal["evidence_id"], provenance)
        if _same(events, expected_events) and all(_same(receipt.get(key), value) for key, value in measured.items()):
            matches = True
            break
    if not matches or receipt.get("status") != ("partial" if receipt.get("records_rejected") else "parsed"):
        raise RecoveryError("Planned import does not reproduce the retained capture")
    record = journal["planned"]["index/evidence.json"][-1]
    expected_artifacts = [row["id"] for row in core._array(case, "artifacts") if row.get("sha256") == record["sha256"]]
    if record.get("artifact_ids") != expected_artifacts:
        raise RecoveryError("Planned capture artifact bindings differ")


def inspect_case(case):
    case = core.check_path(case, must_exist=True)
    before = snapshot(case)
    lock = lock_state(case)
    registrations, _ = _analysis_state(case, before)
    diagnostics = []
    journal_path = core.safe_destination(case, telemetry.JOURNAL)
    pending = {"present": journal_path.exists()}
    actions = []
    try:
        core.load_case(case)
        if journal_path.exists():
            pending["sha256"] = core.sha256_file(journal_path)
            journal = _load_journal(case)
            pending.update({"recognized": True, "raw_state": _raw_state(case, journal)})
            actions = ["rollback"]
            try:
                _verify_finish(case, journal)
                actions.append("finish")
            except (ValueError, OSError, TypeError, KeyError, UnicodeError):
                diagnostics.append("Finish unavailable: raw capture or planned parsing does not verify.")
        else:
            validation = core.validate_case(case, check_source=True)
            if validation["valid"] and validation["source_status"] == "matches":
                actions = ["reopen"]
            else:
                diagnostics.append("Existing state fails integrity/source checks; no-journal recovery cannot infer missing state.")
    except (ValueError, OSError, TypeError, KeyError, UnicodeError):
        diagnostics.append("Case metadata, indexes or pending transaction need manual inspection.")
        pending["recognized"] = False
    if lock["state"] in {"live", "unknown"}:
        actions = []
        diagnostics.append("Live or unknown lock owner blocks copy recovery; lock remains untouched.")
    if registrations:
        if any(row["lock"]["state"] != "dead" or not row["resumable"] for row in registrations):
            actions = []
            diagnostics.append("A live, unknown or unverifiable registration blocks recovery; original files and locks remain untouched.")
        elif not journal_path.exists() and "reopen" in actions:
            actions = ["resume-registration"]
        else:
            actions = []
            diagnostics.append("Combined telemetry and registration recovery is not supported automatically.")
    evidence_paths = set()
    try:
        evidence_paths = {row.get("path") for row in core._array(case, "evidence")}
    except (ValueError, OSError, TypeError, KeyError):
        pass
    orphan_raw = sorted(name for name in before["files"] if name.startswith("restricted/raw/") and name not in evidence_paths)
    temporary = sorted(name for name in before["files"] if Path(name).name.startswith(".xa-write-"))
    after = snapshot(case)
    stable = before == after
    if not stable:
        actions = []
        diagnostics.append("Case changed during inspection; retry after its writer has stopped.")
    return {"schema_version": 1, "case": str(case), "snapshot_sha256": before["sha256"], "stable": stable, "lock": lock, "analysis_registrations": registrations, "pending": pending, "candidate_actions": actions, "file_count": len(before["files"]), "bytes": sum(row["size"] for row in before["files"].values()), "orphan_raw_paths": orphan_raw, "temporary_paths": temporary, "diagnostics": diagnostics, "boundary": "Candidate actions still require copied-state validation. " + BOUNDARY}


def _copy_snapshot(source, destination, expected):
    destination.mkdir(exist_ok=False)
    for name in expected["directories"]:
        core.safe_destination(destination, name).mkdir(parents=True, exist_ok=True)
    for name, identity in expected["files"].items():
        original = core.safe_destination(source, name)
        target = core.safe_destination(destination, name)
        target.parent.mkdir(parents=True, exist_ok=True)
        with original.open("rb") as incoming, target.open("xb") as outgoing:
            shutil.copyfileobj(incoming, outgoing, 1024 * 1024)
            outgoing.flush()
            os.fsync(outgoing.fileno())
        if core.sha256_file(target) != identity["sha256"] or target.stat().st_size != identity["size"]:
            raise RecoveryError("Copied case file differs from the inspected snapshot")
    if snapshot(source) != expected or snapshot(destination) != expected:
        raise RecoveryError("Case snapshot changed while copying")


def _archive(case, relative, history):
    path = core.safe_destination(case, relative)
    if not path.exists():
        return
    if not path.is_file():
        raise RecoveryError("Historical recovery item is not a regular file")
    target = core.safe_destination(case, history + "/original/" + relative)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        raise RecoveryError("Recovery history destination already exists")
    path.rename(target)


def _reopen(case, parent, action, digest, history, adopted=None):
    record = core.load_case(case)
    record["case_id"] = parent["case_id"] + "-recovered-" + uuid.uuid4().hex[:8]
    record["created_utc"] = core.utc_now()
    if record.get("status_declaration"):
        record.setdefault("status_history", []).append(record.pop("status_declaration"))
    record["status"] = "in_progress"
    record["recovery_parent"] = {"case_id": parent["case_id"], "snapshot_sha256": digest, "action": action}
    if adopted:
        record["recovery_parent"]["analysis_receipts"] = adopted
    limitation = "Recovered copy: reconfirm analysis coverage and regenerate/review reports; prior exports and deliverables are historical."
    record["limitations"] = list(dict.fromkeys([*record["limitations"], limitation]))
    coverage = core.read_json(core.safe_destination(case, "index/coverage.json"))
    analysis = coverage.setdefault("analysis", {})
    analysis.update({"status": "in_progress", "complete": False})
    analysis["limitations"] = list(dict.fromkeys([*analysis.get("limitations", []), limitation]))
    for relative in ("case.json", "index/coverage.json"):
        preserved = core.safe_destination(case, history + "/original/" + relative)
        if not preserved.exists():
            _archive(case, relative, history)
    core.write_json(core.safe_destination(case, "case.json"), record)
    core.write_json(core.safe_destination(case, "index/coverage.json"), coverage)


def _diagnostic_text(value):
    """Retain exceptional surrogate characters as escapes in private UTF-8 JSON."""
    try:
        text = str(value)
    except Exception as rendering_error:
        text = "<unprintable " + type(value).__name__ + "; __str__ raised " + type(rendering_error).__name__ + ">"
    return text.encode("utf-8", errors="backslashreplace").decode("utf-8")


def _record_failure(stage, history, action, snapshot_sha256, phase, error):
    """Keep detailed failures private; ordinary diagnostics contain no raw error text."""
    diagnostic_path = history + "/failure.json"
    marker = {"status": "incomplete-recovery", "error_type": type(error).__name__, "phase": phase, "action": action, "source_snapshot_sha256": snapshot_sha256, "diagnostic_saved": False, "boundary": "Do not treat this staging directory as a completed recovery."}
    exceptions, seen = [], set()
    current = error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        detail = {"type": type(current).__module__ + "." + type(current).__qualname__, "message": _diagnostic_text(current)}
        for name in ("errno", "winerror", "filename", "filename2"):
            value = getattr(current, name, None)
            if value is not None:
                detail[name] = value if type(value) is int else _diagnostic_text(value)
        next_error = current.__cause__ if current.__cause__ is not None else current.__context__
        detail["next_relation"] = "cause" if current.__cause__ is not None else "context" if next_error is not None else None
        detail["context_suppressed"] = current.__suppress_context__
        exceptions.append(detail)
        current = next_error
    try:
        # No frame locals are captured. Messages, filenames and tracebacks may
        # still contain source/capture values, so they belong under restricted/.
        diagnostic = {"schema_version": 1, "tool": "xa-re-case-recovery", "tool_version": VERSION, "created_utc": core.utc_now(), "sensitivity": "restricted", "phase": phase, "action": action, "source_snapshot_sha256": snapshot_sha256, "exceptions": exceptions, "exception_cycle": current is not None, "traceback": _diagnostic_text("".join(traceback.format_exception(type(error), error, error.__traceback__))), "boundary": "Private handled-failure diagnostics; original case remains unchanged and this staging directory is incomplete."}
        core.write_json(core.safe_destination(stage, diagnostic_path), diagnostic)
        marker.update(diagnostic_saved=True, diagnostic_path=diagnostic_path)
    except Exception as diagnostic_error:
        marker["diagnostic_write_error_type"] = type(diagnostic_error).__name__
    try:
        core.write_json(core.safe_destination(stage, ".recovery-failed.json"), marker)
    except Exception:
        # A full/unwritable filesystem may prevent both records. Never replace
        # the original recovery error or claim that diagnostics were retained.
        pass
    return marker["diagnostic_saved"]


def recover_copy(case, output, snapshot_sha256, action):
    case = core.check_path(case, must_exist=True)
    output = core.check_path(output)
    if not isinstance(snapshot_sha256, str) or not HASH.fullmatch(snapshot_sha256):
        raise RecoveryError("An exact inspected snapshot SHA-256 is required")
    if action not in {"rollback", "finish", "reopen", "resume-registration"}:
        raise RecoveryError("Unsupported recovery action")
    parent = core.load_case(case)
    source = core.check_path(parent["source_root"], must_exist=True)
    if output.exists() or core._within(output, case) or core._within(case, output) or core._within(output, source) or core._within(source, output):
        raise RecoveryError("Output must be a new path outside the case and original source trees")
    report = inspect_case(case)
    if not report["stable"] or report["snapshot_sha256"] != snapshot_sha256:
        raise RecoveryError("Inspected snapshot is stale")
    if action not in report["candidate_actions"]:
        raise RecoveryError("Requested recovery is not supported by the inspected state")
    expected = snapshot(case)
    if expected["sha256"] != snapshot_sha256:
        raise RecoveryError("Inspected snapshot changed before copying")
    journal = _load_journal(case) if report["pending"]["present"] else None
    registrations, adopted = _analysis_state(case, expected)
    output.parent.mkdir(parents=True, exist_ok=True)
    core.check_path(output.parent, must_exist=True)
    stage = output.parent / (".recovery-incomplete-" + uuid.uuid4().hex)
    history = "restricted/recovery/" + uuid.uuid4().hex
    phase = "copy-snapshot"
    try:
        _copy_snapshot(case, stage, expected)
        phase = "archive-copied-state"
        core.write_json(core.safe_destination(stage, history + "/source-snapshot.json"), expected)
        # The copied lock is historical; the original lock is never removed.
        _archive(stage, ".case.lock", history)
        for registration in registrations:
            _archive(stage, registration["path"], history)
        with core.case_lock(stage, allow_pending=True):
            if journal:
                phase = "replay-telemetry-" + action
                selected = journal["originals"] if action == "rollback" else journal["planned"]
                if action == "finish":
                    _verify_finish(stage, journal)
                for relative, value in selected.items():
                    _archive(stage, relative, history)
                    if value is not None:
                        core.write_json(core.safe_destination(stage, relative), value)
                _archive(stage, telemetry.JOURNAL, history)
                # Endpoint materializations commit hashes of the previous indexes.
                for relative in ("index/endpoints.json", "index/endpoint-receipt.json"):
                    _archive(stage, relative, history)
            # Prior frozen deliverables are no longer an approved current handoff.
            phase = "archive-prior-deliverables"
            package_path = core.safe_destination(stage, "work/delivery-review/package.json")
            deliverables = set()
            if package_path.exists():
                try:
                    package = core.read_json(package_path)
                    deliverables = set(package.get("deliverables", []))
                    if any(not isinstance(name, str) for name in deliverables):
                        raise RecoveryError("Invalid prior deliverable list")
                except (ValueError, TypeError):
                    raise RecoveryError("Prior handoff needs manual inspection") from None
                _archive(stage, "work/delivery-review/package.json", history)
            deliverables.update(path.name for path in stage.iterdir() if path.is_file() and path.suffix.lower() in {".md", ".markdown", ".html"})
            for relative in sorted(deliverables):
                # Never let a forged package nominate the evidence/index store.
                if relative == "case.json" or relative.startswith(("index/", "restricted/")) or relative == ".case.lock":
                    raise RecoveryError("Prior handoff has an unsafe deliverable")
                _archive(stage, relative, history)
            phase = "reopen-copied-case"
            _reopen(stage, parent, action, snapshot_sha256, history, adopted)
            phase = "render-copied-summary"
            core._summary(stage)
            phase = "validate-copied-case"
            validation = core.validate_case(stage, check_source=True)
            if not validation["valid"] or validation["source_status"] != "matches":
                raise RecoveryError("Recovered state fails integrity or source validation")
            receipt = {"schema_version": 1, "tool": "xa-re-case-recovery", "tool_version": VERSION, "created_utc": core.utc_now(), "source_case": str(case), "source_case_id": parent["case_id"], "source_snapshot_sha256": snapshot_sha256, "action": action, "original_untouched": True, "source_status": validation["source_status"], "historical_directory": history, "boundary": BOUNDARY}
            phase = "write-recovery-receipt"
            core.write_json(core.safe_destination(stage, history + "/receipt.json"), receipt)
            phase = "release-copied-case-lock"
        if action == "resume-registration":
            phase = "resume-analysis-registration"
            # Each ordinary registration owns its own case lock. Never nest it
            # under the recovery writer lock or change the historical receipt.
            resumed = [analysis_run.register_run(stage, core.safe_destination(stage, row["receipt"])) for row in registrations]
            phase = "render-resumed-summary"
            core.summarize(stage)
            phase = "validate-resumed-registration"
            validation = core.validate_case(stage, check_source=True)
            if not validation["valid"] or validation["source_status"] != "matches":
                raise RecoveryError("Resumed registration fails integrity or source validation")
            receipt["resumed_registrations"] = resumed
            phase = "write-resumed-recovery-receipt"
            core.write_json(core.safe_destination(stage, history + "/receipt.json"), receipt)
        phase = "verify-original-unchanged"
        final_locks, _ = _analysis_state(case, expected)
        if snapshot(case) != expected or lock_state(case)["state"] in {"live", "unknown"} or any(row["lock"]["state"] != "dead" for row in final_locks):
            raise RecoveryError("Original case changed or acquired a writer during recovery")
        if output.exists():
            raise RecoveryError("Output was created by another writer")
        core.check_path(output)
        core.check_path(stage, must_exist=True)
        phase = "publish-recovered-copy"
        stage.rename(output)
        return {"status": "recovered-copy", "case": str(output), "receipt": str(output / history / "receipt.json"), "source_snapshot_sha256": snapshot_sha256, "action": action, "original_untouched": True, "boundary": BOUNDARY}
    except Exception as error:
        diagnostic_saved = False
        if stage.exists():
            try:
                diagnostic_saved = _record_failure(stage, history, action, snapshot_sha256, phase, error)
            except Exception:
                pass
        detail_status = "private diagnostics saved" if diagnostic_saved else "private diagnostics could not be saved"
        raise RecoveryError("Recovery did not publish; original preserved; " + detail_status + "; inspect staging directory " + str(stage)) from error


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("inspect", help="Read-only interruption and recovery assessment")
    inspect.add_argument("--case", type=Path, required=True)
    recover = commands.add_parser("recover-copy", help="Create a verified new copy; never remove the original lock")
    recover.add_argument("--case", type=Path, required=True)
    recover.add_argument("--out", type=Path, required=True)
    recover.add_argument("--snapshot-sha256", required=True, help="Exact token returned by inspect")
    recover.add_argument("--action", choices=("rollback", "finish", "reopen", "resume-registration"), required=True)
    args = parser.parse_args(argv)
    try:
        result = inspect_case(args.case) if args.command == "inspect" else recover_copy(args.case, args.out, args.snapshot_sha256, args.action)
        print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))
        return 0
    except (ValueError, OSError, TypeError, KeyError, UnicodeError) as error:
        message = str(error) if isinstance(error, RecoveryError) else "Recovery input or filesystem error (" + type(error).__name__ + ")"
        print(json.dumps({"status": "recovery-refused", "error": message}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
