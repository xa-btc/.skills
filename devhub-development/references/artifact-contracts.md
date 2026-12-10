# Development artifact contracts

Use these contracts to keep DevHub records and copied Markdown packets consistent without forcing one large template onto every project. Keep each artifact as small as the work permits.

## Authority and lineage

- Current files and live state are implementation truth.
- The active DevHub workflow is intent, phase, checkpoint, and handoff truth.
- Canonical knowledge nodes hold durable claims and decisions with provenance.
- Reports interpret a captured evidence packet; they do not replace source evidence.
- New revisions supersede old records. Preserve history instead of silently rewriting it.

Every artifact should carry stable project and workflow identifiers when available, generation time, source or evidence references, freshness, status, and the authoring skill or workflow role. Grounded report drafts preserve the captured report type, period start, period end, evidence timestamp, and `sha256:` source identity together; changing any scope key requires a new explicit capture.

## Intent contract

Record the objective, minimum and exceptional success, scope boundaries, non-goals, stakeholders, constraints, risks, authorized external effects, and criterion-level validation plan. Resolve material ambiguity before implementation.

## Baseline and change manifest

Before editing, record workspace, branch or commit, dirty-state summary, existing assets, relevant behavior and invariants, planned files, and required backups.

During work, maintain one change manifest containing:

- file and owning component;
- add, modify, move, deprecate, supersede, or remove operation;
- reason and linked criterion or decision;
- user changes preserved;
- compatibility and migration impact;
- intentional removals with reachability evidence;
- verification and documentation status.

Do not use the manifest as authorization for an unapproved external action.

## Decision and checkpoint

A decision records the question, chosen design, alternatives, evidence, tradeoffs, scope, and supersession lineage.

A checkpoint records completed work, current work, next action, changed files, decisions, blockers, latest evidence, remaining risk, branch or commit, and time. Keep one precise next action so another session can resume without replaying chat.

## Feature Markdown

Update one canonical feature document when behavior, setup, architecture, data, operations, or safety materially changes. Include only applicable sections:

- feature name, status, version, and user intent;
- operator-visible behavior and boundaries;
- owning files, components, routes, configuration, and persisted data;
- failure, recovery, security, compatibility, and migration behavior;
- build, test, smoke, and acceptance evidence;
- known limitations and next work;
- dated change history and links to decisions or reports.

Search before creating it. Update, merge, or supersede an existing document rather than creating a second active description of the same feature.

## Verification evidence

Store the claim or criterion, check type, exact command or procedure, start and end, exit code, failures, concise output, artifact, environment, commit, and freshness. Label historical evidence and never reuse it as proof of the current run.

## Copied packet envelope

Every copied packet should be self-contained and bounded. Include:

- packet kind, generated time, project and workflow IDs;
- context timestamp or input hash when provided by DevHub;
- objective, phase, status, scope, and explicit non-goals;
- ordered required skills and why each is needed;
- current decisions, changed files, blockers, risks, and fresh evidence;
- unresolved contradictions or stale facts;
- one precise next action and the expected write-back or report action.

Use progressive context: identity, navigation, current state, then supporting evidence. Prefer references and concise excerpts over whole logs, completed-note history, repeated summaries, or unrelated knowledge.

## Packet skill routing

- Report packet: `$devhub-reports` plus the applicable domain skill.
- Resume packet: `$devhub-development` plus the applicable domain skill.
- Codex context: `$devhub-knowledge` plus the domain skill. Add `$devhub-development` only when the live user request authorizes edits.
- Release draft: `$devhub-reports` plus the applicable release or domain skill. Add `$devhub-development` only for a separately authorized release execution.
- AI review bundle: `$devhub-development` plus the applicable domain skill. Add `$devhub-reports` only when a formal saved review report is requested.

Do not recommend `$devhub-control` in normal copied packets. It is the internal API transport used by the higher-level DevHub skills.

## Report and release contract

Ground status, findings, claims, and release notes in the captured packet and fresh verification. Separate fact from inference. Include critical issues, warnings, decisions, next actions, and evidence only when relevant. Do not claim runtime, security, migration, or acceptance results that were not tested.

Active-work AI review bundles exclude completed notes by default. Include completed history only for release, daily, weekly, explicitly historical, or user-requested outputs.

## Closeout contract

Reconcile intent criteria, the change manifest, documentation, knowledge, evidence, and report status. Leave partial, failed, stale, and not-tested items visible. Save the final checkpoint before completing or handing off the workflow.
