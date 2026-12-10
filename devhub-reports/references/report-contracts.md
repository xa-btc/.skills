# Report contracts

## Grounding

Every report stores its project/scope, type, period start, period end, evidence timestamp, input hash, author/generator, content, findings, and lifecycle status. Capture these five registry keys together: type, period start, period end, evidence timestamp, and input hash. The input hash freezes which context produced the report; later record edits do not rewrite history.

`report-context` explicitly captures and registers approval evidence. `report-preview` is read-only and cannot ground a later approval. Approval must match an exact registered packet; hash shape alone is insufficient. The registry keeps an immutable numeric scope identity, so a deleted project cannot silently turn project-scoped evidence into cross-project evidence.

Use only evidence present in the packet or fetched from an explicitly named source. Label inference, uncertainty, conflicts, and missing data. Link issue IDs, knowledge node IDs, workflow IDs, evidence IDs, and source URIs where possible.

## Lifecycle

- `draft`: generated or edited, not yet accepted.
- `approved`: factually reviewed and accepted for use.
- `archived`: retained history that is no longer current.

Approval is not a rewrite. Create a newer report and archive/supersede the old one when evidence changes materially.

## Quality gate

Check period/scope, source freshness, unresolved conflicts, internal arithmetic, requirement coverage, verification recency, actionable ownership, and cross-links. A quality score is commentary, not verification evidence.

Active AI review packets exclude completed notes unless explicitly requested. Release and periodic reports may include completed work within their stated period.
