# Final Verification and Honesty Gate

The coordinator performs these checks. Agent assurances and generated prose are not substitutes.

## 1. Manifest and internal consistency

Run the bundled validator:

```powershell
python "<skill-dir>\scripts\validate_dossier.py" "<review-directory>"
```

It checks the required 12-file manifest and basic non-empty structure; it does not prove correctness. Also confirm:

- IDs are unique and consistent across files;
- severity counts equal retained findings;
- workload, trace, metric, experiment, invariant, knowledge, automation, and action IDs resolve;
- both major conclusions match their candidate tables and the action plan;
- `README.md` coverage matches detailed inventories;
- raw `evidence/` artifacts are linked and scratch artifacts are not product outputs;
- clean-area statements name what was actually audited.

## 2. Citation and retained-excerpt verification

Reopen every retained finding's decisive citation and every ordinary BEFORE block against the final reviewed baseline. For a safety-redacted/omitted block, verify the underlying line without copying the protected value and confirm the redaction is explicit.

Then perform deeper end-to-end spot checks of:

- 3-5 of the most severe finding citations, or all if fewer;
- up to three strongest architectural-keystone citations and at least one rejected candidate;
- strongest engineering-system-bottleneck evidence and at least one rejected candidate;
- callers/state/failure paths for the spot-checked findings, beyond the already completed line check;
- a representative stage from each critical full-stack trace;
- any citation supplied by another model that changed a verdict.

If a selected conclusion has fewer citations, verify all. For an insufficient-evidence outcome, verify the decisive gap/rejection evidence. Correct line drift everywhere the same citation appears.

Scan the complete dossier, optional `evidence/`, and retained prompts for credentials, tokens, private keys, personal data, proprietary excerpts outside the approved retention context, and accidental bulk source/log duplication. Remove or safety-redact only review-owned copies; never alter the source evidence. Record any omission that limits independent auditability.

## 3. Executed evidence verification

For each claimed test, build, benchmark, or experiment confirm:

- exact artifact hash/baseline, command/procedure, working directory, and timeout;
- enforced isolation, credential/network status, and expected/observed effects;
- start/completion, native exit status, duration, stdout/stderr excerpt or linked raw artifact, and retries;
- environment/configuration and tests discovered versus executed;
- workload inputs, metric/unit, samples, and confounders where measured;
- conclusion does not exceed what the observation proves;
- gated or skipped steps are visibly `NOT RUN`.

A timeout yields zero positive evidence. A stale prior artifact does not prove the reviewed baseline. A successful build does not prove runtime behavior. A single unrepresentative microbenchmark does not establish product improvement.

## 4. Coverage verification

Recompute or spot-check source file/line totals against the inventory. Confirm the denominator excludes only recorded paths. Keep separate:

- first-party source audited;
- files merely inventoried/surveyed;
- critical workloads/flows traced;
- runtime experiments defined and executed;
- independent challenge roles completed;
- external/live surfaces unavailable.

Never use a source-line percentage to imply workflow or runtime coverage.

## 5. Baseline drift and filesystem boundary

Compare the captured pre-review boundary inventory with a post-review inventory to detect added, removed, and metadata-changed paths; compare stored first-party hashes where captured. Also run an mtime audit using canonical path ancestry, never a raw string prefix:

```powershell
$cutoffUtc = (Get-Date '<review start timestamp>').ToUniversalTime()
$reviewRoot = [IO.Path]::GetFullPath('<review-directory>').TrimEnd('\','/')
$reviewPrefix = $reviewRoot + [IO.Path]::DirectorySeparatorChar
$comparison = [StringComparison]::OrdinalIgnoreCase
Get-ChildItem -LiteralPath '<project-root>' -Recurse -File |
    Where-Object {
        $fullPath = [IO.Path]::GetFullPath($_.FullName)
        $insideReview = $fullPath.StartsWith($reviewPrefix, $comparison)
        $_.LastWriteTimeUtc -gt $cutoffUtc -and -not $insideReview
    }
```

Validate that both canonical roots have the intended ancestor relationship and reject/record reparse-point escapes while inventorying. A sibling such as `<review-directory>-old` is outside the review and must not be filtered out. Investigate every pre/post or mtime result before assigning responsibility. Compare tracked content with read-safe Git commands where available and ask about concurrent processes when needed. A removed path has no final mtime, and mtime movement can be user work, a generated artifact, or a boundary violation; neither the mtime scan nor `git status` is sufficient alone.

Also verify:

- no source/config/test/build/changelog/Git metadata was changed by the review;
- no build/cache/output escaped the review directory;
- original baseline and any drift are recorded;
- `.scratch/<run-id>/` was removed after transfer, or retained and disclosed;
- no commit, push, upload, ticket, release, dependency installation, or external mutation occurred.

Filesystem hash/mtime/Git checks do not detect registry, process, service, network, cloud, credential, or other persistent effects. Those require preventive isolation and captured observations. Never describe a post-run filesystem audit as proof that an unsafe command was contained.

If the boundary was violated, stop, preserve evidence, report exact paths/effects and recoverability, and do not conceal it by deleting or reverting user-owned changes.

## 6. Honesty checklist

- [ ] Every retained finding is `CONFIRMED` or `PLAUSIBLE` with a named evidence basis.
- [ ] Every ordinary BEFORE block is verbatim from the final reviewed baseline; every safety-redacted/omitted block is explicitly labeled and locally verified without copying protected values.
- [ ] Static, current execution, measured, historical, external, and inferred evidence are not conflated.
- [ ] Finding verdict, evidence basis, and engineering state are not conflated.
- [ ] `HYPOTHESIS`, `BUILT`, `TESTED`, `VERIFIED`, `AUTOMATED`, and `PRODUCTION-READY` are not silently promoted.
- [ ] Source, workflow, runtime-evidence, and independent-review coverage are separate.
- [ ] Performance claims have comparable measurements or are labeled risks/opportunities.
- [ ] Workloads have representativeness evidence or are explicitly provisional.
- [ ] Failed, skipped, timed-out, inconclusive, blocked-disclosure, and single-model passes are recorded.
- [ ] Memory/prior-review claims are reverified or marked not reverified.
- [ ] Architecture candidates preceded selection; scope/confidence match evidence.
- [ ] Engineering-system candidates preceded selection; observed progress cost supports the winner.
- [ ] Proposed migrations and experiments are incremental, testable, reversible, and docs-only.
- [ ] Knowledge cards do not claim a fix the review did not implement and verify.
- [ ] `docs/` Git-ignore status and anything that outlives the review are reported.
- [ ] The filesystem write-boundary audit was completed and investigated.

## 7. User handoff

Lead with the outcome, not process. State:

1. most consequential verified finding/conclusion and strongest evidence;
2. severity totals and workload/measurement status;
3. model disagreement that materially changed a verdict;
4. clickable review directory/files;
5. exact limits and gates still open.

Do not claim complete, clean, fixed, optimized, or production-ready beyond the verified dimensions.
