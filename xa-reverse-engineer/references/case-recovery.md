# Inspect and recover an interrupted case

Use `scripts/case_recovery.py` when ordinary commands encounter a pending telemetry import, stale case/analysis-registration lock or structurally valid interrupted report state. It reuses the existing telemetry journal, analysis registration plan and core validators. The original case and locks stay unchanged; recovery creates a separately validated copy.

```powershell
python -B "<skill-root>\scripts\case_recovery.py" inspect --case "<interrupted-case>"
python -B "<skill-root>\scripts\case_recovery.py" recover-copy --case "<interrupted-case>" --out "<new-case-path>" --snapshot-sha256 "<inspection-token>" --action rollback
```

Inspection is read-only and returns a whole-case snapshot token, lock-owner state, recognized journal state, candidate recovery actions and unindexed raw/temporary files without printing their contents. The token binds recovery to that inspected state. The destination must not exist and must be outside both the original case and its source tree. Links/reparse points, changed snapshots, source drift, unsupported journal records and live/unknown lock owners are refused. Legacy PID-only locks do not prove host/process-start identity; even a dead local PID only permits copy recovery, never removal of the original lock.

| Action | Supported state and result |
| --- | --- |
| `rollback` | Restore the telemetry journal's original indexes, retaining incomplete raw output privately as unindexed material. |
| `finish` | Require complete raw capture hashes and exact replay through the existing importer parser, then apply its verified planned indexes. |
| `reopen` | Without a journal, accept only an already structurally valid case matching its original source; preserve indexes/orphans and regenerate the summary. It cannot recover missing findings or malformed records. |
| `resume-registration` | Without a telemetry journal, require dead owners for every registration lock, completed run receipts, matching output bytes and a valid indexed registration prefix. Archive copied locks and finish registration in the new case without duplicating existing evidence. |

For interrupted evidence registration, use the same inspection token and `recover-copy` command with `--action resume-registration`. Inspection lists each run lock and whether its completed evidence can resume. A live/unknown owner, changed output, malformed registration prefix or running/interrupted engine receipt blocks this action. Combined telemetry and registration interruptions require separate manual assessment; the helper does not guess their ordering. A process dying before its lock record is written can leave an unknown lock and is deliberately refused.

Copied run receipts retain their original bytes, execution paths and case identity. The new case records an exact path/hash adoption for recognized receipts, so historical runs remain readable and completed evidence can register idempotently. Adoption does not rerun a tool, claim that execution happened in the new directory, update dependencies or renew freshness. A changed or unrelated historical receipt fails that adoption check. Prior indexed raw evidence and unindexed interrupted copies remain preserved.

Every original regular file, including hidden and orphan files, is copied and hash-checked. Replaced metadata, the copied journal/lock and recognized prior report surfaces are archived under `restricted/recovery/`. The recovered copy receives a new case identity, a parent/snapshot receipt, and `in_progress` analysis status. Prior handoff approval is invalidated. A fresh summary and source/structural validation must pass before the copy is published to the requested path. Failed staging remains named `.recovery-incomplete-*` for diagnosis.

For a handled failure after staging exists, `.recovery-failed.json` records the operation phase and whether detailed diagnostics were saved. Its `diagnostic_path` points to `restricted/recovery/<id>/failure.json`, containing the exception chain, messages, OS error numbers, affected filenames and traceback without frame locals. These fields can contain sensitive source or capture data; keep them private. Ordinary CLI output reports the incomplete staging path and diagnostic availability without raw exception details. If staging or its filesystem is unwritable, diagnostics may be unavailable; the original error remains chained for API callers and the helper does not claim a diagnostic was saved. Process termination before the handler runs may also leave only partial staging.

Recovery establishes byte/index consistency within the recognized transaction contract. It does not renew semantic findings, restore unknown lost work, approve unindexed raw files, or make historical exports current. Review the recovery receipt, coverage, preserved orphans and prior report history before resuming. Filesystem hashes are not signed attestations or isolation against an actively hostile process. The original case remains the recovery source even after success; do not overwrite it with the repaired copy.
