---
name: xa-review-detailed
description: Run an exhaustive multi-model code review of one or more project folders and write a nine-file review dossier into docs/xa/M.D.YYYY/. Use when asked for a detailed XA review, a full/deep project review, an architecture review, an audit of a codebase, a multi-LLM review, or a review that must produce markdown files with before/after code. Covers scoping, domain splitting, evidence-ranked architectural improvement selection, Codex cross-checking, citation verification, and honest coverage reporting.
---

# XA Review Detailed

## Overview

An exhaustive review that produces a durable, auditable dossier on disk — not a chat summary. One Claude Opus 5 lead reviewer per project (or per domain, for large projects), corroborated by independent `gpt-5.6-sol` Codex passes (`high` by default; `xhigh` only for small hard adjudications), with every finding confirmed at a real `file:line` and every claim of coverage stated honestly.

**The output is nine markdown files per project under `docs/xa/<M.D.YYYY>/`.**

Every full review must also produce an **architectural keystone conclusion for the verified review scope**: either the single evidence-supported change with the greatest expected long-term value or an explicit finding that no recommendation survived verification. Treat it as a cross-domain synthesis, not a generic pattern recommendation or authorization to implement the change. Call it project-wide only when audited evidence represents the major entry points, state owners, and workflows; otherwise label it scope-limited.

Two rules override everything else:

1. **DOCS ONLY.** Never modify, create, or delete any file outside the review directory. Not source, not config, not changelogs, not `.gitignore`. If the user wants fixes applied, that is a separate follow-up they must ask for explicitly.
2. **Never claim more than you verified.** A finding you did not open at its line is not a finding. A file you did not read is not covered. A Codex pass that timed out is not corroboration.

## When to use

- "detailed XA review", "full XA review", "review these projects"
- Any request for a deep audit that should leave documentation behind
- Multi-project review sweeps
- Pre-release or pre-merge audits where provider diversity is wanted

For a quick single-perspective look at a diff, this is the wrong tool — use ordinary review instead.

---

## Step 1 — Check providers and confirm scope

Run the provider check first; do not hand-write the result.

```bash
for p in codex gemini agy opencode copilot qwen; do
  printf "%s:%s\n" "$p" "$(command -v $p >/dev/null 2>&1 && echo available || echo missing)"
done
printf "perplexity:%s\n" "$([ -n "${PERPLEXITY_API_KEY:-}" ] && echo available || echo missing)"
```

Report actual statuses. If only Claude and Codex are present, say so — it is a two-model review, not a fleet.

Then ask the user (AskUserQuestion) three things, unless the request already answers them:

- **Dispatch**: all projects in parallel / sequential / batched
- **Focus**: all areas (default) / correctness / architecture / security
- **Depth**: full before-after proposals docs-only (default) / summary-level

Run the Architecture Keystone Mission below for every full review. When the selected focus is architecture, make it the primary synthesis and final-report lead.

## Step 2 — Scope every project before dispatching

Never dispatch blind. For each target folder, establish:

```bash
# top level, first-party source counts, prior reviews, git state
ls "$p" | head -40
find "$p/src" "$p/include" -type f \( -name '*.cpp' -o -name '*.cs' -o -name '*.h' \) \
  -not -path '*/backups/*' -not -path '*/bin/*' -not -path '*/obj/*' 2>/dev/null | wc -l
ls "$p/docs/xa" 2>/dev/null
git -C "$p" log --oneline -3 2>/dev/null
grep -nE '^\s*/?docs/?\s*$' "$p/.gitignore" 2>/dev/null   # is docs/ ignored?
```

Record per project: real first-party line counts (excluding backups), largest files, language/stack, whether it is its own git repo, and whether `docs/` is gitignored.

**Check `docs/` gitignore status and tell the user.** A review written into an ignored directory will not survive a fresh clone. Do not silently "fix" the `.gitignore` — report it.

