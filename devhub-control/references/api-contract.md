# DevHub API contract

Base URL: `http://127.0.0.1:21100`. The wrapper rejects non-loopback hosts. Every route, including health, requires the current per-run `X-DevHub-Token`. The wrapper reads it from the exact-instance `xa-devhub.api-rendezvous/v1` JSON record under `%LOCALAPPDATA%\DevHub\api\api-token-v1-<port>.json`. The wrapper canonicalizes `localhost`, `127.0.0.1`, and `::1` to the same loopback origin, then validates the record's schema, exact origin, live DevHub process identity, and 64-character lowercase-hex token before making a request. `-TokenPath`, `DEVHUB_TOKEN_PATH`, or `token_path` in `scripts/devhub.config.json` may select an explicit record. A raw adjacent `data\api-token` is supported only for an already-deployed v1.0.5 process on the default port; new servers never use the project data directory as the authentication rendezvous. Missing, stale, wrong-instance, or malformed discovery fails before the API call. The token is never emitted.

## Wrapper actions

| Action | Method and route | Inputs |
|---|---|---|
| `health` | `GET /api/health` | none |
| `stats` | `GET /api/stats` | none |
| `project-list` | `GET /api/projects` | none |
| `project-get` | `GET /api/projects/{Id}` | exact `Id`; returns the complete native-editor configuration |
| `project-save` | `POST /api/projects` or `/api/projects/{Id}` | `InputJson` with every editable project field; optional exact `Id` selects an update |
| `work-list` | `GET /api/work` | optional `ProjectId`, `Status` filtered client-side |
| `work-get` | `GET /api/work/{Id}` | exact `Id`; includes terminal items for verification |
| `work-save` | `POST /api/work` | `InputJson` with every work-creation field; always creates an open item or returns an exact replay |
| `work-title` | `POST /api/work/{Id}/title` | exact `Id`; `InputJson` with only `title` and `expected_updated_at` |
| `work-merge` | `POST /api/work/{Id}/merge` | retained target `Id`; `InputJson` with the target timestamp and 1-200 exact source identities/timestamps |
| `work-status` | `POST /api/work/{Id}/status` | exact `Id`; `Status` is `open`, `in_progress`, `blocked`, `completed`, or `wont_do` |
| `work-import` | `POST /api/work/import` | `InputJson` with `source_data_root`, 1-200 explicit `item_ids`, and optional exact `add_projects` entries |
| `review-context` | `GET /api/export/review` | `ProjectId` |
| `release-context` | `GET /api/export/release` | `ProjectId`, optional `Days` |
| `knowledge-list` | `GET /api/knowledge` | optional `ProjectId`, `Query`, `Kind`, `Status`, `Limit` |
| `knowledge-get` | `GET /api/knowledge/{Id}` | `Id` |
| `knowledge-save` | `POST /api/knowledge` or `/api/knowledge/{Id}` | `InputJson` |
| `source-save` | `POST /api/knowledge/sources` | `InputJson` |
| `knowledge-add-claim` | `POST /api/knowledge/{Id}/claims` | `Id`, `InputJson` |
| `knowledge-link` | `POST /api/knowledge/links` | `InputJson` |
| `conflict-list` | `GET /api/knowledge/conflicts` | optional `ProjectId`, `Status` |
| `conflict-save` | `POST /api/knowledge/conflicts` | `InputJson` |
| `conflict-resolve` | `POST /api/knowledge/conflicts/{Id}/resolve` | `Id`, `InputJson` |
| `knowledge-health` | `GET /api/knowledge/health` | optional `ProjectId` |
| `knowledge-context` | `GET /api/knowledge/context` | optional `ProjectId`, `Query`, `Level`, `Limit` |
| `report-list` | `GET /api/reports` | optional `ProjectId`, `Kind`, `Status` |
| `report-get` | `GET /api/reports/{Id}` | `Id` |
| `report-save` | `POST /api/reports` | `InputJson` |
| `report-status` | `POST /api/reports/{Id}/status` | `Id`, `Status` |
| `report-preview` | `GET /api/reports/context` | optional `ProjectId`, `Kind`, `Days`; read-only and not approval-grounding |
| `report-context` | `POST /api/reports/context` | optional `ProjectId`, `Kind`, `Days`; registers exact approval evidence and honors `-WhatIf` |
| `workflow-list` | `GET /api/workflows` | optional `ProjectId`, `Status` |
| `workflow-save` | `POST /api/workflows` | `InputJson` |
| `workflow-get` | `GET /api/workflows/{Id}` | `Id` |
| `workflow-status` | `POST /api/workflows/{Id}/status` | `Id`, `Status` |
| `workflow-artifact` | `POST /api/workflows/{Id}/artifacts` | `Id`, `InputJson` |
| `workflow-evidence` | `POST /api/workflows/{Id}/evidence` | `Id`, `InputJson` |
| `workflow-resume` | `GET /api/workflows/{Id}/resume` or `/api/workflows/resume` | preferred exact `Id`; otherwise optional `ProjectId` |
| `learning-list` | `GET /api/learnings` | optional `ProjectId`, `Query`, `Limit` |
| `learning-save` | `POST /api/learnings` | `InputJson` |
| `processing-list` | `GET /api/processing-runs` | optional `Kind`, `Status`, `Limit` |
| `processing-save` | `POST /api/processing-runs` | `InputJson` |
| `retrieval-list` | `GET /api/retrieval-evaluations` | optional `Kind` as engine, `Limit` |
| `retrieval-save` | `POST /api/retrieval-evaluations` | `InputJson` |

