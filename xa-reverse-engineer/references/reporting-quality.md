# Independent report checks and delivery

Every substantive investigation report needs two independent reviewers before delivery. A successful inventory, parser, reconstruction, fixture, integrity validator or repeated model self-check does not replace either reviewer. Work-in-progress updates may be labeled unreviewed. If independent reviewers are unavailable, continue authorized analysis and identify the report as pending independent review; do not claim it passed this process.

## Evidence checker

Give checker A the user question, exact input identities, coverage records, candidate network/authentication/signature/resource inventory, raw and recovered evidence, and proposed claims. Ask it to independently examine the evidence, identify critical paths the author did not nominate, test dataflow joins and conditions, and challenge negative claims. It must reconcile all indexed findings, distinguish supported behavior from capability leads, and record unread, protected, native, indirect or unresolved paths. Selected-claim verification alone cannot support an exhaustive absence claim.

For privacy and authentication work, explicitly inspect collection origin, affected persons, identifiers and content, serialization, destinations, transport, background triggers, lifecycle/region/configuration guards, credential use and actual opt-out consumers. Feature-required sharing, optional backup/chat providers and background reporting must be described accurately. An empty runtime capture, an empty endpoint index, default credentials, strings-only searching or decompiler stubs cannot establish absence. Source evidence can establish a telemetry dataflow without executing the target.

## Report checker

Give checker B the same question and evidence inventory plus the actual final report, summary, private viewer and any redacted handoff. Ask it to search for omissions and contradictions by comparing raw evidence, all findings and coverage limits against each final surface. It must check affirmative conclusions, unsupported negative claims, understated identifiers/content, conditions, unresolved topics, privacy-safe redaction and whether a reader sees critical facts immediately. Reading only checker A's conclusion is insufficient. General disclaimers cannot substitute for reporting a known material dataflow.

Use two genuinely separate reviewer agents with distinct identities, neither the report author. Each records its scope, finding/evidence IDs, critical findings, residual limits, issues and verdict. Neither reviewer may silently approve an unresolved material disagreement. Fix supported errors, preserve contrary evidence, and rerun the affected check. Do not manufacture reviewer identities, fill review results on their behalf, or turn machine validation into a claim of independent cognition.

## Freeze and check the deliverables

Finalize all findings, evidence, coverage and renderings first. Preserve an explicit coverage record stating which requested questions were inspected, partial, unresolved or inapplicable and why; include it among the deliverables. Save the proposed user-facing conclusion in a case-owned Markdown file when its wording carries material conclusions. Freeze those exact files with the bundled handoff helper, then have the two reviewers examine that package and write their own review JSON files. Any changed index, evidence or deliverable invalidates the snapshot and requires a new package and renewed review.

```powershell
python -B "<skill-root>\scripts\handoff.py" prepare --case "<case>" --author-id "<author-agent>" --deliverable Summary.md --deliverable Review.md --deliverable viewer.html --deliverable viewer-redacted.html --deliverable work/delivery-review/Coverage.md --deliverable work/delivery-review/Final-Response.md
python -B "<skill-root>\scripts\handoff.py" check --case "<case>" --review work/delivery-review/evidence-review.json --review work/delivery-review/report-review.json
```

The helper's `--help` and emitted package identify the exact review schema and required finding IDs. Checker A uses role `evidence`; checker B uses role `report`. Reviews bind to the package SHA-256, declare their own identity, cover every finding and cite examined evidence. Both acknowledge the union of material findings they independently nominate. Active observed/inferred telemetry, authentication, credentials and encryption findings are a minimum material set, not an exhaustive risk classifier. The report reviewer records an exact explanatory excerpt for each material finding on the summary and selected authored Markdown report surfaces; this can be a privacy-safe abstraction for restricted findings. A repeated title, a blanket safety caveat or the existence of a link is not a meaningful explanation.

Missing/stale reviews, incomplete finding coverage, unresolved blockers and changed files fail the delivery check. A partial investigation can pass report review only when the partial scope and remaining gaps are accurately communicated; its case status remains partial. If new evidence exposes a critical gap, continue the authorized work and refresh the package rather than bypassing the failed review. Keep old packages/reviews as historical records when using `prepare --replace`.

The helper checks declared coverage, snapshot integrity, reviewer-record structure and quoted excerpts. It cannot prove that an agent is independent, that an excerpt faithfully represents the evidence, or that every undiscovered behavior has been found. The two real reviews provide the semantic check. Describe the result as independently reviewed within the recorded scope, never as a guarantee of zero missed behavior.