**Exclusion list** (apply everywhere): `/backups/`, `/build/`, `/bin/`, `/obj/`, `/x64/`, `/out/`, `/__pycache__/`, `/vcpkg*/`, `/.git/`, `/node_modules/`, `Previous Releases/`, `github_release/`, any `*.bak-*`, any `* - 20*.cpp|h|cs` timestamped copy.

## Step 3 — Decide the dispatch shape

| Project size | Shape |
|---|---|
| < ~5,000 first-party lines | One lead agent, demand **100% file coverage** |
| ~5,000–15,000 lines | One lead agent, risk-prioritised, honest coverage statement |
| > ~15,000 lines, or mixed stacks | **Split by domain**, 3 agents → scratchpad findings files → 1 synthesizer |

Set `$SCRATCH` to a new coordinator-owned directory **inside** the review directory, such as `$d/.scratch/<run-id>/`. Never place review scratch files in the source tree or a system temp directory. After transferring verified evidence and pass outcomes into the nine dossier files, remove only that run-owned scratch directory. If it must be retained after a failure, list it in Known limitations.

For the domain split, each agent writes to its **own** scratchpad file, then a synthesizer reads all of them and writes the nine docs. Domains that work well: money/core logic · integration (API/DB/network) · frontend/build/tests · UI/tests · orchestration.

**Give every agent its own scratchpad subdirectory** (`$SCRATCH/<project>/<domain>/`), not just its own findings filename. Agents pick predictable temp names for Codex prompts and outputs (`pass1.prompt`, `pass1.out`); with parallel reviewers in one directory those collide, and a reviewer can silently receive **another agent's output**. This happened twice in one run.

**Expect the harness to block subagent file writes.** Agents are often prevented from writing report files and will return findings as text instead. Tell them to do exactly that as a fallback — then **save that text to disk yourself, immediately**, before it ages out of context. In one 5-agent run, all five were blocked; every findings file was written by the coordinator.

When splitting, the synthesizer's unique value is **cross-domain findings no single reviewer can see** — give it an explicit list of conflicts to reconcile and themes to assess together.

Require each domain reviewer to submit evidence-supported architectural candidates, not a final project-wide winner. The synthesizer must compare candidates across domains, then reopen and verify the decisive source lines and change paths for every shortlisted candidate before selecting the project-wide architectural keystone. Scratchpad citations are leads, not verification.

## Step 4 — The reviewer prompt

Every reviewer agent must be told:

- The exact project path, and the exact write boundary (`docs/xa/<date>/` or its scratchpad file)
- **DOCS ONLY**, with the specific things it must not touch
- The exclusion list, and the real file inventory from Step 2
- Any project constraints from memory — **as hypotheses to verify at a line, never as facts**
- To read prior reviews under `docs/xa/` as **informational only**, and to report a fixed / still-open / regressed delta
- Their assigned Codex role from Step 5; domain reviewers do not automatically own project-wide adjudication passes
- The output format (Step 6)
- The Architecture Keystone Mission below, and whether architecture is the primary focus
- To **save incrementally** — write each section to disk as it completes, never compose everything and write at the end

### Verification gate (state this verbatim)

> Do NOT trust Codex blindly and do NOT trust your own first impression. For EVERY candidate finding, open the actual file and confirm the defect at a specific line. Discard anything you cannot substantiate. Mark each surviving finding CONFIRMED (you read the code and the defect is real) or PLAUSIBLE (real risk, depends on runtime conditions you could not verify).

### Anti-padding clause (state this verbatim)

> No padding. If an area is genuinely clean, say so in one line and move on. A precise short list beats a long speculative one. Report a small number of real defects rather than a large number of weak ones.

### Memory-claim discipline

Prior-session notes are frequently wrong or belong to a *different* project with a similar name. Require a verification table: `claim | verified? | file:line evidence | verdict`.

Critical nuance to pass on: **a claim describing data or upstream behaviour may legitimately have no matching code symbol.** Searching for it as a function name is the wrong test; the evidence is tolerance/handling code plus the changelog. Do not let a reviewer retract a true claim because `grep` found nothing.

### Architecture Keystone Mission (required for full reviews)

