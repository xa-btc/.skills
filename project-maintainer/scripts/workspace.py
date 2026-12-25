import collections
import html
import os
import re
import shutil
from pathlib import Path

from core import destination, project_walk
from core import (
    CONFIG,
    T,
    check,
    command,
    config,
    create,
    current,
    digest,
    drill,
    encode,
    gitfiles,
    inside,
    linked_checkout,
    outside,
    pack,
    read,
    rel,
    safe,
    secret,
    sha,
    stamp,
    storage,
    uid,
    writable,
    unpack,
    version,
    walk,
)


def init(a):
    r = a.root
    if inside(r, CONFIG).exists():
        return dict(existing=config(r)["id"], changes=[])
    if a.adopt:
        check(
            r.is_dir() and a.id,
            "Adoption requires an existing project and explicit --id",
        )
        c = read(T / "maintenance.json")
        c.update(id=a.id, profile=a.profile, numberedPreviews=False)
        check(re.fullmatch("[a-zA-Z0-9_-]{1,100}", a.id) and rel(a.id), "Invalid ID")
        files, _, report = scan(r)
        choices = [
            n
            for n in ("VERSION", "package.json#version", "src/Library.csproj#Version")
            if n.partition("#")[0] in files
        ]
        check(
            len(choices) == 1,
            "Select a single versionSource in a reviewed template configuration",
        )
        c["versionSource"] = choices[0]
        value = current(r, c)
        check(not a.version or a.version == value, "Adoption does not change versions")
        candidates = {
            step: [
                n
                for n in report["scripts"]
                if Path(n).name.lower() in (step + ".py", step + "_release.py")
            ]
            for step in ("build", "prep", "test", "push")
        }
        if a.apply:
            check(not inside(r, CONFIG).exists(), "Existing configuration requires manual review")
            check(not (r / "Development").exists(), "Review existing Development before adoption")
        result = dict(configuration=c, scriptCandidates=candidates, version=value)
        if a.apply:
            result["checkpoint"] = checkpoint(a, c, "PreMigration")
            ignore = inside(r, ".gitignore")
            rules = ignore.read_bytes() if ignore.exists() else b""
            if b"/Development/" not in rules.splitlines():
                with ignore.open("ab") as stream:
                    stream.write(b"\n/Development/\n")
            create(inside(r, CONFIG), encode(c))
        return result
    check(
        not r.exists() or not any(r.iterdir()),
        "Use audit and adopt existing projects separately",
    )
    profile = a.profile
    v = a.version or "0.1.0"
    nums, ch, _ = version(v)
    check(
        ch == "stable" and (profile != "node" or len(nums) == 3),
        "Use a numeric initial version compatible with the profile",
    )
    c = read(T / "maintenance.json")
    slug = re.sub("[^a-z0-9]+", "-", r.name.lower()).strip("-")[:64] or "app"
    c.update(id=a.id or slug + "-" + uid()[:12], profile=profile)
    check(re.fullmatch("[a-zA-Z0-9_-]{1,100}", c["id"]) and rel(c["id"]), "Invalid id")
    fields = dict(
        slug=slug, name=r.name, version=v, title=html.escape(r.name), profile=profile
    )
    files = {
        n: (T / n).read_text(encoding="utf8").format(**fields)
        for n in ["AGENTS.md", ".gitignore", "README.md", "CHANGELOG.md"]
    }
    files.update(
        {n: t.format(**fields) for n, t in read(T / "profiles.json")[profile].items()}
    )
    if profile == "python":
        c["commands"]["test"] = [
            "{python}",
            "-m",
            "unittest",
            "discover",
            "-s",
            "tests",
        ]
    if profile == "node":
        c["versionSource"] = "package.json#version"
    elif profile == "dotnet":
        c["versionSource"] = "src/Library.csproj#Version"
    else:
        files["VERSION"] = v + "\n"
    files[CONFIG] = encode(c)
    if a.apply:
        for n, t in files.items():
            create(inside(r, n), t)
        check(current(r, c) == v, "Initialization failed")
    return dict(profile=profile, projectID=c["id"], files=list(files), version=v)


LANG = dict(
    zip(
        "py cs js jsx ts tsx java cpp c h rs go rb php html css swift kt lua ps1 fs vue dart".split(),
        "Python C# JavaScript JSX TypeScript TSX Java C++ C C Rust Go Ruby PHP HTML CSS Swift Kotlin Lua PowerShell F# Vue Dart".split(),
    )
)


