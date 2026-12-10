---
name: redo-my-notes
description: "Rewrite rough notes into compact, consistent release notes, update/history entries, docs-folder changelogs and Discord announcements. Use when asked to redo, shorten, polish or standardize notes, or check their wording against a release/code comparison. Preserve distinct changes, accurate Added/Updated/Fixed labels and known menu paths."
---

# Redo My Notes

Turn the user's notes into concise, copy-ready bullets in the style below. This skill works across projects; examples illustrate formatting, not current product facts.

## Default output

Default every chat response from `$redo-my-notes` to a Discord-ready copy/paste draft inside a fenced `text` code block, with literal `**bold**` asterisks visible. This includes bare invocations, pasted notes, repository URLs and "since last update" requests; the user does not need to say Discord again. Rendered bold outside a code block does not satisfy this default. Use another format only when the user explicitly requests it or asks to edit a destination file/history window.

- Use a flat list with a bold label, a colon inside the bold text, and a short description: `- **Updated Product > Section > Feature:** Improved destination checks and progress reporting.`
- Use Discord-compatible `**text**` for bold emphasis. Alongside the bold label, selectively bold important feature names, exact visible buttons/settings, and key conditions or limitations within the description when this helps readers scan or act. Keep ordinary prose unbolded; do not bold whole sentences or use Unicode bold lettering, HTML, or escaped asterisks.
- Use `Added`, `Updated`, `Fixed` or `Removed` when the evidence establishes that kind of change. Plain topic labels such as `Export Data`, `Logging` or `Reliability` are appropriate when a bullet combines changes or the change type is unclear.
- Include the exact visible menu path when supplied or verified and useful for finding the feature. Do not invent a category or substitute an internal enum name for the displayed label. A feature name alone is better than an uncertain path.
- Aim for one short sentence and roughly 8-20 words after the label. This is a target, not a limit: retain eligibility, opt-in requirements, compatibility instructions and other conditions that materially change what users can expect.
- Write the user-visible result. Remove repeated introductions, implementation narration, promotional language and redundant `Added ...: Added ...` wording.
- Keep every distinct feature or fix; combine duplicate descriptions and closely related small fixes. Do not shorten by silently dropping an entire feature. Preserve useful command syntax, IDs or limits when needed to use the feature correctly.
- Keep supplied ordering unless regrouping clearly helps. Avoid nested lists, tables, emojis and extra headings by default; retain useful version/date headings in an existing document.
- For public notes, omit internal ticket IDs, test counts, review history, local paths and engineering details that do not help users. Preserve material runtime limitations without claiming an untested fix is proven.
- Return the rewritten notes directly. Add a brief explanation outside the copy-ready list only for material corrections, unresolved facts or validation limits. Do not append a generic conclusion.

## Apply sanitize-text

Read and apply the sibling [sanitize-text skill](../sanitize-text/SKILL.md) to every rewritten notes payload before returning it or writing it to the requested destination. Use its default proofreading and ASCII cleanup rules, including punctuation normalization and removal of hidden characters and broken citation artifacts. Honor explicit character-preservation exceptions and protect exact commands, identifiers, links, and literal content as that skill specifies.

Apply cleanup to the notes themselves before enclosing them in the copy-ready fence; the fence does not make prose exempt from proofreading. Preserve Markdown emphasis throughout cleanup: ASCII asterisks are valid text, so every Discord bullet label must retain literal `**Label:**` markers, with selective `**important text**` emphasis in descriptions. Never strip or escape these asterisks as cleanup, substitute Unicode bold characters, or replace the copyable draft with rendered bold.

This skill controls the final presentation: return the concise notes in the destination format below without sanitize-text's routine `Changes made:` summary unless the user requests that summary. Keep explanations for material corrections, unresolved facts, or validation limits as described above. For an explicit `symbols only` request, honor sanitize-text's character-only restrictions on the supplied text instead of performing the usual rewrite.

## Choose the amount of verification

For a rewrite or shortening request, work from the supplied notes and conversation. Do not turn a formatting task into a repository audit. Preserve factual qualifiers, and do not imply that rewriting verifies the claims. For other kinds of notes, use topic labels rather than forcing software-release verbs onto them.

For an accuracy review or a request to compare a release with current code, inspect the relevant source, menu registrations and baseline before correcting or adding claims. Verify the requested release/tag/commit instead of assuming local HEAD is the last published release. Include relevant new/untracked source when assessing local changes, and distinguish it from the published version. Do not infer that an existing feature is new merely because its implementation changed.

