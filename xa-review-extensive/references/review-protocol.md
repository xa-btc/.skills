# Review Protocol

Use this protocol to scope and coordinate an extensive review. It governs evidence acquisition, not source implementation.

## 1. Record the baseline before dispatch

Capture:

- review start timestamp with timezone;
- exact project path and canonical resolved path;
- repository root, HEAD commit, branch, and dirty/untracked state when Git exists, using read-safe Git invocation such as `git --no-optional-locks ...` and recording the exact command;
- top-level directory map;
- first-party file inventory and line counts;
- largest first-party files and language/stack;
- existing `docs/xa/` reviews;
- whether `docs/` or `docs/xa/` is ignored;
- known build/runtime environment and whether it is available;
- explicit user constraints and actions requiring separate authority.

Use the user's timezone when stated, otherwise the environment's local timezone, and record it. Resolve the date-folder collision before other writes: resume only a matching incomplete run whose baseline/run identity can be proven; otherwise choose the lowest unused `M.D.YYYY-N` suffix without overwriting. For a batch, choose one label unused across all target projects.

After creating/selecting the run-owned review directory but before dispatch or evidence actions, capture a pre-review boundary inventory outside that directory. Record canonical relative paths, file/directory kind, length, and UTC mtime for the full tree; add SHA-256 for first-party/source files when proportionate. This prestate is required to detect deletions and new paths that a final mtime-only scan cannot see. Store it only under the review scratch directory.

Use `scripts/review_inventory.py` when Python is available. It prints a deterministic candidate source inventory without writing to the project:

```powershell
python "<skill-dir>\scripts\review_inventory.py" "<project-root>" --format markdown
```

Redirect output only into the run-owned review directory. Cross-check unusual layouts manually; no generic extension list proves first-party ownership.

The helper covers candidate source extensions, not the full review surface. Manually inventory first-party tests, project/build files, manifests, schemas, configuration, assets that affect behavior, and dependency/lock files such as `.csproj`, `.sln`, `package.json`, JSON/TOML/YAML/XML, props/targets, and CI definitions. State which denominator each inventory supports.

The helper's root `.gitignore` rules are only leads. When Git exists, determine effective ignore status for the actual dossier paths with `git --no-optional-locks check-ignore -v` (including nested, global, negated, and `.git/info/exclude` behavior) and record the command/result. Do not infer effective status from one text file.

### Universal exclusions

Apply these to inventory, coverage, searches, mirrors, and reviewer prompts unless the user explicitly places one in scope:

`backups`, `build`, `bin`, `obj`, `x64`, `out`, `__pycache__`, `vcpkg*`, `.git`, `node_modules`, `Previous Releases`, `github_release`, generated/vendor/dependency trees, `*.bak-*`, and timestamped copies such as `* - 20*.cpp|h|cs`.

Do not silently exclude generated code that is edited or owned as first-party. Record the rationale for every project-specific exclusion.

## 2. Define coverage in three dimensions

Do not collapse coverage into one percentage.

| Dimension | Required accounting |
|---|---|
| Source | first-party files and lines opened deeply / total in scope; name surveyed-only areas |
| Workflow | representative workloads and entry points traced end to end / identified critical set |
| Runtime evidence | experiments, tests, and benchmarks executed / defined; name unavailable environments |

Also distinguish:

- **Inventoried:** counted and classified;
- **Surveyed:** skimmed or searched for risk signals;
- **Audited:** read sufficiently to support or clear claims;
- **Executed:** exercised with an observed command/result.

`Inventoried` or `surveyed` never means `audited`. A passing test exercises only its demonstrated path.

## 3. Establish real workload cards

Use product docs, entry points, existing tests, logs, telemetry, issue evidence, and user context to define a small representative set. Each card records:

`ID | actor/user | goal | entry point | inputs/scale | success signal | important constraints | failure impact | evidence of representativeness | runnable here?`

Prefer workloads that cover materially different state, integration, concurrency, or output paths. Do not manufacture traffic mix, latency budgets, hardware, or business importance. If these are unknown, mark them unknown and identify the cheapest way to learn them.

## 4. Classify evidence actions before execution

An installed tool is not automatically available. Classify the proposed action:

### Passive evidence - allowed by default

- source, existing docs, logs, artifacts, configs, schemas, and Git history/status only with read-safe flags (for example `git --no-optional-locks -C <root> status --porcelain=v2 --untracked-files=all`) and observed no-write behavior;
- OS/tool operations proven to read data without executing repository code, contacting remote systems, starting persistent processes, acquiring a write lock, or changing project/user state;
- parsing or transforming copied evidence under the review directory.

Repository scripts and binaries are untrusted executable code. Their `--help`, `--version`, `list`, discovery, validation, or `--dry-run` modes are not passive merely because of the flag; inspect and contain them like any other execution.

Historical logs or CI output remain `HISTORICAL` unless artifact hashes and relevant environment match the reviewed baseline.

### Contained empirical evidence - allowed only with enforced containment

