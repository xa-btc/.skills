#!/usr/bin/env python3
"""Run a small set of static ILSpy operations with private, reusable evidence receipts.

This adapter launches the explicitly selected ILSpy and dotnet host, never an input
assembly or project. It neither installs tools nor guarantees decompilation quality.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import stat
import subprocess
import sys
import time
import uuid

_SPEC = importlib.util.spec_from_file_location("xa_analysis_core", Path(__file__).with_name("xa_re.py"))
assert _SPEC is not None and _SPEC.loader is not None
core = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(core)

_CAPTURE_SPEC = importlib.util.spec_from_file_location("xa_invocation", Path(__file__).with_name("invocation.py"))
invocation = importlib.util.module_from_spec(_CAPTURE_SPEC)
_CAPTURE_SPEC.loader.exec_module(invocation)

SCHEMA_VERSION = 1
NATIVE_SCHEMA_VERSION = 2
OPERATIONS = {"types", "csharp", "il"}
# Environment that can change executable/runtime/dependency selection. Values stay
# in the private receipt; CLI status never prints them or raw engine output.
ENVIRONMENT_KEYS = ("PATH", "DOTNET_ROOT", "DOTNET_ROOT_X64", "DOTNET_ROOT_X86",
                    "DOTNET_ROLL_FORWARD", "DOTNET_ROLL_FORWARD_TO_PRERELEASE",
                    "DOTNET_MULTILEVEL_LOOKUP", "DOTNET_ADDITIONAL_DEPS",
                    "DOTNET_SHARED_STORE", "DOTNET_STARTUP_HOOKS", "DOTNET_HOST_PATH",
                    "CORECLR_ENABLE_PROFILING", "CORECLR_PROFILER", "CORECLR_PROFILER_PATH",
                    "JAVA_HOME", "JAVA_TOOL_OPTIONS", "_JAVA_OPTIONS", "JDK_JAVA_OPTIONS",
                    "CLASSPATH", "GHIDRA_EXTERNAL_MODULES", "LD_LIBRARY_PATH", "LD_PRELOAD",
                    "DYLD_LIBRARY_PATH", "DYLD_INSERT_LIBRARIES")
COMMON_ROLES = {"case_source", "target", "adjacent_dependencies", "tool_executable", "tool_distribution",
                "adapter_python", "adapter_code", "case_helper_code"}
ADAPTERS = {
    "ilspy": {"kind": "managed-static-run", "label": "ILSpy static adapter",
              "roles": COMMON_ROLES | {"runtime_host", "runtime_dependencies"}},
    "llvm": {"kind": "native-static-run", "label": "LLVM static adapter",
             "roles": COMMON_ROLES | {"native_adapter_code"}},
    "ghidra": {"kind": "native-static-run", "label": "Ghidra static adapter",
               "roles": COMMON_ROLES | {"native_adapter_code", "runtime_host", "runtime_dependencies", "export_script"}},
}
LIMITATIONS = ["Process success is not semantic correctness or complete recovery.",
               "IL output always covers the whole assembly; selectors are never passed to ILSpy's IL route.",
               "Recorded dependencies are a declared scope, not an automatically proven transitive closure.",
               "Receipts detect accidental drift; they are not signed attestations or a process sandbox."]


def _file(path):
    result = core.check_path(path, must_exist=True)
    if not result.is_file():
        raise core.CaseError("Expected a regular file")
    return result


def _launcher(path):
    result = _file(path)
    if not Path(path).is_absolute() or result.suffix.lower() in {".py", ".sh", ".ps1", ".bat", ".cmd", ".dll"}:
        raise core.CaseError("Use an explicit absolute executable, not a script, assembly or shell wrapper")
    return result


def _snapshot(path, role, recursive=True):
    return {"role": role, **core.snapshot_path(path, recursive)}


def _host_identity():
    return {"system": platform.system(), "release": platform.release(), "machine": platform.machine(),
            "python": sys.version, "environment": {key: os.environ.get(key) for key in ENVIRONMENT_KEYS}}


def _digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()).hexdigest()


def _dependency_key(receipt):
    keys = ("request", "dependencies", "host", "adapter") if "adapter" in receipt else ("request", "dependencies", "host")
    return _digest({key: receipt[key] for key in keys})


def _overlap(left, right):
    return core._within(left, right) or core._within(right, left)


def _assert_output_isolated(case, run, paths):
    source = core.check_path(core.load_case(case)["source_root"], must_exist=True)
    # A file source's containing directory supplies implicit dependency lookup.
    protected = [source if source.is_dir() else source.parent, *paths]
    for path in protected:
        path = core.check_path(path, must_exist=True)
        if _overlap(run, path):
            raise core.CaseError("Analysis output overlaps an input, dependency or tool scope")


def _capture(argv, cwd, stem, timeout):
    """Compatibility entry point; invocation v1 owns streaming and crash records."""
    return invocation.capture_command(argv, cwd, cwd, stem, timeout)


def _text(run, record, stream="stdout"):
    return (run / record[stream]).read_bytes().decode("utf-8-sig", errors="replace")


def _source_artifact(case, artifact_id):
    inventory_path = core.safe_destination(case, "index/artifacts.json")
    if core.sha256_file(inventory_path) != core.read_json(core.safe_destination(case, "index/inventory-receipt.json")).get("sha256"):
        raise core.CaseError("Artifact inventory integrity failed")
    inventory = core.read_json(inventory_path)
    found = [row for row in inventory if row.get("id") == artifact_id]
    if len(found) != 1 or found[0].get("status") != "indexed":
        raise core.CaseError("Select exactly one successfully indexed artifact")
    source = core.check_path(core.load_case(case)["source_root"], must_exist=True)
    target = source / found[0]["relative_path"] if source.is_dir() else source
    target = _file(target)
    if core.sha256_file(target) != found[0].get("sha256"):
        raise core.CaseError("Selected artifact changed; initialize a new case")
    if core.validate_case(case, check_source=True)["source_status"] != "matches":
        raise core.CaseError("Original source scope changed; initialize a new case")
    return target


def _output_rows(run):
    return [{"path": path.name, "sha256": core.sha256_file(path), "size": path.stat().st_size}
            for path in sorted(run.glob("*.bin"))]


def _receipt_path(case, supplied):
    path = _file(supplied)
    allowed = core.safe_destination(case, "work/analysis")
    if not core._within(path, allowed) or path.name != "receipt.json":
        raise core.CaseError("Receipt must be in this case's work/analysis run directory")
    return path


def _read_receipt(case, receipt_path):
    path = _receipt_path(case, receipt_path)
    receipt = core.read_json(path)
    if not isinstance(receipt, dict) or type(receipt.get("schema_version")) is not int or receipt["schema_version"] not in {SCHEMA_VERSION, NATIVE_SCHEMA_VERSION}:
        raise core.CaseError("Unsupported analysis receipt")
    identity = receipt.get("adapter", "ilspy")  # Missing only means the legacy ILSpy schema.
    if not isinstance(identity, str) or identity not in ADAPTERS:
        raise core.CaseError("Unknown analysis adapter identity")
    if (receipt["schema_version"] == SCHEMA_VERSION) != (identity == "ilspy"):
        raise core.CaseError("Schema 1 is reserved for ILSpy; native adapters require schema 2")
    owner = core.load_case(case)
    if receipt.get("case_id") != owner["case_id"]:
        relative = path.relative_to(core.check_path(case, must_exist=True)).as_posix()
        parent = owner.get("recovery_parent")
        adoptions = parent.get("analysis_receipts") if isinstance(parent, dict) else None
        adoption = adoptions.get(relative) if isinstance(adoptions, dict) else None
        if not isinstance(adoption, dict) or adoption != {"case_id": receipt.get("case_id"), "sha256": core.sha256_file(path)}:
            raise core.CaseError("Analysis receipt belongs to another case without a byte-bound recovery adoption")
    expected = {"dependencies", "request", "host", "attempts", "outputs", "run_id", "state"}
    if not expected <= receipt.keys():
        raise core.CaseError("Incomplete analysis receipt structure")
    if not isinstance(receipt["request"], dict):
        raise core.CaseError("Analysis request must be an object")
    if identity == "ilspy" and (receipt["request"].get("operation") not in OPERATIONS or "engine" in receipt["request"]):
        raise core.CaseError("Legacy ILSpy identity cannot describe a native or unknown operation")
    if identity != "ilspy":
        request = receipt["request"]
        engines = {"llvm-readobj", "llvm-objdump"} if identity == "llvm" else {"ghidra"}
        if not isinstance(request, dict) or request.get("engine") not in engines:
            raise core.CaseError("Native receipt engine does not match its adapter")
        if request.get("operation") != {"llvm-readobj": "metadata", "llvm-objdump": "disassemble", "ghidra": "decompile"}[request["engine"]] or request.get("target_execution") is not False:
            raise core.CaseError("Native receipt operation is outside the static contract")
    for row in receipt["outputs"]:
        if not isinstance(row, dict) or set(row) != {"path", "sha256", "size"} or Path(row["path"]).name != row["path"] or not row["path"].endswith(".bin"):
            raise core.CaseError("Invalid analysis output record")
        core.check_path(path.parent / row["path"])
    return path, receipt


def read_analysis_receipt(case, receipt_path):
    """Read a local run or its exact, explicitly adopted historical receipt."""
    return _read_receipt(case, receipt_path)


def trusted_launcher(path):
    """Validate an explicitly supplied executable; validation is not origin trust."""
    return _launcher(path)


def source_artifact(case, artifact_id):
    """Resolve one unchanged inventoried input, without loading or executing it."""
    return _source_artifact(case, artifact_id)


def snapshot_dependency(path, role, recursive=True):
    """Return a complete declared file/tree identity without following links."""
    return _snapshot(path, role, recursive)


class StaticRun:
    """Shared schema-2 lifecycle for known native adapters.

    Engine adapters own their fixed commands and semantic coverage. This class
    owns dependency snapshots, private streams, interruption state and the same
    registration/recovery contract used by the legacy ILSpy adapter. It is not
    a generic command CLI, a tool trust policy or an execution sandbox.
    """

    def __init__(self, case, artifact_id, identity, request, specifications, timeout, limitations):
        if identity not in {"llvm", "ghidra"}:
            raise core.CaseError("Unsupported native adapter")
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not 0 < timeout <= 3600:
            raise core.CaseError("Timeout must be greater than zero and at most 3600 seconds")
        self.case = core.check_path(case, must_exist=True)
        self.target = _source_artifact(self.case, artifact_id)
        source = core.check_path(core.load_case(self.case)["source_root"], must_exist=True)
        run_id = "R-" + uuid.uuid4().hex
        self.run = core.safe_destination(self.case, "work/analysis/" + run_id)
        self.timeout = timeout
        specs = [(source, "case_source", True), (self.target, "target", True),
                 (self.target.parent, "adjacent_dependencies", False),
                 (sys.executable, "adapter_python", True), (Path(__file__), "adapter_code", True),
                 (Path(invocation.__file__), "invocation_helper", True),
                 (Path(core.__file__), "case_helper_code", True), *specifications]
        _assert_output_isolated(self.case, self.run, [core.check_path(path, must_exist=True) for path, _, _ in specs])
        snapshots = [_snapshot(path, role, recursive) for path, role, recursive in specs]
        missing = ADAPTERS[identity]["roles"] - {row["role"] for row in snapshots}
        if missing:
            raise core.CaseError("Native adapter omitted required provenance roles")
        actual_request = {**request, "artifact_id": artifact_id, "target": str(self.target), "timeout_seconds": timeout}
        self.receipt = {"schema_version": NATIVE_SCHEMA_VERSION, "adapter": identity,
                        "case_id": core.load_case(self.case)["case_id"], "run_id": run_id,
                        "created_utc": core.utc_now(), "state": "running", "request": actual_request,
                        "dependencies": snapshots, "host": _host_identity(), "attempts": [], "outputs": [],
                        "coverage": {"requested": actual_request["operation"], "semantic_complete": False},
                        "limitations": list(limitations), "events": []}
        self.receipt["dependency_key"] = _dependency_key(self.receipt)
        with core.case_lock(self.case):
            self.run.mkdir(parents=True, exist_ok=False)
            core.write_json(self.run / "receipt.json", self.receipt)

    def __enter__(self):
        return self

    def capture(self, argv, label, timeout=None):
        if not re.fullmatch(r"[a-z0-9-]+", label):
            raise core.CaseError("Invalid static operation label")
        attempt = _capture(argv, self.run, f"{len(self.receipt['attempts']):02d}-{label}", timeout or self.timeout)
        attempt["role"] = label
        self.receipt["attempts"].append(attempt)
        self.receipt["outputs"] = _output_rows(self.run)
        core.write_json(self.run / "receipt.json", self.receipt)
        return attempt

    def text(self, attempt, stream="stdout"):
        return _text(self.run, attempt, stream)

    def bind_version_probe(self, attempt):
        self.receipt["native_version_probe"] = {stream: core.sha256_file(self.run / attempt[stream])
                                                for stream in ("stdout", "stderr")}

    def create_owned_directory(self, path):
        """Create isolated run-owned engine storage, including declared staging."""
        path = core.check_path(path)
        _assert_output_isolated(self.case, path, [core.check_path(row["path"], must_exist=True) for row in self.receipt["dependencies"]])
        path.mkdir(parents=True, exist_ok=False)
        return path

    def __exit__(self, error_type, error, traceback):
        ordinary = error is not None and isinstance(error, (core.CaseError, OSError, ValueError, TypeError, KeyError))
        if error is not None:
            self.receipt["state"] = "failed" if ordinary else "interrupted"
            self.receipt["events"].append("adapter_error:" + type(error).__name__)
            self.receipt["error_details"] = str(error)
        try:
            changed = []
            for row in self.receipt["dependencies"]:
                try:
                    same = _snapshot(row["path"], row["role"], row["recursive"]) == row
                except (core.CaseError, OSError):
                    same = False
                if not same:
                    changed.append(row["role"])
            if changed:
                self.receipt["state"] = "failed" if error is None or ordinary else "interrupted"
                self.receipt["events"].append("dependencies_changed_during_run")
                self.receipt["changed_roles"] = changed
        finally:
            if self.receipt["state"] == "running":
                self.receipt["state"] = "failed"
                self.receipt["events"].append("adapter_did_not_declare_result")
            self.receipt["outputs"] = _output_rows(self.run)
            self.receipt["finished_utc"] = core.utc_now()
            core.write_json(self.run / "receipt.json", self.receipt)
        return ordinary

    def result(self, register=True):
        if self.receipt["state"] in {"running", "interrupted"}:
            raise core.CaseError("Unfinished run requires inspection before registration")
        registration = register_run(self.case, self.run / "receipt.json") if register else None
        return {"run_id": self.receipt["run_id"], "state": self.receipt["state"],
                "receipt": str(self.run / "receipt.json"), "registered": registration is not None,
                "scope": self.receipt["coverage"].get("produced", "no_analysis_output")}


def registration_plan(case, receipt_path):
    """Read-only, hash-checked registration plan; never execute or renew a run."""
    path, receipt = _read_receipt(case, receipt_path)
    if receipt["state"] in {"running", "interrupted"}:
        raise core.CaseError("Inspect unfinished output; a running/interrupted receipt cannot be registered as completed")
    if receipt["state"] not in {"succeeded", "degraded", "failed"}:
        raise core.CaseError("Unknown analysis run state")
    names = [row["path"] for row in receipt["outputs"]]
    if len(names) != len(set(names)) or set(names) != {file.name for file in path.parent.glob("*.bin")}:
        raise core.CaseError("Analysis output membership differs from the completed receipt")
    artifacts = core.read_json(core.safe_destination(case, "index/artifacts.json"))
    if not isinstance(artifacts, list) or any(not isinstance(row, dict) for row in artifacts):
        raise core.CaseError("Artifact index must contain object rows")
    if receipt["request"]["artifact_id"] not in {row.get("id") for row in artifacts}:
        raise core.CaseError("Analysis artifact is not indexed in this case")
    files = [(path.parent / row["path"], row["sha256"]) for row in receipt["outputs"]]
    files.append((path, core.sha256_file(path)))
    indexed = core.read_json(core.safe_destination(case, "index/evidence.json"))
    if not isinstance(indexed, list) or any(not isinstance(row, dict) for row in indexed):
        raise core.CaseError("Evidence index must contain object rows")
    rows = []
    for file, expected in files:
        if core.sha256_file(_file(file)) != expected:
            raise core.CaseError("Analysis output changed before evidence registration")
        label = receipt["run_id"] + ":" + file.name
        kind = ADAPTERS[receipt.get("adapter", "ilspy")]["kind"]
        matches = [row for row in indexed if row.get("kind") == kind and row.get("label") == label]
        if matches:
            if len(matches) != 1 or matches[0].get("sha256") != expected or matches[0].get("artifact_ids") != [receipt["request"]["artifact_id"]]:
                raise core.CaseError("Existing analysis evidence differs; do not overwrite it")
            if core.sha256_file(core.safe_destination(case, matches[0]["path"])) != expected:
                raise core.CaseError("Registered analysis evidence is corrupt")
        rows.append({"file": file, "sha256": expected, "label": label, "existing": matches[0] if matches else None})
    saved_path = path.parent / "registration.json"
    if saved_path.exists():
        saved = core.read_json(_file(saved_path))
        ids = saved.get("evidence_ids") if isinstance(saved, dict) else None
        if not isinstance(ids, list) or not ids or len(ids) > len(rows) or ids != [row["existing"]["id"] if row["existing"] else None for row in rows[:len(ids)]] or saved.get("schema_version") != 1 or saved.get("run_id") != receipt["run_id"] or saved.get("receipt_sha256") != core.sha256_file(path) or type(saved.get("complete")) is not bool or saved["complete"] != (len(ids) == len(rows)):
            raise core.CaseError("Saved registration does not match the recorded evidence prefix")
    return path, receipt, rows


def run_analysis(case, artifact_id, tool, operation, tool_root, host, host_roots,
                 type_name=None, member=None, references=(), dependencies=(), helpers=(),
                 configs=(), settings=None, timeout=120, register=True):
    """Known operations only; the caller explicitly selects engine/runtime provenance."""
    case = core.check_path(case, must_exist=True)
    if operation not in OPERATIONS or (type_name and member) or (operation != "csharp" and (type_name or member)):
        raise core.CaseError("Selectors apply only to C# and --type/--member are mutually exclusive")
    if not isinstance(timeout, (int, float)) or not 0 < timeout <= 3600:
        raise core.CaseError("Timeout must be greater than zero and at most 3600 seconds")
    for selector in (type_name, member):
        if selector is not None and (not isinstance(selector, str) or not selector.strip() or "\x00" in selector):
            raise core.CaseError("Invalid selector")
    tool, host = _launcher(tool), _launcher(host)
    tool_root = core.check_path(tool_root, must_exist=True)
    if not tool_root.is_dir() or not host_roots:
        raise core.CaseError("Tool distribution directory and host runtime dependency roots are required")
    if tool_root == tool.parent and (tool_root / ".store").exists():
        raise core.CaseError("Select the installed package's distribution, not the shared shim directory")
    references = [core.check_path(path, must_exist=True) for path in references]
    if any(not path.is_dir() for path in references):
        raise core.CaseError("Reference paths must be directories")
    target = _source_artifact(case, artifact_id)
    source = core.check_path(core.load_case(case)["source_root"], must_exist=True)
    if any(path == target or (source.is_dir() and core._within(path, source)) for path in (tool, host)):
        raise core.CaseError("A tool or runtime executable cannot be an imported target")
    run_id = "R-" + uuid.uuid4().hex
    run = core.safe_destination(case, "work/analysis/" + run_id)
    specifications = [(source, "case_source", True), (target, "target", True), (target.parent, "adjacent_dependencies", False),
                      (tool, "tool_executable", True), (tool_root, "tool_distribution", True),
                      (host, "runtime_host", True), (sys.executable, "adapter_python", True),
                      (Path(__file__), "adapter_code", True), (Path(core.__file__), "case_helper_code", True)]
    specifications.append((Path(invocation.__file__), "invocation_helper", True))
    for role, paths in (("runtime_dependencies", host_roots), ("referencepath", references),
                        ("dependency", dependencies), ("helper", helpers), ("config", configs)):
        specifications.extend((path, role, True) for path in paths)
    if settings:
        settings = _file(settings)
        specifications.append((settings, "ilspy_settings", True))
    _assert_output_isolated(case, run, [core.check_path(path, must_exist=True) for path, _, _ in specifications])
    snapshots = [_snapshot(path, role, recursive) for path, role, recursive in specifications]
    request = {"operation": operation, "artifact_id": artifact_id, "target": str(target),
               "type": type_name, "member": member, "referencepaths": [str(path) for path in references],
               "settings": str(settings) if settings else None, "timeout_seconds": timeout,
               "fallback": "whole_assembly_il", "update_check": "disabled"}
    receipt = {"schema_version": SCHEMA_VERSION, "case_id": core.load_case(case)["case_id"],
               "run_id": run_id, "created_utc": core.utc_now(), "state": "running", "request": request,
               "dependencies": snapshots, "host": _host_identity(), "attempts": [], "outputs": [],
               "coverage": {"requested": operation, "selector": member or type_name, "semantic_complete": False},
               "limitations": LIMITATIONS, "events": []}
    receipt["dependency_key"] = _dependency_key(receipt)
    with core.case_lock(case):
        run.mkdir(parents=True, exist_ok=False)
        core.write_json(run / "receipt.json", receipt)

    def capture(argv, label):
        attempt = _capture(argv, run, f"{len(receipt['attempts']):02d}-{label}", timeout)
        attempt["role"] = label
        receipt["attempts"].append(attempt)
        receipt["outputs"] = _output_rows(run)
        core.write_json(run / "receipt.json", receipt)
        return attempt

    try:
        version = capture([tool, "--version"], "version")
        help_result = capture([tool, "--help"], "help")
        host_result = capture([host, "--info"], "host")
        help_text = _text(run, help_result)
        version_text = _text(run, version)
        match = re.search(r"(?m)^ilspycmd:\s*([^\r\n]+)", version_text)
        if any(row["status"] != "succeeded" for row in (version, help_result, host_result)) or not match:
            receipt["events"].append("preflight_failed")
            receipt["state"] = "failed"
        elif "--disable-updatecheck" not in help_text or "--ilcode" not in help_text:
            receipt["events"].append("required_known_flags_unavailable")
            receipt["state"] = "failed"
        else:
            receipt["tool_version"] = match.group(1).strip()
            receipt["host_output_sha256"] = core.sha256_file(run / host_result["stdout"])
            common = [tool, "--disable-updatecheck"]
            if references and "--referencepath" not in help_text:
                raise core.CaseError("Installed ILSpy lacks the required referencepath option")
            for path in references:
                common.extend(["--referencepath", path])
            if settings:
                if "--ilspy-settingsfile" not in help_text:
                    raise core.CaseError("Installed ILSpy lacks the requested settings option")
                common.extend(["--ilspy-settingsfile", settings])
            fallback = operation == "csharp" and member is not None and "--member" not in help_text
            if fallback:
                receipt["events"].append("member_flag_unavailable_using_whole_assembly_il")
            else:
                command = list(common)
                if operation == "types":
                    if "--list" not in help_text:
                        raise core.CaseError("Installed ILSpy lacks the list option")
                    command.extend(["--list", "cidse"])
                elif operation == "il":
                    command.append("--ilcode")
                elif type_name:
                    if "--type" not in help_text:
                        raise core.CaseError("Installed ILSpy lacks the type option")
                    command.extend(["--type", type_name])
                elif member:
                    command.extend(["--member", member])
                attempt = capture([*command, target], operation)
                fallback = operation == "csharp" and attempt["status"] != "succeeded"
                if fallback:
                    receipt["events"].append("csharp_failed_using_whole_assembly_il")
                else:
                    receipt["state"] = "succeeded" if attempt["status"] == "succeeded" else "failed"
                    receipt["coverage"]["produced"] = "whole_assembly_il" if operation == "il" else "selected_csharp" if type_name or member else operation
            if fallback:
                attempt = capture([*common, "--ilcode", target], "fallback-il")
                receipt["state"] = "degraded" if attempt["status"] == "succeeded" else "failed"
                receipt["coverage"].update(produced="whole_assembly_il", expanded_scope=True,
                                           unresolved_selector=member or type_name, requested_representation_recovered=False)
        # Detect input, tool or helper mutation during all probes/analysis.
        changed = [row["role"] for row in snapshots if _snapshot(row["path"], row["role"], row["recursive"]) != row]
        if changed:
            receipt["state"] = "failed"
            receipt["events"].append("dependencies_changed_during_run")
            receipt["changed_roles"] = changed
    except (core.CaseError, OSError) as error:
        receipt["state"] = "failed"
        receipt["events"].append("adapter_error:" + type(error).__name__)
        receipt["error_details"] = str(error)  # Private evidence, never CLI status.
    except BaseException:
        receipt["state"] = "interrupted"
        raise
    finally:
        receipt["outputs"] = _output_rows(run)
        receipt["finished_utc"] = core.utc_now()
        core.write_json(run / "receipt.json", receipt)
    registration = register_run(case, run / "receipt.json") if register else None
    return {"run_id": run_id, "state": receipt["state"], "receipt": str(run / "receipt.json"),
            "registered": registration is not None, "scope": receipt["coverage"].get("produced", "no_analysis_output")}


def check_run(case, receipt_path, host=None, tool=None):
    """Check recorded bytes/roles/options, not semantic truth or historical omissions."""
    path, receipt = _read_receipt(case, receipt_path)
    issues = []
    # The receipt's historical paths are not the current case's authority. A
    # source-root change, damaged inventory or corrupted registered capture must
    # not pass merely because the original run directory still hashes correctly.
    try:
        validation = core.validate_case(case, check_source=True)
        if not validation["valid"] or validation["source_status"] != "matches":
            issues.append({"role": "case", "reason": "case_integrity_or_source_changed"})
        source = core.check_path(core.load_case(case)["source_root"], must_exist=True)
        sources = [row["path"] for row in receipt["dependencies"] if row.get("role") == "case_source"]
        if sources != [str(source)]:
            issues.append({"role": "case_source", "reason": "case_source_binding_changed"})
        artifacts = core.read_json(core.safe_destination(case, "index/artifacts.json"))
        selected = [row for row in artifacts if row.get("id") == receipt["request"]["artifact_id"] and row.get("status") == "indexed"]
        if len(selected) != 1:
            issues.append({"role": "target", "reason": "artifact_binding_changed"})
        else:
            target = _file(source / selected[0]["relative_path"] if source.is_dir() else source)
            targets = [row["path"] for row in receipt["dependencies"] if row.get("role") == "target"]
            if (targets != [str(target)] or receipt["request"]["target"] != str(target)
                    or core.sha256_file(target) != selected[0].get("sha256")):
                issues.append({"role": "target", "reason": "artifact_binding_changed"})
    except (core.CaseError, OSError, KeyError, TypeError, ValueError):
        issues.append({"role": "case", "reason": "case_binding_unreadable_or_invalid"})
    if receipt["state"] not in {"succeeded", "degraded"}:
        issues.append({"role": "run", "reason": "run_not_successful_or_degraded"})
    key = _dependency_key(receipt)
    if key != receipt.get("dependency_key"):
        issues.append({"role": "receipt", "reason": "dependency_key_mismatch"})
    if receipt["host"] != _host_identity():
        issues.append({"role": "host", "reason": "host_or_effective_environment_changed"})
    identity = receipt.get("adapter", "ilspy")
    required = ADAPTERS[identity]["roles"]
    if required - {row.get("role") for row in receipt["dependencies"]}:
        issues.append({"role": "dependencies", "reason": "missing_required_provenance"})
    for row in receipt["dependencies"]:
        try:
            same = _snapshot(row["path"], row["role"], row["recursive"]) == row
        except (core.CaseError, OSError, KeyError):
            same = False
        if not same:
            issues.append({"role": row.get("role", "unknown"), "reason": "changed_or_unreadable"})
    if {row["path"] for row in receipt["outputs"]} != {file.name for file in path.parent.glob("*.bin")}:
        issues.append({"role": "outputs", "reason": "output_membership_changed"})
    for row in receipt["outputs"]:
        try:
            output = _file(path.parent / row["path"])
            same = output.stat().st_size == row["size"] and core.sha256_file(output) == row["sha256"]
        except (core.CaseError, OSError):
            same = False
        if not same:
            issues.append({"role": "output", "reason": "changed_or_unreadable"})
    check_record = None
    if identity != "ilspy":
        if tool is None:
            issues.append({"role": "tool_resolution", "reason": "explicit_native_launcher_not_supplied"})
        else:
            tool = _launcher(tool)
            recorded_tools = [row["path"] for row in receipt["dependencies"] if row.get("role") == "tool_executable"]
            unsafe_java = identity == "ghidra" and any(os.environ.get(key) for key in ("JAVA_TOOL_OPTIONS", "_JAVA_OPTIONS", "JDK_JAVA_OPTIONS", "GHIDRA_EXTERNAL_MODULES"))
            if recorded_tools != [str(tool)]:
                issues.append({"role": "tool_resolution", "reason": "explicit_native_launcher_does_not_match"})
            elif unsafe_java:
                issues.append({"role": "tool_resolution", "reason": "ambient_java_code_options_refused"})
            elif not any(row["role"] in {"tool_executable", "tool_distribution", "runtime_host", "runtime_dependencies", "host"} for row in issues):
                check_dir = core.check_path(path.parent / "checks" / ("C-" + uuid.uuid4().hex))
                check_dir.mkdir(parents=True, exist_ok=False)
                probe = _capture([tool, "-version" if identity == "ghidra" else "--version"], check_dir, "native-version", 30)
                observed = {stream: core.sha256_file(check_dir / probe[stream]) for stream in ("stdout", "stderr")}
                if probe["status"] != "succeeded" or observed != receipt.get("native_version_probe"):
                    issues.append({"role": "tool_resolution", "reason": "native_version_observation_changed_or_failed"})
                check_record = check_dir / "check.json"
                core.write_json(check_record, {"receipt_sha256": core.sha256_file(path), "checked_utc": core.utc_now(),
                                              "probe": probe, "outputs": _output_rows(check_dir)})
    elif host is None:
        issues.append({"role": "host_resolution", "reason": "runtime_resolution_not_checked"})
    else:
        # Never execute an executable selected only by a read receipt. The caller
        # must explicitly supply the known host again, and its recorded bytes match.
        host = _launcher(host)
        recorded_hosts = [row["path"] for row in receipt["dependencies"] if row.get("role") == "runtime_host"]
        if recorded_hosts != [str(host)]:
            issues.append({"role": "host_resolution", "reason": "explicit_host_does_not_match"})
        elif not any(row["role"] in {"runtime_host", "runtime_dependencies", "host"} for row in issues):
            check_dir = core.check_path(path.parent / "checks" / ("C-" + uuid.uuid4().hex))
            check_dir.mkdir(parents=True, exist_ok=False)
            probe = _capture([host, "--info"], check_dir, "host", 30)
            if probe["status"] != "succeeded" or core.sha256_file(check_dir / probe["stdout"]) != receipt.get("host_output_sha256"):
                issues.append({"role": "host_resolution", "reason": "runtime_resolution_changed_or_probe_failed"})
            check_record = check_dir / "check.json"
            core.write_json(check_record, {"receipt_sha256": core.sha256_file(path), "checked_utc": core.utc_now(),
                                          "probe": probe, "outputs": _output_rows(check_dir)})
    # A registered receipt cannot silently be replaced, including its argv/coverage.
    registration_path = path.parent / "registration.json"
    if registration_path.exists():
        registration = core.read_json(registration_path)
        if registration.get("receipt_sha256") != core.sha256_file(path):
            issues.append({"role": "receipt", "reason": "registered_receipt_changed"})
    return {"run_id": receipt["run_id"], "fresh": not issues, "state": receipt["state"], "issues": issues,
            "check_record": str(check_record) if check_record else None,
            "meaning": "Recorded dependency and output freshness only; not semantic correctness or transitive-closure proof."}


def register_run(case, receipt_path):
    """Idempotent completion of evidence registration after a stopped registration."""
    path, receipt = _read_receipt(case, receipt_path)
    lock = core.check_path(path.parent / ".registration.lock")
    try:
        descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as error:
        raise core.CaseError("Registration is locked; verify the writer ended before recovering its lock") from error
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump({"pid": os.getpid(), "created_utc": core.utc_now()}, stream)
            stream.flush()
            os.fsync(stream.fileno())
        return _register_completed(case, path, receipt)
    finally:
        core.check_path(lock, must_exist=True).unlink()


def _register_completed(case, path, receipt):
    path, receipt, plan = registration_plan(case, path)
    registered = []
    for item in plan:
        file, expected, label = item["file"], item["sha256"], item["label"]
        if core.sha256_file(_file(file)) != expected:
            raise core.CaseError("Analysis output changed before evidence registration")
        if item["existing"]:
            row = item["existing"]
        else:
            contract = ADAPTERS[receipt.get("adapter", "ilspy")]
            row = core.add_evidence(case, file, contract["kind"], label, [receipt["request"]["artifact_id"]],
                                    contract["label"], receipt.get("tool_version", "preflight_failed"),
                                    "Raw run evidence; state=" + receipt["state"] + "; semantic completeness unverified")
        registered.append(row["id"])
        core.write_json(path.parent / "registration.json", {"schema_version": 1, "run_id": receipt["run_id"],
                        "receipt_sha256": core.sha256_file(path), "evidence_ids": registered,
                        "complete": len(registered) == len(plan)})
    return {"run_id": receipt["run_id"], "evidence_ids": registered, "complete": True}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="Run known static ILSpy operations; no arbitrary argv or target execution")
    for flag in ("case", "artifact-id", "tool", "tool-root", "host"):
        run.add_argument("--" + flag, required=True)
    run.add_argument("--host-root", action="append", required=True, help="Actual runtime/hostfxr dependency directory; repeat as needed")
    run.add_argument("--operation", choices=sorted(OPERATIONS), required=True)
    selection = run.add_mutually_exclusive_group()
    selection.add_argument("--type", dest="type_name")
    selection.add_argument("--member")
    for singular in ("reference", "dependency", "helper", "config"):
        run.add_argument("--" + singular, action="append", default=[])
    run.add_argument("--settings", help="Known ILSpy settings file, passed using --ilspy-settingsfile")
    run.add_argument("--timeout", type=float, default=120)
    for command in ("check", "register"):
        sub = commands.add_parser(command)
        sub.add_argument("--case", required=True)
        sub.add_argument("--receipt", required=True)
        if command == "check":
            sub.add_argument("--host", required=True, help="Explicit trusted dotnet host for fresh runtime-resolution observation")
    args = parser.parse_args(argv)
    try:
        if args.command == "run":
            result = run_analysis(args.case, args.artifact_id, args.tool, args.operation, args.tool_root,
                                  args.host, args.host_root, args.type_name, args.member, args.reference,
                                  args.dependency, args.helper, args.config, args.settings, args.timeout)
            code = 0 if result["state"] == "succeeded" else 1
        elif args.command == "check":
            result = check_run(args.case, args.receipt, args.host)
            code = 0 if result["fresh"] else 1
        else:
            result = register_run(args.case, args.receipt)
            code = 0
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return code
    except (core.CaseError, OSError, ValueError, TypeError, KeyError) as error:
        print(json.dumps({"error": type(error).__name__, "message": "Analysis request failed; inspect private run evidence if created."}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
