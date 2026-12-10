# Source, package and reconstruction correspondence

Use this route for a pasted repository/dump directory, an old/new source comparison, a supplied source versus shipped binary question, or a reconstruction review. Existing source can answer many questions without decompilation. Keep implementation, build and runtime actions within the user's actual request and [execution boundaries](execution-boundaries.md).

## Define the paired inputs

Record each input's role, selected root/subtree, acquisition URL/commit or archive identity, file hashes, dirty/untracked state and version/configuration. A Git commit alone does not identify dirty source; a dump directory timestamp does not identify an upstream endpoint. For distributed software, distinguish the actual released package from an auto-generated source archive. Preserve package/PDB and source association evidence, with missing submodules, LFS files, generated source and unavailable components visible in coverage.

Inventory both trees deterministically and account separately for production source, tests, generated code, vendored dependencies, package binaries, assets, manifests, locks and license/notices. A source-root tree hash only covers its selected roots after exclusions. Compare important companion files outside those roots before claiming unchanged dependencies, tests, package inputs or rights. Put generated reports outside the compared inputs so they cannot contaminate the next inventory.

Find exact changed symbols, signatures, IPC channels, dependencies or distinctive literals first, then follow registrations, wrappers, callers and failure/cleanup paths. A literal search needs literal matching rather than accidental regex interpretation. A no-match result is meaningful only within the actual searched roots, file kinds, limits and decoding coverage. Missing roots, ignored files, capped extraction and inaccessible source are unreviewed, not unaffected or absent.

## File and member decisions

Use path/content identity for files and stable signature/declaring-type context for members. Line numbers are navigation, not identity. Account for additions, removals, renames, overloads, nested/generated types, callbacks, state machines, defaults, serialized shapes, attributes, registration and dependency changes. An identical rename proves byte identity, while a line-change count says little about behavioral impact.

For a selected module or full review, retain every member and relevant local/upstream difference in a coverage table. Group generated members under an owner only with an explicit mapping. Classify each difference as intended behavior change, confirmed bug fix, compiler/compatibility repair, equivalent representation or unresolved. Prioritize changed bodies and old uncertainties; a small diff changes review order rather than an exhaustive coverage obligation. Link retained evidence instead of copying it.

Compare source/PDB/SourceLink checksums and exact compiled IL when source-to-binary correspondence matters. Compiler helpers, generated assembly files, bundled dependencies and multiple declarations per file must not become false missing-source findings. Missing symbols or an unknown source commit make correspondence incomplete. Source correspondence does not itself prove a reproducible build, authorship or deployed runtime behavior.

Keep API shape, metadata/build identity and body/behavior deltas separate. An MVID, PDB GUID or timestamp change can identify a build without proving a code change. A normalized body match may omit locals, exception regions or metadata needed for equivalence. Verify the decisive complete IL and relevant callers before asserting that a patch seam, authentication check or output behavior is unchanged. Do not transplant raw offsets between builds.

## Reuse and reconstruction

Recheck both sides of a prior comparison and the relevant method, tool, configuration, helper and fixture identities. An unchanged personal-project file cannot preserve a conclusion if its reference, caller or shared dependency changed. Preserve finding IDs and evidence dates; mark retained, rechecked, superseded and unresolved conclusions. Never update a hash merely to make a freshness check pass.

For reconstructed behavior, distinguish captured original evidence from authored substitutes. Prefer fixtures that exercise the actual reconstructed source with explicit external boundaries. An unchanged extracted fixture does not prove its current production counterpart is unchanged. Do not modify or rerun frozen evidence to relabel it current; make a fresh authored successor when appropriate. Mocked calls, source review and successful compilation are different kinds of evidence. Do not fill missing functionality with silent success stubs or weakened authorization checks. See [reconstruction](reconstruction.md) for build/preview execution and parity reporting.

Call an operation a Git merge only when a common ancestor is established. Otherwise use a file/symbol decision matrix and transplant only selected changes when implementation is requested. Preserve intentional local fixes, existing review decisions and dirty work; an upstream implementation can contain defects too. A review does not authorize whole-tree replacement, dependency installation, project builds, publishing or service changes.

## Rights and provenance

Retain known license files, file headers, notices, provenance and user-supplied ownership/context. Match features by behavior and constraints before judging similarity. Required ABI/API/protocol shapes, game IDs, native layouts and signatures from the same binary can match independently. Similarity scores, chronology, missing attribution or missing source alone do not prove copying direction or a licensing defect.

For multiple references, retain each actual inspected implementation or a specific coverage gap. Group one redesign/remedy as one opportunity while keeping all affected source pairs; preserve report-qualified finding IDs. Inspect detailed licensing history or release obligations only when requested or material to a demonstrated reuse concern. Do not embed upstream code in the skill or reconstructed deliverables merely because its repository is public.

Finish with the requested conclusions, complete retained decision/coverage records, exact code locations, current evidence links and the smallest unresolved next checks. Codebase examples should identify their source and whether they are copied, decompiled, normalized or newly authored. A concise summary may link full records rather than discard no-impact or unresolved rows.
