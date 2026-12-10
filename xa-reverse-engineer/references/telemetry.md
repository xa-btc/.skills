# Telemetry and the private evidence viewer

Use this workflow for supplied connection records, HAR captures, source-level endpoint findings or explicitly authored scenarios. The bundled importer never captures traffic, resolves DNS, contacts endpoints or launches the target. Importing a log establishes that the supplied record exists; it does not independently establish the logger's accuracy, runtime intent or complete network coverage.

## Import supplied records

Run the bundled importer from this skill directory after creating a case:

```powershell
python -B "<skill-root>\scripts\telemetry.py" import --case "<case-directory>" --input "<capture.jsonl>"
python -B "<skill-root>\scripts\telemetry.py" import --case "<case-directory>" --input "<capture.har>" --format har
python -B "<skill-root>\scripts\viewer.py" --case "<case-directory>"
```

Open the resulting `viewer.html` directly in a browser. It is a self-contained offline snapshot with no server or network dependency. Re-render after changing findings or imported records. The case indexes remain the data authority; HTML is a derived view, and a changed source requires the core workflow's new-case/freshness procedure.

Supported inputs are a JSON array or an object containing `events`, one JSON object per nonblank JSONL/NDJSON line, CSV with unique headers, and HAR `log.entries`. Auto-detection uses the extension; pass `--format` explicitly for another extension. Input is UTF-8 with an optional BOM. The importer refuses inputs larger than 64 MiB rather than sampling them; split larger captures into documented parts. An irrecoverably malformed JSON document or CSV structure aborts the import. Malformed JSONL records and invalid individual connection rows are counted and retained as row-number diagnostics without copying their contents into error messages.

Normalized rows use the following fields. Unknown extra fields stay in the exact retained raw capture and are not copied to the endpoint index.

| Field | Meaning and validation |
| --- | --- |
| `destination` | Required hostname, IP or URL. Only the hostname/IP is indexed; URL userinfo, path, query and fragment remain in raw evidence. HTTP(S) and WS(S) schemes supply conventional ports only when a port is not explicitly supplied. |
| `timestamp` | Optional ISO 8601 timestamp with explicit timezone; normalized to UTC. Missing timestamps remain missing and are counted. A timezone-free value is rejected rather than silently assigned to the local timezone. |
| `process` | Optional recorded executable name/path; the display retains its basename. Do not pass command lines. Missing identity remains `unknown`, and it is never filled using a current PID or DNS lookup. |
| `port` | Optional integer from 0 through 65535. Invalid numeric forms are rejected. |
| `protocol` | Optional short protocol label; a URL scheme may provide it. This is recorded/inferred labeling, not handshake verification. |
| `direction` | `inbound`, `outbound`, `listener` or `unknown`; default `unknown`. A source URL alone does not establish a runtime direction. |
| `count` | Optional nonnegative integer record weight, default 1; maximum 9007199254740991 for exact browser integer representation. It is not automatically a count of distinct connections. |
| `provenance` | `supplied-log`, `supplied-har`, `source-static`, `authored-scenario` or `unknown`. A row can carry this field, or `--provenance` supplies the default. The importer derives `observed-record`, `source-only`, `simulated` or `unresolved` status without upgrading a supplied record to independently verified runtime evidence. |

HAR import uses request URL and `startedDateTime`, records one request per entry and labels its direction outbound. It deliberately omits headers, cookies, bodies, query values and response content from endpoint charts. When the actual task requests credentials or authentication analysis, inspect the retained raw evidence and record supported discoveries as findings with exact `value`, `locator`, evidence IDs and sensitivity; their values then appear in the private viewer. The importer does not pretend to discover or verify those findings automatically.

## Coverage and repeated imports

Every import preserves exact bytes in `restricted/raw`, records SHA-256 and a telemetry evidence object, appends normalized rows, and saves an import receipt in both `index/telemetry-imports.json` and `coverage.telemetry_imports`. Receipts reconcile total, parsed and rejected records, represented count, blank JSONL lines and missing timestamps. Display pagination does not discard rows or change these totals.

An identical capture hash is refused on repeat import. Different captures may still overlap; the importer does not deduplicate events across files or infer continuity through retention gaps. Compare capture origin, time window, database lineage, rotations, filter/parser settings and application identity before calculating changes. A destination absent from retained evidence does not prove its traffic stopped, and first appearance does not establish a first-ever connection. Supplied captures and authored scenarios have separate chart perspectives; source-static and unknown-provenance rows remain in the table without being plotted as observed traffic.

Case mutations share the core lock. Multi-index imports retain a pending transaction journal until all writes succeed; caught write failures roll back the affected indexes and new raw file. A crash may leave `index/telemetry-import.pending.json`; import, validation and rendering must flag it. Review its original/planned indexes and raw hash under the case lock before either restoring originals or completing the planned commit. Never delete a pending journal merely to force the case to appear healthy.

## Private viewer and exact sensitive findings

By the user's explicit preference, the default `viewer.html` shows indexed sensitive titles, summaries, locators and exact `value` fields, including discovered credentials, keys and authentication material. It marks the page as private sensitive evidence and supports copying a selected record or value. These contents are local files, not encrypted storage or an operating-system access-control guarantee. Do not put real case data or generated case viewers inside the shareable skill package.

The viewer reads case indexes. An explicit [endpoint detail build](endpoint-details.md) may index private request/response excerpts from supplied captures; rendering does not parse the original capture files. Rendering verifies index structure, references and the inventory receipt, but does not recheck raw evidence hashes or source freshness; run the case validator for those checks before making current-integrity claims. Its searchable, filterable and paginated tables show artifacts, findings, evidence and telemetry. Selecting a row reveals complete indexed metadata and provenance. Coverage, import errors and index hashes remain visible. A restrictive content security policy blocks network access and untrusted script execution, JSON delimiters are escaped, and dynamic text uses `textContent`; hostile strings remain literal evidence.

For a deliberately redacted derivative, use `viewer.py --case "<case-directory>" --redact`. This writes `viewer-redacted.html`, omits classified restricted/credential finding details and restricted evidence paths, and removes the source location and goal. It does not certify arbitrary public text, paths or descriptions as safe to publish; review those fields and the generated file before sharing. The original private viewer and indexed values remain unchanged.

## Source findings are independent of capture counts

An empty endpoint index or zero supplied-capture rows means no records were imported. It says nothing about whether the target contains telemetry. Recover and trace collection, serialization, dispatch, destinations, transport, lifecycle and opt-out behavior; record supported paths as findings even without a capture. Keep unresolved protected/native/reflective paths visible. Do not require live execution to acknowledge an established static dataflow, and do not claim exhaustive absence from strings, stub methods, an empty importer or a bounded review.

The summary and viewer report telemetry findings, source endpoint rows, supplied-capture rows and authored scenarios separately. Source-only rows are optional navigation aids, not a prerequisite for a telemetry finding; never invent runtime timestamps/counts to fill a chart. For final report review, use [reporting quality and handoff](reporting-quality.md).

For full endpoint routes, payload fields and expandable source/capture details, follow [endpoint details](endpoint-details.md). The normalized hostname table is a separate navigation view and is not a complete endpoint report.
