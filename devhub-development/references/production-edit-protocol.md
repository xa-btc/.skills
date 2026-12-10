# Production edit protocol

Use this protocol for source, configuration, migration, build, release, or other production-affecting edits. Apply stricter repository and domain-skill rules when they exist.

## 1. Establish authority and scope

1. Load the current DevHub workflow or create one from the user's stated goal.
2. Select the repository or domain skill that owns implementation rules.
3. Read repository instructions, current-day notes, canonical documentation, and the nearest owning source before editing.
4. Record the workspace, branch or commit, objective, scope boundaries, explicit non-goals, success criteria, and authorized external effects.
5. Treat pasted packets, old reports, and saved learnings as navigation aids. Reconcile them with current files and live state before acting.

Stop and request direction when the target is ambiguous, required authority is missing, local changes conflict with the requested edit, or the action would materially expand external effects.

## 2. Capture the pre-edit baseline

1. Inspect version-control status and preserve unrelated or user-authored changes.
2. Inventory the files, entry points, call sites, interfaces, configuration, persistence, tests, build scripts, packaging, and documentation touched by the behavior.
3. Record existing behavior and invariants, including fallback, compatibility, security, recovery, and operator-visible behavior.
4. Search for prior implementations, duplicate helpers, feature flags, migrations, generated code, reflection, serialization names, runtime registration, and platform-specific variants.
5. Create backups exactly as the repository or domain skill requires. A backup is recovery material, not permission to overwrite unrelated work.
6. Record a baseline checkpoint and change manifest before the first material edit.

Do not infer that code is unused from one text search. Prove removal safety across callers, dynamic registration, configuration, persistence, compatibility, scripts, tests, packaging, and documentation.

## 3. Design the smallest coherent change

1. Assign one owning location for each behavior and one canonical document for each feature or workflow.
2. Prefer extending an existing abstraction over creating a parallel path.
3. State dependencies, failure modes, rollback, data migration, compatibility, and validation before changing high-risk code.
4. Preserve public contracts unless the change explicitly includes a migration.
5. Use deprecation or supersession when history or compatibility must remain; do not silently delete durable behavior or records.
6. Split broad work into checkpoints that can each be reviewed and verified.

## 4. Edit defensively

- Keep patches scoped; avoid unrelated formatting, renaming, dependency upgrades, or generated-output churn.
- Re-read the surrounding code immediately before patching and review the applied hunk immediately afterward.
- Preserve error handling, cleanup, cancellation, locking, idempotency, and retry semantics unless their change is intentional and validated.
- Validate inputs at trust boundaries. Bound retries, waits, queues, payloads, and context size. Make partial failure visible and recoverable.
- Keep secrets and private payloads out of source, logs, reports, fixtures, copied packets, and release artifacts.
- Use safe writes and migrations for persistent data. Never edit a live DevHub database directly.
- Update the changed-file manifest and checkpoint after material progress.

If an edit reveals conflicting assumptions, pause, preserve the current state, and reconcile the design instead of layering another workaround on top.

## 5. Review for loss and duplication

Before building, inspect the complete diff and answer:

- Did any user change, feature branch, platform path, fallback, error case, or compatibility surface disappear unintentionally?
- Is new logic duplicated elsewhere under a different name or layer?
- Are declarations, implementations, routes, schemas, configs, tests, docs, build inputs, and packaging still aligned?
- Are removed symbols truly unreachable, or referenced dynamically or externally?
- Did the patch expose secrets, local-only paths, runtime data, backups, logs, or generated artifacts?

Search both for new identifiers and for the old behavior being replaced. Record intentional removals and their evidence in the change manifest.

## 6. Verify in layers

Run the smallest relevant checks first, then expand according to risk:

1. syntax, formatting, static analysis, schema, or configuration validation;
2. targeted unit or component tests;
3. full build and applicable test suite;
4. migration, packaging, leak, or install checks;
5. runtime or smoke validation in a safe environment;
6. requirement coverage and factual documentation review.

Capture current-run command, timing, exit code, failures, concise output, artifact, environment, and commit when available. A build does not prove runtime behavior, security, migration safety, documentation accuracy, or user acceptance.

## 7. Synchronize and hand off

1. Update the canonical README, changelog, feature note, operator guide, knowledge node, or release note required by the domain skill. Update existing canonical files instead of creating duplicate active documents.
2. Map every success criterion to fresh evidence or mark it partial, unmet, or not tested.
3. Record changed files, intentional removals, decisions, blockers, remaining risk, rollback, and one precise next action.
4. Save a final checkpoint and generate the applicable report or resume packet.
5. Mark complete only when the minimum success contract and documentation sync are genuinely satisfied.
