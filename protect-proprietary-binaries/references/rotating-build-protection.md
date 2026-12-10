# Rotating Build Protection

Use this reference when the user asks for changing protection on each build, rotating DLL/app protection, or whether an existing workflow encrypts code. Inspect the current implementation before applying a label; a file named `encryption.md` or a setting named `scheme` is not proof of a cipher.

## Classify the changing material

| Observed mechanism | What changes | Accurate claim |
| --- | --- | --- |
| Obfuscar `CustomChars`, generated identifiers, or a JavaScript renamer seed | Naming alphabet, scope bindings, or symbol map | Randomized obfuscation, including when randomness comes from the operating system |
| XOR, Base64, packing, compression, embedding, or single-file bundling | Encoding or package representation | Encoding/packaging or obfuscation; no authenticated-encryption claim |
| AES-GCM or another maintained AEAD implementation | Ciphertext, unique nonce, and possibly DEK/key ID | Cryptographic encryption of the identified payload; confidentiality depends on the key source |
| Signing certificate or signing key | Publisher identity or trust anchor | Signing-key rotation; separate from payload encryption and obfuscation |

An encrypted resource does not imply the entire DLL or executable is encrypted. Trace the producer, container, runtime decryptor, key source, authenticated metadata, failure handling, and packaged bytes. When a client carries all material needed to decrypt, document actual cryptography separately from the limited resistance to local extraction. Do not infer encryption from changing hashes or absent strings.

For mixed applications, classify each owned native executable, managed hook, launcher, browser asset, and persisted-data store independently. Native hardening may coexist with managed renaming and a separate encrypted credential store; none establishes the others' protection.

## Per-build obfuscation

Use the protector's supported randomization mechanism, preserving runtime contracts and existing exclusions. Keep the profile policy/version stable until settings or compatibility change; use a build ID, seed/map hashes, pinned tool identity, and exact source/input/output hashes to identify each transformation.

Archive the effective configuration, seed when needed for reproduction, maps, private logs, and original/protected artifacts in restricted recovery storage. Verify each independently transformed component and final bundle member. A changed naming alphabet does not promise that every identifier or native byte changes.

When execution is authorized, compare two transformations of identical inputs in an isolated output location. Verify fresh randomness, changed supported mappings, preserved exclusions, and usable recovery material. Replaying an archived seed should reproduce the naming stage when the tool supports it; do not promise whole-build reproducibility where timestamps, signatures, or other stages vary. If building is user-owned or forbidden, leave this evidence pending and inspect source only.

## Cryptographic rotation

Read [cryptography-and-rotation.md](cryptography-and-rotation.md) for the actual cipher/container/key design. Keep the algorithm stable for ordinary rotation; generate keys and unique nonces at the declared scope. A fresh nonce with the same key is a new encryption operation, not key rotation. A new random DEK with a new `keyId` is key rotation; changing names or a build ID is not.

For encrypted build assets, bind authentication and recovery to the artifact identity and format. For persisted user data, separately plan old-read/new-write migration, atomic updates, portable backup/restore, rollback, and key retirement. Executable obfuscation must preserve existing configuration, database, import/export, API, installation, update, and supported-platform behavior. Do not add a Windows-only key dependency to an existing Linux or Wine workflow without a compatible design.

Before claiming AEAD verification, inspect the project tests and require authorized exact-plaintext recovery plus wrong-key and corrupted ciphertext/tag/AAD rejection through authentication failure. Include truncation, malformed-container, and old/new-key cases as appropriate. Passing no-op commands, fixture byte rewriting, file-hash differences, or a plaintext scan does not verify cryptography. The shared runner trusts these project-specific tests; its own orchestration tests are not cryptographic implementation evidence.

## Configuration and release continuity

Store source configuration under ignored `xapr/`, including project profiles, Obfuscar XML, shared build targets, and private input inventories. Back up its exact files before edits and include them in the normal private source backup and recovery receipt. A Git-only restore cannot recover ignored configuration; verify the private restore workflow before relying on it. Keep keys and recovery secrets in the appropriate restricted store, separate from public metadata and release packages.

Keep generated candidates and evidence in their established output directory, separate from `xapr/`. During a naming migration, inspect all consumers and verify both source backup inclusion and ignore behavior. Do not rewrite historical receipts to describe paths they never used.

Only the designated authorized protection stage creates fresh transformed bytes. Preserve the existing contract: some applications protect during Build, while a plugin may protect during its first Prepare after a new build. Once accepted, repeated preparation, installers, ZIP creation, and publication consume those exact tested bytes and verify their receipt. A late protector rerun invalidates earlier testing and any signature. When signing is configured, sign only after byte mutation and reverify the final package; retain an explicitly configured unsigned policy without claiming publisher authentication.

Record artifact-specific mechanism, key source or N/A, scheme/key/profile/build IDs, private recovery references, exact hashes, and remaining gates in `docs/encryption.md`. Keep source integration, offline artifact evidence, actual-host acceptance, and delivered-artifact confirmation distinct.
