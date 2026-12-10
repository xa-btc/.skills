# Exact-token managed IL

Use `scripts/managed_il.py` when the task needs complete IL for known MethodDef tokens and the installed ILSpy CLI cannot perform exact selection. This small authored adapter reuses ILSpy's public `PEFile` and `ReflectionDisassembler.DisassembleMethod` APIs. It does not implement a new disassembler, initialize target assemblies, execute target methods or infer caller/callee closure. The supplied ILSpy library and generated helper execute as trusted tools with the user's permissions.

Check the actual behavior before relying on CLI selection: locally exercised ILSpy 11.1.0.9782 accepts `--ilcode --member` but emits the entire assembly even for invalid tokens. Current upstream source differs from that release. The presence of both flags in help is insufficient capability evidence. The existing whole-assembly IL route remains valid evidence when its expanded scope is disclosed; do not label it selected output.

## Prepare and build once

Inspect the supplied `ICSharpCode.Decompiler.dll` and its distribution/license. The exercised combination is ILSpy 10.0.1.8346 with .NET SDK 10.0.402/net10.0. Other library/runtime combinations require their own build and behavior checks. ILSpy's MIT license and component notices remain attached to the separately installed library; the skill distributes only authored adapter source. No tool is installed or upgraded automatically.

```powershell
python -B "<skill-root>\scripts\managed_il.py" prepare --out "<case>\work\token-il-gen01" --decompiler "<ILSpy distribution>\ICSharpCode.Decompiler.dll" --framework net10.0
python -B "<skill-root>\scripts\managed_il.py" build --project "<case>\work\token-il-gen01" --dotnet "C:\Program Files\dotnet\dotnet.exe" --dependency "<selected SDK directory>"
```

Preparation creates a fixed authored project, exact source/support copies, an empty package-source configuration and a generation manifest. Building captures `dotnet --info` and the build through the public invocation API, with raw streams and input/output identities. The project uses the supplied library directly and disables parent `Directory.Build.props`, `Directory.Build.targets` and `Directory.Packages.props` imports. Supply relevant immutable SDK/runtime/configuration paths with repeatable `--dependency`; those declared paths do not claim runtime dependency closure. This operation is an authored build and remains subject to project restrictions. Never supply or build an imported target project.

Every build attempt reserves `build-evidence`; it cannot be repeated in place even if it fails. Preserve that generation and prepare a fresh directory after corrections. `generation-support/` retains the helper sources used to prepare the generation. The build manifest binds the generated sources and output inventory. Changed source, engine library or executable output is refused; do not rewrite manifests to make stale output current.

## Inspect and select

```powershell
python -B "<skill-root>\scripts\managed_il.py" run --project "<case>\work\token-il-gen01" --dotnet "C:\Program Files\dotnet\dotnet.exe" --target "<artifact.dll>" --sha256 "<indexed SHA-256>" --inventory --out "<case>\work\token-inventory-01" --dependency "<selected runtime directory>"
python -B "<skill-root>\scripts\managed_il.py" run --project "<case>\work\token-il-gen01" --dotnet "C:\Program Files\dotnet\dotnet.exe" --target "<artifact.dll>" --sha256 "<indexed SHA-256>" --token 0x06000003 --token 0x06000004 --out "<case>\work\selected-il-01" --dependency "<selected runtime directory>"
```

Inventory is JSON Lines: an artifact/MVID/count header followed by one row per MethodDef with its exact token, declaring TypeDef token, name and body availability. Names are navigation aids; overloads require their separate tokens and the exact artifact SHA-256. Repeated `--token` selects a batch in one process. Invalid, missing, repeated, zero-RID or wrong-kind tokens are refused; an invalid token never triggers whole-assembly fallback. The C# reader binds one immutable input snapshot to the expected hash before parsing, while the invocation receipt checks the original file before and after execution.

`token-il.stdout.bin` contains complete selected IL declarations, instructions, operands, locals and exception regions from ILSpy, with artifact SHA-256, MVID and token headers. A method without a managed body is explicit and yields a degraded result/engine exit 3; a native or other non-IL body is not decoded as IL. Invalid metadata or a mismatched hash fails. The helper's process success means the selected representation completed, not that a signature binding, semantic interpretation or runtime behavior has been proven. Preserve complete selected bodies and add further tokens for necessary callers, callees and state.

Register the run's result, invocation receipt and raw streams using the normal case evidence commands. Python `result.json` reports `xa-token-il-run-v1`, `state`, `operation`, `expected_sha256`, `tokens`, `invocation`, coverage and `target_execution:false`; raw invocation schema and lifecycle are owned by `invocation.py`. Output directories are exclusive and cannot overlap the input directory or authored build. Interrupted raw output without a completed invocation/result remains incomplete and must be retained before a new run.

## Validation and practical limits

Fresh owned fixtures exercise overloads, exception handlers/finally, absent managed bodies, missing/wrong-kind/duplicate tokens, malformed metadata, hash mismatch and preservation of earlier runs/builds. Runtime regressions require `XA_RE_TOKEN_IL_PROJECT` and `XA_RE_TOKEN_IL_FIXTURE`; the fixture contract is `Example.Transform(int)` with checked arithmetic and exception/finally regions, `Duplicate(int)`/`Duplicate(string)`, abstract `Absent(int)` and a P/Invoke `NativeDeclaration`. Set `XA_RE_TOKEN_IL_TEST_ROOT` to retain each test invocation. Tests never build or execute the target fixture.

Matched pilot measurements show a useful reduction for narrowly selected methods in large assemblies; they do not establish a general skill speedup or accuracy gain. Selecting most methods one at a time repeats process startup and parsing. Batch tokens, reuse authenticated output and use whole-assembly IL when the requested coverage is broad. Raw output streams to disk, but the immutable target snapshot and ILSpy's own parser use memory proportional to the admitted artifact. No hard process-memory bound, malicious-parser sandbox, transitive call closure, native-body recovery or universal engine-version compatibility is claimed.
