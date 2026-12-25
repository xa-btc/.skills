from pathlib import Path
import tempfile
import contextlib
import os
import platform
import re
import shutil
import sys
import zipfile

from core import project_walk, destination as recovery_destination
import project_storage as ps
from core import (
    atomic,
    check,
    command,
    create,
    current,
    drill,
    encode,
    gitfiles,
    inside,
    linked_checkout,
    order,
    outside,
    pack,
    read,
    rel,
    run_steps,
    safe,
    secret,
    sha,
    stamp,
    storage,
    uid,
    unpack,
    version,
    walk,
)
from workspace import checkpoint, kind, scan
from actions import route
from release_text import validate
from operator_review import report


def source(r, strict):
    files, blocked = project_walk(r, worktree=linked_checkout(r))
    check(not blocked, f"Resolve linked or nested inputs first: {blocked}")
    commit = None
    branch = None
    if (r / ".git").exists():
        if strict:
            check(
                not command(r, "status", "--porcelain", "-uall"),
                "Commit selected inputs in a clean checkout",
            )
        tracked = gitfiles(r)
        if strict:
            check(tracked <= files.keys(), "Missing tracked sources")
            files = {n: files[n] for n in tracked}
        commit = command(r, "rev-parse", "HEAD", optional=not strict)
        branch = command(r, "branch", "--show-current")
    for n in list(files):
        p = r / n
        if (
            kind(n) in ("generated?", "backup", "private", "dependencies", "package")
            or p.suffix.lower()
            in (".db", ".sqlite", ".log", ".pdb", ".pyc", ".sqlite3", ".dmp")
            or any(
                x.lower()
                in (
                    "__pycache__",
                    "node_modules",
                    ".venv",
                    ".pytest_cache",
                    "xapr",
                    "backups",
                )
                for x in p.parts[len(r.parts) :]
            )
        ):
            check(not strict or not commit, f"Review tracked non-source input {n}")
            del files[n]
            continue
        with p.open("rb") as f:
            check(
                not f.read(100).startswith(b"version https://git-lfs.github.com/spec/"),
                "Materialize LFS " + n,
            )
    return files, commit, branch


def public_ok(n, reviewed_source=False):
    rel(n)
    check(
        not secret(n)
        and n.split("/")[0].casefold() != "development"
        and n.split("/")[-1].casefold() not in {
            "local review.html", "review.html", "changes.diff", ".pm-prep.json", "build-info.json"
        }
        and not re.search(
            r"(?i)(?:^|/)(?:\.git|private|docs|backups?|xapr|src|node_modules)(?:/|$)|(?:source|symbols|backup).*\.zip$|\.(?:pdb|key|pem|db|log|bak|md|sqlite|7z|tar|gz)$",
            n,
        )
        and (reviewed_source or not n.lower().endswith((".py", ".cs"))),
        f"Private or unreviewed artifact {n}",
    )


def public_plan(c):
    pins = c.get("reviewedSource", {})
    check(isinstance(pins, dict) and set(pins) <= set(c["public"]), "Invalid source approval")
    reserved = {"manifest.json", "sha256sums.txt", "release_notes.md"}
    for n in c["public"]:
        public_ok(n, n in pins)
        if n in pins:
            check(n.lower().endswith((".py", ".cs")) and re.fullmatch("[a-f0-9]{64}", pins[n]),
                  "Pin each approved source download by SHA-256")
        name = n.split("/")[-1].casefold()
        check(name not in reserved, "Public name collision")
        reserved.add(name)
    return pins


def zip_inventory(p):
    with zipfile.ZipFile(p) as z:
        for entry in z.infolist():
            public_ok(entry.filename.rstrip("/"))
            check(
                (entry.external_attr >> 16) & 0o170000 != 0o120000,
                "Package symlink",
            )
        names = [i.filename for i in z.infolist() if not i.is_dir()]
        check(
            len({n.casefold() for n in names}) == len(names),
            "Package name collision",
        )
        for name in names:
            public_ok(name)
            check(not name.lower().endswith(".zip"), "Nested archive")
        check(names and z.testzip() is None, "Empty or damaged archive " + p.name)
        return names


