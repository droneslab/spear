<!--
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
-->

# Reusable 100-scene automatic-discovery pilot (in progress)

User authorized: "Okay, proceed with 100-view benchmark which we can reuse
later (so only 900 are left)". Interpret this as 100 distinct fixed-camera
locations with complete production sweeps, not 100 disposable scout frames.
Implement the necessary discovery/gain/storage/recovery integration and stop
after 100 qualified and visually reviewed scenes. **The remaining 900 are not
authorized by this instruction.** Prior hold before Step 2 is superseded for
this bounded pilot only. No commit, push, upstream change or deletion authorized.

Run root:
`/mnt/share/local/eph/clid-sim-dataset/runs/auto-scenes-100-pilot-20261209T001045Z`.
`pilot-config.json` records the immutable proposed recipe, 34 Sewer / 33 Museum /
33 Mall initial quotas, 1,000 eventual campaign total and hard 100 pilot limit.
Camera height defaults to 1 m; an optional question for the actual real-rig
height was sent. User input, if received before selection, overrides the default.
Budget: 750 GiB pilot output cap / 350 GiB minimum free space. NAS remains
read-only. About 8.7 TiB local free and one idle 24 GB GPU were observed before
owned runtime work.

## Implementation and acceptance contract

Parallel agents own separate files: gain-aware dataset/export, parent-based
capture/recovery plus pilot runner, and automatic discovery. Root integrates
the GPU scout and validates native evidence. Only one Unreal instance owns the
GPU at a time; CPU work and source/test work run concurrently.

Use the real grid: 11 powers × exposures 250/1000/4000/16667/66667 µs × gains
0/6/12/18 dB = 220 stereo pairs / 440 arrays per accepted location. Keep 8
renderer samples and 2× rendering. Preserve exact 22 post-warp FP16 RGB parents
per scene, atomic parent/provenance checkpoints and all derived-array hashes.
New explicit gain schedules retain legacy single-gain API/format compatibility.

Frozen approximate gain response:
`DN = round_clip(max(parent,0)*4096*exposure_us/4000*r(gain)/r(12))`, with
`r = {0:1, 6:1.7193062561272137, 12:3.0113834658232648,
18:5.213860325328024}` from the profiled real frames. This preserves the former
12 dB synthetic reference while adding measured relative code response.
Exposure remains a linear synthetic approximation; no hardware gamma, ADC,
black offset, noise or absolute radiometric calibration is invented.

Separate technically qualified, visually reviewed and accepted counts. A file
audit or deferred visual assessment cannot yield automatic acceptance. Root
must inspect pilot views/usable exposure coverage and record reviewed scene
IDs. Only 100 complete qualified/reviewed scenes justify "900 remaining".
Preserve rejected or interrupted evidence in quarantine; do not overwrite valid
arrays or count repeated headings at one point as different locations.

## Native depth bug found and bounded fix

The first engineering scout returned varied RGB but constant
**0.2998046875 m** from `sp_depth_meters_`. That scout is not counted. Local asset
graph and UE shader inspection found the inherited `PPM_SpDepthMeters` uses
post-process WorldPosition reconstruction and a radial-distance expression;
under this capture configuration it measures the fullscreen near-plane-like
surface rather than actual scene geometry. Do not treat that channel as
validated metric optical-axis depth.

The scouting helper now configures the depth component at runtime with native
`SCS_SceneDepth`, `RTF_R32f`, Float32 × 1 and linear output, retaining calibrated
projection. It converts UE centimeters to meters. No asset or native binary was
modified. Nine distortion-aware pixel rays compare rendered optical-axis depth
with actual collision geometry; require at least three correspondences, median
normalized error <=1 and >=60% within `0.10 m + 5%` tolerance. Missing validation
fails closed; three consecutive rejected validations stop discovery.

Actual Sewer engineering check passed all 9/9 ray comparisons, median normalized
error 0.00808, depth q10/q50/q90 = 1.197/1.781/4.140 m. Raw/readback shape is
300×480; RGB and depth share one capture transaction. Evidence is under
`diagnostics/validated-depth-probe-receipt.json` and probe logs/scripts. This
validates the scout measurement path; no completed dataset scenes yet existed
at this checkpoint.

Deployed SpServices SHA256 reverified unchanged:
`4359bfacc9ba37691b7c9e25ebb49e39a60df671d503c05d94c8feb6991957e5`.
Engineering probe engines own and clean up their workers; no unrelated service
was stopped. Reuse current viewer port 8781 when replacing the real-reference
viewer, then stop its superseded server.

## Checks at implementation checkpoint

Passed: 7 new gain/storage/export tests with actual strict CLID consumer;
15 legacy dataset tests; 4 legacy export tests; 9 parent/capture tests;
53 capture/sampling regressions plus 6 subtests; 13 discovery tests; 3 calibrated
scout/metric-validation tests; actual native calibrated RGB/depth check above.
Source changes and tests remain uncommitted. Pilot runner/live viewer integration,
actual discovery, full-sweep preflight, 100-scene runtime and final review/export
are still in progress. Update this note and L1 with actual completion/failure
evidence; do not treat this checkpoint as a completed benchmark.

