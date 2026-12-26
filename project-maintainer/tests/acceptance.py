"""Local disposable acceptance run. No project, remote or installed Git configuration required."""

from datetime import date
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.dont_write_bytecode = True
PM = Path(__file__).resolve().parents[1] / "scripts/pm.py"
sys.path.insert(0, str(PM.parent))
from core import encode, order, read, walk
from release import public_ok

SCRIPT = """from pathlib import Path
import zipfile,sys
import src
p=Path('dist');p.mkdir(exist_ok=True)
with zipfile.ZipFile(p/'app.zip','w') as z:z.writestr('app.txt',src.value)
"""


def put(p, data):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(data, encoding="utf8")


def notes(root, target, description):
    heading = f"[{target}] - {date.today()}"
    log = root / "CHANGELOG.md"
    before = log.read_text(encoding="utf8")
    put(log, before.replace("# Changelog\n", f"# Changelog\n\n## {heading}\n\n- {description}\n", 1))
    put(root / "docs/releases" / f"{target}.md", f"# {target} - {date.today()}\n\n{description}\n")


class Acceptance(unittest.TestCase):
    evidence = {"modes": set(), "sealed": [], "shells": [], "failedAsExpected": 0}

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="PM test spaces ")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.root = self.base / "Projects" / "Demo Project"
        self.store = self.base / "Private Store"
        self.env = {
            **os.environ,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        for k in list(self.env):
            if k.startswith("PM_") or k in (
                "GIT_DIR",
                "GIT_WORK_TREE",
                "GIT_INDEX_FILE",
            ):
                del self.env[k]

    def pm(self, mode, *args, r=None, fail=False, shell=None):
        cmd = [
            sys.executable,
            "-B",
            str(PM),
            mode,
            str(r or self.root),
            "--store",
            str(self.store),
            "--json",
            "--no-pause",
            *map(str, args),
        ]
        if shell == "cmd":
            cmd = 'cmd.exe /d /s /c "' + subprocess.list2cmdline(cmd) + '"'
        if shell == "ps":
            cmd = [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "& " + " ".join("'" + x.replace("'", "''") + "'" for x in cmd),
            ]
        proc = subprocess.run(
            cmd, cwd=self.base, env=self.env, capture_output=True, text=True
        )
        self.assertEqual(
            proc.returncode != 0, fail, (cmd, proc.stdout[:300], proc.stderr[:800])
        )
        self.assertNotIn("\x1b", proc.stdout)
        result = json.loads(proc.stderr if fail else proc.stdout)
        self.evidence["modes"].add(mode)
        if shell:
            self.evidence["shells"].append(shell)
        if fail:
            self.evidence["failedAsExpected"] += 1
        elif mode == "release" and result.get("results"):
            folder = Path(result["archive"])
            info = read(folder / "private/build-info.json")
            self.evidence["sealed"].append(
                dict(
                    case=self._testMethodName,
                    version=info["version"],
                    commit=info["commit"],
                    build=info["build"],
                    validation=read(folder / "private/validation.json"),
                    checksums=(folder / "SHA256SUMS.txt").read_text(),
                )
            )
        elif mode == "migrate" and result.get("verified"):
            self.evidence["migration"] = {
                k: result[k]
                for k in (
                    "plan",
                    "status",
                    "duplicates",
                    "ignored",
                    "relocatedBytes",
                    "reclaimedBytes",
                    "repeatChanges",
                    "verified",
                )
            }
        return result

    def git(self, *args, r=None):
        return subprocess.check_output(
            [
                "git",
                "-C",
                str(r or self.root),
                "-c",
                "user.name=Fixture",
                "-c",
                "user.email=fixture@localhost",
                *args,
            ],
            env=self.env,
            stderr=subprocess.PIPE,
            text=True,
        ).strip()

    def commit(self, label, r=None):
        self.git("add", "--all", r=r)
        self.git("commit", "-m", label, r=r)

    def seed(self, v="1.0.1"):
        r = self.root
        self.pm(
            "init", "--profile", "python", "--version", v, "--id", "sample", "--apply"
        )
        p = r / "config/maintenance.json"
        c = read(p)
        c.update(
            public=["dist/app.zip"],
            zipContents={"dist/app.zip": ["app.txt"]},
            disposable=["build/old.tmp"],
        )
        c["archive"]["pins"] = ["1.1.0-dev.9"]
        c["commands"].update(
            build=["{python}", "build_release.py"],
            prep=["{python}", "prep.py"],
            validate=["{python}", "validate.py"],
        )
        put(p, encode(c))
        put(r / "build_release.py", SCRIPT)
        put(r / "prep.py", "print('prep')\n")
        put(r / "push.py", "raise RuntimeError('never run push')\n")
        put(
            r / "validate.py",
            "import zipfile,src\nassert zipfile.ZipFile('dist/app.zip').read('app.txt').decode()==src.value\n",
        )
        put(r / "src/__init__.py", "value='original'\n")
        notes(r, v, "Initial release")

    def test_profiles(self):
        for profile in ["generic", "python", "node", "dotnet", "web"]:
            r = self.base / profile
            self.pm("init", "--profile", profile, r=r)
            self.assertFalse(r.exists())
            self.pm("init", "--profile", profile, "--apply", r=r)
            put(r / "README.md", "custom\n")
            before = walk(r)
            self.pm("init", "--apply", r=r)
            self.assertEqual(before, walk(r))
            self.assertEqual(self.pm("verify", r=r)["version"], "0.1.0")

    def test_legacy(self):
        self.seed()
        r = self.root
        self.git("init", "-b", "main")
        put(r / ".gitignore", "*\n!/.gitignore\n!/src/\n!/src/*.py\n")
        put(r / "HOW_TO_BUILD.txt", "instructions")
        put(r / "icon_final.png", "icon")
        put(r / "old.zip", "unknown old release")
        put(r / "other/old.zip", "unknown old release")
        put(r / "build/old.tmp", "output")
        put(r / "hidden.py", "ignored")
        self.commit("baseline")
        put(r / "src/__init__.py", "staged")
        self.git("add", "src/__init__.py")
        put(r / "src/__init__.py", "unstaged")
        put(r / "src/new.py", "edit")
        nested = r / "nested"
        nested.mkdir()
        self.git("init", r=nested)
        if os.name == "nt":
            import _winapi

            _winapi.CreateJunction(
                str(self.base / "outside")
                if (self.base / "outside").exists()
                else str(nested),
                str(r / "junction"),
            )
        else:
            (r / "junction").symlink_to(nested)
        before = walk(r, True)
        audit = self.pm("audit")
        self.assertEqual(before, walk(r, True))
        self.assertEqual(set(audit["blocked"]), {"junction", "nested"})
        self.assertIn("hidden.py", audit["ignored"])
        self.assertIn("src/new.py", audit["untracked"])
        self.assertTrue(audit["duplicates"])
        self.pm("backup", "--apply", fail=True)
        if os.name == "nt":
            (r / "junction").rmdir()
        else:
            (r / "junction").unlink()
        nested.rename(self.base / "nested")
        plan = self.pm("organize")
        dest = self.base / "candidate"
        put(r / "HOW_TO_BUILD.txt", "newer")
        self.pm(
            "migrate",
            "--approve",
            plan["approval"],
            "--apply",
            "--destination",
            dest,
            fail=True,
        )
        self.assertFalse(dest.exists())
        plan = self.pm("plan")
        before = walk(r, True)
        res = self.pm(
            "migrate", "--approve", plan["approval"], "--apply", "--destination", dest
        )
        self.assertEqual(res["repeatChanges"], 0)
        self.assertEqual(walk(r, True), before)
        self.assertEqual((dest / "docs/development/BUILD.md").read_text(), "newer")
        self.assertEqual((dest / "assets/icons/app.png").read_text(), "icon")
        self.assertEqual(self.pm("organize", "--apply", r=dest)["relocatedBytes"], 0)
        back = self.pm("backup", "--apply")["checkpoint"]
        self.assertEqual(back, self.pm("backup", "--apply")["checkpoint"])
        self.pm("verify", "--checkpoint", back)
        recovered = self.base / "recovered"
        self.pm(
            "rollback",
            "--checkpoint",
            res["checkpoint"],
            "--destination",
            recovered,
            "--apply",
        )
        self.assertEqual(walk(recovered, True), before)
        self.assertEqual(self.git("show", ":src/__init__.py", r=recovered), "staged")
        clean = self.pm("clean")
        target = self.base / "clean"
        self.pm(
            "clean", "--apply", "--approve", clean["approval"], "--destination", target
        )
        self.assertFalse((target / "build/old.tmp").exists())
        self.assertTrue((target / "old.zip").exists())
        self.assertEqual(before, walk(r, True))
        self.assertEqual(self.pm("clean", r=target)["relocatedBytes"], 0)
        journal = self.base / "status.pm-batch.json"
        for i in range(2):
            self.assertIn(r.name, self.pm("batch", "--journal", journal, r=r.parent))
        with (Path(back) / "state.zip").open("ab") as f:
            f.write(b"corrupt")
        self.pm("verify", "--checkpoint", back, fail=True)

    def test_shells(self):
        self.seed()
        for shell in ["cmd", "ps"] if os.name == "nt" else [None]:
            self.assertEqual(
                self.pm("build", "--apply", "--reviewed", shell=shell)["results"][1][1],
                "passed",
            )
        self.pm("prep", "--apply", "--reviewed")
        self.pm("build", "--apply", fail=True)

    def issue(self, v, *args, r=None, fail=False):
        return self.pm(
            "release",
            "--apply",
            "--reviewed",
            "--version",
            v,
            "--activate",
            *args,
            r=r,
            fail=fail,
        )

    def test_channels(self):
        self.seed()
        r = self.root
        self.git("init", "-b", "main")
        self.commit("stable")
        self.git("tag", "v1.0.1")
        self.pm("release", "--dry-run")
        stable = self.issue("1.0.1")
        folder = Path(stable["archive"])
        before = walk(folder)
        pointer = Path(stable["pointer"])
        old = pointer.read_bytes()
        self.issue("1.0.1", fail=True)
        self.assertEqual(
            set(walk(folder / "public")[0]),
            {"app.zip", "manifest.json", "SHA256SUMS.txt", "RELEASE_NOTES.md"},
        )
        for bad in [
            "private/Source.zip",
            "docs/guide.txt",
            ".env",
            "backup.zip",
            "src/code.cs",
            "app.pdb",
        ]:
            with self.assertRaises(ValueError):
                public_ok(bad)
        for v in ["1.1.0-dev.9", "1.1.0-dev.10", "1.1.0-alpha.1", "1.1.0-beta.2"]:
            put(r / "VERSION", v)
            notes(r, v, "Preview")
            put(r / "src/__init__.py", "value='unfinished'\n")
            self.commit(v)
            beta = Path(self.issue(v)["pointer"])
            self.assertEqual(pointer.read_bytes(), old)
        put(r / "dirty.txt", "do not lose")
        dirty = walk(r)
        b = beta.read_bytes()
        fix = self.base / "hotfix"
        self.pm("hotfix", "--version", "1.0.1", "--destination", fix, "--apply")
        self.assertNotIn("unfinished", (fix / "src/__init__.py").read_text())
        self.pm("version", "--approve", "1.0.1", "--version", "1.0.2", "--apply", r=fix)
        put(fix / "src/__init__.py", "value='fixed'\n")
        notes(fix, "1.0.2", "Fix")
        put(
            fix / "tests/test_fix.py",
            "import src,unittest\nclass Test(unittest.TestCase):\n def test_fix(self): self.assertIn('fixed',src.value)\n",
        )
        self.issue("1.0.2", "--simulate-failure", r=fix, fail=True)
        self.assertEqual(pointer.read_bytes(), old)
        self.issue("1.0.2", "--resume", r=fix)
        self.assertEqual(read(pointer)["version"], "1.0.2")
        self.assertEqual(beta.read_bytes(), b)
        self.assertEqual(walk(folder), before)
        self.assertEqual(walk(r), dirty)
        self.assertEqual(
            zipfile.ZipFile(folder.parent / "v1.0.2/public/app.zip").read("app.txt"),
            b"fixed",
        )
        (r / "dirty.txt").rename(self.base / "saved")
        shutil.copyfile(fix / "tests/test_fix.py", r / "tests/test_fix.py")
        for v in ("1.1.0-beta.3", "1.1.0-rc.1"):
            put(r / "src/__init__.py", "value='unfinished fixed'\n")
            put(r / "VERSION", v)
            notes(r, v, "New build")
            self.commit(v)
            self.issue(v)
        self.assertEqual(read(beta)["version"], "1.1.0-beta.3")

        def simulated_client(channel="stable", grants=()):
            if channel != "stable" and channel not in grants:
                raise PermissionError(channel)
            return read(pointer.parent / (channel + ".json"))["version"]

        self.assertEqual(simulated_client(), "1.0.2")
        with self.assertRaises(PermissionError):
            simulated_client("beta")
        self.assertEqual(simulated_client("beta", ["beta"]), "1.1.0-beta.3")
        retention = self.pm(
            "maintain", "--replica", self.base / "unavailable", "--apply"
        )
        self.assertIn("failed", retention["independent"].values())
        self.assertTrue(
            {"1.1.0-dev.9", "1.1.0-beta.3", "1.0.1", "1.0.2"}
            <= {x["version"] for x in retention["retentionPreview"] if x["protected"]}
        )
        blank = self.base / "empty"
        blank.mkdir()
        restored = self.base / "restored"
        self.pm(
            "restore",
            "--version",
            "1.0.1",
            "--id",
            "sample",
            "--apply",
            "--destination",
            restored,
            r=blank,
        )
        built = self.pm("build", "--apply", "--reviewed", r=restored)
        self.assertEqual(
            zipfile.ZipFile(Path(built["stage"]) / "work/dist/app.zip").namelist(),
            zipfile.ZipFile(folder / "public/app.zip").namelist(),
        )
        self.pm("verify", "--version", "1.0.1")
        put(folder / "public/app.zip", "tamper")
        self.pm("verify", "--version", "1.0.1", fail=True)

    def test_adopt_and_boundaries(self):
        r = self.root
        put(r / "VERSION", "1.0.0")
        put(r / "AGENTS.md", "keep this")
        put(r / "push.py", "raise SystemExit(99)")
        put(r / "package-lock.json", "{}")
        put(r / "requirements.txt", "fastapi==0.90.0")
        put(r / "HOW_TO_BUILD.txt", "draft")
        put(r / "README.md", "See HOW_TO_BUILD.txt")
        before = walk(r)
        self.pm("init", "--id", "older", "--adopt")
        self.assertEqual(walk(r), before)
        data = self.pm("init", "--id", "older", "--adopt", "--apply")
        self.assertIn("push.py", data["scriptCandidates"]["push"])
        self.assertEqual((r / "AGENTS.md").read_text(), "keep this")
        self.assertIn("fastapi", self.pm("audit")["frameworks"])
        self.assertIn("No eligible", self.pm("organize", "--apply")["outcome"])
        bad = self.base / "bad.json"
        put(bad, encode({"HOW_TO_BUILD.txt": "../escape"}))
        self.pm("migrate", "--map", bad, fail=True)
        self.pm("backup", "--apply", "--backups", r / "local", fail=True)
        put(r / "xapr/settings.xml", "private inputs")
        self.pm("backup", "--apply", fail=True)
        back = self.pm("backup", "--apply", "--private")["checkpoint"]
        self.pm(
            "restore",
            "--checkpoint",
            back,
            "--destination",
            self.base / "restored",
            "--apply",
        )
        self.assertEqual(walk(r), walk(self.base / "restored"))

    def test_git_worktree(self):
        self.seed()
        self.git("init", "-b", "main")
        self.commit("clean")
        self.git("tag", "v1.0.1")
        self.issue("1.0.1")
        fix = self.base / "fix repo"
        self.pm(
            "hotfix",
            "--version",
            "1.0.1",
            "--worktree",
            "--apply",
            "--destination",
            fix,
        )
        self.assertEqual(self.git("branch", "--show-current", r=fix), "hotfix/1.0.2")
        put(fix / "VERSION", "1.0.2")
        notes(fix, "1.0.2", "Patch")
        self.commit("patch", r=fix)
        self.issue("1.0.2", r=fix)
        self.assertEqual(self.git("branch", "--show-current"), "main")
        self.assertEqual((self.root / "VERSION").read_text().strip(), "1.0.1")

    def test_failed_build(self):
        self.seed()
        put(self.root / "build_release.py", "raise SystemExit(17)")
        proc = subprocess.run(
            [
                sys.executable,
                "-B",
                str(PM),
                "build",
                str(self.root),
                "--apply",
                "--reviewed",
                "--store",
                str(self.store),
            ],
            env=self.env,
            capture_output=True,
        )
        self.assertEqual(proc.returncode, 17)
        self.assertFalse((self.store / "Releases").exists())

    def test_release_isolation(self):
        self.seed()
        r = self.root
        self.git("init", "-b", "main")
        self.commit("base")
        put(r / "untracked.txt", "new")
        self.issue("1.0.1", fail=True)
        self.assertFalse(self.store.exists())
        self.commit("review")
        put(
            r / "build_release.py",
            SCRIPT.replace(
                "z.writestr('app.txt',src.value)",
                "z.writestr('app.txt',src.value);z.writestr('.env','not a real secret')",
            ),
        )
        self.commit("bad package")
        self.issue("1.0.1", fail=True)
        self.assertFalse((self.store / "Releases/sample/stable/v1.0.1").exists())
        put(r / "build_release.py", SCRIPT)
        self.commit("clean package")
        sealed = self.pm("release", "--apply", "--reviewed")
        self.assertFalse(
            (self.store / "Releases/sample/manifests/stable.json").exists()
        )
        self.assertEqual(
            read(Path(sealed["archive"]) / "private/build-info.json")["commit"],
            self.git("rev-parse", "HEAD"),
        )

    def test_numeric(self):
        self.assertLess(order("1.2.0-dev.10"), order("1.2.0-alpha.1"))
        self.assertLess(order("1.2.0-beta.9"), order("1.2.0-beta.10"))
        self.seed("0.0.1.1")
        for i, suffix in enumerate(["-dev.1", "-alpha.1", "-beta.1", "-rc.1", ""], 1):
            num = f"0.0.1.{i}"
            v = num + suffix
            put(self.root / "VERSION", num)
            notes(self.root, v, "Release")
            self.issue(v)
            if i == 1:
                self.issue(num + "-alpha.1", fail=True)
        self.assertLess(order("0.0.1.9"), order("0.0.1.10"))


    def test_manual_handoff(self):
        from core import sha
        root = self.root
        folder = root / "Development/Prep/public"
        path = root / "Development/Reviews/transfer.json"
        mirror = self.base / "Downloaded copies"
        folder.mkdir(parents=True)
        mirror.mkdir()
        archive = folder / "Example Pack.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("Examples/demo.txt", "example")
            z.writestr("LICENSE.txt", "fixture")
        put(folder / "Local review.html", "private")
        put(folder / "SHA256SUMS.txt", "local reference")
        other = folder / "Extra.bin"
        put(other, "hold")
        approved = dict(sha256=sha(archive), rights="cleared")
        plan = dict(folder="Development/Prep/public", destination="/public/downloads/",
                    files={archive.name: approved, other.name: dict(sha256=sha(other))})
        put(path, encode(plan))
        before = walk(root, history=True)
        args = ("--map", path, "--mirror", mirror)
        result = self.pm("handoff", *args, "--dry-run")
        self.assertEqual(walk(root, history=True), before)
        self.assertEqual(list(result["upload"]), [archive.name])
        self.assertEqual(result["upload"][archive.name]["members"], 2)
        self.assertEqual(result["copyComparison"], {archive.name: "missing"})
        self.assertEqual(list(result["held"]), [other.name])
        self.assertIn("Local review.html", result["localTree"])
        for excluded in ("Local review.html", "SHA256SUMS.txt", other.name):
            self.assertNotIn(excluded, result["destinationTree"])
        self.assertIn(archive.name, result["destinationTree"])
        copy = mirror / archive.name
        put(copy, "different")
        self.assertEqual(self.pm("handoff", *args)["copyComparison"][archive.name], "different")
        shutil.copyfile(archive, copy)
        self.assertEqual(self.pm("handoff", *args)["copyComparison"][archive.name], "match")
        self.pm("handoff", *args, "--apply", fail=True)
        self.pm("handoff", "--map", path, "--mirror", folder, fail=True)
        self.assertEqual(walk(root, history=True), before)
        for changed in (dict(destination="/../"), dict(destination="https://example.invalid/"),
                        dict(folder="../outside"), dict(files={archive.name.lower(): approved}),
                        dict(files={archive.name: approved, archive.name.lower(): approved}),
                        dict(files={"../Example Pack.zip": approved}),
                        dict(files={"Local review.html": dict(sha256=sha(folder / "Local review.html"), rights="cleared")}),
                        dict(files={archive.name: dict(approved, rights="free")}),
                        dict(files={archive.name: dict(approved, sha256="0"*64)})):
            put(path, encode({**plan, **changed}))
            self.pm("handoff", *args, fail=True)
        put(path, '{"files": {}, "files": {}, "folder": "dist", "destination": "/"}')
        self.assertIn("Duplicate", self.pm("handoff", *args, fail=True)["error"])
        for member in ("../escape", "xapr/profile.txt", "changes.diff", "Development/Notes.txt",
                       "another.zip", "private/data.txt", "credentials.json"):
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr(member, "sample")
            approved["sha256"] = sha(archive)
            put(path, encode(plan))
            self.pm("handoff", *args, fail=True)

    def test_prep_download_inventory(self):
        self.seed()
        out = self.pm("prep", "--reviewed", "--apply")
        self.assertEqual(out["notPrepared"], ["dist/app.zip"])
        self.assertFalse(out["prepared"])
        self.assertIn("dist/app.zip", (Path(out["stage"]) / "review.html").read_text(encoding="utf8"))
        put(self.root / "prep.py", SCRIPT)
        ready = self.pm("prep", "--reviewed", "--apply")
        self.assertFalse(ready["notPrepared"])
        self.assertEqual(list(ready["prepared"]), ["dist/app.zip"])
        put(self.root / "prep.py", SCRIPT.replace("app.txt", "old-file.txt"))
        self.assertIn("inventory mismatch", self.pm("prep", "--reviewed", "--apply", fail=True)["error"])

    def test_release_text_and_links(self):
        self.seed()
        r = self.root
        log = r / "CHANGELOG.md"
        original = log.read_text()
        from datetime import timedelta
        past = str(date.today() - timedelta(days=1))
        for invalid in ("## [Unreleased]", "## [1.0.1] - 2025-02-29",
                        "## [1.0.1] - " + str(date.today() + timedelta(days=1)),
                        "## [1.0.2] - " + past):
            put(log, "# Changelog\n\n" + invalid + "\n\n- Changes\n")
            for action in ("development", "stable"):
                err = self.pm("prep", "--action", action, "--apply", "--reviewed", fail=True)
                self.assertIn("RELEASE BLOCKED", err["error"])
                self.assertIn(str(log) + ":3", err["error"])
                self.assertIn("Section: " + invalid, err["error"])
        self.assertFalse(self.store.exists())
        put(log, original + "\n## [1.0.0] - 2020-01-01\n\nUnpublished\n")
        self.assertIn("1.0.0", self.pm("prep", fail=True)["error"])
        put(log, original.replace(str(date.today()), past))
        self.assertIn("today", self.pm("prep", "--action", "stable", fail=True)["error"])
        put(log, original)
        extra = r / "docs/ChangeLog.md"
        put(extra, "## [Unreleased]\n")
        self.assertIn(str(extra), self.pm("prep", fail=True)["error"])
        put(extra, original)
        result = self.pm("prep", "--action", "stable", "--apply", "--reviewed")
        self.assertEqual(result["selection"]["delivery"], "local")
        self.assertEqual(result["folder"], (Path(result["stage"]) / "work").as_uri() + "/")
        self.assertTrue((Path(result["stage"]) / "review.html").is_file())
        self.assertIn("%20", result["review"])
        self.pm("prep", "--menu", fail=True)
        put(r / "docs/releases/1.0.1.md", "Unreleased")
        self.assertIn("1.0.1.md", self.pm("release", fail=True)["error"])

    def test_menu_and_error_display(self):
        from unittest.mock import patch
        from contextlib import redirect_stdout
        from io import StringIO
        from pm import main
        self.seed()
        put(self.root / "CHANGELOG.md", "## [Unreleased]\n")
        class Terminal(StringIO):
            def isatty(self):
                return True
        args = ["pm.py", "prep", str(self.root), "--menu", "--store", str(self.store)]
        for answer, code, color in [("q", 130, "38;5;208"), ("s", 1, "91")]:
            with patch.object(sys, "argv", args), patch.object(sys, "stdin", Terminal(answer+"\n\n")),                     patch.object(sys, "stderr", Terminal()), redirect_stdout(Terminal()) as out:
                self.assertEqual(main(), code)
                self.assertIn("\033[" + color + "m", out.getvalue())
                self.assertIn("Press Enter to exit...", out.getvalue())
                if code == 1:
                    self.assertIn("CHANGELOG.md:1", out.getvalue())

    def test_staged_report(self):
        self.seed()
        r = self.root
        self.git("init", "-b", "test")
        self.commit("base")
        put(r / "README.md", "stage one\n")
        self.git("add", "README.md")
        put(r / "README.md", "work two\n")
        put(r / "untracked.txt", "<script>example</script>\n")
        before = self.git("ls-files", "--stage")
        result = self.pm("prep", "--apply", "--reviewed")
        page = (Path(result["stage"]) / "review.html").read_text(encoding="utf8")
        for value in ("stage one", "work two", "untracked.txt", "&lt;script&gt;example"):
            self.assertIn(value, page)
        self.assertEqual(before, self.git("ls-files", "--stage"))

    def local(self, mode, *args, fail=False, r=None):
        proc = subprocess.run([sys.executable, "-B", str(PM), mode, str(r or self.root),
                               "--json", "--no-pause", *map(str, args)],
                              env=self.env, cwd=self.base, capture_output=True, text=True)
        self.assertEqual(bool(proc.returncode), fail, proc.stderr[:800])
        return json.loads(proc.stderr if fail else proc.stdout)

    def test_project_store(self):
        self.seed()
        self.git("init", "-b", "testing")
        self.commit("initial")
        self.git("tag", "v1.0.1")
        r = self.root
        dev = r / "Development"
        args = ("--apply", "--reviewed")
        backup = self.local("backup", "--apply")
        self.assertTrue(Path(backup["checkpoint"]).is_relative_to(dev / "Backups"))
        self.assertEqual(self.local("backup", "--apply"), backup)
        put(dev / "Sandbox/other/.git/data", "nested test")
        prep = self.local("prep", *args)
        self.assertEqual(Path(prep["stage"]), dev / "Prep")
        self.assertTrue(all(not k.startswith("Development/") for k in prep["inputs"]))
        self.local("build", *args)
        self.assertTrue((dev / "Prep/work/dist/app.zip").exists())
        self.local("prep", *args)
        self.assertFalse((dev / "Prep/work/dist/app.zip").exists())
        self.assertEqual([p.name for p in (dev / "Sandbox").iterdir()], ["other"])
        self.assertFalse((dev / "Releases").exists())
        self.assertEqual(self.local("backup", "--apply"), backup)
        result = self.local("release", "--activate", *args)
        self.assertTrue((dev / "Prep/public/app.zip").is_file())
        self.assertFalse(list((dev / "Releases").rglob("*.zip")))
        self.assertFalse(list((dev / "Releases").rglob("*.exe")))
        self.local("verify", "--version", "1.0.1")
        restore = dev / "Sandbox/restored"
        self.local("restore", "--version", "1.0.1", "--destination", restore, "--apply")
        self.assertEqual((restore / "VERSION").read_text().strip(),"1.0.1")
        self.assertFalse((restore / "Development").exists())
        self.local("prep", "--action", "next", *args, "--approve", "1.0.1")
        self.assertEqual((r / "VERSION").read_text().strip(), "1.0.2")
        self.assertFalse(self.local("history")["pruning"])
        put(dev / "Prep/new-file", "keep")
        self.local("build", *args, fail=True)
        self.assertTrue((dev / "Prep/new-file").exists())

    def test_project_history(self):
        from core import sha
        from project_storage import capture, records, validate
        self.seed()
        root = self.root
        area = root / "Development"
        files = {"VERSION": sha(root / "VERSION")}
        for action in ("development", "prerelease", "stable"):
            for i in range(7):
                plan = dict(build=f"{action}-{i}", version="1.0.1", route={"action": action}, source=files)
                path = capture(root, plan, dict(head=None, files=files))
                if i < 6:
                    put(path.with_suffix(".verified"), sha(path))
                os.utime(path, (10000+i, 10000+i))
        store = area / "Releases"
        rows = records(store)
        self.assertEqual(len(rows), 21)
        self.assertEqual(sum(x["recent"] for x in rows), 15)
        self.assertEqual(sum(x["verified"] for x in rows), 18)
        self.assertEqual(len(list((store / "objects").glob("*/*"))), 1)
        for bad in ("Development/Prep/a", "src/Backups/b", "build.exe", "xapr/plan", "../file"):
            self.assertRaises(ValueError, validate, {bad: files["VERSION"]})
        dest = area / "Sandbox/source"
        self.local("history", "--apply", "--version", "stable-6", "--destination", dest, fail=True)
        self.local("history", "--apply", "--version", "stable-0", "--destination", dest)
        self.assertEqual(walk(dest)[0], files)
        p = store / "pushed/stable/stable-0.json"
        put(p, p.read_text() + " ")
        self.local("history", fail=True)

    def test_unconfigured_storage(self):
        put(self.root / "Development/important.txt", "keep")
        self.local("backup", "--apply", fail=True)
        self.assertFalse((self.root / "Development/Backups").exists())
        self.assertIn("Development/important.txt", {x["old"] for x in self.local("audit")["plan"]})

    def test_local_adopt(self):
        put(self.root / "VERSION", "1.2.3")
        self.git("init", "-b", "testing")
        self.local("init", "--adopt", "--id", "legacy", "--apply")
        self.assertIn("/Development/", (self.root / ".gitignore").read_text())
        self.local("backup", "--apply")
        self.assertEqual(self.git("check-ignore", "Development/Backups/test"), "Development/Backups/test")

    def test_source_download_policy(self):
        import hashlib
        self.seed()
        r = self.root
        path = r / "config/maintenance.json"
        c = read(path)
        name = "dist/version.py"
        c["public"].append(name)
        put(path, encode(c))
        self.pm("release", "--dry-run", fail=True)
        c["reviewedSource"] = {name: "0" * 64}
        put(path, encode(c))
        put(r / "build_release.py", SCRIPT + "Path('dist/version.py').write_bytes(b'print(1)')\n")
        self.issue("1.0.1", fail=True)
        c["reviewedSource"][name] = hashlib.sha256(b"print(1)").hexdigest()
        put(path, encode(c))
        self.pm("release", "--dry-run")
        out = Path(self.issue("1.0.1")["archive"])
        self.assertEqual((out / "public/version.py").read_bytes(), b"print(1)")
        self.assertRaises(ValueError, public_ok, "xapr/entry.py", True)

    def test_local_cycle(self):
        self.seed()
        self.issue("1.0.1")
        args = ["--reviewed", "--approve", "1.0.1", "--apply"]
        self.assertEqual(self.pm("prep", "--action", "next")["target"], "1.0.2")
        self.assertEqual(self.pm("prep", "--action", "next", "--bump", "major")["target"], "2.0.0")
        self.pm("prep", "--action", "next", "--bump", "minor", *args)
        self.assertEqual(self.pm("verify")["version"], "1.1.0")
        self.pm("prep", fail=True)
        fix = self.base / "patch tree"
        self.pm("prep", "--action", "hotfix", "--destination", fix, *args)
        self.assertEqual(self.pm("verify", r=fix)["version"], "1.0.2")
        self.assertEqual(self.pm("verify")["version"], "1.1.0")
        self.pm("prep", "--action", "next", *args, fail=True)
        self.pm("verify", "--version", "1.0.1")

    def test_git_cycle(self):
        self.seed()
        self.git("init", "-b", "testing")
        self.commit("base")
        self.git("tag", "v1.0.1")
        self.issue("1.0.1")
        put(self.root / "local.txt", "untouched")
        self.pm("prep", "--action", "next", fail=True)
        fix = self.base / "separate fix"
        self.pm("prep", "--action", "hotfix", "--worktree", "--destination", fix,
                "--reviewed", "--approve", "1.0.1", "--apply")
        self.assertEqual(self.pm("verify", r=fix)["version"], "1.0.2")
        self.assertEqual(self.git("branch", "--show-current", r=fix), "hotfix/1.0.2")
        self.assertEqual((self.root / "local.txt").read_text(), "untouched")
        self.assertEqual(self.pm("verify")["version"], "1.0.1")

    def test_reviewed_publisher(self):
        from actions import route
        from operator_review import guarded_publish
        from core import sha
        from unittest.mock import Mock, patch
        self.seed()
        root = self.root
        cfg = root / "config/maintenance.json"
        c = read(cfg)
        c["publication"] = {"stable": dict(provider="fixture", account="operator",
            destination="example.invalid/project", audience="team", delivery="downloads")}
        put(cfg, encode(c))
        folder = Path(self.issue("1.0.1")["archive"]) / "public"
        expected = route(c, "stable")
        plan = dict(route=expected, version="1.0.1", build=read(folder / "manifest.json")["build"], changes="initial",
                    checks={"tested": True}, remoteBase="empty", downloads=walk(folder)[0],
                    recoverySource=read(folder.parent / "private/build-info.json")["files"])
        identity = dict(expected, writable=True, remoteBase="empty")
        auth = Mock(return_value=identity)
        send = Mock()
        confirm = Mock(return_value=True)
        def push():
            guarded_publish(root, "stable", lambda: plan, auth, send, confirm, public=folder)
        with patch("operator_review.sys.stdin.isatty", return_value=False):
            self.assertRaises(ValueError, push)
        with patch("operator_review.sys.stdin.isatty", return_value=True), \
                patch("operator_review.sys.stdout.isatty", return_value=True), \
                patch("operator_review.sys.stderr.isatty", return_value=True), \
                patch("operator_review.time.sleep") as sleep, patch("builtins.print"):
            for answers in (["no"], ["yes","no"], [EOFError()]):
                with patch("builtins.input", side_effect=answers):
                    self.assertRaises(KeyboardInterrupt, push)
            with patch("builtins.input", return_value="yes"):
                auth.side_effect = [identity, dict(identity, audience="public")]
                self.assertRaises(ValueError, push)
                auth.side_effect = None
                auth.return_value = dict(identity, account="other")
                self.assertRaises(ValueError, push)
                auth.return_value = identity
                send.assert_not_called()
                sleep.reset_mock()
                push()
                self.assertEqual(sleep.call_count, 10)
                send.assert_called_once_with(plan)
                confirm.assert_called_once_with(plan)
                send.reset_mock()
                put(folder / "app.zip", "changed")
                self.assertRaises(ValueError, push)
                send.assert_not_called()

    def test_version_failure_restores_mirrors(self):
        self.seed()
        cfg = self.root / "config/maintenance.json"
        c = read(cfg)
        c["mirrors"] = ["mirror.json#version"]
        put(cfg, encode(c))
        put(self.root / "mirror.json", '{"version":"1.0.1","nested":{"version":"1.0.1"}}')
        old = (self.root / "VERSION").read_bytes()
        self.local("version", "--version", "1.0.2", "--approve", "1.0.1", "--apply", fail=True)
        self.assertEqual((self.root / "VERSION").read_bytes(), old)
        self.assertEqual(self.local("verify")["version"], "1.0.1")

    def test_numbered_downloads(self):
        from operator_review import guarded_publish
        from unittest.mock import Mock, patch
        self.seed()
        root = self.root
        cfg = root / "config/maintenance.json"
        c = read(cfg)
        c["publication"] = {"prerelease": dict(provider="fixture", account="operator",
            destination="example.invalid/project", audience="team", delivery="both")}
        put(cfg, encode(c))
        put(root / "prep.py", SCRIPT)
        def prep():
            return self.local("prep", "--action", "prerelease", "--apply", "--reviewed")
        for number in (1, 2):
            result = prep()
            folder = Path(result["stage"]) / "public"
            label = result["publicationId"]
            self.assertEqual(label["display"], f"1.0.1-prerelease.{number:02d}")
            self.assertEqual(read(folder / "manifest.json")["publicationId"], label)
            expected = result["selection"]
            plan = dict(route=expected, version="1.0.1", build=result["build"], publicationId=label,
                        changes="candidate", checks={"tests": True}, remoteBase="base",
                        tag="v"+label["display"], downloads=walk(folder)[0], source=result["inputs"])
            send = Mock()
            with patch("operator_review.sys.stdin.isatty", return_value=True), \
                    patch("operator_review.sys.stdout.isatty", return_value=True), \
                    patch("operator_review.sys.stderr.isatty", return_value=True), \
                    patch("builtins.print"), patch("operator_review.time.sleep"), \
                    patch("builtins.input", side_effect=["yes","yes"]):
                guarded_publish(root, "prerelease", lambda:plan,
                    lambda:dict(expected, writable=True, remoteBase="base"), send, lambda _:True, public=folder)
            send.assert_called_once_with(plan)
        self.assertEqual((root / "VERSION").read_text().strip(), "1.0.1")

    def test_numbered_pushes(self):
        from actions import route
        from core import sha, order
        from operator_review import guarded_publish
        from release_cycle import identity, bump, propose, choose
        from unittest.mock import Mock, patch
        self.assertEqual(bump("0.0.0.99"), "0.0.0.100")
        self.assertEqual(bump("0.3.0"), "0.3.1")
        self.assertEqual(bump("0.3.1", "minor"), "0.4.0")
        self.assertLess(order("1.0.1-prerelease.9"), order("1.0.1-prerelease.10"))
        self.assertLess(order("1.0.1-prerelease.10"), order("1.0.1"))
        with patch("builtins.print"):
            for reply, target in ((["", "yes"], "1.0.2"), (["P", "yes"], "1.0.2"), (["M", "yes"], "1.1.0"), (["B", "yes"], "2.0.0")):
                with patch("builtins.input", side_effect=reply):
                    self.assertEqual(choose("1.0.1"), target)
            for reply in (["s"], ["q"], ["x"], ["", ""], ["p", "no"], [EOFError()], [KeyboardInterrupt()], ["", EOFError()], ["p", KeyboardInterrupt()]):
                with patch("builtins.input", side_effect=reply):
                    self.assertIsNone(choose("1.0.1"))
        self.seed()
        root = self.root
        cfg = root / "config/maintenance.json"
        c = read(cfg)
        c["publication"] = {k:dict(provider="fixture", account="operator",
            destination="example.invalid/project", audience="internal", delivery="source")
            for k in ("development", "stable")}
        put(cfg, encode(c))
        def preview(action):
            return self.local("prep", "--action", action)["publicationId"]
        action = "development"
        label = preview(action)
        self.assertEqual(label, preview(action))
        self.assertEqual(label["display"], "1.0.1-dev.01")
        self.assertEqual(label["identifier"], "1.0.1-dev.1")
        self.assertEqual(preview("prerelease")["display"], "1.0.1-prerelease.01")
        expected = route(c, action)
        plan = dict(route=expected, version="1.0.1", build="demo", publicationId=label, changes="sample",
                    checks={"tests": True}, remoteBase="base", source={"VERSION":sha(root / "VERSION")})
        sender = Mock()
        def push(verified):
            return guarded_publish(root, action, lambda: plan,
                lambda:dict(expected, writable=True, remoteBase="base"), sender, lambda _: verified)
        with patch("operator_review.sys.stdin.isatty", return_value=True), \
                patch("operator_review.sys.stdout.isatty", return_value=True), \
                patch("operator_review.sys.stderr.isatty", return_value=True), \
                patch("builtins.print"), patch("operator_review.time.sleep"):
            with patch("builtins.input", side_effect=["yes","yes"]):
                self.assertRaises(ValueError, push, False)
            self.local("prep", "--action", action, fail=True)
            with patch("builtins.input", side_effect=["yes","yes"]):
                push(True)
            self.assertRaises(ValueError, push, True)
            self.assertEqual(preview(action)["display"], "1.0.1-dev.02")
            self.assertEqual(preview("prerelease")["iteration"], 1)
            action = "stable"
            expected = route(c, action)
            plan.update(route=expected, build="stable", publicationId=preview(action))
            with patch("builtins.input", side_effect=["yes","yes","p","yes"]):
                result = push(True)
            self.assertEqual(result["target"], "1.0.2")
            self.assertEqual((root/"VERSION").read_text().strip(), "1.0.2")
            self.local("prep", fail=True)
        records = [(identity("1.0.1","prerelease",i), str(i), True) for i in range(1,100)]
        self.assertEqual(propose("1.0.1","prerelease",records)["display"], "1.0.1-prerelease.100")
        self.assertEqual(propose("1.0.2","prerelease",records)["iteration"], 1)

    def test_cycle_progression_and_hotfix(self):
        from release_cycle import identity, next_publication, lifecycle, sequence
        rows = [(identity("1.0.0","stable"),"first",True,False)]
        def next_id(phase, target="1.0.1"):
            return next_publication(target, phase, rows)
        for n in range(1, 139):
            item = next_id("development")
            self.assertEqual(item, next_id("development"))
            self.assertEqual(item["display"], f"1.0.0-dev.{n:02d}")
            rows.append((item,str(n),True,False))
        pre = next_id("prerelease")
        self.assertEqual(pre["display"], "1.0.0-prerelease.01")
        self.assertEqual(pre["identifier"], "1.0.1-prerelease.1")
        rows.append((pre,"tester",False,False))
        self.assertRaises(ValueError, next_id, "development")
        self.assertEqual(next_publication("1.0.1","prerelease",rows,"tester"),pre)
        rows[-1] = (pre,"tester",True,False)
        self.assertRaises(ValueError, next_id, "development")
        rows.append((next_id("stable"),"patch",True,True))
        self.assertRaises(ValueError, next_id, "prerelease")
        self.assertEqual(next_id("prerelease","1.0.2")["display"], "1.0.0-prerelease.02")
        self.assertEqual(sequence("1.0.2", rows)[1]["development"],138)
        rows.append((next_id("stable","1.0.2"),"final",True,False))
        self.assertEqual(next_id("development","1.0.3")["display"], "1.0.2-dev.01")

    def test_preview_and_source_guards(self):
        from operator_review import guarded_publish
        from actions import route
        from core import sha
        from unittest.mock import Mock, patch
        self.seed()
        root = self.root
        cfg = root / "config/maintenance.json"
        c = read(cfg)
        c["publication"] = {"development": dict(provider="fixture", account="operator",
            destination="example.invalid/project", audience="internal", delivery="source")}
        put(cfg, encode(c))
        v = "1.1.0-rc.2"
        put(root / "VERSION", v)
        notes(root, v, "Candidate for testing")
        self.pm("prep", "--action", "stable", fail=True)
        self.pm("prep", "--action", "prerelease", "--reviewed", "--apply")
        expected = route(c, "development")
        plan = dict(route=expected, version=v, build="demo", changes="preview",
                    checks={"tests": True}, remoteBase="base", source={"VERSION":sha(root / "VERSION")})
        identity = dict(expected, writable=True, remoteBase="base")
        send = Mock()
        auth = Mock(return_value=identity)
        def push():
            guarded_publish(root, "development", lambda: plan, auth, send, lambda _: True)
        with patch("operator_review.sys.stdin.isatty", return_value=True), \
                patch("operator_review.sys.stdout.isatty", return_value=True), \
                patch("operator_review.sys.stderr.isatty", return_value=True), \
                patch("builtins.input", return_value="yes"), patch("builtins.print"), \
                patch("operator_review.time.sleep") as sleep:
            push()
            send.assert_called_once_with(plan)
            send.reset_mock()
            sleep.side_effect = lambda _: put(root / "CHANGELOG.md", "## [Unreleased]\n")
            self.assertRaises(ValueError, push)
            auth.reset_mock()
            self.assertRaises(ValueError, push)
            auth.assert_not_called()
            send.assert_not_called()


if __name__ == "__main__":
    report = None
    if "--evidence" in sys.argv:
        index = sys.argv.index("--evidence")
        report = Path(sys.argv[index + 1])
        del sys.argv[index : index + 2]
        if not report.is_absolute() or report.exists():
            raise ValueError("New external absolute JSON path required")
    run = unittest.main(verbosity=2, exit=False)
    if report:
        from core import create, stamp, writable

        data = Acceptance.evidence
        data.update(
            modes=sorted(data["modes"]),
            tests=run.result.testsRun,
            passed=run.result.wasSuccessful(),
            timestamp=stamp(),
            python=sys.version,
            disposable=True,
        )
        create(writable(report), encode(data))
    sys.exit(0 if run.result.wasSuccessful() else 1)
