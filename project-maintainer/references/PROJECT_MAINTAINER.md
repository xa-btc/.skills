# Project maintainer

**Project development standard and local CLI** · Revision 1.4 · 2026-12-25 · `$project-maintainer`

## Start here

The following commissioning example describes initial setup. For ongoing work, select only the requested operation. See [release operations](release-operations.md) for the current Prep, review, publishing and version rules.

> Read PROJECT_MAINTAINER.md in full. Build a reusable project template and a local skill named `project-maintainer` that I can invoke as `$project-maintainer`. Reuse my existing Python build, prep and push scripts where compatible. Implement and test the workflow in a disposable sample project first. Demonstrate a stable release, a concurrent beta, a hotfix, recovery from the source snapshot and a legacy cleanup dry run. Show me the resulting paths, commands, test results and outstanding decisions. Leave real repositories, release channels, scheduled tasks and remote services unchanged during setup.

### What the CLI should deliver

| Deliverable | Required result |
|---|---|
| Reusable template | A base directory with optional language and framework profiles. Render project names, paths and versions from configuration. |
| Local skill | Discover the CLI’s supported skill location. Create `project-maintainer/SKILL.md` with the name, description, triggers and operating steps. Put detailed procedures in `references/`, reusable templates in `assets/` and tested helpers in `scripts/`. |
| Project configuration | Use a small tracked `config/maintenance.json` or equivalent native settings file. Record the project ID, profile, version source, channel rules, build commands, protected paths and archive policy. Keep machine-specific paths and credentials outside tracked files. |
| Maintenance tools | Provide audit, plan, migrate, clean, verify, release preparation, hotfix and recovery operations. Use ordinary scripts for repeatable work. No continuously running model or service is required. |
| Evidence | Supply human-readable and JSON reports, a sample migration plan, test fixtures, a restore test and a short operator guide. Clearly identify anything untested. |

**Operating principle** — Archive each release when it ships. The only item that changes when the next stable ships is the reference to the current stable version. A developer can open any previous release without interrupting current work.

## 1. Workspace layout

Keep private working files in the project's ignored `Development/` folder for every application, plugin, library, website and other project. Build and Prep share one replaceable `Prep/`. A confirmed Push archives reviewed source only, with shared compressed objects and separate records per channel. Highlight the latest five verified pushes per channel and retain older and pending records for manual review. Never prune automatically. Keep checkpoints separate from source history. Exclude the entire root `Development/` from source scans, packages, backups and staging.

```text
<workspace>/Projects/
├── Applications/
│   └── MyProject/
│       └── Development/
├── Plugins/
├── Websites/
├── Libraries/
├── Bots/
└── Experimental/
```

Use a stable project ID. Reserve the root Development folder only after checking for existing source, links, tracked entries and custom ignore rules. Keep docs/development as ordinary documentation. Never move another project's files or create workspace-wide storage roots by default.

## 2. Individual project structure

Treat this as a placement guide. Generate only the relevant parts of the template. Preserve paths required by a framework, existing installation, package manager or plugin loader. Record exceptions in `docs/development/PROJECT_STRUCTURE.md`.