Evaluate whether one architectural change can be defended as the greatest long-term improvement within the verified review scope, as if taking ownership of the codebase for the next five years. Select it only if it survives verification; otherwise use the insufficient-evidence path below. Evaluate maintainability, simplicity, separation of concerns, state ownership, testability, performance, scalability, developer experience, change amplification, and the cost of implementing future features.

Do not recommend a change because it is fashionable or generally preferred. Documentation, comments, formatting, naming, dependency upgrades, and superficial rearrangement are out of scope unless they expose a deeper architectural constraint.

Require the lead or synthesizer to:

1. Reconstruct the current architecture from code: entry points, runtime topology, responsibilities, state ownership and lifecycle, major control/data flows, persistence and integration boundaries, and applicable concurrency/error paths.
2. Develop **2–4 credible candidates before choosing a winner**. If fewer than two survive verification, say so; never pad the comparison.
3. For each candidate, cite the constraint at real `file:line` locations, name affected workflows/components, show concrete coupling, duplication, unclear ownership, fragile state, recurring defects, change amplification, or bottleneck cost, estimate long-term benefit, and state migration effort/risk plus why it may not be the winner.
4. Select exactly one supported candidate and state confidence as High/Medium/Low with evidence limits. If no candidate survives verification, do not manufacture a winner; report that exception explicitly.
5. Describe a safe, incremental strategy without applying it: first seam, dependency order, compatibility stages, regression protection, observability, rollback points, completion criteria, and primary migration risks.

Use this comparison table in `02-architecture.md`:

`candidate | current constraint | strongest file:line evidence | affected flows | long-term value | effort/risk | why not the winner`

Apply these evidence rules:

- Prefer support from at least two independent workflows or modules for the winner. If the codebase cannot provide that breadth, lower confidence and say why.
- Trace representative call paths or feature-change paths far enough to prove the constraint. File size, dependency count, or aesthetic dislike alone is not evidence.
- Distinguish root constraints from symptoms, current costs from hypothetical scaling concerns, architectural debt from isolated defects, and CONFIRMED behaviour from PLAUSIBLE runtime risk.
- Do not claim a performance bottleneck without measurements or a clearly demonstrated hot-path mechanism. Mark runtime-dependent performance conclusions PLAUSIBLE.
- Compare candidates by reach, reduction in change amplification/defect risk, ownership and testability gains, feature-enabling value, migration risk, and reversibility. Avoid artificial numeric scores unless based on real measurements.

Calibrate confidence consistently: **High** requires verified causal evidence across multiple flows; **Medium** means the constraint is verified but benefit or migration impact remains partly uncertain; **Low** means it is the provisional leader under partial evidence. Confidence never upgrades coverage. State `Scope: Project-wide` only when coverage represents the major architecture; otherwise state `Scope: Audited surface only` and name what remains unreviewed.

## Step 5 — Codex cross-check (`gpt-5.6-sol`: `high` default, `xhigh` for small adjudications)

### Known environment problems — brief every agent on these

**`--sandbox read-only` is broken on Windows hosts here.** Any file access fails with `CryptUnprotectData failed: 2148073483` (`0x8009000B`, NTE_BAD_KEY_STATE). It returns `-1` in 0 ms, so the model reads **zero files** and may answer from nothing. A trivial prompt that touches no files still succeeds, so a naive smoke test hides this.

**Codex has no file-read tool in this environment — PowerShell is its only filesystem access.** Given a path it shells out and chunk-reads, burning its entire budget on transcription before analysing anything. This is the root cause of nearly every timeout.

### The one thing that decides success: forbid tool use

Measured across ~20 passes. The variable that separated success from failure was **not** sandbox mode, model, or payload size — it was whether the prompt explicitly banned tools. Start every prompt with:

> **Do NOT run any shell command. Do NOT search the web. Do NOT read any file. Everything you need is pasted below.**

Without it, Codex ignores pasted code and goes exploring: `Get-ChildItem`, `rg --files`, web searches, and — in one real case — reading **a neighbouring reviewer's scratchpad file** and returning confident findings about code outside its domain. That is worse than a timeout: plausible output about the wrong code.