def kind(n):
    p = Path(n)
    top = p.parts[0].lower()
    if secret(n) or top == "xapr":
        return "private"
    if top in ("backups", "snapshots", "backup") or p.suffix == ".bak":
        return "backup"
    if top in ("node_modules", "vendor", ".venv", "venv"):
        return "dependencies"
    if p.suffix.lower() in (".zip", ".msi", ".exe", ".7z", ".tar", ".nupkg"):
        return "package"
    if (
        top in ("build", "dist", "staging", "temp", "logs", "__pycache__")
        or p.suffix == ".pyc"
    ):
        return "generated?"
    if top == "assets" or p.suffix in (".png", ".svg", ".jpg", ".ico"):
        return "asset"
    if top == "docs" or p.suffix.lower() in (".md", ".txt", ".rst"):
        return "docs"
    if top == "scripts" or re.match(
        r"(?i)(build|prep|push|release|test).*\.py$", p.name
    ):
        return "script"
    if p.suffix[1:] in LANG:
        return "source"
    if (
        top == "config"
        or p.suffix
        in (".toml", ".yml", ".json", ".xml", ".csproj", ".ini", ".yaml", ".lock")
        or p.name.startswith(".")
    ):
        return "config"
    return "unknown"


def scan(r):
    files, blocked = project_walk(r)
    git = inside(r, ".git").exists()
    tracked = gitfiles(r) if git else set()
    ignored = (
        gitfiles(r, "--others", "--ignored", "--exclude-standard") if git else set()
    )
    ignored.intersection_update(files)
    byhash = collections.defaultdict(list)
    langs = collections.Counter()
    deps = {}
    scripts = {}
    frameworks = set()
    texts = {}
    total = 0
    versions = {}
    for n, h in files.items():
        p = r / n
        byhash[h].append(n)
        size = p.stat().st_size
        total += size
        if p.suffix[1:] in LANG:
            langs[LANG[p.suffix[1:]]] += 1
        if size > 2000000 or kind(n) in (
            "private",
            "asset",
            "generated?",
            "package",
            "backup",
            "dependencies",
        ):
            continue
        t = p.read_text(encoding="utf-8-sig", errors="replace")
        if "\0" in t:
            continue
        texts[n] = t
        if (
            p.name in ("VERSION", "package.json", "pyproject.toml", "Cargo.toml")
            or p.suffix == ".csproj"
        ):
            versions[n] = (
                t.strip()[:80]
                if p.name == "VERSION"
                else re.findall(r'(?i)(?:version["\s:=]+|<version>)(\d[\w.+-]+)', t)[:5]
            )
        if (
            p.name
            in (
                "requirements.txt",
                "package.json",
                "pyproject.toml",
                "Cargo.toml",
                "go.mod",
                "pom.xml",
                "packages.config",
                "composer.json",
            )
            or p.suffix in (".csproj", ".fsproj", ".lock")
            or p.name.endswith("lock.json")
        ):
            deps[n] = {
                "sha256": h,
                "names": re.findall(
                    r'(?im)(?:^\s*|Include="|["\x27])([@a-zA-Z][\w@./-]*)(?=["\x27]\s*:|[=~<>]|" Version|$)',
                    t,
                )[:100],
            }
            frameworks.update(
                re.findall(
                    r"(?i)\b(?:react|vue|angular|django|fastapi|flask|next|express|dalamud|avalonia|microsoft\.net\.sdk|svelte|spring|pytest|electron|blazor|vite)\b",
                    t,
                )
            )
        if kind(n) == "script":
            scripts[n] = {
                "arguments": sorted(set(re.findall(r"--[\w-]+", t))),
                "environmentNames": re.findall(
                    r'(?:getenv\(|environ(?:\.get\(|\[))["\x27](\w+)', t
                ),
                "review": sorted(
                    set(
                        re.findall(
                            r"(?i)\b(?:cwd|chdir|__file__|push|upload|publish|requests|https?|remove|unlink|replace|rmtree|subprocess|deploy|delete|git|ftp|release)\b",
                            t,
                        )
                    )
                ),
                "pathsOrHosts": re.findall(
                    r'(?:https?://([\w.-]+)(?=[:/ \n"\x27]|$)|([A-Za-z]:[\\/][\w .\\/-]+))',
                    t,
                )[:15],
            }
    return (
        files,
        texts,
        dict(
            bytes=total,
            blocked=blocked,
            git=git,
            worktree=(r / ".git").is_file(),
            submodules=command(r, "ls-files", "--stage").count("160000 ") if git else 0,
            ignoreConfig=command(
                r, "config", "--get", "core.excludesfile", optional=True
            )
            if git
            else "",
            conventions=sorted({n.split("/")[0] for n in files}),
            possibleIgnoredInputs=sorted(
                n for n in ignored if kind(n) in ("script", "source", "asset", "config")
            ),
            legacyPackages=[
                dict(path=n, source="unverified") for n in files if kind(n) == "package"
            ],
            status=command(r, "status", "--porcelain", "-uall").splitlines()
            if git
            else [],
            tracked=sorted(tracked),
            ignored=sorted(ignored),
            untracked=sorted(set(files) - tracked - ignored),
            languages=langs,
            frameworks=sorted(frameworks),
            dependencies=deps,
            scripts=scripts,
            versions=versions,
            duplicates=[v for v in byhash.values() if len(v) > 1],
            ignoreFiles=[n for n in files if n.endswith(".gitignore")],
            license=[
                n
                for n in files
                if Path(n).name.lower().startswith(("license", "copying"))
            ]
            or "missing",
            checks="build and tests skipped during inspection",
        ),
    )


