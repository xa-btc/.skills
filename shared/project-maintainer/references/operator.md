# Local operation

Use `python -B "$HOME\.codex\skills\project-maintainer\scripts\pm.py" --help` in PowerShell. Arguments follow MODE ROOT. Use the project's own ignored Development folder. The maintenance configuration declares "storage": "project". Audit and review existing names first. Adopt unconfigured projects before local writes. For earlier configurations, merge the setting and root ignore rule after verifying the path is private. Select an explicit --store or individual storage flags only for an existing legacy layout. These overrides retain the earlier full bundle and staging behavior. Supply `--json` for structured output. Use `--report` only to create a new external private report. Inspection is the default. Use `--apply` only for requested actions.

For a legacy project, preview `organize` with an optional external `--map` JSON object of old to new relative paths. Review the returned plan and its approval hash. Apply that same command with `--approve HASH --apply --destination FRESH_PATH`. Cleanup uses an exact list of disposable paths in config/maintenance.json. The candidate omits approved disposable files and Git metadata. Originals and checkpoint retain both. Restore or rollback using `--checkpoint PATH --destination NEW_PATH --apply`. Verify without a checkout using an empty directory and `--id PROJECT_ID` plus storage settings. Keep backup storage private and encrypted. Use `--private` only after confirming it is protected.

Read [release operations](release-operations.md) before using Prep, adding a publisher, or starting a new release line. The examples here assume verified inputs and configured commands.

## Initialization and review

Use the examples in a new location you control. For an existing project, inspect first. Keep its established profile, release scripts, updater and source layout. An explicit stable ID follows the project across moves. The provisional legacy ID depends on the absolute path. New profiles include generic, python, node, dotnet and web. Extend assets/templates/profiles.json with relative paths and file contents, escaping literal braces twice. Preserve native framework paths and document exceptions in docs/development/PROJECT_STRUCTURE.md.

```powershell
$pm = "$HOME\.codex\skills\project-maintainer\scripts\pm.py"
$root = "$HOME\Projects\Demo App"
python -B $pm init $root --profile python --id demo-app --version 1.0.1 --dry-run
python -B $pm audit $root --json
python -B $pm init $root --adopt --id demo-app --profile python
python -B $pm batch "$HOME\Projects" --journal "$HOME\ProjectMaintainer\Reports\demo.pm-batch.json"
```

The first example previews creation. Audit and adoption require an existing project. Adoption checkpoints the original, adds absent configuration and appends the root /Development/ ignore rule if needed. It requires one recognized version field. For custom projects merge the reviewed template by hand. Configure versionSource as a text file, a top-level JSON key such as package.json#version or a unique XML element such as src/Library.csproj#Version. List dependent fields under mirrors. Keep secrets, local paths and remote credentials out of this file. The version operation previews edits and requires the old value via --approve for execution. Use a clean commit for release. Keep dated changelog entries, preview notes and approved licenses consistent with the selected changes.

## Migration and recovery

A typical plan moves HOW_TO_BUILD.txt to docs/development/BUILD.md and icon_final.png to assets/icons/app.png only when unreferenced. Supply additional reviewed mappings via moves or --map. If callers or collisions hold all moves, no candidate is produced. Use backup followed by restore to a fresh private path, isolate Git remotes and hooks, update the callers and targets together in that copy, then rerun baseline checks. Do not promote a snapshot over the original repository. Apply accepted changes separately with history intact and explicit approval. Batch journals cache unchanged audits. Recheck each approval hash immediately before applying. Suggested cleanup locations are build, temp, staging and logs. Only exact untracked generated paths in disposable qualify.

```powershell
python -B $pm organize $root --json
python -B $pm migrate $root --approve HASH --destination "$root\Development\Sandbox\Demo" --apply
python -B $pm clean $root --dry-run
python -B $pm maintain $root --replica 'X:\Recovery'
python -B $pm backup $root --category PreRefactor --apply
python -B $pm verify $root --checkpoint CHECKPOINT_PATH
python -B $pm rollback $root --checkpoint CHECKPOINT_PATH --destination "$root\Development\Sandbox\Recovery" --apply
```

Treat reports, staging and checkpoints as sensitive. Backups store regular file bytes, excluding root Development but including other ignored files, private xapr inputs, local Git objects and index in a standard checkout. Stop writes to live databases using the owner's approved procedure or obtain a consistent export first. ZIPs do not preserve ACLs, alternate streams or empty folders. Verify private encrypted storage separately. An unchanged inventory reuses the checkpoint within a category. Backup categories and archive retention are advisory. No pruning, automatic replication, encryption or scheduling is provided. A linked worktree can produce a clean release checkpoint of its files only. Protect its shared repository separately. Nested repositories, submodules, reparse points and unresolved LFS pointers require separate review and materialization before release. Check ignored inputs, missing dependencies and Git exclusions manually.

## Command adapters and local releases

