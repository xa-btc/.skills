import sys

sys.dont_write_bytecode = True
import argparse
import copy
import json
from pathlib import Path

from core import project_walk, destination
from core import (
    CONFIG,
    T,
    atomic,
    check,
    config,
    create,
    current,
    encode,
    field,
    inside,
    outside,
    read,
    safe,
    storage,
    version,
    walk,
    writable,
)
from actions import select, cycle
from release import recover, workflow
from workspace import checkpoint, init, maintenance, migrate, plan, verify_backup


def parser():
    p = argparse.ArgumentParser(
        description="Project Maintainer | preview unless --apply. Local operations only."
    )
    p.add_argument(
        "mode",
        choices="init audit plan organize migrate clean maintain build prep release hotfix backup restore rollback verify batch version history handoff".split(),
    )
    p.add_argument("root", type=Path)
    p.add_argument("--bump", choices=["patch", "minor", "major"], help="Next version only, default patch or final revision")
    p.add_argument("--mirror", type=Path, help="Handoff only. Compare a local folder of downloaded copies")
    actions = p.add_mutually_exclusive_group()
    actions.add_argument("--menu", action="store_true", help="Interactive local Prep choices")
    actions.add_argument("--action", choices=["development","prerelease","stable","next","hotfix"])
    g = p.add_mutually_exclusive_group()
    for k in ("apply", "dry-run"):
        g.add_argument("--" + k, action="store_true")
    for k in (
        "store",
        "backups",
        "releases",
        "sandbox",
        "destination",
        "map",
        "checkpoint",
        "report",
        "journal",
    ):
        p.add_argument("--" + k, type=Path)
    for k in ("version", "approve", "id", "line"):
        p.add_argument("--" + k)
    for k in (
        "adopt",
        "private",
        "reviewed",
        "activate",
        "resume",
        "simulate-failure",
        "worktree",
        "json",
        "no-pause",
    ):
        p.add_argument("--" + k, action="store_true")
    p.add_argument("--replica", action="append", default=[])
    p.add_argument(
        "--profile", choices=list(read(T / "profiles.json")), default="generic"
    )
    p.add_argument(
        "--category",
        choices="Hourly Daily Weekly Monthly PreMigration PreRefactor PreRelease Milestones".split(),
        default="Daily",
    )
    return p


def batch(a):
    check(not a.apply, "Batch audits only. Apply reviewed project plans independently.")
    out = {}
    if a.journal:
        path = outside(a.journal, a.root)
        check(
            path.name.endswith(".pm-batch.json"), "Use a dedicated .pm-batch.json path"
        )
        if path.exists():
            prev = read(path)
            check(
                prev["root"] == str(a.root) and prev["format"] == "PM1",
                "Unrelated journal",
            )
            out = {k: v for k, v in prev["projects"].items() if (a.root / k).is_dir()}
    for p in a.root.iterdir():
        if not p.is_dir():
            continue
        b = copy.copy(a)
        b.root = p
        b.mode = "audit"
        try:
            safe(p)
            item = execute(b)
            if out.get(p.name, {}).get("approval") == item["approval"]:
                continue
            out[p.name] = item
        except Exception as e:
            out[p.name] = dict(error=str(e))
        if a.journal:
            path.parent.mkdir(parents=True, exist_ok=True)
            atomic(path, dict(root=str(a.root), format="PM1", projects=out))
    if a.journal and path.exists() and read(path)["projects"] != out:
        atomic(path, dict(root=str(a.root), format="PM1", projects=out))
    return out


