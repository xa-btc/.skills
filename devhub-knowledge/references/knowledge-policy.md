# DevHub knowledge policy

## Node contract

A node is a rewritten, self-contained knowledge artifact. Store:

- project, kind, title, short future-reader preamble, summary, body, and tags;
- status: `draft`, `active`, `superseded`, or `archived`;
- confidence: `stated`, `high`, `medium`, or `speculation`;
- freshness: `timeless`, `snapshot`, or `pointer`;
- volatility: `stable`, `slow`, or `fast`;
- observation and review dates when the information can change;
- exact source links, source blocks/locators, and atomic claims;
- typed links and `superseded_by` lineage.

Kinds may include `project`, `research`, `reference`, `decision`, `design`, `learning`, `status`, `handoff`, `conflict`, `synthesis`, `distillation`, `architecture`, `person`, or `idea`. Prefer a stable existing kind over inventing synonyms.

## Freshness rules

- `timeless`: definitions, historical facts, and stable rules that do not become false merely through age.
- `snapshot`: true when observed; `observed_at` is mandatory. Preserve it as history even after it ages.
- `pointer`: a direction to current truth; a source URI or captured source is mandatory and must be checked before use.
- `fast` claims require `observed_at` and `review_after`. Default the review window to seven days unless the source has a better cadence.
- An expired review date means stale, not automatically false.

## Provenance and distillation

Capture raw text once in an immutable source record with URI/path, title, capture time, publication time when known, content hash, and metadata. Split a long source into stable block locators (`B1`, `B2`, or file/line/section locators). Every important derived claim references one or more blocks. Put interpretation in a separate inference claim.

## Reconciliation

Search related nodes and claims before update:

- `clear_winner`: authority or fresh evidence establishes one current claim. Supersede the loser and record why.
- `evolution`: both were true at different times. Preserve both snapshots and make the newer node current.
- `ambiguous`: evidence cannot decide. Keep both active as disputed and create an open conflict.

Never collapse disagreement into a blended statement that no source supports.

## Health gate

Review stale nodes/claims, missing provenance, pointer failures, undated snapshots/fast claims, duplicate keys, orphan nodes, unresolved conflicts, and old drafts. Resolve critical provenance/freshness failures before using a claim for a high-confidence report.

This policy adapts the Open Knowledge Metabolism ideas from `obsidian-second-brain` to DevHub's SQLite/API model and adds project workflow evidence requirements.
