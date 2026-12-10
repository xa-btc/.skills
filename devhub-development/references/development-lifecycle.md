# Development lifecycle

## Workflow record

Store title, project, context (`dev`, `knowledge`, or `mixed`), phase (`discover`, `define`, `develop`, `deliver`), status, workspace, branch/commit, objective, minimum and exceptional success, scope boundaries, stakeholders, existing assets, constraints, validation checklist, current step, next action, blockers, changed files, and timestamps.

## Phase artifacts

- Discover: research, inventory, risks, open questions, prior nodes/designs.
- Define: intent contract, acceptance criteria, plan, dependency map, chosen approach.
- Develop: implementation checkpoint, design revision, decision record, test plan, blocker.
- Deliver: verification evidence, review findings, doc-sync result, release/handoff report.

Phase transitions should warn when prerequisite artifacts are absent. Do not block straightforward authorized work solely to fill a template; record reasonable assumptions and keep moving.

## Decisions and design lineage

Record two to four viable options when a real choice exists: constraints, pros/cons, effort, risk, reversibility, unknowns, recommendation, chosen option, and rationale. Search prior designs first. A new design node links to the old one with `supersedes`; old revisions remain immutable audit history.

## Checkpoints

After material progress record completed, in progress, next action, branch/commit, changed files, blockers, decisions, and timestamp. The newest checkpoint plus workflow record is the authoritative resume state.

## Learnings

Store bounded learnings as task type, approach, outcome, lesson, related files/tags, and project. Retrieve at most a few recent relevant learnings. Archive low-value duplicates and never use learnings as a substitute for current evidence.
