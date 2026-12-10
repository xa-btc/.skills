# {{Project}} - DevHub implementation readiness

Reviewed: {{YYYY-MM-DD HH:mm:ss timezone}}. Project: {{project ID}}. Workspace: {{verified root}}. Source: {{commit/version and material dirty state}}. History baseline: {{actual update-history file/version}}.

Scope: {{all active implementations/fixes or exact selected IDs}}. Live records: {{counts and observation time, or explicit unavailable/stale boundary}}. This is a research plan; readiness does not mean implementation or live acceptance is complete.

## Current refresh

- Reviewed: {{IDs/count}}; added: {{IDs/count}}; retained unresolved: {{IDs/count}}.
- Retired older completed entries: {{IDs/count and evidence basis, without repeating their old details}}.
- Preserved outside this pass: {{IDs/count and prior review date}}.
- Status/evidence not resolved: {{IDs and exact gap, or none}}.
- Previous version backup: {{exact path and SHA-256 verification, or first creation/no change}}.

## Categories and effort

| Category | Refreshed unresolved | Carried-forward unresolved | Total unresolved | Meaning |
| --- | ---: | ---: | ---: | --- |
| Ready for implementation | {{count}} | {{count}} | {{count}} | Bounded requirement and credible implementation path; coding and verification remain. |
| Needs targeted research | {{count}} | {{count}} | {{count}} | Specific contract, reproduction or product decision blocks reliable implementation. |
| Needs substantial information and time | {{count}} | {{count}} | {{count}} | Scope, feasibility, assets or coordination require substantial discovery. |

Carried-forward entries retain their earlier category and review date; this pass did not revalidate them. Completion recommendations and retired entries are counted separately in Current refresh, not in these unresolved totals. For a full refresh, omit the carried-forward column when all its values are zero.

Estimates: {{effort definitions and assumptions}}. Excludes {{waiting, user-run compilation/live acceptance or other applicable gates}}. Unknown feasibility is unestimable until the listed discovery succeeds.

## Suggested implementation order

{{Honor the user's priority; otherwise order the quickest bounded ready work first. Explain dependencies and shared-file ownership that affect the sequence.}}

## Research basis and limits

{{Current source/history reviewed, checked upstream/local reference versions, uninspected leads, attachment evidence and unavailable inputs. Distinguish source/static, existing package/build evidence and live acceptance.}}

## Ready for implementation

{{Place ready ticket entries here, quickest first unless the user requests otherwise.}}

## Needs targeted research

{{Place targeted-research ticket entries here.}}

## Needs substantial information and time

{{Place discovery-heavy or materially underspecified ticket entries here.}}

## Newly confirmed implemented this pass

{{Omit this section when empty. Use concise ID/title/evidence/status entries for new findings only; do not copy old completion blocks here.}}

## Completion recommendations pending DevHub status

{{Omit when empty. Compact ID/title references only for previously reviewed implementations still administratively open, with current verification date; do not repeat full completed plans.}}

## Next checkpoint and validation

{{Exact next research or implementation selection step; ID accounting, category totals, link/formatting checks and backup verification. State unrun build/live gates and any preservation/status uncertainty.}}

<!-- Entry pattern: replace all template placeholders in the final plan. Use each retained unresolved ID once under its category. -->

### {{Ticket ID}} - {{Exact current title}}

- **Record:** {{type; live status; updated timestamp; current-read date, or explicitly unavailable}}.
- **Effort / confidence:** {{rough remaining estimate, assumptions and confidence}}.
- **Current evidence:** {{owning files/symbols/links, relevant release overlap and precise missing behavior}}.
- **Proposed implementation:** {{concrete approach, reusable helpers and ownership/error boundaries}}.
- **Needed information / research:** {{where to investigate, exact missing input/decision and unblock condition}}.
- **Acceptance:** {{meaningful positive/failure checks and user-owned build/live gates}}.
