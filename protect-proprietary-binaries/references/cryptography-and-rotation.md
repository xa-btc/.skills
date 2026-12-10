# Cryptography and Rotation

Use this reference before implementing encrypted files, embedded resources, protected configuration, key storage, or rotation.

## Design rules

1. Use a maintained platform or library implementation of authenticated encryption. Prefer AES-GCM where hardware/platform support and nonce discipline are reliable, or XChaCha20-Poly1305 where a vetted library and its larger nonce are appropriate. For a new .NET AES-GCM format, the default profile is a random 32-byte key, a fresh 12-byte nonce per encryption under that key, and a 16-byte tag; construct `AesGcm` with the expected tag size on current .NET.
2. Never design a custom cipher, combine primitives ad hoc, use ECB, treat XOR/Base64/compression as encryption, or encrypt without integrity protection.
3. Authenticate all routing-critical metadata: format version, algorithm identifier, key ID, artifact identity, content type, and any length fields that influence parsing.
4. Generate keys and nonces with a cryptographically secure random generator. A nonce need not be secret, but it must satisfy the selected algorithm's uniqueness requirements. Never reuse an AES-GCM key/nonce pair.
5. Parse encrypted containers with strict bounds. Reject unknown versions, algorithms, malformed lengths, truncated tags, duplicate fields, and authentication failure before releasing plaintext.
6. Keep plaintext lifetime short, avoid temporary plaintext files, and clear sensitive buffers where the runtime permits. State that managed-memory clearing is best effort.
7. Separate confidentiality keys from signing keys and from credentials. Give each key one purpose.

For large files, use a maintained streaming or chunked authenticated-encryption format. Do not invent a chunk protocol casually. If the selected library requires application-defined chunking, every chunk needs a unique nonce plus authenticated file identity, chunk index/count, and final-length semantics so reordering, duplication, truncation, and cross-file substitution fail closed.

## Prefer envelope encryption

Use this hierarchy when the application can access an external or platform-bound key:

```text
key-encryption key (KEK, vault/platform controlled)
  -> wraps random data-encryption key (DEK)
       -> encrypts one artifact, tenant, installation, or release scope
```

Store the ciphertext, nonce, authentication tag, non-secret `keyId`, and wrapped DEK in the container. Store the KEK outside the release artifact. Rotation of the KEK can then rewrap DEKs; rotation of a DEK requires re-encrypting its protected content.

Choose DEK scope from blast radius and operational cost. Per-file or per-installation keys reduce blast radius. A single key for all customers and all releases creates a universal failure point.

## Distributed-client reality

Choose a key source explicitly:

| Need | Preferred design | Security boundary |
| --- | --- | --- |
| Online proprietary service logic | Keep logic and master secrets server-side | Server authorization and isolation |
| Per-user local private data on Windows | DPAPI or an OS-backed credential/key store | User or machine account, not an active local admin |
| Enterprise-managed client | OS/hardware-backed key plus remote policy/attestation where justified | Device and management plane |
| Portable offline encrypted file | User-supplied secret with a memory-hard, versioned KDF | Strength and handling of user secret |
| Same binary must decrypt its bundled asset with no external input | Treat embedded or locally derived key as recoverable | Local extraction deterrence; actual AEAD remains encryption with a limited confidentiality boundary |

Do not hardcode a preset passphrase or ship a key file next to the encrypted payload. If an application can derive a key solely from public constants in that application, an analyst can reproduce the derivation.

For an interactive Windows application, prefer DPAPI current-user scope unless the runtime identity requires another design. Machine scope allows other users on that machine to decrypt and must be an explicit, documented choice. DPAPI is local at-rest protection; it is not a portable customer-file key-management system.

For any local secret store, validate inputs before protection, use least-permissive filesystem ACLs, write through a same-volume temporary file and atomic replacement where possible, suppress values from logs/errors, and clear temporary plaintext buffers on every exit path.

## Versioned container

Use a documented, bounded format similar to:

```text
magic | schemeVersion | algorithmId | keyId | nonceLength | nonce
      | ciphertextLength | ciphertext | tagLength | authenticationTag
```

The exact encoding, integer endianness, maximum sizes, and authenticated metadata must be specified in `docs/encryption.md`. Do not serialize a language-native object graph directly as a long-term encrypted format.