def execute(a):
    select(a)
    check(not a.bump or (a.action == "next" and not a.version), "Use --bump only with next and without --version")
    a.root = safe(a.root)
    r = a.root
    m = a.mode
    check(r != Path(r.anchor), "Select a project, not a drive")
    check(not a.mirror or m == "handoff", "Use --mirror with handoff")
    if m == "handoff":
        from handoff import handoff
        check(not a.apply and not a.activate and not a.adopt, "Handoff is inspection only")
        check(r.is_dir(), "Missing project directory")
        return handoff(r, a.map, a.mirror)
    if a.apply:
        writable(r)
        if a.destination:
            writable(a.destination)
    if a.adopt:
        check(m == "init", "Use --adopt with init")
    if m == "init":
        return init(a)
    if m == "batch":
        return batch(a)
    check(r.is_dir(), "Missing project directory")
    c = config(r)
    if a.id:
        if inside(r, CONFIG).exists():
            check(c["id"] == a.id, "Wrong project ID")
        c["id"] = a.id
        import re

        check(
            re.fullmatch("[A-Za-z0-9_-]{1,100}", a.id) and not Path(a.id).is_reserved(),
            "Invalid project ID",
        )
    if m in ("audit", "plan"):
        return plan(a, c)[0]
    roots = [storage(a, c, k) for k in ("releases", "sandbox", "backups")]
    for i, x in enumerate(roots):
        for y in roots[:i]:
            outside(x, y)
    if m == "history":
        import project_storage as ps
        entries = ps.records(roots[0])
        if a.apply:
            check(a.destination and a.version, "Supply --version BUILD_ID and --destination")
            matches = [row["record"] for row in entries if row["verified"] and row["record"].stem == a.version]
            check(len(matches) == 1, "Choose a unique verified build ID")
            dest = destination(r, a.destination)
            ps.restore(roots[0], read(matches[0])["files"], dest)
            return dict(restored=dest)
        return dict(pushed=entries, recentPerChannel=5, pruning=False)
    if m in ("migrate", "organize", "clean"):
        return migrate(a, c)
    if m == "maintain":
        return maintenance(a, c)
    if m == "backup":
        if a.apply:
            return dict(checkpoint=checkpoint(a, c, a.category), restoreDrill="passed")
        files, blocked = project_walk(r, True)
        return dict(
            count=len(files), blocked=blocked, destination=roots[2] / a.category
        )
    if m in ("restore", "rollback", "verify", "hotfix"):
        if a.checkpoint:
            check(m != "hotfix", "Use a stable release for hotfix")
            folder = safe(a.checkpoint)
            dest = None
            if a.apply and m != "verify":
                check(a.destination, "Supply --destination")
                dest = destination(r, a.destination)
                for x in roots:
                    if not (x == roots[1] and dest.parent == x):
                        outside(dest, x)
                outside(dest, folder)
            return dict(
                verified=True,
                files=len(verify_backup(folder, c, dest)),
                destination=dest,
            )
        if not a.version and m == "verify":
            return dict(
                version=current(r, c),
                blocked=project_walk(r)[1],
                checks="configuration and version only",
            )
        check(a.version, "Select --version or --checkpoint")
        return recover(a, c)
    if m == "version":
        return change_version(a, c)
    if a.action in ("next", "hotfix"):
        return cycle(a, c, change_version)
    return workflow(a, c)


def change_version(a, c):
    r = a.root
    old = current(r, c)
    v = a.version or old
    check(
        len(version(old)[0]) == len(version(v)[0]),
        "Scheme migration requires review",
    )
    if len(version(v)[0]) == 4:
        check(
            version(v)[1] == "stable",
            "Use numeric version and specify channel on release",
        )
    result = dict(
        old=old, target=v, fields=[c["versionSource"], *c.get("mirrors", [])]
    )
    if a.apply and old != v:
        check(a.approve == old, "Use --approve with current version")
        result["checkpoint"] = checkpoint(a, c, "PreRefactor")
        paths = {inside(r, key.partition("#")[0]) for key in result["fields"]}
        original = {path: path.read_bytes() for path in paths}
        written = {}
        from core import uid
        import os
        try:
            for key in result["fields"]:
                path = inside(r, key.partition("#")[0])
                check(path.read_bytes() == written.get(path, original[path]) and field(r, key) == old,
                      "Version changed")
                field(r, key, v)
                written[path] = path.read_bytes()
            check(current(r, c) == v, "Update failed")
        except BaseException:
            for path, data in written.items():
                if path.read_bytes() == data:
                    temp = path.with_name("." + uid())
                    create(temp, original[path])
                    os.replace(temp, path)
            raise
    return result


def show(a, result):
    if a.json:
        print(encode(result))
        return
    print(
        a.mode.upper(),
        a.root,
        "|",
        "local execution" if a.apply else "inspection / preview",
    )
    for k, v in result.items():
        if k in ("localTree", "destinationTree"):
            print(v)
        elif k == "plan":
            for row in v:
                print(
                    row["action"],
                    row["old"],
                    "->",
                    row["new"] or "-",
                    row["size"],
                    "bytes",
                    row["reason"],
                )
        else:
            print(
                k,
                "=",
                json.dumps(v, default=str, ensure_ascii=True)
                if isinstance(v, (dict, list))
                else v,
            )


def main():
    a = parser().parse_args()
    interactive = (
        sys.stdin.isatty()
        and sys.stdout.isatty()
        and sys.stderr.isatty()
        and not a.json
        and a.mode in ("build", "prep", "release")
    )

    def status(msg, color):
        if interactive:
            print("\033[" + color + "m" + msg + "\033[0m", flush=True)

    try:
        status("Starting " + a.mode, "94")
        if a.report:
            path = outside(a.report, safe(a.root))
            check(not path.exists(), "Report already exists")
        result = execute(a)
        if a.report:
            create(path, encode(result))
            result["savedReport"] = path.as_uri()
        show(a, result)
        status(
            "Complete" if a.apply else "Preview complete",
            "92" if a.apply else "38;5;208",
        )
        return 0
    except (KeyboardInterrupt, Exception) as e:
        cancelled = isinstance(e, KeyboardInterrupt)
        msg = "Cancelled" if cancelled else str(e) or type(e).__name__
        if interactive:
            status(msg, "38;5;208" if cancelled else "91")
        else:
            print(encode(dict(error=msg)) if a.json else msg, file=sys.stderr)
        return 130 if cancelled else getattr(e, "code", 1)
    finally:
        if interactive and not a.no_pause:
            try:
                input("Press Enter to exit...")
            except (EOFError, KeyboardInterrupt):
                pass


if __name__ == "__main__":
    sys.exit(main())
