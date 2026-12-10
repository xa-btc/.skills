# Twelve-File Dossier Specification

Use one collision-safe date label for every project in the same batch. All required files exist even when an area is clean or evidence is unavailable; a heading, audited scope, and canonical `CLEAN`, `NOT APPLICABLE`, or `INSUFFICIENT EVIDENCE` declaration can be sufficient. Do not pad a file to satisfy a size target.

## Canonical file ownership

| File | Required contents |
|---|---|
| `README.md` | date/baseline, reviewers/models, method, scope/exclusions, separate source/workflow/runtime coverage, artifact manifest, severity table, and one-row ID/link summaries of top findings, both keystones, workload/measurement status, prior-review delta, and known limitations; full records remain in their canonical files |
| `01-overview.md` | purpose/features, stack/dependencies, directory/module map, entry points, verified runtime topology with citations, configuration and build/release flow, state/persistence inventory, memory/prior-claim verification table |
| `02-architecture.md` | Mermaid layer/runtime diagram, cited full-stack workload traces, state ownership/lifecycle, data/control/error/concurrency flows, coupling and extension points, candidate table, architectural keystone, cross-domain synthesis |
| `03-errors.md` | all retained defects severity-ranked in the finding format; clean domains stated with audited evidence |
| `04-suggestions.md` | non-bug, non-architectural alternatives and concrete docs-only design examples after architecture adjudication, with real BEFORE and proposed AFTER; keystone examples or insufficient-evidence prerequisites may link to the winner in `02` without repeating its candidate selection |
| `05-security.md` | assets/trust boundaries, attack surface, secrets/privacy, authn/authz, injection/parsing, dependency/runtime risks, abuse/failure paths, BEFORE/AFTER proposals, evidence limits |
| `06-tests-build.md` | what existing tests/builds actually prove versus appear to prove, static versus historical/current execution evidence, hermeticity/flakiness, CI/release gaps, durable workload regression tests and acceptance-oracle design; executed gate evidence lives in `10` and next required gates in `08` |
| `07-codex-crosscheck.md` | actual agents/providers/models, exact prompts/commands or task roles, pass outcomes/exit codes including failures, agreement/adjudication matrix, misses/rejections/overrules, architecture/evidence/bottleneck challenges |
| `08-action-plan.md` | ranked IDs, severity/leverage, effort, fix risk, dependencies, current/next engineering state, required evidence/authority, P0/P1/P2 order, keystone stages, bottleneck action, prior-review delta |
| `09-workloads-baselines.md` | workload charter/cards, representativeness, success/failure constraints, reproducers, metric definitions, normalized baseline snapshots, environments/confounders, workload/flow coverage, missing-runtime gates; reference `EXP-*` rather than copying execution narratives |
| `10-experiments-evidence.md` | authority/safety envelope, chronological current-bottleneck timeline, compact experiment ledger, hypotheses/alternatives, exact executions, decision rules, raw outcomes/deltas including negative/inconclusive evidence, model updates, current artifact state-gate ledger |
| `11-ai-engineering-system.md` | AI-engineerability verdict/evidence, observability, interfaces/state/determinism/synchronization, invariant registry, retained-knowledge ledger, repeated work/automation register, recursive-engineering candidates, engineering-system bottleneck |

Keep a fact in one canonical file and reference its ID elsewhere. In particular, full-stack architecture stays in `02`, durable tests stay in `06`, independent-review results stay in `07`, and final remediation order stays in `08`. Do not add separate files that duplicate them.

The bottleneck timeline lives in `10`; final engineering-system candidate comparison/conclusion lives in `11`; resulting action order lives in `08`; `README` carries only its headline and link.

Optional raw evidence belongs in `evidence/`; temporary work belongs in `.scratch/<run-id>/`.

## Coverage block

Place this near the top of `README.md` and expand it with real numbers:

