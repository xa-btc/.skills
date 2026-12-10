# Case storage and command interface

Read this reference when creating, querying, recording or validating a case. The bundled Python 3.10+ tools use only the standard library. They index selected inputs and analyst evidence; they do not execute targets, decompile assemblies, install engines, or determine that an investigation is complete.

## Create a case

```powershell
python -B "<skill-root>\scripts\xa_re.py" init --source "C:\Input\Plugin" --goal "Identify the outgoing telemetry fields and their callers" --name "plugin-telemetry"
```

The command prints the new case path as JSON. The default root is `.\.Reviews`; `--root "D:\PrivateReviews"` overrides it. The directory name contains UTC time, a sanitized title and a random suffix, so repeated requests preserve previous cases. `--source` accepts one file or directory. `--mode` accepts `static` (default), `telemetry`, `comparison`, `reconstruction` or `preview`; a mode label does not authorize execution. The goal and title should describe the question without unnecessarily including actual secret values.

The output root must be outside the selected source tree. If a pasted directory contains the default reviews directory, choose a narrower input or an explicit external `--root`. This preserves the selected inputs and prevents generated reports contaminating their own inventory. The package never follows symlinks, junctions or other reparse points. Hidden files are inventoried; arbitrary extension filters do not establish complete coverage.

`--exclude "pattern"` is repeatable and matches case-sensitive relative paths. Every matching file or directory entry is recorded as an exclusion; children of excluded directories are not enumerated, so excluded-entry counts are not omitted-file counts. Access failures and changed-during-read files remain visible. SHA-256 is streamed over every included regular file. Lightweight magic/header hints distinguish PE/CLI candidates, ELF, containers and text; these hints do not replace a full format parser.

## Case layout

```text
<case>/
  case.json
  Summary.md
  viewer.html                       created by viewer.py
  index/
    artifacts.json                  immutable input inventory array
    inventory-receipt.json           input-inventory file hash
    evidence.json                    captured evidence metadata array
    findings.json                    complete private findings array
    telemetry.json                   normalized event array
    coverage.json                    inventory and analysis coverage
    telemetry-imports.json           created by telemetry importer
  restricted/
    raw/                             exact captured evidence, never auto-executed
    findings/                        reserved for manually scoped private attachments
  work/                              authored analysis/reconstruction work
  exports/                           explicitly prepared derivatives
```

All case contents are local private investigation data, including the ordinary index and generated viewer. Following the user's requested behavior, exact credential/key/password/authentication values may be retained in finding records and displayed in the local viewer. The `restricted` directory is organizational separation, not encryption or an OS permission boundary. Do not sync cases, real findings, sensitive examples or generated viewers into the shareable skill package. Raw source and captured evidence are not embedded automatically into the viewer.

`case.json` uses `schema_version: 1`, `case_id`, `title`, `goal`, timezone-aware `created_utc`, exact `source_root`, `mode`, `status` and `limitations`. Status is `inventory_only`, `in_progress`, `partial`, `complete` or `blocked`. Creation sets `inventory_only`; adding evidence or findings promotes it to `in_progress`. An analyst may advance status only after reviewing the actual evidence and coverage; the helper does not turn successful indexing into semantic or runtime acceptance.

Each artifact records `id`, `relative_path`, `size`, `sha256`, `kind` and `status`, with an optional error class. IDs derive from relative paths; they are locators within a case, not content identities. Content identity is the SHA-256. Error rows can lack size/hash. `coverage.inventory.complete` describes enumeration/hashing under the explicit input scope; `coverage.analysis.complete` starts false and describes a separate investigation claim.

## Capture evidence

```powershell
python -B "<skill-root>\scripts\xa_re.py" add-evidence --case "<case>" --file "<saved-tool-output>" --kind "dll-static" --label "Selected method IL" --artifact-id "<A-id>" --tool "Mono.Cecil probe" --tool-version "<exact version or hash>" --scope "Selected method; full instruction stream"
```

`--artifact-id` is repeatable; referenced IDs must exist. An external capture may have no associated artifact ID, but its scope must identify that limitation. `--tool` defaults to `manual`; `--tool-version` defaults to `unrecorded`, which explicitly does not support verified reuse. The command copies the file into `restricted/raw/` with a generated evidence ID, verifies its hash against both the source before/after and the copy, then appends the index record. Labels and scope are metadata, so avoid inserting secret values into them. Original source bytes remain untouched.

Evidence records contain `id`, `kind`, `label`, case-relative `path`, `sha256`, `artifact_ids`, `tool`, `tool_version`, `created_utc`, `scope` and `status`. Normal capture status is `captured`; validation also recognizes `historical`, `unverified` and `stale`. Evidence kind communicates static, reconstructed, imported runtime, synthetic or other provenance; a tool name and successful exit cannot substitute for scope and source identity. Save command/options, stdout/stderr, diagnostics and coverage in the captured receipt/output when those are material to reuse.

## Record and retrieve findings

Create a finding JSON file in case-owned work storage and import it:

