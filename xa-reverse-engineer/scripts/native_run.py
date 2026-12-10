#!/usr/bin/env python3
"""Known LLVM and Ghidra static operations with shared evidence receipts.

The caller selects trusted tool distributions. Inputs are imported as data, never
launched. Ghidra uses one bundled Java exporter, not arbitrary supplied scripts.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import zipfile

import analysis_run as runs

core = runs.core
ENGINES = {"llvm-readobj", "llvm-objdump", "ghidra"}
EXPORT_SCRIPT = Path(__file__).resolve().parents[1] / "assets" / "ghidra" / "XANativeExport.java"
JAVA_INJECTION_KEYS = ("JAVA_TOOL_OPTIONS", "_JAVA_OPTIONS", "JDK_JAVA_OPTIONS", "GHIDRA_EXTERNAL_MODULES")
LIMITATIONS = [
    "Static engine output, not target execution or semantic correctness.",
    "Engine-discovered functions/references are not proof of every code path or indirect target.",
    "Dependency trees are explicitly declared scope, not a proven operating-system transitive closure.",
    "Tool programs run with user permissions; path and freshness checks are not a hostile-process sandbox.",
]


def _directory(path):
    value = core.check_path(path, must_exist=True)
    if not value.is_dir():
        raise core.CaseError("Expected an explicit tool/dependency directory")
    return value


def _external_tools(case, paths):
    source = core.check_path(core.load_case(case)["source_root"], must_exist=True)
    for supplied in paths:
        path = core.check_path(supplied, must_exist=True)
        if path == source or (source.is_dir() and (path.is_relative_to(source) or source.is_relative_to(path))):
            raise core.CaseError("Imported source cannot supply an analysis tool or distribution")


def _properties(path):
    result = {}
    for raw in core.check_path(path, must_exist=True).read_text(encoding="utf-8-sig").splitlines():
        if raw.strip() and not raw.lstrip().startswith(("#", "!")) and "=" in raw:
            key, value = raw.split("=", 1)
            if key.strip() in result:
                raise core.CaseError("Duplicate Ghidra application property")
            result[key.strip()] = value.strip()
    return result


def ghidra_command(java, distribution, run, heap_mb=2048):
    """Reviewed direct JVM entry; all mutable Ghidra state stays inside this run."""
    utility = core.check_path(distribution / "Ghidra/Framework/Utility/lib/Utility.jar", must_exist=True)
    if not utility.is_file():
        raise core.CaseError("Ghidra Utility.jar is unavailable")
    vm = ["-Djava.system.class.loader=ghidra.GhidraClassLoader", "-Xshare:off", f"-Xmx{heap_mb}M",
          "-XX:ParallelGCThreads=2", "-XX:CICompilerCount=2", "-Dfile.encoding=UTF8", "-Duser.country=US",
          "-Duser.language=en", "-Duser.variant=", "-Djava.awt.headless=true", "-Dlog4j.skipJansi=true",
          "--enable-native-access=ALL-UNNAMED", "--sun-misc-unsafe-memory-access=allow",
          "-Djavax.xml.accessExternalDTD=", "-Djavax.xml.accessExternalSchema=", "-Djavax.xml.accessExternalStylesheet="]
    for prop in ("application.settingsdir", "application.cachedir", "application.tempdir", "java.io.tmpdir", "user.home"):
        directory = core.check_path(run / "engine-state" / prop)
        directory.mkdir(parents=True, exist_ok=True)
        vm.append("-D" + prop + "=" + str(directory))
    return [java, *vm, "-cp", utility, "ghidra.Ghidra", "ghidra.app.util.headless.AnalyzeHeadless"]


def _llvm(session, tool, engine, operation, start, stop):
    version = session.capture([tool, "--version"], "version", 30)
    help_result = session.capture([tool, "--help"], "help", 30)
    match = re.search(r"\bLLVM version\s+(\S+)", session.text(version))
    if version["status"] != "succeeded" or help_result["status"] != "succeeded" or not match:
        raise core.CaseError("LLVM version/help preflight did not verify")
    session.bind_version_probe(version)
    session.receipt["tool_version"] = match.group(1)
    help_text = session.text(help_result)
    if engine == "llvm-readobj":
        flags = ["--file-header", "--sections", "--symbols", "--relocations"]
        with session.target.open("rb") as stream:
            magic = stream.read(4)
        if magic.startswith(b"MZ"):
            flags.extend(["--coff-imports", "--coff-exports"])
            scope = "headers_sections_symbols_relocations_and_pe_ordinary_and_delay_imports_exports"
        elif magic == b"\x7fELF":
            flags.extend(["--needed-libs", "--dyn-symbols"])
            scope = "headers_sections_symbols_relocations_and_elf_needed_libraries_dynamic_symbols"
        else:
            scope = "headers_sections_symbols_relocations_only"
            session.receipt["limitations"].append("This metadata route does not collect format-specific imports for this container; inspect engine output and use the appropriate engine route.")
    else:
        flags = ["--disassemble", "--reloc", "--print-imm-hex"]
        scope = "executable_sections_disassembly_with_relocations"
        if start is not None:
            flags.extend([f"--start-address={start}", f"--stop-address={stop}"])
            scope = "requested_engine_address_range_disassembly_with_relocations"
        session.receipt["limitations"].append("LLVM disassembly does not recover pseudocode or prove function boundaries, data consumers or semantic equivalence.")
    unavailable = [flag.split("=", 1)[0] for flag in flags if flag.split("=", 1)[0] not in help_text]
    if unavailable:
        raise core.CaseError("Installed LLVM lacks required documented options: " + ", ".join(unavailable))
    attempt = session.capture([tool, *flags, session.target], operation)
    session.receipt["state"] = "succeeded" if attempt["status"] == "succeeded" else "failed"
    session.receipt["coverage"].update(produced=scope, address_kind="engine_reported_addresses_not_file_offsets_or_automatic_rvas", requested_start=start,
                                       requested_stop_exclusive=stop, semantic_complete=False)


def read_ghidra_export(path, expected_sha256, engine_version):
    """Validate the fixed export's structural/identity counters, not its semantics."""
    program = coverage = None
    functions = data_count = completed = failed = warning_functions = diagnostic_functions = 0
    with core.check_path(path, must_exist=True).open("r", encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, 1):
            row = json.loads(line)
            if not isinstance(row, dict) or coverage is not None:
                raise core.CaseError("Invalid or trailing Ghidra export record")
            kind = row.get("record_type")
            if line_number == 1:
                if kind != "program" or row.get("schema_version") != 1 or row.get("executable_sha256", "").lower() != expected_sha256.lower() or row.get("engine_version") != engine_version:
                    raise core.CaseError("Ghidra export input/engine identity differs")
                program = row
                if any(not isinstance(row.get(key), str) or not row[key] for key in ("language_id", "compiler_spec_id", "executable_format", "image_base")) or type(row.get("address_bits")) is not int or row["address_bits"] <= 0 or type(row.get("big_endian")) is not bool:
                    raise core.CaseError("Ghidra program format/architecture metadata is invalid")
            elif kind == "function":
                functions += 1
                warnings = row.get("pseudocode_warnings")
                if not isinstance(warnings, list) or any(not isinstance(item, str) for item in warnings) or not isinstance(row.get("diagnostic"), str):
                    raise core.CaseError("Ghidra function diagnostics are incomplete")
                warning_functions += bool(warnings)
                diagnostic_functions += bool(row["diagnostic"])
                if row.get("decompilation_status") == "completed":
                    if not isinstance(row.get("c"), str):
                        raise core.CaseError("Completed decompilation has no pseudocode")
                    completed += 1
                else:
                    failed += 1
            elif kind == "defined_data":
                data_count += 1
            elif kind == "coverage":
                coverage = row
            else:
                raise core.CaseError("Unknown Ghidra export record")
    if program is None or coverage is None or any(type(coverage.get(key)) is not int or coverage[key] != count for key, count in
            (("function_records", functions), ("decompiled", completed), ("failed_or_external", failed), ("defined_data_records", data_count),
             ("pseudocode_warning_functions", warning_functions), ("diagnostic_functions", diagnostic_functions))):
        raise core.CaseError("Ghidra export is incomplete or its counters differ")
    if coverage.get("functions_selected") != program.get("functions_selected") or coverage.get("functions_discovered") != program.get("functions_discovered"):
        raise core.CaseError("Ghidra program and coverage denominators differ")
    if any(type(row.get(key)) is not int or row[key] < 0 for row in (program, coverage) for key in ("functions_selected", "functions_discovered")) or coverage["functions_selected"] > coverage["functions_discovered"] or functions > coverage["functions_selected"]:
        raise core.CaseError("Invalid Ghidra function denominator")
    if any(type(coverage.get(key)) is not bool for key in ("export_complete", "analysis_timed_out", "selection_ambiguous", "semantic_complete")) or coverage["semantic_complete"] or (coverage["export_complete"] and functions != coverage["functions_selected"]):
        raise core.CaseError("Invalid Ghidra coverage status")
    return program, coverage


