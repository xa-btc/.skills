---
name: github-prep-push-to-private
description: Quickly audit a local project's outgoing Git history and files, tidy its README, and push to a specified private GitHub repository directly owned by the GitHub account specified by the user.
---

# Prepare and push to a private GitHub repository

Use the project, account, and destination supplied by the user. An explicit upload request authorizes the push once the checks pass. A request for prep or a preview ends locally.

## Verify the destination

An explicit GitHub URL or owner/repository pair identifies the account when the user omits a separate account name. Resolve conflicting or missing destination details with the user.

Use account-specific credentials. With the same credential that will authenticate the Git push, query GitHub's authenticated `GET /user` and `GET /repos/{owner}/{repo}`. Require the authenticated login and canonical repository owner login to match the specified account, the owner ID to equal the authenticated user ID, the full repository name to match the request, and visibility to be private. Treat collaborator, admin, and organization permissions as insufficient. Stop if any check fails or cannot be verified. Keep credentials out of output, URLs, and saved configuration.

If the named repository is missing and the request authorizes creation, verify the selected account and complete the local review first. Create the repository under that account with private visibility explicitly set in the creation request. Read it back and verify ownership and private visibility before sending any project content. An existing public or internal repository fails this workflow.

## Quick audit

- Confirm the project and Git roots, intended branch, working changes, and current destination branch tip. Review tracked files, staged changes, and eligible untracked files. Scope the upload to the requested project even inside a larger checkout.
- Exclude backup material at every depth, including `backups/`, dated copies, and backup archives under other names. Check case variants. Preserve local copies, add portable ignore rules where needed, and check the staged tree separately because ignore rules do not cover tracked files.
- Search case-insensitively for the selected account holder’s private names, handles, email addresses and local profile paths in outgoing paths, file contents, and Git metadata, including author and committer names, emails, and commit messages. Inspect the full candidate tree and each newly reachable commit, including deleted files and intermediate revisions. For a new remote branch with empty history, inspect its entire ancestry. Review previously audited, identical blobs once. Inspect included screenshots, metadata, archives, and binaries for embedded personal paths or data, and check for credentials, keys, and project-specific private records. Keep findings free of secret values.
- Sanitize incidental personal references and omit private artifacts. Preserve required attribution. If a finding survives in existing history, explain the issue and get direction before rewriting commits or changing the history to be uploaded. Honor an explicit history-free upload request using a clean snapshot while preserving the original checkout.

## Cross-account and private project checks

For every prep or upload preview, build a temporary search list from the user's current project inventory, including archived and local-only projects, aliases, repository owners and slugs, folder names, domains, manifest keys, and assigned skill IDs. Use authorized read-only sources. If the live inventory is unavailable, use the latest available export and disclose its date and any coverage gaps. Keep the inventory and findings outside the upload.

Search filenames, contents, resource metadata, screenshot pixels and each proposed outgoing revision (including deleted files and commit metadata) for case-insensitive spaced, hyphenated, underscored, and joined variants. Review short aliases and ordinary words in context. Preserve legitimate product branding, dependencies and required notices. Report the candidate tree and reachable history separately, naming unresolved paths or revisions. Rerun after corrections.

Build the search list privately from the accounts, brands, projects, aliases, domains, and skill IDs relevant to the upload. Check the approved project scope, including migrations, seeds, tests, and bundled examples. Keep the list outside the repository. Record a hit as a finding only after verifying that it identifies private material or an unintended cross-account reference.

Record the affected path, commit and reason for each unresolved finding. Stop before pushing if a prohibited reference survives in any outgoing revision or conflicts with required attribution. Follow the existing history and licensing rules before changing either.

## License

Require a substantive project license file at the root of the audited commit and a working relative link to it from the README. Preserve existing terms, exceptions, attribution, and required third-party notices. If the file is missing, add the full text for the project's declared or user-selected license. For a user-owned project intended for open-source distribution with no prior license choice, use AGPL-3.0-or-later and state the or-later choice in the README. If the intended terms are unclear or conflicting, report **FAILURE** with the missing decision and stop before pushing. Verify the committed license content and path even when a local license file exists.

## README and push

Trace the documented build and test commands against the exact outgoing commit tree, including conditional test registration, filters, fixtures, and helper scripts. If the full regression suite or packaging tools are maintainer-only, label those steps accordingly and document the check recipients can run, such as a shipped executable self-test.

When a wrapper claims a suite passed or writes a test receipt, verify that selecting zero tests or encountering a test failure prevents that claim and receipt. For CTest, check for `--no-tests=error` or an equivalent guard and propagation of the exit status. Respect user-owned build rules. Report which checks actually ran and give the exact command for any pending native verification.

Keep the README compact and useful to a first-time user. Give the purpose, actual prerequisites, verified launch or build command, basic usage, and any consequential handling detail. Check links and existing images against the upload tree. Preserve licensing and notices. Keep each Markdown prose paragraph on one source line.

Stage only reviewed changes. Check the final commit tree, outgoing commit range, and author and committer metadata after committing. Resolve any outstanding review finding before issuing a push. Immediately before pushing, confirm the destination checks still hold and the effective Git push URL resolves only to that exact GitHub repository. Use the verified credential, one explicit branch refspec, and a normal fast-forward or new-branch push with tag following disabled. If the remote advanced or the push is rejected, inspect the new state before retrying. An explicit request to create and upload covers both operations.

## Align the project folder for VS Code Source Control

Configure Git in the original project folder that VS Code opens. Verify its top-level Git root and checked-out branch. If the folder belongs to a parent repository, resolve the repository boundary before changing any remotes. A push from a temporary clean snapshot also requires alignment in the original folder. If its branch has incompatible history, preserve the checkout and get direction before replacing history or moving work.

Use a persistent named remote for the verified repository. Reuse a matching remote or add one, preserving unrelated remotes. Inspect every effective fetch and push URL with `git remote get-url --all <remote>` and `git remote get-url --push --all <remote>`. Require a single push destination and configure account-specific authentication that subsequent Git operations from VS Code can use. Make any configuration changes repository-local. Set the checked-out branch to track the destination branch using `git push --set-upstream` during the authorized push, or `git branch --set-upstream-to` after fetching an already-pushed branch. Check push overrides such as `branch.<name>.pushRemote`, `remote.pushDefault`, and configured push refspecs so an ordinary Push or Sync uses the selected repository and branch.

Verify from the original folder with `git status --short --branch`, `git rev-parse --abbrev-ref '@{upstream}'`, and `git push --dry-run --porcelain` without a remote or refspec. Confirm the upstream, effective push URL, and branch mapping all match the requested destination, with no extra refs selected. Read the destination branch back from GitHub and compare its full commit SHA with the audited local SHA. Report the account, private repository, local branch and upstream, verified commit, and relevant exclusions or unresolved findings.

## Report the upload outcome

Start the final response for every private upload request with exactly one bold status.

- **FAILURE** means a required check failed, remains unresolved, or could not be verified. Give the specific reason. When a blocker is known before upload, stop before pushing and explicitly say no push occurred. If a push was attempted and verification fails, report what GitHub confirms, what remains unknown, and whether an empty private repository was created. Never claim that an attempted push had no effect without evidence.
- **PASSED** requires a completed review, direct ownership and private visibility verified on GitHub after the upload, the audited commit verified on the requested remote branch, and the original folder aligned for VS Code. Identify the repository, branch and commit. Say whether this run created and populated the private repository, updated it, or verified the already-uploaded commit was current. A local review or dry run alone cannot earn this status.