## Native integration follow-up (still in progress)

The first driver launch hit an SDK assertion because `GetCurrentLevelName`
was given an explicit `WorldContextObject` while the SDK injects that argument
automatically. Root stopped only identity-checked client PID 4113394 and owned
engine PID 4113498. The driver now omits that argument; three SDK/map/quota
regressions pass. Failed setup logs and input freeze are preserved as attempt 1.

The next launch verified the map and entered bounds discovery, then correctly
stopped before tracing because one actor's footprint exceeded two million grid
cells. No candidate/scene was counted. Attempt-2 log, freeze and failed catalog
are preserved under `diagnostics/`. Discovery is being changed to bound the
candidate area near compact colliding indoor geometry while retaining all
actors in actual floor/collision queries; coverage limits must remain explicit.
Do not solve this by allocating an enormous world grid or weakening rig gates.

The driver and full-sweep code now pass 18 new runner/parent tests plus the
earlier capture regressions. It rechecks all physical rig gates and authoritative
interior evidence in the actual capture runtime. The full review receipt binds
config and each accepted scene manifest SHA256; map/native/rig/profile/code
identities are frozen before capture. Partial recovery after a new engine may
require preserving/quarantining a scene when its original frozen world time
cannot be restored; existing parents are never silently mixed with a new world.

Current live viewer: **http://100.90.92.76:8781/**, tmux
`spear-auto-pilot-viewer`, PID 4119072, reading this run root. The old real-profile
server PID 4084544/tmux `spear-real-reference-profile` is stopped; its analysis
files remain. Viewer HTTP fixtures (5 tests), shared display controls, full
220-pair coordinate support and read-only path boundaries pass. Actual browser
checks are prepared for the first completed scene. No other project service
was stopped, and no completed pilot scenes exist at this checkpoint.

## Discovery review/refinement checkpoint (no full sweeps yet)

The first Sewer pass produced 74 validated scout views/39 locations before
three local collision/render disagreements stopped the older control policy.
An exact 34-location selection was recovered from that verified partial pool
without weakening depth or spacing gates (median depth 2.783 m; q50-depth KS
0.081 versus the real profile). Original failure and revalidation receipts are
preserved. **That preliminary selection was subsequently superseded after
visual review**: roof/service-void views and false support-height cases make
the limited pool unsuitable for the final pilot.

Concrete refinements now tested: minimum 2 m floor-to-ceiling headroom; expected
camera height checked against a fresh actual supporting-floor hit rather than
the point used to construct the pose; local depth disagreements reject only
their candidates, while three invalid backend-depth results still stop work;
atomic, identity/checksummed floor/support caches and batched support checks.
Root also requires 2 m headroom again in the full capture runtime. Four scout
validation tests, one additional pilot headroom test and 21 discovery tests pass.

Old Museum/Mall native scouts were screened from their stored live floor hits,
room clearances and reverified depth payloads/ray samples by
`diagnostics/screen_existing_catalog.py`. All original catalogs remain in
diagnostics. Museum: 382 passing views / 191 locations, 33 selected.
Mall: 97 passing views / 52 locations, 33 selected. No full sweep is counted by
these selections. They still receive fresh runtime rig checks and full visual
review before acceptance. Preliminary Sewer falls to 27 passing locations and
25 selectable locations, so its active catalog is explicitly refinement-required.

A fresh single-GPU Sewer refinement is running under tmux
`spear-auto-pilot-sewer-refine` using `diagnostics/refine_sewer.py`; log:
`refine-sewer.log`. Its new data/caches live at
`discovery-stages/sewer-headroom-v2/`; original scout images remain intact.
On a full 34-location result the script promotes only the new catalog into
`discovery/sewer/catalog.json`, preserving original data/provenance. Native
floor scan is complete and support/headroom screening is running at this
checkpoint. All prior setup workers are stopped; only this owned Unreal process
and the current pilot viewer remain for Spear.

After it finishes, run a fresh process:
`spear-env/bin/python examples/flashlight/clid_auto_pilot.py --config <run>/pilot-config.json --phase capture --limit 3`.
This captures one complete production sweep per map. Inspect actual images,
signal-gate coverage and new `temporal_qa.drift.eyes` metrics (unclipped equivalent
DN at 4 ms/12 dB) before continuing `--phase capture --limit 100`.
Pilot-only temporal QA adds five off settling samples plus an eight-sample off
mean, retaining two additional FP16 parents under `qa/end_off`; canonical 220
pairs/22 parents stay unchanged. It verifies hashes, frozen state and off
photometry. Current focused parent/runner suite: 24 passed; capture/sampling/
runtime-contract regressions: 56 passed plus six subtests.

Source is now intended to stay unchanged once `capture-input-freeze.json` is
created. If a runtime issue genuinely requires source changes, preserve the old
freeze and captured evidence, assess whether the pixel recipe changed, and do
not silently claim old data is interchangeable. Final review JSON requires
`config_sha256`, accepted scene IDs and `scene_manifest_sha256` per accepted
scene. Then `--phase audit` and `--phase export` verify the actual final data.
The 900 remaining scenes must not be started on this pilot authorization.

