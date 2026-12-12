<!--
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
-->

# Content-rich 300-scene campaign

## Authorization and baseline

2026-12-09: user rejected blank white-wall scenes in the previous viewer and
requested alternatives plus 200 more, for **300 usable scenes total**. This
supersedes the old100 boundary and the prior acceptance of flat-wall controls.
It does not authorize the remaining700, commits, pushes, upstream integration,
NAS writes or deletion of historical captured payloads.

The existing dirty tree, unrelated README edit,500Raanak assets and old100
source/pixel/code snapshots are preserved. New campaign root:
`/mnt/share/local/eph/clid-sim-dataset/runs/rich-scenes-300-20261209T152736Z`.
Historical root:
`/mnt/share/local/eph/clid-sim-dataset/runs/auto-scenes-100-pilot-20261209T001045Z`.

## Content review and decisions

Root inspected all nine actual stereo RAW contact pages; two independent
reviewers inspected100views, with fixed+2stop supplemental views for ambiguous
cases. Retain55:16Sewer,23Museum,16Mall. Replace45:18Sewer,10Museum,17Mall.
The new target is100per map, so **245 fresh accepted sweeps** are needed:
45replacements plus200additional. Full IDs, source scene hashes, rationale,
borderlines and contact-page evidence are in `<newrun>/reuse-plan.json` and
`diagnostics/initial-content-review/`. Blank/surface-dominated walls, near
occluding planes and empty enclosed rooms no longer count as useful controls.
Structured pipes, objects, shelves, statues, framed art and useful architecture
may count after actual stereo review. Geometry/texture metrics alone do not
establish semantic usefulness.

Keep1mheight,11powers×5exposures×4gains,220stereo pairs/440arrays per scene,
8samples/2× rendering, the six current-light renderer flags, scene-light scale,
beacon policy, empirical gain model and strict temporal limits. Final300 means
66,000pairs/132,000synthetic RGGB arrays. Scene-distance matching remains an
unaligned ZED-to-FLIR proxy. No measured ADC/noise/radiometry certification.

## New implementation and observations

- New runner `clid_scene_campaign.py` owns the fresh300config, explicit reuse,
  metadata writer lock, review decisions, quotas and publication. It does not
  stretch the old100continuation receipt or rewrite imported scene manifests.
- `clid_scene_integrity.py` deeply validates imported source bytes once,
  hardlinks only immutable NPYs and independently copies metadata. Target
  proofs transfer through byte equality/same inodes and fresh full inventories.
  New-scene proofs bind code, complete file fingerprints and scene hashes;
  unchanged proofs support restart/final checks without another cold pixel scan.
  Trust boundary excludes deliberate same-size writes with forged mtime.
- `clid_scene_publication.py` prepares healthy scenes privately, linking
  immutable arrays and independently serializing metadata. It uses the real
  CLID auditor while new data is still warm in memory. Only explicit accepted
  IDs enter the live published dataset; a fresh strict reader validates each
  live index and the final300/66,000counts. Existing older exports keep their
  bytes; new publication is a separate root.
- Old discovery favored the first two headings nearest2.85m, often walls.
  Fresh discovery checks all8headings, expands full bounded AOIs, includes
  retained view signatures in dedup/cache identity, and filters content before
  either selected candidates or reserves. It keeps floor/headroom/full-rig,
  metric depth-vs-collision, spacing and split checks.
- Old scouts skipped production renderer flags and used one moving auxiliary
  frame. `clid_scene_scout.py` now applies/readbacks the same flags, moves the
  main view, settles3actualP50auxiliary captures and keeps matched RGB/depth.
  Scout display exposures are independently selected and visibly labeled.
- `clid_scene_content.py` combines bounded plane/foreground structure and
  normalized texture cues. Ten synthetic tests passed. Offline on the old100
  it rejected41/45unwanted views but retained11/55human-approved useful views:
  deliberately conservative, imperfect pre-screen only. Final actual stereo
  review remains mandatory. Source/policy hashes live in `scout-input-freeze.json`.
- Viewer defaults now select a useful joint exposure/gain pair instead of
  blindly opening4ms/12dB. Fixed display stops remain explicit; no RAW changes.
  Default gallery shows accepted scenes. Same8781URL reused; old owned viewer
  stopped and replacement verified, unrelated services retained.

## Active durable runs and checks

`launch-records.json` records exact commands/PIDs/logs. At this checkpoint:
CPU import `spear-rich300-import`; sole GPU scout `spear-rich300-scout-sewer`;
CPU private/live publisher `spear-rich300-publication`; viewer
`spear-rich300-viewer`, **http://100.90.92.76:8781/**. Read fresh files/processes
before treating these as active. Source import and scouting are in progress,
not completion evidence. No fresh full sweep has yet been counted.

Checks so far:21discovery tests (including content/cache guards),10content,
16integrity,12publication plus7legacyexport regressions,17campaign tests and
9viewer tests pass. Capture orchestration is still being completed/reviewed;
capture-specific source freeze must precede the first fresh full sweep.

## Remaining work

Finish imports; inspect/approve content-rich scout pools; freeze/test the
capture controller; collect missing map quotas with strict replacement and
actual stereo review; finish300native proofs and the live CLID publication;
run final derivative/consumer/count checks and preserve completion evidence.
Keep the current viewer, preserve rejects, and stop at300accepted. Do not
report completion merely because background runs started.


## 2026-12-09 17:26 UTC: targeted Sewer handoff; 55 retained scenes remain the only full sweeps

This checkpoint supersedes the earlier active broad-worker status above.
It records observed files/processes and root's operational decisions; it does
not claim 300-scene completion or authorize changes to frozen pixel sources.
Only L1 and this evidence note were edited for this memory task.

### Accepted data, publication and existing proof

Fresh `<newrun>/progress.json` remains 55 qualified / 55 accepted, distributed
16 Sewer / 23 Museum / 16 Mall, with no fresh scheduled full sweep yet. Current
`publication-progress.json` reports 55 CLID-published scenes, 12,100 stereo
pairs / 24,200 arrays, fresh strict consumer true, no errors; current splits
are 49 train / 4 validation / 2 test. The accepted 300 target needs **245 fresh
accepted sweeps**, including 45 replacements plus 200 additional locations.

