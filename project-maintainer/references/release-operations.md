# Release operations

## Choose the project contract

Inventory native commands, current version and mirrors, deploy triggers, archive paths, project changelogs, build ownership, signing and distribution rights. Reuse working launchers. Keep one implementation behind shortcuts. The examples below refer to the installed scripts/pm.py and an absolute project root. Local Prep never authorizes a push. A project with no external destination needs no credentials or Git repository.

| Prep choice | CLI action | Effect |
|---|---|---|
| Enter | current phase | Continue development or, after the first verified tester Push, continue prerelease. Development sends reviewed source only. Prerelease includes tester downloads. |
| P | prerelease | Prepare a tester build with a unique preview identifier. A later publisher selects the tester audience and leaves stable unchanged. |
| S | stable | Prepare a numeric stable candidate. A later approved publication advances the stable destination and latest stable downloads. |
| N | next | Start a new development version from the verified stable snapshot. Suggest the next patch or final revision. Offer minor and major explicitly. |
| H | hotfix | Recover stable into an independent destination. Increment the final component. Preserve active development. |

Use `python -B scripts/pm.py prep ROOT --menu` in an interactive terminal, or specify `--action` with the CLI value. The default is a preview. Add `--apply --reviewed` only after inspecting commands and inputs and obtaining the required authorization. The menu chooses a local operation. It never commits, tags, uploads, merges, switches a desktop or changes visibility. Commands inherit machine access. Keep publishing out of setup, prep, build, test, package, sign and validate. Preserve native script arguments and direct Python entry points. Use blue for stages, green for success, orange for cancellation and warnings, red for errors, and a single interactive exit prompt. Preserve exit codes. Skip the prompt with `--no-pause` or redirected streams.

## Numbered previews

Use a numeric working base and separate public labels where the project supports this arrangement. Adoption leaves numbering off pending review. The new template enables `"numberedPreviews": true` for three-part numeric versions with project storage. For an existing project, review the updater, tag syntax, historical identifiers, branch policy and release script before enabling the setting. Multiple development branches share one counter per project, base and channel. Use a single publishing checkout or reconcile verified history across machines before allowing writes. Never assume a missing local archive means a public identifier is unused.

After an ordinary stable Push of `1.0.0`, start the development phase automatically. The display stem stays at `1.0.0` until the next ordinary stable release. Keep the working package ahead of stable, for example `1.0.1`. Before the first stable, use the initial package as the display stem. A version edit needs separate approval. Never edit a shipped snapshot.

| Operator choice | Verified result | Next Enter in Prep |
|---|---|---|
| Enter during development | `1.0.0-dev.01` source only | `1.0.0-dev.02` |
| P after any number of development pushes | `1.0.0-prerelease.01` tester downloads | `1.0.0-prerelease.02` |
| Enter during prerelease | Next tester number | Continue testing indefinitely |
| S during testing or directly after stable | `1.0.1` stable downloads | `1.0.1-dev.01` |
| H from either phase | Separate stable patch | Resume the original phase and counters |

Show the actual branch, verified stable, working package, next labels, audience and delivery before selection. Offer compact and detailed views. After verification show the commit, archive, downloads, stable status and next choices. Enter at exit only acknowledges the result. Keep both typed approvals. Freeze development when P verifies. Reject stale development Prep thereafter. Each counter has a minimum width of two digits and continues beyond 99. Reconcile a pending publication before switching phases.

Keep hotfix records in the same project history and distinguish them by the verified worktree branch. A hotfix advancing stable to `1.0.1` preserves the original stem and counters. Integrate the tested fix, preserve release notes, and retarget a conflicting package to `1.0.2` or higher before publication. Check main ancestry before promotion.

Prep calculates a proposed `publicationId` and a fresh build ID. Rebuilding or cancelling leaves the sequence unchanged. Recheck under a project-wide publishing lock. Archive the identity before transfer. Only a verified Push advances its counter. Reconcile pending records against provider history before retrying the same build. Reject stale Prep, duplicate numbers and mutable tags. Keep verified numbering records when manually managing storage. Never renumber old releases.