## Three-sweep preflight and lighting-history correction

The native V1 preflight completed **three full sweeps**, one/map, with no file
or geometry failures. They are engineering prototypes, **zero accepted**; do
not start the remaining 97 on the old renderer recipe. Mean scene time was
193.70 s (Sewer ~200 s): about 101 s render/readback, 74 s encoding/writes,
13 s temporal QA plus other stages. Actual viewer browser checks passed all
eight full-grid/close/mobile/read-only interactions after its close-race fix.

Temporal QA caught real previous-light-state leakage. V1 end-off equivalent
4 ms/12 dB RMS drift was ~52–54 DN Sewer, ~642–656 DN Museum and ~730–749 DN Mall.
Mall's cold P0 stayed exactly zero across three disjoint eight-sample means;
after P100 its P0 median decayed 537.7→251→117.2→54.7→25.6 DN per eight captures.
Thus this was actual retained-light history, not merely a cold startup.

Bounded engineering probes and exact FP16 means/runtime records remain in
`diagnostics/mall-temporal-probe`, `mall-lighting-probe`,
`mall-fresh-lighting-probe`, `mall-no-screen-history-probe`, and
`{sewer,museum}-current-light-probe`. One initial lighting-probe startup had a
Vulkan device loss and was retried cleanly; the failed startup log is retained.
The same pose with 260 Static lights switched runtime-only to Movable at
unchanged intensity still had zero ambient: **do not adopt that unproven change**.
Only clearing screen-probe image history reduced, but did not remove, leakage.

The following current-light renderer policy eliminated the practical afterglow
without material probe slowdown (7.7–9.5 s/eight stereo captures):

```
r.LumenScene.Lighting.ForceLightingUpdate = 1
r.LumenScene.Radiosity.Temporal = 0
r.Lumen.ScreenProbeGather.Temporal = 0
r.Lumen.Reflections.Temporal = 0
r.Lumen.ScreenProbeGather.ScreenTraces = 0
r.Lumen.Reflections.ScreenTraces = 0
```

Keep Lumen GI/reflections and hardware tracing enabled. No native SDK/binary or
source-world assets were changed. No radiance-cache unbounded-update override
is needed. New off-return tests: Mall mean ~0.001–0.002 DN/median zero; Sewer
RMS <=0.263 DN, q99 <=0.25 DN; Museum RMS <=2.43 DN, q99 <=10.57 DN. These are
unclipped equivalent-code diagnostics, not certified physical radiometry.

V2 will use these six verified overrides, eight actual P0 stereo warmup captures
per pose, and unchanged production eight-sample/2× capture plus the full real
grid. A bounded spawn-process CPU encoder is being integrated to overlap the
measured 74 s write stage with GPU rendering. A thread alone may not help:
current SDK RPC bindings hold the GIL. Do not change the SDK just for this.
The child must own only scene-array/sidecar writes, never SPEAR/GPU calls;
parents are committed before queueing, at most two powers are in flight, and
root reloads metadata after joining before QA/completion.

The final source/config freeze has **not** been made. Archive V1 dataset/state/
capture freeze/code snapshot intact before applying V2; its three prototypes
must not silently count as the final recipe. Then run a fresh V2 three-scene
preflight, inspect actual full-sweep imagery, off-return drift and worker timing,
and continue to exactly 100 accepted/reviewed scenes without further recipe
changes. Native V2 timing must be measured; do not promise theoretical speedup.

The user explicitly answered **"1m is okay for now"**; 100 cm height is now
confirmed, not an unanswered assumption. Root remains the sole GPU worker owner.
Still no commit/push, bulk 900, NAS write or additional cleanup is authorized.

## Recovery and final V2 launch

After the tool server restarted, root verified no Unreal/capture worker was
active and did not repeat discovery. All V1 prototypes/state/freeze/source had
already been archived under `diagnostics/preflight-v1`. V2 config was present;
the active dataset was empty. Independent recovery review verified all100
catalog locations and found two clear remaining Sewer roof/service-void views.
Root inspected the proposed comparison and replaced only those two with
validated reserve locations, preserving the distance strata. Exact proposal,
old catalog, checks and application receipt live under
`diagnostics/recovery-catalog-review/`. No other catalog or source changed.

Recovery also found a real cached-assessment policy gap. The runner now checks
the expected temporal status, exact normalized thresholds and current retained
input identities, recomputing stale derived assessments rather than trusting a
passed boolean. Forty-two critical tests passed (parent15/pilot11/spawn5/gate11).
No GPU jobs were started by agents.

Final V2 source/config/rig snapshot is `capture-code-snapshot/` (18 helpers).
Config SHA256:
`4f7f744686ae6fc87c151bcf92006a5ae80bcf5c4547edbacc77ed3f9a911bf9`.
One scene each from Museum, Mall and Sewer passed native full-grid parent/file/
geometry/temporal checks and actual full-sweep stereo image inspection. Corrected
native sweep times were140.26/129.63/128.79s; mean132.89s, versus193.70s V1.
CPU writing genuinely overlaps GPU capture; stage times are overlapping and
must not be added as if sequential. Each scene retains440 RAW arrays and24
FP16 parents (22 canonical plus2 end-off QA), with correct gain/metadata joins.

