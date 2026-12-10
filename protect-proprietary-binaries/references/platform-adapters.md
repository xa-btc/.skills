# Platform Adapters

Read only the sections relevant to the target project, then confirm current tool and runtime documentation.

## Static inspection of shipped artifacts

Inspect a hash-pinned copy of the exact protected artifact and package. Identify the actual container, executable format, architecture, resources, dependencies, and managed/native boundaries before choosing tools. Compare these inventories with the corresponding unprotected or previous protected artifact before decompiling changed code. Start with relevant types, functions, resources, and strings; broaden inspection when packing, generated code, dynamic loading, or native boundaries prevent a supported finding. Targeted reconstruction does not replace the required complete package, private-input, and probe audits.

Search extracted code-bearing trees with `rg -uu` when hidden or ignored bundle content may matter, recording exclusions. Keep input/output hashes, tool versions, exact non-secret options, completion status, diagnostics, and inspected coverage with the verification evidence. Reuse saved analysis only when those inputs match and its outputs are intact. Show bounded excerpts and preserve complete non-secret supporting evidence; suppress private values and never put keys or probe contents in command lines, logs, or manifests.

A missing string or failed decompilation establishes only the result of that inspection on those bytes. It does not prove encryption, unrecoverable keys, or runtime confidentiality. Cite artifact-bound file/offset or method locators for observed facts and label inferred or unresolved behavior. The protected-build runner's existing hashes and probe checks do not automatically perform or validate this analyst inspection; build, signing, and real-host authorization gates remain unchanged.

## Managed .NET DLLs and applications

Inspect target frameworks, runtime identifiers, strong naming, trimming/AOT, single-file publishing, ReadyToRun, serializers, reflection, dynamic loading, and native interop before selecting a protector.

Typical protection profile:

- rename private/internal symbols aggressively while preserving externally discovered names;
- protect sensitive literals and resources where runtime cost is acceptable;
- add compatible control-flow and anti-tamper transformations incrementally;
- keep PDBs and protector maps out of the package but archive them securely;
- re-sign after any tool changes signed assembly bytes;
- run tests and a decompiler/string inspection on the final protected assembly.

Common keep/exclusion surfaces:

- public library API and reflection targets;
- JSON/XML/binary serialization names and persisted types;
- dependency-injection or MEF discovery;
- WPF/XAML, resource names, generated bindings, and markup lookup;
- P/Invoke method/entry-point names, COM visibility, native exports;
- stack-trace mapping, crash reporting, licensing, and updater metadata.

Strong-name signing provides assembly identity and integrity semantics; do not present it as publisher trust or secret protection. Use the platform's code-signing mechanism for publisher provenance.

Native AOT can raise analysis cost as a side effect of native compilation, but it is not a confidentiality guarantee. Its trimming, dynamic-loading, and runtime-code-generation limits often make it unsuitable for general plugin systems. Treat trim warnings as release blockers until narrowly justified and tested.

## Hosted plugins

A plugin must survive both managed tests and host discovery. Preserve the host-visible entry type, required constructors/interfaces/attributes, manifest identity, command and IPC contracts, dependency resolution, and resource names.

For Dalamud/FFXIV plugins, inspect and test at least:

- `IDalamudPlugin` entry point and service injection;
- manifest/internal name and assembly naming;
- command strings and IPC provider/subscriber names;
- Dalamud service attributes and reflection-discovered configuration;
- native signatures, delegates, P/Invoke, hooks, and generated interop;
- config serialization and migration;
- load, unload, update, and host-version compatibility in the actual client.

Do not call an offline DLL build runtime acceptance. Keep the in-client/operator smoke gate explicit, and do not bump plugin versions unless the user asks.

Package the dependencies, native libraries, manifests, and runtime assets the host actually requires. A DLL-only distribution policy means source and private build products stay out; it must not silently omit required runtime files.

Check project and dependency licenses before treating a plugin as proprietary. Obfuscation cannot remove copyleft source duties, attribution, notices, or other redistribution conditions.

## Native Windows applications and DLLs

