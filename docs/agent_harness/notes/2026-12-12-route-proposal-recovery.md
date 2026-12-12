<!-- Copyright (c) 2025 The SPEAR Development Team -->
<!-- Copyright (c) 2022 Intel -->

# Route proposal recovery and authorized three-sequence goal

2026-12-12 UTC. ACTIVE task, not complete. User reported proposer failure and
requested integration with the existing spear alias. User then explicitly set
the active goal: after fixing it, collect3 collision-free60-second sequences.
Root assumes1 each Sewer/Museum/Mall, retaining10Hz/1m/0.5mps/native1920x1200.
No full sequences have been collected at this checkpoint.

Baseline dirty tracked/untracked Spear work preserved. No commit/push/NAS write,
shared VSLAM source edit, unrelated service stop or dataset deletion.

## Diagnosed and changed

Native reproduction: Sewer exposes a nav object but all256 projections fail.
Previously floor fallback only triggered for missing nav objects. Added fallback
for exhausted navigation, persisted candidate diagnostics.json and fixed Unreal
X/Y/Z recorded-path casing. Floor probes now use bounded AOI columns and log
progress. Fallback uses the original calibrated30cm+rig-offset sphere radius,
not the original erroneous50cm+baseline approximation. Probe supported nodes
and sweep graph edges, select largest physically connected component before
sampling starts, cache verified edges, and reuse fallback between failed seeds.

Connected proposals then reached image scouting, but the fixed-object static
content gate rejected visibly textured corridors. Keep its assessment unchanged
as diagnostic, add explicit spear.route_observability.v1 for moving routes:
signal, edge fraction>=0.012, texture tile coverage>=0.15, >=60% finite0..20m
depth, collision-ray depth validation accepted. This is NOT human/static-scene
acceptance. Tests cover this distinction and rejection of blank/invalid depth.

Added --floor-seeds for previously proposed floor coordinates: treated only as
untrusted proposals, rechecking support/enclosure/node/edge collision in the new
world. Current recovery uses connected28-node support from fixed-004.
Smoothing uses Gaussian0.8s width, retains60degree/s cap, rechecks collisions and
snaps Z to the verified1m floor-following camera height.

Native tests so far: baseline reproducedprojection failure; fixed-001 and
fixed-002 were gracefully interrupted at owned Python process to avoid repeated
unbounded scanning. fixed-003 recordeddisconnected-start failures; fixed-004
produced actual textured corridor previews but failed static-object content.
fixed-005 is RUNNING at checkpoint with the route-observability fix; see log.
No safety-gate pass or full sequence completion is implied yet.

## Paths and commands

Recovery artifacts/logs:
/mnt/share/local/eph/clid-sim-dataset/experiments/route-failure-recovery-20261212
Current native attempt:
/mnt/share/local/eph/clid-sim-dataset/experiments/route-failure-recovery-20261212/fixed-005.log

Main implementation:
/home/yashturkar/Workspace/spear/examples/flashlight/component_sequence_pipeline.py
Launcher:
/home/yashturkar/Workspace/spear/tools/spear-run
Documentation:
/home/yashturkar/Workspace/spear/docs/COMPONENT_SEQUENCES.md

Added spear sequence subcommands:propose,plan-components,collect-components,
resume-components,audit-components,component-status; --output-dir convention,
route lists and --dry-run supported. Fixed preexisting unescaped50% help text.
50 launcher tests and12 pipeline tests pass before the final Z-snap edit.
New regression coverage:coordinate casing, unusable-nav fallback, fallback reuse,
connected start selection, route observability. Rerun after final source edits.

Authorized campaign directory (NOT started):
/mnt/share/local/eph/clid-sim-dataset/sequences/three-60s-20261212T0454Z
Its run_three.py proposes and collects sequentially, logs each command, then
checks600 committed frames and audits each. It currently proposes512floor
columns/map,4candidates,1800s timeout; capture cap24h/400GiB per sequence. Do NOT
launch it before a short native collector test passes and the route fixes are
verified. Native support scanning and capture have not yet been proven end to end.

## Next actions

1. Finish fixed-005 proposal; inspect diagnostics and actual previews.
2. Create an explicitly labelled2-position diagnostic prefix of a verified route
   and run native collection through spear sequence collect-components.