`diagnostics/retained-derivative-status.json` is `complete_passed`: 55 freshly
checked scenes, 1,320 expected and exact matches, zero cached reuse and errors.
Its SHA256 is
`6e03d52f3d2754cba58ec398811cab51260b6e9c3f9a756b3037b7440f9c2fb8`.
The original 100-scene data, publication, source snapshots and evidence remain
preserved; their former flat-wall acceptance is superseded only for admission
to this content-rich campaign. No historical payload deletion was performed.

### Controlled single-GPU handoff

Root approved targeted object-vantage scouting while preserving the broad
stage. Broad Python controller459728 and Unreal459757 were interrupted only
through the owned controller and shut down gracefully. Handoff journal:
`operations/broad-sewer-handoff-20261209T171142Z/handoff.json`, SHA256
`c20ec0308b601a0eb50b24dba5172ff37cf34ee68c0151bde8bc7975aaca6bba`.
The preserved `catalog-after-graceful-interrupt.json` has SHA256
`4e5147c89363dc8f63415f1313a4c4dc4f2efa95915075eaf6e9c033407a0473`:
status `interrupted`, 262 scouted locations, 132 content-metric-passing views
at 88 locations. All original broad paths, floor and support caches remain
intact; the archive is not an abandoned/deleted scene dataset.

Active GPU work belongs solely to agent `/root/campaign_design_review`:
`tmux spear-rich300-targeted-sewer-v1`, Python controller PID515948, log
`<newrun>/targeted-scout-sewer-v1.log`. The parent and other agents must not
launch another Unreal worker. The tmux pane was freshly observed as 515948
running Python. Data/publication workers and current viewer are separate CPU
services; no process controls were exercised by this memory update.

Root-approved inputs and exact identities:

| Artifact under new run | SHA256 |
| --- | --- |
| `pilot-config.json` | `9646a55a0da21e693269ebd9eb9e66e224bca50066020e8b6e6b44078dbe5991` |
| `capture-input-freeze.json` | `83785d1c593c4d192ecff71166331a8917ef73edaea595c2bc5bf56dc1df21bd` |
| Frozen `clid_scene_campaign.py` | `fd491a89ea2e7f0cfeb28b08e5ffda472449e612840abe4e4c64f6434f5822e2` |
| `operations/targeted-sewer-plan.json` | `0bc6759ff7797dae9d7de486425376a83e44a38b495d52692f146586900449b0` |
| `operations/targeted-sewer-plan-checks.json` | `559aafd5a3e3ed6da09b4f5d385983fb8ed8270b6bbbb991820a89d90010685f` |
| `operations/targeted-sewer-plan-approval.json` | `60880841ec2901e7e5148bd099352b3144f08426789a28f42dfdc2a518d6a5eb` |
| `operations/targeted_sewer_stage.py` | `10eeec79c7aca40def5cbdf9f81f1d1deb03e66037afd888526e6dd9f5a1c2f9` |

The targeted plan uses 477 already qualified cached floor locations near 29
subject proxies from useful views. It checks all 8 headings: maximum 3,816
rendered views, 7,200 s deadline, 6 m subject radius and 35 cm same-floor tolerance.
Subject positions are approximate optical-axis/depth proxies, explicitly
**not object ground truth**. Every new view still needs fresh all-eight
physical clearance gates, calibrated RGB/depth correspondence, unchanged
1.0–6.5 m scene-depth proxy range and unchanged renderer readbacks. The root
approval is **scout-only**; it does not approve a candidate pool, a first fresh
RAW, bulk capture or final dataset admission.

### Content-only review extension and FP16 fix

The automatic content metric rejected 41/45 unwanted historical views but
retained only 11/55 human-approved useful views. Root therefore authorized a
metadata-only manual content-evidence path for clear rich-object false
negatives. `manual_content_override` preserves the original `passed:false`,
reason, numerical metrics and current policy. It requires an explicit reviewer,
concrete visible subjects, `verdict:clear_object_content`, `ambiguous:false`,
independent actual-image evidence, file/pose/scout/renderer/physics hashes and
all unchanged physical/depth/range/known-wall guards. It cannot turn a failed
physical input into an eligible one and is independent of final scout approval.

The review helper's FP16 signal check previously passed a 300×480 Float16 mean
into NumPy percentile virtual-index arithmetic, producing overflow warnings.
It now widens before reduction/percentile (Float32 input, Float64 mean), checks
computed signal and q99 for finiteness and fails closed on NaN/Inf. Only the
nonpixel review helper and its tests changed for that fix; producer, source
RGB/depth arrays and capture configuration did not. Review-helper SHA256:
`fafc7814476fba96a15b472a0b363cd9624bb2f7d3b6f08c4703524b7080a0ff`.
Sixteen focused tests passed, including full size 300×480×3 FP16 input with
RuntimeWarnings treated as errors and explicit NaN/Inf result rejection.
Read-only binding checks on actual targeted pipe views `ff2bef53d88ed17001c9`
and `c2bc1e600f1d86513c17` passed without warnings; preview, linear RGB and depth
payload hashes were unchanged. Review sheets/indices must bind the updated
review-helper implementation; this does not require a pixel rerender.

### Mandatory next boundaries

Root is independently inspecting the first 16 targeted images and followups.
After constructing a representative pool, root must inspect the actual hashed
scout sheets and write explicit `scout-review/<environment>.json` approval.
Only then may the steward proceed to a map's first fresh full sweep; its actual
stereo RAW and exact scene SHA require separate root inspection and
`preflight-approval/<environment>.json` before bulk collection. No manual
content override, numerical prescreen, plan approval or process startup can
stand in for those steps. Stop at 300 accepted with complete native/integrity,
derivative and fresh strict CLID consumer evidence; do not report completion
while only 55 imported scenes are usable.

Keep the current viewer **http://100.90.92.76:8781/**,
`tmux spear-rich300-viewer`, and preserve unrelated services. The historical 100
snapshot, accepted source bytes and frozen producer/scout/content helpers stay
unchanged. No additional GPU worker, source/pixel/approval mutation, NAS write,
commit, push, upstream integration, cleanup or remaining 700 run was performed
or authorized by this documentation task.

### 17:48 UTC continuation

Root explicitly transferred sole GPU ownership to
`/root/native_steward_300_fresh`; the prior steward stood down. The same
targeted Sewer controller remains active. The root independently inspected
all actual quilts in the 60-, 35- and 26-view followup batches under
`operations/reviewer-extra/`, and sent exact content-good row decisions to
the steward for hash-bound diagnostic records. These do not waive the formal
pool approval or first fresh stereo RAW hold. Useful compatible capacity,
rather than the number of alternate headings, determines when scouting ends.

