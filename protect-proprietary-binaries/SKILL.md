---
name: protect-proprietary-binaries
description: Protect proprietary plugins, managed DLLs, native applications, bundled scripts, and embedded or standalone data files by threat-modeling, integrating compatible obfuscation and anti-tamper controls, using standard authenticated encryption, separating secrets, rotating versioned keys and protection profiles, signing release artifacts, maintaining docs/encryption.md, and verifying the protected build. Use when asked to encrypt, obfuscate, harden, pack, anti-tamper, hide strings, signatures, or AoB patterns, deter decompilation or reverse engineering, protect intellectual property, sign or verify a protected release, rotate build protection, or audit the protection of distributed binaries and files.
---

# Protect Proprietary Binaries

Raise the cost of reverse engineering while preserving a recoverable, supportable release process. Treat obfuscation as delay and deterrence, not as proof that code or secrets on an attacker-controlled device can never be recovered.

## Non-negotiable rules

- Work only on artifacts and projects the user owns or is authorized to protect.
- Never describe a renamed, embedded, compressed, packed, or DLL-wrapped file as encrypted unless cryptography actually protects it.
- Never invent or randomly rotate cryptographic algorithms. Use a reviewed authenticated-encryption construction and rotate keys, nonces, protection profiles, and build-specific mappings.
- Never ship a long-lived credential, private signing key, master key, recovery key, webhook, or equivalent secret inside a client artifact. Obfuscating a secret does not make it secret.
- Never put secret values in `docs/encryption.md`, build logs, command lines, source control, release ZIPs, symbol maps, or the final response. Store only key identifiers and non-secret vault or recovery references.
- Keep reusable decryption keys outside the distributed artifact through an external, user-supplied, or platform-bound key source. Actual authenticated encryption with a client-recoverable key is still encryption, but its client-side confidentiality claim is limited to deterrence; record the primitive and key-recovery boundary separately.
- Preserve existing user changes. Inspect the worktree and release pipeline before editing. Back up irreplaceable protector maps, signing metadata, and key-recovery metadata outside any build directory that may be cleaned.
- Do not sign, publish, rotate live credentials, revoke keys, upload artifacts, or run a transaction-capable/live integration test unless the user authorized that action.
- Do not claim completion from a successful build alone. A protected plugin or application needs tests against the actual protected artifact and, when applicable, its real host.
- Honor project-specific no-build and user-owned build/runtime rules before running any workflow. A skill update, audit, or profile validation does not authorize compiling, replacing, or reloading an application. Use source inspection and permitted checks, and report unrun gates without requesting routine exceptions.

## Workflow

### 1. Discover the real release surface

1. Resolve the exact project root and read repository instructions.
2. Inspect project files, target runtimes and architectures, licenses and third-party obligations, release scripts, CI, signing, packaging, installers, existing obfuscator configuration, `.gitignore`, and `docs/encryption.md`.
3. Check the worktree before changing files. Keep unrelated edits untouched.
4. Identify runtime contracts that protection can break: reflection, serialization, dependency injection, exported/public APIs, plugin entry points, host discovery, IPC names, command strings, P/Invoke, native exports, resource lookup, XAML, generated code, licensing, stack traces, and updater expectations.
5. Inventory distributed artifacts and sensitive material. Classify each item as code/IP, credential, private user data, licensed asset, signature/pattern, symbol/map, configuration, or public metadata.

Obfuscation does not change source-disclosure, attribution, notice, or redistribution duties. Stop before creating a closed-source/proprietary release when the project or a dependency license appears incompatible, report the exact conflict, and request direction.

Create or update `docs/encryption.md` early so the design and implementation cannot drift apart. Use `scripts/Initialize-ProtectionRecord.ps1 -ProjectRoot <project>` for a new project or copy `assets/encryption.md.template` manually.

If the current Windows execution policy blocks these inspected local scripts, run only that process with `powershell.exe -NoProfile -ExecutionPolicy Bypass -File <script> ...`; do not weaken the machine-wide policy.

### 2. State the threat model before choosing controls

Record who receives the artifact, what must be protected, the likely attacker capability, acceptable runtime/network dependencies, performance constraints, and the consequence of recovery or tampering.

Use these boundaries:

- To deter casual decompilation, use compatible renaming, control-flow transformation, string/resource protection, and release-symbol separation.
- To detect modification, use signatures, authenticated manifests, and a compatible anti-tamper layer.
- To keep arbitrary data confidential, use authenticated encryption and external key management.
- To protect credentials, remove them from the distributed artifact; prefer a server broker, short-lived scoped token, user-supplied secret, or platform vault.
- To prevent a determined local administrator from recovering code or plaintext while it executes locally, explain that a client-only design cannot guarantee this. Redesign the trust boundary when that guarantee matters.