The first3 visual acceptances are SHA-bound in `visual-review.json`. Review
evidence: `diagnostics/full-sweep-review/review-stops0-page001.jpg`,
`review-data-stops0.json`, and `diagnostics/v2-native-preflight3-receipt.json`.
The Museum painting/column stereo, Mall near flat-wall control, and Sewer
equipment stereo are coherent. Localized specular clipping in some brackets
is legitimate HDR coverage; the full grid has usable powered views.

**Full100 capture is now running** in tmux `spear-auto-pilot-capture100`, command
`spear-env/bin/python examples/flashlight/clid_auto_pilot.py --config <run>/pilot-config.json --phase capture --limit 100`,
log `capture100.log`. It resumes the first3 and targets34/33/33. At launch,
97 pilot scenes remained; estimated capture3.5–4h plus final review/export.
Do not treat this launch as task completion. Monitor `progress.json`, inspect
the incremental sheets made by `diagnostics/build_review_sheets.py`, extend
the SHA-bound review receipt, then audit/export actual100. Keep source/config
frozen and the current8781viewer running. The remaining900 are not started.

## Mid-run quality exclusions and controlled resume

All34Sewer and33Museum passed the frozen V2 capture gates; visual batches through
72 are accepted with exact scene/config hashes and preserved contact pages.
After six passing Mall scenes (73total), three later Mall locations failed the
same strict off-return temporal limits and were preserved in quarantine:
`7c487a72becc3370`, `d980986e29df198d`, `0f7c9c1f6699df6b` (scene suffix `-a01`).
Five failure events include deterministic retries; the run stopped at the
consecutive-event guard. No failed scene counts toward100, and no thresholds,
renderer settings or frozen source were changed to force acceptance.

Root inspected the retained pixel metrics: local off-reference changes, with
no file/hash/native failure. A read-only reserve assessment found42remaining
unique qualified candidates and36mutually compatible positions, versus27still
needed. One controlled fresh-engine resume was started under tmux
`spear-auto-pilot-mall-resume`, command adding `--environments shopping_mall_scene`,
log `mall-resume.log`. The CLI first strictly revalidates all73completed scenes;
the initially empty log/no engine is expected while this hash pass runs.
PID113026 rchar progressed46.7→60.3→72.9→81.5GiB at the checkpoint. All current
accepted/qualified data remains intact; resume receipt:
`diagnostics/mall-controlled-resume-1.json`. Continue monitoring rather than
starting another engine or treating partial73as completion.


## 2026-12-09 05:59:58 UTC — capture stopped; controlled lit-view warmup assessment

Authoritative passing data remains **73 scenes**:34Sewer,33Museum,6Mall.
Root inspected the73rd actual stereo wall-control view and extended the
SHA-bound `visual-review.json` to **73accepted**, with immutable batch073
review evidence. `progress.json` still contains72accepted until refreshed;
that stale derived counter must not override the receipt or imply lost data.
The benchmark is not complete:100has not been reached, no final export is
claimed, and the remaining900 are not started.

The full100 worker and the controlled fresh-engine Mall resume are stopped.
The resume completed strict73-scene verification before its engine launch;
its hash-read progress was normal. A fourth distinct Mall candidate then failed
the unchanged off-return gate. Four scene directories are preserved under
`quarantine/shopping_mall_scene/`:

- `shopping_mall_scene-auto-7c487a72becc3370-a01`
- `shopping_mall_scene-auto-d980986e29df198d-a01`
- `shopping_mall_scene-auto-0f7c9c1f6699df6b-a01`
- `shopping_mall_scene-auto-ec78cadea332ea03-a01`

There are6recorded failure events, including deterministic retries. None of
these attempts count toward100. No accepted/passing RAW, parent, config or
freeze was rewritten; no temporal threshold was relaxed. Earlier three-failure
resume/launch descriptions are historical checkpoints, not active-worker state.

Root's lit-startup probe provides new evidence distinct from the earlier
unlit Mall afterglow probe. At a failed lit pose, eight successive disjoint
P0means (64actual captures) rose from~0 to mean14.0933DN /median13.6406DN,
**before any powered capture**. Later return-off means stayed near14DN.
Evidence: `diagnostics/mall-lit-startup-probe/{progress,receipt}.json` plus exact
FP16 block means/runtime records. This supports insufficient capture-view
bootstrap at those lit positions; it does not justify accepting their failed
original sweeps or changing any stored endpoint values.

The sole active GPU job is now tmux `spear-auto-mall-warm64-probe`, running
`diagnostics/probe_mall_warm64.py`; its log is
`diagnostics/mall-warm64-probe.log`. It tests all four failed poses with64
actual beacon-off warmup captures, the full11power acquisition grid with8sample
means, and the existing5off-settle+8mean end-off QA. It evaluates the same strict
engineering thresholds from the original frozen config. Every warmup/probe
record and mean is retained under `diagnostics/mall-warm64-probe/`; receipt
`counted_scenes` is0. No extra child agent launched a GPU worker.

