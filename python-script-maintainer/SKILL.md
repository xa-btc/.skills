---
name: python-script-maintainer
description: Build, refactor, debug, document, harden, and maintain local Python scripts and small automation tools. Use when the task involves Python CLI scripts, automation utilities, data collection, config-driven tools, crash logging, SQLite caches, README/changelog maintenance, or script safety and failsafe patterns.
---

# Python Script Maintainer

## Overview

Use this skill for general Python script work in this workspace.

Start from the shared rules first, then apply Python-specific failsafe patterns before editing production script files.

## Required Entry Order

Read the repository instructions and any documented Python development and failure-recovery guidance before editing.

## Mandatory Working Rules

- Before editing a production Python file, create a backup in a `backups/` folder within the same directory as the file being edited.
- Prefer a direct copy command such as `Copy-Item` so the backup lands in the local same-directory `backups/` folder.
- Do not create per-edit backups for the main `README.md` or main changelog; back those up at most once every 7 days when needed.
- Keep one canonical `README.md` and one canonical changelog in the main plugin / feature directory.
- Never create `backups/` folders inside `!To Do`, notes, planning, discovery, or archive folders.
- Never delete files from `!To Do` or other historical note folders unless the user explicitly asks for deletion.

## Python Defaults To Apply When Relevant

- add crash logging in the `if __name__ == "__main__":` block
- include clear exception reporting and traceback output
- support external `config.json` overrides for configurable scripts
- prefer SQLite for persistent fetched data and non-trivial local caches
- isolate diagnostic tools from the main README and changelog
- never use mass process kill commands like `taskkill /F /IM python.exe`

## Documentation Rules

- Update the canonical README when production behavior, setup, or usage changes.
- Update the canonical changelog when production behavior changes.
- Do not create duplicate active README or changelog files for the same feature.
- Do not treat notes or discovery docs as replacements for the canonical README or changelog.

## Note Rules

If the project uses a daily `!To Do` workflow, create or update the current-day note before making implementation changes.

Use notes to capture:

- current goal
- planned changes
- blockers
- testing performed
- remaining risk
- completion state for the day

## When Not To Use This Skill

Do not use this skill for non-Python work unless the Python script layer is the real thing being changed.

## DevHub Coordination

For multi-step, stateful, implementation, review, or cross-session work, also use `$devhub-development` as the durable workflow overlay. Keep this skill as the Python implementation and failsafe authority. Use `$devhub-knowledge` for durable findings and bounded context, and `$devhub-reports` for review, validation, release-draft, and handoff outputs. Do not call `$devhub-control` directly or duplicate DevHub lifecycle/API rules here.

When work starts from a copied DevHub packet, follow the packet-kind routing table in `$devhub-development`'s `artifact-contracts.md`; it takes precedence over this broad multi-step overlay. Do not add `$devhub-development` unless that packet contract and the live user request call for it.
