<!-- Copyright (c) 2025 The SPEAR Development Team -->
<!-- Copyright (c) 2022 Intel -->

# Independent route proposal and component collection tools

Date:2026-12-12 UTC. User explicitly requested implementation of the revised
plan: propose exploration routes, optional inspection, then an independent
collector that only follows supplied routes. No fixed15 count or5/map quotas.
Default60s/10Hz/0.5m/s/1m remains configurable. User accepts the component
approach for this pipeline; preserve measured Mall reconstruction errors rather
than calling the representation mathematically perfect.

Baseline: existing dirty tracked/untracked source/docs/tests/assets preserved.
No commit/push, existing dataset mutation, viewer restart, native capture,
SLAM, inference or batch collection occurred. VSLAM/Lightning source unchanged.

## Implemented

Canonical source:
/home/yashturkar/Workspace/spear/examples/flashlight/component_sequence_pipeline.py
/home/yashturkar/Workspace/spear/examples/flashlight/spear_component_sequence.py

Documentation and exact commands:
/home/yashturkar/Workspace/spear/docs/COMPONENT_SEQUENCES.md

Commands:plan/propose/collect/resume/audit/status. Proposals use seeded
navigation with supported-floor graph fallback, swept edges, smoothing
revalidation, bounded turn rate and content/novel-cell ranking. Reports contain
world-XY traces and scene previews; optional inspection has no approval gate.
Collector accepts explicit route lists and never replans/substitutes routes.
It verifies route/map/rig/native/source identities, checks runtime map and
clearance, and records per-engine session boundaries. Existing Unreal processes
block startup; nothing is killed. These tools serialize native ownership through
/tmp/spear-component-native-writer.lock.

Collection persists four normalized CFA components per eye, direct P50/4ms/12dB
RAW, stereo depth/masks/depth-derived camera surface normals, requested/actual
poses, light transforms, calibration and ROS metric ground truth/velocities.
Geometry uses native calibrated SCS_SceneDepth/R32f and collision-ray checks;
normals are geometric derivatives, not GBuffer material normals. Depth validity
is limited to0..20m, with discontinuities masked. Captures use8 samples/2x,
64off warmups and the tested four-anchor model; motion blur remains disabled.
QA first/middle/final positions retain anchors and held-out P10/P50/P90 with
RAW PSNR and960x600 display PSNR/SSIM. No new acceptance threshold is invented.

Payload validation precedes atomic fsynced stereo-position commits. Resume
preserves orphan/staging directories, rejects changed identities/corruption and
skips verified prefixes. A completed resume opens no runtime. Limits bound
wall time/output/free space at position boundaries; startup/RPC operations retain
their own existing bounded timeouts. No instantaneous hard cutoff mid-GPU call
is claimed. ComponentSequence loads native shapes and renders with unchanged
shared VSLAM functions directly, without hardware bag/IllumiNet release identity.
This is an explicit simulator adapter, not automatic import into the legacy
Lightning suite CLI.

## Verification

7 new pipeline tests pass: exact route cadence and collision rejection; route
checksum/tampering; depth-plane normal orientation; payload/unit-normal checks;
blocked floor-graph edges; native bag-free rendering and corruption; interruption,
unchanged prefix resume and no-runtime completed resume.11 existing route tests
and4 reconstruction math tests pass:22 total. CLI plan prints estimates without
opening runtime or creating output. `git diff --check` passes.

The mcap/mcap-ros2-support/scikit-image dependencies were installed into
/home/yashturkar/miniconda3/envs/spear-env
because the shared renderer imports MCAP helpers and QA uses SSIM. Existing
shared renderer source was deliberately left unchanged to preserve active users.

Durable logs, dependency installation logs and source hashes:
/mnt/share/local/eph/clid-sim-dataset/experiments/component-pipeline-implementation-20261212T0435Z

## Limits and next step

Unreal-backed proposal, floor scanning, stereo geometry capture and component
collection are implemented but NOT natively smoke-tested in this task. Passing
mock/unit checks is not runtime acceptance. Before production, explicitly run
one bounded short proposal/collection, inspect geometry and QA, and verify a real
interruption/resume. Do not start a batch merely because the tools now exist.

The previously proposed top-level output parent
/mnt/share/local/eph/clid-sim-sequences
is not writable by this OS user; documentation instead uses the existing writable
/mnt/share/local/eph/clid-sim-dataset/sequences
without modifying parent permissions.
