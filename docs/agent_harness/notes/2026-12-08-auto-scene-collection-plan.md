<!--
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
-->

# Automatic scene collection: proposed 1,000-location pipeline

Date: 2026-12-08. **Plan only; implementation and collection are not authorized
by this request.** Scope: Sewer, Museum and Mall. Interpret one scene as one
unique fixed rig location and viewing direction, with the complete light /
exposure / gain sweep. Camera movement between locations is discovery, not a
recorded moving sequence. Repeated yaw at one point does not increase the
location count.

## Verified reference and current gaps

Reference: `/mnt/share/nas/eph/clid-v2-dataset`, read-only. A bounded inventory
found 258 scenes in 19 groups, 250 complete manifests and **249 complete scenes
with healthy stored audits**. These are provisional reference candidates: the
stored audits' full file-inventory fingerprints have not been refreshed.
All 258 manifests specify the same schedule:

| Dimension | Full sweep |
| --- | --- |
| Light | 0–100%, steps of 10% |
| Exposure | 250, 1,000, 4,000, 16,667, 66,667 µs |
| Gain | 0, 6, 12, 18 dB |
| Eyes / repeats | Left and right / one |
| Result | **220 stereo pairs / 440 arrays per location** |

Four real NPY headers and corresponding metadata confirmed 1920×1200 uint16
BayerRG16, with commanded and measured gain recorded. The current simulator
instead uses 1/2/4/8/16 ms, one metadata-only 12 dB gain, and 55 pairs. Gain is
currently absent from pixel synthesis and coordinate identity.

Across the 249 provisional references, per-scene median ZED depth has
q10 / q50 / q90 = **1.879 / 2.847 / 4.536 m**, range 0.814–6.012 m.
Median valid-depth coverage is 81.2%. Nine deterministically selected depth maps
were freshly read, totaling 74.65 MB; they demonstrate that center range alone
does not describe foreground occupancy or clutter. Depth near 20 m is censored;
minimum values near 0.2 m need validity/noise handling.

ZED intrinsics and ZED-to-FLIR extrinsics were not found in inspected metadata
or the supplied FLIR-only rig. Use these depth statistics as a **provisional
scene-distance proxy**, with lower confidence for field-of-view differences.
Do not call them FLIR-aligned depth, radial range, or measured camera height.
Calibrated alignment is an enhancement, not a prerequisite for useful proxy
matching.

Durable evidence:
`/home/yashturkar/Workspace/reports/spear-scene-pipeline-plan-20261208/real-reference-profile.json`.
SHA256: `4e564b62d881096373ab3ca925d9e94f6d8db410d45ad9144ed9789947eed461`.
The accompanying `planning-evidence.json` records scope and storage arithmetic.

## 1. Freeze a real-data target profile

- Refresh eligibility with an inventory-only audit check, excluding incomplete
  or unhealthy scenes. Read each eligible ZED map once (about 2.07 GB for 249)
  and a bounded selection of FLIR pairs; do not scan every sweep image.
- Build one descriptor row per physical scene: robust depth quantiles, valid
  and censored fractions, fractions within 1/2/5 m, center-versus-peripheral
  depth, depth edges and spatial variation. Record depth convention and masks.
- Add real-image texture/edge density, contrast, darkness and clipping, plus
  measured response across a small set of comparable sweep coordinates. Use
  exposure/gain normalization only under a documented, checked response model.
  Do not interpret brightness as lux or a response proxy as true reflectivity.
- Weight each location once; 220 sweep pairs are repeated views of its geometry.
  Preserve all 19 group labels and report group-balanced diagnostics alongside
  the primary scene-weighted target. Freeze input hashes, descriptors, matching
  weights and acceptance tolerances before selecting production locations.
- Recover camera alignment if local calibration can establish it. Otherwise
  label ZED matching as a scene-level proxy throughout. Use the existing FLIR
  calibration for synthetic images. Start at the current 1 m camera height for
  scouting; it is a proposed simulator setting, not a measured real height.

## 2. Discover locations automatically

Add an `auto_discovery` pose source using the existing environment ledger:
`sewer`, `museum`, `shopping_mall_scene`. Reuse current floor/rig clearance
gates, renderer, writer and auditing infrastructure.

1. Scan colliding bounds with deterministic 0.5–1 m XY tiles and bounded
   vertical layers, retaining multiple supported floors rather than only the
   highest downward hit. Connect support cells using floor normal, support
   footprint, headroom, height changes and swept rig clearance. Reject roofs,
   isolated furniture tops, wall intersections and unsupported viewpoints.
2. Navigation can accelerate discovery when verified usable. Static viewpoint
   discovery must also work without navigation; usable navigation in these
   three maps has not been established. Continuous traversable routes are
   outside this fixed-scene campaign.
3. Propose bounded view directions per support point. Cheap ray/clearance tests
   reject invalid candidates, then low-resolution calibrated RGB and dense
   metric depth provide matching features. Reuse existing structured depth /
   world-position channels. The current nine horizontal rays and material-count
   texture proxy are insufficient for real-data matching.
4. Scout initially 5,000 valid candidate locations, expanding to a bounded
   10,000 if needed. Select one view per counted location. Deduplicate in 3D,
   view overlap and image similarity across the whole map, not only one route.
   Start with a proposed 1.5 m spatial separation and freeze the final rule
   after capacity/scouting diagnostics, before production selection.

