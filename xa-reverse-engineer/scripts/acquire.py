#!/usr/bin/env python3
"""Acquire a supplied HTTPS artifact into a new local intake; never execute it."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys
import urllib.parse
import urllib.request
import uuid
import zipfile

from xa_re import CaseError, check_path, sha256_file, write_json

DEFAULT_ROOT = r".\.Reviews"


def checked_url(value):
    parts = urllib.parse.urlsplit(value)
    if parts.scheme.lower() != "https" or not parts.hostname or parts.username is not None or parts.password is not None:
        raise CaseError("Use an HTTPS URL without embedded credentials")
    return value


class HttpsRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        checked_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def archive_path(name):
    normalized = name.replace("\\", "/")
    parts = PurePosixPath(normalized).parts
    reserved = re.compile(r"^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)", re.I)
    if not parts or normalized.startswith("/") or any(p in ("..", ".") or not p or p.endswith((".", " ")) or reserved.match(p) or any(ord(c) < 32 or c in ':<>"|?*' for c in p) for p in parts):
        raise CaseError("Archive contains an unsafe or platform-ambiguous path")
    return Path(*parts)


def extract_zip(archive, destination, max_files=20000, max_expanded_bytes=1073741824):
    archive = check_path(archive, must_exist=True)
    destination = check_path(destination)
    if destination.exists():
        raise CaseError("Extraction destination already exists")
    planned, seen, declared = [], set(), 0
    with zipfile.ZipFile(archive) as source:
        members = source.infolist()
        if len(members) > max_files:
            raise CaseError("Archive entry count exceeds the explicit limit")
        for member in members:
            rel = archive_path(member.filename)
            key = rel.as_posix().casefold()
            if key in seen:
                raise CaseError("Archive has duplicate or case-colliding paths")
            seen.add(key)
            mode = member.external_attr >> 16
            if stat.S_ISLNK(mode) or (stat.S_IFMT(mode) not in (0, stat.S_IFREG, stat.S_IFDIR)):
                raise CaseError("Archive contains a link or special file")
            if member.flag_bits & 1:
                raise CaseError("Encrypted ZIP requires a separately scoped extraction method")
            declared += member.file_size
            if declared > max_expanded_bytes:
                raise CaseError("Archive expanded size exceeds the explicit limit")
            planned.append((member, rel))
        # Prevent file/directory collisions before creating any extracted file.
        file_paths = {p.as_posix().casefold() for m, p in planned if not m.is_dir()}
        for _, rel in planned:
            if any(parent.as_posix().casefold() in file_paths for parent in rel.parents if parent != Path('.')):
                raise CaseError("Archive has a file/directory path collision")
        destination.mkdir(parents=True, exist_ok=False)
        actual, files = 0, []
        for member, rel in planned:
            target = check_path(destination / rel)
            if member.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            check_path(target.parent, must_exist=True)
            with source.open(member) as incoming, target.open("xb") as outgoing:
                size = 0
                while block := incoming.read(1024 * 1024):
                    size += len(block)
                    actual += len(block)
                    if size > member.file_size or actual > max_expanded_bytes:
                        raise CaseError("Archive exceeded declared or allowed size while extracting")
                    outgoing.write(block)
            if size != member.file_size:
                raise CaseError("Archive extracted size differs from its metadata")
            files.append({"relative_path": rel.as_posix(), "size": size, "sha256": sha256_file(target)})
    return files


def acquire(url, root=DEFAULT_ROOT, name="intake", expected_sha256=None, max_bytes=268435456, unzip=False, max_expanded_bytes=1073741824, max_files=20000, opener=None):
    checked_url(url)
    if expected_sha256 and not re.fullmatch(r"[0-9a-fA-F]{64}", expected_sha256):
        raise CaseError("Expected SHA-256 must contain exactly 64 hex characters")
    if min(max_bytes, max_expanded_bytes, max_files) < 1:
        raise CaseError("Acquisition limits must be positive")
    root = check_path(root)
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", name).strip("-_")[:60] or "intake"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    intake = root / (stamp + "-intake-" + slug + "-" + uuid.uuid4().hex[:8])
    intake.mkdir(parents=True, exist_ok=False)
    source_dir = intake / "source"
    source_dir.mkdir()
    record = {"schema_version": 1, "requested_url": url, "observed_utc": datetime.now(timezone.utc).isoformat(), "status": "pending", "limits": {"download_bytes": max_bytes, "expanded_bytes": max_expanded_bytes, "entries": max_files}}
    write_json(intake / "acquisition.json", record)
    try:
        engine = opener or urllib.request.build_opener(HttpsRedirect())
        request = urllib.request.Request(url, headers={"User-Agent": "XA-Reverse-Engineer/1", "Accept-Encoding": "identity"})
        partial = source_dir / "artifact.partial"
        digest, size = hashlib.sha256(), 0
        with engine.open(request, timeout=30) as incoming, partial.open("xb") as outgoing:
            record["final_url"] = checked_url(incoming.geturl())
            length = incoming.headers.get("Content-Length")
            declared_length = None
            if length is not None:
                if not re.fullmatch(r"[0-9]+", length.strip()):
                    raise CaseError("Download Content-Length is invalid")
                declared_length = int(length)
                record["declared_size"] = declared_length
            if declared_length is not None and declared_length > max_bytes:
                raise CaseError("Download Content-Length exceeds the explicit limit")
            while block := incoming.read(1024 * 1024):
                size += len(block)
                if size > max_bytes:
                    raise CaseError("Download exceeds the explicit size limit")
                digest.update(block)
                outgoing.write(block)
            outgoing.flush()
            os.fsync(outgoing.fileno())
        record.update({"sha256": digest.hexdigest(), "size": size})
        if declared_length is not None and size != declared_length:
            raise CaseError("Download ended with a size different from Content-Length")
        if expected_sha256 and digest.hexdigest() != expected_sha256.lower():
            raise CaseError("Downloaded bytes do not match expected SHA-256")
        suffix = Path(urllib.parse.urlsplit(record["final_url"]).path).suffix
        if not re.fullmatch(r"\.[A-Za-z0-9]{1,12}", suffix):
            suffix = ".bin"
        artifact = source_dir / ("artifact" + suffix)
        os.replace(partial, artifact)
        record["artifact"] = artifact.relative_to(intake).as_posix()
        if unzip:
            record["extracted_files"] = extract_zip(artifact, source_dir / "extracted", max_files, max_expanded_bytes)
        record["status"] = "acquired"
        write_json(intake / "acquisition.json", record)
        return {"intake": str(intake), "source": str(source_dir), "receipt": str(intake / "acquisition.json"), "sha256": digest.hexdigest(), "size": size, "status": "acquired"}
    except Exception as exc:
        record.update({"status": "failed", "error_type": type(exc).__name__, "limit": "Partial artifacts retained; do not treat this intake as complete."})
        write_json(intake / "acquisition.json", record)
        raise CaseError("Acquisition failed (" + type(exc).__name__ + "); inspect private receipt: " + str(intake / "acquisition.json")) from exc


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--root", default=DEFAULT_ROOT)
    parser.add_argument("--name", default="intake")
    parser.add_argument("--expected-sha256")
    parser.add_argument("--max-bytes", type=int, default=268435456)
    parser.add_argument("--extract-zip", action="store_true")
    parser.add_argument("--max-expanded-bytes", type=int, default=1073741824)
    parser.add_argument("--max-files", type=int, default=20000)
    args = parser.parse_args(argv)
    try:
        result = acquire(args.url, args.root, args.name, args.expected_sha256, args.max_bytes, args.extract_zip, args.max_expanded_bytes, args.max_files)
        import json
        print(json.dumps(result, indent=2))
        return 0
    except (CaseError, OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