### Delivery: stdin, not argv

The practical argv ceiling is **~13.5 KB**, far below the 32 KB Windows limit, because the `codex` npm shim re-expands argv. Over it you get `node: Argument list too long` with **exit 0 and no output** — a silent failure. Write the prompt to a file and use the `-` sentinel, which lifts the ceiling to ~90 KB:

```bash
cat > "$SCRATCH/p1.prompt" <<'EOF'
Do NOT run any shell command. Do NOT search the web. Do NOT read any file.
Everything you need is pasted below. Report findings only; do not echo the code back.
<TASK>
<INLINE CODE>
EOF
timeout 540 codex exec --model gpt-5.6-sol -c model_reasoning_effort=high \
  --sandbox danger-full-access --skip-git-repo-check - \
  < "$SCRATCH/p1.prompt" > "$SCRATCH/p1.out" 2>&1; echo "CODEX_EXIT=$?"
```

### Effort and payload: `high` beats `xhigh` on volume

At `xhigh`, ~1,200 lines already exceeds 560 s. Dropping to `high` and halving the payload turned two zero-yield timeouts into two successful passes. Reserve `xhigh` for small, hard adjudication questions.

**The single most productive pass of a 131k-line review contained no bulk code at all** — just the pattern, the surrounding evidence, and five pointed questions. Use Codex as an adjudicator, not only as a scanner.

### If files must be read: scratchpad mirror

Copy targets into scratchpad, verify line-identical, run Codex against the *mirror* so the real tree is never writable. **Namespace the mirror per agent** (`$SCRATCH/<domain>/`) — with parallel reviewers, shared filenames get clobbered mid-run. Never run unsandboxed against the live tree without verifying afterwards.

### Non-negotiable details

- `< /dev/null` when passing the prompt as argv; `< promptfile` with the `-` sentinel otherwise
- `timeout` under **570s** (the Bash tool caps at 600s)
- **Capture the exit code.** Piping to `| tail -N` masks it, and a timeout then looks identical to a clean "no findings" run. Redirect to a file and `echo "CODEX_EXIT=$?"`. Exit **124** = timeout.
- **A timeout returns ZERO findings, not partial ones.** Silence is failure, never "clean".
- Run **3+ focused passes per project**, not per domain reviewer, rather than one broad pass. The coordinator or synthesizer owns the project-level pass count and assignments.
- **Prefix every pasted line with its absolute line number.** Codex counts lines from the top of the prompt, so raw pasted code yields citations offset by however long your preamble is (~+22 in one run). Emitting `4398: std::string layoutRegexForNickname(...)` instead of the bare line eliminated citation drift entirely across a later 3-pass run — every cited line verified correct. Cheap to generate, and it turns Codex's output into something you can check directly.
- **Re-verify Codex line numbers anyway.** The lead's are authoritative; Codex's are a hint.

### Architecture-focused passes

Include at least one architecture-adjudication pass in every full review. Domain reviewers may run scoped candidate-discovery passes. After source re-verification, the coordinator or synthesizer owns project-wide candidate selection and migration adjudication. When focus is architecture, use the required 3+ project-level passes as independent challenges:

1. **Candidate discovery** — provide verified topology and line-numbered extracts but omit the lead's preferred answer; ask for the deepest constraint and credible alternatives.
2. **Adversarial selection** — provide the candidate table and evidence; ask what falsifies the proposed winner, whether a symptom was mistaken for a root cause, and whether another candidate has greater leverage.
3. **Migration-boundary review** — test the first seam, ownership boundary, compatibility stages, regression strategy, and whether the proposed change merely moves coupling elsewhere.

Record disagreements and adjudication. Codex suggestions remain hypotheses until the lead reopens and verifies the cited code.

### Record every pass honestly

Including timeouts, refusals, and garbage output. If Codex contributed nothing, say the findings are **single-model** — never let their volume imply cross-verification.

