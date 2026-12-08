# CLID simulation static dataset

For the current end-to-end commands, CLID export, automatic routes, and moving
sequences, see [CLID simulator workflow](CLID_SIM_WORKFLOW.md).

The resumable capture driver is `examples/flashlight/clid_sim_capture.py`.
It writes renderer-derived synthetic RGGB `uint16` arrays; these are not native
FLIR RAW and no ZED/LiDAR records are fabricated.

Safe checks and the five-scene gate:

```bash
PYTHONPATH=python python examples/flashlight/clid_sim_capture.py plan --pilot
PYTHONPATH=python python examples/flashlight/clid_sim_capture.py preflight --dry-run
PYTHONPATH=python python examples/flashlight/clid_sim_capture.py preflight
PYTHONPATH=python python examples/flashlight/clid_sim_capture.py capture --pilot
PYTHONPATH=python python examples/flashlight/clid_sim_capture.py capture --qa
PYTHONPATH=python python examples/flashlight/clid_sim_capture.py qa-review
PYTHONPATH=python python examples/flashlight/clid_sim_capture.py qa-review-set sewer/sewer-scene-000001 --status accepted --reason "reviewed"
PYTHONPATH=python python examples/flashlight/clid_sim_capture.py audit
```

The pilot is exactly two Sewerage scenes, two Museum Demo scenes, and one
Shopping Mall Scene scene. The QA stage expands that to 17/17/16 (50 total).
Production is gated on a complete pilot and QA manifest phase and then expands
to 167/167/166 (500 total). It uses `/mnt/share/local/eph/clid-sim-dataset` by
default, 1920x1200 stereo, render scale 2, eight fixed-pose scene-linear mean
samples, 11 beacon powers (0–100% in 10% steps), and five exposures
(1/2/4/8/16 ms at 12 dB). Runtime environment lights are scaled to 0.5 and
the matched 60-degree beacon is enabled.

The world-bounds fallback has an interior acceptance gate. A candidate is
accepted only when its 100 cm camera center has a downward-facing ceiling hit
20–1200 cm above it, all eight horizontal rays keep at least 30 cm clearance,
and the 12 m rays show either an opposing enclosure pair or at least three
enclosure hits (with at least two hits required in all cases). New scene
manifests record floor, ceiling, and horizontal trace evidence under the
`spear.interior_pose_acceptance.v1` contract. Scenes captured before this gate
remain readable but are reported as `legacy_unverified`; they are not
retroactively certified.

After the pilot is visually accepted, run QA and inspect its 50 scenes:

```bash
PYTHONPATH=python python examples/flashlight/clid_sim_capture.py capture --qa
```

After QA is accepted, the bounded full run is:

```bash
PYTHONPATH=python python examples/flashlight/clid_sim_capture.py capture --production
```

Legacy production requires 350 GiB free after projected capture and safety space;
the former fixed 300 GiB cap has been removed. Configured collections additionally
enforce their own minimum free space and maximum run size. The legacy driver
runs at most ten scenes per Unreal instance, retries a failed scene once,
and leaves atomic `.in_progress` scene directories for resumption. The viewer
is explicit and read-only:

```bash
PYTHONPATH=python python examples/flashlight/clid_sim_capture.py viewer --bind 127.0.0.1 --port 8778
```
# Recorded-path pose collection

The config-driven collector supports both the legacy random floor-backed pose
source and deterministic recorded paths. Existing configs require no changes;
omitting `pose_source` is equivalent to `pose_source: {mode: random}`.

Use
`examples/flashlight/configs/clid_sim_recorded_path_pilot.yaml` as the bounded
pilot template. Recorded paths use the existing
`spear.teleop_camera_path` 1.0.0 document written by `path_recording.py`.
Relative path filenames are resolved relative to the collection config.

In `recorded_paths` mode, the collector validates the path and authoritative
map identity, hashes the untouched source bytes, interpolates every crossed path
arc-length or heading threshold (including sparse-segment overshoot), records
runtime floor/height/rig/stereo-near-plane/beacon/segment/enclosure gate outcomes,
and performs seeded stratified farthest-point selection. The collision-ray
extractor records depth/enclosure/geometry/material-identity proxy provenance in
the same live map frame used for capture. Missing runtime descriptor values
are recorded under `unavailable`; material or semantic values are never
inferred when the extractor cannot provide them. A dense recorded-keyframe
descriptor pass adds candidates when measured depth, enclosure, material,
texture, or saturation-risk thresholds change, even without a source annotation.
Stereo clearance traces the calibrated origin, center, and four near-plane
corners for each eye. Beacon clearance traces the calibrated light midpoint plus
a configurable center-and-footprint ray bundle over the required near distance.
Side orientations are only
created when the runtime extractor identifies distinct coverage, then are gated,
re-extracted, and diversity-suppressed. Target-facing views require a reliable
runtime target location; otherwise their status is explicitly unavailable.

