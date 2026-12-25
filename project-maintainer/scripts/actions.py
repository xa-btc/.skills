"""Local action selection and release planning. No remote access."""
import copy
import sys

from core import check, inside, read, sha, storage, version

CHOICES = {"": "development", "p": "prerelease", "s": "stable", "n": "next", "h": "hotfix"}


def select(a):
    check(not (a.menu or a.action) or a.mode == "prep", "Use actions with prep")
    if a.menu:
        check(not a.json and all(f.isatty() for f in (sys.stdin, sys.stdout, sys.stderr)),
              "The menu needs a terminal. Use --action for automation.")
        print("Local only. No publication. Preview unless --apply was supplied.")
        print("Enter  Development     P  Prerelease     S  Stable")
        print("N      Next version    H  Separate hotfix    Q  Cancel")
        try:
            answer = input("Select action > ").strip().lower()
        except EOFError:
            raise KeyboardInterrupt from None
        if answer == "q":
            raise KeyboardInterrupt
        check(answer in CHOICES, "Unknown action")
        a.action = CHOICES[answer]
    if a.mode == "prep":
        a.action = a.action or "development"


def route(c, action):
    routes = c.get("publication", {})
    check(isinstance(routes, dict), "Invalid publication settings")
    target = routes.get(action)
    if target is None:
        return {"action": action, "delivery": "local"}
    check(isinstance(target, dict), "Expected a publication object")
    required = {"provider", "destination", "account", "audience", "delivery"}
    check(required <= set(target) <= required | {"branch"}, "Check publication fields")
    check(all(isinstance(x, str) and x.strip() == x and x and x.isprintable()
              for x in target.values()), "Invalid publication values")
    check(target["delivery"] in ("source", "downloads", "both"), "Invalid delivery")
    check(action != "development" or target["delivery"] == "source",
          "Development uploads source only")
    check(not any(x in target["destination"] for x in ("@", "?", "#")),
          "Use a credential-free destination")
    return dict(target, action=action)


def cycle(a, c, change_version):
    from release import recover, source

    pointer = inside(storage(a, c, "releases"), "manifests/stable.json")
    check(pointer.exists(), "Select a verified stable base first")
    record = read(pointer)
    base = record["version"]
    nums, channel, _ = version(base)
    check(channel == "stable" and record["channel"] == channel, "Invalid stable pointer")
    fix = a.action == "hotfix"
    b = copy.copy(a)
    b.mode = "hotfix" if fix else "verify"
    b.version = base
    b.apply = False
    b.checkpoint = None
    report = recover(b, c)
    archive = report["archive"]
    check(record["archive"] == sha(archive / "SHA256SUMS.txt")
          and record["manifest"] == sha(archive / "public/manifest.json"),
          "Stable pointer mismatch")
    from release_cycle import bump
    target = a.version or bump(base, a.bump or "patch")
    new, kind, _ = version(target)
    check(len(new) == len(nums) and new > nums and kind == "stable", "Choose a newer numeric version")
    check(not fix or target == report["suggestedTarget"], "Use the suggested hotfix version")
    result = dict(action=a.action, base=base, target=target, archive=archive,
                  destination=a.destination if fix else a.root)
    if not fix:
        files, head, branch = source(a.root, True)
        info = read(archive / "private/build-info.json")
        check(files == info["files"] and head == info["commit"],
              "Start from the clean stable snapshot")
        expected = route(c, "development").get("branch")
        check(not expected or branch == expected, "Select the development branch")
    if not a.apply:
        return result
    check(a.approve == base and a.reviewed, "Use --reviewed and --approve with the stable version")
    check(read(pointer) == record, "Stable changed")
    b.apply = True
    if fix:
        check(a.destination, "Use a fresh --destination for the hotfix")
        result.update(recover(b, c))
        b.root = a.destination
        from core import config, current
        restored = config(b.root)
        check(restored["id"] == c["id"] and current(b.root, restored) == base,
              "Restored version configuration differs from stable")
        c = restored
        if a.worktree:
            # The new, verified working tree is recoverable from its matching stable tag.
            from core import field, command
            check(not command(b.root, "status", "--porcelain", "-uall"), "Hotfix changed")
            keys = [c["versionSource"], *c.get("mirrors", [])]
            for key in keys:
                check(field(b.root, key) == base, "Version changed")
                field(b.root, key, target)
            check(current(b.root, c) == target, "Version update failed")
            result["fields"] = keys
            result["nextStep"] = "Add dated changes before Prep"
            return result
    b.version = target
    result.update(change_version(b, c))
    result["nextStep"] = "Add dated changes before Prep"
    return result