```text
MyProject/
├── .github/
│   ├── workflows/
│   │   ├── build.yml
│   │   ├── test.yml
│   │   └── release.yml
│   ├── ISSUE_TEMPLATE/
│   └── PULL_REQUEST_TEMPLATE.md
├── .vscode/
│   ├── settings.json
│   ├── tasks.json
│   └── launch.json
├── src/
│   ├── core/
│   ├── modules/
│   ├── services/
│   ├── models/
│   ├── interfaces/
│   ├── utilities/
│   ├── config/
│   └── ui/
├── assets/
│   ├── icons/
│   ├── images/
│   ├── fonts/
│   ├── branding/
│   └── resources/
├── docs/
│   ├── architecture/
│   ├── development/
│   │   ├── BUILD.md
│   │   ├── TESTING.md
│   │   ├── RELEASE.md
│   │   ├── DEPENDENCIES.md
│   │   ├── CODING_STANDARDS.md
│   │   ├── KNOWN_ISSUES.md
│   │   ├── TECHNICAL_DEBT.md
│   │   ├── BACKUP_RECOVERY.md
│   │   └── PROJECT_STRUCTURE.md
│   ├── installation/
│   ├── configuration/
│   ├── api/
│   ├── guides/
│   ├── troubleshooting/
│   ├── decisions/
│   └── releases/
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── e2e/
│   ├── performance/
│   └── fixtures/
├── scripts/
│   ├── setup.py
│   ├── clean.py
│   ├── build.py
│   ├── prep.py
│   ├── test.py
│   ├── version.py
│   ├── package.py
│   ├── validate.py
│   ├── release.py
│   ├── push.py
│   ├── backup.py
│   ├── restore.py
│   └── rollback.py
├── config/
│   ├── default.json
│   ├── development.json
│   ├── production.json
│   ├── example.json
│   └── maintenance.json
├── packaging/
│   ├── installer/
│   ├── manifests/
│   ├── templates/
│   └── portable/
├── Development/             # private, created on demand
│   ├── Prep/
│   ├── Releases/
│   ├── Backups/
│   ├── Worktrees/
│   ├── Sandbox/
│   └── Archives/
├── tools/
├── examples/
├── logs/
├── temp/
├── .editorconfig
├── .gitattributes
├── .gitignore
├── .env.example
├── AGENTS.md
├── README.md
├── CHANGELOG.md
├── ROADMAP.md
├── CONTRIBUTING.md
├── SECURITY.md
├── SUPPORT.md
├── LICENSE
└── VERSION
```

### Placement rules for every new file

| Location | Place here | Track in Git |
|---|---|---|
| Root | Project entry documents, native manifests, lockfiles, solution files and required tooling configuration | Yes |
| `src/` | Product code, including code that reads settings | Yes |
| `config/` | Safe defaults, schemas and examples | Yes |
| `assets/`, `examples/` | Original resources and usable examples | Yes |
| `scripts/`, `tools/` | Workflow automation and project-specific utilities | Source only |
| `packaging/` | Installer definitions and manifest templates | Yes |
| `tests/` | Automated tests, fixtures and regression cases | Yes |
| `docs/` | Maintained guides, decisions, architecture and release procedures | Yes |
| `.github/`, `.vscode/` | Optional workflows and portable team settings | Selectively |
| Development/Prep/ | Current build or package and its private review | No |
| Development/Releases/ | Shared source objects, release metadata and push history | No |
| Development/Backups/ | Private checkpoints including uncommitted work and protection inputs | No |
| Development/Sandbox/ | Disposable tests, isolated candidates and restoration drills | No |
| Development/Worktrees/ | Separate hotfix checkouts with their own work in progress | No |
| Development/Archives/ | Retired installations and legacy material retained by agreement | No |
| Native build, dist, logs and temp paths | Generated output where required by existing tools | No |

**Before creating a file**, identify its purpose, owner and lifetime. Use the existing canonical directory. If none fits, document the new location and update the template rules. Avoid root-level experiments, duplicate READMEs, old code beside live code and filenames such as `main_old.py`, `Project - Copy (4)` or `final_fixed.zip`.

## 3. Release lifecycle

