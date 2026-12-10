---
name: github-release-asset-download-count
description: Use when asked for a GitHub repository's release download total or per-release asset counts; distinguishes uploaded assets from automatic source archives.
metadata:
  argument-hint: "<owner/repository>"
  user-invocable: "false"
allowed-tools: Bash
---

# GitHub release uploaded-asset download count

## When to use

Use for point-in-time GitHub release-download lookups such as “overall downloads across releases.” Do not use it to claim counts for automatic source ZIP/tar.gz archives: GitHub does not publicly expose them through the Releases API.

## Inputs / context to gather

1. Obtain the exact repository slug from `$ARGUMENTS`.
2. Query `https://api.github.com/repos/$ARGUMENTS/releases` with pagination if the response indicates more pages.

## Procedure

1. In PowerShell, wrap each API page as `@($batch)` and iterate each release explicitly.
2. Sum every uploaded asset's `download_count`; separately count releases and uploaded assets.
3. State the observed time and report the number as the GitHub-reportable uploaded-asset total.
4. State that automatic source-archive downloads are unavailable publicly.

## Efficiency plan

- Inspect releases and assets in one paginated pass; do not make separate per-release calls unless the API response is incomplete.
- Stop once all API pages have been enumerated and totals are internally consistent.

## Pitfalls and fixes

- Array-valued fields or null totals: the API page was treated as one object. Fix by using `@($batch)` and explicit release iteration.
- A total of zero assets: report zero uploaded-asset downloads, not zero downloads of every possible release artifact.

## Verification checklist

- Every response page was enumerated.
- Release count, uploaded-asset count, and summed `download_count` are recorded.
- The result explicitly distinguishes uploaded assets from source archives.