3. Fix any real runtime integration errors, rerun needed tests and freeze producer.
4. Start durable three-sequence controller, measure throughput, monitor to actual
   completion; never mark goalcomplete before3 audited600-position sequences.

Preserve current comparison/dataset viewer on8781 and unrelated services.

## Native validation and production launch (05:16 UTC follow-up)

fixed-005 completed with a30-position/3s Sewer route. Seeds1/2 qualified;
seeds0/3 were rejected by unchanged collision/support checks. Exact route/report:
/mnt/share/local/eph/clid-sim-dataset/experiments/route-failure-recovery-20261212/fixed-005

Collector-smoke-001 caught missing id in warmup; fixed. Smoke002 was stopped
at zero committed frames after observed VSM4096page overflow. Set8192, matching
existing2x sequence renderer. Smoke003 completed two positions, with complete
stereo components/reference/depth/masks/normals/GT and consumer reload checks.
First-position QA SSIM min0.997645/median0.999897; geometry valid fraction~92.5%,
unit-normal errors<0.001. No shadow-pool overflow in successful attempt. Source:
/mnt/share/local/eph/clid-sim-dataset/experiments/route-failure-recovery-20261212/collector-smoke-003

After that smoke, added serialized per-frame rig-collision receipts and per-eye
depth-provenance receipts, including resumed first-segment checks.13 pipeline
unit tests pass.50 launcher tests pass, including help/dry-run/NAS guards.
Spear CLI aliases documented in docs/COMPONENT_SEQUENCES.md. No batch completed yet.

Started durable sequential production controller in tmux spear-three-60s at
05:15:40UTC. Currently proposing Sewer60s route, then collecting600 positions,
auditing, followed by Museum and Mall. Root/status/logs/controller/source snapshot:
/mnt/share/local/eph/clid-sim-dataset/sequences/three-60s-20261212T0454Z

Controller sets OpenCV/BLAS/OpenMP threads2; CPU INTER_AREA resize output compared
bit-exact between95 and2threads. Acquisition samples/geometry/recipe unchanged.
Capture cap24h/400GiB per sequence; minimum500GiB free. Proposals512floor columns,
4candidates,1800s timeout. Script records failure and stops if any step fails.
Producer code copies and initial hashes saved before full capture; do not edit
producer Python while collection is active. Check status.json and child processes
before any restart. Continue goal until3 independently audited600-position
sequences exist, not merely a running controller.

## Goal continuation: long-route fixes and actual capture (05:56UTC)

First60s proposals were terminal failures: fillets clipped support/geometry or
exceeded60degree/s yaw. Preserved original proposal folders under
routes/sewer-rejected-rounded-corners and routes/sewer-rejected-central-rays.
No batch frames existed when producer was revised. Added route_motion.py:
trapezoidal straight travel (peak0.5m/s), smooth in-place turns (peak60degree/s),
retain original polyline heights, no stationary padding. Added central-ray
support with10cm downward sphere fallback for grated walkways; require upward
normal>=0.7 and expected floor height within20cm. Full calibrated rig-sphere
radius46.477cm and segment checks remain separate and unchanged. Recorded
support mode in collision receipts. Query batching reduces redundant frame
boundaries, not physical checks. Collector now uses primitive CollisionQueries,
not navigation generation.15pipeline and50launcher tests pass.

Third proposal attempt passed600poses. Selected seed0,20.429m actual travel,
155turn samples,12/12route-observability probes passed. Actual preview contact
sheet was opened. Full capture began05:39:19UTC via durable controller;
Sewer8positions committed by05:54, zero full sequences complete. Source freeze
now applies; do not edit producer Python during capture. Source copies:
producer-code-snapshot-support-sphere in campaign root. Capture retains8samples/
2x/64off warmups and VSM8192. Throughput~88s/position implies~14.5h remaining
Sewer at this early rate; not a measured forecast for other maps.

Observer watch_progress.py (external to frozen producer) in campaign root,
tmux spear-three-60s-status PID2782592, writes progress.json every30s. Mirrors
new status JSON/HTML under original benchmark server's /comparison/ route.
http://100.90.92.76:8781/comparison/three-sequence-progress.html
No extra HTTP server, old benchmark results unchanged, existing viewers retained.

