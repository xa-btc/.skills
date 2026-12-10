# Protected build runner

Use `scripts/protected_build.py` when a project needs repeatable evidence that the artifact in its release ZIP is the protected artifact, not merely a successfully compiled DLL. The runner orchestrates project-owned tools; it does not implement an obfuscator, encryption format, signing service, or publisher.

## Security boundary

The runner:

- accepts only JSON command argument arrays and calls them with `shell=False`;
- suppresses child stdout and stderr so a tool cannot accidentally copy a key or private literal into the verification transcript;
- never prints command arguments, environment values, probe values, or the private-probe file path;
- blocks common shells-as-command-strings (including PowerShell parameter-prefix abbreviations such as `-e`/`-enc`/`-com` and `cmd /r`), publishing, upload, remote-mutation, and transfer/escape CLIs such as `curl`, `wget`, `rsync`, `ssh`, and `wsl`;
- requires an explicit `--authorize-signing` flag before configured signing can run;
- requires distinct unprotected, protected, package, and evidence paths;
- rejects unchanged pre-run artifacts, byte-identical protected/unprotected files, unexpected ZIP entries, source, PDBs, maps, key files, private-input copies or filenames, and raw private probes;
- emits hashes, counts, stage outcomes, and the bounded status `protected build verified offline`.

The runner cannot prove that an arbitrary referenced Python, PowerShell, build, protector, or packaging script has no hidden upload behavior. Inspect every referenced script before approving a profile. It also cannot prove real-host behavior, server authorization, a human license conclusion, recovery-store durability, or release publication provenance. Those remain separate gates.

## One reusable step

Keep one non-secret profile in each project at `xapr/protection-profile.json`, ignored by Git unless tracking is explicitly requested and included in private backup/recovery. Call the shared runner from the project's existing release script only when building is authorized; project-specific no-build rules apply to every configured stage:

```powershell
python -B "<protect-proprietary-binaries>\scripts\protected_build.py" `
  --profile ".\xapr\protection-profile.json"
```

Use `--validate-only` while designing the profile. It checks structure, paths, stage coverage, license evidence, signing configuration, and command safety without running commands or loading the private probe file:

```powershell
python -B "<protect-proprietary-binaries>\scripts\protected_build.py" `
  --profile ".\xapr\protection-profile.json" `
  --validate-only
```

Signing is a separate authorized run:

```powershell
python -B "<protect-proprietary-binaries>\scripts\protected_build.py" `
  --profile ".\xapr\protection-profile.json" `
  --authorize-signing
```

The flag authorizes only the configured local signing stage. It does not authorize publishing, uploading, certificate rotation, timestamp-account changes, or release creation. The runner rejects `--authorize-signing` when no signing stages are configured; `--validate-only` never requires the flag.

Every run prints machine-readable `PROTECTED_BUILD_STATUS=` lines and exits 0 only on success; failures report a value-free reason on stderr and exit nonzero.

## Profile setup

Copy `assets/protection-profile.json.template` into the project's `xapr` folder and replace every `replace-with-*` value. The template intentionally fails validation until those markers are gone and `license_review.status` is `passed`. Its default `project_root` is `..` because paths are resolved from the copied profile. Keep all paths relative to `project_root`; absolute, drive-relative (`C:foo`), and rooted (`\foo`) paths are rejected so the profile remains portable and does not disclose machine layout. Keep generated output separate from source configuration and bind the exact private `xapr/` inputs to the recovery record.

The profile contains configuration and environment-variable names only. Never put passwords, keys, tokens, PFX passwords, signing-key paths, raw signatures, or private probe values in it. Commands may refer to these non-secret path tokens:

- `{project_root}`
- `{profile}`
- `{skill_root}`
- `{unprotected}`
- `{protected}`
- `{package}`
- `{evidence}`

Secret-bearing command options such as `--password`, `--token`, `--private-key`, and `--key-file` are rejected. Project tools must read those values from the environment or an authorized vault integration. Downloader and remote-shell CLIs are rejected outright, so a `restore` stage must use its package manager's restore command, not raw `curl`/`wget` downloads. For `sh`/`bash`, a bare `-e` argument is rejected as an inline-command flag; use `set -e` inside the script instead. List variables needed by every run in `environment.required`, stage-specific or signing-only names in `environment.optional`, and the secret-bearing subset in `environment.secret`. A command can list `required_environment` names; the stage fails safely if an authorized run lacks one. The child receives only a small operating-system baseline plus the profile's required/optional allowlist—not the runner's entire environment. The private-probe path variable must not appear in `required`, `optional`, or `secret`; validation rejects such profiles fail-closed because the runner reads that variable directly and no child command may ever receive the probe path. Child output is discarded even on failure. Debug a failed child command separately in an appropriately restricted environment, not by weakening the release runner.

## Fixed stages

The runner uses this order:

```text
restore -> compile -> pre_test -> protect -> archive_maps
        -> encrypt -> post_test -> sign -> package
        -> built-in artifact/package/probe audit
        -> authorized_decrypt -> tamper_reject
        -> signature_verify -> release_verify
