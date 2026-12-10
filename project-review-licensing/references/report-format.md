# Implementation distinctiveness and licensing report

Write `docs/review/yyyy-mm-dd license review.md` in the personal project using the user's local date. Preserve the established filename even though implementation distinctiveness is the main purpose. Append a timestamped review if the daily file already exists; preserve prior conclusions with their original scope and evidence. Do not modify historical reports merely because the skill's emphasis changed.

Use project-relative Markdown links resolved from `docs/review`, normally beginning `../../`, with exact inspected line spans in adjacent text. Use commit-pinned GitHub file/line links for external source. For archive/local comparisons, identify the snapshot and relevant file hash. Quote only enough source to demonstrate the finding; never fabricate snippets, line references, origin records, or test results. Keep prose/list-item paragraphs on one source line and preserve literal code and tables.

## Opening and project context

Start with `# Project distinctiveness and license review - yyyy-mm-dd`. Lead with how the implementations differ, where a meaningful redesign would help, and which similarities are expected. State counts of UNI opportunities and any separate L licensing findings; never add them together as a count of conflicts.

Record the default context once: the reviewed projects are treated as self-created, self-owned, community-driven work of their respective authors; the user's project ownership/independent-development statements are the working context. Identify that as user-supplied or assumed, not independently proven exclusive ownership. Record relevant clarifications, known intentional reuse, and contradictory concrete evidence neutrally. Do not presume that the user owns the reference repositories or must prove authorship for every common pattern.

Include a compact baseline:

| Field | Record |
| --- | --- |
| Personal project | Scope, commit/snapshot, dirty state, hashes for relevant uncommitted/ignored evidence. |
| Comparison sources | URL/path, requested ref, resolved commit, freshness, and unavailable inputs. |
| Project context | Self-created/self-owned/community-driven working context, its source, relevant clarifications, and known intentional third-party contributions. |
| Desired outcome | Retain function while improving meaningful implementation distinctiveness; include any user preference for specific features or architecture. |
| Constraints | Game behavior, API/ABI/protocol requirements, persistence, performance, lifecycle, and no-build rules relevant to this comparison. |
| License context | Applicable declared terms and known release model; no speculative proprietary-change scenario by default. |
| Method/coverage | Inventoried versus automatically compared versus manually reviewed files/functions, methods, thresholds, and exclusions. |
| Prior review, when applicable | Linked baseline, changes on both sides, retained/rechecked/superseded finding IDs, and coverage changes that limit comparison. |

Do not treat unavailable core code or an incomplete reference checkout as inspected implementation. Missing comparison access limits coverage; it does not automatically establish a licensing defect in the user's work.

## Prioritized differentiation opportunities

Use `UNI-001`, `UNI-002`, and so on. Group related blocks with the same design/remedy while retaining all affected local/reference pairs; multiple reference repositories do not multiply one redesign into several opportunities. On repeat reviews, preserve IDs for the same finding and link its prior analysis with its current disposition; qualify IDs by report when historical reports reused a number. Rank by meaningful differentiation benefit, architectural fit, implementation effort, and regression risk. High similarity alone is not a reason for high priority.

| ID | Local feature and paired reference | Observation | Discretionary design opportunity | Benefit / effort / risk | Recommendation |
| --- | --- | --- | --- | --- | --- |
| UNI-001 | Actual local and reference file/symbol/line locations | Exact/near/structural overlap, with constraints stated | Concrete alternative design | Source-backed assessment | Propose redesign, retain, or clarify a specific requirement. |

Remove the example row when unused. If no worthwhile redesign exists, state that result and provide representative reasons. Do not invent a uniqueness percentage or list attribution changes as implementation differentiation.

## Detailed UNI finding

### UNI-001 - Feature and proposed design change

**Observed relationship:** Explain the actual shared behavior and implementation, existing differences, confidence, and what the native API or game requires. State the specific discretionary design decisions that can change. Similarity does not establish copied code.

**Before:** Link and quote the real local function/block with exact locations and the inspected version/hash.