verify_sequences.py performs a fresh-process audit. Partial run verified8
committed positions, all hashes/components/reference/depth/masks/normals,
exact timestamp/route/GT binding, rig receipts and recomputed depth/ray criteria;
minimum valid-normal fraction0.91681. Partial audit explicitly goal_complete:false.
Use default mode only after3datasets complete; it exits2 if any missing/incomplete.
Manifest semantic hash binds its loaded snapshot, avoiding live-append races.

Authoritative handles at05:56: controller2776696; collector2779045; Unreal2779062.
All confirmed live. No completed-map audit yet. Keep goalactive and verify all
3x600rather than treating a running controller or partial audit as completion.

06:03UTC: full Sewer capture live, 15/600committed. Fresh partial verifier
passed13positions (minimum valid-normal fraction0.91433), goal_complete:false.
Controller2776696, collector2779045, Unreal2779062 and observer2782592 all
confirmed live; zero full sequences complete. Producer remains frozen.

06:07UTC goal continuation classified as VERIFIED WAIT. Re-polled actual
controller2776696, collector2779045 and Unreal2779062, all live; bounded45s
monitor completed with17committed positions/statusin_progress. Capture log
advanced through frame17. Post-frame0 log scan found zero Page Pool overflow,
assertion failures, fatal errors or Python tracebacks. No restart or producer
edit performed. Zero completed sequences; next safe action is continued waiting
on this same live job, not duplicate capture. Progress sidecar remains live.

06:15UTC: added external audit_when_done.py (not in frozen producer) under
campaign root. It waits for controllercomplete +3completed entries, runs
verify_sequences.py without --allow-partial, records final-audit-status.json and
final-audit.log, and only writes passed if verifier exits0 with goal_complete:true.
Tmux spear-three-60s-audit/PID2799539 confirmed live, statuswaiting.3isolated
synthetic control-flow tests passed (true verifier, false receipt, failed
controller), saved in audit-waiter-tests.json. These are audit orchestration
checks, not evidence of completed sequences. Producer still collecting Sewer;
no producer source edits/restarts. Goal remains active, zero full sequences.

## Live collection checkpoint (09:16 UTC)

Sewer manifest contains150committed positions of600, statusin_progress, no
reported error. Latest observer receipt has collision/depthpassed; recent rate
81.89s/position gives an approximate10.24h remaining for Sewer only. Museum/Mall
remain queued; zero full sequences complete. Controller2776696, collector2779045,
Unreal2779062 were confirmed by actual /proc command lines during this watch;
observer2782592 and final-audit waiter2799539 were also confirmed live at09:03.
Post-frame0 scans through09:03 found no tracebacks, fatal errors, assertions or
shadow-page-pool overflow. Existing progress page returnedHTTP200 at09:01.
Disk had7138.9GiB free at08:58. These are dated observations, not completion.

Authoritative campaign root remains:
/mnt/share/local/eph/clid-sim-dataset/sequences/three-60s-20261212T0454Z

Only harness checkpoint text changed in this watch; no producer edit, quality
change, restart, duplicate simulator, commit, push or unrelated-service action.
Broad dirty worktree and scene assets remain preserved. Next action is continued
verified waiting on the same live job, followed by full3x600completion audit.

11:19UTC checkpoint: Sewer240/600committed (40%), statusin_progress, errornull;
zero full sequences complete, Museum/Mall notstarted. Observer receipt11:19:23
has latest collision/depthpassed, recent77.67s/position, approximate7.77h
remaining for Sewer only. Controller2776696, collector2779045, Unreal2779062
again confirmed by actual /proc command lines. Observer2782592 and final-audit
waiter2799539 confirmed live at10:38; final audit still waiting for three
complete sequences. Post-frame0 log scan at11:19 found zero tracebacks, fatal
errors, assertion failures and shadow-page-pool overflow. No producer changes
or restarts; next safe action remains verified waiting on the same live job.

## Midpoint QA checkpoint (12:41 UTC)