After verifying regular stable, default to development automatically. Keep the cycle stem and both counters across isolated hotfixes. Offer a separately confirmed package update from the verified commit. Recommend a patch for routine compatible changes or increment the final revision of a numeric loader. Require an explicit choice for minor or major changes. Follow [numbered previews](release-operations.md#numbered-previews) for the standard development and prerelease sequence. The table below illustrates an optional extended testing cycle. Choose the next target according to the change. A new version starts a new sequence of builds. No permanent fork, background agent or branch per build is required.

| Phase | Example | Who uses it | Exit condition |
|---|---|---|---|
| Stable baseline | `1.0.1` | Production users | Source archived and package verified, stable channel verified |
| Development | `1.1.0-dev.1`, `1.1.0-dev.2` | Developer | Core feature works and basic checks pass |
| Alpha | `1.1.0-alpha.1` | Developer and internal testers | Hands-on workflows, failure cases and upgrades tested |
| Beta | `1.1.0-beta.1` | Users with testing access | Reports triaged, blocking defects fixed and fixes retested |
| Release candidate | `1.1.0-rc.1` | Final validation group | Feature freeze, clean install, upgrade, rollback and packaging checks pass |
| Stable | `1.1.0` | Production users | Approved publication, archive verified and stable pointer updated |

Test during development as well. Alpha begins focused product testing. A beta report can lead to another beta. A failed candidate gets a new candidate number after fixes. Return to beta when a change needs broader feedback. Never promote on a timer.

Use separate access-controlled feeds for restricted builds. A hidden filename or channel label alone does not restrict access. Keep production clients on stable by default. Test upgrades with separate settings and data where migrations could affect production.

### Version rules by project

| Existing scheme | Current stable | Next feature preview | Urgent stable fix | Next feature stable |
|---|---|---|---|---|
| Three-part SemVer | `1.0.1` | `1.1.0-dev.1` | `1.0.2` | `1.1.0` |
| Four numeric fields, if supported | `0.0.0.75` | `0.0.1.0` plus channel `dev` and iteration `1` | `0.0.0.76` | `0.0.1.0` |

- For SemVer, reserve the patch field for compatible fixes to the stable line. Increment the minor field for compatible features and the major field for breaking changes after 1.0. Define the project's pre-1.0 policy explicitly.
- If development already targets `1.0.2` and an urgent fix ships as `1.0.2`, retarget unfinished work to `1.0.3-dev.1` or the appropriate minor version. Preserve all previously issued identifiers.
- Four-part numeric versions are project-specific. Retain the existing contract unless a migration is explicitly chosen. Record the application version, numeric loader version, channel, iteration and unique build ID separately where supported.
- If the updater compares only four numbers, the preview and final cannot rely on an equal numeric version to trigger an upgrade. For example, use `0.0.1.1` for dev, `0.0.1.2` for alpha, `0.0.1.3` for beta, `0.0.1.4` for RC and `0.0.1.5` for stable. Additional builds consume the next revision. Keep `0.0.0.76` available for the older line.
- Use an explicit phase order of dev → alpha → beta → RC → stable. Standard SemVer sorts `dev` after `beta` for the same base. Keep dev in a separate feed or use ordered identifiers such as `1.1.0-0.dev.1`, `1.1.0-1.alpha.1`, `1.1.0-2.beta.1` and `1.1.0-3.rc.1` when a single SemVer feed must sort all phases.
- Detect the actual updater and test its comparisons, including iteration 9 to 10 and switching channels. Never use decimal arithmetic for version strings. Do not silently renumber historical releases.
- Use one authoritative version source, such as the native project manifest or `VERSION`. Generate dependent fields and reject mismatches. Keep issued build IDs unique even across retries.

## 4. Minimal Git workflow and hotfixes

Follow the established topology. A project may use a single working branch with immutable stable tags such as `v1.0.1`, separate development and stable branches, or verified snapshots without Git. Keep testing and stable audiences distinct. Preserve existing branch protections and deployment triggers. If pushing to main already deploys, use a separate development branch until that behavior is deliberately changed.

### Worked example with an active beta

1. Publish `1.0.1` from a clean commit. Record its full commit ID, tag and archive location.
2. Continue working toward `1.1.0-beta.2`. Leave current edits and the beta pointer in place.
3. A production defect arrives. Verify the source tag against the archived commit. Open a separate worktree from the production tag.

```powershell
git worktree add -b hotfix/1.0.2 Development/Worktrees/hotfix-1.0.2 v1.0.1
```

4. In that worktree, reproduce the failure, add a regression test and commit the fix separately from release version edits. Build and test `1.0.2`. Confirm no unfinished beta features entered the package.
5. Archive and publish `1.0.2` through the normal stable procedure. Keep `1.0.1` intact. The beta pointer remains on `1.1.0-beta.2`.
6. Apply the fix and test commit to the development branch when its working tree is ready. Resolve conflicts deliberately. Preserve the development version and working notes outside the release changelog. Ship `1.1.0-beta.3` after retesting.
7. Retire the temporary worktree only after confirming all work is saved and integrated. If Git history is unavailable, restore the verified source snapshot into a fresh directory and record its provenance.

For a patch to an older supported line after a newer stable has shipped, update a dedicated pointer such as `stable-1.0.json`. Keep the global stable pointer on the newest supported release. Never push an older line to everyone by accident.

## 5. Release storage and source recovery

Use one replaceable Prep. Validate in an isolated temporary directory, then replace only recognized, unchanged output. Preserve the previous Prep on failure. Keep operator review files private. Leave custom files in place and stop if the directory is unfamiliar. Build and Prep alone create no history entries.

On confirmed Push, recheck the selection and save the exact reviewed code and required source assets before sending. Reuse compressed objects by SHA-256 across versions and channels. Keep a small inventory per build. Mark the record verified only after remote verification. Pending records survive interruptions. Reconcile them against the destination before retrying. Never count them among the five most recent verified pushes in each channel.

```text
Development/Releases/
├── objects/
├── pushed/
│   ├── development/
│   ├── prerelease/
│   └── stable/
├── manifests/
└── stable/v1.0.2/           # optional explicit local seal
```

A separate local release command may seal source and metadata for recovery without claiming publication. Keep installers, executables and ZIP downloads in Prep until replaced. Preserve existing complete archives. Keep historical downloads with the approved distribution provider or separately agreed recovery media. Never remove objects by hand while any record can reference them. Restore into a fresh Sandbox folder and verify source hashes before use.

### What belongs in the snapshot

- Capture the exact clean source used to build, including project files, assets, tests, scripts, packaging definitions, lockfiles, configuration examples, license, changelog and tracked documentation. Include required submodule content and actual Git LFS files. Check for ignored local inputs and export exclusions that would break a clean build.
- Include tracked documentation once in the source inventory. Keep release notes and package hashes with the build record. Avoid separate copies of the entire docs tree, previous ZIPs, backups, Git history, caches, logs and intermediate builds.
- Record toolchain versions, build flags, resolved dependency references and required external resources. Preserve licensed private dependencies separately where needed. Keep secrets, real user data and private keys out of the snapshot. Document how an authorized operator restores required credentials.
- Build from the extracted snapshot or verify the build inputs against its inventory. A successful clean rebuild demonstrates recoverability. Claim byte-for-byte reproducibility only if separately verified.
- For existing releases without a trustworthy source match, preserve the original package and mark its source as unverified. Never substitute today's working tree.

### Example private build record

```json
{
  "project": "MyProject",
  "version": "1.0.2",
  "channel": "stable",
  "buildNumber": 145,
  "buildDate": "2026-12-24T18:30:00Z",
  "gitCommit": "0123456789abcdef0123456789abcdef01234567",
  "gitTag": "v1.0.2",
  "gitBranch": "hotfix/1.0.2",
  "platform": "windows",
  "architecture": "x64",
  "configuration": "Release",
  "sourceObjects": true,
  "previousStable": "1.0.1",
  "testsPassed": true
}
```

Replace all sample values with measured data. Record the actual toolchain, test results and artifact hashes. A skipped test must never appear as a pass.

### Publication sequence

1. **Prepare** — Resolve project, target, channel and destination. Check for an existing version, tag or concurrent job. Inspect the working tree. Exclude unrelated edits without discarding them. Finalize version files and release notes in the selected commit.
2. **Build** — Create a unique staging directory. Capture the source snapshot and build in isolation. Run tests, package and sign where configured. If stable metadata requires rebuilding an RC, retest the actual final package.
3. **Validate** — Check version consistency, package contents, install, upgrade and startup. Test recovery in a temporary directory. Generate checksums after signing. Each checksum file excludes itself. Keep private filenames out of public checksums.
4. **Seal** — Create the version directory without replacing an existing one. Verify copied bytes. Record the exact Git tag and commit. A failed retry may reuse an identical verified bundle. Different bytes require a new identifier once published.
5. **Publish** — Only on an explicit publish request, verify the uploader, destination, audience, remote state, staged diff, selected downloads and checksums. Require two typed confirmations and a cancelable countdown, then recheck before sending only the approved files. Verify the remote files. Update the selected channel pointer last, using an atomic replacement or conditional write against the previous value. Verify the updater sees the intended version.
6. **Recover** — On failure, retain diagnostics and the previous working pointer. Record partial uploads and resume safely. If rollback is needed, verify data compatibility and client downgrade behavior first. A forward fix may be necessary. Never delete a published version to hide a failure.

An installed application can replace its program files during an upgrade. Test preservation of settings, databases and user files separately. Moving a release pointer does not restore migrated data.

### Separate downloads and website publication

Track which party publishes source, release assets, website files and optional downloads. Each can have different rights, destinations and approval. Verify the actual contents of packaged documentation, screenshots and translated pages against the current version. Check that separately supplied content stays outside the base release and the public source tree. For a manual transfer, use the [download handoff](release-operations.md#manual-downloads) to show the exact files and what remains local. Report each publication result separately.

## 6. Build scripts and automation

**Keep Python as the primary implementation.** Inventory the existing build, prep and push scripts before changing them. Record arguments, working-directory assumptions, environment variables by name, paths, external destinations and side effects. Check whether a push command updates Git, uploads artifacts, changes a feed or does all three. Preserve working command names through thin wrappers where necessary.

| Operation | Responsibility |
|---|---|
| `setup` | Detect supported runtimes and install declared dependencies in an isolated environment |
| `clean` | Preview and remove only verified, disposable outputs in scope |
| `version` | Validate or explicitly update the authoritative version and generated fields |
| `prep` | Select exact source, stage files and prepare release notes |
| `build`, `test` | Compile and run the appropriate checks |
| `package`, `validate` | Produce distribution files and verify contents, hashes and recovery |
| `release` | Coordinate preparation and archive creation with publication disabled by default |
| `push` | Publish an explicitly selected verified bundle to one authorized destination |
| `handoff` | Review exact local downloads and their server directory for manual transfer |
| `backup`, `restore` | Capture and verify recovery copies, restoring into an empty location first |
| `rollback` | Check compatibility and prepare recovery to a known working release |

Proposed interface for the template, subject to existing CLI conventions. These commands are examples until implemented and tested.

```powershell
py scripts/build.py --channel dev --version 1.1.0-dev.1
py scripts/test.py
py scripts/prep.py --channel beta --version 1.1.0-beta.2 --dry-run
py scripts/release.py --channel stable --version 1.0.2 --dry-run
py scripts/push.py --channel stable --version 1.0.2 --dry-run
py scripts/backup.py --type milestone
py scripts/restore.py --version 1.0.2 --destination "$PWD\Development\Sandbox\RestoreTest"
```

### Windows follow-up

PowerShell scripts previously failed on the development PC. Capture the exact error, shell edition, execution policy scopes, interpreter path, working directory and quoting behavior before proposing a change. Test from CMD and PowerShell in a path containing spaces. Keep direct Python commands usable. Optional `.ps1` or `.cmd` launchers should forward arguments and exit codes to Python. Avoid duplicate release logic or changing machine-wide policy.

## 7. Backups and recovery

**Planned infrastructure** — Multiple drives and GitHub repositories are future work. Report each destination as unconfigured, configured, verified or failed. Never count an untested destination as a working backup.

```text
MyProject/Development/
└── Backups/
    ├── Hourly/
    ├── Daily/
    │   └── 2026-12-24_180000/
    ├── Weekly/
    ├── Monthly/
    ├── PreMigration/
    ├── PreRefactor/
    ├── PreRelease/
    └── Milestones/
        └── v1.0.1/
```

Use a 3-2-1 target with three copies, two storage media and one off-site copy. Plan for a separate physical drive, a private Git remote for committed history and encrypted off-site recovery for archives and irreplaceable data. A second directory on the same disk shares the same failure risk.

| Category | Suggested retention |
|---|---|
| Hourly working changes | 48 hours |
| Daily, weekly, monthly | 30 days, 12 weeks, 12 months respectively |
| Migration and refactor checkpoints | Until verified recovery and acceptance of the change |
| Major milestones and stable releases | Indefinite |
| Beta and RC | 90 days after supersession, longer for supported versions |
| Dev and alpha | 7–14 days after supersession |

Prefer incremental or deduplicated backups. Include uncommitted and relevant untracked files, local databases, configuration and unique assets. Protect secrets separately. Preserve the sealed release archive in the independent backup plan. Avoid nesting backup trees or repeatedly copying caches.

Treat retention intervals as review reminders only. Only the user removes older records. Protect pinned versions, active targets, pending sends and all shared dependencies. Test recovery periodically and before major restructuring.

## 8. Documentation and changelog

| File | Maintain here |
|---|---|
| `README.md` | Purpose, supported systems, quick start, installation and usage |
| `AGENTS.md` | Project-specific placement rules, safe commands, validation and boundaries |
| `CHANGELOG.md` | User-visible changes grouped by release |
| `ROADMAP.md` | Future work and priorities |
| `CONTRIBUTING.md`, `SECURITY.md`, `SUPPORT.md` | Contribution, reporting and support procedures appropriate to the project |
| `LICENSE` | Existing approved terms. Flag missing or conflicting terms for the owner. Never invent a license. |
| `docs/development/` | Build, test, release, recovery and maintenance instructions |
| `docs/decisions/` | Significant choices, alternatives considered and consequences |
| `docs/releases/` | Maintained release guides and references to version-specific notes |

### CHANGELOG.md template

```markdown
# Changelog

## [1.1.0-beta.1] - 2026-12-25

### Added
- Added a language selector to the settings screen.

### Changed
- Reduced the time required to open the dashboard.

## [1.0.2] - 2026-12-24

### Fixed
- Preserved saved settings when upgrading from 1.0.1.

## [1.0.1] - 2026-12-20

### Fixed
- Corrected a startup error when the configuration file was missing.
```

Replace sample entries with verified changes. Use Added, Changed, Deprecated, Removed, Fixed and Security as needed. Keep unfinished work in separate development notes. Every changelog section needs a version, a real date and a description. Validate every section before Prep and Push. Require today’s local date for a new prerelease or stable publication. A hotfix moves only its own changes into the patch entry. Carry that entry forward when integrating the fix. Put tester-specific notes with each preview. Preserve historical dates and credits.

## 9. Git tracking and ignore rules

A pattern such as `*` ignores matching names. A leading `!` re-includes a match if Git can reach it. Ignored parent directories must be re-included before files beneath them. An allowlist can be intentional in a distribution-only repository. For ordinary source repositories, prefer tracking source by default and excluding known local or generated paths.

### Starting .gitignore for a source repository

```gitignore
# Private development storage and protection inputs
/Development/
/xapr/

# Generated project output
/build/
/dist/
/staging/
/logs/
/temp/
/tmp/
/backups/
/snapshots/

# Python
.venv/
venv/
__pycache__/
*.pyc
.pytest_cache/
.coverage

# Node
node_modules/
/coverage/

# .NET and IDE local state
.vs/
*.user
*.suo
TestResults/

# Machine-local configuration and private material
.env
.env.*
!.env.example
*.pfx
*.p12
*.key
secrets.json
appsettings.Local.json

# Windows and macOS
Thumbs.db
Desktop.ini
.DS_Store
```

Add project-specific generated directories such as `bin/`, `obj/`, `target/` and `out/` only after confirming their contents. Keep required lockfiles, native project files, safe examples and build scripts visible. Ignore rules do not remove already tracked files.

### Before changing an existing allowlist

1. Inventory root and nested ignore files, repository exclusions and applicable global patterns. Record tracked, untracked and ignored paths. Protect the report if paths are sensitive.
2. Test representative files with `git check-ignore -v --no-index -- <path>`. Compare `git status --short --untracked-files=all`, `git ls-files` and `git ls-files --others --ignored --exclude-standard` before and after in a disposable copy.
3. Check for newly exposed credentials, personal files, packages, databases and logs. Confirm newly created source files appear in Git. Preserve intentional allowlists and document why.
4. Stage only reviewed paths. Avoid automatic mass staging, index resets and history rewrites. Verify the resulting source can build from a clean checkout.

## 10. AGENTS.md baseline

Merge these rules into the existing instructions without erasing project-specific guidance.

```markdown
# Project maintenance rules

- Inspect the project structure, current changes and build instructions before editing.
- Put every new file in its documented location. Explain any new top-level directory.
- Preserve existing functionality, user edits, licenses and historical releases.
- Keep tests with tests, scripts with scripts and generated output outside source.
- Use the configured version source and release workflow.
- Update affected documentation and dated changelog entries. Keep draft notes separate.
- Keep optional downloads separate from source and core releases unless explicitly included. Review redistribution rights and exact files. For manual uploads, show the local and server trees and identify everything that stays private.
- Keep secrets, private data and signing keys out of Git and release packages.
- Never create backup copies alongside live source files.
- Verify a private checkpoint under Development/Backups before restructuring. Preserve private xapr/ inputs there. Check independent recovery separately.
- Keep private working files in the project's ignored `Development/` folder for every application, plugin, library, website and other project. Build and Prep share one replaceable `Prep/`. A confirmed Push archives reviewed source only, with shared compressed objects and separate records per channel. Highlight the latest five verified pushes per channel and retain older and pending records for manual review. Never prune automatically. Keep checkpoints separate from source history. Exclude the entire root `Development/` from source scans, packages, backups and staging.
- Run applicable checks and report skipped or failed checks accurately.
- Avoid unrelated dependency changes and remove only your own disposable files.
- Do not publish, push, tag or change stable versions unless authorized.
- Never overwrite a published artifact or reuse its identity for different bytes.
```

## 11. Local skill operating guide

Use these as invocation examples for the local CLI. The skill should understand plain-language requests in addition to these modes.

```text
$project-maintainer initialize a Python application in a new empty folder
$project-maintainer audit this repository without changing it
$project-maintainer plan a migration for <workspace>\Projects\Plugins
$project-maintainer migrate MyProject using the reviewed plan
$project-maintainer clean old build batches and show the dry run first
$project-maintainer verify the archived source for 1.0.1
$project-maintainer prepare a 1.0.2 hotfix from v1.0.1 while beta stays active
$project-maintainer prepare 1.1.0-beta.3 for authorized testers
```

### Legacy cleanup and batch migration

1. **Discover** — Identify repository boundaries, worktrees, nested projects, submodules, symlinks, Windows junctions and unversioned folders. Detect the stack, version field, scripts, existing conventions and output roots. Do not follow links outside the selected scope.
2. **Baseline** — Record Git status, current version, disk usage, build and test results. Inspect unfamiliar scripts before execution. Flag any that publish, delete or modify external state. Separate pre-existing failures from migration regressions.
3. **Classify** — Group source, resources, configuration, docs, dependencies, generated builds, release packages, backups and unknowns. Compare hashes before labeling duplicates. Matching bytes alone do not establish that either path is dispensable.
4. **Plan** — Produce a file-by-file map with action, old path, new path, reason, size, risk and rollback action. Flag name collisions, case-only renames, hardcoded paths and potential data loss. Estimate space recovered separately from space merely relocated.
5. **Checkpoint** — Before applying a migration, save the working state in the private project checkpoint area. Include staged, unstaged, untracked and required ignored inputs. Verify readability and inventory. For non-Git projects, preserve the original and test the rebuilt copy separately.
6. **Migrate** — Apply the authorized plan in small groups. Preserve Git history and avoid unrelated formatting changes. Update imports, links, solution references, installer paths, CI jobs, launch configs, asset loaders and script working directories. Never flatten independent repositories.
7. **Verify** — Repeat baseline checks, build from a fresh checkout or export, compare package contents and smoke-test startup. Test from another working directory. Keep old paths or compatibility wrappers where external consumers still depend on them.
8. **Clean** — Remove only confirmed regenerable output within approved roots. Quarantine ambiguous legacy files in Development/Archives with original path, hash and recovery instructions when relocation is authorized. Leave unknown files in place by default. Never use a blanket recursive deletion across a workspace.
9. **Report** — Record completed moves, unresolved items, actual storage reclaimed, skipped checks, release provenance and the recovery location. Run the plan again. A completed migration should propose no repeat moves.

For batches, pilot one representative project first. Process remaining projects independently with checkpoints and a resumable status record. If a project fails, stop changes to that project and protect its state. Continue independent audits. Pause the batch if a shared script or rule caused the failure. Recheck file hashes before applying a saved plan so newer edits cannot be overwritten.

### Example migration plan

| Existing path | Proposed destination | Action and verification |
|---|---|---|
| `build_release.py` | `scripts/build.py` | Preserve existing arguments and test caller paths before retiring the old entry point |
| `icon_final.png` | `assets/icons/app.png` | Update project resources and verify packaged icon |
| `HOW_TO_BUILD.txt` | `docs/development/BUILD.md` | Merge unique instructions, test commands and preserve attribution |
| `MyApp_1.0.1.zip` | `Development/Archives/Legacy/` | Verify provenance and hash before classifying as an official release |
| `old/main.py` | Pending review | Compare behavior and history against live code |
| `build/cache/` | Disposable output | Prove a clean build regenerates it before cleanup |

## 12. Acceptance tests for the local CLI

Run these in a disposable workspace with a simulated publication destination. No live push is needed.

- [ ] Generate the template in a Windows path containing spaces. Rerun without duplicating files or overwriting edits.
- [ ] Demonstrate a Python build from CMD and PowerShell, or report exactly which shell could not be tested.
- [ ] Publish a simulated `1.0.1`, start `1.1.0-beta.2`, then issue `1.0.2` from the original stable snapshot. Verify the old archive hash and beta pointer remain unchanged.
- [ ] Confirm the beta contains the forward-ported fix in the next iteration and the hotfix excludes unfinished features.
- [ ] Verify three-part and four-part upgrades using the project's comparison rules. Test restricted channel visibility, dev-to-alpha order and iteration 9 to 10.
- [ ] Reject a conflicting release identifier. Simulate upload failure and confirm the previous stable remains available.
- [ ] Restore the verified source snapshot into an empty directory without the original checkout. Restore dependencies, build, run tests and compare the package inventory.
- [ ] Verify public artifacts contain no private source archive, symbols, secrets, unrelated docs or nested backups.
- [ ] Check missing or stale downloads, wrong filename case, unapproved content, private reports and a partial manual transfer. Verify that local review makes no network requests.
- [ ] Test an old allowlist, ignored source, an untracked edit, duplicate filenames, a junction, a nested repository and a stale migration plan.
- [ ] Demonstrate a read-only audit, reviewed migration, rollback and second run with no repeat changes.
- [ ] Preview retention with a pinned old build, a live channel target and an unavailable backup drive. Confirm all protected data survives.
- [ ] Return an operator summary with commands, paths, checks passed, failures, skipped checks and next actions.

## 13. Rollout priorities

| Stage | Implement |
|---|---|
| Now | Template, placement rules, Python adapters, changelog, minimal Git, snapshot archive, audit and dry-run migration |
| First real project | Confirm updater behavior, validate the restore procedure and migrate one older project |
| Next | Add independent drives, private GitHub remotes, encrypted off-site backups and scheduled restore checks as infrastructure becomes available |
| Later | Optional PowerShell wrappers, automated CI, additional branches and a dashboard for versions, storage, builds and recovery |

Keep the command-line workflow usable on its own. The dashboard and additional automation can build on the same configuration and reports.