`InputJson` may be a file path or an inline JSON object. Mutations honor PowerShell `-WhatIf`. The wrapper verifies direct saves/status changes by ID and verifies claims, links, conflicts, workflow artifacts/evidence, learnings, processing runs, and retrieval evaluations through their owning record or list route. Readback objects retain the original mutation result in `_mutation`, so duplicate/warning metadata is not lost. A standalone `source-save` has no API read route; its result carries `_verification.verified=false` until the source is attached and read through a knowledge node. `report-context` returns a server-emitted explicitly registered packet, which is later consumed by the five-key report approval gate. JSON responses are emitted as JSON; Markdown responses remain text. `-OutputPath` writes UTF-8 and still prints the destination.

`project-list` remains a path/command-free metadata projection. `project-get` is the authenticated exact configuration read. `project-save` requires this complete native-editor field set and rejects missing, unknown, or mistyped members before a transaction starts:

```json
{
  "name": "Project name",
  "description": "",
  "path": "",
  "rules_path": "",
  "codex_skills": "",
  "build_command": "",
  "prep_command": "",
  "release_command": "",
  "version_command": "",
  "build_cwd": "",
  "local_version_file": "",
  "remote_version_url": "",
  "remote_version_key": "",
  "github_url": "",
  "aliases": "",
  "discord_tickets": true
}
```

An update pre-reads the exact target, then the wrapper reads the saved record back by the returned ID. Creation derives the slug inside DevHub; updates preserve the existing slug. Blank values intentionally mean that the project does not expose that optional pipeline or published-version capability.

`work-save` pre-reads the exact project and requires this complete creation payload:

```json
{
  "project_id": 1,
  "type": "fix",
  "title": "Short actionable title",
  "body": "Evidence, cause, solution, and acceptance criteria.",
  "priority": 3,
  "due_date": "",
  "review_date": "",
  "tags": "reliability,relog"
}
```

The type is `fix`, `implementation`, `reference`, or `note`; priority is P1-P4. Dates are blank or valid `YYYY-MM-DD` values. DevHub writes `status=open` and `origin=api`, rejects archived projects, and reads the returned item back by ID. An exact replay of an active same-title payload returns the existing ID with `created=false,duplicate=true`; different content under the same active title is HTTP 409 and must be reconciled rather than silently duplicated.

`work-title` accepts exactly this payload:

```json
{
  "title": "Clear action-oriented title",
  "expected_updated_at": "2026-09-02T03:12:45Z"
}
```

The title is trimmed, nonblank, NUL-free, and limited to 511 UTF-8 bytes. The server rejects unknown or missing fields, a stale timestamp, and a `merged` audit source. It changes only `items.title` and the concurrency timestamp, then queues the existing bot-owned notification card for canonical recomposition in the same transaction. The wrapper pre-reads the exact ticket, honors `-WhatIf`, reads it again, and verifies every returned ticket field except `title` and `updated_at` is unchanged.