Read [cryptography-and-rotation.md](references/cryptography-and-rotation.md) before implementing encryption, key storage, or rotation. Read [platform-adapters.md](references/platform-adapters.md) for the project type being protected.

For fresh protection on each build, read [rotating-build-protection.md](references/rotating-build-protection.md). First trace what actually changes: an obfuscator alphabet/seed/map, an encryption key/nonce, or a signing identity. Cryptographically secure randomness alone does not make a naming transformation encryption. This skill covers both obfuscation and authenticated encryption; use a separate specialist skill only when an independently scoped key-management service or protocol requires it.

Read [protected-build-runner.md](references/protected-build-runner.md) before changing build scripts or claiming that encryption/protection was verified. Prefer the bundled deterministic runner over a prompt-only build checklist when the workflow will be reused across projects.


### 3. Choose a layered protection profile

Select only controls supported by the actual runtime and threat model:

| Layer | Purpose | Typical controls |
| --- | --- | --- |
| Secret separation | Prevent reusable secret extraction | Server-side secret, OS vault, hardware-backed store, short-lived token |
| Data confidentiality | Protect assets/configuration at rest | Versioned AEAD envelope, random DEK, unique nonce, authenticated metadata |
| Managed-code deterrence | Raise decompilation cost | Renaming, control flow, string/resource protection, compatible anti-tamper |
| Native hardening | Raise analysis/exploitation cost | Optimized release build, symbol separation, platform mitigations, signing |
| Integrity/provenance | Detect tampering and identify publisher | Authenticated manifest, package hash, Authenticode/platform signing |
| Operational recovery | Make rotation and debugging possible | Escrowed maps, tool/config hashes, key IDs, rollback and incident procedure |

Do not enable every protector option blindly. Start with the strongest compatible profile, declare exclusions narrowly, and add a test for each exclusion.

### 4. Integrate into the release pipeline

Use the tool-specific documented order. The usual dependency is:

```text
restore -> compile -> pre-protection tests -> obfuscate/protect
        -> encrypt private payloads -> post-protection tests
        -> sign final bytes -> package -> hash/inventory -> release gate
```

- Pin the protector and signing-tool versions used by CI.
- Keep project-local profiles, Obfuscar configuration, shared build targets, and private source inventories in `xapr/`. Keep `/xapr/` ignored by Git unless the user explicitly requests it tracked; non-secret configuration is not automatically public. Include its exact inputs in the project's private source backup and restricted recovery workflow.
- When migrating an existing `protection/` directory, update every consuming import, script, profile, template, source inventory, backup rule, test fixture, and current documentation path. Preserve historical receipts as evidence of their original inputs. Keep generated output in its established separate build directory so cleaning outputs cannot erase source configuration or recovery inputs.
- Store renaming maps, symbol files, seeds when required for reproducibility, and recovery metadata in restricted archival storage; never distribute them with the release.
- Make the protected output a distinct artifact. Do not overwrite the only known-good unprotected build.
- Ensure a release cannot silently fall back to an unprotected artifact. Fail closed when the protection stage, signing stage, required map archival, or validation stage is missing.
- Sign only after the final byte-mutating protection step. Verify the signature after packaging or installation as appropriate.

For reusable verification, copy `assets/protection-profile.json.template` to `xapr/protection-profile.json` and run `scripts/protected_build.py` only when application execution is authorized. Keep the profile non-secret and project-relative. The runner orchestrates project-owned protection and encryption implementations; it is not itself a cipher or obfuscator. It executes project commands as argument arrays with `shell=False`, suppresses child output, requires distinct fresh artifacts, verifies the exact protected ZIP member and exact package inventory, loads literal/key probes only through an environment-variable path outside the project, and never publishes.

Choose one runner model truthfully:

- `server_rva`: verify raw patterns are absent, but make no encryption claim;
- `offline_aead`: require actual authenticated encryption, reviewed authorized-decrypt and corruption-rejection checks, and supplied plaintext/key-byte absence evidence; those scans do not prove runtime key secrecy;
- `client_obfuscation`: label the result obfuscation/deterrence, even when literals are encoded or embedded.

Do not place a build, protect, sign, package, and upload workflow behind one inseparable command. Existing build scripts may remain unchanged only when they already expose deterministic stage entry points, use explicit inputs/outputs, fail nonzero, package exactly the supplied protected artifact, and never publish as a side effect.

### 5. Version and rotate safely

Use three separate identifiers:

- `schemeVersion`: container and cryptographic format. Change only for a format or algorithm migration.
- `keyId`: non-secret identifier for the active data/key-encryption key. Change on key rotation.
- `profileId`: protector configuration and compatibility profile. Change when protection policy or compatibility changes; record per-build mappings separately.

For encrypted data, generate a cryptographically random data-encryption key at the chosen scope and a unique nonce for every encryption under that key. Prefer envelope encryption so a key-encryption key can rewrap data keys without rebuilding all content. During rotation, support deliberate old-read/new-write migration, verify rollback and recovery, then retire the old key only after all required artifacts are migrated.

