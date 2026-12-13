<!--
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
-->

# CLID simulator collection

Spear supports fixed-pose light/exposure sweeps and offline stereo trajectory
replay. Both consume the same saved camera route, recorded with a controller or
generated from navigation. The environment ledger lists 18 local source maps;
source presence does not establish runtime or capture acceptance.

## Start with bounded acceptance

From `/home/yashturkar/Workspace/spear`, use `spear-env` with the capture extras
(`python -m pip install -e './python[capture]'` when installing this checkout).
The patched source UE 5.5.4 editor and calibrated rig paths are already configured
for this machine. Camera geometry follows the supplied rig; synthetic pixels
are not calibrated native FLIR measurements.

```bash
PYTHONPATH=python /home/yashturkar/miniconda3/envs/spear-env/bin/python examples/flashlight/clid_sim_acceptance.py --output-dir /mnt/share/local/eph/clid-sim-dataset/acceptance/NEW_RUN --execute
```

Choose a fresh `NEW_RUN` directory. Without `--execute`, this writes a plan and
local HTML report. Runtime mode checks GPU ownership before each command and
serializes these validation runners. It preserves other compute/graphics jobs;
an occupied GPU produces a blocked report. No workload is stopped to make room.
For a verified idle resident viewer, `--allow-idle-gpu-pid PID` records a narrowly
bound exception; its command hash and process start identity must still match.

Defaults cover Sewer, Cyberpunk Market, Museum, Shopping Mall, and Home Interior:
one complete static scene and ten sequence frames each, with fresh outputs and
explicit 600-second command deadlines. Static and sequence resume must preserve
completed payload hashes. Use `--all` for all registered maps, or
`--environments museum home_interior` for a subset. Maps lacking routes use
bounded automatic generation and report an actionable failure if navigation
cannot produce a safe route. A stage passes only after export and audits; visual
acceptance remains a separate review of the previews.

Coarse 2 m proposals can miss safe points on a useful taught route. A fresh
Home pilot succeeded with `pose_source.candidate_triggers.distance_m: 0.25`
and the same physical gates. The acceptance CLI exposes this as
`--environments home_interior --proposal-distance-m 0.25`.
Choose a fresh collection ID when changing selection
settings. Sequence acceptance copies a moving interval after the accepted static
pose and records its original hash/time offset; idle startup frames do not qualify.

## Choose or create a route

For smooth component sequences with a web map, route proposals, video preview,
explicit approval and a managed collection queue, use [Route Studio](ROUTE_STUDIO.md).
Start it over SSH with `/home/yashturkar/Workspace/spear/tools/spear-run sequence studio`.

```bash
tools/spear-run sequence teach museum --path-file /absolute/local/museum-taught.json
tools/spear-run sequence generate museum --path-file /absolute/local/museum-auto.json --length-m 10 --speed-mps 0.5 --camera-height-m 1 --seed 0
```

Teaching uses the controller in the source-editor game. Generation samples seeded
candidates, projects onto navigation, connects only complete valid paths, follows
floor elevation, and sweeps a calibrated rig bounding sphere for clearance. It
does not save map assets, teleport between disconnected regions, or promise full
map coverage. Default budget: 256 proposals and 120 seconds. A map without usable
navigation needs a taught route or navigation repair. Saved route locations are
Unreal centimeters; generation length/height are meters and speed is m/s.

## Static sweeps and CLID export

Use the acceptance-generated `collection.yaml` as a complete local template, or
adapt the existing recorded-path collection config. Set explicit per-environment
scene counts and route filenames. Counts may differ between environments.

```bash
tools/spear-run dataset plan --config /absolute/local/collection.yaml
tools/spear-run dataset run --config /absolute/local/collection.yaml
tools/spear-run dataset resume --config /absolute/local/collection.yaml
tools/spear-run dataset export --input /absolute/local/captures/runs/COLLECTION_ID --output /absolute/local/NEW_CLID_EXPORT
```

Production defaults: 1920×1200 little-endian uint16 RGGB, left/right, powers
0–100% by 10%, exposures 1/2/4/8/16 ms, declared gain 12 dB, 8 integration samples,
render scale 2. This yields 55 stereo pairs / 110 arrays per scene. Gain is capture
configuration provenance, not a claim of certified analog sensor response.
Indoor enclosure is a separate gate; floor/height and rig clearance can operate
in outdoor maps without requiring a ceiling.

The export copies pixel arrays unchanged into a fresh schema-3 CLID publication,
writes matching `*_metadata.json`, calibration, index, splits, and persisted CLID
audits, and checks the existing strict `clid_dataset.ClidDataset` loader before
publishing atomically. Existing captures remain unchanged. Recorded route splits
are preserved; unassigned scenes default to train. Unavailable hardware modalities
are disabled, and sensor chunk data stays empty rather than fabricated.

Disabled/offline W&B modes require no authentication. `assessment.enabled: false`
defers perceptual review; successful file integrity is not visual acceptance.

## Bounded automatic scene pilot: 100 of 1,000

