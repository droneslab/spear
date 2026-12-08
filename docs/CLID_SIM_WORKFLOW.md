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

## Current evidence and remaining runtime checks

Fresh source-editor checks passed on Sewer, Museum, Shopping Mall, Home Interior,
and an automatically generated Apartment route: full static sweeps and ten moving
frames compatible with CLID. Apartment was interrupted after three frames and
resumed to ten with unchanged prefix arrays/checkpoints. Market remains blocked
by a corrupt source texture and unsafe old route poses. Other registered maps
still need their own readiness checks.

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
for paths and measurements. The old 744-scene run is untouched. Leave both
repositories uncommitted until clean scopes are chosen.
