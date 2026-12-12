<!--
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
-->

# Moving sequence automation and coefficient storage assessment

Date: **2026-12-12 UTC**. User asked whether scripts can generate 10–15
sequences without agents manually collecting/polling. They clarified moving
camera routes, **50 stereo pairs per sampled position**: 10 powers (10–100%)
× five exposures (250/1,000/4,000/16,667/66,667 µs), fixed 12 dB. They selected
fixed-time/frame-rate sampling rather than distance sampling. Exact FPS,
sequence duration/route length, and map allocation remain unspecified.

User then raised storage and asked to reuse Lightning's relightable coefficient
approach, specifically pointing to VSLAM-LAB's renderer. This note records an
assessment and proposal; no new collection or implementation was started.

## Baseline and inspected sources

Spear retained its previously dirty source/docs/untracked files and scene assets.
Only harness memory was updated during this assessment. No sibling repository,
native engine, SLAM job, inference process, data or current viewer was changed.

- `/home/yashturkar/Workspace/spear/examples/flashlight/generate_camera_route.py`:
  seeded automatic route generation, navigation/clearance checks and bounded
  attempts. Maps without usable navigation still need a valid existing route.
- `/home/yashturkar/Workspace/spear/examples/flashlight/render_stereo_sequence.py`:
  existing fixed-exposure/fixed-power sequence capture, frame checkpoint/resume,
  calibration and bag/video export. One pair per sampled trajectory timestamp,
  not a 50-state sweep or coefficient producer. No LLM calls in this renderer
  or the route generator.
- `/home/yashturkar/Workspace/spear/examples/flashlight/clid_sim_capture.py` and
  `/home/yashturkar/Workspace/spear/examples/flashlight/clid_sensor_response.py`:
  full fixed-pose captures and exposure-derived synthetic RGGB from linear
  parents. Existing exposure model is linear, clipped/rounded uint16; no
  exposure-time motion blur is established by those static sweeps.
- `/home/yashturkar/Workspace/spear/examples/flashlight/clid_sim_collect.py`:
  generic older collector can invoke `codex exec` per scene when assessment is
  enabled. Disabling assessment defers perception; its legacy `accept` label
  must not be equated with the newer campaign's actual visual acceptance.
  Its default capture recipe is not the requested 50-state moving product.
- `/home/yashturkar/Workspace/spear/examples/flashlight/clid_auto_pilot.py` and
  `/home/yashturkar/Workspace/spear/examples/flashlight/clid_scene_campaign.py`:
  capture is programmatic, but campaign quotas are hardcoded to 100/300, with
  explicit scout/stereo review requirements. These are not turnkey arbitrary
  10–15 moving-sequence batch runners.
- `/home/yashturkar/Workspace/lightning/oracle/ois_2d/coefficient_sequence.py`:
  reads complete timestamped exports with A/F/C1/C2, float32 packed RGGB, and
  power/reference-exposure calibration.
- `/home/yashturkar/Workspace/lightning/oracle/ois_2d/renderer.py`:
  calls the shared VSLAM renderer, requires a source bag for geometry, and uses
  the chosen camera's coefficient export. Does not implement a separate fit.
- `/home/yashturkar/Workspace/VSLAM-LAB/Utilities/clid_renderer.py`:
  current reader requires each A/F/C1/C2 map to be float32 `[4,400,640]`,
  quantizes to FP16 in memory, and produces 1280×800 CFA/display images before
  stereo rectification. Each eye has its own four arrays.

## Verified renderer equation and compatibility limits

For each CFA site:

`H(q) = A + q*F + q*(1-q)*C1 + q*(1-q)*(2*q-1)*C2`.

`q` is effective light in [0,1], interpolated from commanded fractional light
using export calibration. Multiply H by `2^EV`, where
`EV = log2(exposure_us/reference_exposure_us)`, then clip to [0,1], apply each
site's calibrated Bayer response exponent, and round ×65535 to uint16. A/F/C
maps are pre-response normalized CFA signal components, not gamma/display RGB.

Direct simulator exports need truthful synthetic response/power calibration,
geometry/source metadata, timestamps and integrity bindings. Copying the real
IllumiNet response calibration onto synthetic parents is not justified. The
four-map polynomial may approximate renderer responses: verify direct simulator
captures at held-out powers/exposures before claiming parity. A two-anchor
ambient+flash representation with zero C1/C2 is only a possible optimization
after linear-light validation, not an adopted or verified exact method.

Lightning's default 50-state grid uses 10 powers × EV [-2,-1,0,1,2] around
4 ms (1/2/4/8/16 ms), which differs from the user's explicitly confirmed five
wide exposures. Preserve that distinction in any future export/runner config.

## Storage arithmetic, not measured compression

At the current shared renderer's **1280×800** geometry, per stereo timestamp:

- 50 uint16 stereo pairs: 204,800,000 bytes = 195.3125 MiB.
- Four float32 coefficient maps per eye: 32,768,000 bytes = 31.25 MiB,
  **6.25× less** than all 50 pairs.
- Hypothetical two float32 basis maps per eye: 16,384,000 bytes = 15.625 MiB;
  not the current four-map storage contract and not yet validated.

Example only: 60 seconds × 10 Hz = 600 timestamps gives 114.441 GiB of expanded
50-state image payload versus 18.311 GiB of four-map coefficient payload.
For 15 such sequences: 1,716.614 GiB versus 274.658 GiB. These exclude reference
images/bag, poses/calibration, optional depth/flow, QA and filesystem overhead;
lossless archive compression is data dependent. FPS and duration have not been
chosen. Full-resolution 1920×1200 four-map equivalents would use 41.199 GiB
per hypothetical 60-second/10-Hz sequence and require a geometry adaptation;
the current shared reader rejects that shape.

## Proposed next implementation

Use a resumable, non-LLM batch runner that samples saved routes at configured
timestamps, creates a relightable stereo representation, records camera poses
and source calibration, and exposes the 50 settings through the existing shared
renderer. Retain a bounded set of direct sweep references for parity validation
instead of materializing every state's images at every trajectory timestamp.
Reference capture count and polynomial-fit adequacy still need measurement.
No claim of instantaneous physical 50-exposure acquisition or motion blur.

## Checks and unresolved work

Read-only source inspection and exact byte arithmetic completed. The public
route-generation CLI passed `--dry-run` with a fresh `/tmp` route filename;
it did not create the file or launch Unreal. Historical December 8 sequence
and interruption/resume validation was read as historical evidence, not rerun.
No native capture, coefficient fit/inference, parity test or SLAM was run.

Next: agree exact FPS, duration and maps if proceeding with implementation;
implement and validate the simulator-to-coefficient adapter and batch interface
before any 10–15-sequence production run. Existing accepted 300 scenes and the
current viewer remain preserved.
