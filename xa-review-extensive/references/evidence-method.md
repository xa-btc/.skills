# Evidence and Empirical Review Method

Use this guide while tracing, testing, measuring, and adjudicating claims.

## Separate three axes

Every retained claim has a verdict, evidence basis, and artifact-specific engineering state.

| Axis | Values | Meaning |
|---|---|---|
| Finding verdict | `CONFIRMED`, `PLAUSIBLE`, `DISPROVED`, `INSUFFICIENT EVIDENCE` | whether the precisely worded claim survived verification at its stated scope |
| Evidence basis | `STATIC`, `CURRENT EXECUTION`, `MEASURED`, `HISTORICAL`, `EXTERNAL`, or a named combination | what kind of observation supports it |
| Engineering state | `HYPOTHESIS`, `BUILT`, `TESTED`, `VERIFIED`, `AUTOMATED`, `PRODUCTION-READY` | maturity of the specifically named artifact or behavior |

Engineering states require:

| State | Minimum evidence |
|---|---|
| `HYPOTHESIS` | proposed explanation/change; not implemented or established |
| `BUILT` | exact command completed for the identified artifact |
| `TESTED` | named tests/workload actually executed, with discovered/executed counts and outcome |
| `VERIFIED` | the intended claim survived an independent oracle or materially independent evidence source; an identical rerun establishes repeatability, not truth |
| `AUTOMATED` | noninteractive repeatability was demonstrated |
| `PRODUCTION-READY` | regression protection, failure handling, observability, deployment/rollback, and operational risks were addressed |

These are claim- and artifact-specific, not project badges. Static inspection can `CONFIRM` a source mechanism without confirming runtime incidence. A scratch prototype can be `BUILT` or `TESTED` only as a scratch prototype; the project proposal remains `HYPOTHESIS; UNBUILT; UNTESTED`. A second model reading the same excerpts is interpretive corroboration, not `CURRENT EXECUTION`, `MEASURED`, or `VERIFIED` behavior.

## Evidence strength rules

- Reopen every cited file at the cited line in the final baseline.
- Trace enough caller, state, error, and output paths to prove the failure scenario; a suspicious line alone is usually a lead.
- Treat comments, changelogs, tickets, prior reviews, and memory as claims to verify.
- A data/upstream behavior claim may have no same-named symbol. Verify handling code, fixtures/logs, and upstream evidence rather than searching only for a phrase.
- Distinguish a current mechanism from a hypothetical scale risk. A demonstrated hot-path mechanism can support a `PLAUSIBLE performance risk`; only representative measurement supports a bottleneck, regression, or optimization claim.
- Record negative and inconclusive results. A timeout, zero-test run, partial output, refusal, skipped command, or wrong environment contributes zero positive corroboration.
- Date external evidence and preserve a hash or decisive excerpt when it could drift.

## Full-stack workload tracing

For each critical workload, follow the applicable path:

`input -> API/UI -> validation -> state owner -> processing -> concurrency -> persistence/network -> framework/OS/hardware -> rendering/output -> user-visible result`

In `02-architecture.md`, record:

`stage | component/call | state read/write | synchronization | failure behavior | observability | file:line/evidence | status`

Mark layers `NOT APPLICABLE`, `EXTERNAL UNVERIFIED`, or `GAP`; do not force every system to have every layer. Trace consequential error, cancel, retry, and timeout paths as well as success.

A project-wide architecture claim needs evidence from major entry points, state owners, and representative workload/change paths. Otherwise use `Scope: Audited surface only`.

## Measurement discipline

Before calling something faster, cheaper, smaller, more reliable, regressed, improved, or optimized, capture a comparable baseline. A defensible measurement record includes:

- workload ID and representativeness evidence;
- exact artifact/commit/hash;
- environment, hardware/runtime versions, configuration, and relevant external state;
- exact command, working directory, timeout, isolation, credentials/network state, and anticipated effects;
- warm-up, run count, samples, aggregation, and variability/noise treatment where applicable;
- metric definition, unit, and collection point;
- exit code, duration, actual observed effects, raw evidence location/excerpt, and retries;
- observer effects and confounders;
- result and whether it supports, falsifies, or fails to distinguish the hypothesis.

