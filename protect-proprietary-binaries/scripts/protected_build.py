############################################################################################################################
#
# Protected Build Runner
#
# Executes a fail-closed, profile-driven protection pipeline and audits the exact package produced by it.
#
# The runner keeps commands as argument arrays, suppresses child-process output, requires explicit signing authorization,
# and emits only hashes, counts, stage results, and bounded status claims. Project-specific tools still perform protection.
#
# Core Features:
# - fixed protection-stage ordering with bounded timeouts
# - distinct unprotected/protected artifact and exact ZIP-entry verification
# - private literal and key probes loaded only through an environment-variable path
# - offline AEAD, server-RVA, and client-obfuscation evidence contracts
# - fail-closed package, map-archive, signing, and external-action gates
#
# Important Note: This runner verifies offline evidence; it never publishes and never proves real-host runtime acceptance.
#
# Protected Build Runner v1.01
# Last Updated: 2026-08-04 16:35:47
#
# Release Notes
# v1.01 - Close PowerShell encoded-command abbreviation and cmd /r bypasses; block curl/wget/rsync/ssh/wsl;
#         reject drive-relative and rooted profile paths; reject unknown map-receipt fields; scan raw package
#         bytes for probes (ZIP comments/extra fields); keep original error when evidence write fails;
#         add SYSTEMDRIVE to the child OS environment baseline; reject the private-probe path variable in the
#         child environment allowlist (required/optional); remove the unused run_command extra_env parameter.
# v1.00 - Initial deterministic protected-build and artifact-verification workflow.
#
############################################################################################################################