A controlled longer-warmup generation is under assessment. The original73
passing/accepted scenes and their frozen source/config/review remain intact.
Do not retroactively edit or relabel their acquisition policy, silently merge
new-generation claims, or assert100accepted/900remaining before actual verified
collection and export. Inspect the probe, record the generation/recovery choice,
then complete the authorized missing27passing Mall scenes with root as sole
GPU owner. The current8781pilot viewer remains running; unrelated services,
NAS data and repository commit/push state are unchanged.


## 2026-12-09 06:14:57 UTC — warm64 continuation frozen and launched

Native warm64 tests completed on all four failed Mall poses under the same full
11power ×8sample acquisition and unchanged temporal limits. Three passed:
`ec78cadea332ea03`, `7c487a72becc3370`, `0f7c9c1f6699df6b`; examples include
left q95 drift1.1875/8.5/4.5DN respectively. `d980986e29df198d` failed left
q95 at64warmups (34.75DN versus32DN) and again at128 (57DN versus32DN).
Longer warmup is not claimed to fix every viewpoint. All four old failed
attempts remain excluded/quarantined; no original failed data is promoted.

Root adopted a controlled new-acquisition generation, **`mall_warm64_v1`**,
for at most27new Mall scenes. Only P0auxiliary stereo warmup changes from8 to64
captures. The full power/exposure/gain grid, eight-sample/2× integration,
current-light renderer flags, calibration, quantizer/gain arithmetic and strict
signal/temporal thresholds are preserved. The original73passing/accepted scenes,
base config, base freeze, parents and review receipt remain unchanged; every
preserved scene manifest SHA is listed in the continuation receipt. This is an
explicit mixed acquisition-generation provenance record, not a retroactive
change to the first73or an undocumented per-scene relaxation.

Frozen continuation artifacts:

- `mall-warm64-continuation.json`, SHA256
   `d71c0a534376cae20562b747a191f94cb9e4c4528d6b4e30696a0f657d380b94`
- `capture-input-freeze-mall_warm64_v1.json`, SHA256
   `f9e69d08351dde3849aebefdac1c3ff0d46a3ca3cea6e498e9a512a480db2c46`
- `capture-code-snapshot-mall_warm64_v1/`
- `diagnostics/visual-review-before-mall-warm64.json` and
  `diagnostics/pilot-state-before-warm64.json`
- `diagnostics/mall-warmup-decision.json`, SHA256
   `15e0c457904c7854a0fea8a31dd890033ecbf478e70c567318188cc5b0b067ab`
- `diagnostics/warm64-launch.json`, with command, source identity and limits.

The receipt binds base configSHA
`4f7f744686ae6fc87c151bcf92006a5ae80bcf5c4547edbacc77ed3f9a911bf9`
and base capture-freezeSHA
`7d9200f85551a9ca54c21793743d9ab8bd8f9d28dc2fb38b7ae4fa5495fbeec1`.
Twenty pilot tests plus10helper tests passed, with independent review, before
launch. No capture helper or pilot/source/config changes are allowed during
this frozen run; any new failure is preserved/replaced under the same gates.

Active worker: tmux **`spear-auto-pilot-warm64`**, log `warm64-capture.log`.
Command:
`clid_auto_pilot.py --config <run>/pilot-config.json --continuation <run>/mall-warm64-continuation.json --phase capture --environments shopping_mall_scene --limit 100`.
At06:13UTC PythonPID144309 was performing the expected strict revalidation of
all73completed scenes before engine launch; no second GPU process existed.
The former warm64 diagnostic and both older full/resume workers are stopped.
Current passing/visual acceptance counts remain73/73until fresh outputs qualify.

Continue independent actual-RAW review at84/96/100 using the existing CPU sheet
builder and SHA-bound receipts. Root alone extends acceptance and owns the GPU.
Do not report100accepted/900remaining or final export before actual collection,
review, strict audit and consumer/export evidence. The remaining900 are not
started. Only the existing8781pilot viewer remains; no extra server or NAS write.


## 2026-12-09 07:56 UTC — first100 technical outputs; one visual/reference replacement

The frozen warm64 worker reached100technical sweeps, allocated34Sewer,
33Museum,33Mall. Eight recorded temporal failure events cover6distinct Mall
locations: the original4plus `43f5aea08aa4fcfe` and `6895c17c08009834`.
These failed attempts remain preserved/excluded; no gate was relaxed.

Independent CPU review inspected all100actual stereo RAW previews. Root
inspected/accepted batches084/096; `visual-review.json` still held96accepted
at this checkpoint, while `progress.json` reported100technically qualified.
Final original page009 contains scenes97–100 with shared DN/65535, gamma2.2,
fixed+0stops and independently labeled P50 exposure/gain. Scene97near-wall,
98mannequin/shelf and100column/counter were visually approved by root.
Original scene100, `shopping_mall_scene-auto-b3529a4b7cb34537-a01`, remains valid;
the replacement is for original scene99 only.