[`clid_auto_pilot.py`](../examples/flashlight/clid_auto_pilot.py) discovers
independent fixed locations across Sewer, Museum and Mall without requiring a
taught route or usable navigation. One location counts once; alternative headings
do not increase the count. The current pilot is bounded to **34/33/33 scenes**,
at **1 m camera height**, and stops at 100. The remaining 900 need a later
instruction. Follow [L1](agent_harness/L1.md) for the active worker and live
state; do not start a second Unreal/capture worker on the same run.

Current run root is
`/mnt/share/local/eph/clid-sim-dataset/runs/auto-scenes-100-pilot-20261209T001045Z`.
Its `pilot-config.json` freezes the real-reference profile, rig, exact quotas,
settings and resource limits. Discovery catalogs are already selected for this
run. For a different campaign, use a fresh local run directory and unique
`campaign_id`; keep the reference NAS read-only.

This benchmark is **complete**: 100 visually accepted scenes, a clean full
native audit, 2,400 exact sampled derivative checks, and a published CLID export
verified by a fresh strict consumer at its final path. Use `clid-export/` under
the run root. It contains 22,000 stereo pairs / 44,000 arrays, with 89 train,
6 validation and 5 test scenes. The remaining 900 have not started.

This profile explicitly selects exposures **250/1,000/4,000/16,667/66,667 µs**,
gains **0/6/12/18 dB**, 11 powers from 0–100%, one repeat and both eyes:
**220 stereo pairs / 440 uint16 RGGB arrays per location**. Production remains
1920×1200, eight integration samples and 2× rendering. Optional explicit gains
leave the legacy single-gain 55-pair default unchanged. Exposure scaling and
the empirical relative-gain response are declared synthetic approximations;
these are not native FLIR acquisitions.

The current-light V2 recipe keeps Lumen GI/reflections and hardware tracing,
with these capture-only overrides verified at runtime:

```text
r.LumenScene.Lighting.ForceLightingUpdate = 1
r.LumenScene.Radiosity.Temporal = 0
r.Lumen.ScreenProbeGather.Temporal = 0
r.Lumen.Reflections.Temporal = 0
r.Lumen.ScreenProbeGather.ScreenTraces = 0
r.Lumen.Reflections.ScreenTraces = 0
```

The original acquisition generation uses **eight actual beacon-off stereo
captures** after main-view warmup and before canonical P0. The first 73 passing
scenes retain that exact provenance. Mall startup tests subsequently showed
ambient GI convergence at some locations, so the final 27 use the explicit
`mall_warm64_v1` generation with **64 actual off captures**. The base config,
73 scene manifests and their reviews remain immutable; only orchestration and
warmup changed. Optics, renderer flags, eight-sample integration, grid, gain
response and all temporal thresholds remain identical. One unstable probe
location still failed after 128 captures and remains excluded. Longer warmup
does not waive per-scene qualification.

End-off QA discards five off captures and averages eight
more; its two retained FP16 parents are outside the scheduled 220 pairs.
The temporal gate measures unclipped equivalent DN at 4 ms/12 dB, separately
from visual review or physical calibration. All three V2 map preflights and the
final 100-scene collection passed their required checks.
The earlier three V1 engineering sweeps are archived and do not count.

The following is a recovery command, used only after an existing owner has
stopped. The current run is already complete; use its published export.
The explicit continuation receipt binds the preserved prefix and the new source
freeze. `--limit 100` resumes toward the same 34/33/33 totals; it does not add
another 100. Do not repeat discovery for this run. Fresh campaigns need their
own config/root, source freeze and three-map preflight before bulk capture.

```bash
pilot_python=/home/yashturkar/miniconda3/envs/spear-env/bin/python
pilot_config=/mnt/share/local/eph/clid-sim-dataset/runs/auto-scenes-100-pilot-20261209T001045Z/pilot-config.json
pilot_continuation=/mnt/share/local/eph/clid-sim-dataset/runs/auto-scenes-100-pilot-20261209T001045Z/mall-warm64-continuation.json
"$pilot_python" examples/flashlight/clid_auto_pilot.py --config "$pilot_config" --continuation "$pilot_continuation" --phase capture --environments shopping_mall_scene --limit 100
```

Each power commits immutable calibrated stereo FP16 parents before deriving its
20 exposure/gain combinations. A spawned CPU writer overlaps encoding with the
single GPU owner, with at most two powers in flight; it joins before QA and
scene publication. Resume verifies saved parents and arrays before reuse.
Missing derivatives can be regenerated from committed parents. Corruption or
changed source/rig/config fails closed. If missing powers require a new engine
whose frozen world time cannot match, preserve/quarantine the partial scene and
use a qualified replacement; cross-engine continuation is not guaranteed.
For the warmup continuation, interrupted partial acquisitions are preserved in
quarantine before selecting a replacement. Old engine-local warmup evidence
cannot authorize skipping actual warmup in a new engine.