Sewer301/600positionscommitted, statusin_progress, errornull; Museum/Mall queued,
zero complete sequences. Collector2779045/controller2776696/Unreal2779062
confirmed live from /proc during this watch. Midpoint index300captures extra
P10/P90HDR; saved producer QA compares2eyes x3heldout powers(10/50/90%) x5
exposures(250/1000/4000/16667/66667us), fixed12dB. Thirty saved comparisons:
RAWPSNRmin58.5185/median82.5703dB; displayPSNRmin54.8407/median66.5962dB;
displaySSIMmin0.9989433392/median0.9999067881 at960x600. Display is the existing
shared fixed transform. Collision receiptaccepted, both native depth receipts
accepted. Metadata checksum was recomputed and matched the manifest artifact:
4d0c3c4f8fc44d09d3482221ea234c71a8027e84e7b68c69f0fbf9ebb1eb9b96.

Source metadata:
/mnt/share/local/eph/clid-sim-dataset/sequences/three-60s-20261212T0454Z/captures/sewer/frames/000300/metadata.json
Scoped machine-readable summary:
/mnt/share/local/eph/clid-sim-dataset/sequences/three-60s-20261212T0454Z/midpoint-qa-summary.json

This inspects saved producer metrics for one position, not a fresh recomputation
of image metrics or whole-sequence acceptance. Full independent audit remains
queued until3complete600-position sequences. Recent observer rate86.99s/position
estimates7.22hremaining for Sewer only. No producer changes/restarts/quality
reductions. Continue the same live job and inspect final verification at terminal.

14:59UTC checkpoint: Sewer manifest has400/600committed positions, status
in_progress, errornull. Zero full sequences complete; Museum/Mall remainqueued.
Actual /proc command lines confirm controller2776696, collector2779045,
Unreal2779062, observer2782592 and final-audit waiter2799539 live. Observer
14:59:31snapshot still has399positions (normal30s polling lag), latest stereo
depth/collisionpassed, recent80.99s/position and approximate4.52hremaining for
Sewer only. Free disk6930.4GiB. Full audit remainswaiting for threecomplete
sequences. Post-frame0 capture-log scan found zero tracebacks, fatal errors,
assertions or shadow-page-pool overflow. No producer edits/restarts/quality
changes. Continue this same job; counts and process handles must be rechecked.


## Sewer 450-position metadata checkpoint (16:07 UTC)

Observed 450/600 committed positions; status `in_progress`, error null. The same
collector PID 2779045 remains live with its actual component-pipeline command.
Controller 2776696 and Unreal 2779062 were also confirmed live during this watch.
No capture restart or producer source change was made. Museum and Mall remain
queued; zero complete sequences.

Read all committed metadata for indices 0..449 from one manifest snapshot and
recomputed every metadata SHA256: all 450 match their manifest artifact hashes.
Indices and 100,000,000 ns timestamp spacing match. Every saved collision receipt
is accepted; all indices after zero record segment checks. Support mode counts:
448 central ray, 2 support sphere at 10 cm. Both eyes at all 450 positions have
accepted saved native depth receipts with at least three correspondences. Across
900 eye receipts, largest median normalized depth error is 0.0485312687 and
smallest fraction within tolerance is 0.7777777778. No failures.

Scoped receipt:
/mnt/share/local/eph/clid-sim-dataset/sequences/three-60s-20261212T0454Z/sewer-450-metadata-checkpoint.json

This reads producer metadata and verifies its checksums; it does not recompute
image/depth comparisons or hash all data arrays. Full independent artifact,
trajectory and geometry verification remains required after all three complete
600-position datasets exist. Goal remains active. Continue the same live job.


17:13 UTC checkpoint: Sewer manifest has 500/600 committed positions, status
`in_progress`, error null. Actual /proc command lines confirm controller 2776696,
collector 2779045, Unreal 2779062, observer 2782592 and final-audit waiter 2799539
live. Progress snapshot 17:13:36 also records 500 positions, latest collision and
stereo depth checks passed, 79.28 seconds per position recently, and approximate
2.2 hours remaining for Sewer only. Museum/Mall remain not started; zero complete
sequences. Free disk 6918.4 GiB. Post-frame-zero log scan finds no tracebacks,
fatal errors, assertions or shadow-page-pool overflow. Full audit remains waiting
for three complete sequences. Producer source and capture quality unchanged;
no restart, duplicate simulator, commit, push or unrelated-service change.
Continue the same live job and verify terminal artifacts before completion.


