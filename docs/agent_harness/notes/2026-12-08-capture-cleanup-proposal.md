<!--
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
-->

# Captured-output cleanup — approved and executed

Date: **2026-12-08**. The user requested the exact list, reviewed the proposal,
and explicitly approved: **"Okay, approved"**. The approved cleanup is complete.
The initial manifest remains immutable as the approval snapshot; actual results
are recorded separately in `execution-receipt.json` and the deleted-file journal.

Proposal artifacts:
`/home/yashturkar/Workspace/reports/spear-capture-cleanup-20261208213331Z`.
Review URL: **http://100.90.92.76:8781/**.
The receipt server is read-only; there is no delete action/button/endpoint.

`plan.json` contains the explicit maximal actions, protected paths, snapshots,
and execution rules. `delete-targets.csv` lists exact action paths;
`every-file.csv.gz` / `every-file.jsonl.gz` enumerate every covered file/link with
size, device/inode, modification time, and owning action. The compressed snapshot
has a SHA256 in the plan. Source inventories remain in `inputs/`.

Final proposal: **1,203 exact actions**, covering **276,170 regular files and
13 unlink-only symlinks**, **863,267,510,367 logical bytes / 803.981 GiB**.
Referenced allocated blocks estimate **804.607 GiB**; actual recovered space
depends on filesystem/link accounting. The snapshot SHA256 is
`ad8a7e504266f147b5185e6c08184da88314440d9d9c664db046ff2a099f9950`.
All 810 protected entries are outside deletion trees. Zero tracked files,
source code, world assets, or native binaries are selected. Catalog media-pointer
coverage found zero uncovered outputs; 15 preserved references are intentional
inputs/evidence. Both unique interactive `resolved_config.yaml` inputs remain
in place; bag `metadata.yaml` stays part of captured-bag removal.

Logical size by major component: primary CLID/practical outputs **476.714 GiB**;
older ephemeral captures and derived reports **92.936 GiB**; historical repo,
example/pipeline media and review derivatives **234.330 GiB**. Detailed groups
and every absolute path are in the proposal, not broad-parent wildcards.

## Scope and preservation

Delete captured arrays (including FP16 parents and auxiliary channels), RGB
frames, previews, movies/ROS bags, partials/quarantine, exports/clones, and derived
review imagery. Include untracked capture-side metadata/logs belonging to these
outputs. This spans primary CLID runs, earlier ephemeral captures/RHI outputs,
historical repository captures, six example render folders, and pipeline media.

Preserve code/Git/harness, source worlds/assets, original and copied routes/poses,
rig calibration, real hardware references, fitted IES/power curves, build/DDC/auth
state, tracked evidence and small review/deletion receipts. Keep per-session
resolved configuration inputs as well as collection configs. Bag metadata YAML
belongs to the captured bag and is included in its deletion scope.

No broad removal of `clid-sim-dataset`, `infinigen-worlds`, `.control-tower`, or
project parents. Small input-only directory shells intentionally remain. Selected
symlinks are removed only as links; their targets are never followed.

## Approved execution and verification

The two approved viewer processes were verified by their tmux membership and
exact command lines, then stopped. The first service-stop wait timed out before
any file deletion; that failed attempt is retained. The viewer exited, and the
same approved operation continued with robust gone/zombie process polling.
Preflight then matched **all 276,183 approved file/link snapshots**, with no
unexpected captures, missing entries, or volatile drift.

Execution removed **276,170 files, 13 links, and 13,674 empty directories**.
It used per-file no-follow directory descriptors and inode/mtime/size checks,
then removed only empty selected-tree directories. No broad parent was wiped.
`deleted-files.jsonl.gz` is the actual per-file journal. Actual observed available
space increased **863,996,403,712 bytes / 804.659 GiB**: 570.225 GiB on the
ephemeral data volume and 234.434 GiB on the workspace volume. Filesystem deltas
include directory metadata/accounting, so differ from logical payload size.

Independent `independent-preserve-after.json` verifies every selected path is
absent; all **813 protected probes** retain identity/type (regular-file size/time
too), and all **17 key input hashes** remain unchanged. All 6,024 tracked paths
still exist; HEAD is `56174425`. The 500 Raanak assets and ignored map remain,
and the native plugin SHA is unchanged. Real hardware references, rig/configs,
routes/poses, current IES/power curves, world assets and build/DDC/auth remain.

The unrelated Lightning service PID 262989/8508 is unchanged. Data viewers
8780/60517 are stopped; only receipt server 8781 remains for this cleanup.
No new captures, commits, push, or upstream changes were performed.

Do not resume deleted collection IDs or treat the retained historical catalog
as available data. A new capture plan needs fresh IDs and explicit quality/
lighting choices. Input-only shells and tiny audit/history receipts are retained
intentionally; no additional file deletion is implied by this completion.
