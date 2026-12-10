#!/usr/bin/env python3
"""Generate, build and run an authored token selector over a supplied ILSpy library.

Each generation and invocation uses fresh retained paths. Targets are read as
metadata/IL only; the trusted decompiler library and authored helper are executed.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import re
import shutil
import sys
from xml.sax.saxutils import escape

_SPEC = importlib.util.spec_from_file_location("xa_managed_il_invocation", Path(__file__).with_name("invocation.py"))
invocation = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(invocation)
core = invocation.core
ASSET = Path(__file__).resolve().parents[1] / "assets" / "TokenIl.cs"
SCHEMA = "xa-token-il-generation-v1"


def _file(path):
    path = core.check_path(path, must_exist=True)
    if not path.is_file():
        raise core.CaseError("Expected a regular file")
    return path


def _fresh(path):
    path = core.check_path(path)
    path.mkdir(parents=True, exist_ok=False)
    return path


def _project_text(decompiler, framework):
    return f'''<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <OutputType>Exe</OutputType>
    <TargetFramework>{framework}</TargetFramework>
    <ImplicitUsings>enable</ImplicitUsings>
    <Nullable>enable</Nullable>
    <Deterministic>true</Deterministic>
    <EnableDefaultItems>false</EnableDefaultItems>
  </PropertyGroup>
  <ItemGroup>
    <Compile Include="TokenIl.cs" />
    <Reference Include="ICSharpCode.Decompiler"><HintPath>{escape(str(decompiler))}</HintPath></Reference>
  </ItemGroup>
</Project>
'''


def prepare(destination, decompiler, framework="net10.0"):
    decompiler = _file(decompiler)
    if decompiler.name != "ICSharpCode.Decompiler.dll":
        raise core.CaseError("Select the inspected ILSpy ICSharpCode.Decompiler.dll")
    if not re.fullmatch(r"net(?:[8-9]|[1-9][0-9])\.0", framework):
        raise core.CaseError("Select an installed net8.0 or later whole-version framework")
    destination = core.check_path(destination)
    if destination == decompiler.parent or destination.is_relative_to(decompiler.parent):
        raise core.CaseError("Generation must be outside the tool distribution")
    destination = _fresh(destination)
    (destination / "TokenIl.cs").write_bytes(ASSET.read_bytes())
    (destination / "TokenIL.csproj").write_text(_project_text(decompiler, framework), encoding="utf-8")
    (destination / "NuGet.Config").write_text('<configuration><packageSources><clear /></packageSources></configuration>\n', encoding="utf-8")
    support = _fresh(destination / "generation-support")
    for path in (Path(__file__), Path(invocation.__file__), Path(core.__file__)):
        shutil.copyfile(path, support / path.name)
    record = {"schema": SCHEMA, "created_utc": core.utc_now(), "framework": framework,
              "generator": invocation.file_identity(__file__), "asset": invocation.file_identity(ASSET),
              "decompiler": invocation.file_identity(decompiler),
              "sources": [invocation.file_identity(destination / name) for name in ("TokenIl.cs", "TokenIL.csproj", "NuGet.Config")],
              "generation_support": [invocation.file_identity(path) for path in sorted(support.iterdir())],
              "boundary": "Generated authored project only. ILSpy MIT and component notices apply to the separately supplied library; no binary is bundled."}
    core.write_json(destination / "generation.json", record)
    return destination


def _generation(project):
    project = core.check_path(project, must_exist=True)
    record = core.read_json(_file(project / "generation.json"))
    if record.get("schema") != SCHEMA:
        raise core.CaseError("Unsupported authored generation")
    paths = {row["path"] for row in record["sources"]}
    if paths != {str(project / name) for name in ("TokenIl.cs", "TokenIL.csproj", "NuGet.Config")}:
        raise core.CaseError("Generation source paths do not belong to this authored project")
    for row in [*record["sources"], *record.get("generation_support", []), record["decompiler"]]:
        if invocation.file_identity(row["path"]) != row:
            raise core.CaseError("Authored inputs changed; prepare a new generation")
    if (project / "TokenIL.csproj").read_text(encoding="utf-8") != _project_text(record["decompiler"]["path"], record["framework"]):
        raise core.CaseError("Project differs from the fixed authored build contract")
    return project, record


def build(project, dotnet, dependencies=(), timeout=180):
    project, generation = _generation(project)
    dotnet = _file(dotnet)
    # A failed attempt is retained too. Reattempt only in a fresh generation.
    attempt = _fresh(project / "build-evidence")
    inputs = [project / "generation.json", *(row["path"] for row in generation["sources"]), *(row["path"] for row in generation.get("generation_support", [])), generation["decompiler"]["path"], *dependencies]
    info = invocation.capture_command([dotnet, "--info"], project, attempt, "host-info", timeout, inputs=dependencies)
    if info["status"] != "succeeded":
        return {"state": "failed", "reason": "host_inspection_failed", "receipt": str(attempt / info["receipt"])}
    command = [dotnet, "build", project / "TokenIL.csproj", "--configuration", "Release", "--output", project / "artifacts", "--nologo", "/p:ImportDirectoryBuildProps=false", "/p:ImportDirectoryBuildTargets=false", "/p:ImportDirectoryPackagesProps=false"]
    result = invocation.capture_command(command, project, attempt, "build", timeout, inputs=inputs, outputs=[project / "artifacts"])
    record = {"schema": SCHEMA, "state": result["status"], "invocation": str(attempt / result["receipt"]),
              "generation": invocation.file_identity(project / "generation.json"), "outputs": result["outputs"]}
    core.write_json(project / "build.json", record)
    return record


def run(project, dotnet, target, expected_sha256, destination, tokens=(), inventory=False, dependencies=(), timeout=120):
    project, generation = _generation(project)
    target, dotnet = _file(target), _file(dotnet)
    if not re.fullmatch(r"[a-fA-F0-9]{64}", expected_sha256):
        raise core.CaseError("Expected artifact SHA-256 is required")
    if inventory == bool(tokens) or any(not re.fullmatch(r"0[xX]06[0-9a-fA-F]{6}", token) or int(token[2:], 16) == 0x06000000 for token in tokens) or len({token.lower() for token in tokens}) != len(tokens):
        raise core.CaseError("Select inventory or distinct nonzero MethodDef tokens")
    destination = core.check_path(destination)
    if destination.is_relative_to(target.parent) or destination.is_relative_to(project) or project.is_relative_to(destination) or target.is_relative_to(project):
        raise core.CaseError("Analysis output and target must be separate from authored build and input directories")
    build_record = core.read_json(_file(project / "build.json"))
    if build_record.get("state") != "succeeded" or build_record.get("generation") != invocation.file_identity(project / "generation.json"):
        raise core.CaseError("No successful unchanged captured authored build")
    if build_record.get("outputs") != [invocation.path_identity(project / "artifacts")]:
        raise core.CaseError("Authored executable output changed")
    probe = _file(project / "artifacts" / "TokenIL.dll")
    destination = _fresh(destination)
    selectors = ["--list"] if inventory else list(tokens)
    result = invocation.capture_command([dotnet, probe, target, expected_sha256.lower(), *selectors], destination, destination, "token-il", timeout,
                                        inputs=[target, project / "generation.json", project / "build.json", project / "artifacts", *dependencies])
    terminal_streams = result.get("completed") is True and result.get("stream_eof") == {"stdout": True, "stderr": True}
    state = "succeeded" if result["status"] == "succeeded" and terminal_streams else "degraded" if result["status"] == "failed" and terminal_streams and result["returncode"] == 3 and not result["identity_errors"] else "failed"
    record = {"schema": "xa-token-il-run-v1", "state": state, "operation": "inventory" if inventory else "selected-il", "expected_sha256": expected_sha256.lower(),
              "tokens": list(tokens), "invocation": str(destination / result["receipt"]),
              "coverage": "Exact selected MethodDef bodies and metadata; no-body members are explicit degraded results. No caller/callee closure or semantic completeness is implied.",
              "target_execution": False}
    core.write_json(destination / "result.json", record)
    return record


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prepare_args = commands.add_parser("prepare")
    prepare_args.add_argument("--out", required=True, type=Path)
    prepare_args.add_argument("--decompiler", required=True, type=Path)
    prepare_args.add_argument("--framework", default="net10.0")
    for name in ("build", "run"):
        sub = commands.add_parser(name)
        sub.add_argument("--project", required=True, type=Path)
        sub.add_argument("--dotnet", required=True, type=Path)
        sub.add_argument("--dependency", action="append", type=Path, default=[])
        sub.add_argument("--timeout", type=float, default=180 if name == "build" else 120)
        if name == "run":
            sub.add_argument("--target", required=True, type=Path)
            sub.add_argument("--sha256", required=True)
            sub.add_argument("--out", required=True, type=Path)
            choice = sub.add_mutually_exclusive_group(required=True)
            choice.add_argument("--token", action="append")
            choice.add_argument("--inventory", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            print(json.dumps({"project": str(prepare(args.out, args.decompiler, args.framework))}))
            return 0
        if args.command == "build":
            result = build(args.project, args.dotnet, args.dependency, args.timeout)
        else:
            result = run(args.project, args.dotnet, args.target, args.sha256, args.out, args.token or (), args.inventory, args.dependency, args.timeout)
        print(json.dumps(result))
        return 0 if result["state"] == "succeeded" else 1
    except (OSError, ValueError, TypeError, KeyError, core.CaseError) as error:
        print(json.dumps({"error": type(error).__name__, "message": "Managed IL operation refused; preserve the selected private paths and inspect retained receipts"}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
