<!--
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
-->

# Session recovery and initial viewer counts

Date: **2026-12-11 UTC**. User requested context from session
`01a2545e-bf46-72d3-abc1-8bdf5488ed11`. Read the actual session history,
including its final unanswered message quoting the viewer's `Connecting`,
`0 / 100`, and `1,000` placeholders. The session had exhausted its context
after completing the authorized 300-scene campaign.

## Baseline and verified facts

The worktree was already dirty with AGENTS/README/workflow/memory changes,
CLID capture/dataset/export edits, untracked CLID modules/tests, and scene assets.
Preserved that work. The viewer and its tests were already untracked files.

Run root:
`/mnt/share/local/eph/clid-sim-dataset/runs/rich-scenes-300-20261209T152736Z`.
Both saved final receipt hashes still match the completion note:

- `final-completion-receipt.json`: SHA256
  `5f45b8996c4a1d8ab78f2bbce4973c028b1581e135542281f43efff94d50cf6f`.
- `final-independent-flexible300-receipt-v2_1.json`: SHA256
  `eb3700aba6a6c0bbe538f93eb391fab7aece09196053333dd0c4e281870c3108`.

The live `/api/catalog` returned 300 complete, qualified, reviewed and accepted
scenes, zero review-pending, valid review bindings and no warnings. Split:
Sewer 120 / Museum 76 / Mall 104. A fresh Chromium page also showed 300/300
before changes, with no JavaScript errors. The user's stuck JavaScript state
was **not reproduced**; the initial HTTP HTML did contain the exact obsolete
pilot text the user quoted. A non-executing or pending script could therefore
show an incorrect zero snapshot despite completed data.

## Change and decision

`clid_pilot_viewer.py` now renders initial summary counts and status from the
same `PilotStore.catalog()` path used by the API, preserving configuration,
qualification and scene-hash acceptance checks. HTML values are escaped.
Removed obsolete pilot labels and the fixed 100/900 explanation. The page
identifies 300 as the authorized limit and labels 1,000 as the proposed total.
A noscript message explains that live updates and inspection need JavaScript.
Dataset pixels, manifests, acceptance records and scientific display transforms
were not edited. Synthetic RGGB and unaligned ZED-depth caveats still apply.

Reused **http://100.90.92.76:8781/** and tmux `spear-rich300-viewer`.
Old viewer PID 468196 exited. The first immediate respawn raced socket release
and failed to bind; its traceback is preserved. After checking no listener or
viewer remained, restarted in the same named durable session. Verified sole
replacement PID 2270031 and HTTP 200. Unrelated services were untouched.

## Checks and evidence

- Passed: `spear-env/bin/python -m unittest discover -s tests -p
  test_clid_pilot_viewer.py`: **10 tests**, including initial HTML with a valid
  review and with a stale scene hash. Stale review acceptance remains zero.
- Passed: Chromium with JavaScript disabled shows 300/300, 300 reviewed,
  300 accepted and 700 remaining directly from initial HTML.
- Passed: Chromium with JavaScript enabled, map filters at 120/76/104,
  gallery pagination, 220-pair inspector, both stereo images, pair navigation,
  and 390 px layout without horizontal overflow; zero page errors.
- Passed: screenshot inspection and `git diff --check`.
- Not rerun: full dataset/native/CLID audits. Rechecked saved receipt hashes
  and current viewer acceptance metadata only; this is UI validation.

Durable operation directory (launch commands, source snapshot, before HTML/API,
viewer log, browser script, JSON result, desktop/mobile/noscript screenshots):
`/mnt/share/local/eph/clid-sim-dataset/runs/rich-scenes-300-20261209T152736Z/operations/viewer-context-recovery-20261211T1508Z/`.

Browser command: `node <operation-directory>/browser-check.cjs`.
Browser result: `browser-validation.json`, `passed: true`,
checked `2026-12-11T15:10:59.133Z`.

## Next action

Viewer correction is complete. Keep the viewer running and preserve the
completed 300-scene dataset. The remaining 700 require a new user request.
No commit, push, upstream change, native capture, NAS write or cleanup occurred.
