"""Project-local, source-only fallback records. No pruning or remote operations."""
import json
import re
import zlib
from pathlib import Path

from core import check, create, digest, encode, inside, read, rel, safe, secret, sha, walk


def object_path(store, h):
    check(re.fullmatch("[0-9a-f]{64}", h), "Invalid object ID")
    return inside(store, f"objects/{h[:2]}/{h}")


def load(store, h):
    data = zlib.decompress(object_path(store, h).read_bytes())
    check(digest(data) == h, "Damaged source object")
    return data


def validate(files):
    check(isinstance(files, dict) and files, "Missing source selection")
    for n in files:
        parts = rel(n).casefold().split("/")
        check(not secret(n) and parts[0] not in ("development", "build", "dist", "staging", "logs")
              and not set(parts) & {".git", "xapr", "backups", "backup", "node_modules", "__pycache__", ".venv", ".cache"}
              and not parts[-1].endswith((".exe", ".dll", ".pdb", ".zip", ".msi", ".db", ".sqlite",
                                          ".sqlite3", ".7z", ".tar", ".bak", ".pyc", ".log", ".dmp", ".nupkg")),
              "Unsafe source selection " + n)


def save(root, store, files):
    validate(files)
    for n, h in files.items():
        target = object_path(store, h)
        if not target.exists():
            data = inside(root, n).read_bytes()
            check(digest(data) == h, "Source changed " + n)
            create(target, zlib.compress(data))
        load(store, h)


def restore(store, files, dest=None):
    validate(files)
    if dest:
        safe(dest).mkdir(parents=True, exist_ok=False)
    for n, h in files.items():
        rel(n)
        data = load(store, h)
        if dest:
            p = inside(dest, n)
            create(p, data)
            check(sha(p) == h, "Restore failed " + n)


def capture(root, plan, state):
    from core import project_area
    area = project_area(root)
    store = inside(area, "Releases")
    key = rel(plan["build"])
    check("/" not in key, "Use a single build identifier")
    channel = plan["route"]["action"]
    path = inside(store, f"pushed/{channel}/{key}.json")
    files = plan.get("source") or plan.get("recoverySource")
    check(files and all(state["files"].get(n) == h for n, h in files.items()),
          "Missing or changed reviewed recovery source")
    save(root, store, files)
    record = dict(build=key, version=plan["version"], channel=channel,
                  files=files, commit=state["head"], digests=plan.get("downloads", {}))
    if "publicationId" in plan:
        record["publicationId"] = plan["publicationId"]
        if (state.get("branch") or "").startswith("hotfix/"):
            record["hotfix"] = True
    if not path.exists():
        create(path, encode(record))
    check(record == read(path), "Conflicting local source history")
    return path


def records(store):
    rows = []
    for label in ("development", "prerelease", "stable"):
        folder = inside(store, "pushed/" + label)
        paths = sorted(folder.glob("*.json"), key=lambda p: safe(p).stat().st_mtime_ns, reverse=True)
        count = 0
        for p in paths:
            marker = safe(p.with_suffix(".verified"))
            verified = marker.is_file()
            if verified:
                check(marker.read_text(encoding="ascii") == sha(p), "Damaged history record " + str(p))
                count += 1
            record = read(p)
            check(record["build"] == p.stem and record["channel"] == label, "Wrong history identity")
            rows.append(dict(record=p, channel=label, recent=verified and count <= 5, verified=verified))
    return rows


def check_prep(folder, project):
    if folder.exists():
        files, blocked = walk(folder, history=True)
        marker = inside(folder, ".pm-prep.json")
        check(not blocked and marker.is_file(), "Unknown Prep folder. Preserve and inspect it.")
        files.pop(marker.name, None)
        check(read(marker) == dict(project=project, files=files),
              "Existing Prep changed. Preserve custom files before replacement.")


def replace(stage, target, project, result):
    check_prep(target, project)
    files, blocked = walk(stage, history=True)
    check(not blocked, "Linked or nested staging inputs")
    create(stage / ".pm-prep.json", encode(dict(project=project, files=files)))
    old = stage.parent / "previous"
    if target.exists():
        target.rename(old)
    try:
        stage.rename(target)
        check_prep(target, project)
    except BaseException:
        if target.exists() and not stage.exists():
            target.rename(stage)
        if old.exists():
            old.rename(target)
        raise
    for key in ("review", "folder", "diff"):
        if key in result:
            result[key] = result[key].replace(stage.as_uri(), target.as_uri())
    result["stage"] = target
    return result


def publication_id(root, settings, action, target, retry=None):
    from core import version
    from release_cycle import next_publication
    nums, phase, _ = version(target)
    if not (settings.get("numberedPreviews") and settings.get("storage") == "project"
            and len(nums) == 3 and phase == "stable"):
        return None
    return next_publication(target, action, publications(root), retry)


def publications(root):
    from core import project_area
    store = inside(project_area(root), "Releases")
    issued = []
    for row in records(store):
        data = read(row["record"])
        item = data.get("publicationId")
        if item:
            check(item["base"] == data["version"] and item["action"] == row["channel"],
                  "Publication record mismatch")
            issued.append((item, data["build"], row["verified"], data.get("hotfix", False)))
    return issued