"""Deterministic, secret-suppressing protected-build orchestration."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import time
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath
from typing import Any, BinaryIO


SCHEMA_VERSION = 1
PROTECTION_MODELS = {"server_rva", "offline_aead", "client_obfuscation"}
BASE_STAGES = ("restore", "compile", "pre_test", "protect", "post_test", "package", "release_verify")
PIPELINE_ORDER = (
    "restore",
    "compile",
    "pre_test",
    "protect",
    "archive_maps",
    "encrypt",
    "post_test",
    "sign",
    "package",
    "authorized_decrypt",
    "tamper_reject",
    "signature_verify",
    "release_verify",
)
MODEL_PROBE_CLASSES = {
    "server_rva": {"raw_pattern"},
    "offline_aead": {"plaintext", "key_material"},
    "client_obfuscation": {"literal"},
}
MODEL_CLAIMS = {
    "server_rva": "server-resolved RVAs; raw patterns absent; no client encryption claim",
    "offline_aead": "offline authenticated encryption verified by project-specific decrypt and tamper tests",
    "client_obfuscation": "client-only obfuscation/deterrence; no durable confidentiality claim",
}
DEFAULT_FORBIDDEN_GLOBS = (
    "*.pdb",
    "*.mdb",
    "*.map",
    "*.cs",
    "*.fs",
    "*.vb",
    "*.c",
    "*.cpp",
    "*.h",
    "*.hpp",
    "*.py",
    "*.pyc",
    "*.ps1",
    "*.psm1",
    "*.bat",
    "*.cmd",
    "*.sln",
    "*.csproj",
    "*.fsproj",
    "*.vbproj",
    "*.vcxproj",
    "*.snk",
    "*.pfx",
    "*.key",
    "*.pem",
    "*protection-profile*.json",
    "*protector-map*",
)
SAFE_ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
HEX_SHA256 = re.compile(r"^[0-9a-f]{64}$")
BASE_ENVIRONMENT_NAMES = {
    "APPDATA",
    "COMSPEC",
    "DOTNET_CLI_HOME",
    "DOTNET_ROOT",
    "HOME",
    "LANG",
    "LC_ALL",
    "LOCALAPPDATA",
    "LOGNAME",
    "NUMBER_OF_PROCESSORS",
    "NUGET_PACKAGES",
    "OS",
    "PATH",
    "PATHEXT",
    "PROCESSOR_ARCHITECTURE",
    "PROGRAMDATA",
    "PROGRAMFILES",
    "PROGRAMFILES(X86)",
    "PROGRAMW6432",
    "SHELL",
    "SYSTEMDRIVE",
    "SYSTEMROOT",
    "TEMP",
    "TMP",
    "TMPDIR",
    "USER",
    "USERPROFILE",
    "WINDIR",
}


class RunnerError(RuntimeError):
    """Expected failure whose message is safe to show without child output."""


@dataclass(frozen=True)
class Probe:
    classification: str
    value: bytes


@dataclass
class RunState:
    profile_id: str
    model: str
    profile_sha256: str
    runner_sha256: str
    status: str = "design only"
    success: bool = False
    failure: str | None = None
    stages: list[dict[str, Any]] = field(default_factory=list)
    verifications: dict[str, Any] = field(default_factory=dict)


def utc_now() -> str:
    """Return a stable second-resolution UTC timestamp."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sha256_file(path: Path) -> str:
    """Hash a file without loading it into memory."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_json_object(path: Path, label: str) -> dict[str, Any]:
    """Load a JSON object while keeping parse failures value-free."""
    try:
        if path.stat().st_size > 2 * 1024 * 1024:
            raise RunnerError(f"{label} exceeds the allowed size")
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except RunnerError:
        raise
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise RunnerError(f"{label} is unreadable or invalid JSON") from exc
    if not isinstance(value, dict):
        raise RunnerError(f"{label} must contain a JSON object")
    return value


def require_object(parent: dict[str, Any], name: str) -> dict[str, Any]:
    value = parent.get(name)
    if not isinstance(value, dict):
        raise RunnerError(f"profile field '{name}' must be an object")
    return value


def require_string(parent: dict[str, Any], name: str, label: str | None = None) -> str:
    value = parent.get(name)
    if not isinstance(value, str) or not value.strip():
        raise RunnerError(f"{label or 'profile'} field '{name}' must be a non-empty string")
    return value


def require_bool(parent: dict[str, Any], name: str, label: str | None = None) -> bool:
    value = parent.get(name)
    if not isinstance(value, bool):
        raise RunnerError(f"{label or 'profile'} field '{name}' must be true or false")
    return value


def require_string_list(parent: dict[str, Any], name: str, label: str | None = None) -> list[str]:
    value = parent.get(name)
    if not isinstance(value, list) or any(not isinstance(item, str) or not item for item in value):
        raise RunnerError(f"{label or 'profile'} field '{name}' must be an array of non-empty strings")
    return value


def reject_unknown_keys(value: dict[str, Any], allowed: set[str], label: str) -> None:
    """Reject undeclared profile fields so secret-bearing ad hoc settings cannot hide in JSON."""
    if set(value) - allowed:
        raise RunnerError(f"{label} contains unsupported fields")


def resolve_inside(root: Path, raw: str, label: str) -> Path:
    """Resolve a project-relative path and reject escapes or absolute paths."""
    candidate = Path(raw)
    # On Windows, drive-relative ("C:foo") and rooted drive-less ("/foo", "\\foo") paths are not
    # is_absolute() yet resolve outside the project root; treat every anchored path as absolute.
    if candidate.is_absolute() or candidate.drive or candidate.root:
        raise RunnerError(f"{label} must be relative to the project root")
    resolved = (root / candidate).resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise RunnerError(f"{label} escapes the project root") from exc
    return resolved


def normalized_zip_name(raw: str, label: str) -> str:
    """Normalize a ZIP member name and reject traversal and platform-specific aliases."""
    if (
        not isinstance(raw, str)
        or not raw
        or "\\" in raw
        or ":" in raw
        or raw.startswith("/")
        or any(ord(character) < 32 for character in raw)
    ):
        raise RunnerError(f"{label} is not a portable relative ZIP path")
    path = PurePosixPath(raw)
    if any(part in {"", ".", ".."} for part in path.parts):
        raise RunnerError(f"{label} contains an unsafe ZIP path segment")
    normalized = path.as_posix()
    if normalized != raw or normalized.endswith("/"):
        raise RunnerError(f"{label} must name a file, not a directory")
    return normalized


def snapshot(path: Path) -> tuple[int, int] | None:
    """Capture enough metadata to reject unchanged stale artifacts."""
    if not path.is_file():
        return None
    info = path.stat()
    return info.st_size, info.st_mtime_ns


def assert_fresh(path: Path, before: tuple[int, int] | None, label: str) -> None:
    current = snapshot(path)
    if current is None:
        raise RunnerError(f"{label} was not produced")
    if before is not None and current == before:
        raise RunnerError(f"{label} is unchanged from the pre-run artifact")


def shell_argument_is_inline_command(argument: str) -> bool:
    """Detect inline-command flags for sh/bash/zsh/pwsh/powershell, including PowerShell prefix abbreviations."""
    if argument in {"-c", "-e", "-ec", "-cwa"}:
        return True
    # PowerShell accepts any unambiguous parameter prefix: -en, -enc, ... -encodedcommand.
    if len(argument) >= 3 and "-encodedcommand".startswith(argument):
        return True
    # Covers -com, -comm, ... -command and -commandwithargs.
    if argument.startswith("-com"):
        return True
    return False


def command_is_forbidden(argv: list[str]) -> bool:
    """Block common publication/upload commands and shell-string escape hatches."""
    executable = Path(argv[0]).name.casefold()
    args = [item.casefold() for item in argv[1:]]
    first = args[0] if args else ""
    if executable in {"cmd", "cmd.exe"} and first in {"/c", "/k", "/r"}:
        return True
    if executable in {"python", "python.exe", "python3", "python3.exe"} and first == "-c":
        return True
    if executable in {"node", "node.exe"} and first in {"-e", "--eval", "-p", "--print"}:
        return True
    if executable in {"perl", "perl.exe", "ruby", "ruby.exe"} and first == "-e":
        return True
    if executable in {"sh", "bash", "zsh", "pwsh", "pwsh.exe", "powershell", "powershell.exe"}:
        if any(shell_argument_is_inline_command(item) for item in args):
            return True
    if executable in {"git", "git.exe"} and first in {"push", "send-email"}:
        return True
    if executable in {"gh", "gh.exe"}:
        return True
    if executable in {"nuget", "nuget.exe"} and first in {"push", "delete"}:
        return True
    if executable in {"dotnet", "dotnet.exe"} and len(args) >= 2 and args[:2] == ["nuget", "push"]:
        return True
    if executable in {"npm", "npm.cmd", "pnpm", "pnpm.cmd"} and first in {"publish", "unpublish"}:
        return True
    if executable in {"yarn", "yarn.cmd"} and "publish" in args:
        return True
    if executable in {"twine", "twine.exe"} and first == "upload":
        return True
    if executable in {"docker", "docker.exe", "podman", "podman.exe"} and first == "push":
        return True
    if executable in {"scp", "scp.exe", "sftp", "sftp.exe", "rclone", "rclone.exe", "aws", "aws.exe", "az", "az.cmd", "gcloud", "gcloud.cmd"}:
        return True
    if executable in {"curl", "curl.exe", "wget", "wget.exe", "rsync", "rsync.exe", "ssh", "ssh.exe", "wsl", "wsl.exe"}:
        return True
    return False


def validate_command(
    name: str,
    command: Any,
    root: Path,
    secret_values: list[str],
    allowed_environment: set[str],
) -> dict[str, Any]:
    """Validate one shell-free command definition without echoing its arguments."""
    if not isinstance(command, dict):
        raise RunnerError(f"command '{name}' must be an object")
    reject_unknown_keys(command, {"argv", "cwd", "timeout_seconds", "required_environment"}, f"command '{name}'")
    argv = command.get("argv")
    if not isinstance(argv, list) or not argv or any(not isinstance(item, str) or not item for item in argv):
        raise RunnerError(f"command '{name}' argv must be a non-empty string array")
    if command_is_forbidden(argv):
        raise RunnerError(f"command '{name}' contains a prohibited shell, publish, upload, or remote-mutation action")
    secret_flags = {
        "--password",
        "--passphrase",
        "--secret",
        "--token",
        "--api-key",
        "--apikey",
        "--private-key",
        "--signing-key",
        "--key-file",
        "--pfx-password",
    }
    for index, argument in enumerate(argv):
        folded_argument = argument.casefold()
        if any(
            argument == value or (len(value) >= 4 and value in argument)
            for value in secret_values
            if value
        ):
            raise RunnerError(f"command '{name}' places a secret environment value in argv")
        if folded_argument in secret_flags and index + 1 < len(argv):
            raise RunnerError(f"command '{name}' places a secret-bearing option in argv; use an environment variable")
        if any(folded_argument.startswith(flag + "=") for flag in secret_flags):
            raise RunnerError(f"command '{name}' places a secret-bearing option in argv; use an environment variable")
    cwd_raw = command.get("cwd", ".")
    if not isinstance(cwd_raw, str) or not cwd_raw:
        raise RunnerError(f"command '{name}' cwd must be a non-empty string")
    cwd = resolve_inside(root, cwd_raw, f"command '{name}' cwd")
    timeout = command.get("timeout_seconds", 900)
    if not isinstance(timeout, int) or isinstance(timeout, bool) or not 1 <= timeout <= 86400:
        raise RunnerError(f"command '{name}' timeout_seconds must be an integer from 1 to 86400")
    required_environment = command.get("required_environment", [])
    if (
        not isinstance(required_environment, list)
        or any(not isinstance(item, str) or not SAFE_ENV_NAME.fullmatch(item) for item in required_environment)
        or len(required_environment) != len(set(required_environment))
        or not set(required_environment).issubset(allowed_environment)
    ):
        raise RunnerError(f"command '{name}' required_environment is invalid or not allowlisted")
    return {
        "argv": argv,
        "cwd": cwd,
        "timeout_seconds": timeout,
        "required_environment": required_environment,
    }


def expand_argv(argv: list[str], tokens: dict[str, str]) -> list[str]:
    """Expand only documented, non-secret path tokens."""
    expanded: list[str] = []
    for argument in argv:
        value = argument
        for token, replacement in tokens.items():
            value = value.replace("{" + token + "}", replacement)
        if re.search(r"\{[A-Za-z_][A-Za-z0-9_]*\}", value):
            raise RunnerError("command argv contains an unknown expansion token")
        expanded.append(value)
    return expanded


def run_command(
    name: str,
    command: dict[str, Any],
    tokens: dict[str, str],
    allowed_environment: set[str],
) -> dict[str, Any]:
    """Run one command with no shell and no child output capture or display."""
    if any(not os.environ.get(variable) for variable in command["required_environment"]):
        raise RunnerError(f"stage '{name}' is missing one or more required environment variables")
    env = {
        variable: value
        for variable in BASE_ENVIRONMENT_NAMES | allowed_environment
        if (value := os.environ.get(variable)) is not None
    }
    started = time.monotonic()
    try:
        completed = subprocess.run(
            expand_argv(command["argv"], tokens),
            cwd=command["cwd"],
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            shell=False,
            timeout=command["timeout_seconds"],
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise RunnerError(f"stage '{name}' exceeded its timeout; child output was suppressed") from exc
    except OSError as exc:
        raise RunnerError(f"stage '{name}' could not start; child details were suppressed") from exc
    duration_ms = round((time.monotonic() - started) * 1000)
    result = {"name": name, "status": "passed" if completed.returncode == 0 else "failed", "exit_code": completed.returncode, "duration_ms": duration_ms}
    if completed.returncode != 0:
        raise RunnerError(f"stage '{name}' failed with exit code {completed.returncode}; child output was suppressed")
    return result


def load_probes(env_name: str, root: Path, required_classes: set[str]) -> tuple[list[Probe], Path]:
    """Load secret probes from an out-of-tree JSON file without exposing its path or values."""
    raw_path = os.environ.get(env_name)
    if not raw_path:
        raise RunnerError("private probe environment variable is not set")
    path = Path(raw_path).expanduser().resolve()
    try:
        path.relative_to(root)
    except ValueError:
        pass
    else:
        raise RunnerError("private probe file must be stored outside the project root")
    data = load_json_object(path, "private probe file")
    if data.get("schema_version") != 1 or not isinstance(data.get("probes"), list):
        raise RunnerError("private probe file has an unsupported schema")
    probes: list[Probe] = []
    seen_classes: set[str] = set()
    seen_values: set[bytes] = set()
    for item in data["probes"]:
        if not isinstance(item, dict):
            raise RunnerError("private probe file contains an invalid probe entry")
        classification = item.get("class")
        encoding = item.get("encoding")
        raw_value = item.get("value")
        if classification not in {"raw_pattern", "plaintext", "key_material", "literal"}:
            raise RunnerError("private probe file contains an unsupported probe class")
        if encoding not in {"utf8", "hex"} or not isinstance(raw_value, str):
            raise RunnerError("private probe file contains an invalid probe encoding")
        try:
            value = raw_value.encode("utf-8") if encoding == "utf8" else bytes.fromhex(raw_value)
        except ValueError as exc:
            raise RunnerError("private probe file contains invalid encoded bytes") from exc
        minimum = 16 if classification == "key_material" else 4
        if not minimum <= len(value) <= 4096:
            raise RunnerError("private probe length is outside the allowed range")
        if value in seen_values:
            raise RunnerError("private probe file contains duplicate byte values")
        seen_values.add(value)
        seen_classes.add(classification)
        probes.append(Probe(classification, value))
    if not probes or not required_classes.issubset(seen_classes):
        raise RunnerError("private probe file is missing a class required by the protection model")
    return probes, path


def scan_stream(stream: BinaryIO, probes: list[Probe]) -> set[int]:
    """Return indexes of probes found in a stream, including across chunk boundaries."""
    if not probes:
        return set()
    found: set[int] = set()
    overlap_size = max(len(probe.value) for probe in probes) - 1
    overlap = b""
    while True:
        chunk = stream.read(1024 * 1024)
        if not chunk:
            break
        sample = overlap + chunk
        for index, probe in enumerate(probes):
            if index not in found and probe.value in sample:
                found.add(index)
        if len(found) == len(probes):
            break
        overlap = sample[-overlap_size:] if overlap_size else b""
    return found


def validate_map_receipt(path: Path, profile_id: str) -> dict[str, Any]:
    """Validate a fresh, secret-free receipt produced by the project map-archive stage."""
    receipt = load_json_object(path, "map archive receipt")
    reject_unknown_keys(
        receipt,
        {"schema_version", "profile_id", "created_utc", "archive_reference", "archived_map_count", "map_sha256"},
        "map archive receipt",
    )
    if receipt.get("schema_version") != 1 or receipt.get("profile_id") != profile_id:
        raise RunnerError("map archive receipt does not match the active profile")
    count = receipt.get("archived_map_count")
    hashes = receipt.get("map_sha256")
    reference = receipt.get("archive_reference")
    created = receipt.get("created_utc")
    if not isinstance(count, int) or isinstance(count, bool) or count < 1:
        raise RunnerError("map archive receipt has no archived maps")
    if not isinstance(hashes, list) or len(hashes) != count or any(not isinstance(item, str) or not HEX_SHA256.fullmatch(item) for item in hashes):
        raise RunnerError("map archive receipt contains invalid map hashes")
    if not isinstance(reference, str) or not reference.strip() or not isinstance(created, str) or not created.strip():
        raise RunnerError("map archive receipt is missing its non-secret archive reference or timestamp")
    try:
        parsed_created = datetime.fromisoformat(created.replace("Z", "+00:00"))
    except ValueError as exc:
        raise RunnerError("map archive receipt contains an invalid timestamp") from exc
    if parsed_created.tzinfo is None:
        raise RunnerError("map archive receipt timestamp must include a UTC offset")
    return {"archived_map_count": count, "receipt_sha256": sha256_file(path)}


def zip_member_is_symlink(info: zipfile.ZipInfo) -> bool:
    mode = (info.external_attr >> 16) & 0o170000
    return mode == stat.S_IFLNK


def verify_package(
    package_path: Path,
    package_entry: str,
    allowed_entries: set[str],
    notice_entries: set[str],
    forbidden_globs: tuple[str, ...],
    protected_sha256: str,
    unprotected_sha256: str,
    probes: list[Probe],
    private_hashes: set[str],
    private_names: set[str],
    limits: dict[str, int],
) -> dict[str, Any]:
    """Verify the exact ZIP inventory, protected member bytes, probes, and private-input exclusions."""
    try:
        archive = zipfile.ZipFile(package_path, "r")
    except (OSError, zipfile.BadZipFile) as exc:
        raise RunnerError("release package is not a readable ZIP archive") from exc
    with archive:
        infos = [info for info in archive.infolist() if not info.is_dir()]
        if len(infos) > limits["max_entries"]:
            raise RunnerError("release package exceeds the configured entry limit")
        names: list[str] = []
        folded: set[str] = set()
        total_size = 0
        for info in infos:
            name = normalized_zip_name(info.filename, "release package entry")
            key = name.casefold()
            if key in folded:
                raise RunnerError("release package contains duplicate or case-colliding entries")
            folded.add(key)
            names.append(name)
            if info.flag_bits & 0x1 or zip_member_is_symlink(info):
                raise RunnerError("release package contains an encrypted ZIP member or symbolic link")
            if info.file_size > limits["max_entry_uncompressed_bytes"]:
                raise RunnerError("release package entry exceeds the configured size limit")
            total_size += info.file_size
            if total_size > limits["max_total_uncompressed_bytes"]:
                raise RunnerError("release package exceeds the configured total-size limit")
        if set(names) != allowed_entries:
            raise RunnerError("release package inventory does not exactly match allowed_entries")
        if not notice_entries.issubset(set(names)):
            raise RunnerError("release package is missing a required license or notice entry")
        for name in names:
            lowered = name.casefold()
            if any(fnmatchcase(lowered, pattern.casefold()) for pattern in forbidden_globs):
                raise RunnerError("release package contains a forbidden source, symbol, map, key, or private-input path")
            if PurePosixPath(name).name.casefold() in private_names:
                raise RunnerError("release package contains a private-input filename")

        entry_hashes: dict[str, str] = {}
        found_probes: set[int] = set()
        try:
            for info, name in zip(infos, names, strict=True):
                digest = hashlib.sha256()
                with archive.open(info, "r") as member:
                    overlap_size = max((len(probe.value) for probe in probes), default=1) - 1
                    overlap = b""
                    while True:
                        chunk = member.read(1024 * 1024)
                        if not chunk:
                            break
                        digest.update(chunk)
                        sample = overlap + chunk
                        for index, probe in enumerate(probes):
                            if index not in found_probes and probe.value in sample:
                                found_probes.add(index)
                        overlap = sample[-overlap_size:] if overlap_size else b""
                entry_hash = digest.hexdigest()
                entry_hashes[name] = entry_hash
                if entry_hash == unprotected_sha256:
                    raise RunnerError("release package contains an unprotected artifact duplicate")
                if entry_hash in private_hashes:
                    raise RunnerError("release package contains an exact private-input duplicate")
        except RunnerError:
            raise
        except (OSError, RuntimeError, zipfile.BadZipFile) as exc:
            raise RunnerError("release package member data failed integrity validation") from exc
        if entry_hashes.get(package_entry) != protected_sha256:
            raise RunnerError("configured ZIP entry does not exactly match the protected artifact")
        # Also scan the raw archive bytes so probes cannot hide in ZIP comments,
        # extra fields, or prepended/appended data that member decompression never touches.
        with package_path.open("rb") as raw_stream:
            found_probes |= scan_stream(raw_stream, probes)
        if found_probes:
            raise RunnerError("release package contains one or more private probes; values suppressed")
        return {
            "entry_count": len(names),
            "total_uncompressed_bytes": total_size,
            "protected_entry_sha256": protected_sha256,
            "private_probe_matches": 0,
            "exact_inventory": True,
        }


def validate_profile(profile_path: Path, authorize_signing: bool, execution_requested: bool = True) -> dict[str, Any]:
    """Validate the complete non-secret profile and return resolved runtime configuration."""
    profile = load_json_object(profile_path, "protection profile")
    serialized_profile = json.dumps(profile, ensure_ascii=True)
    if re.search(r"(?i)replace-with|fill before release|YYYY-MM-DD", serialized_profile):
        raise RunnerError("protection profile still contains template placeholders")
    reject_unknown_keys(
        profile,
        {
            "schema_version",
            "profile_id",
            "protection_model",
            "project_root",
            "environment",
            "artifacts",
            "package",
            "private_probes",
            "license_review",
            "commands",
            "map_archive",
            "signing",
            "private_inputs",
        },
        "protection profile",
    )
    if profile.get("schema_version") != SCHEMA_VERSION:
        raise RunnerError("protection profile has an unsupported schema_version")
    profile_id = require_string(profile, "profile_id")
    model = require_string(profile, "protection_model")
    if model not in PROTECTION_MODELS:
        raise RunnerError("protection_model is unsupported")
    root_raw = require_string(profile, "project_root")
    if Path(root_raw).is_absolute():
        raise RunnerError("project_root must be relative to the profile location")
    root = (profile_path.parent / root_raw).resolve()
    if not root.is_dir():
        raise RunnerError("project_root does not exist")
    try:
        profile_path.resolve().relative_to(root)
    except ValueError as exc:
        raise RunnerError("protection profile must be stored inside project_root") from exc

    environment = require_object(profile, "environment")
    reject_unknown_keys(environment, {"required", "optional", "secret"}, "environment")
    required_env = require_string_list(environment, "required", "environment")
    optional_env = require_string_list(environment, "optional", "environment")
    secret_env = require_string_list(environment, "secret", "environment")
    allowed_env = set(required_env) | set(optional_env)
    if (
        len(set(required_env)) != len(required_env)
        or len(set(optional_env)) != len(optional_env)
        or len(set(secret_env)) != len(secret_env)
        or set(required_env) & set(optional_env)
    ):
        raise RunnerError("environment lists contain duplicates")
    if any(not SAFE_ENV_NAME.fullmatch(name) for name in required_env + optional_env + secret_env):
        raise RunnerError("environment contains an invalid variable name")
    if not set(secret_env).issubset(allowed_env):
        raise RunnerError("environment.secret must be a subset of required plus optional")
    secret_values = [os.environ.get(name, "") for name in secret_env]
    missing_env = [name for name in required_env if not os.environ.get(name)]
    if execution_requested and missing_env:
        raise RunnerError("one or more required environment variables are unset")

    artifacts = require_object(profile, "artifacts")
    reject_unknown_keys(artifacts, {"unprotected", "protected", "package", "evidence"}, "artifacts")
    unprotected = resolve_inside(root, require_string(artifacts, "unprotected", "artifacts"), "artifacts.unprotected")
    protected = resolve_inside(root, require_string(artifacts, "protected", "artifacts"), "artifacts.protected")
    package = resolve_inside(root, require_string(artifacts, "package", "artifacts"), "artifacts.package")
    evidence = resolve_inside(root, require_string(artifacts, "evidence", "artifacts"), "artifacts.evidence")
    if len({unprotected, protected, package, evidence}) != 4:
        raise RunnerError("unprotected, protected, package, and evidence paths must be distinct")

    package_policy = require_object(profile, "package")
    reject_unknown_keys(
        package_policy,
        {
            "protected_entry",
            "allowed_entries",
            "required_notice_entries",
            "forbidden_globs",
            "max_entries",
            "max_entry_uncompressed_bytes",
            "max_total_uncompressed_bytes",
        },
        "package",
    )
    package_entry = normalized_zip_name(require_string(package_policy, "protected_entry", "package"), "package.protected_entry")
    allowed_list = require_string_list(package_policy, "allowed_entries", "package")
    allowed_entries = {normalized_zip_name(item, "package.allowed_entries item") for item in allowed_list}
    if len(allowed_entries) != len(allowed_list) or package_entry not in allowed_entries:
        raise RunnerError("package.allowed_entries contains duplicates or omits protected_entry")
    notice_list = require_string_list(package_policy, "required_notice_entries", "package")
    notice_entries = {normalized_zip_name(item, "package.required_notice_entries item") for item in notice_list}
    if not notice_entries or not notice_entries.issubset(allowed_entries):
        raise RunnerError("package.required_notice_entries must be non-empty and included in allowed_entries")
    custom_forbidden = package_policy.get("forbidden_globs", [])
    if not isinstance(custom_forbidden, list) or any(not isinstance(item, str) or not item for item in custom_forbidden):
        raise RunnerError("package.forbidden_globs must be an array of non-empty strings")
    limits: dict[str, int] = {}
    for key, default, maximum in (
        ("max_entries", 2048, 100000),
        ("max_entry_uncompressed_bytes", 536870912, 8589934592),
        ("max_total_uncompressed_bytes", 2147483648, 17179869184),
    ):
        value = package_policy.get(key, default)
        if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= maximum:
            raise RunnerError(f"package.{key} is outside the allowed range")
        limits[key] = value

    probes_cfg = require_object(profile, "private_probes")
    reject_unknown_keys(probes_cfg, {"path_environment_variable"}, "private_probes")
    probe_env = require_string(probes_cfg, "path_environment_variable", "private_probes")
    if not SAFE_ENV_NAME.fullmatch(probe_env):
        raise RunnerError("private probe environment-variable name is invalid")
    if probe_env in secret_env:
        raise RunnerError("private probe path variable must not be classified as a secret value")
    if probe_env in allowed_env:
        raise RunnerError("private probe path variable must not be listed in the child environment allowlist")

    license_review = require_object(profile, "license_review")
    reject_unknown_keys(license_review, {"status", "evidence"}, "license_review")
    if license_review.get("status") != "passed":
        raise RunnerError("license_review.status must be 'passed' before execution")
    license_evidence = resolve_inside(root, require_string(license_review, "evidence", "license_review"), "license_review.evidence")
    if not license_evidence.is_file():
        raise RunnerError("license review evidence file does not exist")

    commands_raw = require_object(profile, "commands")
    commands: dict[str, dict[str, Any]] = {}
    unknown = set(commands_raw) - set(PIPELINE_ORDER)
    if unknown:
        raise RunnerError("commands contains unsupported stage names")
    for name, command in commands_raw.items():
        commands[name] = validate_command(name, command, root, secret_values, allowed_env)
    missing_base = [name for name in BASE_STAGES if name not in commands]
    if missing_base:
        raise RunnerError("profile is missing one or more required build stages")

    map_cfg = require_object(profile, "map_archive")
    reject_unknown_keys(map_cfg, {"required", "receipt"}, "map_archive")
    map_required = require_bool(map_cfg, "required", "map_archive")
    map_receipt: Path | None = None
    if map_required:
        if "archive_maps" not in commands:
            raise RunnerError("required map archival has no archive_maps stage")
        map_receipt = resolve_inside(root, require_string(map_cfg, "receipt", "map_archive"), "map_archive.receipt")
    elif "archive_maps" in commands or map_cfg.get("receipt"):
        raise RunnerError("optional map archival must omit both archive_maps and receipt")

    signing = require_object(profile, "signing")
    reject_unknown_keys(signing, {"required"}, "signing")
    signing_required = require_bool(signing, "required", "signing")
    has_sign = "sign" in commands
    has_signature_verify = "signature_verify" in commands
    if signing_required and (not has_sign or not has_signature_verify):
        raise RunnerError("required signing is missing sign or signature_verify")
    if has_sign != has_signature_verify:
        raise RunnerError("sign and signature_verify must be configured together")
    if execution_requested and signing_required and not authorize_signing:
        raise RunnerError("signing is required but this run lacks explicit --authorize-signing")
    if execution_requested and authorize_signing and not has_sign:
        raise RunnerError("--authorize-signing was supplied but no signing stages are configured")

    if model == "offline_aead":
        for stage in ("encrypt", "authorized_decrypt", "tamper_reject"):
            if stage not in commands:
                raise RunnerError("offline_aead requires encrypt, authorized_decrypt, and tamper_reject stages")
    elif any(stage in commands for stage in ("encrypt", "authorized_decrypt")):
        raise RunnerError("non-AEAD models cannot configure encryption or authorized-decrypt stages")

    private_inputs_raw = require_string_list(profile, "private_inputs")
    private_inputs = [resolve_inside(root, item, "private_inputs item") for item in private_inputs_raw]
    if any(not path.is_file() for path in private_inputs):
        raise RunnerError("one or more declared private_inputs do not exist")
    private_inputs.extend([profile_path.resolve(), license_evidence])

    tokens = {
        "project_root": str(root),
        "profile": str(profile_path.resolve()),
        "skill_root": str(Path(__file__).resolve().parent.parent),
        "unprotected": str(unprotected),
        "protected": str(protected),
        "package": str(package),
        "evidence": str(evidence),
    }
    return {
        "raw": profile,
        "root": root,
        "profile_id": profile_id,
        "model": model,
        "commands": commands,
        "tokens": tokens,
        "unprotected": unprotected,
        "protected": protected,
        "package": package,
        "evidence": evidence,
        "package_entry": package_entry,
        "allowed_entries": allowed_entries,
        "notice_entries": notice_entries,
        "forbidden_globs": DEFAULT_FORBIDDEN_GLOBS + tuple(custom_forbidden),
        "limits": limits,
        "probe_env": probe_env,
        "required_probe_classes": MODEL_PROBE_CLASSES[model],
        "private_inputs": private_inputs,
        "map_required": map_required,
        "map_receipt": map_receipt,
        "signing_configured": has_sign,
        "signing_authorized": authorize_signing,
        "allowed_environment": allowed_env,
    }


def evidence_document(state: RunState) -> dict[str, Any]:
    """Create the bounded, secret-free evidence payload."""
    return {
        "schema_version": 1,
        "generated_utc": utc_now(),
        "profile_id": state.profile_id,
        "profile_sha256": state.profile_sha256,
        "runner_sha256": state.runner_sha256,
        "protection_model": state.model,
        "protection_claim": MODEL_CLAIMS[state.model],
        "status": state.status,
        "success": state.success,
        "failure": state.failure,
        "stages": state.stages,
        "verifications": state.verifications,
        "runtime_acceptance": "pending",
        "release_artifact_confirmed": False,
    }


def write_evidence(path: Path, state: RunState) -> None:
    """Atomically write evidence inside the project without child logs or secrets."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(evidence_document(state), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def execute(profile_path: Path, authorize_signing: bool, validate_only: bool) -> int:
    """Validate or execute the protected build and emit precise offline status."""
    config = validate_profile(profile_path, authorize_signing, execution_requested=not validate_only)
    profile_hash = sha256_file(profile_path)
    runner_hash = sha256_file(Path(__file__).resolve())
    state = RunState(config["profile_id"], config["model"], profile_hash, runner_hash)
    if validate_only:
        print("PROTECTED_BUILD_STATUS=design only")
        print("PROFILE_VALIDATION=PASS")
        return 0

    probes, probe_path = load_probes(config["probe_env"], config["root"], config["required_probe_classes"])
    private_inputs = list(config["private_inputs"]) + [probe_path]
    before = {
        "unprotected": snapshot(config["unprotected"]),
        "protected": snapshot(config["protected"]),
        "package": snapshot(config["package"]),
        "map_receipt": snapshot(config["map_receipt"]) if config["map_receipt"] else None,
    }
    try:
        for stage_name in PIPELINE_ORDER:
            command = config["commands"].get(stage_name)
            if command is None:
                continue
            if stage_name in {"sign", "signature_verify"} and not config["signing_authorized"]:
                state.stages.append({"name": stage_name, "status": "skipped_not_authorized"})
                continue
            try:
                result = run_command(stage_name, command, config["tokens"], config["allowed_environment"])
            except RunnerError:
                state.stages.append({"name": stage_name, "status": "failed", "exit_code": None})
                raise
            state.stages.append(result)
            if stage_name == "protect":
                state.status = "source integrated"
            if stage_name == "archive_maps":
                assert_fresh(config["map_receipt"], before["map_receipt"], "map archive receipt")
                state.verifications["map_archive"] = validate_map_receipt(config["map_receipt"], config["profile_id"])
            if stage_name == "package":
                assert_fresh(config["unprotected"], before["unprotected"], "unprotected artifact")
                assert_fresh(config["protected"], before["protected"], "protected artifact")
                assert_fresh(config["package"], before["package"], "release package")
                unprotected_hash = sha256_file(config["unprotected"])
                protected_hash = sha256_file(config["protected"])
                if unprotected_hash == protected_hash:
                    raise RunnerError("protected artifact is byte-identical to the unprotected artifact")
                with config["protected"].open("rb") as protected_stream:
                    if scan_stream(protected_stream, probes):
                        raise RunnerError("protected artifact contains one or more private probes; values suppressed")
                private_hashes = {sha256_file(path) for path in private_inputs}
                private_names = {path.name.casefold() for path in private_inputs}
                package_result = verify_package(
                    config["package"],
                    config["package_entry"],
                    config["allowed_entries"],
                    config["notice_entries"],
                    config["forbidden_globs"],
                    protected_hash,
                    unprotected_hash,
                    probes,
                    private_hashes,
                    private_names,
                    config["limits"],
                )
                state.verifications.update(
                    {
                        "artifact_separation": True,
                        "unprotected_sha256": unprotected_hash,
                        "protected_sha256": protected_hash,
                        "package_sha256": sha256_file(config["package"]),
                        "probe_count": len(probes),
                        "protected_probe_matches": 0,
                        "package": package_result,
                    }
                )
        if "package" not in state.verifications:
            raise RunnerError("built-in package verification did not run")
        if config["map_required"] and "map_archive" not in state.verifications:
            raise RunnerError("required map archival was not verified")
        passed_names = {item["name"] for item in state.stages if item.get("status") == "passed"}
        if config["model"] == "offline_aead" and not {"authorized_decrypt", "tamper_reject"}.issubset(passed_names):
            raise RunnerError("offline AEAD decryption or corruption-rejection verification did not pass")
        if config["signing_configured"] and config["signing_authorized"] and "signature_verify" not in passed_names:
            raise RunnerError("authorized signing did not receive post-package signature verification")
        state.status = "protected build verified offline"
        state.success = True
        write_evidence(config["evidence"], state)
        print("PROTECTED_BUILD_STATUS=protected build verified offline")
        print("RUNTIME_ACCEPTANCE=pending")
        print("RELEASE_ARTIFACT_CONFIRMED=false")
        return 0
    except RunnerError as exc:
        state.failure = str(exc)
        try:
            write_evidence(config["evidence"], state)
        except OSError:
            pass  # never let an evidence-write failure mask the original fail-closed error
        raise
    except Exception:
        state.failure = "unexpected internal error; sensitive details suppressed"
        try:
            write_evidence(config["evidence"], state)
        except OSError:
            pass  # never let an evidence-write failure mask the original fail-closed error
        raise


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Execute and verify a profile-driven protected build without publishing it.")
    parser.add_argument("--profile", required=True, type=Path, help="Path to a non-secret protection profile JSON file.")
    parser.add_argument("--validate-only", action="store_true", help="Validate the profile without running commands or loading private probes.")
    parser.add_argument("--authorize-signing", action="store_true", help="Explicitly authorize only the configured local signing stage for this run.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return execute(args.profile.expanduser().resolve(), args.authorize_signing, args.validate_only)
    except RunnerError as exc:
        print(f"PROTECTED_BUILD_STATUS=FAILED: {exc}", file=sys.stderr)
        return 1
    except Exception:
        print("PROTECTED_BUILD_STATUS=FAILED: unexpected internal error; sensitive details suppressed", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