def _project_directory(session):
    proposed = session.run / "project"
    if any(part.startswith(".") for part in proposed.parts):
        parent = core.check_path(Path(tempfile.gettempdir()) / "XAReverseEngineer")
        if any(part.startswith(".") for part in parent.parts):
            raise core.CaseError("Ghidra project paths cannot contain dot-prefixed components; the configured temporary root is also incompatible")
        project = session.create_owned_directory(parent / session.receipt["run_id"])
        storage = {"mode": "external_run_owned_staging", "path": str(project),
                   "reason": "Ghidra ProjectLocator rejects dot-prefixed path components; settings/cache/temp remain inside the case.",
                   "preserved": True, "run_id": session.receipt["run_id"], "case_id": session.receipt["case_id"]}
    else:
        project = session.create_owned_directory(proposed)
        storage = {"mode": "case_owned", "path": str(project), "preserved": True,
                   "run_id": session.receipt["run_id"], "case_id": session.receipt["case_id"]}
    core.write_json(project / "xa-owner.json", storage)
    session.receipt["engine_project_storage"] = storage
    core.write_json(session.run / "receipt.json", session.receipt)
    return project


def _archive_project(session, project):
    """Retain complete stable generated project bytes; never delete staging."""
    before = runs.snapshot_dependency(project, "generated_engine_project")
    archive = session.run / "ghidra-project.zip.bin"
    with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED) as bundle:
        for row in before["entries"]:
            if row.get("kind") == "directory":
                bundle.writestr(row["path"].rstrip("/") + "/", b"")
            else:
                bundle.write(core.safe_destination(project, row["path"]), row["path"])
    with zipfile.ZipFile(archive) as bundle:
        expected_names = {row["path"].rstrip("/") + ("/" if row.get("kind") == "directory" else "") for row in before["entries"]}
        if set(bundle.namelist()) != expected_names:
            raise core.CaseError("Generated project archive membership differs")
        for row in before["entries"]:
            if row.get("kind") != "directory":
                with bundle.open(row["path"]) as stream:
                    digest = hashlib.sha256()
                    for block in iter(lambda: stream.read(1024 * 1024), b""):
                        digest.update(block)
                if digest.hexdigest() != row["sha256"] or bundle.getinfo(row["path"]).file_size != row["size"]:
                    raise core.CaseError("Generated project archive byte verification failed")
    if runs.snapshot_dependency(project, "generated_engine_project") != before:
        raise core.CaseError("Generated project changed during archival; original staging retained")
    core.write_json(session.run / "ghidra-project-manifest.json.bin", {"schema_version": 1, "source": before,
                    "archive": archive.name, "archive_sha256": core.sha256_file(archive),
                    "original_staging_preserved": True, "semantic_complete": False})
    session.receipt["engine_project_storage"].update(archive=archive.name, archive_verified=True)