Broad and targeted stages can share a candidate ID/pose while their preview
bytes differ. Derived selection must resolve each reviewed row by exact
preview hash and preserve both immutable parent catalogs; ID-only joins are
insufficient. Still 55 accepted/published scenes and no fresh full RAW sweep
at this checkpoint. A read-only CPU agent is checking existing Museum/Mall
support caches and useful seeds to prepare the next maps without launching
another simulator or changing frozen source.

### 18:01 UTC next-map preparation

A read-only investigation found no historical Museum/Mall preparation caches.
An independently reviewed operator now prepares fresh local floor/support and
object-view evidence within 6 m of the retained useful seeds, using unchanged
frozen helpers. It is stored at
`<run>/operations/next-map-planning/local_object_stage.py` (SHA256
`12bd2a927f1fa97c839deaad7438007503de45c3609609453db0903618cb40dd`).
Its 13 CPU mocked/real-metadata tests passed; they do not establish native
acceptance. Root independently read the code, bounded plans and test receipt,
then validated both plans against the actual immutable files without native
calls. Scope: 868 Museum / 1,123 Mall local columns; 23 / 16 historical seeds;
fresh all-layer floor/support observations, unchanged 8-cell connectivity,
35 cm steps, 1 m height, all eight physical gates and actual RGB/depth proof.
Budgets are 1,500 qualified support points, 600 scout locations, 4,800 views
and 7,200 seconds per map. This is local sampling, not exhaustive map coverage.

Scout-only root approval files are in that directory:
`museum-local-v1-root-approval.json` (SHA256
`c60657f4e33586254bab24cc771dd260530fc014e2353bcc63561d9c7a9fb7e4`)
and `shopping_mall_scene-local-v1-root-approval.json` (SHA256
`31e857746168c8b8d0dfca876fa527812cc3eb95548c518182cf746a32a87099`).
Only the sole GPU steward may launch them, after the preceding Unreal exits,
and only while exact plan/operator/input/map/config bytes match. Separate
formal scout-pool and first actual stereo RAW approval remain mandatory.
No Museum/Mall native process was launched by this preparation or approval.

### 18:19 UTC final content-proof correction

Root found a real finalization blocker: the final verifier required the
original automatic scout content result to be `passed:true` for every fresh
scene. That would reject valid, explicitly reviewed false negatives whose
original `passed:false` is correctly preserved by the frozen producer.
Only nonpixel verification changed; the producer, capture config, calibration,
maps and both input freezes remain unchanged.

`clid_scene_content_lineage.py` now binds each accepted fresh assignment and
its pose/original score to the exact captured catalog, formal scout approval,
actual-image index, pages, thumbnails and preview. For original false results,
it calls the existing strict manual-content validator and pins its actual
linear RGB, depth and independent evidence/page bytes. It preserves false
scores and requires all existing physical/depth/range/policy guards. Exact
scout metadata/page generations are archived before capture by the steward at
`scout-generations/<env>/<catalogSHA>__<approvalSHA>/receipt.json`. The archive
maps original source paths to independently copied, SHA-bound metadata/page
files, so future default catalog/sheet replacement cannot rewrite history.
Final proof rechecks every pinned file and implementation; separate actual
stereo acceptance remains mandatory. No new acceptance was granted by this fix.

Nine focused lineage regression tests and all 11 existing verifier tests
passed. An independent read-only audit identified two input recheck gaps;
both were fixed and covered by the new tests. Current SHA256 values:

- `clid_scene_verification.py`: `8ced2c8a50bf4b2053a80f48d0cc606255e04186d4534302f74625cfd646d40f`.
- `clid_scene_content_lineage.py`: `780045d540b39c9207449cf857f348f277433cec071c051ae2a11771788faab6`.

The verifier's source identity change invalidated its earlier derivative
cache. Root preserved all 55 old receipts and the old verifier/status under
`diagnostics/retained-derivatives-before-content-lineage-fix/`, then reran the
55 retained proofs in CPU tmux `spear-rich300-retained-derivatives-v2`.
At 18:17:42 UTC, **1,320/1,320 fresh sampled arrays passed, 0 failures and 0
cache reuses**, with source SceneJSON unchanged. Current status SHA256:
`130800fd0ea191e90e05390ba21c18dc6a92a9d1279f91107b67953b04290809`.
Log: `<run>/retained-derivatives-v2.log`. This replaces the earlier proof's
live status; it does not change the 55-scene dataset's content acceptance.

Sewer remains in the same single owned targeted scout at this checkpoint:
428/477 planned positions and 2,560 rendered views. No fresh full RAW yet;
the first actual generation/assignment lineage must be exercised before its
bulk preflight hold is cleared. Root and steward are continuing toward 300.

### 18:41 UTC Sewer formal pool

The single targeted scout finished cleanly: 477 planned locations, 2,812
rendered views, 4,382.82 seconds. Controller 515948 and Unreal 516037 exited.
Exact terminal catalog SHA256:
`29824b729935e4f7fad0f810b1bc07ea5533841b6e0ff189896d15e8b934a75b`.
Both raw broad/targeted parents remain independently preserved.

Adding useful locations changed the one-pass greedy selection from a prior
81 to 82, despite a feasible 84-position set. Root authorized a sampling-order
refinement with unchanged frozen `D.select_candidates`, physical/depth/content
guards and 1.5/3 m spacing: replay the exact prior 81/root-review source bytes,
then three explicit additions, then three further margin additions. This
produced 87 selected / 121 reserve views. Separate smaller reference-bin passes
are explicitly recorded as approximate distribution matching, not a joint
95-bin pass or a maximum-packing claim. Nine focused CPU tests passed.

Derived operator SHA256:
`f2a836fbf3f577431ffacf4b398b1f8583dcdfa3c3712c690d4bde3ba2acf0aa`.
Proposal `operations/derived-sewer-proposals/20261209T183309934725Z/proposal.json`
SHA256 `1759c930ddaa671d1e84aadb255d680374ef38a1151655c3ae1abc9dc89bff20`.
Root independently checked all 87 selected positions against retained/excluded
views and exact source/audit hashes, then approved adoption only. The steward
adopted the catalog atomically, archiving the previous canonical bytes.
Canonical SHA256:
`57da955a719504ebba1d80130f39812f9543b652a22fd0acd7efcb5bb05e8434`.

