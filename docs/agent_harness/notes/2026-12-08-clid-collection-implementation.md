<!--
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
-->

# CLID simulator collection implementation

Date: **2026-12-08**. Repositories:
`/home/yashturkar/Workspace/spear` and `/home/yashturkar/Workspace/clid-dataset`.

Follow-up: [fresh GPU validation](2026-12-08-fresh-simulator-validation.md)
supersedes the initial GPU-blocked checkpoint below; five cases now pass.

## Authorization and decisions

The user authorized the agreed plan: reliable static sweeps and moving sequences
in the existing CLID formats; all installed maps in stages; taught and generated
routes; offline replay. They authorized the synthetic consumer profile in
clid-dataset and said no commits, with a reminder to cleanly commit later.
No branches were changed and neither repository was staged or committed.

## Implemented behavior

- Callback compaction updates the live index even on failure without rehashing
  prior scenes. Strict resume validates existing data once before Unreal,
  preserves damaged bytes/root state, reports paths, and recovers valid orphans.
  Startup/scene retries preserve cancellation. Ledger availability (18 maps) is
  independent of the stable three-map/500-scene legacy quotas and explicit quotas.
- Added Abandoned Room/Raanak source-map identities, with no runtime acceptance
  claimed. Outdoor floor/height checks work independently of ceiling enclosure.
  Disabled/offline W&B requires no SDK/authentication.
- Static export creates a separate schema-3 publication with copied pixels,
  synthetic IDs/provenance, calibration, splits, inventory-current audits, and
  index. Actual CLID schemas/auditor/strict loader verify it before publication.
  No missing sensor modalities or chunks are fabricated. Recorded splits are
  preserved; unassigned scenes stay train.
- Sequence checkpoints bind route, settings, calibration, dependencies, and
  source. Verified completed frames are reused; corrupted data fails; partial
  artifacts remain preserved; MCAP/video rebuild from saved pixels. Bag metadata
  uses resolved nonlinear intensity/gain. Per-session transaction and world-time
  evidence explicitly distinguishes engine restarts.
- CLID gains an explicit synthetic audit profile without weakening hardware
  defaults. It checks source hashes, indexed MCAP, saved pixels, synchronized
  timestamps, calibration, transforms, rig GT/velocities, and capture settings.
  Hardware processing rejects these already-indexed products before ROS startup.
- Automatic routes use locally seeded proposals, reflected navigation,
  elevation-preserving floor checks, and swept-rig clearance. They reject
  absent/disconnected/partial navigation rather than teleporting. Inputs and
  calibration are checked before launch. Both collection products use the same
  route format as controller teaching.
- Public wrappers expose `dataset plan/preflight/run/resume/export` and
  `sequence teach/generate/render`. The acceptance runner preserves commands,
  logs, configs, and an HTML report; checks compute/graphics ownership before
  every command; serializes runners; cleans up owned process groups; and checks
  exact frame counts and unchanged completed payloads after resume.

Commands and limits: [CLID simulator workflow](../../CLID_SIM_WORKFLOW.md).
No full-scale collection or asset import/cook was performed.

## Tests and independent review

Actual `spear-env` integration run: **270 passed**, no failures/errors/skips,
covering CLID collection/storage/export, sequence recovery, launcher, route
generation, acceptance guards, and shutdown. After final runner hardening,
**7 acceptance tests pass**, including orphan-child cleanup after a nonzero
parent exit and rejection of a short sequence when ten frames are required.

CLID consumer run: **37 passed**, no failures/errors/skips, covering synthetic
MCAP, unchanged hardware/processed behavior, loader, visualization, and audit CLI.
Source compiles; both diffs pass whitespace checks. Independent review covered
callback/resume correctness, navigation failure modes, ownership/cleanup,
checkpoint recovery, and producer/consumer compatibility; findings were fixed.

Logs:

- `/mnt/share/local/eph/clid-sim-dataset/acceptance/20261208073639Z/tests-spear.log`
- `/mnt/share/local/eph/clid-sim-dataset/acceptance/20261208073639Z/tests-clid-dataset.log`

Installed the missing `rich` dependency in `spear-env`; minimal capture/consumer
dependencies are documented. No ROS/Ouster installation was required.

## Existing-data integration evidence

Root: `/mnt/share/local/eph/clid-sim-dataset/acceptance/20261208073639Z`.

One saved full-resolution Cyberpunk Market scene was cloned into
`existing-scene-source/` and exported to `existing-scene-clid-export/`.
All **55 pairs / 110 arrays** pass the real loader/audit, with original pixels
preserved. `compatibility-example.json` records the source/result. Original
first-set root-manifest SHA256 remains
`5f9e8c430431c2a36af12df3d0f7bff5f518dd014d1ca4cea2cd64b4753c1302`.

`existing-sequence-example/` retains two real saved renderer frames from
`/mnt/share/local/eph/infinigen-worlds/_spear_capture_validation/sewer-v2-powercurve-replay-20260907/sequence`.
Actual new export/native audit passes 2 frames, 4 RAW images, and 3 video frames.
Independent CLID auditing passes all 10 indexed topics, bytes/calibration/timing/
transforms/GT and nonlinear **2177 cd at 50%** metadata. Its
`existing_data_receipt.json` records source paths/sizes/hashes;
`synthetic_profile_audit.json` records the consumer verdict. Original sequence
manifest SHA256 remains
`5f661fb5b008f4ac7077423982a9e215150aadd0ff03cbed01053d1f7a50b968`.

These verify existing-data export compatibility, not fresh capture, physical
calibration, or certification of the old data's visual quality.

## Fresh runtime gate and live report

Bounded acceptance was attempted with fresh configs. It stopped before Unreal
because Lightning GPU workloads are active (PIDs 3456548 and 262989), preserving
those processes. No fresh engine/nav/capture acceptance has passed. Prove the
five routed maps first, then extend per map; retain explicit failures instead
of treating source presence as runtime acceptance.

Viewer: **http://100.90.92.76:60517/**.
Durable session: `tmux attach -t spear-clid-acceptance-http`.
Log: `/mnt/share/local/eph/clid-sim-dataset/acceptance/20261208073639Z/http.log`.
It distinguishes blocked/planned work from existing-data checks and declares
display gamma/white level independently of RAW. HTTP checks pass for the HTML,
evidence JSON, and preview.

## Preserved state and next action

The first-set collection remains interrupted at 719/744 with matching config
identity; old pixels were not rewritten. Original scene assets and first-set
YAML remain preserved. Neither repository is staged.

When GPU capacity is available, run acceptance into a fresh directory, inspect
previews, test real interruption/resume, then expand map by map. New navigation
and capture checkpoints still need that live gate. Do not resume the old run or
start a large campaign implicitly. Remind the user to choose clean separate
Spear/clid-dataset commit scopes; committing is not yet authorized.