def _ghidra(session, java, distribution, selector, function_timeout, analysis_timeout, heap_mb):
    if any(os.environ.get(key) for key in JAVA_INJECTION_KEYS):
        raise core.CaseError("Ambient Java code-injection options or external Ghidra modules are refused")
    properties = _properties(distribution / "Ghidra/application.properties")
    version = session.capture([java, "-version"], "java-version", 30)
    version_text = session.text(version) + session.text(version, "stderr")
    match = re.search(r'(?:openjdk|java) version "(\d+)([^\"]*)"', version_text)
    minimum = int(properties["application.java.min"])
    maximum = int(properties["application.java.max"]) if properties.get("application.java.max") else None
    if version["status"] != "succeeded" or not match or int(match.group(1)) < minimum or (maximum and int(match.group(1)) > maximum):
        raise core.CaseError("Explicit Java runtime does not meet the Ghidra distribution's declared version contract")
    session.bind_version_probe(version)
    session.receipt["tool_version"] = properties["application.version"]
    session.receipt["java_version"] = match.group(1) + match.group(2)
    session.receipt["ghidra_revision"] = properties.get("application.revision.ghidra", "unreported")
    command = ghidra_command(java, distribution, session.run, heap_mb)
    help_result = session.capture(command, "headless-help", 60)
    help_text = session.text(help_result) + session.text(help_result, "stderr")
    required = ("Headless Analyzer Usage", "-scriptPath", "-preScript", "-postScript", "-analysisTimeoutPerFile", "-max-cpu")
    if help_result["returncode"] not in (0, 1) or any(token not in help_text for token in required):
        raise core.CaseError("Actual Ghidra headless interface did not verify")
    session.receipt["events"].append("headless_no_project_usage_exit_is_expected")
    project = _project_directory(session)
    export = session.run / "native-export.jsonl.bin"
    options = session.run / "native-options.json.bin"
    attempt = session.capture([*command, project, "XAStatic", "-import", session.target,
                               "-loader-loadLibraries", "false", "-loader-linkExistingProjectLibraries", "false", "-loader-libraryLoadDepth", "0",
                               "-scriptPath", EXPORT_SCRIPT.parent, "-preScript", EXPORT_SCRIPT.name, "prepare", options,
                               "-postScript", EXPORT_SCRIPT.name, "export", export, selector, str(function_timeout),
                               "-analysisTimeoutPerFile", str(analysis_timeout), "-max-cpu", "1",
                               "-log", session.run / "ghidra.log.bin", "-scriptlog", session.run / "ghidra-script.log.bin"], "decompile")
    if attempt["status"] != "timed_out":
        _archive_project(session, project)
    else:
        session.receipt["events"].append("timed_out_project_staging_preserved_without_live_copy")
    if attempt["status"] != "succeeded":
        session.receipt["state"] = "failed"
        session.receipt["events"].append("headless_operation_did_not_succeed")
        return
    program, coverage = read_ghidra_export(export, core.sha256_file(session.target), properties["application.version"])
    effective_options = core.read_json(options)
    if effective_options.get("record_type") != "analysis_options" or effective_options.get("schema_version") != 1:
        raise core.CaseError("Ghidra preparation/options receipt is missing")
    session.receipt["coverage"].update(coverage, produced="ghidra_functions_pseudocode_instructions_references_and_defined_data",
                                       language_id=program["language_id"], compiler_spec_id=program["compiler_spec_id"],
                                       executable_format=program["executable_format"], image_base=program["image_base"],
                                       address_bits=program["address_bits"], big_endian=program["big_endian"], selector=selector,
                                       external_libraries=program.get("external_libraries", []), library_body_analysis_requested=False)
    incomplete = not coverage["export_complete"] or coverage["analysis_timed_out"] or coverage["failed_or_external"] > 0 or coverage["pseudocode_warning_functions"] > 0 or coverage["diagnostic_functions"] > 0
    unresolved = not coverage["functions_selected"] or coverage["selection_ambiguous"]
    session.receipt["state"] = "degraded" if incomplete or unresolved else "succeeded"
    if unresolved:
        session.receipt["events"].append("requested_function_selection_unresolved")
    session.receipt["limitations"].append("External PDB analysis is disabled; engine state is private to this run. Computed-flow counts identify instructions, not proven unresolved-target counts.")