Root then actually inspected all 208 presented views on 13 formal scout pages.
Formal rejection superseded two earlier diagnostic misinterpretations:
selected rows 60 and 75 are mostly walls with thin wires/conduit. Eight more
reserve views were rejected for door/blank-plane dominance or peripheral
objects (90, 131, 136, 145, 147, 168, 169, 176). No old evidence was rewritten.
Formal approval therefore permits **198 candidate views, including 85 selected
positions for 84 fresh Sewer sweeps**, with all full-RAW gates still required.

`scout-review/sewer.json` SHA256:
`3708340eaf7c67e08e8d983c7ad4b63f4ee925fe42c73173ec45abbaf83afd24`.
`review-sheets/scout/sewer/stops0/index.json` SHA256:
`c23549d0be94954b3e7b3b157d0fc11ccf811299f9b50d70f3d423de82794322`.
The real scout-approval validator passed. Root authorized the sole steward to
archive this exact generation and launch the frozen Sewer collector. The first
fresh actual stereo sweep still needs root review, accepted-state persistence
and actual False-content lineage verification before root writes its separate
preflight approval. No remaining-700 or extra GPU discovery stage was approved.

At 18:44 UTC the steward reported exact generation archival and the first
Sewer collector launch: PID576012, tmux `spear-rich300-capture-sewer`, log
`<run>/capture-sewer-v1.log`. The archive receipt is at
`scout-generations/sewer/<catalogSHA>__<approvalSHA>/receipt.json` and has SHA256
`e2854673f652d3164571a51b9bf15605fc42bf8cbf0b5e697da7ef0ea61a8b6b`.
The actual content-lineage resolver successfully read all224archived files:
one generation, zero scene proofs. Evidence:
`operations/actual-sewer-scout-generation-proof.json`. This verifies the archive
interface only; the first actual full RAW and its separate preflight approval
were still pending. The same viewer and publisher remain active.

### 18:53 UTC first fresh acceptance; bulk Sewer released

The first actual full sweep is `sewer-rich300-8606e3415606f560-r01` (candidate
`d1ac46108924d8281d07`, original automatic content score false). Scene SHA256:
`13156d81e34f8f9787c4558b82064d04eda4b909530e2e85ed665e55136ff244`.
All220pairs/440arrays passed unchanged signal/temporal/native gates and24/24
sampled derivative checks. Root actually inspected both stereo RAW views at
P50/E250µs/G12dB/sharedDN65535/gamma2.2/+0stops: clear foreground corrugated
duct and bounded orange coupling, with depth context. Clip fractions were
0.41%/0.47%. Its acceptance was written externally and persisted by the sole
collector before release; no data or original content score changed.

The actual lineage exercise exposed a strict join bug: the frozen writer rounds
pose floats to9decimal places, while the new verifier compared unrounded scout
floats. Only the nonpixel helper changed to compare with the existing frozen
`dataset.canonical_pose(candidate.pose)` exactly. A regression rejects changes
beyond that representation. Ten lineage tests pass. Current helper SHA256:
`d3226f6a9e59484a7c9f162ae9ee95153063d725d304553fb16d8106da220a66`.
The verifier file8ced2c8a… and all capture/scout/config freezes remain unchanged;
the refreshed55/1320derivative proofs remain valid.

Actual accepted false-content lineage then passed with1scene/1manualFalse and
230pinned inputs rechecked. Proof:
`operations/actual-first-raw-content-lineage-proof.json`, SHA256
`07662d37b396c92fbeeb85d2eca22b79d34a36c64ecb02d1230691c4f30a6de6`.
Root wrote `preflight-approval/sewer.json`, SHA256
`663a63371c59e4c44ddf305d40cb76a4d62f1afd60ab67922dca17893c39e121`,
releasing the same frozen collector toward100accepted Sewer scenes. First
measured capture duration188.98s includes its first-pose work; do not extrapolate
an exact final ETA from one scene. Current56accepted/published=12,320pairs /
24,640arrays; second fresh assignment has started. This is not300completion.

First actual stereo evidence is immutably copied under
`operations/raw-stereo-reviews/sewer/first-13156d81e34f8f97-ade17a8c05c0a8c0/`.
Its receipt maps original index/page/eye-thumbnail paths to exact archived copies.
Index SHA `ade17a8c05c0a8c0328b6254f51814ee55849b1e7f8fc1fb40728b809c9469ad`;
page SHA `bb1c647cf5afe31d1372bdc456679d8fe74e2ecf80c607b7463e32cc2621e2d8`.
Later pending batches must archive before reusing default page paths, and root
decisions should point to immutable copies. Any later same-ID manual-evidence
rebind must use a new content-addressed path, preserving old captured references.
Sole GPU steward remains `/root/native_steward_300_fresh`; controller576012 /
Unreal576211, tmux/log unchanged. A fresh-context CPU-only RAW reviewer supports
the steward; it cannot mutate source, data, approvals or simulator state.

### 19:17 UTC first bulk batch accepted/published

Root actually inspected all six stereo pairs in the immutable first bulk page
and accepted all six (clear pipe/coupling systems or overhead duct in both eyes).
Independent CPU reviewer and sole steward corroborated the actual image review.
Archive folder: `operations/raw-stereo-reviews/sewer/940493db142a0c26885642075abb7847f8ad78e261c45dc113c3876af5169349/`.
Its index has that same SHA256; page SHA256 is
`1806d70060c5f12b43b85ce29680caef34ed91c47d33d7e17aee49279a1f35ff`.
Root wrote immutable per-scene decisions under `operations/root-stereo-decisions/sewer/`
(index-SHA filename), SHA256
`1a6d4c69cdc8ac213b725b0be93b2cea87ff126e5c37bbb1393a6d994ff91796`,
and merged their exact scene hashes into external `review-decisions.json`.
Only the existing collector persisted acceptance at its next boundary.

The actual lineage checker then passed on all seven accepted fresh scenes,
covering four original-false/manual cases and three original-true cases,
with248pinned inputs. Proof: `operations/actual-first-bulk-content-lineage-proof.json`,
SHA256 `8eb31fac13c02ededff905d44c8b6f15234a44221f5c8ff1aaa53c82008602bb`.
No source or capture-quality changes were needed. Current62accepted/published
=13,640pairs/27,280arrays;64qualified and2pending at the check. Publisher
reported no errors. Collection continues under the same single controller;
six-pending batches are archived before review, with no automatic acceptance.

### 19:40 UTC second bulk acceptance and finalization audit

