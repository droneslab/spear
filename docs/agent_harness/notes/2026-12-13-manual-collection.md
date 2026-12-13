<!--
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
-->

# Manual collection and explorer

2026-12-13 UTC. Existing edits after 1e0fe543 preserved. No commit or push.
User requested persistent duplicate detection, explicit batch start, progress,
sequence relighting, and 3D review. Manual SSH startup remains unchanged.

Settings /mnt/share/local/eph/clid-sim-dataset/route-studio/studio.json
Registry /mnt/share/local/eph/clid-sim-dataset/route-studio/studio.sqlite3
Read-only catalog found 73 route records and 18 geometry matches, including
the legacy Sewer capture. Existing records remain intact. An automatic seed
is recorded on each new generation unless supplied. Defaults are 85 percent
mutual coverage within 0.5 m using path-length resampling in world XYZ.
Batch reservations, duplicate checks and route state changes are transactional.
Start in Collect only. One detached managed tmux capture per sequence,
with sequential execution, saved positions, independent audit and pause controls.

Live viewer http://100.90.92.76:8782/?view=sequences
Original sequence /mnt/share/local/eph/clid-sim-dataset/sequences/three-60s-20261212T0454Z/captures/sewer
The legacy verifier used sorted JSON with standard spacing. Current manifests
use compact canonical JSON. The viewer matches the recorded semantic audit
digest and checks accessed artifacts. Relighting uses the VSLAM-LAB renderer
at source resolution and displays 960 × 600 per eye. Rendering is on demand.

Evidence /mnt/share/local/eph/clid-sim-dataset/route-studio/runs/manual-collection-20261213/
check.cjs used real sequence data and intercepted only batch actions with
browser fixtures. review.cjs verified synchronized 3D and frame 301 at 30 s,
without an MP4 request or any POST. Sequence frame 300 at 100 percent light
and 16,667 µs, depth and responsive layout passed. All five modalities opened.
Seven API tests, six CLI tests and two detached job tests passed, including
a real tmux session running a stub pipeline. The production launch command
was dry-run only. Live job count for collection remained zero. No new
sequence, user approval or full production throughput benchmark was created.
