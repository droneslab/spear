<!--
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
-->

# Sewer depth recovery

User requested automatic recovery for depth disagreement and resume of
collect-e0dbd27f0856. Frame 172 left failed the nine-ray check. The original
failure did not persist the collision results. The scout image and depth
survived. The failure occurred before the clean Unreal shutdown.

Output /mnt/share/local/eph/clid-sim-dataset/sequences/batch-190260230041/001-route-47c7fc8b4d68

Backup /mnt/share/local/eph/clid-sim-dataset/sequences/batch-190260230041/001-route-47c7fc8b4d68.job/depth-recovery-172

The backup contains the original manifest, job telemetry, failed eye preview
and depth, three original Python files and the exact patch. Before migration
the complete identity matched. The original identity remains in identity_history
for indices 0 through 171. Only the three source hashes changed. The route,
approval, map, rig, native modules, rendering recipe and saved frame entries
were unchanged. The normal resume path verifies existing artifact hashes.

On local disagreement only, recheck the same geometry buffer at the same pose
on a 9 by 9 grid including all nine original pixels. Require 27 comparable rays,
the existing median and 60 percent within 0.10 m + 5 percent of collision depth.
Preserve both checks. Fail closed on invalid depth or failed retry. Audit
recomputes the dense criterion and checks the pixel grid. 33 focused tests passed.

Resumed by POST /api/jobs/collect-e0dbd27f0856/resume on Studio port 8782
at 14:50 UTC in spear-components-f833e1a7a674. Quality profile, 86400 s limit,
500 GiB free space reserve. See the sibling .job/0-collect.log and .job/job.json.
The final audit and human review are separate.

At 14:53 UTC position 172 committed. On the rerender the left eye had 5/9
then 66/81 within tolerance. Right passed with 7/9. Both receipts passed
independent recomputation. The original 172 frame entries matched the backup.

Pre-failure telemetry showed 58.57 s mean production, 21.28 s lighting warmup,
6.15 s per HDR power, 2.22 s geometry per eye and negligible writer blocking.
The readback timer includes GPU completion. No performance settings changed.

## Second stop at index 280

On 2026-12-13 at 16:21:01 UTC, the left camera failed 5/9 then 44/81
(49 required) on the dense retry. 35 of 37 misses hit collision near
10.64 m. This suggests a surface mismatch. The exact actor remains unknown.
Evidence in /mnt/share/local/eph/clid-sim-dataset/sequences/batch-190260230041/001-route-47c7fc8b4d68/geometry-previews/left/280-depth-check-1797178861695104922.json.
Job failed at 16:21:04 UTC. Idle worker reload followed at 16:21:18 UTC.
All files referenced by 280 committed entries were present, no hash audit.
No restart or gate changes. Inspect hit actors before retrying.

## Stereo fallback at index 280

User requested a fix and restart. Verified the pre-transition identity, 280
commits, accelerated quality recipe and previous history through index 171.
Saved manifest, managed state, source pair, patch, log, depth and failure
evidence in /mnt/share/local/eph/clid-sim-dataset/sequences/batch-190260230041/001-route-47c7fc8b4d68.job/depth-recovery-280.
Recorded previous identity for indices 172–279. Only the validator and audit
source hashes changed. Resumed collect-e0dbd27f0856 via Studio endpoint
POST /api/jobs/collect-e0dbd27f0856/resume at 16:55 UTC. Same route,
quality profile, 86400 second limit and 500 GiB reserve.

Only dense local disagreement with at least 27 comparable rays and nine
metric anchors can invoke stereo corroboration. Project both distorted
depth maps using calibrated intrinsics and relative R,T. Require 90% of
overlapping samples each way within 3 cm + 2% of projected Z, minimum
25% grid overlap. Also require 75% at disputed rays with at least half
(rounded down, minimum three) in view. Invalid depth and rig collision
failures still stop. Retain the failed dense and original ray checks.
Audit recomputes evidence from stored depth. Stereo agreement cannot
exclude errors shared by both eyes. No collision actor identified.
58 tests passed. Independent test on 172, 245, 279 used artificial
collision discrepancies with the actual paired depth files.

Index 280 committed. All original frame entries unchanged. Rechecked artifact
hashes and independently replayed index 280 checks from stored data. Left
44 metric anchors, 5374/5611 forward, 5364/5642 reverse, 34/37 disputed
pixels confirmed. Right passed normal check. Final audit pending.

## Boundary-aware reprojection at index 339

2026-12-13 UTC. At 17:47 the right disputed ray subset gave 28/39,
below 75%. The 17:51 unchanged restart reproduced 28/39. User approved
checking the four enclosing texels if it recurred. Before changes, offline
replay of the saved images found 33/39 matches at discontinuities with
the same distance tolerance. The two full-grid tests still use nearest only.

Backup, source diff, manifests, initial images and test log in
/mnt/share/local/eph/clid-sim-dataset/sequences/batch-190260230041/001-route-47c7fc8b4d68.job/depth-recovery-339.
Only component_sequence_audit.py and component_sequence_pipeline.py hashes
changed in the capture identity. Preserved frames 280–338 under the previous
identity. 58 focused tests passed, including a negative test with the entire
four-pixel footprint corrupted. POST /api/jobs/collect-e0dbd27f0856/resume
at 18:06 UTC, same accelerated quality profile, route, rig, 86400 s budget
and 500 GiB reserve. Preserve active capture sources until final audit.

At 18:19 UTC index 339 committed and the next pose passed stereo checks.
Recomputed both v2 receipts from the hashed artifacts. 38/39 left and 33/39
right, including 1 and 5 edge matches respectively. Prior 339 frame entries
matched their backup. Full audit pending.