Measurement statuses:

- `DEFINED_NOT_RUN`: reproducible workload/metric exists but was not executed;
- `BASELINED`: current behavior was measured;
- `COMPARED`: comparable alternatives/baselines were measured;
- `REPRODUCIBLE`: the same recorded protocol was actually repeated in an authorized contained run, with compatible evidence; a merely repeatable-looking procedure remains `DEFINED_NOT_RUN`, `BASELINED`, or `COMPARED` as applicable.

Never invent a target or backfill samples. Do not compare materially different builds/environments without naming the confounder. Measurement without a matched baseline cannot support improvement or regression.

## Experiment design

Use the smallest permitted action that can change the decision. Each experiment entry contains:

```text
Objective:
Current bottleneck:
Hypothesis/question:
Alternatives still credible:
Smallest safe probe/change:
Workload and baseline:
Measurement/oracle and decision rule:
Execution boundary and authority:
Observed result:
Conclusion/learning:
Next highest-value action:
Artifact state/gate:
```

If it was not run, leave `Observed result` as `NOT RUN - <reason>` and keep predictions explicitly hypothetical. A docs-only `AFTER` block is not an experiment. An isolated throwaway prototype may test a hypothesis only within enforced containment and must never be represented as a source fix.

After every meaningful result update the problem model, candidate ordering, current bottleneck, and next action. Do not repeat a test that reveals no new information.

## AI-engineerability audit

Assess whether future agents and humans can obtain reality quickly. Use evidence rather than a numeric maturity score.

| Dimension | Evidence to inspect | Typical constraint |
|---|---|---|
| Interfaces | public boundaries, schemas, validation, contracts | implicit or duplicated contracts |
| State ownership | lifecycle, mutation points, persistence authority | hidden/global state or competing owners |
| Determinism | time, randomness, ordering, external dependencies | irreproducible behavior/tests |
| Observability | structured logs, metrics, traces, correlation, redaction | failures cannot be localized |
| Synchronization | locks, queues, cancellation, idempotency, invariants | timing-dependent behavior |
| Testability | seams, fixtures, fakes, workload-level checks | only manual or over-mocked verification |
| Environment | setup, pinned dependencies, repeatable commands | machine-specific/manual knowledge |
| Change amplification | representative feature/change paths | one change requires many coupled edits |
| Feedback speed | build/test/diagnostic latency and reliability | slow or noisy iteration loop |
| Information access | discoverability of contracts, failures, and decisions | agents repeatedly rediscover context |

For each constraint cite current evidence, affected workloads/change paths, concrete engineering cost, and the smallest useful improvement. Also record strong mechanisms worth preserving.

## Architecture and engineering-system candidates

Develop 2-4 evidence-supported candidates for each conclusion before selecting a winner. Compare by reach, causal evidence, reduced defect/change amplification, testability/observability gain, feature-enabling value, effort/risk, reversibility, and required authority. Avoid artificial numeric scores.

### Architectural keystone

Prefer evidence across at least two independent workflows/modules. Trace the root constraint, not file size, aesthetic preference, or an isolated symptom. Give a safe incremental docs-only strategy with first seam, dependencies, compatibility, regression protection, observability, rollback, completion criteria, and risks.

### Engineering-system bottleneck

Consider workload uncertainty, architecture, compilation/test latency, observability, unreliable tests, environment setup, manual procedure, missing automation, API knowledge, performance, verification, and human approval. Select what currently limits validated progress most, not what is easiest to document.

Support the winner with observed blocked/slow loops, repeated manual work, measurement, missing evidence that prevents decisions, or verified change amplification. If absent, use an insufficient-evidence conclusion and name the bounded observation needed.

## Preserve winning knowledge

For each difficult confirmed issue, capture when known:

`root cause | misleading symptom | failed/disproved approaches | decisive evidence | proposed/known fix | invariant | regression check | reusable automation/doc target`

Do not claim a final fix if the review did not implement and verify one. Convert discoveries into proposed durable tests, assertions, documentation, diagnostics, or automation in `11-ai-engineering-system.md`; source changes remain outside the review.
