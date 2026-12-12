<!--
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
-->

# Viewer gallery loading and native image navigation

Date: **2026-12-11 19:38 UTC**. User reported the corrected counts but still
saw empty gallery/charts. This follows the initial-count recovery note;
that earlier correction did not address the gallery's loading dependency.

## Baseline and findings

Worktree remained dirty with the previously documented source/docs/test/scene
changes. The viewer and its tests were untracked before this change. Preserved
all unrelated work and services.

The live gallery requested **61,454,230 bytes** from `/api/catalog` before
building any images or charts. Per-scene `sweep_quality.code_statistics` alone
was about 196 KB for the inspected scene. That bulk diagnostic data was not
used by gallery rendering; the inspector already requests the complete scene
separately. Local curl timing is not a measurement of the user's connection.
Logs from the remote client showed image requests eventually succeeding after
catalog requests, supporting slow initial loading rather than absent captures.

## Changes and decision

The gallery catalog now omits bulk per-scene sweep/signal/temporal diagnostics.
The complete, unchanged diagnostics remain available through `/api/scene` and
the existing inspector. Acceptance still follows the same configuration,
qualification, review and scene-manifest hash checks.

Initial HTML now includes 12 accepted preview images and working links, with
the gallery above progress/geometry panels. Native page links, map forms and
the new `/scene` stereo page work without JavaScript. The standalone scene page
supports all 220 stereo pairs, exposure, gain and display stops. Existing
JavaScript adds live charts, search and the pop-up inspector when available.
Native paging also remains usable if the catalog API cannot load.

The live catalog is now **722,686 bytes**, about **85× smaller**. Measured warm
local response time was 0.065 s; this is not an end-to-end remote timing claim.
Initial server startup still loads the existing scene metadata; cold startup
performance was not redesigned. The server is warmed and remains running.

Scientific conventions are unchanged: renderer-derived synthetic RGGB,
DN/65535 × 2^display-stops and gamma 1/2.2, the same transform for both eyes,
no per-image normalization, and scene-specific selected capture coordinates.
Display stops do not represent additional physical acquisitions. No dataset
pixels, manifests or acceptance records were edited.

## Verification and process ownership

- **Passed:** 12 viewer unit tests. Added coverage for the bounded gallery
  response, complete inspector diagnostics, initial image links, native map
  filtering/stereo controls, stale review exclusion and invalid inputs.
- **Passed:** real Chromium with JavaScript disabled decoded 12 actual images;
  native pagination, Sewer filter (120), stereo eyes, gain submission and
  pair navigation worked.
- **Passed:** JavaScript charts, map filter (Mall 104), pagination, 220-pair
  inspector, desktop and 390 px mobile layout, zero page errors.
- **Passed:** gallery images and native paging with `/api/catalog` blocked.
- **Passed:** screenshot inspection and `git diff --check`.
- **Not rerun:** native capture or full dataset/CLID audits. Live counts still
  report 300 accepted/qualified/reviewed and zero review-pending.

The first browser validation used an exact string gain selector that did not
match the native form's numeric formatting; its failed receipt is preserved.
The corrected numeric selector passed without a product change for that issue.

Replaced only verified viewer PID 2270031, waited for port release, then
started PID **2422618** in the same tmux `spear-rich300-viewer` on
**http://100.90.92.76:8781/**. The previous viewer exited; no duplicate viewer
was left. Lightning and unrelated services were untouched.

## Durable evidence and next action

Run root:
`/mnt/share/local/eph/clid-sim-dataset/runs/rich-scenes-300-20261209T152736Z`.
Operation directory:
`/mnt/share/local/eph/clid-sim-dataset/runs/rich-scenes-300-20261209T152736Z/operations/viewer-gallery-20261211T1933Z/`.

Contains before/after viewer and test sources, `launch-command.txt`,
`unit-tests.log`, `viewer.log`, `catalog-after.json`, `browser-check.cjs`,
`browser-validation.json`, the preserved first-attempt failure, and desktop,
mobile, no-JavaScript gallery/stereo screenshots. Browser result passed at
`2026-12-11T19:37:41.806Z`.

Commands: `spear-env/bin/python -m unittest discover -s tests -p
test_clid_pilot_viewer.py`; `node <operation-directory>/browser-check.cjs`.
Keep the current viewer running. No additional collection, commit, push,
upstream change, NAS write or cleanup was performed.