Use `publicationId.display` in reviews, titles and filenames. Use `publicationId.identifier` for strict SemVer consumers, for example `0.3.1-dev.1`. Numeric prerelease identifiers with leading zeros are invalid SemVer. Sort counters numerically and show at least two digits, including `09`, `10` and `100`. Preserve the numeric base for loader fields, synchronized metadata and dated changelogs. Use the tokens `{display}`, `{identifier}` and `{iteration}` for compatible Prep commands. Check the selected action independently.

Pass the exact Prep `publicationId` and `build` through the project publisher's inspect callback. Generic Prep writes `publication.json` in the private stage. With complete configured prerelease downloads and release notes it also writes a verified `public/` selection. Validate the same label in the manifest. A native publisher can vendor `scripts/release_cycle.py` and call `next_publication(target, action, records, retry)` with rows containing identity, immutable build ID, verified status and hotfix flag. Use `choose(base)` only from an attended verified stable path, then recheck the clean branch, archive, version and mirrors before applying the native updater.

Explicit alpha, beta and RC workflows can keep their full identifiers with numbering disabled. For numeric four-part loaders preserve the native revision contract. Pass a separate preview identifier with `--version` and verify actual upgrade ordering. Avoid attaching display suffixes to numeric-only fields.

## Validate release text

Initialization creates a title only. Never invent a release date or publish sample changes. Configure `changelogs` as a nonempty list of relative paths. The helper also checks standard changelog filenames in selected source. Each must start its release history with the target version. Use a separate configuration per independently versioned component. Adapt formats for existing projects without silently skipping owned files or rewriting vendor history. Inspect bundled dependency changelogs and generated notes before distribution. Resolve invalid bundled inputs at their source.

Each level-two heading in the standard format uses `## [VERSION] - YYYY-MM-DD` with an optional parenthetical label. Add substantive changes below it. Keep drafts in private working notes. Reject draft markers, duplicate versions, missing entries, malformed or future dates and empty changes. Local development may reference a past date. P, S and new sealed releases require today's local date. The first line of version-specific notes uses `# VERSION - YYYY-MM-DD` with the same version and date. Include a separate description. Preserve historical dates when verifying, recovering or resuming a sealed archive. Report the exact file, line, section and fix in red before building or contacting a provider. Correct the source and repeat Prep.

## Review and publish

Generic Prep runs the configured setup and prep commands in an extracted snapshot. A command may use `{action}` for the selected operation and `{channel}` for the release identifier’s channel. With numbering enabled, development maps to dev and tester builds map to prerelease. With numbering disabled a numeric development build can have action development and channel stable. Never use either token alone as publication authority. It prints file links for the output, private review and Git diff. Set `prepOutput` to a relative output directory within the isolated work folder. Otherwise the link opens that work folder. The report lists selected inputs, generated public file hashes, staged and working diffs and untracked paths. Prep reports configured downloads it did not generate in `notPrepared`. Some projects generate these during Build. Verify the full inventory before publication. Generated ZIP contents must match the configured inventory. It includes diffs for additional selected text files and hashes for binary inputs. Generic local release seals source and verification metadata separately from the current downloads in Development/Prep/public. Only approved public files can be sent. For generated standalone Python or C# downloads, add the relative output to `public` and pin the exact reviewed bytes in `reviewedSource`, a map of the same path to lowercase SHA-256. Keep private source snapshots and protection inputs separate. Use the native packaging policy for other source distribution formats. Keep private reports, paths, credentials, recovery material and protection settings out of every upload. Verify clean startup, upgrades, bundled assets, licenses and signatures where applicable.

The default `publication` object is empty. Configure only relevant actions. Each route supplies a provider, exact credential-free destination, expected account, audience, delivery and optional branch. Delivery is `source`, `downloads` or `both`. Development permits only source. Use the actual audience, including repository visibility and any restricted access. Changing visibility or the default branch is a separate operation. For example, a project using separate branches might configure the following routes.

