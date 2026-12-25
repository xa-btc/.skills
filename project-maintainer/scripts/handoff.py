"""Read-only, operator-owned transfers. No provider, credentials or network I/O."""
import json

from core import check, inside, project_area, rel, safe, secret, sha
from release import public_ok, zip_inventory


def unique(pairs):
    result = {}
    for key, value in pairs:
        check(key not in result, "Duplicate handoff key " + key)
        result[key] = value
    return result


def tree(base, entries):
    lines = [str(base)]
    for i, (name, state) in enumerate(sorted(entries.items())):
        lines.append(("|-- " if i + 1 < len(entries) else "`-- ") + name + "  [" + state + "]")
    return "\n".join(lines)


def handoff(root, path, mirror=None):
    check(path and path.is_absolute(), "Select an absolute private --map JSON file")
    path = safe(path)
    if path.is_relative_to(root):
        check(path.is_relative_to(project_area(root)), "Keep the handoff map under Development")
    plan = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    check(isinstance(plan, dict) and set(plan) == {"folder", "destination", "files"},
          "Expected folder, destination and files")
    folder = inside(root, plan["folder"])
    parts = rel(plan["folder"]).casefold().split("/")
    check(not secret(plan["folder"]) and not set(parts) & {
        ".git", "xapr", "backups", "backup", "private", "sandbox", "worktrees", "releases"
    }, "Choose a dedicated output folder outside private history")
    if parts[0] == "development":
        check(folder.is_relative_to(project_area(root) / "Prep") and len(parts) > 2,
              "Select a specific output directory inside Development/Prep")
    check(folder.is_dir() and not path.is_relative_to(folder), "Select output separate from the map")
    target = plan["destination"]
    check(isinstance(target, str) and target.startswith("/") and target.endswith("/")
          and target.isprintable() and not any(x in target for x in "%#@?"),
          "Use an absolute server directory like /downloads/ without a host or credentials")
    if target != "/":
        rel(target[1:-1])
        check(len(target) > 2, "Invalid server directory")
    files = plan["files"]
    check(isinstance(files, dict) and files and len(set(k.casefold() for k in files)) == len(files),
          "Use unique, explicitly selected filenames")
    local = {p.name: "keep local" for p in folder.iterdir()}
    if mirror:
        check(mirror.is_absolute(), "Select an absolute --mirror folder")
        mirror = safe(mirror)
        check(mirror.is_dir() and not mirror.is_relative_to(folder) and not folder.is_relative_to(mirror),
              "Use a separate folder of downloaded copies")
        copies = {p.name for p in mirror.iterdir()}
    upload, held, comparison = {}, {}, {}
    for name, entry in sorted(files.items()):
        check("/" not in rel(name) and name.isprintable(), "Choose a single exact filename per entry")
        public_ok(name)
        check(name in local, "Missing file or case mismatch: " + name)
        item = inside(folder, name)
        check(item.is_file(), "Expected a regular file " + name)
        check(isinstance(entry, dict) and set(entry) <= {"sha256", "rights"}
              and entry.get("rights", "pending") in ("pending", "cleared"), "Check review for " + name)
        digest = sha(item)
        check(digest == entry.get("sha256"), "SHA-256 changed or missing for " + name)
        info = dict(bytes=item.stat().st_size, sha256=digest)
        check(info["bytes"], "Empty download " + name)
        if item.suffix.lower() == ".zip":
            info["members"] = len(zip_inventory(item))
        if entry.get("rights") != "cleared":
            held[name] = info
            local[name] = "hold for rights review"
            continue
        local[name] = "selected for manual upload"
        upload[name] = info
        if mirror:
            copy = inside(mirror, name)
            comparison[name] = ("missing" if name not in copies or not copy.is_file() else
                                "match" if sha(copy) == digest else "different")
    return dict(folder=folder.as_uri() + "/", localTree=tree(folder, local),
                destinationTree=tree(target, {n: "manual upload" for n in upload}),
                upload=upload, held=held, copyComparison=comparison,
                publication="Local review only. No upload or live verification performed.")