Match the real joint distribution of distances, foreground coverage, clutter
and image detail. Proposed default: **at least 200 accepted locations per map**,
with the remaining 400 assigned where they best fill the target distribution.
Equal 334/333/333 allocation is the pending alternative asked of the user.
Keep a ranked, qualified replacement pool for each matching stratum. If these
maps cannot supply 1,000 sufficiently distinct comparable locations, report
the capacity/coverage gap; do not pad with yaw duplicates or relax safety gates.

Assign spatial room/region blocks to proposed 80/10/10 train/validation/test
splits before final selection. Keep neighboring views, every sweep coordinate
and all variants together; report cross-split overlap.

## 3. Make full sweeps correct and recoverable

- Extend schedule, filenames, manifest keys, writer, resume, audit and CLID
  export to include gain and the real exposure grid. Preserve existing scalar
  gain compatibility for old inputs; use a fresh collection ID.
- Define an explicit ideal synthetic gain response and verify ratios against
  unsaturated real samples before freezing it. Current 12 dB metadata is not
  physical gain calibration. Never manufacture four gain labels on identical
  pixels; do not claim measured sensor noise, native RAW or certified radiometry.
- Keep production 8-sample / 2× rendering. At each frozen pose and power,
  atomically persist the exact calibrated post-warp FP16 RGB parent for each
  eye, its hashes, state and sampling evidence. Derive all 20 exposure/gain
  combinations from those saved values. This preserves current mean precision;
  individual renderer samples are not retained or independently recomputable.
- Resume from committed parents and independently recorded image coordinates.
  Repair missing eyes/coordinates without overwriting valid arrays or mixing
  new parent renders into an existing power. Current static mid-sweep recovery
  needs this extension despite earlier successful moving-sequence recovery.
- Keep world state and pose fixed. Add start/end beacon-off QA probes outside
  the scheduled 220 pairs; pilot/canaries also test repeated/reversed powers for
  temporal residuals. Bounded settling and 8 samples do not certify convergence.
- Replace repeated recursive run-size scans with committed-byte accounting,
  periodic free-space checks and one resume reconciliation. Preserve hard
  storage limits and bounded retries. Keep pending, rejected and accepted
  counts separate; disabled/deferred visual assessment is **pending**.

## 4. Pilot, then finish exactly 1,000 accepted scenes

Capture a **30-location pilot, 10 per map**, spanning near/mid/far and structural
strata. Stop early if the first three show systematic failures. Measure render,
derive/write and audit time separately; do not promise throughput using old
55-pair timings.

Every accepted scene must pass full coordinate completeness, checksums,
stereo/parent joins, pose/calibration identity and physical clearance. Measure
clipping, darkness, usable signal and beacon response across the sweep, plus
depth/visual similarity to the target. Saturation at a long exposure can be
legitimate: a single 50%/4 ms image cannot approve or reject the entire sweep.
Freeze reference-based numerical limits and inspect all 30 pilot contact sheets
before bulk work. No silent rendering-quality reductions or per-image display
normalization to hide exposure failures.

Qualifying pilot scenes count toward the total only if the production recipe
is unchanged; otherwise retain them as pilot evidence. Continue to exactly
1,000 accepted scenes using qualified replacements. Quarantined attempts do not
count. Run periodic canaries and stop on repeated quality/runtime failures.

Publish with the existing byte-preserving CLID schema-3 exporter, extended for
gain, and verify with the actual consumer auditor and strict loader. Synthetic
depth may be saved as clearly labeled auxiliary ground truth; do not fabricate
ZED/Ouster/light-sensor streams. The final index contains exactly 1,000 accepted
locations and 220,000 stereo pairs, with provenance, splits, rejection records
and distribution-coverage diagnostics.

## Budget, implementation order and checks

RAW NPY payloads including headers: **2.028 TB decimal / 1.844 TiB** for 440,000
arrays. Retained 22 FP16 RGB parents/location add **0.277 TiB**. Existing copied
CLID publication adds another 1.844 TiB: **3.965 TiB minimum**. Reserve **5 TiB**
locally for source, export, parents, metadata, QA and bounded rejected attempts;
NAS remains read-only. Local storage currently reports about 8.7 TiB available;
recheck immediately before execution. Enforce the campaign cap and filesystem
free-space floor. Report ETA after the full pilot.

Implementation order: reference profiler → auto-discovery/scouting and selection
→ gain-aware full-sweep writer plus parent checkpoints → scalable guards and
acceptance → pilot/viewer → remaining accepted scenes → final export/audit.
Primary files: `clid_sim_collect.py`, `clid_sim_capture.py`,
`clid_sim_dataset.py`, `clid_path_collection.py`, `sequence_sampling.py` and
`clid_sim_export.py` under `examples/flashlight/`.

Required meaningful checks before bulk collection: deterministic discovery and
matching on frozen evidence; multilevel/no-navigation cases; gain-coordinate
uniqueness and pixel response; interrupted writes between eyes, exposures and
powers; parent corruption and changed-source rejection; quota/replacement/split
integrity; deferred-assessment accounting; bounded storage checks; actual CLID
load/audit of a full sweep; and the three-map pilot. Current planning performed
metadata/depth/header inspection and storage arithmetic only. No new code,
tests, Unreal process, capture, commit or viewer server was started.

Baseline Git state: local commit `56174425`; existing AGENTS/README/L1/L2 and
fresh-validation-note edits, three untracked earlier notes and untracked Raanak
assets were preserved. This turn adds this proposal and updates harness memory.