def run_native_analysis(case, artifact_id, engine, tool, tool_root, operation, runtime_root=None,
                        selector="all", start=None, stop=None, dependencies=(), timeout=600,
                        function_timeout=30, analysis_timeout=180, heap_mb=2048, register=True):
    if engine not in ENGINES or operation != {"llvm-readobj": "metadata", "llvm-objdump": "disassemble", "ghidra": "decompile"}.get(engine):
        raise core.CaseError("Choose the engine's known static operation")
    if not isinstance(selector, str) or not re.fullmatch(r"all|name:[^\x00-\x1f]+|address:[0-9a-fA-F]{1,16}", selector):
        raise core.CaseError("Function selector must be all, name:<exact qualified name>, or address:<hex entry VA>")
    if engine != "ghidra" and selector != "all":
        raise core.CaseError("Function selection belongs to the Ghidra route")
    if (start is None) != (stop is None) or (start is not None and (engine != "llvm-objdump" or type(start) is not int or type(stop) is not int or not 0 <= start < stop <= 2 ** 64)):
        raise core.CaseError("Disassembly bounds must be an increasing unsigned virtual-address range")
    for value, low, high in ((function_timeout, 1, 600), (analysis_timeout, 1, 3600), (heap_mb, 256, 16384)):
        if type(value) is not int or not low <= value <= high:
            raise core.CaseError("Invalid Ghidra resource bound")
    tool = runs.trusted_launcher(tool)
    distribution = _directory(tool_root)
    case = core.check_path(case, must_exist=True)
    _external_tools(case, [tool, distribution])
    specs = [(tool, "tool_executable", True), (distribution, "tool_distribution", True),
             (Path(__file__), "native_adapter_code", True)]
    if engine == "ghidra":
        if runtime_root is None:
            raise core.CaseError("Ghidra requires the explicit JDK distribution root")
        runtime_root = _directory(runtime_root)
        if not tool.is_relative_to(runtime_root) or not (runtime_root / "bin" / ("javac.exe" if os.name == "nt" else "javac")).is_file():
            raise core.CaseError("Ghidra requires a Java launcher inside the declared JDK")
        _external_tools(case, [runtime_root, EXPORT_SCRIPT])
        specs.extend([(tool, "runtime_host", True), (runtime_root, "runtime_dependencies", True),
                      (EXPORT_SCRIPT, "export_script", True)])
    elif runtime_root is not None:
        raise core.CaseError("LLVM does not use a Java runtime root")
    specs.extend((path, "dependency", True) for path in dependencies)
    request = {"engine": engine, "operation": operation, "selector": selector, "start_address": start, "stop_address_exclusive": stop,
               "function_timeout_seconds": function_timeout if engine == "ghidra" else None,
               "analysis_timeout_seconds": analysis_timeout if engine == "ghidra" else None,
               "heap_mb": heap_mb if engine == "ghidra" else None, "target_execution": False,
               "external_library_loading": "disabled_depth_zero" if engine == "ghidra" else "metadata_only"}
    with runs.StaticRun(case, artifact_id, "ghidra" if engine == "ghidra" else "llvm", request, specs, timeout, LIMITATIONS) as session:
        if engine == "ghidra":
            _ghidra(session, tool, distribution, selector, function_timeout, analysis_timeout, heap_mb)
        else:
            _llvm(session, tool, engine, operation, start, stop)
    return session.result(register)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="Known static operation; no arbitrary command, script, target launch or installation")
    for flag in ("case", "artifact-id", "tool", "tool-root"):
        run.add_argument("--" + flag, required=True)
    run.add_argument("--engine", choices=sorted(ENGINES), required=True)
    run.add_argument("--operation", choices=("metadata", "disassemble", "decompile"), required=True)
    run.add_argument("--runtime-root", help="Explicit JDK root; required only for Ghidra")
    run.add_argument("--function", dest="selector", default="all", help="all, name:<exact qualified name>, or address:<hex entry VA>")
    run.add_argument("--start-address", dest="start", type=lambda value: int(value, 0))
    run.add_argument("--stop-address", dest="stop", type=lambda value: int(value, 0))
    run.add_argument("--dependency", dest="dependencies", action="append", default=[])
    run.add_argument("--timeout", type=float, default=600)
    run.add_argument("--function-timeout", type=int, default=30)
    run.add_argument("--analysis-timeout", type=int, default=180)
    run.add_argument("--heap-mb", type=int, default=2048)
    for name in ("check", "register"):
        command = commands.add_parser(name)
        command.add_argument("--case", required=True)
        command.add_argument("--receipt", required=True)
        if name == "check":
            command.add_argument("--tool", required=True, help="Explicit trusted LLVM or Java launcher; never chosen from the receipt")
    args = parser.parse_args(argv)
    try:
        if args.command == "run":
            options = vars(args).copy()
            options.pop("command")
            result = run_native_analysis(**options)
            code = 0 if result["state"] == "succeeded" else 1
        elif args.command == "check":
            result = runs.check_run(args.case, args.receipt, tool=args.tool)
            code = 0 if result["fresh"] else 1
        else:
            result = runs.register_run(args.case, args.receipt)
            code = 0
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return code
    except (core.CaseError, OSError, ValueError, TypeError, KeyError) as error:
        print(json.dumps({"error": type(error).__name__, "message": "Native analysis failed; inspect private run evidence if created."}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
