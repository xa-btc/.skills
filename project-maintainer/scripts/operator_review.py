"""Private Prep evidence and an opt-in guard for project-owned publishers."""
import difflib
import html
import json
import re
import sys
import time

from actions import route
from core import check, command, create, encode, gitfiles, inside, read, rel, secret, safe, walk


def report(root, stage, files, target, destination, output, artifacts, missing=()):
    escape = html.escape
    patch = ""
    if (root / ".git").exists():
        for title, args in (("Staged", ["--cached"]), ("Working tree", [])):
            text = command(root, "diff", "--no-color", "--no-ext-diff", "--no-textconv", *args, "--")
            patch += f"\n## {title}\n{text}\n"
        patch += "\n## Status including untracked files\n" + command(
            root, "status", "--porcelain", "--untracked-files=all"
        )
        for name in sorted(set(files) - gitfiles(root)):
            data = inside(root, name).read_bytes()
            patch += f"\n## Additional input {name}\n"
            try:
                lines = data.decode("utf8").splitlines(keepends=True)
                if b"\0" in data:
                    raise ValueError
                patch += "".join(difflib.unified_diff([], lines, "/dev/null", name))
            except ValueError:
                patch += f"Binary input, SHA-256 {files[name]}\n"
    else:
        patch = "No Git checkout. Compare the listed source hashes with a verified baseline."
    diff = inside(stage, "changes.diff")
    create(diff, patch)
    page = inside(stage, "review.html")
    rows = "".join(f"<tr><td>{escape(n)}</td><td><code>{h}</code></td></tr>"
                   for n, h in sorted(files.items()))
    deferred = "".join(f"<li>{escape(n)}</li>" for n in missing)
    warning = (f"<h2>Not generated during Prep</h2><ul>{deferred}</ul>"
               "<p>Generate and verify these files before offering them for download.</p>" if deferred else "")
    create(page, f"""<!doctype html><meta charset="utf-8"><title>Private review</title>
<style>body{{font:16px system-ui;margin:3rem}}pre{{white-space:pre-wrap}}td{{padding:4px}}</style>
<h1>Private review · {escape(target)}</h1>
<p>Local output only. No publication performed. Keep this report and the diff private.</p>
{warning}
<p><a href="{output.as_uri()}/">Open output folder</a> · <a href="{diff.as_uri()}">Open Git diff</a></p>
<pre>{escape(encode(destination))}</pre><h2>Prepared files</h2><pre>{escape(encode(artifacts))}</pre>
<h2>Selected source inputs</h2><p>Private inventory. Review the publisher's exact outgoing tree separately.</p>
<table>{rows}</table><h2>Git changes</h2><pre>{escape(patch)}</pre>""")
    return dict(folder=output.as_uri() + "/", review=page.as_uri(),
                diff=diff.as_uri(), prepared=artifacts, notPrepared=list(missing))


