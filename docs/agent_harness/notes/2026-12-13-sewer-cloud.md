<!--
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
-->

# Colored Sewer survey, 2026-12-13 UTC

User requested the existing Route Studio changes be committed locally with
a human verification note, then the RGB-D option in the same viewer.
Checkpoint 1e0fe543 has that note. No push. Raanak assets were excluded.
The new cloud work remains in the working tree.

Input /mnt/share/local/eph/clid-sim-dataset/route-studio/maps/sewer/1be2be1c8fa1f54756ab/
Output /mnt/share/local/eph/clid-sim-dataset/route-studio/clouds/1be2be1c8fa1f54756ab/
See run.txt, plan.json, checks.json, receipt.json, capture.log, fusion.log,
public/cloud.json and final.cjs there. Capture and fusion are independent
local jobs. The first directory holds the original occupancy grid. Only the
public tile directory is exposed to the cloud viewer.

Selected 1,777 spaced centers from components of at least 1 m² across all ten
bands. Six directions each, 10,662 native RGB-D transactions, 1,414 s including
startup. 960 × 600 calibrated left camera at 50% light, every fourth pixel in
each dimension retained, independently metered view colors. Saved axial
depth in mm. Undistortion, UE camera axes and known poses give world positions.
A depth-edge filter and 4 cm voxel centroid fusion produced 30,888,975 points
in 79 tiles plus 2,286,377 overview points. Public output totals 331,897,920
bytes. Navigator headings favor open space. This is a sampled reconstruction.
Occlusion, lighting seams, distant gaps and missing thin features are expected.
No production route approval, queueing or capture was performed.

All ten bands have a passing depth spot check. Each checks a sample of rays.
Tile byte counts and frame/index counts matched. Four scout tests passed.
Chromium loaded http://100.90.92.76:8782/?view=world with Unreal closed.
Verified the hall, top view, height colors, layer clipping and route replay.
Screenshots include inside-final.jpg, top-final.jpg and cut-final.jpg.
Free exploration is the default. The browser replay approximates the scene
and does not reproduce a native camera render. No human acceptance claimed.
