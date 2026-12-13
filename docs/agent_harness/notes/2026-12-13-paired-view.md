<!--
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
-->

# Plan and 3D replay, 2026-12-13

The prior replay link navigated to a different page and lost WebGL buffers.
Added a resizable split to the existing uncommitted Route Studio viewer,
retaining the same canvas and a bounded GPU tile cache. Coarse nearby
tiles arrive first and the map marker follows the replay clock. Mobile
layouts stack the panes. The initial visit still fetches survey data.

Read-only Chromium checks at http://100.90.92.76:8782/ showed one document
load, nearest low-resolution tiles requested first, frame 301 at 30 seconds,
route switching, and a 390 px layout without horizontal overflow. Switching
from split to review and back preserved 23.8 seconds. That browser run made
53 distinct tile requests without duplicates. Timing on the user's device
is unverified. Evidence in pair.cjs, paired.jpg and pairdeep.cjs under
/mnt/share/local/eph/clid-sim-dataset/route-studio/clouds/1be2be1c8fa1f54756ab/
No approvals, captures or service restarts.

## Loading feedback

Added a shared loading indicator to the existing uncommitted 3D viewer.
It starts with indeterminate progress, then counts requested-resolution
tiles for the current camera. A fallback tile can display before its
detail is counted. Totals can change with movement. Failed tiles have
an explicit retry action. Chromium network interception delayed detail
in split view and aborted one request in standalone 3D. Both reached
4 cm detail and the indicator cleared, the latter after Retry.
Evidence in indicator.cjs, indicator.png and retry.cjs under
/mnt/share/local/eph/clid-sim-dataset/route-studio/clouds/1be2be1c8fa1f54756ab/

## Navigation consolidation

The user requested removal of the standalone 3D World tab. Plan owns
the cloud pane and controls. The previous view=world, replay and floor
analysis links open inside Plan. Read-only Chromium confirmed the four
tabs, route replay, controls, floor selection, return to Review and split
view on port 8782. No backend restart or dataset change.
