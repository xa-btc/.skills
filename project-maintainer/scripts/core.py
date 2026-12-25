import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath

T = Path(__file__).resolve().parents[1] / "assets/templates"
CONFIG = "config/maintenance.json"


def check(ok, msg):
    if not ok:
        raise ValueError(str(msg))


def stamp():
    return datetime.now(timezone.utc).isoformat()


def uid():
    return uuid.uuid4().hex


def read(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def encode(obj):
    return json.dumps(obj, sort_keys=True, indent=2, default=str) + "\n"


def digest(b):
    return hashlib.sha256(b).hexdigest()


def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def link(p):
    return (
        p.is_symlink()
        or p.is_junction()
        or bool(getattr(p.lstat(), "st_file_attributes", 0) & 1024)
        if os.path.lexists(p)
        else False
    )


def safe(p):
    p = Path(os.path.abspath(p))
    for x in [*reversed(p.parents), p]:
        check(not link(x), f"Link/reparse point blocked: {x}")
    return p


def rel(n):
    check(
        isinstance(n, str)
        and n
        and "\\" not in n
        and not PureWindowsPath(n).drive
        and all(
            x not in ("", ".", "..")
            and not x.endswith((" ", "."))
            and not re.search(r'[:*?"<>|\x00-\x1f]', x)
            and not PureWindowsPath(x).is_reserved()
            for x in n.split("/")
        ),
        f"Unsafe relative path: {n}",
    )
    return n


def inside(root, n):
    return safe(root / rel(n))


def writable(p):
    p = safe(p)
    for parent in (p, *p.parents):
        check(
            not (
                (parent / "SHA256SUMS.txt").is_file()
                and (parent / "private/build-info.json").is_file()
            ),
            "Sealed archive is read only",
        )
        check(
            not (
                (parent / "inventory.json").is_file()
                and (parent / "state.zip").is_file()
            ),
            "Checkpoint is read only",
        )
    return p


def outside(p, r):
    p = writable(p)
    check(
        not p.is_relative_to(r) and not r.is_relative_to(p),
        f"Overlapping roots {p}, {r}",
    )
    return p


def create(p, b):
    safe(p).parent.mkdir(parents=True, exist_ok=True)
    with p.open("xb") as f:
        f.write(b.encode() if isinstance(b, str) else b)


def atomic(p, data):
    tmp = p.with_name("." + uid())
    create(tmp, encode(data))
    os.replace(tmp, p)
    check(read(p) == data, "Pointer readback failed")


def command(r, *args, optional=False):
    proc = subprocess.run(
        [
            "git",
            "--no-optional-locks",
            "-c",
            "core.fsmonitor=false",
            "-C",
            str(r),
            *args,
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if proc.returncode and not optional:
        raise ValueError(proc.stderr.decode(errors="replace"))
    return proc.stdout.decode("utf8").rstrip("\n") if not proc.returncode else ""


def gitfiles(r, *args):
    if "--ignored" in args and uses_project_storage(r):
        args += ("--", ".", ":(exclude,top,icase)Development")
    return set(filter(None, command(r, "ls-files", "-z", *args).split("\0")))


def secret(n):
    return any(
        re.search(
            r"^(?:\.env(?!\.example$)(?:\.|$)|id_(rsa|ed25519)|credentials(?:\.|$)|secrets?\.|appsettings\.local|\.npmrc$|.*\.(key|pem|pfx|p12|kdbx|jks)$)",
            x,
            re.I,
        )
        for x in n.split("/")
    )


def project_area(root):
    area = inside(root, "Development")
    check(not area.exists() or area.is_dir(), "Development must be a private directory")
    if (root / ".git").exists():
        check(not command(root, "ls-files", "--", ":(icase)Development"),
              "Review tracked Development contents before adopting project storage")
        check(command(root, "check-ignore", "--", "Development/", optional=True),
              "Add /Development/ to the project .gitignore before using project storage")
    return area


def uses_project_storage(r):
    cfg = inside(r, CONFIG)
    return cfg.is_file() and read(cfg).get("storage") == "project"


def project_walk(r, history=False, worktree=False):
    local = uses_project_storage(r)
    if local:
        project_area(r)
    return walk(r, history, worktree, local)


def destination(r, dest):
    p = writable(dest)
    if p.is_relative_to(r):
        area = project_area(r)
        check(any(p.parent == area / k for k in ("Sandbox", "Worktrees")),
              "Choose a fresh direct child of Development/Sandbox or Development/Worktrees")
        return p
    return outside(p, r)


def walk(r, history=False, worktree=False, skip_storage=False):
    files = {}
    blocked = []

    def visit(d):
        for p in sorted(d.iterdir()):
            n = p.relative_to(r).as_posix()
            if link(p):
                blocked.append(n)
                continue
            if skip_storage and d == r and p.name.casefold() == "development":
                check(p.name == "Development" and p.is_dir(), "Review conflicting Development path")
                continue
            if p.name.lower() == ".git":
                if d == r and p.is_file() and worktree:
                    continue
                if d != r or p.is_file():
                    blocked.append(n)
                    continue
                if not history:
                    continue
            if p.is_dir():
                if d != r or p.name != ".git":
                    if os.path.lexists(p / ".git"):
                        blocked.append(n)
                        continue
                visit(p)
            elif p.is_file():
                files[rel(n)] = sha(p)
            else:
                blocked.append(n)

    visit(r)
    check(len({n.casefold() for n in files}) == len(files), "Case collision")
    return files, blocked


def linked_checkout(r):
    if not inside(r, ".git").is_file():
        return False
    check(
        Path(command(r, "rev-parse", "--show-toplevel")).resolve() == r.resolve(),
        "Wrong checkout",
    )
    check(
        command(r, "rev-parse", "--git-dir")
        != command(r, "rev-parse", "--git-common-dir"),
        "External Git directory needs separate review",
    )
    return True


def pack(r, files, out):
    safe(out).parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "x", compression=zipfile.ZIP_DEFLATED) as z:
        for n in sorted(files):
            z.write(inside(r, n), n)
    unpack(out, files)


def unpack(zp, files, dest=None):
    check(len({rel(n).casefold() for n in files}) == len(files), "Duplicate paths")
    with zipfile.ZipFile(safe(zp)) as z:
        check(sorted(z.namelist()) == sorted(files), "Archive inventory mismatch")
        if dest:
            safe(dest).mkdir(parents=True, exist_ok=False)
        for n, h in files.items():
            with z.open(n) as src:
                if dest:
                    p = inside(dest, n)
                    p.parent.mkdir(parents=True, exist_ok=True)
                    with p.open("xb") as dst:
                        shutil.copyfileobj(src, dst)
                    got = sha(p)
                else:
                    got = hashlib.file_digest(src, "sha256").hexdigest()
            check(got == h, f"Corrupt entry {n}")


def drill(zp, files):
    with tempfile.TemporaryDirectory(prefix="pm-recovery-") as tmp:
        unpack(zp, files, Path(tmp) / "restore")


def version(v):
    match = re.fullmatch(
        r"((?:0|[1-9]\d*)(?:\.(?:0|[1-9]\d*)){2,3})(?:-(dev|alpha|beta|prerelease|rc)\.([1-9]\d*))?",
        v,
    )
    check(match, f"Invalid version {v}")
    base, ch, i = match.groups()
    return tuple(map(int, base.split("."))), ch or "stable", int(i or 0)


def order(v):
    nums, ch, i = version(v)
    return (nums, ["dev", "alpha", "beta", "prerelease", "rc", "stable"].index(ch), i)


def field(r, key, new=None):
    n, _, prop = key.partition("#")
    check(".git" not in n.lower().split("/") and not secret(n), "Unsafe version source")
    p = inside(r, n)
    t = p.read_bytes().decode("utf8")
    if prop:
        if n.endswith(".json"):
            obj = json.loads(t)
            old = obj[prop]
            if new:
                pattern = (
                    r'("' + re.escape(prop) + r'"\s*:\s*")' + re.escape(old) + r'"'
                )
                check(len(re.findall(pattern, t)) == 1, "Ambiguous JSON version field")
                t = re.sub(pattern, lambda m: m[1] + new + '"', t)
                obj[prop] = new
                check(json.loads(t) == obj, "Unexpected JSON edit")
        else:
            check(re.fullmatch(r"\w+", prop), "Invalid XML field")
            pat = f"<{prop}>([^<]+)</{prop}>"
            (old,) = re.findall(pat, t)
            if new:
                t = re.sub(pat, f"<{prop}>{new}</{prop}>", t)
    else:
        old = t.strip()
        if new:
            t = t.replace(old, new, 1)
    if new:
        version(new)
        tmp = p.with_name("." + uid())
        create(tmp, t)
        os.replace(tmp, p)
    return old


def current(r, c):
    v = field(r, c["versionSource"])
    version(v)
    for k in c.get("mirrors", []):
        check(field(r, k) == v, f"Version mismatch {k}")
    return v


def config(r):
    p = inside(r, CONFIG)
    c = read(p if p.exists() else T / "maintenance.json")
    if not p.exists():
        c["id"] = "legacy-" + digest(str(r).casefold().encode())[:16]
    check(
        re.fullmatch("[A-Za-z0-9_-]{1,100}", c["id"]) and rel(c["id"]),
        "Invalid project ID",
    )
    return c


def storage(a, c, kind):
    if not any((a.store, a.backups, a.sandbox, a.releases)):
        check(uses_project_storage(a.root),
              "Review Development and adopt project storage first or select an explicit legacy store")
        return writable(project_area(a.root) / kind.capitalize())
    base = getattr(a, kind, None) or os.getenv("PM_" + kind.upper())
    if base:
        root = Path(base)
    else:
        root = (
            Path(a.store or os.getenv("PM_STORE") or Path.home() / "ProjectMaintainer")
            / kind.capitalize()
        )
    check(root.is_absolute(), "Supply absolute storage paths")
    p = outside(root / c["id"], a.root)
    for parent in (p, *p.parents):
        check(not os.path.lexists(parent / ".git"), "Storage inside repository")
    return p


class StepFailure(ValueError):
    pass


def run_steps(r, c, steps, v, action="build", publication=None):
    results = []
    nums, ch, i = version(v)
    for step in steps:
        cmd = c.get("commands", {}).get(step)
        if not cmd:
            results.append([step, "skipped"])
            continue
        check(
            isinstance(cmd, list) and all(isinstance(x, str) for x in cmd),
            "Commands must be argument arrays",
        )
        argv = [
            x.format(
                python=sys.executable,
                version=v,
                channel=("dev" if action == "development" else action) if publication else ch,
                iteration=publication["iteration"] if publication else i,
                display=publication["display"] if publication else v,
                identifier=publication["identifier"] if publication else v,
                action=action,
                root=str(r),
                numeric=".".join(map(str, nums)),
            )
            for x in cmd
        ]
        proc = subprocess.run(
            argv,
            cwd=r,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env={
                **os.environ,
                "PYTHONDONTWRITEBYTECODE": "1",
                "GIT_CEILING_DIRECTORIES": str(r.parent),
            },
            stdin=subprocess.DEVNULL,
        )
        if proc.returncode:
            error = StepFailure(
                f"{step} failed ({proc.returncode}) in {r}: "
                + proc.stdout.decode(errors="replace")[-1500:]
            )
            error.code = proc.returncode
            raise error
        results.append([step, "passed", digest(proc.stdout)])
    return results