For obfuscation, per-build variation may include a supported randomized mapping or seed, but archive whatever is needed for crash analysis and reproducibility. Do not call randomized names or XOR encoding encryption.

Keep a stable `profileId` while the protection policy is unchanged; bind each fresh seed/map or encryption operation to a separate build ID and exact input/output hashes. Introduce fresh variation only at the project's designated protection stage, which may be Build or the first Prepare for a newly built candidate. Once protected bytes are accepted, repeated preparation, packaging, and publication must preserve them and reject stale or missing receipts. Do not rotate persisted user-data keys merely because executable names change.

Record every change in the rotation ledger in `docs/encryption.md`; record identifiers and locations, never key material.

### 6. Verify the artifact that will ship

Run checks proportional to risk:

1. Validate `docs/encryption.md` with `scripts/Test-ProtectionRecord.ps1 -ProjectRoot <project>`. Use `-AllowDraft` only for interim checks; release validation must pass without it.
2. Build through the protected release path from a clean, appropriately backed-up output location.
3. Run unit/integration tests against the protected output, not only the pre-protection assembly.
4. Launch the protected application or load the protected plugin in its real host. Exercise discovery, serialization, IPC, commands, updates, native calls, resources, and failure paths.
5. Inspect the release with an appropriate decompiler, strings scanner, archive viewer, dependency lister, and signature verifier. Search for known sensitive literals without printing their values.
6. Confirm private symbols/maps, unprotected assemblies, raw assets, temporary plaintext, credentials, and local key bundles are absent from the package and Git staging set.
7. Modify or corrupt a test copy and confirm authenticated encryption, signatures, or anti-tamper controls fail closed without destroying user data.
8. Confirm old-version read/new-version write and rollback behavior when a rotation is involved.
9. Hash and inventory the exact final artifacts. Attach evidence to the project record without including secrets.

For the shared offline gate:

```powershell
python -B "<skill-directory>\scripts\protected_build.py" --profile "<project>\xapr\protection-profile.json" --validate-only
python -B "<skill-directory>\scripts\protected_build.py" --profile "<project>\xapr\protection-profile.json"
```

Add `--authorize-signing` only when the user separately authorizes the configured local signing step. The flag does not authorize publication, upload, certificate/key rotation, or live/runtime actions.

The runner deliberately ends at `protected build verified offline`; its evidence always leaves real-host runtime acceptance pending and release-artifact confirmation false. Elevate the status only after the actual host/runtime gate passes and the delivered artifact hash is proven to be the audited hash.

Also verify required license and third-party notices are present; protection must not hide or remove them.

Report status precisely as one of: design only, source integrated, protected build verified offline, runtime acceptance pending, or release artifact confirmed. Keep operator-only and live-service gates explicit.

### 7. Maintain the project record

Keep `docs/encryption.md` source-accurate. It must identify:

- protected artifacts and residual risks;
- protector/tool versions, config path and config hash;
- algorithm/container version without secret parameters;
- `keyId`, non-secret store reference, rotation trigger, and compatibility window;
- exclusions and the test covering each one;
- signing method and public certificate identity/fingerprint;
- restricted location of maps/symbols/recovery material;
- exact release stages and environment-variable names, but no values;
- verification evidence, remaining runtime gates, rollback, and incident response.

If documentation describes protection that source or release artifacts do not implement, mark it planned or remove the claim. Treat any credential found in source or a prior artifact as exposed and recommend rotation through an authorized secret-management workflow.

## Bundled resources

- `assets/encryption.md.template`: copy to `<project>/docs/encryption.md` for the non-secret protection record.
- `assets/protection-profile.json.template`: copy to the project for deterministic, cross-project protected-build orchestration.
- `assets/map-archive-receipt.json.template`: non-secret receipt schema for a required restricted map-archive stage.
- `scripts/Initialize-ProtectionRecord.ps1`: create the record without overwriting an existing one.
- `scripts/Test-ProtectionRecord.ps1`: validate required sections, unresolved draft markers, and common accidental-secret patterns without echoing matched values.
- `scripts/protected_build.py`: run the local protection pipeline, suppress secret-bearing child output, and audit fresh artifacts and the exact ZIP without publishing.
- `references/cryptography-and-rotation.md`: read before choosing encryption, key storage, container layout, or rotation behavior.
- `references/rotating-build-protection.md`: distinguish per-build naming variation from cryptographic rotation, preserve tested bytes across release stages, and recover exact private `xapr/` inputs.
- `references/platform-adapters.md`: read the relevant adapter before changing a managed DLL, hosted plugin, native application, script bundle, or embedded resource.
- `references/protected-build-runner.md`: profile schema, stage/model contracts, build-script integration, private probes, signing gates, and bounded evidence claims.