def plan(a, c):
    r = a.root
    files, texts, report = scan(r)
    rows = []
    targets = set()
    moves = c.get("moves", {}).copy()
    if a.map:
        moves.update(read(safe(a.map)))
    clean = a.mode == "clean"
    for n, h in files.items():
        typ = kind(n)
        size = (r / n).stat().st_size
        dst = moves.get(n) or {
            "HOW_TO_BUILD.txt": "docs/development/BUILD.md",
            "icon_final.png": "assets/icons/app.png",
        }.get(n)
        action = "keep"
        reason = typ
        risk = "none"
        if clean:
            dst = None
            if (
                n in c.get("disposable", [])
                and typ == "generated?"
                and n not in report["tracked"]
                and n.split("/")[0] in ("build", "temp", "staging", "logs")
            ):
                action = "quarantine"
                reason = "declared disposable, confirm regeneration"
                risk = "review"
        elif dst:
            rel(dst)
            check(dst.split("/")[0].casefold() != "development", "Reserved storage path")
            action = "move"
            risk = "review"
            reason = "configured placement" if n in moves else "legacy placement"
            if (
                inside(r, dst).exists()
                or dst.casefold() in targets
                or n.casefold() == dst.casefold()
                or dst.lower().startswith(".git/")
                or kind(dst) == "private"
            ):
                action = "hold"
                reason = "collision or protected target"
            targets.add(dst.casefold())
            refs = [
                k
                for k, t in texts.items()
                if k not in (CONFIG, n) and (n in t or Path(n).name in t)
            ]
            if refs:
                action = "hold"
                reason = "review callers: " + ", ".join(refs)
        if typ in ("unknown", "private", "backup", "package", "dependencies") or any(
            candidate.casefold() == p.casefold()
            or candidate.casefold().startswith(p.casefold() + "/")
            for p in [
                *c.get("protected", []),
                CONFIG,
                ".git",
                "AGENTS.md",
                ".gitignore",
                c["versionSource"].split("#")[0],
            ]
            for candidate in (n, dst or n)
        ):
            action = "hold"
            reason = "preserve " + typ
        rows.append(
            dict(
                old=n,
                new=dst,
                action=action,
                reason=reason,
                size=size,
                risk=risk,
                sha256=h,
                rollback="use checkpoint or discard candidate"
                if action in ("move", "quarantine")
                else "none",
            )
        )
    for row in rows:
        if row["action"] == "move":
            target = Path(row["new"])
            if any(
                (r / p).is_file() or p.as_posix().casefold() in targets
                for p in target.parents
            ):
                row.update(action="hold", reason="parent collision", rollback="none")
    changes = [x for x in rows if x["action"] in ("move", "quarantine")]
    token = digest(
        encode(
            [
                str(r),
                rows,
                report["status"],
                report["blocked"],
                report["ignored"],
                report["tracked"],
                c["id"],
            ]
        ).encode()
    )
    return dict(
        report,
        projectID=c["id"],
        plan=rows,
        approval=token,
        relocatedBytes=sum(x["size"] for x in changes),
        reclaimedBytes=0,
    ), changes