Adapt this fragment to the actual project. The commands are argument arrays run from the extracted project root. Only use reviewed scripts. They inherit machine access and environment variables. Check transitive calls, working directories, network access and deletion targets before authorizing execution. Configure setup, package and sign only where applicable. The build, test and final validate steps must pass to seal. Include install, upgrade, startup, rollback and package checks in validate as applicable. Record SDK versions, external requirements and private dependency recovery in resources. Review all public content and possible secrets manually. ZIP entries require an exact allowlist. Other binary formats need project-specific inspection.

```json
{
  "commands": {
    "prep": ["{python}", "prep.py"],
    "build": ["{python}", "build_release.py", "--version", "{numeric}", "--channel", "{channel}"],
    "test": ["{python}", "-m", "unittest", "discover", "-s", "tests"],
    "validate": ["{python}", "validate.py"],
    "push": ["{python}", "push.py", "--dry-run"]
  },
  "public": ["dist/app.zip"],
  "zipContents": {"dist/app.zip": ["app.exe"]},
  "resources": []
}
```

Other tokens include {root}, {version}, {iteration}, {identifier} and {display}. See [numbered previews](release-operations.md#numbered-previews) for the numeric working version and [continue development](release-operations.md#continue-development) for the optional post-publication prompt and local next command. The push array appears for review during version verification and is never executed automatically. For authorized publication, inspect the existing push script, confirm its account, exact destination, audience and side effects, then use only the verified public allowlist. Test access control on restricted feeds. Verify remote hashes before changing a remote pointer. Stop on unexpected effects or mismatches. Never upload the private folder or a whole staging directory.

```powershell
python -B $pm version $root --version 1.0.2 --approve 1.0.1
python -B $pm prep $root --apply --reviewed --no-pause
python -B $pm build $root --apply --reviewed --no-pause
python -B $pm release $root --version 1.0.1 --apply --reviewed --no-pause
python -B $pm verify $root --version 1.0.1
python -B $pm release $root --version 1.0.1 --resume --activate --apply --no-pause
python -B $pm hotfix $root --version 1.0.1 --destination "$root\Development\Worktrees\Fix" --apply
python -B $pm restore $root --version 1.0.1 --destination "$root\Development\Sandbox\Source" --apply
```

Finalize docs/releases/VERSION.md with the actual identifier in the filename, or configure notes. Start the file with `# VERSION - YYYY-MM-DD` matching the first changelog entry and include the release description. Explicit three-part previews with numbering disabled use the full identifier such as 1.1.0-beta.2. Four-part projects retain the numeric field and pass a release identifier such as 0.0.1.3-beta.1. With numericOnly enabled each phase consumes a new numeric revision. Use separate feeds. Activation changes one local pointer only. Use --line 1.0 for a supported older stable line. Inspect interrupted jobs and their locks before any retry. Resume only verified sealed bytes. Never edit a sealed folder. Build and Prep replace a single verified Development/Prep directory. Local release saves source and metadata, leaving public downloads in Prep/public. Use the public folder link from the current review. Archived public metadata alone cannot supply the downloads.

A hotfix defaults to verified source recovery. Prefer --worktree for an authorized Git branch from an existing matching tag. The helper never creates tags. Keep fix and version commits separate, then bring only the fix and regression tests into development. For a snapshot-only fix, record the base hash and compare the complete diff against the restored stable source. A rollback prepares a separate recovery copy. It cannot undo application data migrations.

## Push history and recovery

Keep private working files in the project's ignored `Development/` folder for every application, plugin, library, website and other project. Build and Prep share one replaceable `Prep/`. A confirmed Push archives reviewed source only, with shared compressed objects and separate records per channel. Highlight the latest five verified pushes per channel and retain older and pending records for manual review. Never prune automatically. Keep checkpoints separate from source history. Exclude the entire root `Development/` from source scans, packages, backups and staging.

```powershell
python -B $pm history $root --json
python -B $pm history $root --version BUILD_ID --destination "$root\Development\Sandbox\Restore-01" --apply
```

Choose a unique verified build ID from the record filename. Restore to a fresh directory. Verify prerequisites and recover private inputs separately before building. This command reads the generic publisher's format. For native projects use the corresponding project launcher. A checkpoint on the same disk cannot protect against drive loss.

## Manual download review

Run `python -B $pm handoff $root --map "$root\Development\Reviews\handoff.json" --dry-run` for the two directory trees. Add `--json` for structured output or `--mirror "ABSOLUTE COPY DIRECTORY"` to compare files already downloaded. See [manual downloads](release-operations.md#manual-downloads) for the map and interpretation. This operation is local and has no apply mode.

## Maintenance of this skill

Back up the installed skill before editing the standard. Keep the reference, instructions, templates, helpers and acceptance cases consistent. Retain existing UI policy. Run the following from the installed skill folder. Tests use temporary folders and local Git only.

```powershell
python -B tests/acceptance.py
python -B "$HOME\.codex\skills\.system\skill-creator\scripts\quick_validate.py" .
```

To capture a machine-readable sample plan and test evidence, append `--evidence "$HOME\ProjectMaintainer\Reports\acceptance-NEW.json"` to the acceptance command and choose a fresh filename. Each test project is disposable. A simulated client exercises channel selection. Only the deployed updater and feed permissions can establish real access control.