```

The required base stages are `restore`, `compile`, `pre_test`, `protect`, `post_test`, `package`, and `release_verify`. Each command needs:

```json
{
  "argv": ["tool", "literal-argument", "{protected}"],
  "cwd": ".",
  "timeout_seconds": 900,
  "required_environment": ["PROTECTION_KEY_FILE"]
}
```

No command string is accepted. `cwd` must stay inside the project. Timeouts apply even when omitted: `timeout_seconds` accepts 1–86400 and defaults to 900.

### Build-script impact

An existing Python build script does not need rewriting if it already exposes deterministic subcommands for the stages above, writes separate unprotected/protected outputs, packages only the supplied protected input, returns nonzero on failure, and never publishes as a side effect. Point each profile stage at the relevant subcommand.

Update a project build script when one command currently compiles, protects, signs, packages, and publishes as an inseparable action; when it overwrites the unprotected build; when it silently falls back to an unprotected DLL; when its tests only target `bin/Release`; or when packaging discovers files by a broad glob. When using this runner, make its verification the final local build gate, while publication remains a later separately authorized action. When numbered build scripts already retain exact artifact receipts, reuse the accepted artifact for later stages.

Before:

```python
build_release()  # compile, maybe protect, zip whatever is in bin/, then upload
```

After:

```python
restore()
compile_unprotected(output_path)
test_unprotected(output_path)
protect(unprotected_path, protected_path)
test_protected(protected_path)
package_exact(protected_path, package_path)
# Upload is intentionally a different operator-authorized command.
```

The project functions can stay in one script. The important change is separable argument-array entry points, explicit paths, nonzero failures, and no publish side effect.

## Protection-model contracts

Choose exactly one `protection_model`.

| Model | Required private probes | Extra required stages | Permitted claim |
| --- | --- | --- | --- |
| `server_rva` | `raw_pattern` | none | Server resolves authorized RVAs; raw patterns were not found in the client. This is not encryption. |
| `offline_aead` | `plaintext`, `key_material` | `encrypt`, `authorized_decrypt`, `tamper_reject` | Project-specific tests verified authorized decryption and authenticated corruption rejection offline. |
| `client_obfuscation` | `literal` | none | Obfuscation/deterrence only; a capable local attacker can still recover runtime plaintext and logic. |

### `server_rva`

Use this for a client that receives an address/RVA or similarly reduced result from an authorized server instead of shipping raw signature/AoB strings. The probe file must contain every raw pattern form that previously shipped, including spacing/case variants that would exist as bytes. The runner verifies those patterns are absent from the protected artifact, every decompressed ZIP member, and the raw package bytes.

This offline result does not verify server authentication, authorization, replay resistance, version binding, TLS behavior, rate limits, cache expiry, or fail-closed behavior when the service is unavailable. Test those contracts separately. Do not describe the RVA as encrypted signature data.

### `offline_aead`

Use this only when actual authenticated encryption protects a payload. `authorized_decrypt` must return zero only after decrypting with the authorized key path and comparing the exact expected plaintext. `tamper_reject` must return zero only after corrupting authenticated ciphertext/tag/AAD and observing the expected authentication failure. A crash, parse error, missing file, or arbitrary nonzero decrypt-tool exit is not sufficient.

Review those commands' implementations before accepting the model. The runner cannot distinguish a real cryptographic check from a command that always exits zero. Its bundled fixture tests exercise orchestration and rejection rules; they do not implement or prove AEAD. Add wrong-key and rotation-compatibility cases to the project's cryptographic checks when applicable.

The private probe file must contain representative plaintext and the actual key bytes as `key_material`. The runner verifies neither appears in the protected artifact or the package (decompressed members and raw archive bytes). This does not prove the key is unrecoverable at runtime; it proves only that the supplied byte sequences were absent from the audited files.

### `client_obfuscation`

Use this for name scrambling, control-flow changes, XOR, Base64, packing, or embedding when the verified claim is client-side deterrence. Fresh random alphabets and seeds remain obfuscation. If a layer actually uses AEAD, record that primitive and payload accurately, along with the recoverable client key boundary; use `offline_aead` only when its required cryptographic stages and probes pass. Neither model establishes durable confidentiality against an attacker controlling the runtime.

## Private probe file

Create the probe JSON outside the project, source tree, build folders, and release tree. Set only its path through the profile's named environment variable; the runner reads that variable directly and never adds it to the child environment allowlist. Never commit it, print it, pass it in argv, attach it as evidence, or copy it into a ZIP.

Schema:

```json
{
  "schema_version": 1,
  "probes": [
    {
      "class": "plaintext",
      "encoding": "utf8",
      "value": "<private literal stored only in the real external file>"
    },
    {
      "class": "key_material",
      "encoding": "hex",
      "value": "<hex bytes stored only in the real external file>"
    }
  ]
}
```

Supported encodings are `utf8` and `hex`. `key_material` probes must be 16–4096 bytes; other probes 4–4096 bytes. Duplicate probe byte values are rejected. Include multiple entries when casing, formatting, encodings, old keys, fallback literals, or prior profiles could still ship.

## Map archival

Set `map_archive.required` to `true` when the protector creates a renaming map, seed, symbol mapping, or other recovery material. The `archive_maps` command must move or copy it into restricted archival storage and create a new local receipt from `assets/map-archive-receipt.json.template`.

The runner requires the receipt to change during the run and validates its profile ID, map count, SHA-256 list, timestamp, and non-secret archive reference; any field beyond the template's six is rejected fail-closed. The receipt must not contain map filenames, symbols, renamed members, storage credentials, or secret values. The actual maps remain outside build and release folders. If the tool produces no recovery map and this has been consciously accepted, set `required` to `false` and omit both the receipt and `archive_maps` stage.

## Signing

When `signing.required` is `true`, both `sign` and `signature_verify` commands are mandatory and the run refuses to start without `--authorize-signing`. Signing occurs after all byte-mutating protection/encryption stages and before packaging. `signature_verify` occurs after packaging so it can validate the exact packaged bytes or installed form.

If signing commands are configured but signing is optional, an unsigned run skips both stages unless explicitly authorized. The evidence records those stages as `skipped_not_authorized`; it never silently describes the artifact as signed.

## Package policy

`package.allowed_entries` is an exact allowlist, not a prefix or glob. Directory entries are ignored, but every file must appear exactly once in the allowlist. Encrypted ZIP members, symbolic links, and duplicate or case-colliding entry names are rejected. `protected_entry` must be in the allowlist and its decompressed SHA-256 must exactly match the protected artifact.

At least one `required_notice_entries` item is required. Use the actual project/dependency license or notice file required by the completed license review. The runner also rejects default source, symbol, map, project, private-key, and protector-profile extensions even if accidentally allowlisted. Add project-specific names to `forbidden_globs`. Probes are scanned in every decompressed member and in the raw package file bytes, so they cannot hide in ZIP comments, per-member extra fields, or prepended/appended data.

List protector configs, response files, manifest inputs, plaintext inputs, and other private build inputs in `private_inputs`. They must exist before the run. The runner rejects ZIP members byte-identical to those files, the profile, the license-review evidence, or the private probe file, and any member whose filename matches a private input's filename.

## Evidence and claims

On success the evidence JSON includes only profile/runner/artifact hashes, stage names and exit codes, timings, counts, boolean audit results, and the chosen model's bounded claim. A failed run still writes evidence recording the stages reached and a value-free failure reason. Success evidence always states:

```text
status = protected build verified offline
runtime_acceptance = pending
release_artifact_confirmed = false
```

Use the broader skill's status vocabulary carefully:

- `design only`: the profile validates, but no protected build ran;
- `source integrated`: protection ran, but final offline checks did not all pass;
- `protected build verified offline`: every configured command and built-in audit passed;
- `runtime acceptance pending`: offline checks passed but the actual host/runtime gate has not;
- `release artifact confirmed`: use only after separately authorized runtime acceptance and confirmation that the exact audited hash is the delivered artifact.

A compile result, protector exit code, strings scan, unit-test pass, or ZIP hash by itself is not encryption verification.
