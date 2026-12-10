# Acquire a supplied artifact

For a pasted local directory or file, verify its identity and initialize a case directly. Do not copy a large source tree merely to hash it. For a supplied URL, use an appropriate available connector or the bounded HTTPS helper below. GitHub repository pages should be resolved to the requested commit/ref and an official source archive or release asset; a downloaded HTML landing page is not the repository contents. Preserve commit/ref/version identity in the case evidence. An unauthenticated downloader cannot access every private repository; use an existing authorized connector or provided local checkout rather than requesting credentials in a command line.

```powershell
python -B "<skill-root>\scripts\acquire.py" --url "https://example.org/artifact.zip" --name "requested-artifact" --extract-zip
python -B "<skill-root>\scripts\xa_re.py" init --source "<returned-source-directory>" --goal "<actual-question>" --name "Artifact review"
python -B "<skill-root>\scripts\xa_re.py" add-evidence --case "<case>" --file "<returned-acquisition-receipt>" --kind "acquisition" --label "Artifact origin and extraction receipt" --scope "Supplied HTTPS artifact"
```

The helper creates a unique intake under the review root, retains the acquired bytes, records requested/final URLs and SHA-256, and optionally extracts ZIP members with traversal, link, collision, entry-count and expanded-size checks. Limits default to 256 MiB downloaded, 1 GiB expanded and 20,000 archive entries; raise them explicitly only when the input warrants it. Use `--expected-sha256` when an independently obtained expected digest exists. No expected digest means a captured identity, not authenticated provenance. It does not verify publisher signatures or create a reproducible source build.

Failed intakes retain partial files and a failed receipt; do not treat them as complete or merge them with a previous successful capture. The helper accepts HTTPS and refuses embedded URL credentials or downgrade redirects. Receipts may contain sensitive supplied query parameters and belong only in the private case. It does not execute downloaded content, recurse into nested archives, unpack every format, unlock encrypted ZIPs or restore package dependencies. Route other containers to a compatible reviewed tool and capture the same extraction/coverage evidence. For live SQLite input use the SQLite backup API through a read-only connection, not a raw database/WAL file copy.

Keep downloaded source and compiled artifacts separate from analyst-authored examples. Respect existing repository licenses and retain relevant notices if reusing source in a reconstruction. Never let archive paths determine arbitrary output paths, execute repository scripts during intake, or put acquired target artifacts into the skill package.