```json
{
  "publication": {
    "development": {"provider": "git", "destination": "https://example.invalid/team/repo", "account": "maintainer", "audience": "private", "delivery": "source", "branch": "testing"},
    "prerelease": {"provider": "git", "destination": "https://example.invalid/team/repo", "account": "maintainer", "audience": "private", "delivery": "both", "branch": "testing"},
    "stable": {"provider": "git", "destination": "https://example.invalid/team/repo", "account": "maintainer", "audience": "private", "delivery": "both", "branch": "production"}
  }
}
```

Use a reviewed project publisher for actual transport. The CLI never executes the configured push array. A compatible interactive publisher can call `operator_review.guarded_publish(root, action, inspect, authenticate, send, verify, public=folder)` with the skill's scripts directory on its import path. Use a trusted project configuration, reviewed independently of incoming changes. The guard supplies no provider or credentials. Existing publishers with equivalent checks may retain their own prompts.

1. A read-only inspect callback must revalidate the selected Prep receipt against live files, release text, project identity, version, build ID, HEAD, staged index, tool versions, public allowlist and exact outgoing source tree. Show full changes, additions, removals, per-file and complete diffs, notes, tag, download names, hashes, audience and side effects. Preserve unrelated staged edits. Return a JSON-compatible dictionary with `route` from `actions.route`, `version`, `build`, `changes`, `checks`, `remoteBase` and applicable `source` and `downloads` maps of relative names to lowercase SHA-256. Use a nonempty map of named Boolean results for `checks`. Include the approved tag when applicable. For downloads-only delivery, include recoverySource with the exact reviewed source hashes from the build receipt. This private field must stay local. For downloads pass the verified public folder containing the configured public filenames plus the helper’s manifest.json, SHA256SUMS.txt and exact RELEASE_NOTES.md. Native publishers with other manifest formats should adapt the checks to match their own signed or sealed metadata. For source-only pushes omit the folder. Pin an explicit empty-state identifier for an initial import.
2. A read-only authenticate callback must independently resolve the provider, account, actual push URL, audience, destination branch, permission and remote revision. Check the authenticated API identity and write permission for GitHub, or use equivalent checks for the configured provider. Return the same route fields plus `writable` and `remoteBase` only after verification. Never echo a token. Reject alternate destinations, unexpected branch changes, existing tags and stale drafts.
3. Confirm only after review and explicit publication authority. Require two typed `yes` answers and a ten-second Ctrl+C cancellation window. Recompute both checks. Fail closed on any change. Only the send callback may write. Bind writes to the reviewed revision and exact files, rechecking bytes at transfer time. Never force push. Keep draft uploads recoverable and verify hashes before promoting them.
4. The verify callback must independently confirm remote refs, tags, audience, release state and every approved download hash. Return true only on success. Save recovery evidence before writes. On interruption, inspect remote state before retrying. Avoid duplicate commits or releases. Keep stable selected until the intended operation verifies.

## Manual downloads

Separate the site deployment, app release, repository push and optional downloads. If the operator will transfer the downloads, leave the files local. Obtain the correct server directory from the project or operator. A server document root can differ from a public URL. Keep private maps, inventories, backups and diffs outside every upload. Use an isolated, ignored output directory for separately supplied packs. Check the public source and built packages for accidental inclusion. Preserve a pending selection before replacing Prep, or prepare it again and review the resulting bytes.

Record the original author, source, license, required notices and permissions for the intended audience. Free access and attribution alone do not establish permission to redistribute. Hold uncertain items apart, including incomplete previews and material subject to unresolved commercial or share-alike conditions. Keep the evidence private and include required notices with the actual download. Only mark a file cleared after confirming rights to all included material. The CLI reads that decision from the operator. It cannot establish permission.

Use one private JSON map per flat transfer directory. Store it under `Development/Reviews/` or in a protected location outside the project. Select a project-relative output folder and a credential-free absolute server directory with a trailing slash. Replace the illustrative hash with the SHA-256 of the exact reviewed bytes. Omitted rights default to pending.

```json
{
  "folder": "Development/Prep/public",
  "destination": "/downloads/",
  "files": {
    "Examples.zip": {
      "sha256": "0000000000000000000000000000000000000000000000000000000000000000",
      "rights": "pending"
    }
  }
}
```