def artifacts(r, c):
    items = {}
    inventories = {}
    pins = public_plan(c)
    for n in c["public"]:
        p = inside(r, n)
        check(p.is_file(), f"Missing artifact {n}")
        if n in pins:
            check(sha(p) == pins[n], "Source download differs from reviewed bytes")
        items[p.name] = p
        if p.suffix.lower() == ".zip":
            names = zip_inventory(p)
            check(sorted(names) == sorted(c.get("zipContents", {}).get(n, [])),
                  "Package inventory mismatch " + n)
            inventories[p.name] = names
    return items, inventories


def sums(p):
    files, blocked = walk(p, history=True)
    check(not blocked, "Invalid release paths")
    files.pop("SHA256SUMS.txt", None)
    return "".join(f"{h}  {n}\n" for n, h in sorted(files.items()))


def verify(folder, c, v, dest=None):
    for d in (safe(folder), inside(folder, "public")):
        check(
            inside(d, "SHA256SUMS.txt").read_bytes() == sums(d).encode(),
            "Bundle hash mismatch",
        )
    info = read(inside(folder, "private/build-info.json"))
    check(info["project"] == c["id"] and info["version"] == v, "Wrong archive identity")
    z = inside(folder, "private/Source.zip")
    if info.get("sourceObjects"):
        ps.restore(folder.parent.parent, info["files"], dest)
    elif dest:
        unpack(z, info["files"], dest)
    else:
        drill(z, info["files"])
    return info


def location(a, c, v):
    _, ch, _ = version(v)
    return inside(storage(a, c, "releases"), ch + "/v" + v)


def recover(a, c):
    v = a.version
    folder = location(a, c, v)
    info = verify(folder, c, v)
    if (folder.parent.parent / "manifests").exists():
        for path in safe(folder.parent.parent / "manifests").glob("*.json"):
            pointer = read(safe(path))
            if pointer["version"] == v:
                check(
                    pointer["archive"] == sha(folder / "SHA256SUMS.txt")
                    and pointer["manifest"] == sha(folder / "public/manifest.json"),
                    "Channel hash mismatch",
                )
    result = dict(archive=folder, verified=True, gitCommit=info["commit"], release=v)
    if a.mode == "verify":
        result.update(
            validation=read(inside(folder, "private/validation.json")),
            tag=info["tag"],
            allowedPublic=sorted(walk(folder / "public")[0]),
        )
        if c.get("commands", {}).get("push"):
            result["pushReviewOnly"] = c["commands"]["push"]
        return result
    if a.mode == "hotfix":
        check(version(v)[1] == "stable", "Use stable as the base")
        nums = list(version(v)[0])
        nums[-1] += 1
        result["suggestedTarget"] = ".".join(map(str, nums))
    if a.apply:
        check(a.destination, "Supply --destination")
        dest = recovery_destination(a.root, a.destination)
        for key in ("releases", "backups"):
            outside(dest, storage(a, c, key))
        check(not dest.exists(), "Destination exists")
        if a.worktree:
            check(a.mode == "hotfix" and info["commit"], "Need a Git hotfix")
            check(
                command(
                    a.root, "rev-parse", "--verify", "refs/tags/v" + v + "^{commit}"
                )
                == info["commit"],
                "Tag mismatch",
            )
            command(
                a.root,
                "worktree",
                "add",
                "-b",
                "hotfix/" + result["suggestedTarget"],
                str(dest),
                "refs/tags/v" + v,
            )
            check(
                {n: sha(inside(dest, n)) for n in gitfiles(dest)} == info["files"],
                "Worktree differs from archive",
            )
        else:
            verify(folder, c, v, dest)
        result.update(destination=dest, provenance=sha(folder / "SHA256SUMS.txt"))
    return result