## User-requested hold after Sewer (2026-12-12 17:55 UTC)

User: "Pause goal after the first sewer sequence is ready, dont go to the next
one yet". Capture remains active (531 committed at this checkpoint).
The goal stays active until Sewer is actually complete and audited, then must
be explicitly paused using the goal tool. Museum/Mall must remain unstarted.

The current controller lacks a live stop-after hook. Sending SIGSTOP to only
controller 2776696 did not yield persistent stopped /proc state; SIGCONT was
sent and no suspension is relied on. Instead, created the persistent guard:
/mnt/share/local/eph/clid-sim-dataset/sequences/three-60s-20261212T0454Z/routes/museum/USER_PAUSED_AFTER_SEWER.json

Its parent directory intentionally lacks catalog.json. A direct AST control-flow
check of the actual current controller confirms it raises "Incomplete proposal
preserved" before calling any Museum command. It still permits Sewer capture
and controller audit to finish. This expected boundary is a user hold and must
not be "fixed" by deleting the guard and continuing. Machine-readable receipt:
/mnt/share/local/eph/clid-sim-dataset/sequences/three-60s-20261212T0454Z/stop-after-sewer.json

Prepared a Sewer-only wrapper of the existing full independent verifier:
/mnt/share/local/eph/clid-sim-dataset/sequences/three-60s-20261212T0454Z/verify_sewer.py
It runs the unchanged verify('sewer') helper in a fresh process, requires exactly
600 verified positions and complete status, binds the source SHA256, and records
sewer_ready=true but goal_complete=false. Synthetic control-flow checks reject
incomplete/wrong-count/wrong-environment reports and preserve full-goal false;
these checks do not claim actual capture completion.

Durable tmux spear-sewer-finish, initial PID 3232929, runs:
/mnt/share/local/eph/clid-sim-dataset/sequences/three-60s-20261212T0454Z/finish_sewer_then_hold.py
The watcher requires successful controller Sewer audit, the exact expected hold
error, 600 positions, and controller exit. It then runs verify_sewer.py, writes
sewer-independent-audit.json, and sets batch status paused. It never launches a
map or marks the goal complete. Failures leave a failed finish receipt. Inspect:
/mnt/share/local/eph/clid-sim-dataset/sequences/three-60s-20261212T0454Z/sewer-finish-status.json
/mnt/share/local/eph/clid-sim-dataset/sequences/three-60s-20261212T0454Z/sewer-finish-watcher.log

Once sewer_ready_remaining_maps_held and the full Sewer report actually exist,
inspect them and call update_goal(status="paused") to honor the user's conditional
pause. Until then continue verified waiting on the live Sewer collector. The
old full-three audit may report controller stop or remain waiting; it is not
completion evidence. Producer files/source identity/quality unchanged.

## Capture cost investigation, 2026-12-12

Sewer was running at 541 committed positions, 81.6 s/position recently. Source
hashes matched the manifest. Museum guard present. Approximate live log timings
across adjacent positions gave 33.08 s for viewport and 64 off warmups, 43.60 s
for five eight-sample blocks including fitting before left geometry, and 8.05 s
from left geometry to the manifest write. The chat monitoring repeated the
existing background observer. Leave the paused goal and map hold intact.
Use the background observer for routine progress and report milestones only.

Isolated patch, timing.json, benchmark.py and benchmark.json are under
/mnt/share/local/eph/clid-sim-dataset/sequences/three-60s-20261212T0454Z/speed-study
The patch retains readback fences, runtime checks, 64 warmups and 8 samples.
It skips unused lens operations and warmup copies and avoids hash byte copies.
git apply --check and compilation passed. Run benchmark.py with spear-env
Python and OPENBLAS_NUM_THREADS, OMP_NUM_THREADS, OPENCV_FOR_THREADS_NUM all 2.
CPU replay used full-size synthetic FP16 buffers, real calibration and saved
runtime records. Eight samples took 11.23 s baseline and 4.00 s optimized with
matching means, warped outputs and evidence. Single run under concurrent load,
no engine, disk or GPU readback timed. Patch remains unapplied to preserve the
active producer identity. Validate native timing and output on a short pilot
after Sewer finalization before using it for another authorized collection.
