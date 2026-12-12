<!--
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
-->

# Upstream deferral and captured-data review

Date: **2026-12-08**. User confirmed keeping the current working simulator
baseline and requested this decision in harness memory, then asked to review
all data captured with Spear to date.

**Later status:** the user subsequently approved discarding the listed capture
outputs. The [cleanup receipt](2026-12-08-capture-cleanup-proposal.md) records the
completed deletion. The counts/viewer URLs below describe the historical review
snapshot; captured payloads are gone and data viewers 8780/60517 are stopped.

## Decision

Defer a general upstream update/rebase. Revisit only for a concrete bug,
measured performance bottleneck, or required feature. Evaluate changes against
the existing RAW/stereo/export/recovery checks before integration. No upstream
fetch, pull, rebase, branch/ref update, or source merge was performed.

## Review scope

Read-only discovery of actual captured payloads beneath:

- `/mnt/share/local/eph/clid-sim-dataset`
- `/mnt/share/local/eph/infinigen-worlds/_spear_capture_validation`
- Capture-bearing subdirectories of `/mnt/share/local/eph/infinigen-worlds/_spear_ue_builds`
- `/mnt/share/local/eph/sewer-practical-scenes`
- Historical payloads in this checkout and `/home/yashturkar/Workspace/spear-pipeline`

Include legacy exploratory/diagnostic, partial/failed, and derived exports with
clear labels. Exclude imported world assets, build/DDC caches, and unrelated
real-camera/Hypersim/SLAM datasets from capture totals. Inventory existing
metadata first; do not imply a new hundreds-of-GB checksum/quality audit.
Keep any new previews, annotations, or inventory artifacts outside source data.

No captures, arrays, manifests, or prior reviews may be overwritten or deleted.
New review labels must remain separate from capture/audit acceptance. The prior
single Spear commit approval is already fulfilled by `56174425`; no new commit
or sibling-repository commit is implied by this review request.

## Inventory findings

The final metadata catalog contains **230 canonical run/folder roots and 3,490
scene/frame/artifact entries**. This includes overlapping containers, derivative
copies, repeated observations, diagnostic frames, and metadata-only attempts;
do not interpret it as a unique training-scene count or sum all folder sizes.

Primary original collections retain **925 final static observations**, covering
**905 exact declared environment/pose signatures** (repeat observations remain
separate). Declared RAW file sizes total **468,877,024,000 bytes / 436.68 GiB**;
this excludes other products and is not unique physical disk allocation.

The main first-set root remains **719/744**, with 331 Sewer, 179 Market, 119 Museum,
and 90 Mall scenes. It used the fast 2-sample/1× profile, deferred visual QA,
and disabled recorded runtime clearance gates. Its saved whole-run audit covers
only 200 scenes. Per-scene saved technical flags are not human visual approval.

Other primary collections include a 129-scene run at production sampling settings
(8 samples/2×, not a quality certification) and two
30-scene Sewer collections. Quarantine retains 42 final and two partial scenes;
19 rejected/compacted scenes retain assessment/preview evidence without RAW.
Seven CLID publication copies link to original source metadata and are not new
captures. One compatibility source clone is also explicit.

Historical data includes two 301-frame matched Sewer sequences with different
light-response models, ten 110-array static sweeps, 1,410 older mono Bayer frames
in 80 capture/calibration leaves, and older full stereo/preview routes, native
sampling diagnostics, flythrough/orbit outputs, and structured channels. Actual
payloads in legacy folders are included despite obsolete orchestration names.
Stored-hash matches/identical poses alone do not justify deleting repeats.

No pixel checksum scan or scientific acceptance re-audit of the entire archive
was performed. Source manifests, previews, headers, and stored audit records were
inventoried; saved audit scope/failures remain visible. Build/DDC/world assets,
unrelated real/Hypersim/SLAM data, and Zen service/authentication state are excluded.

## Review viewer

URL: **http://100.90.92.76:8780/**.
Durable session: `tmux attach -t spear-captured-data-review`.
Artifact root:
`/home/yashturkar/Workspace/reports/spear-capture-review-20261208205734Z`.

The root retains `catalog.json`, compact `runs/` details, source inventories in
`inputs/`, reproducible `build_catalog.py`, `server.py`, frontend assets, logs,
and QA receipts/screenshots. New cached JPEGs and `review-notes.json` stay here,
outside captured datasets. The cache is bounded to 2 GiB. Existing port 60517
fresh-capture viewer remains running and unchanged.

Features: run/environment/kind/role/state search, paginated scene/frame browsing,
light/exposure selection, correct stereo/mono handling, fixed 65535 DN/gamma 1/2.2
RAW display with independent labelled gain, true-code saturation overlay/stats,
encoded RGB/float diagnostic distinctions, recorded bare-RAW dimensions,
sequence video seeking, source files/metadata, and separate keep/skip/follow-up
notes. No hidden per-frame normalization or source-data mutation occurs.
Known metric depth uses a fixed labelled 0–10 m display; unsupported numeric
units/geometry are not guessed.

File serving is constrained to indexed scene/frame/media roots and explicit
files, not broad dataset parents. Actual Zen service/auth paths and directory
escapes return 403. Reading source data does not mark it accepted or change
the original collector/auditor records.

## Verification and next action

Independent backend/HTTP checks pass **13 tests**: 925/719 counts, 50%/4 ms and
0%/1 ms selection/stats, 110-coordinate practical sweep, partial/missing-eye
handling, mono geometry, invalid inputs, path exclusions, byte-range video,
concurrent preview cache writes, and review notes isolated from source data.
Browser checks pass default 719-run/24-item pagination, filters, 301-frame route,
video seeking, files, note persistence/restoration, stale-media clearing, mobile
layout, and zero page errors. Tests left no keep/skip labels on real samples.

Review the 719-scene collection first, use the filters for other runs, and save
quality decisions as separate notes. Keep raw observations, partials, quarantine,
and copies intact until the user explicitly requests later curation. No new
simulation captures, upstream changes, commits, or source-model changes were made.