| Coverage dimension | Audited/executed | In-scope total | Honest statement |
|---|---:|---:|---|
| First-party files | | | |
| First-party lines | | | |
| Major entry points | | | |
| Critical workload/flow traces | | | |
| Defined experiments/benchmarks executed | | | |
| Independent challenge roles completed | | | |

Name inventoried/surveyed but unaudited areas and unavailable runtime surfaces. Do not convert unknown totals into percentages.

## Finding format

````markdown
### <PREFIX>-E-001 - <title>
Severity: Critical/High/Medium/Low
Verdict: CONFIRMED/PLAUSIBLE
Evidence basis: STATIC/CURRENT EXECUTION/MEASURED/HISTORICAL/EXTERNAL
File: src/x.cpp:123
Workload/trace: <IDs or N/A>
Category: <correctness/security/concurrency/etc.>
Found by: <actual reviewer/model identities>
Failure scenario: <concrete input/state -> wrong behavior, crash, exposure, or loss>
Evidence and scope: <why the cited path/result proves the precise claim and what remains unverified>

BEFORE (verbatim from reviewed baseline):
```<language>
<real code>
```

AFTER (docs-only proposal; HYPOTHESIS, UNBUILT, UNTESTED):
```<language>
<proposed code>
```

Next evidence gate: <test/workload/measurement needed to advance the proposal>
````

Every ordinary BEFORE block is copied verbatim and line-checked after composition. **Safety exception:** never reproduce credentials, tokens, private keys, personal data, or exploit-ready secret material. Omit it or replace only the sensitive span with an explicit `<REDACTED: reason>` marker, label the block `SAFETY-REDACTED - NOT VERBATIM`, retain the real `file:line` locally only when safe, and record how the mechanism was verified. When an AFTER block would mislead or the correct design is not established, give an evidence-acquisition prerequisite instead of invented code.

## Architectural keystone format

```markdown
## Architectural Keystone - <single change or No defensible recommendation>
Verdict: CONFIRMED/PLAUSIBLE/INSUFFICIENT EVIDENCE
Confidence: High/Medium/Low/N/A
Scope: Project-wide/Audited surface only
Constraint: <root constraint and concrete cost>

### Evidence and affected change/workload paths
<verified file:line evidence across representative flows>

### Candidates considered
| candidate | current constraint | strongest evidence | affected flows | long-term value | effort/risk | why not winner |

### Safe incremental strategy or evidence-acquisition plan
<first seam, order, compatibility, regression/observability, rollback, completion, risks; or bounded evidence needed>
```

High confidence requires verified causal evidence across multiple flows. Medium means the constraint is verified while benefits or migration effects retain uncertainty. Low is a provisional leader under partial evidence. Confidence never upgrades scope or coverage.

## Workload and metric formats

Use stable `WL-*`, `TR-*`, and `MET-*` IDs.

```markdown
### WL-01 - <user/job goal>
Actor or maintenance job:
Trigger, entry point, and inputs:
End-to-end trace: TR-01
Scale/distribution:
Success signal:
Reliability/latency/quality/resource/usability constraints:
Important failure and impact:
Representativeness evidence:
Runnable here: Yes/No/Partial
Coverage: Executed/Traced/Surveyed/Not audited
```

```markdown
### MET-01 - <metric on workload>
Status: DEFINED_NOT_RUN/BASELINED/COMPARED/REPRODUCIBLE
Artifact/baseline:
Environment/configuration:
Method and collection point:
Warm-up/runs/samples:
Unit and decision rule:
Observed value/result:
Variability/confounders:
Evidence artifact:
Conclusion and limit:
```

For `DEFINED_NOT_RUN`, write no observed value. `REPRODUCIBLE` requires an observed repeat of the recorded protocol, not a prospective claim. Targets/limits require a real source; unknown is acceptable.

## Full-stack trace format

Keep these in `02-architecture.md`:

```markdown
### TR-01 - <workload and outcome>
| stage | component/call | state read/write | concurrency/failure behavior | observability | evidence | status |
|---|---|---|---|---|---|---|
```