**Paired comparison:** Quote a minimal matching reference excerpt and link its pinned source. Explain the relationship, including alternative explanations such as a shared SDK or standard algorithm.

**Behavior to retain:** Specify observable outputs, timing, ordering, callbacks, state ownership, cancellation/recovery, data persistence, configuration, IPC, native/thread constraints, and performance where relevant. Cite actual local requirements/callers rather than assuming the two projects have identical behavior.

**After proposal:** Provide concrete C#/other-language code or a patch targeting the local implementation. Explain the substantive architecture/algorithm/data-flow difference and its maintainability or project-fit benefit. Identify integration points and what remains to be implemented. A function signature or vague recommendation alone is insufficient when enough context supports real code. A bounded sketch is acceptable when explicitly labeled and accompanied by the missing work; never invent a nonexistent SDK API or claim it compiles.

**Tradeoffs and acceptance:** Explain what could regress, estimated scope, and focused behavior checks. Mark the proposal unapplied and untested unless actual authorized verification occurred. Respect project no-build boundaries. Do not claim that unchanged behavior is proven merely because the proposal intends to preserve it.

**Separate licensing relevance, if any:** Usually one short sentence such as "No specific licensing concern is established by this overlap." If documented reuse or concrete contrary evidence makes licensing material, link to an L finding. An engineering redesign is not by itself proof of legal independence. Do not replace the UNI after proposal with notices or a provenance investigation.

## Acceptable similarities and existing distinctiveness

Include representative paired locations for required native structs, IPC identifiers, callbacks, game signatures/IDs, ordinary guards, standard algorithms, and generated/template code. Explain which behavior constrains the representation. Independently collected signatures can be identical because they address the same game binary; signature equality alone does not demonstrate copying.

Also identify where the personal project already has a distinct design, ownership model, state machine, UI flow, failure recovery, or integration strategy. Avoid describing a whole feature as duplicated when only one helper matches.

| Paired example | Shared constraint or existing difference | Decision |
| --- | --- | --- |
| Actual local/reference locations | Concrete reason for the similarity or meaningful distinction | Retain, document, or small optional improvement. |

Do not propose renaming API fields, changing packet order, arbitrary wrapper layers, or cosmetic rewriting to improve a score. A recommendation to keep a constrained implementation is a valid audit result.

## Separate licensing observations

Use `L-001` identifiers and an independent count. Include only supported concerns or specific unresolved questions relevant to actual evidence. Do not turn an ordinary uniqueness review into a comprehensive dependency/publication audit or a hypothetical proprietary-release assessment.

For each L finding, give the affected source/known origin, exact applicable license evidence, actual distribution condition, observation versus inference, and confidence. Show a concrete compliance before/after where useful, such as a required notice or delivery change, clearly distinct from UNI code redesign. A general self-ownership assumption does not erase documented third-party rights; absence of provenance paperwork alone does not establish copying.

Review source completeness or consistency with distributed artifacts when requested or when evidence ties it to a specific obligation. Distinguish missing files, generated inputs, independently owned material, required corresponding source, actual distributed versions, and source supplied elsewhere. Qualify unknowns rather than declaring a violation from the Git tree alone.

If a license change is in scope, use a short scenario table grounded in the user's actual plan. Separate earlier grants from later additions and resolve contradictory license declarations. Omit that table when no change is contemplated and it adds nothing to the comparison.

When no concrete issue is established, say "No specific licensing concern established by this comparison." This does not certify full compliance or originality.

## Action order and final status

Prioritize useful UNI proposals and their behavior checks. List optional refinements separately from necessary work. Identify only the clarifications that materially affect the design/context or a specific evidenced rights question. Honor existing answers about self-creation and ownership; do not ask them again as a routine gate.

Finish with a scoped assessment of implementation distinctiveness, separate licensing status if relevant, exact coverage limits, and what was proposed versus changed. State unrun build/runtime checks and preservation of source files. A comparison report is neither proof of copying nor a guarantee of uniqueness, legal independence, or behavioral correctness of proposed replacements.