```powershell
python -B "<skill-root>\scripts\xa_re.py" add-finding --case "<case>" --json "<case>\work\finding.json"
python -B "<skill-root>\scripts\xa_re.py" search --case "<case>" --query "authentication" --limit 100
python -B "<skill-root>\scripts\xa_re.py" search --case "<case>" --query "F-example" --include-sensitive
```

Required finding fields are `category`, `title`, `summary`, `status`, `evidence_ids`, `artifact_ids`, `confidence` and `sensitivity`. Optional fields are `id`, `value` and `locator`; the latter two must be strings. Omit `id` to allocate one, or use `F-` followed by letters, numbers, underscores or hyphens. IDs are append-only; preserve earlier findings and record a new finding with the prior ID in its explanation when revising a conclusion.

Categories are `signatures`, `telemetry`, `encryption`, `authentication`, `credentials`, `dependencies`, `source`, `reconstruction` and `general`. Status is `observed`, `inferred`, `unresolved`, `rejected` or `stale`. Confidence is `unknown`, `low`, `medium` or `high`. Sensitivity is `public` or `restricted`; `public` means suitable for the ordinary case display, not approved for external publication. Credential findings require `restricted`. An `observed` finding requires at least one captured evidence ID. Every supplied evidence/artifact reference must resolve. A state such as `observed` does not imply runtime observation: the evidence record's kind and scope retain that distinction.

Exact values and locators stay in the private finding index and are available to the viewer. Default CLI search matches all indexed fields, including exact values, but suppresses restricted title/summary/value details in its displayed results. Use `--include-sensitive` only when direct retrieval of those fields is requested. Search is literal, case-insensitive and limited to indexed records; it does not search source content or raw evidence. Result counts state when display was truncated. `add-finding` prints an ID/category/status/sensitivity receipt instead of echoing sensitive values.

The generated Markdown summary includes findings and category/status/confidence; restricted findings have generic descriptions there. This keeps the handoff concise while the complete local index and viewer retain requested details. No automated redaction detector can decide whether every public-field string is sensitive; choose the classification from the inspected evidence and task context.

## Integrity and freshness

```powershell
python -B "<skill-root>\scripts\xa_re.py" validate --case "<case>"
python -B "<skill-root>\scripts\xa_re.py" validate --case "<case>" --check-source
python -B "<skill-root>\scripts\xa_re.py" summarize --case "<case>"
python -B "<skill-root>\scripts\xa_re.py" set-status --case "<case>" --status partial --limitation "Native dispatch remains unresolved"
python -B "<skill-root>\scripts\xa_re.py" set-status --case "<case>" --status complete --analysis-json "<case>\work\analysis-coverage.json"
```

Validation checks the inventory receipt, unique record IDs, references, evidence-file hashes, finding classifications/value types and basic telemetry counts/ports. `--check-source` re-enumerates and hashes the original scope, detecting added, removed, changed or unreadable inputs and changed exclusions. It checks current availability; without this switch, source freshness is `not_checked`. A valid result establishes these structural/integrity checks, not full IL completeness, sink binding, reconstructed behavior or live acceptance.

`set-status` records an explicit analyst declaration and appends repeatable `--limitation` text without removing previous limitations. Optional `--analysis-json` accepts an object with a nonempty `scope`, `status` (`not_started`, `in_progress`, `partial`, `complete` or `blocked`), boolean `complete`, string-array `limitations`, and optional `counts` mapping named measures to nonnegative integers. The boolean must agree with `status == "complete"`. This updates only `coverage.analysis`, preserving inventory and telemetry coverage; prior analysis limitations are retained. Use counts with explicit denominators in the scope or case findings rather than implying that a count alone proves completeness.

Setting case status `complete` requires passing structural validation and an explicit complete analysis scope. The saved status declaration labels this as an analyst assertion, with source freshness `not_checked`; run `validate --check-source` separately when current source identity matters. It is not automatic semantic or runtime acceptance. Adding evidence or findings after completion reopens case/analysis status to `in_progress`, preserves the former status declaration in history and requires coverage reconfirmation. Generated summaries link the local viewer when it exists.

`inventory --case "<case>"` deliberately refuses replacement. Create a new case when input bytes change and explicitly reconcile supported historical findings. Copying old findings into a new case requires new valid artifact/evidence bindings and dependency checks; a matching filename is insufficient. Inventory receipts detect accidental edits but are not signed attestations or a defense against someone replacing both the inventory and receipt.

Case writers use the same exclusive `.case.lock`, atomic file replacement and path checks. A pending `index/telemetry-import.pending.json` blocks ordinary mutation and is reported by validation. Use [case recovery](case-recovery.md) to inspect the whole snapshot and recover a recognized transaction into a new validated copy; original locks are never automatically removed. Legacy PID-only locks have no host/start identity, so age alone cannot establish staleness. Cooperating locks prevent concurrent helper writes, but this is not a sandbox against an actively hostile process changing filesystem links between checks.

Exit code 0 means the requested helper operation succeeded; `validate` returns 1 for integrity/freshness findings; input, state or I/O errors return 2. Failures print a concise JSON error and avoid echoing raw input lines. File output can be retained after an interrupted or failed capture for diagnosis, but unindexed copies are not evidence records. Keep source, tool/schema, coverage, runtime and publication claims separate.
