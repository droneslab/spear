<!--
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
-->

# Real CLID reference profile: Step 1 complete

Date: 2026-12-08. User authorized: **"Do 1 and then check with me before 2"**
of the [automatic-scene plan](2026-12-08-auto-scene-collection-plan.md).
Reference profiling is complete. **Stop before automatic location discovery;
wait for the user's review and authorization.** No Unreal process, simulator
capture, discovery, upstream integration or commit was performed.

## Outputs and provenance

Source dataset, read-only: `/mnt/share/nas/eph/clid-v2-dataset`.
Durable output root:
`/home/yashturkar/Workspace/reports/spear-real-reference-profile-20261208T233127Z`.
Viewer: **http://100.90.92.76:8781/**, tmux `spear-real-reference-profile`.

Key artifacts:

- `target-profile.json`: versioned measured statistics, real schedules and a
  proposed matching policy. SHA256:
  `cd177d6970e37d7c5bd2ea163eb87f6561aafe48f33607fee0ed868e50753dee`.
- `reference-scenes.json` and `.csv`: joined 249-scene feature table, content
  hashes and source identity. JSON SHA256:
  `917ae4e94983c74126776d419a27f18ef0f394428679a2c94a75680b1d189291`.
- `inventory.json` / `inventory-after.json`: canonical inventory freshness and
  exact exclusions before and after profiling.
- `depth.json`, `images.json`: full measured descriptors, source payload and
  sidecar hashes, methods, error rows, response fits and validation evidence.
- `appearance-response-summary.json`, `calibration-evidence.json`,
  `reference-contact-sheet.jpg`: concise additional evidence.
- `run-receipt.json`, `service.json`, `tests/browser-validation.json`: execution,
  viewer ownership and actual browser verification. Scripts and logs remain in
  the same artifact directory; no profiling code was added to simulator source.

## Eligibility and input stability

258 scene directories in 19 groups; 250 manifests complete. The canonical
consumer function `clid_dataset.dataset.artifact_inventory_sha256` was applied
to every scene, then repeated after profiling. All **258 stored fingerprints
are current**; manifest bytes, audit bytes, eligibility and inventory hashes
were unchanged across both passes. The 249 healthy, complete, full-sweep scenes
qualify. Nine are excluded: eight incomplete manifests and one complete
manifest with an error audit and only 198 complete pairs:
`/mnt/share/nas/eph/clid-v2-dataset/lockwood/lockwood_ivy-otter_20260925_044009`.
The image profiler independently encountered an empty RAW array in that
already-excluded scene. All 249 eligible scenes have successful depth and image
measurements.

Freshness means equality of relative filenames, sizes and nanosecond mtimes,
using the existing audit contract. It does not mean every RAW byte was rehashed
or every historical sensor quality test rerun. Full content hashes are stored
for all freshly sampled depth/image/metadata inputs. No NAS files were written.
One scene directory/session receives one vote; uniqueness of physical locations
across separate sessions is not established. No identical depth or primary-left
payload hashes were found, which alone does not establish unique viewpoints.

## Measured geometry

All 250 manifest-complete ZED maps were read once (2.074 GB); final reference
statistics use the 249 eligible scenes. Maps are float32, 1920×1080, meters.
Finite positive pixels define validity. Full view, central 10%/50% crops, 3×3
tiles, robust quantiles, near-object occupancy, depth-edge proxies and potential
far censoring are retained. Fresh median values match stored audits to within
2.38×10⁻⁷ m.

| Per-scene descriptor | Across-scene median | Across-scene 10–90% |
| --- | --- | --- |
| Depth q10 | 1.561 m | 0.928–2.432 m |
| Depth q50 | **2.847 m** | **1.879–4.536 m** |
| Depth q90 | 5.120 m | 2.647–8.847 m |
| Depth IQR | 1.837 m | 0.556–3.784 m |
| Valid pixels within 1 m | 0.22% | 0–12.33% |
| Valid pixels within 2 m | **23.99%** | 1.63–53.33% |
| Valid pixels within 5 m | **89.04%** | 57.47–100% |
| Valid depth coverage | 81.22% | 68.43–89.88% |

These are distributions of **per-scene descriptors**, not pooled pixel
statistics. Central 10% depth minus full-view median spans −0.975 to +3.730 m
at the 10th/90th percentiles: center rays miss important foreground geometry.
Scene median-depth bin counts `<1 / 1–2 / 2–3 / 3–4 / 4–5 / >=5 m` are
`1 / 32 / 111 / 56 / 38 / 11`. Their nominal 1,000-sample proportions correspond
to `4 / 128 / 446 / 225 / 153 / 44` under largest-remainder allocation; these
are suggested distance strata, not selected simulator locations or map quotas.

The dataset is group-imbalanced (Lockwood 41 scenes versus Creekview apartment
4). Equal-group weighting gives a 2.679 m median instead of 2.847 m. Both modes
are retained and interactive; the primary target follows scene frequency.