`work-merge` accepts exactly this payload, where `Id` on the command/route is the retained target:

```json
{
  "expected_updated_at": "2026-09-02T03:12:45Z",
  "sources": [
    {"id": 121, "expected_updated_at": "2026-09-02T03:10:00Z"},
    {"id": 125, "expected_updated_at": "2026-09-02T03:11:00Z"}
  ]
}
```

The source list contains 1-200 distinct positive IDs and cannot contain the target. Target and sources must still have the exact reviewed timestamps, share one project, exist, and not already be `merged`. DevHub preflights the complete set, including queued attachments and combined attachment limits, before one canonical transaction appends source titles/bodies in supplied order, transfers contributors, Discord/manual-result lineage, cards, acknowledgements, and attachments, removes source completion events, and writes immutable `item_merges` audit links. No ticket is deleted or completed. The response and wrapper readback include the retained target and every source. Exact work reads also expose `merged_into_id` and `merged_source_count`; the wrapper verifies the expected body, source audit identities, and transferred evidence counts.

`work-import` is additive-only and snapshot-backed. DevHub opens the selected schema-v14 `source_data_root\devhub.db` read-only, checks integrity and foreign keys, validates every saved attachment against its recorded size and SHA-256, and preflights the complete selected graph before writing. Existing IDs or title/body identities must be complete exact replays or the whole batch is rejected. Missing projects are created only when the payload names the exact selected source project through `{source_project_id,name}` in `add_projects`. The server returns item identities, attachment path/size/hash results, and verified contributor/event/Discord/card/acknowledgement/attachment counts. The transport rejects repeated or incomplete manifest identities, reads every item back through `GET /api/work/{id}`, and requires the aggregate readback graph to match the server manifest exactly.

## Mutation conventions

- Dates are ISO 8601 strings; date-only review fields use `YYYY-MM-DD`.
- IDs are positive integers. A missing `project_id` means cross-project knowledge.
- Work creation is project-bound and open-by-default. Callers must inspect active work first; server-side exact-replay and same-title conflict handling closes the remaining race without overwriting an existing ticket.
- Work-item status changes use DevHub's canonical lifecycle helper so completion timestamps, calendar/activity history, reopen cleanup, and notification-card refresh state stay synchronized; the client verifies the resulting exact item. A `merged` source remains readable as an audit record but rejects every status mutation because its contributors and linked evidence already belong to the merge target.
- Work title and merge mutations require exact optimistic-concurrency identity; stale reviewed plans return HTTP 409 without a partial write.
- Create calls return `{ok:true,id:N}`. Update/status calls return the updated object or an ID.
- Missing or invalid API tokens are HTTP 401; forbidden settings keys are 403; validation errors are HTTP 400, missing records 404, conflicts 409, oversized requests 413, and internal failures 500.
- Preserve the returned `content_hash` or `input_hash` in derived records.
- `GET /api/settings` redacts credential-shaped values. Portable exports omit secret settings; neither surface is a credential-recovery mechanism.

## Copied packet contract

The review, release, knowledge-context, report-context, and workflow-resume routes return `xa-devhub.packet/v1` Markdown. The shared envelope contains context-only authority, user-facing high-level and domain skill targets, project/workflow direction, SHA-256 source and packet identity, bounded scope, preservation rules, and an explicit untrusted-payload boundary. `$devhub-control` is transport-only and is intentionally absent from normal copied packet targets.

If `project_id` is supplied to a packet route it must be a positive integer; malformed values return HTTP 400 instead of widening to cross-project context. Use exact `workflow-resume -Id N` whenever the desired workflow is known.

## Evidence and approval gates

- A passing workflow evidence record requires a non-empty criterion and claim, command, valid ordered non-future start and finish timestamps, integer `exit_code: 0`, and integer `failure_count: 0`.
- Workflow completion requires a fresh latest pass for every distinct criterion in `validation`; later passing evidence may supersede an older failure without deleting history.
- Report drafts may be saved without evidence identity, but approval requires content plus the exact registered `report_type`, `period_start`, `period_end`, `evidence_at`, and lowercase `input_hash` from `report-context`. The hash format is `sha256:<64 lowercase hexadecimal characters>`; format alone is not approval proof.