The reviewer explicitly flagged original scene99,
`shopping_mall_scene-auto-58f29fa017390429-a01`, for root's decision: a very
close dark glossy plane, proxy scene-q50=0.53466m, off-left hotspot and white
lower-right wedge. Selected P50/E66.667ms/G12dB showed1.41%/0.72%clipping,
24joint useful coordinates and passing off-q95drift1.55/1.34DN. The scout
preview shows the same pattern. This is **not a proven void, corrupt array,
stereo failure or temporal gate failure**. Root rejected it as a benchmark
reference-match/visual-quality decision:~85%of depth lies below1m, versus
minimum real scene-q50~0.814m in the frozen unaligned ZEDproxy profile. This
scene-level comparison is approximate and is not a new calibrated hardware or
universal depth threshold.

Root will preserve/quarantine the rejected full payload, apply SHA-bound
acceptance to original97/98/100 (99retained benchmark scenes), and collect
exactly one replacement under the existing frozen `mall_warm64_v1` generation.
Source, base config, calibration, renderer flags, sweep, sampling and all signal/
temporal thresholds remain unchanged. No child agent changed any source,
catalog, GPU job, payload, config or acceptance receipt. The original73prefix
and both capture-generation freezes remain intact. A final100accepted/export
claim awaits actual replacement review and strict CLI export checks.

First100review evidence under the run root
`/mnt/share/local/eph/clid-sim-dataset/runs/auto-scenes-100-pilot-20261209T001045Z`:

- `diagnostics/full-sweep-review/batch-100-review.json`, SHA256
  `0ab767cb97d26575a565b5426a78076a62ef03751c6de2f380517236acc14f17`
- `diagnostics/full-sweep-review/review-stops0-page009.jpg`, SHA256
  `e42a384311c6c0c53f70dc3d2025224a57fe835596e6e3ff98fce0d2b15b0594`
- `diagnostics/full-sweep-review/review-data-stops0.json`, first100SHA256
  `79cddcaab86a174a4f1fe22c01f09e389b7f1653f14c47564649de93674fde6a`
- `diagnostics/full-sweep-review/batch-096-review.json`, SHA256
  `42fdb6c19a9c5efa8591cc328cb68a2a8a86f6ea46db6df151a14ca976a57228`

The first100concern note/page/data must be archived before the replacement
sheet overwrites mutable review outputs. Root retains visual acceptance and
export ownership. Next child action: actual-RAW visual review of the new
replacement only, no additional full-data audit. The remaining900are not
started; no extra viewer/server, NAS write, commit or push is authorized.

At07:58UTC the transition was independently observed: `progress.json` reports
`99_accepted_one_visual_replacement_pending`,99qualified and99accepted;
`visual-review.json` also contains99accepted IDs. The excluded scene99full
directory exists under `quarantine/shopping_mall_scene/`. Replacement candidate
`b165c21641207b7960cd`, location `fe214e35ad7a35a16fef`, is recorded in
`diagnostics/visual-replacement-candidate.json`. The child did not move payloads,
launch capture or mutate acceptance.


## 2026-12-09 08:33 UTC — replacement accepted; final audit/export pending

Replacement `shopping_mall_scene-auto-fe214e35ad7a35a1-a01` completed under
the unchanged frozen `mall_warm64_v1` generation. The engine closed gracefully.
Independent CPU actual-RAW review inspected only this new stereo pair:
P50/E1ms/G6dB, shared DN/65535 and gamma2.2 at fixed+0stops, with coherent
floor tiles, back/side walls, ceiling and partial escalator/railing. Proxy
scene-q50=7.43m is an intentional far control. Selected clipping was0/0%;
off-q95drift3.59/3.84DN passed unchanged thresholds. All440arrays/220stereo
transactions, signal/temporal gate hashes,64actual initial off-warmup records
and frozen generation/source identities checked for the replacement only.
No additional full-data audit was launched by the visual reviewer.

Root inspected the exact page, matched the SHA-bound independent receipt and
accepted the replacement. There are now **100qualified /100visually accepted**,
34Sewer/33Museum/33Mall. Original73prefix remains unchanged; the accepted final
set has73original warm8scenes and27new warm64scenes. Six distinct technical
rejections (8events) and one visual/reference rejection remain preserved.
`diagnostics/first100-visual-review/` retains the original rejected-scene concern
receipt/page/data with the recorded hashes unchanged. Root's immutable
`diagnostics/visual-review-batches/batch-100-final/` archives final review evidence.

Final visual evidence:

- `visual-review.json`,100accepted IDs with exact native scene-manifest hashes,
  SHA256 `dd7f5dce935b09025988e23bc5ed6428cdaa1a5ec1d422cc4313e87b47a73bf7`
- `diagnostics/full-sweep-review/batch-100-final-review.json`, SHA256
  `c3736157290e2f262ed105e7bb2dcd0b105b8f255fab2d78b28baa98fffbc33c`
- Final `review-stops0-page009.jpg`, SHA256
  `a5469a6541e24ff2f74b660385011d81725f694babf4f5ffb04437628ef3d843`