Source/config/map/native identities are pinned in `capture-input-freeze.json`
and the source snapshot. The added generation has its own
`capture-input-freeze-mall_warm64_v1.json` and source snapshot; it never replaces
the original freeze. Keep those inputs unchanged during capture. Inspect
`progress.json`, `pilot-state.json`, scene QA and the current viewer at
**http://100.90.92.76:8781/**. Only qualified scenes with an explicit visual-review
receipt count as accepted. `visual-review.json` must contain the current
`config_sha256`, `accepted_scene_ids`, and a `scene_manifest_sha256` mapping from
each accepted ID to its exact final `scene.json` SHA256. Viewed previews alone
do not accept scenes; stale receipts cannot approve changed data.

```bash
# Audit without publishing, or use export directly when all 100 are accepted.
"$pilot_python" examples/flashlight/clid_auto_pilot.py --config "$pilot_config" --continuation "$pilot_continuation" --phase audit
# Export includes the required strict audit; a separate audit immediately before it is unnecessary.
"$pilot_python" examples/flashlight/clid_auto_pilot.py --config "$pilot_config" --continuation "$pilot_continuation" --phase export
```

Export requires 100 qualified and visually reviewed scenes. It publishes
`clid-export/` with unchanged RAW arrays, the real 220-pair schedule in CLID
schema 3, and actual consumer/auditor verification. Source data, parents,
quarantine, measurements and receipts remain under the run root. See the
[pilot evidence and limits](agent_harness/notes/2026-12-08-reusable-100-scene-pilot.md)
and [real-reference profile](agent_harness/notes/2026-12-08-real-reference-profile.md)
for provenance; ZED-based distance matching remains an unaligned scene proxy.
The publication includes `docs/SPEAR_BENCHMARK_QA.md`, the SHA-bound external
`visual-review.json`, and `final-completion-receipt.json`. These explain later
visual acceptance without rewriting immutable capture-time scene metadata.

## Moving sequences

```bash
tools/spear-run sequence render --path-file /absolute/local/museum-taught.json --output-dir /absolute/local/NEW_SEQUENCE --matched-beacon --texture-ready
tools/spear-run sequence render --path-file /absolute/local/museum-taught.json --output-dir /absolute/local/NEW_SEQUENCE --matched-beacon --texture-ready --resume
/home/yashturkar/miniconda3/envs/spear-env/bin/python /home/yashturkar/Workspace/clid-dataset/scripts/sequence-audit.py /absolute/local/NEW_SEQUENCE --profile synthetic
```

Defaults: 10 Hz taught-trajectory time, fixed 4 ms, 50% light, declared 12 dB.
Rendering can be slower than real time. Scene animation is frozen within each
capture session; resumed sessions explicitly record that engine animation and
renderer history may reset. These frames do not simulate exposure-time motion
blur. `--max-frames 10` is an explicitly recorded diagnostic truncation.

Each completed frame is checkpointed. Resume verifies route/settings/calibration/
source identity and saved pixels before skipping those frames. Corrupt data fails
with its path. Partial uncommitted artifacts are preserved, and indexed MCAP/video
can be rebuilt from verified saved frames. A completed resume launches no engine.
Legacy sequences without checkpoints can use `finalize_saved_stereo_sequence.py`
for saved-pixel export recovery; they cannot gain capture-resume evidence retroactively.

CLID's explicit synthetic profile checks camera bytes, timestamps, calibration,
transforms, simulator ground truth, and resolved light settings. The ordinary
hardware profiles retain their lidar/robot/PTP requirements. Synthetic bags are
already indexed and bypass the hardware processor; no hardware sensor streams
are invented. Ground truth describes the simulated rig, not Spot or lidar odometry.

## Historical validation and remaining runtime checks

Fresh source-editor checks passed on Sewer, Museum, Shopping Mall, Home Interior,
and an automatically generated Apartment route: full static sweeps and ten moving
frames compatible with CLID. Apartment was interrupted after three frames and
resumed to ten with unchanged prefix arrays/checkpoints. Market remains blocked
by a corrupt source texture and unsafe old route poses. Other registered maps
still need their own readiness checks.
Those earlier capture payloads were subsequently deleted under the approved
cleanup; retained receipts record the historical checks. The bounded pilot
above uses fresh collection IDs and new outputs.

The deployed SpServices plugin initially predated the existing WorkQueue fix.
Rebuild the source plugin after changing native code:

```bash
/home/yashturkar/UnrealEngine-5.5.4-source/Engine/Build/BatchFiles/Linux/Build.sh SpearSimEditor Linux Development "$PWD/cpp/unreal_projects/SpearSim/SpearSim.uproject" -Module=SpServices -MaxParallelActions=12 -WaitMutex -NoHotReload
```

Acceptance checks native crash logs as well as Python exit status. Keep source,
settings, and calibration frozen during sequence capture/resume. Technical success
does not approve every exposure for training: close bright views in Home and
Apartment clip heavily at 50%/4 ms, while shorter brackets clip much less. The
viewer records this without changing RAW or hiding it with display normalization.

See [L1](agent_harness/L1.md) and the
[fresh validation record](agent_harness/notes/2026-12-08-fresh-simulator-validation.md)
for paths and measurements. The former 744-scene captured outputs were removed;
their original input routes/configs remain. Spear checkpoint `56174425` is
committed locally; the newer pilot changes and sibling CLID changes remain
uncommitted. Commit/push require a new explicit instruction.
