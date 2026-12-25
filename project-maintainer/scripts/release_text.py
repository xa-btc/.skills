"""Project-owned changelogs. Check dates before staging and again before sending."""
import re
from datetime import date

from core import check, inside, version

MARKER = re.compile(r"\b(?:unreleased|unpublished|undated|tbd)\b", re.I)
HEADING = re.compile(r"##\s+\[([^\]]+)\]\s+-\s+(\d{4}-\d{2}-\d{2})(?:\s+\([^()]+\))?")
LOG = re.compile(r"change[-_ ]?log(?:\.(?:md|markdown|txt|rst))?", re.I)


def validate(root, c, files, target, *, today=False, require_notes=False):
    day = date.today()
    example = f"## [{target}] - {day}"

    def block(path, line, section, reason):
        label = "".join(ch if ch.isprintable() else "?" for ch in section)
        raise ValueError(
            f"RELEASE BLOCKED | {reason}\nFile: {path}:{line}\nSection: {label}\n"
            f"Use an actual date and describe the changes. Current example: {example}\n"
            "Correct the source and repeat Prep."
        )

    def sections(name):
        path = inside(root, name)
        if name not in files or not path.is_file():
            block(path, 1, target, "Missing from the selected source")
        entries = []
        seen = set()
        section = "Document"
        for num, raw in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
            line = raw.strip()
            if re.match(r"^##(?:\s|$)", line):
                section = line
            if MARKER.search(line):
                block(path, num, section, "Draft marker in release text")
            if re.match(r"^##(?:\s|$)", line):
                match = HEADING.fullmatch(line)
                if not match:
                    block(path, num, section, "Expected a version and YYYY-MM-DD")
                key, stamp = match.groups()
                try:
                    version(key)
                    when = date.fromisoformat(stamp)
                except ValueError:
                    block(path, num, section, "Invalid version or calendar date")
                if key in seen or when > day:
                    block(path, num, section, "Duplicate version or future date")
                seen.add(key)
                entries.append((key, when, num, section, []))
            elif entries and line and not line.startswith("#"):
                entries[-1][-1].append(line)
        if not entries:
            block(path, 1, target, "No dated release section")
        for key, when, line, title, body in entries:
            text = re.sub(r"<!--.*?-->", "", "\n".join(body), flags=re.S)
            if not any(ch.isalnum() for ch in text):
                block(path, line, title, "Missing change description")
        key, when, line, title, _ = entries[0]
        if key != target:
            block(path, line, title, f"First entry must describe {target}")
        if today and when != day:
            block(path, line, title, "Use today's local release date")
        return when

    configured = c.get("changelogs", ["CHANGELOG.md"])
    check(isinstance(configured, list) and configured, "Configure project changelogs")
    names = set(configured)
    names.update(n for n in files if LOG.fullmatch(n.split("/")[-1]))
    dates = {name: sections(name) for name in sorted(names)}
    expected = dates[configured[0]]
    for name, when in dates.items():
        if when != expected:
            block(inside(root, name), 1, target, "Changelog dates disagree")
    name = c.get("notes", f"docs/releases/{target}.md")
    path = inside(root, name)
    if require_notes or path.exists() or name in files:
        if name not in files or not path.is_file():
            block(path, 1, target, "Missing version-specific release notes")
        text = path.read_text(encoding="utf-8-sig")
        section = target
        for num, line in enumerate(text.splitlines(), 1):
            if line.startswith("#"):
                section = line
            if MARKER.search(line):
                block(path, num, section, "Draft marker in release notes")
        if not text.strip() or not re.fullmatch(
            rf"#\s+v?{re.escape(target)}\s+-\s+{expected}", text.splitlines()[0].strip()
        ):
            block(path, 1, text.splitlines()[0] if text.strip() else target,
                  f"Start notes with # {target} - {expected}")
        if not any(s.strip() and not s.lstrip().startswith("#") for s in text.splitlines()[1:]):
            block(path, 1, target, "Missing release description")
    return str(expected)
