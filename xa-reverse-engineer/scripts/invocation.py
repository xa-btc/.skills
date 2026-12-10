#!/usr/bin/env python3
"""Private, streaming invocation receipts for explicitly authorized local tools.

The caller owns authorization and declared dependency/output scope. This helper
never reads the full environment, accepts shell text, or establishes a sandbox.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import time

_SPEC = importlib.util.spec_from_file_location("xa_invocation_core", Path(__file__).with_name("xa_re.py"))
core = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(core)

SCHEMA = "xa-invocation-v1"
ENVIRONMENT_KEYS = (
    "PATH", "DOTNET_ROOT", "DOTNET_ROOT_X64", "DOTNET_ROOT_X86", "DOTNET_ROLL_FORWARD",
    "DOTNET_ROLL_FORWARD_TO_PRERELEASE", "DOTNET_MULTILEVEL_LOOKUP", "DOTNET_ADDITIONAL_DEPS",
    "DOTNET_SHARED_STORE", "DOTNET_STARTUP_HOOKS", "DOTNET_HOST_PATH", "CORECLR_ENABLE_PROFILING",
    "CORECLR_PROFILER", "CORECLR_PROFILER_PATH", "JAVA_HOME", "JAVA_TOOL_OPTIONS", "_JAVA_OPTIONS",
    "JDK_JAVA_OPTIONS", "CLASSPATH", "GHIDRA_EXTERNAL_MODULES", "LD_LIBRARY_PATH", "LD_PRELOAD",
    "DYLD_LIBRARY_PATH", "DYLD_INSERT_LIBRARIES", "NUGET_PACKAGES", "DOTNET_CLI_HOME",
    "DOTNET_NOLOGO", "DOTNET_CLI_TELEMETRY_OPTOUT", "MSBuildSDKsPath", "MSBUILD_EXE_PATH",
)


def file_identity(path):
    snapshot = core.snapshot_path(path, recursive=False)
    if snapshot["kind"] != "file":
        raise core.CaseError("Expected a regular invocation identity file")
    return {**snapshot["entries"][0], "path": snapshot["path"]}


def path_identity(path):
    snapshot = core.snapshot_path(path)
    if snapshot["kind"] == "file":
        return {**snapshot["entries"][0], "path": snapshot["path"]}
    return {key: snapshot[key] for key in ("path", "kind", "entries")}


def environment_identity():
    return {key: os.environ.get(key) for key in ENVIRONMENT_KEYS}


def _write_record(path, record):
    # Windows readers may briefly deny replace sharing. Keep the old incomplete
    # receipt valid and retry only this bounded, owned atomic publication.
    deadline = time.monotonic() + 1
    while True:
        try:
            core.write_json(path, record)
            return
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.01)


def _peak_memory(process):
    """Own-process bytes only; descendants and system-wide memory are excluded."""
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes
            class Counters(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
                    (name, ctypes.c_size_t) for name in ("peak", "working", "peak_paged", "paged", "peak_nonpaged", "nonpaged", "pagefile", "peak_pagefile")]
            counters = Counters()
            counters.cb = ctypes.sizeof(counters)
            api = ctypes.WinDLL("psapi", use_last_error=True).GetProcessMemoryInfo
            api.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
            api.restype = wintypes.BOOL
            if api(wintypes.HANDLE(int(process._handle)), ctypes.byref(counters), counters.cb):
                return {"peak_memory_bytes": counters.peak, "memory_method": "Windows GetProcessMemoryInfo PeakWorkingSetSize; own process"}
        else:
            # VmHWM is the kernel high-water mark while the process exists.
            status = Path(f"/proc/{process.pid}/status").read_text()
            match = re.search(r"^VmHWM:\s+(\d+) kB$", status, re.M)
            if match:
                return {"peak_memory_bytes": int(match.group(1)) * 1024, "memory_method": "Linux sampled VmHWM; own process; short-lived peaks may be missed"}
    except (OSError, AttributeError, ValueError):
        pass
    return {"peak_memory_bytes": None, "memory_method": "unavailable; not estimated"}


def _pipe_read(pipe):
    """Return currently available bytes, None for not ready, or b'' for EOF."""
    if os.name == "nt":
        import ctypes
        import msvcrt
        from ctypes import wintypes
        available = wintypes.DWORD()
        api = ctypes.WinDLL("kernel32", use_last_error=True).PeekNamedPipe
        api.argtypes = [wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD, wintypes.LPVOID, ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
        api.restype = wintypes.BOOL
        if not api(wintypes.HANDLE(msvcrt.get_osfhandle(pipe.fileno())), None, 0, None, ctypes.byref(available), None):
            code = ctypes.get_last_error()
            if code == 109:  # ERROR_BROKEN_PIPE: every inherited writer closed.
                return b""
            raise ctypes.WinError(code)
        if not available.value:
            return None
        return os.read(pipe.fileno(), min(available.value, 65536))
    os.set_blocking(pipe.fileno(), False)
    try:
        return os.read(pipe.fileno(), 65536)
    except BlockingIOError:
        return None


def capture_command(argv, cwd, directory, stem, timeout, *, inputs=(), outputs=()):
    """Capture one command without a shell; preserve a prelaunch incomplete record.

    API v1 returns the receipt dictionary. Streams and receipt use exclusive names
    in directory; cwd is independent. Declared inputs are checked before/after.
    Missing executable and timeout return recorded failures. KeyboardInterrupt and
    other BaseException retain an interrupted receipt and propagate after reaping
    the direct child. Forced process death leaves status running, never completed.
    """
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", stem):
        raise core.CaseError("Invalid invocation stem")
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or timeout <= 0:
        raise core.CaseError("Invocation timeout must be finite and positive")
    command = [str(value) for value in argv]
    if not command or any("\x00" in value for value in command):
        raise core.CaseError("Invocation requires a nonempty argv without NUL")
    cwd = core.check_path(cwd, must_exist=True)
    directory = core.check_path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    directory = core.check_path(directory, must_exist=True)
    if not directory.is_dir() or not cwd.is_dir():
        raise core.CaseError("Invocation cwd and evidence destination must be directories")
    stdout = core.check_path(directory / (stem + ".stdout.bin"))
    stderr = core.check_path(directory / (stem + ".stderr.bin"))
    receipt_path = core.check_path(directory / (stem + ".invocation.json.bin"))
    if any(path.exists() for path in (stdout, stderr, receipt_path)):
        raise core.CaseError("Invocation names already exist; retain this generation and choose fresh output")
    record = {"schema": SCHEMA, "argv": command, "cwd": str(cwd), "started_utc": core.utc_now(),
              "stdout": stdout.name, "stderr": stderr.name, "receipt": receipt_path.name,
              "timeout_seconds": timeout, "returncode": None, "status": "running", "completed": False,
              "environment": environment_identity(), "host": {"system": platform.system(), "release": platform.release(), "machine": platform.machine()},
              "capture_helper": file_identity(Path(__file__)), "core_helper": file_identity(Path(core.__file__)), "python": file_identity(sys.executable),
              "requested_inputs": [str(Path(path).absolute()) for path in inputs],
              "declared_inputs": [], "declared_outputs": [str(Path(path).absolute()) for path in outputs],
              "limitations": ["Caller-selected executable and arguments require existing authorization.", "Declared dependencies are not runtime closure.", "Direct child lifecycle only; descendants may outlive the child.", "A running receipt is incomplete even if raw streams exist.", "Environment is allowlisted; command arguments and selected values can contain private data."]}
    # Reserve before any launch or input checks so even preflight failures have a record.
    with receipt_path.open("x", encoding="utf-8") as stream:
        json.dump(record, stream, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    start = time.perf_counter()
    process = None
    interrupted = None
    with stdout.open("xb") as out, stderr.open("xb") as err:
        try:
            for path in record["requested_inputs"]:
                record["input_being_checked"] = path
                _write_record(receipt_path, record)
                record["declared_inputs"].append(path_identity(path))
            record.pop("input_being_checked", None)
            launcher = command[0] if Path(command[0]).is_absolute() else shutil.which(command[0])
            if not launcher:
                raise FileNotFoundError("Selected executable was not found")
            launcher = core.check_path(launcher, must_exist=True)
            record["executable"] = file_identity(launcher)
            record["effective_argv"] = [str(launcher), *command[1:]]
            _write_record(receipt_path, record)
            process = subprocess.Popen(record["effective_argv"], cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                       stdin=subprocess.DEVNULL, shell=False)
            record["pid"] = process.pid
            _write_record(receipt_path, record)
            deadline = time.monotonic() + timeout
            metrics = _peak_memory(process)
            streams = {"stdout": (process.stdout, out), "stderr": (process.stderr, err)}
            eof = set()
            while True:
                received = False
                for name, (pipe, destination) in streams.items():
                    if name in eof:
                        continue
                    data = _pipe_read(pipe)
                    if data == b"":
                        eof.add(name)
                    elif data is not None:
                        destination.write(data)
                        destination.flush()
                        received = True
                sample = _peak_memory(process)
                if (sample["peak_memory_bytes"] or 0) > (metrics["peak_memory_bytes"] or 0):
                    metrics = sample
                if process.poll() is not None and len(eof) == 2:
                    break
                if time.monotonic() >= deadline:
                    if process.poll() is None:
                        process.kill()
                        process.wait()
                    record["status"] = "timed_out"
                    break
                if not received:
                    time.sleep(0.005)
            record["stream_eof"] = {name: name in eof for name in streams}
            final_metrics = _peak_memory(process)
            if (final_metrics["peak_memory_bytes"] or 0) >= (metrics["peak_memory_bytes"] or 0):
                metrics = final_metrics if final_metrics["peak_memory_bytes"] is not None else metrics
            record.update(metrics)
            record["returncode"] = process.returncode
            if record["status"] == "running":
                record["status"] = "succeeded" if process.returncode == 0 else "failed"
        except (OSError, core.CaseError) as error:
            record.update(status="launch_error" if process is None else "capture_error", error_class=type(error).__name__, error_details=str(error))
        except BaseException as error:
            interrupted = error
            record.update(status="interrupted", error_class=type(error).__name__)
        finally:
            if process is not None and process.poll() is None:
                process.kill()
                process.wait()
            if process is not None:
                record["returncode"] = process.returncode
                # Descendants can inherit pipes, never the evidence file handles.
                # Closing here prevents later writes from changing hashed evidence.
                for pipe in (process.stdout, process.stderr):
                    if pipe is not None:
                        pipe.close()
            out.flush()
            err.flush()
            os.fsync(out.fileno())
            os.fsync(err.fileno())
    record["streams"] = {name: file_identity(path) for name, path in (("stdout", stdout), ("stderr", stderr))}
    record["outputs"] = []
    record["identity_errors"] = []
    for path in record["declared_outputs"]:
        try:
            record["outputs"].append(path_identity(path))
        except (OSError, core.CaseError) as error:
            record["identity_errors"].append({"path": str(path), "phase": "output", "error": type(error).__name__})
    automatic_inputs = [record[key] for key in ("capture_helper", "core_helper", "python", "executable") if key in record]
    for before in record["declared_inputs"] + automatic_inputs:
        try:
            if path_identity(before["path"]) != before:
                record["identity_errors"].append({"path": before["path"], "phase": "input", "error": "changed_during_invocation"})
        except (OSError, core.CaseError) as error:
            record["identity_errors"].append({"path": before["path"], "phase": "input", "error": type(error).__name__})
    if record["identity_errors"] and record["status"] == "succeeded":
        record["status"] = "identity_failed"
    record.update(duration_seconds=round(time.perf_counter() - start, 6), finished_utc=core.utc_now(), completed=interrupted is None)
    _write_record(receipt_path, record)
    if interrupted is not None:
        raise interrupted
    return record


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path, help="Fresh retained invocation directory")
    parser.add_argument("--cwd", required=True, type=Path)
    def purpose(value):
        if not value.strip():
            raise argparse.ArgumentTypeError("Purpose must describe the authorized operation")
        return value
    parser.add_argument("--purpose", required=True, type=purpose, help="Nonblank caller description, not an authorization grant")
    parser.add_argument("--input", action="append", default=[], type=Path)
    parser.add_argument("--output", action="append", default=[], type=Path)
    parser.add_argument("--timeout", type=float, default=120)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    try:
        destination = core.check_path(args.out)
        destination.mkdir(parents=True, exist_ok=False)
        result = capture_command(command, args.cwd, destination, "command", args.timeout, inputs=args.input, outputs=args.output)
        core.write_json(destination / "purpose.json", {"purpose": args.purpose, "meaning": "Caller declaration, not authorization or target execution isolation"})
        print(json.dumps({"status": result["status"], "receipt": str(destination / result["receipt"])}))
        return 0 if result["status"] == "succeeded" else 1
    except (OSError, core.CaseError) as error:
        print(json.dumps({"error": type(error).__name__, "message": "Invocation refused; inspect private destination if created"}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