Include consequential success, error, cancel, retry, and timeout paths. Mark external or unavailable layers rather than guessing.

## Experiment and feedback format

````markdown
### EXP-001 - <decision reduced>
Objective:
Current bottleneck:
Hypothesis/question:
Alternatives still credible:
Smallest safe probe/change:
Workload and baseline:
Measurement/oracle and decision rule:
Artifact scope: existing project/scratch prototype/docs-only proposal
Execution boundary and authority:
Artifact/commit/hash:
Environment/configuration:
Command/procedure and working directory:
Timeout and resource limits:
Isolation mechanism:
Credential/network status:
Expected effects/writes:
Native exit code and duration:
Tests discovered/executed, if applicable:
Observed effects/writes:
Observed result and raw evidence location/excerpt:
Retries and confounders:
Learning/model update:
Next highest-value action:
Current and next engineering gate:
````

Use one entry per meaningful evidence action, not per shell command. Preserve failed and inconclusive attempts when they changed the plan or explain a limit. An unexecuted entry says `NOT RUN - <reason>` and never fills evidence with a predicted result.

Also include:

```markdown
| iteration | current bottleneck | chosen evidence action | observed result | revised model/bottleneck |
```

```markdown
| subject ID | artifact scope | current state | evidence satisfying state | missing next gate | independent verifier |
```

## AI engineering system formats

Do not use an arbitrary numeric maturity score.

```markdown
| dimension | Strong/Mixed/Weak/Unknown | file:line or execution evidence | cost to engineering/AI reasoning | improvement/action ref |
```

Dimensions include interfaces, state ownership, determinism, observability, synchronization, reproducibility, invariant enforcement, component boundaries, verification automation, feedback speed, change amplification, and information accessibility.

```markdown
| INV ID | invariant | owner/scope | current enforcement | observable check | violation signature | evidence | missing guard |
```

```markdown
| KN ID | issue | root cause | misleading symptom | failed approach | successful experiment/EXP ID | decisive evidence | known/proposed fix plus engineering state | invariant/regression protection | reusable test/assertion/diagnostic/doc target | refs |
```

```markdown
| AUT ID | repeated work | observed frequency/cost | proposed automation | acceptance criterion/evidence if executed | destination | dependency/action ID |
```

Do not claim a successful/final fix when the docs-only review did not implement and verify it.

## Engineering-system bottleneck format

```markdown
## Engineering-System Bottleneck - <single constraint or No defensible selection>
Verdict: CONFIRMED/PLAUSIBLE/INSUFFICIENT EVIDENCE
Confidence: High/Medium/Low/N/A
Scope: <workloads/teams/environments actually evidenced>
Constraint: <what currently limits validated progress and its observed cost>

### Candidate comparison
| candidate | observed loop/cost | decisive evidence | affected work | improvement leverage | effort/authority | why not winner |

### Highest-information next action
<smallest permitted action that improves or tests this bottleneck, decision rule, artifact/state gate, and rollback if applicable>
```

This conclusion is distinct from the architectural keystone and may identify workload evidence, observability, environment access, build/test latency, manual verification, or an approval flow rather than source architecture.

## Prior-review delta

For every prior finding or claim used, record:

`prior ID/claim | prior baseline | current file:line/evidence | fixed | still open | regressed | not reverified | notes`

Prior prose is never current proof.

Use this separate table in `01-overview.md` for memory, user, changelog, ticket, and prior-review claims:

`claim | source/baseline | verified? | current file:line or execution evidence | verdict/limit`

## Continuous optimization questions

In `11-ai-engineering-system.md`, answer from evidence or mark unknown:

1. What is currently slowest?
2. What is most fragile?
3. What consumes the most engineering time?
4. What requires repeated human intervention?
5. What information is repeatedly hard for AI/reviewers to obtain?
6. What redesign or automation would make the next verified iteration cheaper?

Do not turn these into six forced recommendations. Use them to develop the engineering-system candidate table and select only evidence-supported leverage.