@contextlib.contextmanager
def lock(base):
    base.mkdir(parents=True, exist_ok=True)
    p = base / ".release.lock"
    create(p, encode(dict(pid=os.getpid(), time=stamp())))
    try:
        yield
    finally:
        p.unlink()


def promote(a, c, v, folder):
    info = verify(folder, c, v)
    nums, ch, _ = version(v)
    key = ch
    if a.line:
        check(
            ch == "stable" and a.line == ".".join(map(str, nums[:-1])),
            "Wrong stable line",
        )
        key += "-" + a.line
    pointer = inside(storage(a, c, "releases"), "manifests/" + key + ".json")
    old = read(pointer) if pointer.exists() else None
    if old:
        check(
            len(nums) == len(version(old["version"])[0])
            and order(v) > order(old["version"]),
            "Pointer downgrade or reuse blocked",
        )
    payload = dict(
        version=v,
        channel=ch,
        build=info["build"],
        manifest=sha(folder / "public/manifest.json"),
        archive=sha(folder / "SHA256SUMS.txt"),
    )
    if a.simulate_failure:
        raise ValueError("Simulated upload failed before pointer update")
    pointer.parent.mkdir(exist_ok=True)
    check(old == (read(pointer) if pointer.exists() else None), "Pointer changed")
    atomic(pointer, payload)
    return pointer


def workflow(a, c):
    base = storage(a, c, "releases")
    if not base.is_relative_to(a.root) or not a.apply or a.resume:
        return run_workflow(a, c)
    scratch = storage(a, c, "sandbox")
    scratch.mkdir(parents=True, exist_ok=True)
    target = safe(base.parent / "Prep")
    with lock(scratch), tempfile.TemporaryDirectory(dir=scratch, prefix=".pm-") as tmp:
        ps.check_prep(target, c["id"])
        stage = Path(tmp) / "current"
        result = run_workflow(a, c, stage)
        if a.mode == "release":
            result["folder"] = (stage / "public").as_uri() + "/"
        page = stage / "review.html"
        if page.exists():
            text = page.read_text(encoding="utf8").replace(stage.as_uri(), target.as_uri())
            page.write_text(text, encoding="utf8")
        return ps.replace(stage, target, c["id"], result)