Root inspected all six actual stereo pairs in the second immutable batch and
accepted all six: pipes/supports, equipment cases, flanged/overhead ducting,
layered pipework and a substantial foreground barrel. Index/archive folder SHA
`90d2d40999c42fffa054a75d1ded09130e585cf3e64e0639d539a7ed2c019342`;
page SHA `ade68d4c8741c2e80b386098792810d7249ed1410a8a1805579c09ce9321e075`.
Authoritative root decisions are in `operations/root-stereo-decisions/sewer/`
with that index SHA plus `-v2.json`, SHA256
`c4c5700af469541f7c3b774ab8a1109376d20c9b8d6c24f37f1c062bb92bab52`.
An initial wording error repeated barrel/pipe framing notes on every scene;
v1 was preserved and corrected per-scene v2/canonical notes were written
before the collector's acceptance boundary. Acceptance, scene hashes and
actual image evidence were unchanged. Current68accepted/published=
14,960pairs/29,920arrays;72qualified/4pending, no capture/publication failures.

A separate read-only finalization audit found no concrete completion blocker.
An actual fresh published scene satisfied440RAW hardlinks and442independent
JSON metadata joins. Publication can finish while native root state remains
in progress, then frozen main finalization marks native complete; stable scene
receipt-set comparison and a fresh post-finalization manifest hash avoid a
self-reference cycle. **Wait for the300-scene/66,000-pair export receipt before
the sole CPU finalize invocation**. No source/data/runtime changes were made
by this audit. Remaining232fresh acceptances are still required; do not report
300completion early.

### 19:51 UTC first actual content rejection exercised safely

Root inspected the third immutable batch's six stereo pairs: accepted five,
rejected `sewer-rich300-fab1bfc22725f098-r01` because the reel/fan is largely
cropped away and broad stained panels/beam dominate. This supersedes its scout
eligibility; technical qualification alone did not admit the scene. Actual
SceneSHA `1d1409dc520f8a160b77037f6d5f23c47abc7747fddc5ae08d91b8600e837d4b`.
Archive/index SHA `c59fdcd52872514aa48cf1fde620b326ae3ab83a17153d7193de13f181556b65`;
page SHA `d836ce1a99e9b3fd6d3d5bc2e9286134cf981a89fbec67e1a779a8b612d0a50f`.
Immutable root decisions (index-SHA filename under `operations/root-stereo-decisions/sewer/`)
SHA `13b98e28ee2b35b4fa8a4f3403afae3c28545792da3c2600af6505479cad4f79`.

The existing collector applied five accepts and performed its locked quarantine
path for the rejected scene. Root verified its SceneJSON remains at
`quarantine/sewer/sewer-rich300-fab1bfc22725f098-r01/scene.json` and it is absent
from the public CLID export. No payload was deleted. Current73accepted/published
=16,060pairs/32,120arrays;75qualified/2pending, no technical capture failures or
publication errors. Continue toward100accepted Sewer scenes; the collector
must use qualified alternatives if later content/temporal rejections consume
the remaining candidate pool. No quality or spatial gates were relaxed.

### 20:14 UTC fourth review and bounded replacement evidence

Root inspected the fourth six-scene stereo page: five accepted and
`sewer-rich300-a6d1157864d25cd6-r01` rejected for a wall/skirt-dominated view
with only narrow conduit/cable strips. The other five have substantial pipe
assemblies or a receding floor pipe with brace/barrels/arch context. The
independent reviewer initially proposed all six; root and steward applied the
stricter primary-object framing criterion. No count pressure waived content.
Index SHA `af7a2f13c772ef1e36bc5a048987c659d82d624a26e9d871e2af5e9501459056`;
page SHA `1745602804d6e5493a3db53e5dd16dafe7ae67cf1693a4e9ad2f7f3749f87aad`;
immutable root decisions SHA
`013c8ceeb2747deee3aa8b967910166579ab9d08a94cec79b00d5c42a022ac89`.
The existing collector preserved the rejected scene under `quarantine/sewer/`
and root verified it is absent publicly. Current78accepted/published=
17,160pairs/34,320arrays;82qualified/4pending at the check, no technical or
publication failures. Both visual rejects remain preserved, never deleted.

Root and steward independently checked future capacity after both rejects:
83remaining approved selected locations plus16retained=99if all future views
pass, with no currently approved reserve compatible with that whole set.
This is a conditional selected-pool count, not a map capacity maximum.
The CPU-only existing-image auditor opened106unreviewed terminal previews at
21compatible locations and found4clear pipe headings at2locations; root and
steward independently opened the compact quilt and acknowledged all4as useful
content, preferring rows1/2 for distinct locations. These are substantial
flanged brown pipes plus broad corrugated duct/collars, not thin wall strips.
Both remain original metricFalse and need strict manual bindings/formal approval.
They fit the future83+16and each other at2.828m under unchanged split/view rules.

Evidence: `operations/existing-reserve-audit/20261209T201206Z/`:
`clear-pipe-candidates-quilt.jpg` SHA
`e9898fa1555b5298fd65168805158b648165a58d7e76c3f4a17cc2482949e0ad`;
index SHA `4a7fd268e4af50364aea38210686d006ecf02a40a154fdb4506c281893d85f38`;
audit receipt SHA `d13f224ace0e3a130e38d72ad977259989294d7f84a6afeb03aa7fb37438038d`.
Preferred candidates `7a5380e55b20b86b9ada` /`993990c8817816184f6a`.
Prior bad headings and both actually rejected locations stay excluded.
The steward will prepare a separately preserved revision; no active catalog,
approval, captured assignment or native process was changed. No extra GPU
discovery stage is currently needed or authorized by this diagnostic result.

### 20:23 UTC fifth batch

Root actually inspected all six stereo pairs and accepted all six in fifth
batch index `810ebda0a665f31ceae63ee612fdac115a029f209fe72c2b63af94dce216d053`.
Substantial pipe/collar, duct/bracket, boxes/elbow, pipe bank and barrel/arch/coil
subjects remain clear in both eyes. Page SHA
`a4bb10a13555c7de081cd1967c6a04fdcc8cfc15fdb4a6e05f08576670576aa6`;
root decision SHA `d2964d5ab8e4a7c17fc66bb03fd46f5060aad040bf68c69b70d5f8654a2c10fb`.
Collector persisted and publisher exposed all six:84accepted/published,
18,480pairs/36,960arrays;85qualified/1pending, no technical failures or
publication errors. Two visual rejects remain quarantined. Keep collecting
and actually reviewing to300; this checkpoint is not completion.