The supplied rig calibrates FLIR stereo only. ZED sidecars/source establish
metric depth but no observed ZED intrinsics or ZED-to-FLIR transform. Geometry
remains an **unaligned scene-distance proxy**, not FLIR-frustum depth, radial
range or measured rig height. Values >=19.9 m have explicit censor flags;
invalid coverage is diagnostic and should not be reproduced as holes in
simulator ground truth.

## Image characteristics and sweep response

Every real manifest specifies 11 powers, exposures
`[250, 1000, 4000, 16667, 66667] µs`, gains `[0, 6, 12, 18] dB`, repeat 1:
220 stereo pairs / 440 arrays. Profiled arrays are 1920×1200 uint16 BayerRG16.

Ten predefined arrays per eligible scene sampled fixed P50%/4 ms/G0 stereo,
P0/P100 left, gain brackets and exposure brackets. A selected-image companion
pass adds explicitly approximate local-mean-normalized texture proxies and
zero-stop previews. Successful main/supplement reads totaled **12.622 GB**
(2,739 array reads), plus about 0.29 GB smoke/exploratory reads. This is bounded
sampling, not full-sweep visual certification.

Fixed-setting gradient/edge density, local contrast, 3×3 brightness structure,
code occupancy, stereo summaries, selected-bracket texture and empirical
power/exposure/gain response are saved. Selected relative local contrast has
median 0.2006; relative edge fraction median 0.1931. These are documented image
proxies, affected by transfer/exposure and not semantic clutter or reflectivity.
A manual nine-rank contact-sheet review shows rooms/corridors with chairs,
tables, shelving, doors, walls and close occluders; it is not an automatic
semantic annotation of the full dataset.

Important response finding: usable empirical affine gain-fit slopes relative
to G0 at P50%/4 ms have the following medians:

| Commanded gain | Empirical slope | Usable scene fits |
| --- | --- | --- |
| 6 dB | 1.719 | 248 |
| 12 dB | 3.011 | 238 |
| 18 dB | 5.214 | 213 |

These do not support silently assuming code multipliers 2/4/8. Frames are
successive and unregistered; fits are diagnostics, not certified analog gain
or gamma. Every primary-left minimum was code 255 despite reported BlackLevel
0; exact code 65535 was absent. Current capture source does not explicitly
set/read Gamma, ADC or LUT state. Do not infer cause, native bit depth, true
black/saturation thresholds or absolute radiometry from stored uint16 values.

Viewer primary stereo uses fixed **P50%, 4 ms, G0 dB**, shared +2 display stops
and gamma 1/2.2. Selected detail previews retain exact independently chosen
exposure and use zero additional display stops. Their exposures were 66.667 ms
for 150 scenes, 16.667 ms for 96 and 4 ms for 3. Neither view uses per-image
brightness normalization. Depth previews share a 0.2–10 m scale and explicit
invalid/censored legends. Low-code and near-ceiling percentages are code
occupancy diagnostics, not calibrated darkness or ADC saturation.

## Frozen proposal and required user review

Measured reference inputs/features are frozen by the hashes above. The JSON
also contains a **proposal**, not an adopted or validated acceptance policy:
geometry matching weights emphasize depth q10/q50, foreground occupancy and
spatial variation, with reference-IQR normalization. Proposed distribution
tolerances are 5 percentage points per median-depth bin and KS <=0.10 for
q10/q50. Appearance remains advisory with zero initial matching weight until
real/synthetic response and lighting are comparable. These heuristic choices
are reviewable; no candidate selection or coverage/capacity claims were made.
Map allocation (adaptive minimum 200/map versus equal thirds) is still unchosen.

**Next action: ask the user to review the profile, then wait before Step 2.**
No automatic floor scan, simulated scouting or collection may start on this
turn's authorization. Camera height/alignment and semantic differences should
remain explicit when later proposing simulator candidates.

## Checks and service lifecycle

Passed: four inventory fixtures; seven depth mask/quantile/censor/edge fixtures;
image CFA ordering, threshold boundaries, flat-texture and known affine-response
checks; relative-texture flat-image check; freezer weighting/quota/missing-value
checks; unique joins and all 249 eligible scenes measured; before/after
source-inventory stability; all 996 displayed preview paths present.

Actual browser checks passed 11 interactions on desktop/mobile, including
filters, equal-group weighting against frozen statistics, chart selection,
pagination, four-image inspector, exclusions and downloads. Zero JavaScript,
network or external-resource failures. Screenshots and browser receipt are
retained; root also inspected the desktop and nine-scene contact sheet.

The identity-checked old cleanup receipt server PID 4017296/tmux
`spear-capture-cleanup-proposal` was stopped. Its artifact files remain intact.
New `spear-real-reference-profile` reuses **100.90.92.76:8781** and runs durably;
there is no additional public Spear viewer server. Unrelated services were not
touched. Baseline source worktree was preserved; only harness documentation
changed in the Spear repository, and no commit/push was requested.