def checkpoint(a, c, category):
    r = a.root
    linked = linked_checkout(r)
    if linked:
        check(
            category == "PreRelease"
            and not command(r, "status", "--porcelain", "-uall"),
            "Use a clean linked worktree only for release. Checkpoint shared history separately.",
        )
    adopting = a.mode == "init" and a.adopt and not inside(r, CONFIG).exists()
    def capture():
        return walk(r, True, worktree=linked, skip_storage=True) if adopting else project_walk(r, True, worktree=linked)
    files, blocked = capture()
    check(not blocked, f"Isolate nested projects, worktrees and links first: {blocked}")
    check(
        not any(n.startswith(".git/") and n.endswith(".lock") for n in files),
        "Git lock present",
    )
    if any(secret(n) or n.lower().startswith("xapr/") for n in files):
        check(a.private, "Confirm protected storage with --private first")
    key = digest(encode(files).encode())
    base = (writable(r / "Development/Backups") if adopting and
            not any((a.store,a.backups,a.sandbox,a.releases)) else storage(a, c, "backups"))
    folder = inside(base, category + "/" + key)
    if not folder.exists():
        stage = folder.with_name(".incoming-" + uid())
        stage.mkdir(parents=True)
        pack(r, files, stage / "state.zip")
        create(
            stage / "inventory.json",
            encode(
                dict(
                    project=c["id"],
                    source=str(r),
                    sharedGitHistoryExcluded=linked,
                    date=stamp(),
                    files=files,
                    sha256=sha(stage / "state.zip"),
                )
            ),
        )
        stage.rename(folder)
    verify_backup(folder, c)
    check(
        capture() == (files, []),
        "Source changed during checkpoint",
    )
    return folder


def verify_backup(folder, c, dest=None):
    meta = read(inside(folder, "inventory.json"))
    files = meta["files"]
    z = inside(folder, "state.zip")
    check(
        meta["project"] == c["id"]
        and digest(encode(files).encode()) == folder.name
        and sha(z) == meta["sha256"],
        "Invalid checkpoint",
    )
    if dest:
        unpack(z, files, dest)
    else:
        drill(z, files)
    return files


def migrate(a, c):
    report, changes = plan(a, c)
    if not changes:
        report["outcome"] = (
            "No eligible moves. Review held items separately. No candidate created."
        )
    if not a.apply or not changes:
        return report
    check(a.approve == report["approval"], "Missing approval or stale plan")
    check(a.destination, "Supply a fresh candidate destination")
    dest = destination(a.root, a.destination)
    for kindname in ("backups", "releases", "sandbox"):
        if not (kindname == "sandbox" and dest.parent == storage(a, c, kindname)):
            outside(dest, storage(a, c, kindname))
    check(not dest.exists(), "Candidate already exists")
    folder = checkpoint(a, c, "PreMigration")
    check(plan(a, c)[0]["approval"] == a.approve, "Plan changed")
    files = verify_backup(folder, c)
    check(
        {n: h for n, h in files.items() if not n.startswith(".git/")}
        == {x["old"]: x["sha256"] for x in report["plan"]},
        "Checkpoint differs from plan",
    )
    dest.mkdir(parents=True)
    import zipfile

    expected = {}
    with zipfile.ZipFile(folder / "state.zip") as z:
        for x in report["plan"]:
            if x["action"] == "quarantine":
                continue
            n = x["new"] if x["action"] == "move" else x["old"]
            p = inside(dest, n)
            p.parent.mkdir(parents=True, exist_ok=True)
            with z.open(x["old"]) as src, p.open("xb") as dst:
                shutil.copyfileobj(src, dst)
            expected[n] = x["sha256"]
    check(walk(dest) == (expected, []), "Candidate verification failed")
    report.update(
        candidate=dest,
        checkpoint=folder,
        verified=True,
        repeatChanges=len(plan_on(a, dest, c)),
        history="original and checkpoint only",
    )
    return report


def plan_on(a, dest, c):
    import copy

    b = copy.copy(a)
    b.root = dest
    return plan(b, c)[1]


def maintenance(a, c):
    report, _ = plan(a, c)
    base = storage(a, c, "releases")
    keep = set(c["archive"]["pins"])
    entries = []
    if (base / "manifests").exists():
        for p in safe(base / "manifests").glob("*.json"):
            keep.add(read(safe(p))["version"])
    if base.exists():
        for d in safe(base).iterdir():
            if d.name not in c["channels"]:
                continue
            for p in safe(d).iterdir():
                v = p.name[1:]
                safe(p)
                entries.append(
                    dict(
                        version=v,
                        protected=v in keep or d.name == "stable",
                        reviewAfterSupersessionDays=c["archive"]["retentionDays"].get(
                            d.name
                        ),
                    )
                )
    report.update(
        retentionPreview=entries,
        pruning=False,
        localBackup=str(storage(a, c, "backups")),
        independent={
            p: ("configured" if Path(p).is_dir() else "failed") for p in a.replica
        }
        or "unconfigured",
        offsite="unconfigured",
        drives=[d for d in os.listdrives() if Path(d).exists()]
        if hasattr(os, "listdrives")
        else [],
    )
    if a.apply:
        report["checkpoint"] = checkpoint(a, c, a.category)
    return report
