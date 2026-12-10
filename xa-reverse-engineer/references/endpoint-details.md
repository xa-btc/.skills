# Endpoint reports and capture details

For networking investigations, provide a case-owned `Endpoint Report.md` and an indexed endpoint record for each supported full route or explicitly unresolved candidate. Include purpose, method, payload fields and their origins, headers/credential sources, triggers, conditions, transport, finding/evidence IDs, exact code locators and remaining gaps. Keep configurable templates and unresolved joins labeled; do not turn a domain constant into a demonstrated request. Link exact sensitive values to classified private findings rather than putting them in public descriptions.

## Build the detail index

Author a case-owned manifest with `schema_version: 1`, a scope paragraph and an `endpoints` array. Each endpoint has `id`, `title`, `url`, `method`, `purpose`, `provenance`, `status`, `sensitivity`, `finding_ids`, `evidence_ids`, `data_fields`, `headers`, `triggers`, `conditions`, `transport`, `locators` and `limitations`. Data fields use `{name, description}`; headers identify their name, source and sensitivity, with a restricted finding ID when appropriate. Source-supported schemas describe recovered code and must not contain invented captured payloads, timestamps or responses.

When a destination comes from configuration or a response, keep `url: null` and supply an explanatory `url_template` instead of inventing a hostname or scheme. An established dynamic request can be source-supported while its route remains unresolved. Record unjoined declarations as candidates with method `UNKNOWN` and unknown payload fields until caller/serialization joins support more. Inventory already recovered route declarations separately from traced requests so partial analysis does not hide known candidates.

```powershell
python -B "<skill-root>\scripts\endpoint_details.py" build --case "<case>" --input "<case>\work\endpoint-details\endpoint-manifest.json"
python -B "<skill-root>\scripts\xa_re.py" validate --case "<case>" --check-source
python -B "<skill-root>\scripts\viewer.py" --case "<case>"
python -B "<skill-root>\scripts\viewer.py" --case "<case>" --redact
```

The explicit build captures the manifest as evidence and produces `index/endpoints.json` with a separate materialization receipt binding its exact bytes. It can enrich endpoint records from already imported supplied HAR/log records, reading their retained, hash-verified raw evidence during the build. Rendering then uses the indexed detail snapshot. Use `--replace` to deliberately rebuild a stale detail index, retaining its prior version. Rebuild after changing findings, evidence or imported telemetry; stale or altered detail snapshots must fail validation and rendering. Finish all mutations before obtaining the two final reviews.

## Inspect an endpoint

The viewer's **Endpoints** section shows full routes, methods, source status and captured-row counts. Select an endpoint to see its recovered request schema, headers, triggers, conditions, limits and linked findings/evidence. **Traffic capture details** contains expandable supplied records when present. The **Imported rows** section retains every original normalized record and its provenance.

Private source records preserve the exact original `source_url`, including its query/template, alongside the query-free canonical route used for capture matching. This keeps static parameters visible without confusing them with observed query values. Original source URLs may contain userinfo or sensitive queries, so that field is classified restricted and omitted from the redacted view; safe parameter descriptions remain in the recovered schema/report.

For supplied HAR records, private details retain the actual request URL, method, headers, query, cookies and body fields, response status/headers/content, timing and source record identity when those fields exist. Supplied JSON/JSONL/CSV records retain the original available record and explicit field-availability limits. Missing request bodies, responses, timing or process identity remain missing. A normalized log row is not proof of an HTTP request/response exchange. Capture linkage requires the actual route and method; records lacking either remain separately unresolved instead of being attached to a source method or another path on the same host.

Static endpoints with no supplied traffic show zero captured rows and an explicit no-capture message alongside their source-supported fields. Source-static rows and authored scenarios cannot become observed traffic. Counts describe supplied indexed records and weights, not deduplicated connections or exhaustive collection. Keep route variants separate when transport, path or method differs.

Private capture details can contain credentials, cookies, bodies and personal data. The private viewer preserves those indexed excerpts as inert text. The redacted view removes raw request/response content and restricted header values, retaining safe metadata and provenance; it remains a derivative requiring review before sharing. Neither view contacts endpoints or executes captured content. Keep real cases, manifests and generated viewers outside the shared skill package.

Include `Endpoint Report.md`, both viewers and the endpoint index in the final review scope. The evidence reviewer checks endpoint/dataflow joins and capture attribution; the report reviewer verifies that route details explain the data and disclose missing capture fields. A specialized endpoint report need not repeat unrelated signature/recovery findings, but the main report and summary must retain all material findings. Freeze the specialized report as a deliverable and explicitly select the main summary surfaces when preparing the handoff.