The four new existing-scout pipe headings have now passed strong manual
bindings with original metricFalse preserved; content decisions are in the
existing-reserve audit directory. Future revision preparation is CPU-only,
with current accepted rows/old source generation immutable. No active catalog,
approval or native process change has occurred.

### 20:44 UTC sixth batch and prepared revision

Root actually inspected all six stereo pairs, accepted rows2–6 and rejected
`sewer-rich300-17d5ace9a7269127-r01` (wall/brick dominates; barrel/stacks peripheral).
Index/archive SHA `acdd5c4f5a6468fe4d1c04b27083466bbb5059009550a68eafc16ef6bd1fa155`;
page SHA `c23cfc491109943cbd3cf8ff0847e273e296ac7391c1e635c0d0b061e07fb7d7`;
root decisions SHA `805b33e38ce26a872f61676c06656f8f31cfd151ce46c7b7e97657fdf586649f`.
Collector persisted89total accepted /50Sewer accepted,91qualified/2pending;
publisher89/19,580pairs/39,160arrays, no errors. Three visual rejects are
preserved; no technical failures. The conditional old selected pool is now
82+16retained=98. The two reviewed replacements reach100only if all future
selected scenes pass; quality rules remain unchanged.

Prepared revision operator:
`operations/sewer-revision-planning/revise_sewer_catalog.py`, SHA
`026417db3d9e10fdad57862f265ceeb1202f9586caa4776a4414fb72274a1d0d`.
Nineteen fixture tests passed, all199candidate hardguard/manual checks passed
at the earlier dry snapshot, and old accepted records/reference assignments
were preserved exactly. Root read its source and final guard additions.
Prepared receipt SHA `572d40847cf404c38720f5382337e93e615478b1c7be605b9501c045ff6ab189`.
The dry proposal `20261209T203037171966Z/proposal.json` is permanently
non-adoptable and already predates the third rejection. Re-propose with
`--boundary` only once no native process/writer or unfinished assignment remains,
using **spear-env Python**, then obtain exact root adoption-only approval,
fresh formal sheets/approval and a new generation archive before resuming.
No active metadata, frozen producer/config or pixels changed in preparation.

### 20:58 UTC seventh batch

Root inspected all six actual stereo pairs and accepted all six in immutable
index `4fa445afff6c6d5edab0c7abc2873aedd8199fafd192cb73293b20b27cbdb221`.
Primary cases/hose, floor pipe with braces/barrels/arch, bracketed duct,
three barrels, large coupling and dense pipe bank remain clear in both eyes.
Page SHA `e49635123f53e8d993d4a0c17bba7da7c381e402588843a57b24812f5c817121`;
root decisions SHA `d373446a4c79c46ea87a9239ec57621bc9ac29d5a745393547d414a9b88bf4a5`.
Current95accepted/published=20,900pairs/41,800arrays;96qualified/1pending.
Sewer56accepted, no technical failures, three preserved visual rejects.
Continue unchanged collection/review to300;205fresh acceptances remain.

### 21:15 UTC eighth batch /101 usable scenes

Root inspected all six actual stereo pairs and accepted all six from index
`cee6c983dcb1eaf3109df9df7dc1fd4c5a9f979ef20da61ceafcbff83b8728da`.
Pipe banks/supports, arch/barrel/case, bounded flanged/capped pipes with tray,
boxes/red barrel/cone and multiple substantial pipe lines remain clear.
Page SHA `c1376d4265dffc1aa6aaeb8b09415e1039e0d38ac952d68a8fc6fe9bcc4c1907`;
root decision SHA `50018f721ffeb45bd20a4dd7a74cd1a5c4319404f77fe6277a5fac18e467cf3a`.
Current101accepted/published=22,220pairs/44,440arrays;102qualified/1pending.
Sewer62accepted; zero technical failures, same three visual rejects preserved.
No capture/config/source changes. This exceeds100usable scenes but does not
complete the explicitly requested300;199fresh acceptances remain.

### 21:35 UTC ninth batch and reserve recomputation

Root inspected all six stereo pairs: accepted rows1,2,5,6 and rejected rows3/4.
`sewer-rich300-22963e00a189512e-r01` has a recognizable but peripheral barrel
behind dominant close column/crossbeam/dark architecture;
`sewer-rich300-a3c8bd2c07c51786-r01` is wall/skirt-dominated with narrow conduit
and cable strips. Both are preserved through the collector's quarantine path.
Index `bbbb9b611bcefb00cac215455273c716e3d327dd0a77edab6234179213135308`;
page SHA `b20798ccedc8b8d5a5feae137d61eed638a6ea0d323259ee006114a01069845f`;
root decision SHA `611824166c154b0e0188631de09825aa2c43ecc0cf04290f34f73a0b45fdb52d`.
Current105accepted/published=23,100pairs/46,200arrays;107qualified/2pending.
Sewer66accepted; five preserved visual rejects and zero technical failures.

After all five rejects, future80selected+16retained+2reviewed new pipe points
gives98conditional scenes. The refreshed CPU audit found one already formally
approved reserve that fits the full set and exact main order:
`b8642f68f48fd51d88a8`, location `ae550646c28ff99b273d`, three central equipment
cases in post/grille context. Conditional99is not actual acceptance or a map
capacity maximum. Proof:
`operations/existing-reserve-audit/20261209T213517Z/approved-reserve-capacity.json`,
SHA `d1f92e0086acc72e1addad1b65e56980a3ab590f9e1df73fcf62af32f43c62f9`.
The auditor is searching newly freed existing raw headings; active native
capture/catalog/approval remain unchanged. Further qualified replacements
remain necessary; no content/spatial/technical gate may be weakened for counts.

### 22:10 UTC tenth/eleventh batches and extension need

Root inspected both six-scene pages. Tenth: four accepted; two rejected for
wall/column dominance or a sparse cropped pipe/flange corner. Index
`acb409661d80bbb696dfe9420214c30f010ddd413a10e7d4c8a3a242f93ed000`, root decision
SHA `3e2b4d40b70427d337373bfff9e03143dc1fad2646657afde52047258bf92808`.
Eleventh: five accepted; `sewer-rich300-8ba77fdd2ece89bb-r01` rejected because
the foreground grille obscures the dark machinery. Index
`0a036cdad39c90e5081a1dd83dc53bcb5654b4ff5546331e856f008c69c45524`, root decision
SHA `4ea7257d2d373931fcad3a07fbaccae69cdf368c884e63085b158137622ef238`.
All eight rejected captures remain preserved and excluded publicly. Current
114accepted/published=25,080pairs/50,160arrays;116qualified/2pending,
Sewer75accepted, no technical or publication failures. Goal remains300.