Codex earns its place when it disagrees. Capture:
- Findings Codex raised that the lead **rejected**, with written adjudication
- Findings Codex raised that the lead **missed**
- Cases where Codex **overruled** the lead — these are the most valuable rows in the dossier

## Step 6 — The nine files

Write into `docs/xa/<M.D.YYYY>/` (e.g. `docs/xa/8.1.2026/`). Create the directories if missing. Keep the same date folder across all projects in one review batch.

| File | Contents |
|---|---|
| `README.md` | Index: date, models used, method, scope, exclusions, **honest coverage statement**, file manifest, severity count table, top findings with `file:line`, **architectural keystone or insufficient-evidence conclusion + confidence/scope**, **Known limitations** |
| `01-overview.md` | Purpose, feature set, tech stack, dependencies, directory map, module-by-module description, entry points, **verified runtime topology** (real ports/paths, cited), config surface, build/release flow, **memory-claim verification table** |
| `02-architecture.md` | Layer diagram (mermaid), data flow, threading model, state ownership, coupling assessment, extension points, architectural risks, **candidate comparison + architectural keystone**, **cross-domain synthesis** |
| `03-errors.md` | **Core defect deliverable.** Every confirmed defect, severity-ranked |
| `04-suggestions.md` | Non-bug improvements with BEFORE/AFTER, including concrete keystone design examples |
| `05-security.md` | Threat model table, secret handling, attack surface, with BEFORE/AFTER |
| `06-tests-build.md` | What tests actually prove **vs appear to**, build health, CI gaps, proposed test cases for top defects, keystone migration/regression gates |
| `07-codex-crosscheck.md` | Exact commands, per-pass outcomes including failures, agreement matrix with adjudication, architecture-selection disagreements |
| `08-action-plan.md` | Ranked table (ID, severity, effort S/M/L, fix risk, dependency order), phased P0/P1/P2, keystone migration stages, **prior-review delta** |

Do not create a tenth file for the architectural mission. In an architecture-focused review, rank its implementation strategy first in `08-action-plan.md`; otherwise place it according to verified severity, leverage, and dependency order.

If no candidate survives verification, use `Architectural Keystone — No defensible recommendation`. Keep the rejected-candidate comparison in `02-architecture.md`, set verdict/confidence to `INSUFFICIENT EVIDENCE`/`N/A`, and replace the migration strategy with a bounded evidence-acquisition plan. In `04-suggestions.md`, `06-tests-build.md`, and `08-action-plan.md`, mark the keystone implementation sections not applicable and list only decision prerequisites. Do not invent an AFTER design.

### Architectural keystone format

```markdown
## Architectural Keystone — <single recommended change>
Verdict: CONFIRMED/PLAUSIBLE/INSUFFICIENT EVIDENCE   Confidence: High/Medium/Low/N/A
Scope: Project-wide/Audited surface only
Constraint: <current root constraint and its concrete cost>

### Evidence and affected change paths
<verified file:line evidence across representative workflows>

### Candidates considered
<comparison table; if selected, explain why the winner has greater long-term value; otherwise give decisive rejection reasons>

### Safe incremental strategy or evidence-acquisition plan
<if selected: first seam, stages, compatibility, tests/observability, rollback, completion criteria, risks; otherwise: bounded evidence needed for a defensible decision>
```

### Finding format

```
### <PREFIX>-E-001 — <title>
Severity: Critical/High/Medium/Low
File: src/x.cpp:123   Category: ...   Verdict: CONFIRMED/PLAUSIBLE   Found by: Opus5 / Codex / both
Failure scenario: <concrete inputs/state → wrong behaviour, crash, or loss>

BEFORE:
```cpp
<real code copied verbatim from the file>
```
AFTER:
```cpp
<corrected code>
```
```

Use a per-project ID prefix (`DH-`, `XS-`, `CORE-`, `FE-`…) so IDs stay unique when projects are compared.

**BEFORE blocks must be real code copied from the file.** Never invent or reconstruct them. This is the single most common way a review becomes worthless.

## Step 7 — Verify before reporting

Do this yourself; do not take agents at their word.