Use optimized release compilation, compiler/linker hardening supported by the target, separate private debug symbols, least-privilege runtime design, dependency control, and Authenticode signing of final bytes. Consider control-flow protections, ASLR/DEP compatibility, stack protection, and link-time optimization based on current compiler documentation.

For Windows signing, use current SignTool guidance, SHA-256 digesting, and RFC 3161 timestamping when the certificate and release policy support it. Redact secret-bearing tool output, verify the completed signature, and keep private signer material outside the repository.

Exported ABI names, plugin interfaces, delay-loaded dependencies, installers, update signatures, crash dumps, and antivirus/EDR behavior need protected-build tests. Native compilation raises reverse-engineering cost but does not make locally executing logic secret.

## Python, JavaScript, and Electron bundles

Bundling, bytecode compilation, ASAR packaging, minification, and conversion to an executable or DLL are not encryption. Attackers can often recover source-like logic and embedded constants.

Keep master credentials and high-value proprietary decisions server-side when possible. Use code signing, dependency/package integrity, platform storage for per-user secrets, and a native component only when its added reverse-engineering cost justifies the maintenance burden. Treat keys compiled into native helpers as recoverable.

## Arbitrary files embedded in DLLs

Embedding a file as a resource or converting it into a DLL changes packaging, not confidentiality. Choose one:

- Public/non-sensitive resource: embed directly and inventory it.
- Licensed or private resource with an external key source: encrypt with a versioned AEAD container before embedding; decrypt only when needed.
- Resource whose key must ship in the same offline client: identify any actual AEAD primitive and describe the confidentiality boundary as local extraction deterrence; the client key and runtime plaintext remain recoverable.
- Credential or universal service secret: do not embed it; redesign around a server or per-installation/user provisioning.

Authenticate resource identity and version as associated data so ciphertext cannot be silently swapped between paths or products.

## Tool-selection checklist

Before adopting or changing a protector, verify its current official documentation and license:

- target framework/runtime/architecture and host support;
- CI-friendly non-interactive operation and deterministic failure codes;
- rename map, seed, symbolication, and recovery behavior;
- strong-name and platform-signing order;
- trimming/AOT/single-file and native dependency compatibility;
- anti-tamper/packing effects on startup, updates, crash reporting, antivirus, and platform policy;
- per-assembly keep rules and diagnostics for broken reflection;
- reproducible version pinning and an offline or escrowed recovery path;
- commercial redistribution and build-agent licensing.

Do not select a product solely because it advertises the most transformations. Prefer a supportable profile that survives final-artifact verification.

## Release-order variations

The generic order is compile, protect, encrypt assets, test, sign, package, and verify. Change it only when official tool documentation requires another order. Record the exact order and why in `docs/encryption.md`.

Never mutate signed bytes without signing again. Verify signatures and hashes on the exact package delivered to users, not only an intermediate file.

## Official starting points

- [OWASP application resilience](https://mas.owasp.org/MASVS/11-MASVS-RESILIENCE/) and [obfuscation guidance](https://mas.owasp.org/MASTG/knowledge/generic/MASVS-RESILIENCE/MASTG-KNOW-0111/): scope and limits of obfuscation.
- [Microsoft public and confidential client applications](https://learn.microsoft.com/en-us/entra/msal/msal-client-applications): why distributed desktop/plugin clients cannot safely hold a universal client secret.
- [Microsoft Native AOT limitations](https://learn.microsoft.com/en-us/dotnet/core/deploying/native-aot/) and [trim-warning guidance](https://learn.microsoft.com/en-us/dotnet/core/deploying/trimming/fixing-warnings): dynamic loading and reflection constraints.
- [Microsoft strong-name guidance](https://learn.microsoft.com/en-us/dotnet/standard/assembly/create-use-strong-named): strong names are identity, not a security trust boundary.
- [Microsoft SignTool](https://learn.microsoft.com/en-us/windows/win32/seccrypto/signtool) and [Authenticode timestamping](https://learn.microsoft.com/en-us/windows/win32/seccrypto/time-stamping-authenticode-signatures): sign and timestamp final Windows artifacts.

Recheck these and the chosen protector's official documentation at implementation time because runtime, tooling, and licensing support can change.