- an isolated probe, build, test, or benchmark whose live project is read-only;
- the run-owned review scratch/evidence area is the sole writable location;
- temp, cache, outputs, coverage, and test databases are redirected there;
- credentials and network are absent unless separately authorized;
- child-process, timeout, and resource limits are known;
- mirror or artifact equivalence is recorded.

A prompt, `cwd`, output flag, copied tree, or planned cleanup does not enforce containment. Tests and builds are arbitrary code. If the environment cannot prevent source, profile, registry, service, network, or external writes, do not execute them under this skill.

### Live, externally stateful, or materially heavy evidence - outside the default review

Production/staging/game/trading actions, migrations, service lifecycle changes, dependency restore/install, package publication, load/stress tests, hardware-intensive profiling, paid API use, large downloads, or any effect that cannot be bounded requires a separate explicit gate. Record `NOT RUN - AUTHORIZATION/CONTAINMENT BLOCKED` when this is the only useful validation.

Provider availability is not consent to transmit proprietary code, credentials, logs, or personal data. Minimize and redact approved external excerpts.

## 5. Select bounded dispatch

Choose by risk topology as well as line count:

| Audited surface | Suggested shape |
|---|---|
| Under about 5,000 first-party lines | one lead plus an independent challenger; target 100% first-party file coverage |
| About 5,000-15,000 lines | risk-prioritized lead or 2-3 domains plus a synthesizer; quantify unaudited lines |
| Over about 15,000 lines, mixed stacks, or several runtime processes | split by 3-5 evidence domains, bounded by available concurrency, then one synthesizer |

Useful domains include core/state/correctness, integration/persistence/network, UI/output, security/operations, tests/build/observability, and workloads/performance. Assign complete call paths where possible; arbitrary directories hide cross-boundary defects.

Give every reviewer:

- exact project path and baseline;
- exact domain, file inventory, workload/trace IDs, and exclusions;
- exact write boundary and private scratch subdirectory;
- prior reviews as informational leads only;
- user or memory constraints as hypotheses/constraints, never unverified code facts;
- required finding/evidence format;
- assigned independent-challenge role;
- fallback to return findings as text if writes are blocked;
- instruction to save incrementally.

Include this anti-padding clause verbatim in every reviewer assignment:

> No padding. If an area is genuinely clean, say so in one line and move on. A precise short list beats a long speculative one. Report a small number of real defects rather than a large number of weak ones.

Also include the exact candidate-finding verification gate from `SKILL.md`.

Each reviewer gets a unique directory such as `.scratch/<run-id>/<project>/<domain>/`. Never share predictable prompt/output filenames across reviewers.

A shared writable agent harness is not filesystem containment. Such agents may perform passive inspection and return text, but must not execute project code, builds, tests, probes, or external providers. Give them no write-producing assignment. If the environment requires prevention rather than policy compliance for all writes, do not dispatch them against the live tree; use a genuinely read-only approved environment or complete the pass locally and record the limit.

## 6. Run an information-gain loop

Maintain a short queue of material uncertainties. For the current highest-leverage uncertainty:

1. State a falsifiable hypothesis or question.
2. List 2-4 credible explanations or approaches when the problem is genuinely ambiguous.
3. Choose the cheapest permitted observation that distinguishes them.
4. Execute it only within its evidence class.
5. Record the exact result, including failure or inconclusive output.
6. Update the system model and reorder the queue.

Do not build several complete proposals when a source trace, focused artifact inspection, existing test result, or small contained probe can eliminate most. Do not repeat an experiment unless the changed condition is explicit.

For a gated experiment record the exact command/procedure, expected write/resource/external surface, required authority/isolation, decision rule, and why cheaper evidence was insufficient. Designing it is not executing it.

## 7. Synthesize across domains

The synthesizer must reopen decisive source and evidence. Explicitly reconcile:

- conflicting ownership/state models;
- duplicated validation or transformation across boundaries;
- symptom-level findings that share one root constraint;
- workload paths no single domain reviewer followed completely;
- static claims contradicted by runtime evidence;
- test coverage that appears broad but misses user-visible outcomes;
- architecture candidates versus engineering-feedback-loop candidates.

Scratch findings age quickly when the tree changes. Save returned text immediately, then reverify it before transfer.

## 8. Stop conditions

Stop iterating when all high-impact uncertainties are verified, disproved, or bound to a named unavailable environment/authority; further permitted checks have low expected information gain; and the dossier can state its coverage honestly.

Do not stop merely because a plan exists or a model produced a confident answer. Do not continue merely to increase finding, agent, pass, or page counts.

## Failure recovery

- If a reviewer fails or is rate-limited, inspect its private scratch output and resume the same bounded assignment; do not restart completed work.
- If a reviewer cannot write, capture its returned text immediately in the coordinator-owned scratch area, then reverify before transfer.
- If coverage is partial, extend the same dossier and ID sequences for the uncovered surface; do not create a competing report set.
- If the tree changes, record the new state and reverify affected citations and artifact hashes before synthesis.
- If an experiment causes an unexpected write or external effect, stop further execution, preserve evidence, investigate ownership, and do not auto-revert or hide it.
- If independent providers are unavailable, complete the strongest permitted single-model/multi-agent review and report the exact limit.