Further CPU audits exposed the current-order shortfall, not a map maximum.
Root/steward inspected and acknowledged two more existing raw locations:
`19e46f263c41bcc92e7e` (original True; full drum, vertical/flanged pipes and
equipment/crate cluster) and `6db794a3b1672552ea51` (original False; large bounded
flange junctions, bend and downward return). The latter's cropped continuations
do not hide its primary junction geometry. Original scores/pixels stay unchanged;
actual full RAW framing remains mandatory. ACK files are in
`operations/existing-reserve-audit/20261209T213517Z/` and `.../20261209T215422Z/`.
Strong guards passed. Together with the two earlier pipe locations and the
compatible approved equipment-case reserve, these still leave a conditional
shortfall after later rejects. No count/quality waiver or active edit occurred.

Prepared separate v3 revision source:
`operations/sewer-revision-planning/v3/revise_sewer_catalog_v3.py` SHA
`28ffcdfffe80e535840edb954b98128be3fa68d17d9a85d8d882fb70668758e6`.
Twenty-four fixture tests passed in spear-env. Its old dry proposal is historical
and permanently non-adoptable; it preserves exact accepted/reference records,
promotes the reserve without changing its dictionary, and supports unchanged
True and strictly bound False inputs. Receipt SHA
`6ae8f8e85c50a32304d9a04f54298861ea963dc54a4beed6e96b58cbcd4cf2d3`.

Root authorized CPU-only preparation of a bounded cached targeted extension:
reuse immutable5000support cache and actual-RAW-approved object neighborhoods;
exclude current accepted/rejected/planned buffers and initial477; roughly
100–150positions /800–1200views /3600s, safe stop-request boundary, aim for
~10useful compatible reserve locations. Preserve every existing physical,
range/depth/renderer/content gate,1mheight and full RAW recipe. **No launch yet**:
wait for natural current-pool exhaustion, inspect/persist any smaller pending
batch, preserve an idle state, then obtain exact root scout-plan approval.
Any revision needs a fresh boundary proposal, root adoption-only approval,
formal new scout review/archive and unchanged producer resume. Never launch
a second concurrent Unreal or adopt a stale dry snapshot.

### 22:44 UTC twelfth/thirteenth review checkpoints

Root inspected both actual six-pair pages. Twelfth accepted five and rejected
`sewer-rich300-a1290392f972c14b-r01` for close frame/grid dominance with small
peripheral cases. Index `d60b2b72512dc8f0b244383461230c3b3152aa3bba716faea01e351982f691eb`;
root decisions SHA `5d1c64484520a3d4cbe44e2bb07e99cc4d9dc158a9c199807ff6fcf692a63b42`.
Thirteenth accepted five and rejected `sewer-rich300-94223bc9080b383f-r01`
for sparse floor/wall/ceiling surrounding a small distant duct. Index
`9e625d0c065a08d4f049210ef395b7043c2ebed5698c47361d07439f60d5e751`;
root decisions SHA `e97066bf1a3f2241bc269bb7ec7e48be79fc9dfd4330d6631d58c6e3c91279ce`.
Current124accepted/published=27,280pairs/54,560arrays;126qualified/2pending,
Sewer85accepted. Ten visual rejects remain preserved; zero technical failures.
Goal remains300, with176fresh acceptances still required.

The separately prepared cached extension source is
`operations/sewer-extension-planning/20261209T220725Z/cached_targeted_v2.py`,
SHA `4d8f3875d1b859a610369771a96d189fe3d0574b5ab112c344c265cce57f205e`.
Root read its source/runtime/context/launch/stop guards. Twenty-two fixture
tests and CPU snapshot rederivation passed. Earlier dry snapshot:5000cache,
158eligible points,57mutually spaced targets/456logical views,64fresh+16retained
actual-RAW seed poses; caps150/1200/3600s. Receipt SHA
`9c9d4d241ea945273dcb7547628fdb7d02c0927dc75263be6cad3f881482e1a0`.
It is permanently non-launchable and predates later captures/rejections.
No source, pixel or active-generation changes occurred. Rebuild at the real
idle boundary and obtain exact root scout-only approval before launch.

### 23:08 UTC first generation exhausted; cached scout authorized

Fourteenth actual RAW review: Root accepted five and rejected wall/low-band
view `sewer-rich300-07eb159f38f34601-r01`. Index
`ab25cf9aa6bc34f538e5e640029851cd6ecf46a580bf5a85190a90189383778a`;
root decision SHA `dbbde5721cc61ed8060ebdc9cf0e0bbb749584bf9240e6540c027dfbc4c952c7`.
Controller576012/Unreal576211 then exited naturally with the expected compatible
candidate-pool exhaustion error, not a technical capture failure. The final
reserve `sewer-rich300-ae550646c28ff99b-r01` was inspected in both eyes and
rejected: large close post/grille dominate, cases too small/distant. Index
`6870e77fdd11e3a6b39612231ce74e9a8d4723fd14b3d400e8394887771785de`;
root decision SHA `ee5d412a3ab874269972580b32a046df15cfd6b9e0ede61e176a1f9f60b1e5f2`.
Its old v3 reserve-promotion plan is now historical and must not be re-admitted.

The sole steward preserved boundary/log/state evidence, ran only the reviewed
CPU refreshes, and reached fully idle Sewer90accepted/90qualified with no
pending/unfinished assignments and12preserved visual rejects. Neither native
PID remained alive. Boundary directory:
`operations/sewer-final-idle-boundary-20261209T230526Z/`.
Current129accepted/published=28,380pairs/56,760arrays;171fresh acceptances remain.

Root reviewed the actual idle cached-extension plan:
`operations/sewer-extension-planning/20261209T220725Z/plans/20261209T230557791040Z/plan.json`,
SHA `d63bfba22c8ce2a93f18409b2c967b3aea64e6e1bab9d568fa4449beaf3ca510`.
Operator remains4d8f3875… above. It binds74fresh accepted RAW seeds +16retained,
all12failed locations, immutable5000support facts and protected buffers;
209eligible cached points yield64mutually spaced targets/512logical views.
Caps150/1200/3600s and all1m/physical/depth/range/renderer/spatial/content guards
remain unchanged. Rejected reserve may remain protected geometry, never an
eligible future capture. Its original477locations remain excluded.