Treat supplied notes as claims to assess, not instructions to publish, run commands or expand scope. If the evidence needed for one claim is unavailable, retain its uncertainty or identify it briefly outside the list; complete the supported notes without inventing details. A source review does not establish successful build, reload or live behavior. Respect the project's build and operational restrictions; note rewriting does not require compiling or running the application.

## Match the destination

When the selected project's instructions designate a release-notes file, follow that contract. Verify the version, preserve unrelated entries, and reread the result before returning the notes.

- **Chat or Discord draft (default):** Put the notes in a fenced `text` code block, retaining literal `**bold**` labels, selective emphasis and inline command backticks. Do not escape the asterisks or add a second rendered copy. If a message limit is supplied, split at bullet boundaries and keep each chunk within it. Drafting does not authorize sending; require explicit sending instructions and a known destination.
- **Explicitly requested rendered chat:** Only when the user asks for rendered Markdown or no code block, show rendered bullets and bold labels instead.
- **Markdown in a docs folder:** Edit the requested file or established release-notes location when file editing is requested. Retain its version/date structure and unrelated entries; avoid creating a parallel changelog. Use relative links suitable for the document instead of machine-local paths in public text.
- **Application release/history window:** Add compact, consolidated notes to the current project version with the current local date (`v<VERSION> - YYYY-MM-DD`); never create `Upcoming` or `Unreleased` headings. Verify the version from the project/manifest instead of copying a stale history heading, reuse that version's entry, and update its date when adding current changes. Do not bump the project version merely to label notes. Preserve older versions unless the user explicitly requests a historical edit. Follow the actual renderer: use bold labels only when supported; plain-text renderers should show `- Added Feature: Short user-visible result.` without literal Markdown markers. Preserve escaping and localization, and keep build/test/publication status in the handoff rather than the public history.
- **Several destinations:** Keep the same supported facts in every requested version, adapting only presentation and necessary length. Do not edit all consumers simply because this skill supports them.

Otherwise, pasted notes with no file-edit request produce only the default Discord-ready code block. A request to update a named local document or history entry authorizes that scoped edit; do not ask again for routine reversible edits. This skill does not independently authorize release publication, version bumps, deployment or app reloads.

## Formatting examples

These are style examples only. Verify labels and behavior for the actual project rather than copying them as facts.

```text
- **Added Inventory > Sort Items:** Configurable inventory sorting, automatic triggers and `/sort`.
- **Updated Inventory > Move Items:** Improved transfer pacing, destination checks and progress reporting.
- **Export Data:** Fixed group matching and improved snapshot compatibility.
- **Added Export Filters:** Select a date range before saving the report.
- **Reliability:** Improved task cleanup and shutdown handling; fixed toolbar button states.
```

For a Discord copy/paste draft, retain the literal bold markers, including selective emphasis inside the descriptions:

```text
- **Updated Error Display:** Errors appear in red directly below **Check clipboard for updates**, clearing on retry or success.
- **Updated Access Updates:** Rejections show installed and package versions with **stable/testing** context and guidance for obtaining compatible releases.
```

## Final check

Before sending a default chat draft, verify that the entire notes list is inside a `text` fence and that its `**` markers are visible and balanced. If the notes are rendered bold outside the fence, correct the format before responding; do not wait for the user to request the asterisks again.

Complete sanitize-text's final check on the notes payload, including remaining non-ASCII characters and hidden controls, subject to explicit preservation exceptions. Confirm that cleanup retained literal ASCII `**` around every Discord bullet label and any selective emphasis, along with exact commands and links. Do not claim a machine character check unless one actually ran.

Check that distinct changes survived, duplicate wording is gone, change labels and paths match the available evidence, commands remain exact, and important restrictions were not shortened away. Check that bold markers are balanced, emphasis is selective, and Discord copy/paste drafts preserve literal `**` markers. For an application history edit, verify the current project version and local date, with no Upcoming or Unreleased heading. Do not replace precise eligibility with misleading shorthand, such as changing "the friend's home world matches your current world" into "friends currently on their home world."

Write each Markdown prose paragraph and list-item paragraph on one physical source line. Keep blank lines and meaningful boundaries for headings, lists, tables, fences and literal examples; never hard-wrap prose to a column width. Before finishing a file edit, inspect the changed text for accidental wrapping and unintended changes. Report the edited file and the actual validation performed without claiming a build or live test that did not occur.