def run_workflow(a, c, local_stage=None):
    r = a.root
    v = a.version or current(r, c)
    nums, ch, i = version(v)
    numeric = ".".join(map(str, nums))
    check(ch in c["channels"], "Disabled channel")
    release = a.mode == "release"
    base = storage(a, c, "releases")
    folder = location(a, c, v)
    if release and a.resume:
        check(
            a.activate and a.version, "Resume requires explicit version and activation"
        )
        verify(folder, c, v)
        if not a.apply:
            return dict(resume=folder)
        with lock(base):
            return dict(pointer=promote(a, c, v, folder))
    check(
        current(r, c) in ([numeric] if len(nums) == 4 else [v]),
        "Finalize the authoritative version before building",
    )
    if release:
        check(not folder.exists(), "Issued release already exists")
        if ch != "stable":
            check(
                not location(a, c, numeric).exists(),
                "Stable already issued, retarget development",
            )
        check(
            c["public"]
            and c["commands"].get("test")
            and c["commands"].get("build")
            and c["commands"].get("validate"),
            "Configure build, test, validate and public artifacts",
        )
    files, commit, branch = source(r, release)
    action = a.action or ("stable" if ch == "stable" else "prerelease")
    label = ps.publication_id(r, c, action, v) if a.mode == "prep" else None
    if a.mode == "prep" and action != "development" and not label:
        check((ch == "stable") == (action == "stable"),
              "Use a preview identifier for P and a numeric release for S")
    if release or a.mode == "prep":
        public_plan(c)
        destination = route(c, action)
        date = validate(r, c, files, v, today=action != "development", require_notes=release)
    if release and commit:
        tag = command(
            r, "rev-parse", "--verify", "refs/tags/v" + v + "^{commit}", optional=True
        )
        check(not tag or tag == commit, "Existing tag mismatch")
    else:
        tag = None
    steps = {
        "prep": ["setup", "prep"],
        "build": ["setup", "build", "test"],
        "release": ["setup", "prep", "build", "test", "package", "sign", "validate"],
    }[a.mode]
    result = dict(
        target=v,
        commands={s: c["commands"].get(s) for s in steps},
        commit=commit,
        archive=folder if release else None,
        sourceCount=len(files),
        activation=a.activate,
        ignoredInputs=sorted(gitfiles(r, "--others", "--ignored", "--exclude-standard") & files.keys())
        if commit
        else [],
        inputs=files,
        public=c.get("public", []),
    )
    check(
        c["commands"].get(a.mode) if not release else True,
        f"No {a.mode} command configured",
    )
    if release or a.mode == "prep":
        result.update(selection=destination, releaseDate=date)
        if label:
            result["publicationId"] = label
    if not a.apply:
        return result
    check(a.reviewed, "Review commands and inputs before --reviewed")
    job = uid()
    stage = local_stage or inside(storage(a, c, "sandbox"), job)
    result["stage"] = stage
    with lock(base) if release else contextlib.nullcontext():
        if release:
            check(not folder.exists(), "Version conflict")
            if len(nums) == 4 and c.get("numericOnly", True):
                for channel in c["channels"]:
                    for d in inside(base, channel).glob("v*"):
                        old = version(d.name[1:])[0]
                        if old[:-1] == nums[:-1]:
                            check(nums > old, "Numeric loader requires a new revision")
            if not local_stage:
                result["checkpoint"] = checkpoint(a, c, "PreRelease")
        z = stage / "Source.zip"
        pack(r, files, z)
        work = stage / "work"
        unpack(z, files, work)
        check(current(work, c) == current(r, c), "Version changed during capture")
        from core import config

        check(config(work) == c, "Use the captured and reviewed project configuration")
        if release:
            check(source(r, True)[:2] == (files, commit), "Source changed")
            for n in c["public"]:
                check(not inside(work, n).exists(), "Artifact must be generated fresh")
        if release:
            check(
                inside(work, c.get("notes", "docs/releases/" + v + ".md")).is_file(),
                "Missing release notes",
            )
        if release or a.mode == "prep":
            validate(work, c, files, v, today=action != "development", require_notes=release)
        results = run_steps(work, c, steps, v, action if release or a.mode == "prep" else "build", label)
        if release or a.mode == "prep":
            check(source(r, release) == (files, commit, branch), "Inputs changed during preparation")
            validate(work, c, files, v, today=action != "development", require_notes=release)
        if a.mode == "prep":
            prepared = {n: sha(inside(work, n)) for n in c.get("public", [])
                        if inside(work, n).is_file() and n not in files}
            missing = sorted(set(c.get("public", [])) - prepared.keys())
            # Prep may legitimately defer package creation to Build. Validate what it did produce.
            pins = {n: h for n, h in c.get("reviewedSource", {}).items() if n in prepared}
            artifacts(work, dict(c, public=list(prepared), reviewedSource=pins))
            output = inside(work, c["prepOutput"]) if c.get("prepOutput") else work
            check(output.is_dir(), "Missing configured Prep output")
            if label:
                create(stage / "publication.json", encode(dict(publicationId=label, build=job)))
                result["build"] = job
                if action == "prerelease" and not missing and prepared and destination["delivery"] in ("both", "downloads"):
                    validate(work, c, files, v, today=True, require_notes=True)
                    notes = c.get("notes", f"docs/releases/{v}.md")
                    check(sha(inside(work, notes)) == files[notes], "Release notes changed")
                    output = stage / "public"
                    output.mkdir()
                    for name, h in prepared.items():
                        path = output / Path(name).name
                        create(path, inside(work, name).read_bytes())
                        check(sha(path) == h, "Prepared bytes changed")
                    create(output / "RELEASE_NOTES.md", inside(work, notes).read_bytes())
                    create(output / "manifest.json", encode(dict(version=v, channel="prerelease",
                           publicationId=label, build=job, artifacts=walk(output)[0])))
                    create(output / "SHA256SUMS.txt", sums(output))
            result.update(report(r, stage, files, label["display"] if label else v, destination, output, prepared, missing))
        result["results"] = results
        if not release:
            if local_stage:
                z.unlink()
            return result
        check(current(work, c) == current(r, c), "Version changed during build")
        for n, h in files.items():
            check(sha(inside(work, n)) == h, "Build mutated input " + n)
        check(
            source(r, True)[:2] == (files, commit),
            "Original inputs changed during build",
        )
        items, inventory = artifacts(work, c)
        folder.parent.mkdir(parents=True, exist_ok=True)
        bundle = folder.parent / (".incoming-" + job)
        pub = bundle / "public"
        priv = bundle / "private"
        pub.mkdir(parents=True)
        priv.mkdir()
        for n, p in items.items():
            shutil.copyfile(p, pub / n)
        notes = inside(work, c.get("notes", "docs/releases/" + v + ".md"))
        check(
            notes.is_file() and notes.relative_to(work).as_posix() in files,
            "Commit version-specific public notes",
        )
        check(
            notes.suffix.lower() in (".md", ".txt") and notes.stat().st_size > 0,
            "Supply reviewed release notes",
        )
        shutil.copyfile(notes, pub / "RELEASE_NOTES.md")
        create(
            pub / "manifest.json",
            encode(
                dict(
                    version=v,
                    loaderVersion=numeric,
                    channel=ch,
                    iteration=i,
                    build=job,
                    artifacts=walk(pub)[0],
                )
            ),
        )
        create(pub / "SHA256SUMS.txt", sums(pub))
        if local_stage:
            ps.save(r, base, files)
            z.unlink()
            pub.rename(stage / "public")
            pub.mkdir()
            for name in ("manifest.json", "RELEASE_NOTES.md"):
                shutil.copyfile(stage / "public" / name, pub / name)
            create(pub / "SHA256SUMS.txt", sums(pub))
        else:
            shutil.move(str(z), str(priv / "Source.zip"))
        for n in ([] if local_stage else c.get("privateArtifacts", [])):
            extra = inside(work, n)
            check(
                not secret(n) and not n.lower().startswith("xapr/"),
                "No credentials or protection files in release",
            )
            dest = inside(priv, "artifacts/" + n)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(extra, dest)
        prev = inside(base, "manifests/stable.json")
        info = dict(
            project=c["id"],
            version=v,
            channel=ch,
            iteration=i,
            loaderVersion=numeric,
            build=job,
            date=stamp(),
            commit=commit,
            branch=branch,
            tag="v" + v if tag else None,
            files=files,
            commands=result["commands"],
            resources=c.get("resources", []),
            python=sys.version,
            platform=platform.platform(),
            architecture=platform.machine(),
            sourceObjects=bool(local_stage),
            previousStable=read(prev)["version"] if prev.exists() else None,
            dependencies=scan(work)[2]["dependencies"],
        )
        create(priv / "build-info.json", encode(info))
        create(
            priv / "validation.json",
            encode(dict(steps=results, inventory=inventory, sourceRestored=True)),
        )
        create(bundle / "SHA256SUMS.txt", sums(bundle))
        verify(bundle, c, v)
        check(not folder.exists(), "Archive collision")
        bundle.rename(folder)
        verify(folder, c, v)
        output = stage / "public" if local_stage else folder / "public"
        result.update(report(r, stage, files, v, destination, output, walk(output)[0]))
        if local_stage:
            # Move this run's disposable extraction out of the retained Prep.
            work.rename(stage.parent / "extracted")
        if a.activate:
            result["pointer"] = promote(a, c, v, folder)
        return result