```bash
# all nine files present and non-trivial?
for f in README 01-overview 02-architecture 03-errors 04-suggestions 05-security 06-tests-build 07-codex-crosscheck 08-action-plan; do
  printf "%-24s %6s\n" "$f.md" "$(wc -l < "$d/$f.md" 2>/dev/null || echo MISSING)"
done

# spot-check citations: does the cited line hold the described code?
sed -n '123p' "path/to/file.cpp"
```

**Spot-check 3–5 of the most severe citations yourself.** Line drift is common, especially in untracked files and during concurrent edits.

When a keystone is selected, also spot-check up to 3 of its strongest citations (all of them if fewer) and at least one rejected candidate's evidence. Confirm that the recommendation follows from the cited change paths rather than from the prose alone. For an insufficient-evidence conclusion, spot-check the decisive rejection evidence instead.

### Write-boundary audit — mtime, not git

`git status` proves nothing for untracked project directories, which is how many local project folders are configured. Use mtimes:

```powershell
$cutoff = Get-Date "<review start time>"
Get-ChildItem -LiteralPath $root -Recurse -File |
  Where-Object { $_.LastWriteTime -gt $cutoff -and $_.FullName -notmatch '\\docs\\xa\\' }
```

Anything that surfaces is either the user's own concurrent work or a boundary violation. **Investigate before characterising it** — check whether content actually differs from HEAD, or only the mtime moved. A release or version bump running concurrently will touch many files without the review being responsible.

## Failure modes and how to handle them

| Failure | Response |
|---|---|
| Agent killed by rate limit / server error | Check what reached disk, then resume with `SendMessage` — the transcript survives. Tell it to **write first, Codex second**. |
| Agent composed everything then died | Instruct incremental saving explicitly in the original prompt. |
| Agent blocked from writing its findings file | It will return findings as text — **save that text to disk yourself immediately**, before it ages out of context. |
| Agent reports partial coverage | If the user asked for a full review, dispatch a follow-up for the uncovered surface. Tell it to continue the ID sequence and update docs **in place**, not create a parallel set. |
| Tree changed mid-review | Re-verify all citations against the new state. Record the reviewed baseline commit in `README.md`. |
| Codex times out repeatedly | Switch to inline-code passes. Record failures. Mark findings single-model. |

## Honesty checklist — verify each before declaring done

- [ ] Every finding confirmed at a real `file:line`, marked CONFIRMED or PLAUSIBLE
- [ ] Every BEFORE block copied verbatim from the real file
- [ ] Coverage stated in real numbers ("~2,900 of 23,737 lines ≈ 12%"), naming what was **surveyed but not audited**
- [ ] Single-model findings labelled as such; Codex failures recorded, not omitted
- [ ] Memory-derived claims either cited or marked unverified
- [ ] Prior-review delta stated: fixed / still open / regressed
- [ ] Architectural candidates developed before selection; no post-hoc comparison or padding
- [ ] Keystone supported by verified change paths, confidence/scope stated, alternatives adjudicated — or the insufficient-evidence fallback completed without an invented design
- [ ] Performance claims measured or tied to a demonstrated mechanism and marked PLAUSIBLE when runtime-dependent
- [ ] Selected keystone strategy is incremental, testable, reversible, and clearly docs-only — or the no-winner path has a bounded evidence-acquisition plan
- [ ] Write-boundary audit run by mtime and reported
- [ ] `docs/` gitignore status reported per project
- [ ] Nothing outside the review directory modified

## Reporting to the user

With architecture focus, lead with the **architectural keystone**, its confidence/scope, strongest `file:line` evidence, and concrete cost. If no candidate survived, instead lead with that evidence-limited conclusion and the exact missing evidence. With any other focus, lead with the **most severe finding**. Never lead with process narration.

Then: per-project severity table, cross-cutting patterns (the same defect class recurring across projects is more valuable than any single instance), model disagreements that changed a verdict, and finally the honest limits.

**Flag anything that outlives the review**: broken tooling, a stale served bundle, ignored docs directories, concurrent edits by others. These are often worth more to the user than the findings themselves.