Run `python -B scripts/pm.py handoff ROOT --map ABSOLUTE_MAP_PATH --dry-run`. Use `"rights": "cleared"` only for reviewed files. The local tree marks selected files, holds and everything else to keep local. The destination tree contains only the selected files with exact capitalization. Transfer them individually and preserve their bytes. The command checks hashes and applies the generic public-file and ZIP safety rules. It never sends files, grants publication approval or changes a release channel. A successful run can contain zero selected files. Review the trees before any transfer. For a project with custom packaging requirements use its native validator and provide equivalent evidence.

For an optional local comparison, add `--mirror ABSOLUTE_FOLDER` pointing at a separate directory of previously retrieved copies. Inspect each result for `match`, `missing` or `different`. These findings concern only those copies. When authorized to check a live destination, verify the actual download URL, returned file and SHA-256 independently. A header or matching size alone cannot establish integrity. Report unavailable files and mismatches explicitly. Recheck partial transfers before retrying.

### Website checks

When offering optional downloads, give users a visible route to them. Follow the site's design and distinguish unavailable files from active links. Keep each download independent. Test missing, partial and valid sets, wrong versions, HTML error responses and the actual click through to saved bytes. Keep filenames and file sizes consistent with the release inventory. For multilingual sites update the generator and all supported locales, check mobile and right-to-left layouts where relevant, and verify that regeneration preserves the links. For importable content, exercise the clean application, import, refresh and restart. Report discovery separately from successful execution.

## Local source recovery

Keep private working files in the project's ignored `Development/` folder for every application, plugin, library, website and other project. Build and Prep share one replaceable `Prep/`. A confirmed Push archives reviewed source only, with shared compressed objects and separate records per channel. Highlight the latest five verified pushes per channel and retain older and pending records for manual review. Never prune automatically. Keep checkpoints separate from source history. Exclude the entire root `Development/` from source scans, packages, backups and staging.

The generic guard writes a pending record after both confirmations and final checks. It verifies the reviewed selection again before sending and marks the record with its digest only after verification. Native publishers should provide equivalent protection. To recover, use the verified build ID and history command in the operator guide. Preserve pinned prerequisites and private inputs in protected recovery storage.

## Continue development

The next phase after a verified regular stable Push is always development. For optional package retargeting, offer Enter or P for the next patch or final revision, M for minor, B for major and S to skip. Enter at the separate confirmation skips the change. Show the exact old and proposed values. Require a separate typed `yes` to edit local source. For example, after `0.3.1` the choices are `0.3.2`, `0.4.0` and `1.0.0`. Skip on redirection, cancellation, hotfix branches, source drift or incomplete verification. The generic Git guard requires the configured development branch and unchanged clean source. If a publisher creates a commit, use the native verified commit check or resume with N on the synchronized snapshot. Never repeat a completed publication because the local step failed.

Update the authoritative source and mirrors together after a checkpoint. Preserve releases, tags, old changelogs, running applications and the index. Show the changed fields. A version change requires fresh dated notes and Prep. Build separately to refresh binaries. Do not auto-commit, push or start a build.

Use `prep ROOT --action next` to preview a patch. For larger changes add `--bump minor` or `--bump major`. The CLI can accept an explicit numeric `--version` instead. For four-field schemes the default advances the final revision. Check the project's native rules before overriding other fields.

N and H use the verified local stable pointer and immutable archive. Preview with `prep ROOT --action next` or `prep ROOT --action hotfix --destination FRESH_PATH`. For authorized changes add `--apply --reviewed --approve BASE_VERSION`. N requires the exact clean stable snapshot and configured development branch, if any. Override its numeric target with `--version` when necessary. H normally restores a separate snapshot, then updates its version. With `--worktree` it creates a clean Git worktree from the matching tag and updates the configured version fields there. Use the standalone hotfix recovery command instead when a project requires a native updater. Add dated changes and run Prep again from the selected folder. Keep patch fixes and regression tests separate from version edits. Bring those fixes into development while retaining its version. Never merge or delete automatically.

For native release tools, identify their own verified stable record. Never treat an unrelated test repository or a local build as proof that the working project has shipped. Exercise both success and refusal paths on disposable projects. Remote testing requires separate authorization for the intended audience and effects.
