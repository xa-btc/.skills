# Verification and handoff

## Evidence record

For each claimed criterion record:

- criterion and exact claim;
- command/check and environment;
- start and end timestamps;
- exit code and failure count;
- concise output excerpt or artifact URI;
- branch/commit when applicable;
- status: pass, warning, fail, or not-run.

Evidence must come from the current run or be labeled historical. A successful compile does not prove runtime behavior. Tests do not automatically prove security, documentation, migration safety, or user acceptance.

## Documentation sync

After validation is green, compare changed behavior and files to README, changelog, release notes, API docs, help text, and durable project notes. Auto-fix mechanical facts such as routes, paths, fields, counts, and versions. Preserve changelog history. Flag judgment-heavy architecture/security narrative for careful review. Check broken links, orphan docs, and resolved/new TODOs.

## Closeout

Map every intent criterion to pass, partial, unmet, or not-tested with evidence IDs. Leave partial/unmet items visible. Save a final checkpoint and the applicable report or resume packet, compute the next action, then set the workflow status to complete only if the minimum success contract is genuinely met.

The handoff must be usable without replaying the entire conversation: objective, current phase/status, files, decisions, blockers, evidence, open conflicts, and one precise next action.
