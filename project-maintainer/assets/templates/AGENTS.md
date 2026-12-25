# Project maintenance rules

- Inspect the project structure, current changes and build instructions before editing.
- Put every new file in its documented location. Explain any new top-level directory.
- Preserve existing functionality, user edits, licenses and historical releases.
- Keep tests with tests, scripts with scripts and generated output outside source.
- Use the configured version source and release workflow. Advance development and prerelease counters separately only on verified Push. Keep stable numeric. After verified stable, suggest the next patch or final revision, offer minor or major and change local metadata only after separate confirmation.
- Keep work in progress in development notes. Before Prep, put the current version and actual date first in each project changelog using `## [X.Y.Z] - YYYY-MM-DD`. Describe verified changes. Preserve dated history and omit draft markers.
- Review the proposed files, diff and checksums. Use local delivery unless a project publisher is configured. Verify the account, destination, audience and permissions before both confirmations. Recheck everything after the countdown. Never change visibility or replace a published tag automatically.
- Keep optional downloads separate from source and core releases unless explicitly included. Review redistribution rights and exact files. For manual uploads, show the local and server trees and identify everything that stays private.
- Keep secrets, private data and signing keys out of Git and release packages.
- Never create backup copies alongside live source files.
- Keep private working files in the project's ignored `Development/` folder for every application, plugin, library, website and other project. Build and Prep share one replaceable `Prep/`. A confirmed Push archives reviewed source only, with shared compressed objects and separate records per channel. Highlight the latest five verified pushes per channel and retain older and pending records for manual review. Never prune automatically. Keep checkpoints separate from source history. Exclude the entire root `Development/` from source scans, packages, backups and staging.
- Verify a private checkpoint under Development/Backups before restructuring. Preserve private xapr/ inputs there. Check independent recovery separately.
- Run applicable checks and report skipped or failed checks accurately.
- Avoid unrelated dependency changes and remove only your own disposable files.
- Do not publish, push, tag or change stable versions unless authorized.
- Never overwrite a published artifact or reuse its identity for different bytes.