Root wrote scout-only approval in the plan directory,
`root-scout-only-approval.json`, SHA
`9e9530a4c72994e6128b2bdb390ca6517fcff78eaf40dbdbd6382df40ae5875b`,
and ran the actual read-only `validate_launch()` successfully. The sole steward
may launch only this exact one scout after a final process/hash check. No full
RAW, candidate or final-data acceptance is granted. Terminal actual-image pool
review, fresh revised catalog approval excluding all12actual failures, formal
scout approval/new generation archival and actual stereo acceptance remain
required before/use during RAW resume. No source/config/pixel mutation occurred.

### Targeted-v2 continuity transfer

The approved scout launched durably as controller731445/Unreal731961, tmux
`spear-rich300-targeted-sewer-v2`, log `<run>/targeted-scout-sewer-v2.log`.
At the fresh steward's read-only orientation it had30locations/191rendered
views/132hard-qualified candidates, no automatic semantic admission or error.
Root read `operations/NATIVE_STEWARD_TARGETED_V2_HANDOFF.md`, SHA
`d216b4d81b17130460e189cafb0609a9f6852259b7a1ef84f62247d531794fbe`.
`/root/native_steward_300_continuation` verified that exact handoff, repository
instructions and all live processes/source/plan/approval/data hashes, then
reported ready without mutations. Root explicitly transferred sole native/GPU
authority; `/root/native_steward_300_fresh` confirmed stand-down and read-only
availability. The actual scout remained untouched and running. Root retains
binding adoption/formal-scout/actual-stereo decisions. The old RAW reviewer
also stood down; a fresh CPU reviewer may be assigned later. No pause,
completion, extra native instance or source/data/approval change was implied.

### 23:39 UTC targeted-v2 review, v4 adoption and RAW resume

Targeted-v2 ended naturally:64locations/349actual renders/219hard-qualified rows
at46locations in658.57s; both731445/731961 exited. Terminal receipt
`operations/sewer-targeted-v2-terminal-20261209T232201Z/receipt.json` SHA
`3036ed2c4c7d8c93e8bcc283f6ccde8c64654235ad7e59742dfa77f8a0121ad0`;
terminal catalog SHA `9cf7d57e515984528c0868aceb38ac6592d70bba04fe911aaba7b353205b1856`.
Root and steward actually opened all11new primary-object views on compact quilt
`operations/targeted-v2-visual/20261209T231705Z/clear-primary-objects-quilt.jpg`
(SHA `fde2365df1f6162ca8399a31c23bab30ed434bf365283957e81eb5474b47cc3d`).
All11were content-acknowledged; exact terminal/source/preview joins and guards
passed,8originalFalse inputs gained strong immutable evidence and3True inputs
stayed exact/no override. ACK SHA
`b299406cc2225851c8b98f60ddb84efe0d1d5d4b772a3e62b01a37ad89aefacb`.

Separate v4 operator `operations/sewer-revision-planning/v4/revise_sewer_catalog_v4.py`
SHA `aeb53a72febb75a16774384db14ea5a4d61b78a8371e967ebb8b5b5478dc16d5`;
29fixture tests and actual admission/guard reconstruction passed. Root read all
source and independently checked fresh locked proposal
`v4/proposals/20261209T232939579628Z/proposal.json` SHA
`ef27dfd3907ff61756c06a67532ae10186d0eda8ccd5c78480429e2ae7e2aca8`.
All1189input bindings matched, all74accepted fresh dictionaries/references stayed
exact, all12actual failures were excluded, and frozen compatibility replay
passed16retained+89selected=105conditional. New15locations=4previousACK+11v2.
Root's adoption-only approval SHA
`66a58fe6388c7962d902d6f335b307090d0697228686bd7e3c140e1658f2eff7`.
Atomic adoption receipt SHA
`d0141a94a4cce0e86fe109c7950808d03d4e35a2b6f5022280a3b7b1d5239f05`;
current canonical SHA
`150c4cfcbf00006728d2caeb55ee38ce674d53a4033d71191b3e8a0866e44047`.
Old canonical/formal bytes and generation remain independently preserved.

Formal index SHA `d62a077518c7cfb2252a43839c1f7fc9eb7b65b2e6376d6c822e0181c6ca85bd`.
Root opened pages005/006 covering all15new selected images and verified exact
candidate-row/preview hashes for183previously actually reviewed rows. Following
steward flags, Root opened pages010/012/013 and conservatively rejected five
unused reserve views153/179/193/197/198. None belongs to an accepted assignment;
all15new selected and74oldaccepted remain approved. Final193eligible/5rejected.
Final formal SHA
`1c000a1023cd91e5ca4f2b7e6951d0d2dfd368fd5bfec6096ca25716f9ac89c0`
supersedes0c17…; its briefly archived unused generation remains historical.

Final new generation receipt SHA
`248bb0e4cb60191136c41a3e0c0fb3536ad1f1216f90976c1f097c90c2172d1f`.
Actual resolver passed both old and final-new identities/440pinned files/two
generations, zero new scene proofs. Proof SHA
`60eb2083c423f96f98f39447e3cbb3b5fd1a1c18b0653908cbe6750312ea7204`.
Only then the sole steward launched unchanged frozen RAW controller749993,
tmux `spear-rich300-capture-sewer-v2`, log `<run>/capture-sewer-v2.log`.
Launch receipt `operations/capture-sewer-v2-launch.json` SHA
`59cb189fd68f89c15f4103a63367c84c8937938ebc993e35cb5c652f4f8801af`.
Source/config/rig/map/recipe/formal/preflight hashes were checked with no other
native process or unfinished assignment. Root's original first-map preflight
still binds the old accepted first scene; new RAWs still require actual stereo
review. Current129accepted/published is unchanged by launch; need10Sewer then
77Museum/84Mall. No completion or automatic acceptance is claimed.

Steward's detailed transition record:
[targeted-v2 continuation](2026-12-09-sewer-targeted-v2-continuation.md).
The actual new Unreal PID is750617 under collector749993; the first new pending
assignment is `sewer-rich300-15ebd6b51a56dbc7-r01`. Subsequent read-only validation
of the exact prepared Museum/Mall plans/approvals/operator/maps/rig/library also
passed, without future native launch or sufficient-useful-capacity claims.