Selection artifacts are written beneath
`runs/<collection_id>/pose_selection/<environment>/`:

- `candidate_ledger.json` contains accepted, rejected, and repaired records
  with gate names and reasons.
- `pose_selection.json` contains path/environment identities and hashes,
  source indices and distances, descriptors and unavailable fields, selector
  version/seed/thresholds, pose hashes, split assignments, and suppression
  reasons.
- `coverage_report.json`, `trajectory_keyframes.svg`, `selected_pose_contact_sheet.jpg`, and
  `contact_sheet_report.json` provide split-specific distributions, deterministic
  random/fixed-distance nearest-neighbor baselines, a top-down route/keyframe view,
  and an image contact sheet. Scene previews are embedded only when their recorded
  pose hash exactly matches the selected pose; interpolated and orientation-augmented
  poses receive an explicit unavailable placeholder unless captured at that exact pose.
  Split-leakage reporting separately attributes source-path, spatial-cell,
  approximate-orientation, exact-pose, distance, and descriptor overlap.
  Rig clearance uses engine sphere sweeps over all edges between the calibrated
  stereo and midpoint light/body anchors, conservatively covering the continuous
  capsule volume between anchors. Surface-normal variation is computed only from
  at least two finite runtime-provided hit normals, while semantic configuration is
  explicitly unavailable without a supported classifier.

All poses in one configured environment batch share one Unreal runtime and one
stereo session. Startup warmup occurs once; each pose then receives bounded
warmup, the unchanged 11-level × 8-sample × 5-exposure × stereo sweep, atomic
finalization, manifest flush, strict audit, Luna assessment, and W&B logging.
Only a failed scene is retried. A failed runtime health probe closes and replaces
the runtime; authoritative completed manifests are reconciled before retry so
completed environment/map/route/pose-qualified keys are not resubmitted. Arrays
are written and released per scene rather than accumulated across the batch.
Resume replaces the completion-key set from authoritative accepted scene
manifests and rejects route or selected-qualified-identity drift.

Recorded-path targets can use one scalar shared by all configured environments
or an environment-to-count mapping that exactly matches their configured quotas.
The batch size, rather than the total target, is bounded to 1–10 scenes.
Route assignments can use a declared default split; all orientations from a
route remain in that split. Production integration samples/render scale are
8 and 2; the explicit `fast_smoke` profile uses 2 and 1 and does not establish
production quality. The schedule remains exactly 11 levels × 5 derived exposures × 2 eyes
= 110 arrays. Luna rejection consumes a bounded attempt and selects the next
eligible candidate; completion is written only after strict audit and exact
accepted target counts. Random-mode configuration remains independently tunable.

The run and scene manifests contain only measured timings. Depending on the
available boundary, these can include `launch_setup`,
`pose_load_generation_validation`, `pose_generation_validation`, `warmup`,
`render_readback`, `encode_write`, `audit`, `luna`, `wandb`, and `shutdown`;
an unavailable measurement is omitted rather than reported as zero.

Routes must be assigned wholly to `train`, `validation`, or `test`. The split
guard rejects a route or source-keyframe family whose derived orientations
cross splits and reports cross-split spatial, exact-pose, and descriptor overlap.
Selected poses and every capturable replacement receive and validate the frozen
route split. The selection record freezes route assignments, source hashes, and
the exact qualified completion-key/pose-hash/split identities. Pose preparation
timing is retained in run timing records, submitted-batch evidence, scene
provenance, and assessment events.

Resume strictly validates existing complete scenes once before launching Unreal;
corrupt or missing artifacts fail with their paths and remain untouched. New
scenes are audited incrementally, and finalization performs a full strict audit.
Rejected-scene compaction updates the live index without rehashing all prior
scenes. Ctrl+C propagates through startup and scene retries after cleanup.

Available environments come from the environment ledger; adding an available
map does not alter legacy pilot/QA/production quotas. Additional maps use explicit
config-driven targets. `wandb.mode: disabled` needs no SDK/authentication;
`offline` stores events locally without authentication. Online mode retains its
configured authentication requirements. Visual assessment is independently opt-in.