def guarded_publish(root, action, inspect, authenticate, send, verify, *, public=None):
    """Call from an explicitly authorized project launcher only. All checks fail closed."""
    check(all(f.isatty() for f in (sys.stdin, sys.stdout, sys.stderr)),
          "Publication needs an interactive terminal")
    from core import config, current, version
    from release_text import validate
    from release import source, public_plan
    settings = config(root)
    check(action in ("development","prerelease","stable"), "Unknown publication action")
    expected = route(settings, action)
    check(expected["delivery"] != "local", "Local only. No publisher configured.")

    def snapshot():
        # inspect must validate the exact local selection, dated notes and pinned hashes.
        selection = inspect()
        check(selection["route"] == expected, "Destination or delivery changed")
        for key in ("version", "build", "changes", "checks", "remoteBase"):
            check(selection.get(key), "Missing review field " + key)
        checks = selection["checks"]
        check(isinstance(checks, dict) and all(value is True for value in checks.values()),
              "Every required release check must pass")
        delivery = expected["delivery"]
        for field, allowed in (("source", ("source", "both")), ("downloads", ("downloads", "both"))):
            items = selection.get(field, {})
            check(isinstance(items, dict) and bool(items) == (delivery in allowed),
                  "Unexpected or missing " + field)
            for name, value in items.items():
                rel(name)
                check(not secret(name) and not any(x.lower() in (".git", "xapr", "private")
                      for x in name.split("/")), "Private input")
                check(re.fullmatch("[0-9a-f]{64}", value), "Require SHA-256 for each file")
        if action == "development":
            check(not selection.get("tag"), "Development must not tag")
        target = selection["version"]
        nums, channel, _ = version(target)
        check(config(root) == settings and current(root, settings) ==
              (".".join(map(str, nums)) if len(nums) == 4 else target), "Project configuration or version changed")
        from project_storage import publication_id
        label = publication_id(root, settings, action, target, selection["build"])
        if label and action != "stable":
            check(selection.get("publicationId") == label, "Repeat Prep for the correct publication number")
            channel = "dev" if action == "development" else "prerelease"
            if selection.get("tag"):
                check(selection["tag"] in ("v"+label["display"], "v"+label["identifier"]),
                      "Tag differs from reviewed preview")
        elif label:
            check(selection.get("publicationId", label) == label, "Invalid stable identity")
            if selection.get("tag"):
                check(selection["tag"] == "v" + target, "Stable tag must match the numeric version")
        else:
            check("publicationId" not in selection, "Unexpected numbering scheme")
        check(action == "development" or (action == "stable") == (channel == "stable"),
              "Release channel mismatch")
        check(channel in settings["channels"], "Disabled channel")
        files, head, branch = source(root, False)
        validate(root, settings, files, target, today=action != "development",
                 require_notes=action != "development")
        for name, h in selection.get("source", {}).items():
            check(files.get(name) == h, "Source changed since Prep")
        if settings.get("storage") == "project":
            from project_storage import validate as validate_source
            recovery = selection.get("source") or selection.get("recoverySource")
            validate_source(recovery)
            check(all(files.get(n) == h for n, h in recovery.items()), "Recovery source changed since Prep")
        if selection.get("downloads"):
            check(public is not None, "Select a verified public folder")
            folder = safe(public)
            inventory, blocked = walk(folder, history=True)
            check(not blocked and inventory == selection["downloads"], "Download hashes or inventory changed")
            pins = public_plan(settings)
            for n, h in pins.items():
                check(inventory.get(n.split("/")[-1]) == h, "Source approval mismatch")
            allowed = {rel(n).split("/")[-1] for n in settings["public"]}
            allowed.update({"manifest.json", "RELEASE_NOTES.md", "SHA256SUMS.txt"})
            check(set(inventory) == allowed, "Unexpected download selection")
            manifest = read(inside(folder, "manifest.json"))
            check(manifest["version"] == target and manifest["build"] == selection["build"]
                  and manifest["channel"] == channel, "Manifest identity changed")
            if label and action == "prerelease":
                check(manifest.get("publicationId") == label, "Prerelease identifier differs from Prep")
            listed = {k: h for k, h in inventory.items() if k not in ("manifest.json", "SHA256SUMS.txt")}
            check(manifest["artifacts"] == listed, "Manifest hashes disagree")
            checksums = "".join(f"{h}  {k}\n" for k, h in sorted(inventory.items()) if k != "SHA256SUMS.txt")
            check(inside(folder, "SHA256SUMS.txt").read_bytes() == checksums.encode(),
                  "Checksums disagree with the selected files")
            notes = settings.get("notes", f"docs/releases/{target}.md")
            check(inventory["RELEASE_NOTES.md"] == files[notes], "Prepared notes differ from source")
        state = dict(files=files, head=head, branch=branch)
        if (root / ".git").exists():
            state["index"] = command(root, "ls-files", "--stage", "-z")
        identity = authenticate()
        check(identity.get("writable") is True and identity == dict(expected, writable=True, remoteBase=selection["remoteBase"]),
              "Provider, account, destination, audience, permission or remote revision mismatch")
        return encode(selection), state

    pinned, before = snapshot()
    print(pinned)
    try:
        for question in ("Type yes to publish > ", "Type yes again for FINAL confirmation > "):
            if input(question).strip().lower() != "yes":
                raise KeyboardInterrupt
        for n in range(10, 0, -1):
            print(f"\033[38;5;208mPublishing in {n} seconds. Ctrl+C cancels.\033[0m", flush=True)
            time.sleep(1)
    except EOFError:
        raise KeyboardInterrupt from None
    check(snapshot() == (pinned, before), "Reviewed inputs changed. Repeat Prep.")
    if settings.get("storage") == "project":
        from release import lock
        from core import project_area
        with lock(inside(project_area(root), "Releases")):
            check(snapshot() == (pinned, before), "Publication changed while awaiting lock")
            return _publish(root, action, settings, snapshot, pinned, before, send, verify)
    return _publish(root, action, settings, snapshot, pinned, before, send, verify)