- Final `review-data-stops0.json`, SHA256
  `3ce816e09c7587f7dbbe27578efc4a1cc5dce5b59a1cfd47efe12be29519bc69`
- Replacement native scene manifest, SHA256
  `edb1bd81c4700fb87f5556a8ebf7c83b07500290d208cfd786bf20f8a6e7bcb1`

Root's CLI export is now running in tmux `spear-auto-pilot-final-export`,
PID224685, log `<run>/final-export.log`, with
`--continuation <run>/mall-warm64-continuation.json`. It includes strict native
100target audit, export pre-copy audit/copy and consumer verification; no
standalone duplicate pre-export audit is required. The fresh accepted100scene
derivative V2proof is running in parallel under its existing owner; the earlier
attempt was stopped/archived when the input set changed. **These final checks
and publication remain pending.** Visual acceptance is not a claim that strict
final audits/export/consumer checks have completed.

The existing8781viewer stays up. No further capture, source/pixel/config edit,
NAS write, server, commit/push or remaining900run was performed by this child.


## 2026-12-09 09:03 UTC — native target audit and fresh derivatives passed; export pending

The running CLI's strict native full-target audit completed at
`2026-12-09T09:02:09.869944Z`. Saved `pilot-audit.json` reports **complete**:
100 complete scenes, 22,000 stereo pairs, 44,000 arrays, environment counts
34 Sewer / 33 Museum / 33 Mall, 100 scenes with interior evidence, zero legacy
unverified scenes and an empty error list. Its SHA256 is
`fb02defaa8fe7fec8e9d27ff92fa61cbb04f2bf97a93f997e8dcb1b6be81bb5a`.

The accepted final-input derivative V2 proof also completed/passed. Its receipt
summary reports 100 snapshot scenes, 100 passed / zero failed scenes,
2,400 / 2,400 exact sampled derivative arrays, 100 newly checked scenes and
zero cache reuse. `diagnostics/raw-derivative-receipt.json` SHA256 is
`5556af42bd1161869702db969e59d2a0912ea408449249658c3597803a39fd56`;
`diagnostics/raw-derivative-final-v2-status.json` reports `complete_passed`.
This sampled derivative arithmetic proof is distinct from the native full
44,000-array audit. The stopped first derivative attempt remains archived.

Export is **still running and unpublished** in tmux
`spear-auto-pilot-final-export`, PID224685, log `<run>/final-export.log`.
The durable journal `diagnostics/final-export-progress.jsonl` records the
current built-in `export_source_audit` phase, with zero scenes copied at
09:02:57UTC. Pre-copy source audit, actual copy, final consumer verification
and publication remain pending. The native audit pass alone does not establish
that an exported dataset exists or that its consumer checks have passed.

The external100-scene visual receipt remains unchanged at SHA256
`dd7f5dce935b09025988e23bc5ed6428cdaa1a5ec1d422cc4313e87b47a73bf7`.
Root added copyright to the separate staged `diagnostics/SPEAR_BENCHMARK_QA.md`;
this child did not edit it or an export directory. Existing viewer remains up.
This update only read saved small receipts and edited L1/this note; no extra
audit, force check, GPU job, source/pixel/config or acceptance mutation ran.
Continue the existing CLI through export/publication and final consumer proof;
no duplicate pre-export audit is needed and the remaining900are not started.


## 2026-12-09 09:15 UTC — bounded remaining scout pool and deferred scale-up work

While the existing export CPU worker continued, a metadata-only capacity check
used the frozen Mall catalog, accepted 100-scene progress poses, rejected assignments,
config separation and exact frozen `next_candidate`, `_position`, `_same_view`
functions. The functions were AST-extracted unchanged from the frozen snapshot
and executed on reduced in-memory copies only. No assignment was saved and no
catalog/state/visual-review change occurred. A separate read-only agent checked
the rules and independently reproduced the same counts.

The current Mall selected+reserve list has 66 candidate rows / 52 unique locations.
With 33 accepted Mall locations, 7 excluded locations (6 technical / 1 visual) and
no pending assignment, **9 candidate views at 6 unique locations** remain
individually compatible with the accepted set. Catalog-order greedy hypothetical
additions yield **5 mutually compatible locations**. That order-dependent result
is not a maximum independent-set proof. First exclusion counts across 66 rows are
38 already-qualified, 8 rejected-location, 11 minimum-spacing and 9 compatible;
alternative headings never count as extra locations.

Rules reproduced: same-map accepted/rejected location exclusion; 3D separation
at least 1.5 m; differing-split 3D separation at least 3 m; same-view rejection when
both signatures exist, yaw difference ≤15°, 3D distance ≤4 m, signature dot >0.9995
and absolute proxy-depth-q50 difference <0.15 m. No fresh runtime, signal,
temporal or visual test was performed on these uncollected candidates.

