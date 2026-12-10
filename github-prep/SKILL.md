---
name: github-prep
description: Prepare a local project directory for public GitHub sharing with a project-specific .gitignore, privacy review, license file, and compact illustrated README. Use when the user supplies a project for local publication prep.
---

# GitHub prep

Work locally on each supplied directory. Never upload files, push, publish a release, or create a remote repository as part of this workflow.

## Define the public file set

For every prep or upload preview, build a temporary search list from the user's current project inventory, including archived and local-only projects, aliases, repository owners and slugs, folder names, domains, manifest keys, and assigned skill IDs. Use authorized read-only sources. If the live inventory is unavailable, use the latest available export and disclose its date and any coverage gaps. Supplement it with known private names and the cross-account checks in the local github-prep-push-to-private skill. Keep the inventory and findings outside the upload.

Search filenames, contents, resource metadata, screenshot pixels and each proposed outgoing revision (including deleted files and commit metadata) for case-insensitive spaced, hyphenated, underscored, and joined variants. Review short aliases and ordinary words in context. Preserve legitimate product branding, dependencies and required notices. Report the candidate tree and reachable history separately, naming unresolved paths or revisions. Rerun after corrections.

- Identify the project root, Git root, build inputs, normal entry point, and existing changes. Scope inspection to the supplied project even when a parent workspace owns the repository.
- Check for an existing project-local `.gitignore` and inspect its rules before editing. From the project root, enumerate actual exclusions with `git ls-files --others --ignored --exclude-standard -- .` and trace representative paths with `git check-ignore -v -- <path>`. Distinguish portable project rules from parent and machine-local exclusions. Report excluded categories without revealing private values. Check whether ignored implementation files, build scripts, or configuration templates are needed to build, install, run, or modify the shared program.
- Prepare a project-local `.gitignore`. For directories mixing public source and private material, prefer an allowlist of reviewed files. Include required source, manifests, assets, license and notices, build inputs, and README images. Exclude private configuration, credentials, logs, profiles, evidence, archives, shortcuts, backups, machine-specific files, and generated output as applicable.
- Enumerate tracked files and eligible untracked files separately. Check project history reachable from local refs for sensitive paths, deleted content, and personal commit metadata when history would be shared. Ignore rules cannot protect tracked files or history. Describe findings without quoting private values. Preserve local work and obtain direction before removing tracked data or rewriting history.
- Inspect the candidate filenames, text, binaries, image metadata, and visible screenshot content for personal names, email addresses, account IDs, absolute user paths, hostnames, private endpoints, tokens, webhooks, and real sample data. Replace incidental personal examples with fictional values, or exclude private files. Preserve required attribution and flag any conflict with the user's privacy requirement.

## License

For user-owned projects intended for open-source distribution with no existing license choice, use **AGPL-3.0-or-later** when the owner has selected that license. Include the full GNU AGPL v3 text and explicitly state the or-later choice in the README and applicable package metadata. Ignoring secrets, local profiles, backups, or generated outputs is compatible with this choice. Base licensing on the intended distribution model and existing grants.

For an AGPL binary release, verify that recipients can obtain the corresponding source for that version, including necessary build and installation scripts. Use sanitized configuration templates where needed and flag missing required material. For intentionally closed-source releases, preserve proprietary terms and review third-party obligations separately. If the distribution model is unclear, ask whether the implementation is intended to be shared before assigning terms.

Ensure the public file set includes a substantive project license at the root and any required third-party notices. Preserve existing terms and attribution. When the root file is missing, use the project's explicitly declared license or the user's chosen terms, including the correct version and exceptions. Use a verified public attribution where required. If terms or required attribution are unknown or conflicting, complete the independent prep and ask the user for the specific missing decision. Do not invent a copyright holder, silently choose a license, or count a placeholder as completion. Verify the license is Git-visible and link it from the README.

## README and examples

Compact the README around the project's purpose, requirements, verified build or launch command, basic usage, and consequential operating details. Preserve meaningful Markdown boundaries and put each prose paragraph on one physical line.

- For a graphical app, capture the actual interface using a clean profile or a built-in sample mode. Use fictional data and inspect the final pixels. Embed the most informative screenshot using a relative link.
- For a terminal, CMD, or CLI app, create the example image by rendering mock terminal text inside a clean monospace text box. Use a supported command and representative output grounded in the program's behavior. Use fictional paths and values, label the image as an example, and embed it in the README. Keep personal shell prompts, hostnames, and real console history out of the image. A build launcher alone does not make a graphical app a terminal app.

## Verify the handoff

Trace the documented build and test commands against the exact public file set, including conditional test registration, filters, fixtures, and helper scripts. If the full regression suite or packaging tools are maintainer-only, label those steps accordingly and document the check recipients can run, such as a shipped executable self-test.

When a wrapper claims a suite passed or writes a test receipt, verify that selecting zero tests or encountering a test failure prevents that claim and receipt. For CTest, check for `--no-tests=error` or an equivalent guard and propagation of the exit status. Respect user-owned build rules. Report which checks actually ran and give the exact command for any pending native verification.

Review the exact public file list again, resolve README links and images, and confirm the list includes the license and required notices. Where feasible and permitted, validate the documented build or launch from a clean local copy containing only those files. Respect project-specific build restrictions. Report what passed and any remaining privacy, licensing, or verification issue. If private material remains in the working directory, explain that a whole-folder archive bypasses Git's exclusions.