def _publish(root, action, settings, snapshot, pinned, before, send, verify):
    from project_storage import publication_id
    plan = json.loads(pinned)
    label = publication_id(root, settings, action, plan["version"], plan["build"])
    record = None
    if settings.get("storage") == "project":
        from project_storage import capture
        if label:
            plan["publicationId"] = label
        record = capture(root, plan, before)
        check(not safe(record.with_suffix(".verified")).exists(), "Build already published")
        check(snapshot() == (pinned, before), "Selection changed during archive")
    send(json.loads(pinned))
    check(verify(json.loads(pinned)) is True,
          "Publication unverified. Inspect remote state before any retry.")
    if record and not record.with_suffix(".verified").exists():
        from core import sha
        create(record.with_suffix(".verified"), sha(record))
    if record and settings.get("numberedPreviews") and label:
        try:
            from release_cycle import bump, lifecycle, sequence, next_publication, numbers
            from project_storage import publications
            rows = publications(root)
            stable, stem = lifecycle(rows)
            target = plan["version"]
            if stable and numbers(target) <= numbers(stable):
                target = bump(stable)
            phase = "prerelease" if sequence(target, rows)[1]["prerelease"] else "development"
            print("Verified", label["display"], "| delivery", plan["route"]["delivery"], "| stable", stable or "none")
            print("Next Prep", next_publication(target, phase, rows)["display"], "| package", target)
        except Exception as error:
            print("Published. Check history before continuing.", str(error))
    if record and settings.get("numberedPreviews") and action == "stable":
        try:
            print("Verified stable publication", plan["version"])
            return offer_next(root, settings, plan, before, record)
        except (Exception, KeyboardInterrupt) as exc:
            print("Stable published. Local version step stopped. Check files before using N.", str(exc))


def offer_next(root, settings, plan, before, record):
    from core import config, current, sha
    from pm import parser, change_version
    from release import source
    from release_cycle import choose
    base = plan["version"]
    branch = route(settings, "development").get("branch")
    if before["head"] and (not branch or before["branch"] != branch or branch.startswith("hotfix/")):
        print("Use N on the clean development branch after integrating stable.")
        return
    def recheck():
        check(sha(record) == safe(record.with_suffix(".verified")).read_text("ascii"),
              "Stable archive changed")
        check(config(root) == settings and current(root, settings) == base,
              "Configuration or source version changed")
        files, head, actual = source(root, True)
        check((files, head, actual) == (before["files"], before["head"], before["branch"]),
              "Use N from the clean stable snapshot")
        if head:
            check(command(root, "ls-files", "--stage", "-z") == before["index"], "Index changed")
    recheck()
    target = choose(base)
    if not target:
        print("Local version unchanged. Use N later.")
        return
    recheck()
    args = parser().parse_args(["version", str(root), "--apply", "--approve", base, "--version", target])
    result = change_version(args, settings)
    print("Local version", target, "Fields", result["fields"], "Checkpoint", result["checkpoint"])
    print("Keep the published notes. Add a dated entry and repeat Prep before Push.")
    return result