One remaining location has 0.885/0.912 m alternative views. The other 5 have proxy
depths 7.60–9.97 m, with alternative headings at some positions. The residual
pool is strongly biased and cannot support a representative large campaign
by simple blind reuse. This measures the **bounded existing scouted pool**,
not total map capacity, geometric impossibility elsewhere, or guaranteed
future acceptance. Receipt:
`diagnostics/pilot-remaining-pool.json`, SHA256
`1872e7890c6cf8a9dbf33c9419c0bb6b34dcee8b74716494ca45da332be509ce`.
It records exact input/source hashes, compatible IDs, poses, depths and greedy
order. State/catalog/visual-review bytes were checked unchanged after analysis.

Deferred decision D-012: before a later authorized 900 run, use denser/refined
Mall scouting and larger representative pools on the other maps, guided by
the real scene-level reference distribution and existing quality/spacing/split/
view rules. Do not relax quality or assume current reserves are sufficient.
This note authorizes no additional scouting, capture or 900 collection.

The current strict native full-target audit took approximately 30 minutes;
the exporter then entered another full `export_source_audit` before copy.
At 09:11:57 UTC the durable phase journal still showed that phase and zero
copied scenes. Keep the current producer/source/config/physics frozen through
this 100 export. Once final phase timings exist, consider verified audit reuse
and publication orchestration improvements before scaling, with complete
hash/input/implementation binding and preserved consumer/failure evidence.
Do not skip current required checks or claim final export timing before the
journal completes. No source edits, tests, full RAW scan, GPU work, QA/review
receipt changes, export mutation or external/NAS write occurred in this task.


## 2026-12-09 10:37 UTC — final verified completion and published CLID dataset

The authorized reusable 100-scene benchmark is **complete**. Published dataset:
`/mnt/share/local/eph/clid-sim-dataset/runs/auto-scenes-100-pilot-20261209T001045Z/clid-export`.
The export receipt reports 100 scenes / 22,000 stereo pairs, allocated
34 Sewer / 33 Museum / 33 Mall, with splits 89 train / 6 val / 5 test. Each fixed
camera is 1 m above its supported floor. Each scene has the full 220-pair /
440-array schedule, 8-sample integration and 2× rendering. Native and published
RAW arrays are uint16 synthetic RGGB, not native sensor RAW.

All 100 source scenes were visually reviewed and accepted through exact native
scene-manifest hashes. The strict native audit passed all 44,000 arrays; export
source/copy/consumer checks passed. A separate fresh **post-rename/publication**
strict `ClidDataset` check passed 100 eligible healthy scenes / 22,000 pairs, with
inventory fingerprints recomputed. That final consumer check did not load RAW
pixels; full RAW integrity is covered by the pinned native/export audits.
The retained-parent derivative proof independently passed 2,400 exact sampled
arrays across 100 newly checked scenes, zero failures/cache reuse.

Final completion receipt:
`<run>/final-completion-receipt.json`, SHA256
`64c1486210c4cf8f332a780a85a4efe72a6d05f0c36a6c09581c7a0639a4de39`.
It records the source/export/proof identities and exact accepted scene hashes.
The identical receipt is published in `clid-export/docs/`, alongside
`SPEAR_BENCHMARK_QA.md` and `visual-review.json`; directory presence and receipt
SHA were read at this memory update. The external visual receipt is unchanged:
`dd7f5dce935b09025988e23bc5ed6428cdaa1a5ec1d422cc4313e87b47a73bf7`.

Accepted provenance remains 73 original warm8 scenes and 27 warm64 Mall scenes.
The completion receipt confirms preserved-prefix manifest bytes and base
config bytes unchanged. Source/calibration/physics/gates remain frozen. Six
distinct technical rejections and one visual/reference rejection remain
preserved/excluded, including the original close dark scene99; replacement
`fe214e35ad7a35a1` and original scene100 `b3529a4b7cb34537` are both accepted.

Final geometry summary: simulated scene-depth median 2.972711 m versus real
2.846770 m, KS 0.084618. This remains an unaligned ZED-to-FLIR scene-level proxy,
not per-pixel correspondence or certified physical matching. Mean accepted
scene capture was 137.6117 s; discovery, auditing and export are separate costs.
Synthetic linear-exposure/empirical-gain approximations remain documented;
native FLIR RAW, absolute radiometry and sensor-noise certification are absent.

Exact logical NPY storage for the active accepted set:

- Native RAW: 202,757,632,000 bytes.
- Published RAW: 202,757,632,000 bytes.
- Canonical and end-QA FP16 parents: 33,177,907,200 bytes.
- Source RAW + published RAW + parents: 438,693,171,200 bytes.

These totals exclude sidecars, engineering probes, quarantine and caches;
they are not filesystem-wide allocated storage claims.

Capture, export and proof workers finished. Root verified the existing
**http://100.90.92.76:8781/** viewer with HTTP 200, 100 accepted, valid final
receipt and 900 remaining; keep only that current task viewer running. The
remaining 900 have **not** started. D-012 scouting/pool and verified audit/
publication-I/O improvements remain deferred to a future authorized campaign;
no current quality relaxation, source edits or 900 work are implied. No commit,
push or upstream integration was performed. This final child task only rewrote
L1 to a short complete checkpoint and appended this note; L2/workflow updates
belong to root. Published data, QA and receipts were not modified by this child.
