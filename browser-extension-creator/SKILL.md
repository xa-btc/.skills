---
name: browser-extension-creator
description: Build, move, or update a local Brave/Chromium extension from a feature request, screenshot, or installed extension ID. Reuse the project layout, optically centered monogram icons, and disposable Brave verification workflows.
---

# browser extension creator

Projects live under `<extensions-root>/<project-name>`. Brave loads the inner `extension` folder. Start a new project with the bundled helper (Python, fontTools, Playwright and installed Brave). It generates a dark-themed, loadable MV3 popup, self-contained SVG artwork, and toolbar PNGs. Supply the requested letters and path. It accepts an existing empty destination and refuses to overwrite existing project files.

```powershell
python "<browser-extension-creator-skill>/scripts/new_extension.py" ".\Example Extension" XE
```

For a `brave://extensions/?id=...` reference, resolve that specific ID in the user's Brave profile. Store installs normally live under `%LOCALAPPDATA%\BraveSoftware\Brave-Browser\User Data\<profile>\Extensions\<id>\<version>`. For unpacked installs, read the matching extension entry's path from Secure Preferences or Preferences. Inspect the manifest, popup/options labels, shortcuts, ranges, and behavior before implementing. Use original code and artwork. Keep personal settings in local storage and import them when requested. Identify any gaps in behavior you could actually verify.

When an existing extension is available, reuse its proven structure where appropriate. Common patterns include a popup and service worker for per-tab jobs, an isolated content-script panel for in-page UI, or a user-initiated offscreen Web Audio session. Keep feature-specific native integrations and permissions explicit.

Choose only the permissions needed by the feature. Keep builds telemetry-free and assets local. Retain the restrictive starter network policy unless the requested feature needs a specific connection. For an existing unpacked extension move, verify how Brave derives its ID before changing its loaded path; retaining the original path as a junction can preserve profile storage and native-host registration.

Test the normal entry points in installed Brave with a disposable profile, a local fixture, and the shipped manifest where practical. Check the toolbar artwork at 16 and 32 pixels. Distinguish an API test with a simulated grant from an actual toolbar invocation. Give the user the verified Load unpacked folder or reload instructions appropriate to the installed extension.