Keep these identifiers distinct:

- `schemeVersion`: parser/format/algorithm contract.
- `keyId`: lookup identifier, never the key itself.
- `profileId`: obfuscator and compatibility configuration.
- build/release ID: artifact lineage.

A protector may use a separate naming-scheme identifier; do not confuse that identifier with a cryptographic `schemeVersion`. Keep cryptographic scheme/key fields N/A when no encrypted payload exists. Fresh nonces do not rotate keys, and a CSPRNG-generated obfuscation seed is not an encryption key. Trace the cipher and decrypt path before describing rotating encryption; use [rotating-build-protection.md](rotating-build-protection.md) for build-stage evidence and private configuration recovery.

## Rotation protocol

Trigger rotation on schedule and immediately after suspected exposure, personnel/access changes, cryptographic weakness, key-store compromise, or an excessive encryption-volume threshold.

Use this sequence:

1. Inventory every reader, writer, release, backup, and recovery dependency.
2. Create the new key in the authorized store and assign a new non-secret `keyId`.
3. Deploy readers that accept the required old and new versions/keys.
4. Switch writers to the new key and create unique nonces.
5. Rewrap or re-encrypt retained data as the design requires.
6. Verify new writes, old reads, corrupted-data rejection, rollback, restore, and telemetry that exposes only IDs.
7. Stop old writes, wait through the declared compatibility window, and verify no required artifact depends on the old key.
8. Revoke or destroy the old key through the authorized key-store workflow.
9. Append the non-secret result to the rotation ledger.

Never destroy an old key until retention, rollback, backups, installed-client compatibility, and legal/recovery requirements are resolved. If key loss makes data unrecoverable, document that before release.

## Rotation of obfuscation profiles

Randomized symbol maps and transformations can make releases differ, but this is not cryptographic key rotation. For each protected release:

- record the pinned tool version, `profileId`, config hash, and input/output hashes;
- archive maps/symbols/seeds required for support in restricted storage;
- keep compatibility exclusions stable unless tests justify a change;
- test updates and crash symbolication across versions;
- never distribute the archived map with the protected binary.

Prefer an auditable stable cryptographic scheme with rotated keys over "random encryption logic." Algorithm agility is for controlled migration when a primitive or format changes, not routine novelty.

## Primary references to recheck when implementing

- [OWASP Cryptographic Storage Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Cryptographic_Storage_Cheat_Sheet.html): authenticated modes, key lifecycle, and custom-crypto warnings.
- [OWASP Secrets Management Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html): secret lifecycle and storage boundaries.
- [NIST SP 800-57 Part 1 Rev. 5](https://csrc.nist.gov/pubs/sp/800/57/pt1/r5/final): key-management lifecycle and cryptoperiod guidance.
- [NIST SP 800-38D](https://csrc.nist.gov/pubs/sp/800/38/d/final): GCM authenticated encryption and IV uniqueness requirements.
- [Microsoft `AesGcm.Encrypt`](https://learn.microsoft.com/en-us/dotnet/api/system.security.cryptography.aesgcm.encrypt), [`AesGcm.NonceByteSizes`](https://learn.microsoft.com/en-us/dotnet/api/system.security.cryptography.aesgcm.noncebytesizes), and [SYSLIB0053](https://learn.microsoft.com/en-us/dotnet/fundamentals/syslib-diagnostics/syslib0053): current .NET nonce/tag and constructor requirements.
- [Microsoft `RandomNumberGenerator.Fill`](https://learn.microsoft.com/en-us/dotnet/api/system.security.cryptography.randomnumbergenerator.fill) and [`CryptographicOperations.ZeroMemory`](https://learn.microsoft.com/en-us/dotnet/api/system.security.cryptography.cryptographicoperations.zeromemory): random generation and best-effort buffer clearing.
- [Microsoft DPAPI guidance](https://learn.microsoft.com/en-us/dotnet/standard/security/how-to-use-data-protection): Windows user/machine-bound local protection.
- The selected protector's official compatibility, mapping, signing, and CI documentation.

Browse the current official pages before committing to API signatures, supported platforms, protector flags, or license behavior.
