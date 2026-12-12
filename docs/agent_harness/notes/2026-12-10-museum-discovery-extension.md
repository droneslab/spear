<!--
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
-->

# Museum discovery: measured local shortfall and separate whole-map proposal

2026-12-10 UTC. Active task remains 300 useful, actual-stereo-reviewed scenes,
100 per map. See the [Sewer continuation](2026-12-09-sewer-targeted-v2-continuation.md)
and [campaign record](2026-12-09-content-rich-300-scene-campaign.md).

Run root: `/mnt/share/local/eph/clid-sim-dataset/runs/rich-scenes-300-20261209T152736Z`.
Sole native/GPU steward remains `/root/native_steward_300_continuation` until
an explicit Root transfer. Root owns content, adoption, formal scout and RAW
acceptance decisions. The initial no-launch status below is historical; the
final corrected whole-v2 scout was approved/launched at the later checkpoint.

## Accepted data and preserved boundary

Sewer finished at 100 accepted: 84 fresh plus 16 retained. Global publication
is 139 accepted scenes, Sewer100 / Museum23 / Mall16, 30,580 stereo pairs /
61,160 synthetic uint16 RGGB arrays. Fresh strict consumer passed; zero
unfinished assignments. Full accepted fresh Sewer lineage passed 84 scenes,
63 original False/manual cases, two generations and 739 pinned inputs.
Sewer checkpoint receipt SHA:
`8359c8aae5f64d6f8ef9dc5fbe08b11aa89f62841a18ba257c35066181e4a9a6`.
Thirteen actual Sewer visual rejects remain preserved and excluded. Remaining
authorized acceptances: 77 Museum plus 84 Mall. This is not 300 completion.

Recipe stays 1 m camera height, 11 powers × 5 exposures × 4 gains, 220 stereo
pairs / 440 arrays per scene, 8 samples / 2× rendering, the same renderer,
physical, native depth, range and temporal gates. Scene-depth/reference matching
and synthetic sensor response remain approximations. No remaining-700 run,
commit, push, upstream change, NAS write or deletion was authorized or performed.
Existing dirty tree, source/assets and historical payloads remain preserved.

## Museum local-v1 observations and safe stop

Exact approved local operator/plan/scout-only approval were rechecked before
launch. Controller 774872 / Unreal 774967 were the only owned native pair.
All 868 local columns were freshly scanned; 193 support locations qualified.
Map identity was observed as expected Demo / actual Demo with accepted runtime
and frozen renderer readbacks. No Museum full RAW acquisition occurred.

A CPU spacing audit proved the 193-point pool's exact geometric maximum is
76 fresh positions under unchanged 3D 150 cm / 300 cm cross-split guards.
Both a feasible 76-point selection and a verified 76-clique cover establish
the same bound independently. There are 349 conflicts among 18,528 pairs,
zero additional cross-split or retained conflicts. Thus 23 retained + 76 fresh
can reach at most 99, before content, heading gates or image-view deduplication.
This is a bounded-pool result, not a maximum for the whole Museum.

Durable reproducible proof:
`/mnt/share/local/eph/clid-sim-dataset/runs/rich-scenes-300-20261209T152736Z/operations/museum-capacity-audit/20261210T002600971092Z/`.
Receipt SHA `13a242c7afd63af8757de373ecedda61a1dbe323b647d5c1856478dc017acc1b`;
independent scalar verification SHA
`9ab4b607550dcf4a28865409e64adea8c94ac2210dfcce63b7b6a14cd3f70f52`.
Commands, 60 s process CPU budget, optimizer budgets, coordinates, complete
certificates, logs and source snapshots are preserved there.

Root authorized safe stopping after useful evidence/cache preservation.
Only `stop-request.json` was written; no Unreal kill or second client occurred.
Both native PIDs exited. Terminal local-v1: `boundary_stopped_preserved`,
106 completed locations, 593 rendered attempts, 427 candidate views at 75
locations, 829.57 s, no error. Catalog SHA:
`e85d96d6784efc5edbb721d1d10d7e46e7f8a176c3b6a9d697e0af3bd104bd8b`.
Exact source/operator/floor/support/log/plan/approval/stop artifacts are copied
under `operations/museum-local-v1-terminal-20261210T003734Z/`; receipt SHA
`e24423b3366fb3d61aba14dfbdfc877ae0f454b39b807de1f7e1a321c85d4ae5`.
Source arrays remain immutable at their original paths.

## Actual image review and strict nonpixel correction

The CPU reviewer screened all 427 views and individually opened 41 positive
originals at 32 locations. Root independently opened four quilts and content-
acknowledged all 41: substantial framed art, bust/statue, benches/pyramid or
equipment cases. Several cropped/distant views retain careful actual RAW flags.
Eight separately reviewed wall/plinth/window/crop failures remain excluded.
Measured art/statue cropping motivates bounded upward steering, and close
plinths motivate stand-off rather than a physical guard waiver.

Original prepared derivation `aa2c08…` incorrectly required dictionary evidence
for `fresh_floor_footprint`; the frozen native helper actually returns an
ordered list of five accepted probes. The original source is preserved.
Separate `operations/next-map-planning/derive_local_reviewed_catalog_v2.py`, SHA
`3a4656710814d43099a6d623e2b4e069d4d66adc6e207dd0caa19f9c5601b722`,
requires exactly five accepted numeric probes at the frozen 0/±35 cm offsets,
finite matching XY points and unchanged 20 cm floor-height tolerance. Other
guards stay mandatory. False enrichment now requires an explicit Root-bound
content-addressed path/hash, rejecting wrong map, name, hash or original row.

Twenty-two distinct tests passed, including an actual Museum row and malformed
physical evidence. All 27 earlier actual acknowledged rows passed full guards;
21 False manual bindings passed. Receipt:
`operations/next-map-planning/nonpixel-v2-check-20261210T003701Z/receipt.json`, SHA
`2dfe69f60c68c00f0709ab3358d97c61607291a24e289b022bd8ba1842eade9d`.
Root read and approved only this strict helper correction; no insufficient
catalog adoption, formal approval or RAW launch was granted.

Four immutable Root content documents under
`operations/museum-visual/20261210T002300Z/` bind original source/preview/page
bytes through the corrected helper. They preserve 33 original False scores
with strong content-addressed evidence and eight original True rows. The
earlier raw/index flags remain historical; no score or pixel was rewritten.
Useful compatible capacity remains far short of 77; technical/image decisions
do not approve a full pool or capture.

## Separate broader operation: preparation only

Root chose fresh whole-Museum compact-geometry AOI and vertical floor/support
observations, geometry-bound hypotheses (not semantic truth), actual-image
anchors and spatial exploration. Limits: 4,096 columns, 12 floor layers,
4,000 qualified support points, 1,000 locations, 8,000 logical poses,
7,200 s wall, 1,800 s operator CPU, 200 GiB stage and 500 GiB free-space floor.
Proposed 2.5–5 m steering stand-off and upward object-center pitch bounded to
25°, with 0/12.5/25° controls, preserve 1 m height and all runtime/RAW guards.
Historical 3,302 columns have no complete saved XY-cell list; fresh cells must
be observed and pinned, never represented as reconstructed historical facts.

Preparation directory:
`/mnt/share/local/eph/clid-sim-dataset/runs/rich-scenes-300-20261209T152736Z/operations/museum-extension-planning/20261210T003113317368Z/`.
The initial `cb969…` operator and `b676…` sealed plan are historical and NOT
launch targets. Prelaunch audits found missing preservation of the third
backend failure, an early-reset geometry/input streak, omitted geometry-depth
disagreement counting, and a missing pre-runtime budget check/config identity.
Root requires a separately hashed correction, exact failed RGB/depth/provenance
preservation before fail-stop, unchanged thresholds (3 backend / 32 geometry),
regressions and actual CPU validators before exact plan approval. The preparer
is implementing this additive revision. No broad scout or new native client
has launched. Later multiple-parent derivation, Root pool approval/archive and
first actual Museum RAW preflight remain separate required work.

Keep current viewer `http://100.90.92.76:8781/` and publisher 466401 running.

## Corrected whole-v2 scout released

The separately preserved final source is `whole_museum_stage_v3.py`, SHA
`a02b2a34f535e62956aebd8a4116cc5d1b874b22925a948a0198587c520ca811`;
sealed plan `whole-v2-sealed-plan-a02b2a34f535.json`, SHA
`f8a53dbb1fc79bf15214696071515cc7337350faab624ff3bd1bbf66178353d9`.
Twenty-one fixtures passed, including exact third-failure payload preservation,
late input/descriptor and local-depth geometry streaks, initial budget block,
config identity and preserved thresholds. Final CPU receipt SHA
`d06676f7f1f8562d34fe22164c7d4f497e2e0945c2ac787c0871c279c48b9b8d`.
All 353 inputs and 72 hypotheses were rechecked: 23 retained scene proxies,
41 Root-bound positive diagnostic sources and eight rejected framing hypotheses.
Hypotheses remain explicitly approximate; no actor name or median scene depth
is treated as semantic object ground truth.

Root read the corrective source, independently rechecked exact source/plan/
terminal/input bindings, and ran the actual approval-aware validator. Exact
scout-only approval `root-scout-only-approval-v3.json` has SHA
`d5660de6836e42b44f69a6680fb46107bf4241de0f4f2b5be46450be92ac0ffb`.
After a final zero-native/unfinished and namespace/budget check, one scout was
launched: controller 798476 / Unreal 798796, tmux
`spear-rich300-scout-museum-whole-v2`, log `scout-museum-whole-v2.log`.
Launch receipt `operations/museum-whole-v2-launch.json`, SHA
`dfb1259d42ac375fe372e2a1404b5c766117b3de6346895dd080944fc8e58f38`.
Actual runtime confirmed Demo / Demo, passed the exact fresh 3,302-column full-
AOI check, and began floor scanning. No useful-pool, formal or RAW acceptance
is implied by startup. Global data remains 139 accepted/published.

A separate CPU-only helper is being prepared for exact local-v1 + whole-v2
parent derivation. Any actual cross-generation candidate-ID collision requires
an explicit exact source-choice manifest (ID, preview SHA and raw row SHA),
retaining one original dictionary in the catalog and preserving all other raw
source/evidence. No transient ID aliases or future source choices are invented.
Actual terminal whole-v2 bytes, source/plan/approval snapshots, sufficient Root-
reviewed capacity, adoption-only approval, formal sheets/new generation archive
and first actual Museum RAW preflight remain required before capture.

## Whole-v2 fail-stop and measured minimal correction

Whole-v2 exited fail-closed with `interrupted_preserved` after 23 completed
locations, 190 logical pose attempts, 91 renders and 66 candidate views. Its
error was the unchanged 32 consecutive geometry/input-failure limit. Both
controller 798476 and Unreal 798796 exited; no restart or second client occurred.
Terminal catalog SHA:
`5a035dd3e50d9fa0e88537d45327f39a751376291380320f0006efe35999348d`.
Exact caches/source/input freeze/log and all returned failed-depth arrays and
provenance are preserved under `operations/museum-whole-v2-terminal-20261210T010646Z/`;
receipt SHA `87ee0cedeb4b2fbff89d3431c70d46e5c998db2ba74e16261be809fe3ceb21e1`.
The cache has 2,454 floor points, 2,129 supported points, 406 qualified support
locations and 831 support rejections. A verified feasible 144-position spacing
set proves this support pool has adequate geometric potential; it does not
establish physical-heading or visual capacity.

The independent reviewer screened all 66 views and opened five useful originals.
Root and steward independently opened the exact five-image quilt. Upward
framing restores complete artwork, and an equipment-case cluster is clear.
All five pass the corrected strict physical/depth/range guards and preserve
original False scores. Exact Root content document:
`operations/museum-visual/20261210T005700Z/terminal-five-proposals/content-decisions.json`,
SHA `30b5ede971324189e6c910dd87239653f9fe981efa308e8f65f9a1b2957b2ac4`.
Evidence uses a separate `manual-content/museum/whole-v2` namespace; no source
bytes or prior evidence were overwritten. Combined useful capacity is only 17.
These are independently passing rows from a failed scout, not stage health,
formal pool approval or RAW acceptance.

Exact reconstruction matched all 190 attempted candidate IDs. The last 32
failures cover only five locations: two range/known-view rejects at a previously
viable point, eight rig failures, eight height failures at each of two points,
then six rig failures. Rig collision is NOT pose-independent: at location
`1c9f3c3154f9f2cdd997`, the first five poses failed rig clearance but the last
three passed all eight gates and rendered. Calibrated right/light anchors
rotate, so one rig failure cannot authorize skipping every orientation.
Fixed-XYZ floor/height checks are orientation-independent in unchanged world
state. One height-failed support center is 19.8903 cm above its sampled floor:
the unchanged 20 cm support tolerance can pass while the unchanged 15 cm height
guard correctly rejects it. Another failed numeric height payload was not
saved by the frozen exception path; no missing values were inferred.

Root selected a separately reviewed minimal `whole-v3` sampling correction:
reuse only exact measured support/object-hypothesis facts, prioritize unvisited
locations, freshly pre-screen fixed-XYZ floor/height and skip remaining variants
only after that authoritative failure. Keep every calibrated rig check per pose
and preserve complete failed gate/sweep/trace evidence. Count 32 consecutive
distinct locations with no genuinely qualified rendered candidate, with the
same three-backend-failure stop and all physical/range/renderer/RAW limits.
No clearance or height threshold is loosened. Working preparation path:
`operations/museum-whole-failure-audit/20261210T010522883148Z/whole-v3-preparation/whole_v3_stage.py`.
It is not yet sealed or launchable. Root requires source/plan/diff/tests and
independent CPU review before exact new scout approval. Native remains idle;
global accepted/published remains 139. The current mixed catalog helper still
rejects interrupted whole-v2 pending a separate explicit admission revision.

## Corrected whole-v3 running

Root and an independent CPU reviewer approved the minimal corrected sampler
after exact code/plan/input validation. Source `whole_v3_stage.py` SHA
`973590708f8265d92310028fef37eea1ede572b74c5cb0166485cc0cb750103f`;
plan `whole-v3-sealed-plan-973590708f82.json` SHA
`45de07e66d8ec9645683df3020eadd1f9f228320913a0855d4105a3679ca2896`;
Root scout-only approval SHA
`510d72a444378f75f7bfc8ee8b9df6f7aae6a77afed2ab12877a06b78cd9db8d`.
All 361 bindings and ten focused fixtures passed. The ordering preserves all
406 original dictionaries: 283 genuinely unvisited first, 99 local-only visited,
then 24 whole-v2 previously attempted points. No original IDs are rewritten.

One scout was launched after final idle, namespace and fixed 500 GiB reserve
checks: controller 820670 / Unreal 820967, tmux
`spear-rich300-scout-museum-whole-v3`, log `scout-museum-whole-v3.log`.
Launch receipt `operations/museum-whole-v3-launch.json` SHA
`4877695e7cef5977bcc2a4c8bbfc498eb423195e68f2799997763c84ee571a48`.
Observed 85 fresh placement checks / 83 passes, 84 processed support locations,
661 logical attempts, 379 renders and 268 candidates, with distinct failure
streak two and no error. Cached support is explicitly historical; each rendered
view still has freshly accepted full physical/depth/range/renderer evidence.

Root inspected compact whole-v3 actual-image batches. The first five are bound
by content document SHA
`670868d7d5c5138b44b0f97e515f55d5536321383feb3db00fad527665fbf49d`.
Second batch is eight positive / two negative, document SHA
`40183c8450b25517b39eac85ca351b5a5e162215198020054e9ea7793034244f`.
Rows 96/168 remain explicit wall/floor-dominated negatives with no overrides;
row 146 case cluster was acknowledged once here after borderline calibration.
Original scores and source bytes remain unchanged. Exact immutable snapshots,
not mutable live-catalog hashes, anchor these in-progress content decisions;
final derivation must rejoin each exact row in terminal raw. Current reviewed
compatible capacity is 22, not the provisional 24 before those rejections.
Scouting continues; an undersized pool is not a stopping/completion condition.

Future three-parent derivation was separately prepared/reviewed: exact local-v1,
the exact known failed whole-v2 (only its five independently acknowledged strict
passing rows; no general interrupted-stage allowance), and actual terminal
whole-v3. Helper `derive_museum_catalog_v3.py` SHA
`ca44bad495e5fa4c2c21fc391b8b1fadfbdb518f381992e1639df53107738311`;
55 fixtures passed. Root reviewed its contract/code for actual validation and
proposal preparation, not adoption. Publisher 466401 is allowed; active native
controllers are blocked. Whole-v3 remains in progress and must not be proposed
as terminal. No Museum fresh full RAW has been captured or accepted; global
dataset remains 139 accepted/published and the complete objective remains 300.

## User urgency: partial approved generation and RAW production

User: "Lets get going, I dont have much time or tokens for this." Root
superseded the engineering hold requiring all 77 fresh Museum scout positions
before any capture. Physical/content/spacing/recipe/temporal/integrity checks
and eventual 100-Museum / 300-global targets remain unchanged. Extra discovery,
Mall and packing engineering was stopped. Only the separate metadata adoption
capacity gate changed, requiring exact Root-approved positive partial count and
truthful remaining quota; frozen pixel/config/source modules were unchanged.

Whole-v3 stopped safely at a paired boundary, with no error; terminal catalog
SHA `f96f0dcf858c816a9b45cc6ac2431f963de77bd103c511f9f7675d95ce305493`.
Exact terminal 68-image source joins / unchanged 40-position witness passed,
212 pinned files; proof SHA
`2858609ec71497e5dd1fe411f14ff6a35bd8384e58a937c288e3fc6c1743fd0e`.
Separate partial helper `derive_museum_catalog_v4_partial.py` SHA
`31046a03d9c149fd3e342c83dea934af4103e48d4926815b4e959c3d082a7ae2`
passed seven focused capacity regressions. Required77 / preferred88 / eventual
100 stayed truthful. Exact proposal has 40 selected, 69 reserve, 114 eligible
views, all 114 strict guards passed, zero technical eligibility rejects,
`partial_collection_only:true`, remaining37 after this stage if all pass.

Root-approved partial proposal directory:
`operations/museum-catalog-planning/20261210T004936454117130Z/proposals/20261210T021206935216Z/`.
Proposal SHA `2e821bb3148bf9ed6d6d0403a20f3f864fbc7c4c2b6569f1b15d4f6e932a3eda`;
catalog SHA `79153b586c4cc6c5144f9f5016d89dc0a751d862c3b31c8c7b87b172b7131475`;
Root adoption approval SHA
`9e2b9b94ac49b279a9be9a0b20629aac2ab8facd4192743658dbec7ff2ad7998`.
Locked full rederivation/atomic adoption passed; prior canonical absence is
recorded. Formal index SHA
`23be83539c6c86e768663743ecdc4d0c2aaef41575bc840a0c26a0a6deb3c47f`
has 109 selected/reserve views. Root joined these exact originals to prior
actual image reviews without repeating semantic rounds. Formal approval SHA
`79a237029469d0f6ab646ad956080d3b009f6da27648a6b0de9855b0b9b42d5d`;
archive receipt SHA
`df654f75d6415b493ba831039d8c0d1a237ca2fc48a865756303efc2559bec24`.

Frozen full-sweep Museum collector launched: controller861620 / Unreal862249,
tmux `spear-rich300-capture-museum-v1`, log `capture-museum-v1.log`.
Launch receipt `operations/capture-museum-v1-launch.json` SHA
`b861331d16f51d30d7e6db66e6e573fce66b1ee87375691941c056d792a54ee0`.
First source is review330 / candidate357ddf4443c9e20df422, a glare/crop-sensitive
equipment-case view. Immediate actual stereo archive and Root first preflight
remain mandatory. Startup grants no new acceptance; global count was139.

After Root first-Museum RAW/preflight, Root authorizes an explicit handoff of
routine actual stereo decisions and sole external `review-decisions.json`
writing to the independent RAW reviewer, using actual EVERY-pair inspection,
immutable evidence and fresh-read atomic merges. That handoff has not occurred
at this checkpoint. Main alone persists pilot state/native data; no concurrent
CPU refresh. Material concerns remain Root spot checks. Full300 goal continues;
do not stop at this partial stage or report it as complete.

First Museum Root stereo acceptance was persisted for SceneSHA393a1ad8….
Fresh actual proof `operations/first-museum-actual-proof-20261210T022416Z/receipt.json`
SHA `84b66a9fdc610c8ef58095933b4680e99d907625e673f5cfc566c21e6a6f2aa3`
passed one original False/manual lineage, 125 pinned inputs and 24/24 fresh
sampled derivatives. Root preflight approval SHA
`f2f338d84c026335413571cc5a0fd7c9e351a143730b78f3b4ec336dc62ae576`
released bulk capture. Recorded sole external writer handoff:
`operations/museum-external-review-writer-handoff.json`, SHA
`aabf73f8a8313e565eb48f59de2210a3c395c5bc009f0e830576b4c55846ae61`.
Root will not write external decisions concurrently; reviewer inspects every
actual stereo pair and uses locked fresh-read atomic merges. Main alone
persists state. First six delegated accepts persisted and published: global146,
Museum30 accepted / 31 qualified, no capture/publication errors. This confirms
the handoff pipeline, not 300-scene completion.

Root staged-production Mall approval superseded only the Museum100 scheduling
gate: exact approved Mall local-v2 may launch after the current Museum partial
batch finishes/exhausts, all completed scenes reviewed, both native/controller
closed, zero unfinished and fresh exact-input/namespace/500 GiB checks. New
approval SHA `2a54057091e714709771c7bd82798b7d17c67bf64771142e8cb398013a6d25e6`;
source9ab182… / plan181c46… and all quality/first-RAW holds stay unchanged.
Eventual 100 per map / 300 total remains required. No new native overlap.

## Museum partial finished; staged Mall scout launched

The frozen Museum collector naturally exhausted its compatible approved pool.
Both controller861620 and Unreal862249 exited. The delegated reviewer opened
all 41 fresh actual stereo pairs: 37 accepts / four clear visual rejects.
Final four completed pending scenes were immediately archived/reviewed (3/1),
then the sole native owner ran one frozen CPU refresh after native exit.
Observed Museum60 accepted / 60 qualified, zero unfinished, global176 accepted
and published, no technical capture/publication errors. All four Museum rejects
remain preserved and excluded publicly. The eventual Museum target remains100;
40 additional Museum accepts and 84 Mall accepts still remain toward300.

Reviewer explicitly stopped all writes/builds/monitors and handed external
decision writing back to Root. Recorded handback
`operations/museum-review-writer-handback.json` SHA
`b3e4db7019153a0cc52608cae8e911a7e97637eab720b6bbdb4a57dba76e18b2`.
Root is sole external writer for first Mall RAW/preflight; delegated routine
review can resume only after a new explicit handoff.

Exact staged-production Mall local-v2 launch followed fresh zero-native,
zero-unfinished, source/plan/approval/input/map/rig/library, absent namespace
and 500 GiB checks. Controller990697, tmux
`spear-rich300-scout-mall-local-v2`, log `scout-mall-local-v2.log`.
Launch receipt `operations/mall-local-v2-launch.json` SHA
`7262ab7ce0303f14ea91e277153dc767cf72c9963fab8ad9b9bad09f868c445f`.
Exact source9ab182… / plan181c46… / staged approval2a540570… are unchanged.
Mall initial actual-image calibration is required before the recorded delegated
scout-content stage GO. Root retains source/adoption/formal/first-map RAW gates;
partial Mall production is authorized without waiting for an84-location pool.
Minimal exact local-v2 Mall admission glue is being prepared while this one
native scout runs. No additional Museum or Mall native client is active.

## Whole-v2 fail-stop and measured sampling correction

The whole-v2 scout exited with 66 hard-qualified candidates from 91 rendered
views / 190 pose attempts at 23 completed locations. Original source and all
terminal data are preserved under `operations/museum-whole-v2-terminal-20261210T010646Z/`;
receipt SHA `87ee0cedeb4b2fbff89d3431c70d46e5c998db2ba74e16261be809fe3ceb21e1`.
Native is idle; publication remains 139 accepted, without errors.

Reconstruction of all 190 attempts shows the final 32-failure streak covered
only five positions: two range/known-view failures, eight rig failures at one
position, eight height failures at each of two positions and six rig failures
at the last position. The unchanged rig test rotates calibrated stereo/light
anchors; another observed point failed its first five poses and passed the
last three. Therefore one rig failure cannot justify dropping all rotations.
Fixed-XYZ expected height is independent of rotation in an unchanged world.
At one failed position the live support center was 19.8903 cm above the sampled
floor, within the support test's 20 cm tolerance but outside the separate 15 cm
camera-height guard. Both thresholds remain unchanged. Another failed gate's
numeric payload was discarded by the frozen wrapper and cannot be recovered;
do not invent it.

Root independently opened the five proposed useful whole-v2 original views
on `operations/museum-visual/20261210T005700Z/terminal-five-proposals/clear-primary-objects-001.jpg`,
SHA `2baa24d16e92c417e5c05be00a0f8e266a3fb86e148ee79dd85456dd80a915b3`.
All five show substantial framed art or equipment cases and are content-only
eligible. Exact terminal join receipt SHA
`a3f25f0affb09a858a9192f96d3481b4e15723deec148943b6f2b49be2c0edf6`.
Original False scores and all physical guards remain intact; these five do
not establish a sufficient pool or authorize capture.

Next proposal: a separate minimal sampling correction preserves full failed
gate evidence, skips variants only after authoritative fixed-location floor/
height failure, retains per-pose rig checks, and counts distinct failed
locations for the sampling fail-stop. Frozen capture/scout/content code stays
unchanged. Root requested concrete source, plan, tests and independent CPU
review before another sole-steward native launch; no launch has been granted.

The actual whole-v2 support cache contains 2,454 floor observations, 2,129
component-supported points and 406 qualified support points; 831 support
checks failed. A separate scalar-verified greedy certificate selects 144
positions from the 406 under unchanged 150 cm / 300 cm cross-split and retained
exclusions (135 train / 8 validation / 1 test). This is a feasible geometric
lower bound, not a maximum or useful-content guarantee. Unlike local-v1, the
whole support pool has sufficient geometric capacity for 77 new scenes.
Certificate `operations/museum-whole-failure-audit/20261210T010522883148Z/geometry-feasible-lower-bound.json`
SHA `15946f348bf68ee6a6966b1a901d6f642724bf5ec774398ec5feaff4d40cd486`.

## Corrected whole-v3 scout approval

Separate source `operations/museum-whole-failure-audit/20261210T010522883148Z/whole-v3-preparation/whole_v3_stage.py`
SHA `973590708f8265d92310028fef37eea1ede572b74c5cb0166485cc0cb750103f`
reuses the exact 406 historical native support dictionaries and attributes
them truthfully as historical. Priority is 283 genuinely unvisited positions,
99 local-only previously visited positions, then 24 whole-v2 attempted positions.
New namespace is `discovery/museum/stages/whole-v3`. No prior stage is rewritten.
Fresh fixed-XYZ floor/height checks precede orientation sampling. Every surviving
orientation still requires the full frozen eight gates, floor footprint, live
height, room headroom, native depth agreement and unchanged range/known-view
checks. All unexpected physical API exceptions are fatal after saving evidence.
The 32-failure sampling guard now counts distinct locations with no qualified
rendered candidate; three consecutive backend failures still stop after saving
the actual third returned payload. Frozen producer/scout/content modules stay
unchanged.

Ten focused regressions and an independent source/input audit passed. Root
read the complete delta against frozen native gate implementations, rehashed
all 361 inputs and ran the actual approval-aware CPU validator successfully.
Sealed plan `whole-v3-sealed-plan-973590708f82.json` SHA
`45de07e66d8ec9645683df3020eadd1f9f228320913a0855d4105a3679ca2896`.
Exact `root-scout-only-approval.json` SHA
`510d72a444378f75f7bfc8ee8b9df6f7aae6a77afed2ab12877a06b78cd9db8d`
authorizes the sole steward's scout after a fresh idle/unfinished/namespace
check. No sufficient semantic pool, catalog adoption, formal approval or full
RAW capture acceptance is implied. Actual launch/runtime evidence remains to
be recorded by the steward. Global published count remains 139.

After the final idle/zero-unfinished/storage/input checks, the sole steward
launched controller 820670 in tmux `spear-rich300-scout-museum-whole-v3`, log
`<run>/scout-museum-whole-v3.log`. Launch receipt SHA
`4877695e7cef5977bcc2a4c8bbfc498eb423195e68f2799997763c84ee571a48`.
Root observed the actual in-progress catalog at 55 s: six checked placements,
43 pose attempts, 19 renders, 14 candidate rows and 29 rejects. This verifies
sampling activity, not useful capacity, formal content approval or 300 completion.

## Early whole-v3 actual-image reviews and prepared derivation

Root independently opened the first five-preview quilt, then a six-preview
borderline quilt, then the ten-preview second proposal quilt under
`operations/museum-visual/20261210T012400Z/`. First five were content-eligible;
from the borderline set only review146 (substantial equipment cases beneath
stairs) was eligible. The other five lose depicted subjects or leave them tiny.
Second proposal content decisions: accept83/112/138/146/154/195/201/212,
reject96/168 (dominant blank wall/floor with cropped side-confined cases).
Review146 is the same original already acknowledged, not an additional view.
This yields13unique whole-v3 originals; original automatic scores stay intact.
Contextual white walls or clipped outer frame edges do not alone reject a
substantial recognizable subject. Dark/glare/foreground examples retain
careful actual full-RAW stereo review requirements.

Quilt SHA values, in that order:
`e338c8adf6a5cf9ce53fee8f899a566dbe8b93e8249ac7fe9adc3a6d47e981a9`,
`cfff8b3146c1a9e82651c5f729f958d34895a903cdeac2d1585d767b82e0cbd5`,
`e9e5463282f0b9a7cfb84f846cfb28ed217ebbebbcdb8937dac263eaa5fc5f28`.
After the exact second decisions, compatible capacity is22new positions,
not the prior provisional24. Proof
`capacity-after-root-002/index.json` SHA
`1a019b7b257e1204cdccdc889ef86adb04c66e94895235f3b4457f3243ddcef8`.
No insufficient catalog was adopted and no fresh Museum RAW was captured.

Root read the original multi-parent helper and both additive diffs, approving
only the prepared derivation contract/code at
`operations/museum-catalog-planning/20261210T004936454117130Z/derive_museum_catalog_v3.py`,
SHA `ca44bad495e5fa4c2c21fc391b8b1fadfbdb518f381992e1639df53107738311`.
55fixtures pass; actual46old reviewed rows remain38False/8True and17compatible
positions. The exception for interrupted whole-v2 binds only its exact failed
catalog, exact failure proof and five explicitly reviewed originals; it never
claims stage health. Whole-v3 must actually finish, match the exact approved
lineage and carry saved full-physical observations equal to the original row.
Only positive guard-qualified source collisions require exact generation
choices. Proposal/adoption require a fresh idle writer boundary, permit the
owned publisher and reject active native/scout controllers. Earlier helpers
remain preserved. No real terminal proposal or adoption approval exists yet.

## Further Root review and parallel preparation

Root actually opened whole-v3 proposal003 (10 originals; all eligible),
proposal004 (8 originals; accept399/404/409/415/424/458/482, reject394),
proposal005 (5 originals; all eligible), and the independent negative-audit
four-image quilt (accept250/356; reject235/207). Optional492 was also actually
opened and rejected for dominant blank wall and edge-confined partial cases.
Source330 was additionally opened individually: a whole upper case and
substantial identifiable lower hardware make it content-eligible, with a
strong full-RAW hold for glare, central stanchion and near cropping. Other
near case views399/404/409/530 and dark art255/301/539 retain similar actual
stereo/bracket review flags. Content eligibility never replaces full-RAW review.

Immutable content documents for003/004 have SHA
`82e96826b730f6fd80af287a595e1c57b3c377f4a8e9a234cb63425b1e403605`
and `e1f44fa990c4baabc12868e48bb75cec4c8c3302316e5daafc47d0ce82f983fb`.
All original metric values remain unchanged. Actual images/indexes live under
`operations/museum-visual/20261210T012400Z/`; exact later documents should be
rechecked there rather than inferred from this checkpoint.

The fixed one-pass reference selector is order-sensitive: adding valid options
can lower its reported selection count while the prior feasible witness stays
valid. Root authorized only a bounded CPU conflict-graph/packing audit and
preparation under unchanged location150cm/cross-split300cm/location-ID/view-
duplicate/retained/excluded guards, preserving the best witnessed set. No frozen
selector edit or production refinement/adoption is approved. Witness counts
are lower bounds, never asserted maxima. Current useful pool remains below77.

Root also authorized CPU-only preparation for a possible further Museum
sampling stage if terminal content capacity stays insufficient. Measured
top-cropped subjects at25degrees and the eight-pose truncation's missing
quadrant at nonstandard target pitch motivate previously untried headings and
bounded35/45degree upward hypotheses toward high artwork. This is a proposal
direction only: same1mnominalheight, strict guards and original captures; no
new stage/native launch or policy change is approved yet.

For Mall, an independent actual-image audit supports local-first sampling:
the original approved1123-column AOI/16retained anchors have no saved fresh
support cache, so useful capacity is unproven. Actual retained images show whole
mannequins/counters/shelves at zero pitch; only nearer mannequins lose heads.
Root chose a separately preserved local-v2 proposal retaining all original
zero-pitch controls and adding four targeted12.5degree alternatives, bounded
at12poses/location/7200views for600locations. Same7200swall, native physical/
depth/range/space/500GiBreserve requirements. Use proven full-evidence placement/
per-pose mechanics and distinct-location failure counting, no blanketMuseum
pitch, no whole18576-column Mall scan, and no Mall native launch yet. Exact
new source/plan/tests/input validation require Root review. Existing local-v1
source/approval remains preserved. Historical timing extrapolations are not
measured full-Mall timings.

Latest observed whole-v3 progress:230/406positions checked,727hard-qualified
preview candidates at33.8minutes; still in progress, no error. Global dataset
remains139accepted/published, Sewer complete100/Museum23/Mall16. No Museum RAW
has started; first actual RAW and formal pool holds remain. Do not claim300.

## Mall local-v2 exact future scout approval

Root read the entire separate Mall operator against the original12bdlocal
operator and approved973590placement/per-pose mechanics. Source
`operations/mall-next-map-planning/20261210T015307381043Z/mall_local_v2.py` SHA
`9ab182a10cb1de90d88430b9a72534d7ab248f827ed922591c7ec103f6ed1eaf`;
plan `mall-local-v2-plan-9ab182a10cb1.json` SHA
`181c46ce4b68a516844f3f661a0a2f8e2c32ede72558531b91dd380872866496`.
Ten focused fixtures and actual input validation passed; Root independently
rehashed all52inputs and ran the actual approval-aware validator successfully.
The audit also pins16retained scene/pose/catalog joins and32retained RAW arrays.

Exact future `root-scout-only-approval.json` SHA
`24079ab7af50d7a99cf8e5b8baaa3c9663d8d4358f3cac7bde8ce765b63cc0ea`
authorizes the sole steward's later launch after Museum reaches100accepted and
its controller/native fully exit, with fresh zero-unfinished/exact-input/
namespace/500GiB checks. Authorization persists for that exact action; no need
to re-ask Root. Museum remains the sole native work now. No Mall runtime,
sufficient useful pool, formal approval or first full-RAW acceptance is claimed.

## User urgency: produce reviewed partial Museum batches now

User asked for a1–2sentence status after11hours, then explicitly said to get
going because time/tokens are limited. Root reported139/300ready and161remaining.
Root now supersedes its own full77-location-pool-before-RAW hold: safe-stop the
current scout at a paired-frame boundary, preserve all terminal evidence, and
adopt a transparently partial content-approved generation to begin full sweeps.
The user300goal and eventual100per-map allocation remain unchanged. All physical,
content, spacing, calibration, RAW recipe, temporal, integrity and actual stereo
review checks remain mandatory. First actual Museum RAW preflight still holds.
Only the separate nonpixel adoption capacity gate may be changed, bound to an
exact Root-approved partial count/remaining quota. Frozen producer/config and
selector stay unchanged. Defer speculative extra-scout/Mall/packing engineering
until capture is producing usable scenes. No partial batch is300completion.

Root actually opened all20originals on proposal007 quilt SHA
`8c4987aad47cc4ac99b7ea5a8ce6b074bacaa8c338853802ebe3c4685061bbe4`,
indexSHA `0284a68583c46e11d5febcb92ecbef6e1fc755e0879b83f35ab35d9efb00f9c1`.
All20arecontent-eligible;753/749/815 retain dark/close-art RAW holds. Latest
frozen selector witness is40new positions, not a maximum. Use the actual
approved pool for prompt staged production; do not wait for77scouted locations.

## Partial production and first Museum acceptance

Whole-v3 stopped safely at292processed positions/931candidates, terminal SHA
`f96f0dcf858c816a9b45cc6ac2431f963de77bd103c511f9f7675d95ce305493`;
controller820670/Unreal820967 exited. All68Root-reviewed originals join exactly
to terminal bytes; proof2858609e… pins212files. No extra semantic rounds.

Separate partial-only deriver31046a… preserves all source/quality/lock/rederive
guards and truthfully allows40selected/69reserve from114eligible originals;
remaining_new_after_stage37, required77, target88, statuscapacity_shortfall.
Seven focused capacity-gate fixtures passed. Proposal under
`operations/museum-catalog-planning/20261210T004936454117130Z/proposals/20261210T021206935216Z/`
SHA `2e821bb3148bf9ed6d6d0403a20f3f864fbc7c4c2b6569f1b15d4f6e932a3eda`;
canonical SHA `79153b586c4cc6c5144f9f5016d89dc0a751d862c3b31c8c7b87b172b7131475`.
Root independently checked all40with frozen compatibility and approved exact
adoption9e2b9b94…; fresh writer-locked rederivation/adoption passed. Formal
index23be835… joins109already-actually-reviewed source views. Root formal
approval79a237… passed its actual validator; generation archive df654f75….

Frozen Museum collector861620 /Unreal862249 launched in
tmux`spear-rich300-capture-museum-v1`, log`capture-museum-v1.log`.
Launch receipt b861331d… is `operations/capture-museum-v1-launch.json`.
First scene `museum-rich300-2fd37e8ee684320a-r01`, SceneSHA
`393a1ad8bbdb82183e0c6e49e43d48d6ce1596e4d61f9a75b3130eeb89a55b2d`,
passed strict capture/temporal/integrity/signal checks, actual Root stereo
inspection and two independent inspections. Shared display P50/E250us/G12dB
resolves whole upper case and substantial lower panels/handles; localized
clipping is0.18%left/0.15%right. Original automaticFalse remains unchanged.
Root immutable decision5fe66837… was applied; global140/Museum24accepted.
Actual first-scene lineage/provenance125pins and24/24fresh sampled derivatives
passed: proof84b66a9f… under`operations/first-museum-actual-proof-20261210T022416Z`.
Root released `preflight-approval/museum.json`, SHA
`f2f338d84c026335413571cc5a0fd7c9e351a143730b78f3b4ec336dc62ae576`.
Continuous full RAW collection is now unblocked.

Root explicitly delegated routine actual stereo decisions and sole external
`review-decisions.json` writing to
`/root/native_steward_300_continuation/raw_stereo_reviewer`, after the first
preflight. Every pair must actually be opened; immutable index/page/SceneSHA
evidence and same criteria remain mandatory, auto_acceptfalse. Actual reviewer
identity must be truthful. Root will not concurrently write that file. Main
alone persists native/pilot state. Handoff`museum-external-review-writer-handoff.json`
SHA aabf73f8… records this; escalate material concerns, no repeated Root routine
semantic approval round.

Mall scheduling-only replacement approval
`operations/mall-next-map-planning/20261210T015307381043Z/root-scout-only-approval-staged-production.json`
SHA `2a54057091e714709771c7bd82798b7d17c67bf64771142e8cb398013a6d25e6`
preserves exact9absource/181plan/quality and the old24079approval. It permits
the sole steward to launch Mall after the Museum partial generation safely
finishes/exhausts, every completed scene is reviewed, native/controller exit,
zero unfinished and fresh exact-input/namespace/500GiB checks. It no longer
requires waiting for Museum100 before collecting Mall. Eventual100each/300
remains. Only minimal remaining-Museum heading/generation glue may be prepared
on CPU while RAW is producing; no speculative engineering or frozen changes.

## Continuous capture checkpoint and minimal remaining glue

First delegated routine batch: six actual stereo pairs opened/accepted,
immutable decision8aca5365…; main applied them and publisher reached146accepted
and published (Museum30/Sewer100/Mall16). Later pending counts are live in
`progress.json`; recheck before reporting. No capture/publication errors at this
checkpoint. Recent six scenes took183.8–224.3s (mean200s): warmup41–46s,
render/readback105–124s, temporal16–25s; encode80–112s overlaps rendering,
drain7–10s. One read-onlyGPU sample showed unrelated Lightning motion-validation
PID885131 sharing compute (53%SM versus Unreal30%SM); no memory pressure.
Root asked optional explicit user permission to pause that unrelated job under
the preserve-unrelated-services rule. **No reply/authorization yet; do not pause
or stop it based on elapsed time.** Capture continues independently.

Only necessary heading preparation is code-reviewed, not launch-approved:
`operations/museum-heading-extension-planning/20261210T020401165345Z/museum_heading_extension_v2.py`
SHA `abbb3cfd04d402e98b4647992da165bdbef59e2347564190d74d48239ef857df`.
Dry planSHA5ef291a7… remains nonlaunchable until actual accepted/retained/failed
boundary filtering is sealed after capture. Source safety functions match973590;
at most six additional poses/point,915genuinelyunused poses before boundary
exclusions, same406historicalXYZ. Added headings address missing quadrants;
35/45degree controls apply to exact observed high-art crops20/87/235 only.
Root found/fixed an actual future-boundary bug:23reused assignments lackcandidate
and must be skipped because retained seeds already protect them. Direct receipt-
verified bindings now cover attempts190 and archived local source. Ten focused
tests and actual CPU validator pass. No currentcapture/reviewer change.

Pure `generation_extension_contract.py` SHAeddb45d6… received concept/code
review for preserving exact accepted candidate/reference dictionaries and
truthful77fresh/100map quota labels; fourfocusedtests pass. It performs no
admission/adoption. Future callers must include all prior approved selected+
reserve dictionaries (accepted replacements may originate fromreserve), and
run frozen compatibility/source/content guards upstream. Its local predicate
is defensive, never a substitute for frozen guards. Actual future terminal
plan/catalog/adoption/formal evidence remains required; do not invent it.

## Museum partial finished; Mall native started

All41fresh Museum stereo pairs/82eye images were actually inspected:37accepted
and4visualrejects, zero technical failures. Rejected locations0b3bd64c845ce790
(depictedheads lost),c0c9810f64d598da(banner/panel and croppedportrait),69f59ae98a0f27c8
andcf7edcb88774bab6(foregroundbarrier/stairs/floor over small dark cases) remain
preserved in quarantine and absent publicly. Sole CPUrefresh after nativeexit
applied terminal four decisions. Final Museum60=23retained+37fresh; global176
accepted/published, Sewer100/Museum60/Mall16, zero unfinished. Remaining40Museum
plus84Mall toward300. Controller861620/Unreal862249 exited; no live overlap.
External writer explicitly handed back to Root, recordSHA b3e4db70…; delegated
reviewer stopped all writes/monitors and awaits later GO. Root may write first
Mall decision/preflight; do not assume the old routine lease is still active.

Exact staged Mall scout launched after freshchecks: controller990697, tmux
`spear-rich300-scout-mall-local-v2`, log`scout-mall-local-v2.log`. Launchreceipt
`operations/mall-local-v2-launch.json` SHA
`7262ab7ce0303f14ea91e277153dc767cf72c9963fab8ad9b9bad09f868c445f`.
Source9ab/plan181/approval2a54 remain exact; live observedSHOPPING_MALL matches
expected, all six renderer flags read back as frozen. Fresh1123columns yielded
579qualified support points. Initial calibration actual-image review is pending
Root; no Mall formal or firstRAW approval yet.

Delegated scouting now has a reviewed strict binder56888669… under
`operations/delegated-scout-review/20261210T040500Z/`. Root delegation receipt
SHA `2944c01c6f3e12cd3ecf8d4a31cff52da45b68580198a61c16db5a10377adae7`
permits independent actual-image routine content decisions after an exact stage
GO/initial Root calibration. Actual agentidentity androot_personally_viewed:false
are mandatory for unseen delegated originals. Same source/physics/manualFalse
guards and immutable source/image bindings remain. No actualstageGO yet; source
adoption/formal/firstmapRAW checks remain separate. No duplicate routine Root
semantic round is required.

Minimal one-parent Mall admission helper5efa9e… is prepared under
`operations/mall-catalog-planning/20261210T044758213510544Z/`, with18focusedtests
and actual52inputchecks passed. Root read parent/delegation/guard/adoption
functions and compared live runtime-map schema. Requested only truthful quota
clamping for a successful95-view margin pool (remaining=max(0,84-selected));
no other blocker found. Exact corrected source/actualterminalproposal remains
to be reviewed. This is CPU preparation while native scouting proceeds.

## Mall partial capture and first actual acceptance

Root actually opened all8initial Mall calibration images: positives1/14/19/42/65,
negatives5/8/39. Whole mannequins/products/racks/counters qualify; lostheads,
edge-confined rack/wall and blankredwall do not. StageGO3b4a5e7d… bound exact
9absource/181plan/2a54approval/568binder/2944delegation and actual reviewer.
Routine delegates truthfully opened originals, Rootpersonalfalse. Final actual
source replay43ab1497… joined62positive/9negative originals exactly.

Root stopped scouting at a useful production boundary rather than waiting84:
191checks/151passes/1810poses/1589renders/984candidates;990697/990801 exited.
Quantity-only helper08d7f242… clamps remaining=max(0,84-selected), preserving95
margin/84required/allguards. Root code review+18tests+2boundarytests passed.
Final proposal`operations/mall-catalog-planning/20261210T044758213510544Z/proposals/20261210T054426873431Z/`
SHA6c4d062a…/catalogb2a665cf…/guard21c84793… contains34selected,62strictrows,
zero guardrejects, remaining50. Root independently rechecked all34with frozen
compatibility and approved bacc5a93…; writer-locked full rederivation/adoption
passed. Formal61rows/4pages index5fbdee8e… joins actual approved sources;
Root formalfa083dc0… passed actual validator without repeating semantic review.
It explicitly distinguishes actual delegated viewing from personal Root viewing.
Generation803c9a00… was archived/resolved before launch.

Mall frozen RAW collector1026212 launched, tmux`spear-rich300-capture-mall-v1`,
log`capture-mall-v1.log`, receiptc7d7ffc1…. First actual scene
`shopping_mall_scene-rich300-ca6fbe86cbe4d724-r01`, SceneSHA
`02d2825e14e55c1c2b8091011968c7fdaf2396a8b073e2f58103724aedbe1d33`,
passed strict technical checks, Root actual stereo inspection and an independent
inspection. Both E250us/G6dB eyes show substantial folded clothing/shelves,
0%clip, depthproxy1.70m. Root immutable decisione8c86238… was applied. Actual
False/manual lineage74pins and24/24forced fresh derivatives passed, proved by
`operations/first-mall-actual-proof-20261210T055414Z/receipt.json`, SHA
`ed500f547f3ec901c49715feb8ac1e8b0f1a112ea635a1862245d7d14d24f55d`.
Root released preflight`shopping_mall_scene.json`, SHA
`1d1f414b5cdf757a01352776c545c8d686925c2a73c91afa9c0d1318714c2fef`.
Routine reviewer again became sole externaldecisionwriter, handoffSHA5f75ad29…;
Rootmustnotwrite concurrently until explicit handback. Mainsolepilot/native.

Observed05:55UTC:177accepted/published=100Sewer/60Museum/17Mall. Remaining
40Museum+83Mall; no300completion. Only necessary cached-unvisitedMall
continuation/source-preserving generation glue is preparing onCPU whileRAW
produces. All guards/recipe/frozenpixels stay unchanged. No unrelated GPU job
was paused without permission; optional user question remains unanswered.

## Mall partial closed; second Museum scout released

Mall first generation captured36fresh sweeps:31accepted,4actualvisualrejects,
1strict temporalRMSreject. All35technicallyqualified pairs/70eye images were
actually reviewed; no automatic content acceptance. Rejected counter4b6bb…
was actually checked by Root at default and minimumE, confirming dominant
bright foreground strip/partial monitor over dark weak context. All rejects
remain quarantined and excluded. Controller1026212/Unreal1026986 exited;
CPUrefresh applied final3accepts/1reject. Global207accepted=100Sewer/60Museum/
47Mall; remaining40Museum+53Mall. Writer handback0429b4b6… is explicit;
Rootagainsoleexternalwriter, reviewerHOLD. Recheck current publication count.

Necessary cached Mall continuation is code-reviewed, dry only:
`operations/mall-cached-continuation-planning/20261210T055519783833729Z/mall_cached_unvisited.py`
SHAece23586… reuses exact579support and191attempted placements, schedules388
genuinelyunvisited locations/4656old12poses before final accepted protection.
No freshfloor; same9abphysical/QA mechanics. Pure mergeba12d166… and strict
adopter`derive_cached_mall_generation.py` SHAa03e8a54… preserve exact acquired
selected+reserve dictionaries/refs, use only unused real-referenceIDs, and
keep frozen source/content/compatibility/idle/fullrederive/atomic guards.
13focusedfixtures pass. Actual futureseal/approval/GO/terminalproposal remains.

For remaining Museum40, Root approved a tiny framing-only source revision
before launch: target-steered points now also receive baseyaw35/45degree
hypotheses, with3known-crop yaw substitutions. Same6pose/2436scope/1mheight
caps and unchanged nonframing/safety AST. Source
`operations/museum-heading-extension-planning/20261210T071442912022706Z-v3/museum_heading_extension_v2.py`
SHA `826f1a9a65f94a1de21e225256dcb00b63e19e7ec5adfb734ebc03c4cd88495f`;
oldabbb preserved. Code review+5focusedtests+actualdryvalidator passed.
Strict4parent/accepted-preserving integration
`operations/museum-heading-catalog-planning/20261210T061954324683259Z/derive_museum_heading_generation_v2.py`
SHAbb09d410… differs from reviewed258f… only in2sampler pins.16focusedfixtures
pass; exact old31046threeparent/knownwhole2-five-only/sourcechoices remain.

Actual idle seal after Mall refresh protects23retained+37accepted+4failed
Museum locations;233locations/862genuinelyunused poses remain, including169
locations with both35/45controls. Sealed plan
`heading-sealed-plan-826f1a9a65f9.json` SHA
`104178172b37064a74e399d61cec9860bf72f7cbf7c9c2b48a2b7686e60e0f46`.
Root independently rehashed376inputs and ran the actual approval-aware
validator successfully. Exact `root-scout-only-approval.json` SHA
`ce385a55ef6ab0639c297cf2783dbbc239d361a52970780bef774e08306da531`
releases the sole steward's next scout after fresh idle/namespace checks.
No native launch, initial stagecalibrationGO, sufficient pool, adoption or
actualnewRAW acceptance is implied by this approval; record actual launchnext.

## Heading plateau and actual object inventory

Museum heading controller1089793/Unreal1089947 launched, then stopped safely
after an observed semantic plateau. Final sourceSHA
`30da51845dac9c9998f67a1f7d25cac37cda64948e2bb5fcac3a37e216593c34`:
227processed/228checked locations,803poses,428renders,291hard candidates, no
runtime error. Root actually opened calibration4: positive2; negatives5/51/53
(blankwall, losthead, side-confined partialportrait over emptyceiling). Exact
stageGO6f943e65… enabled delegated review. Only2new useful source views were
found;130consecutive further candidates were wall/ceiling/crop/back views.
Both positives and3Root negatives join terminal exactly, proof41f21eee….
No adoption or actual RAW resulted; global207 stays unchanged.

Quick source evidence found15named art/prop assets, but old geometry targeting
discarded most object identities. Root verified `UKismetSystemLibrary.GetObjectName`
and`GetPathName` in the local5.5.4C++header; existing SPEAR reflection pattern
in`clid_sim_capture._trace_result` supplies those read-only calls.

Root approved a bounded metadata-only query: source4a471c5a…/planb72aaed2…/
approvalfa26c376… under`operations/museum-object-inventory-planning/20261210T075910201784019Z`.
All54inputs rehashed and actual approval-aware validator passed. The initial
Kismet-header path was corrected before approval; later disk_usage warning was
from a stale draft (approved source already used existingROOT), no amendment
was executed. Sole controller1104698 ran and exited, no other native overlap.

Actual output`operations/museum-object-inventory/20261210T075910201784019Z`
completed1306actors/1251unique static-mesh components,131exact-prior matches,
all15assettypes,0errors/nullmeshes.246.357swall/12.936sCPU;0savedimages/floor
scans/postlaunchworldwrites. Completion receiptSHA
`2e76fbdb2bff574f8e2eaa543e62bd7f0b15689949829633222407e8bf0a7338`.
**All131matched linked actors had equal collision/all-component bounds and
passed oldXY>1cm: no collision-only/thinXY omission was observed.** The earlier
omission hypothesis is unsupported for these instances. Names remain priors,
not semantic labels;131components are not131unique artworks. Exact component
identity, localbounds and worldtransforms are now measured for targeting.

Next necessary preparation (not yet approved/launched): derive object-centered
camera hypotheses on the same protected-safe406XYZ using actual component
corners and frozenK/D/stereo_eye_poses, fit whole bounds in both eyes with small
margin,2.5–5mstand-off/0..45pitch/1mheight, best2–3deduped targets per location,
~700views/1800s. All existing physical/depth/range/render/QA/content/spatial
checks and actual image acceptance remain unchanged. No anonymous-bound/pitch
rerun or newfloor scan is authorized. Preserve original metadata/source evidence
and the2uncaptured useful heading views; do not falsely count them as data.

## Corrected visibility and fresh position search; Mall cached run active

The first object-bounds scout4101/fd611/4b1e launched and naturally finished
objects-v1, sourceSHA8a7cf803…,139hard candidate images. Root actually opened
initial1/14/31/45and rejected them; later87/137were content-eligible but not
adopted/captured. No semantic stageGO or RAW resulted. Exact bounds-fit alone
did not establish visibility or substantial framing. Both components and native
single-component actor bounds agree to about5e-13cm; no transform bug observed.
Measured335planned poses included111true target distances>5m,21cross-floor
target distances>6.5m, and157projected boxes<5%image area. Horizontal-only
stand-off was inadequate; many targets were occluded or seen from the back.

Root authorized true3D2.5–5m distance, projected bbox>=8% in BOTH eyes, unchanged
3%wholebounds fit, targetbottom<=5m abovefloor, and paired native BOTH-eye
centerline LoS beforeRGB. A valid no-hit remains only an unobstructed hypothesis;
first hit outside intended worldAABB expanded20cm rejects occlusion. All eight
existing physical/depth/range/content/spatial/renderer/temporal guards remain.
Existing233safeXYZ yield85fitting poses/66locations; exact spatial maximum47
before visibility/content losses is an optimistic upper bound, not a useful pool.
No85-pose existing-only native cycle was launched.

Root therefore allowed fresh object-relative OFFSET floor columns, preserving
100cm sampling and150/300cm scene separation plus every native floor/component/
footprint/headroom check. Proposed517XYcolumns (origin[50,50], both unsigned
object-normal sides and3×3lateral neighborhoods) contain no invented floorZ,
region/component/split truth. Frozen floor_layers/supported_components/
qualify_support must observe these before any view. Corrected historical85 and
freshtarget poses interleave under700views/1800s/500GiB caps.

Latest combined sampler code-approved (stilldry/unlaunch-approved):
`operations/museum-object-scout-planning/20261210T093034091184310Z-provenance/museum_heading_extension_v2.py`
SHA `0d9bcb19bb6132a0e7cafd997d436566108fec8b6597d278c0a0a4c4af4bac08`.
Scope truthfully distinguishes fresh columns and historical poses; fresh rows
bind actual fresh-object-support path/SHA/pointSHA and freshflag, never falsely
claim old406source.4focused provenance fixtures and prior geometry/LoS/floor-
chain fixtures passed. Required fresh runtime schedule/support/rowpose-aware
adopter is preparing from reviewedJ1a050; actual seal/approval remains later.

To keep the GPU productive, Root switched to already reviewed cached Mall.
Exact actual seal bcd4521a… protects16retained/31accepted/5failed at global207;
290unvisited compatible cached points/3480unchanged12poses,254inputs.
Root rehashed all inputs and actual approval-aware validator passed. Approval
`operations/mall-cached-continuation-planning/20261210T055519783833729Z/root-scout-only-approval.json`
SHA `b36a769917baea1ece41aec71be4cfd37c8c93e16da34d36a363b68757a1262d`.
Controller1140976/Unreal1141200 launched as sole pair, tmux
`spear-rich300-scout-mall-cached-v1`, log`scout-mall-cached-v1.log`;
launchreceipt7c9503bd…. Root actually opened initial4: positive22; negative1/13/19.
Exact stageGOdebfd762… permits routine delegated actual-image decisions with
truthful identity/Rootpersonalfalse. Latest witnessed SUPPLEMENTAL pool10
locations; source views are not full captured data. Global dataset stays207,
remaining40Museum+53Mall. External decision writer remains Root (no RAW now).

## Explicit stewardship transfer during the unchanged cached scout

To preserve context through this long run, the old steward wrote
`operations/NATIVE_STEWARD_CACHED_MALL_MUSEUM_FRESH_HANDOFF.md`, SHA
`ff48cb0f2aa0a1e7c369af929dcf858fadb69a677e2582847b55c3103cd23d18`.
Fresh`/root/native_steward_300_next` read it and independently verified all254
inputs, exact source/approvals/processes/state207/0pending and publication.
Old`/root/native_steward_300_continuation` explicitly stood down from all control,
writes and monitoring with no pending command. Only then Root transferred
operational authority in`operations/native-steward-transfer-20261210-cached-mall.json`,
SHA `2862fe65a4da76c5e75f92bd1ed180476e5c62d8875a6e1c5d3f60b6d34bc9f5`.
New steward is sole native/GPU owner and continues existing1140976/1141200;
no native restart/client was created. Existing scout reviewer identity/exact
stageGO remain, routing evidence to new steward+Root. Root remains sole external
RAW decision writer, no active RAW. Latest supplemental witness15; actual data207.
All prior frozen quality/approval/delegation boundaries persist.

## Cached Mall RAW completed; combined Museum RAW active

Cached Mall terminal6b30e0f6… produced27supplemental witnessed locations. Exact
a03e proposal7b3f5447…/catalogfee0f226…/109strictproofs preserved31acquired
bodies/refs and selected27new with unused refs. Root independently checked
them, approvedd26f9a92…, then formal78rows b975ec55…/ba4347f1…; oldfa083/803c
archives preserved. Frozen RAW1196520/1197434 collected28qualified pairs;
all56eye images actually reviewed:25accepted/3visualrejects,0technicalfails.
Final refresh at true idle yielded232accepted/published=100Sewer/60Museum/72Mall.
Writer handbackca651e19… pinned externalf9c8ccd6…, zero pending/unfinished.

Root then approved actual Museum combined U0d9 seal10c4c0b4…/392inputs at
the real232idle boundary, approval3e0439e9…. Sole1249655/1249908 scout observed
517floorcolumns→207freshqualified support,161runtimeposes,85hard candidates;
natural terminalacce908f…, noerror. Root actually opened calibration4, positive
1/9(fullfigurativeart/portraits), negative4/5(blankwall/backcanvas). Exact
stageGO0ec16955… enabled routine delegated actual review. Final26useful fresh
locations yielded16compatible supplemental views; every actual source image
and runtime floor/support/pose/LoS reconstruction passed, terminal replayb766….

Exact9724proposal135e9899…/catalog5041eee5…/140strictproofs preserved37acquired
Museum dictionaries/refs plus16new,10reserve. Root approvedce26fa75… after
independent compatibility/reference checks; formal63rows38357de9…/1aa3d1ba…
passed actual validator; old79a237/df654 preserved. Frozen Museum RAW launched
1262487/1263568, tmux`spear-rich300-museum-objects-v3-capture-v1`, log
`museum-objects-v3-capture.log`, launchc181588d… .

New sole actual RAW reviewer`/root/native_steward_300_next/raw_stereo_reviewer`
has explicit Museum handoff083a2a19…; Root must not write external decisions
concurrently. Identity/handoff-only merger adaptation012ed1ec… preserves old
guards. First new actual portrait scene c34a69c1… accepted, SceneSHAf5af66f0…,
immutable archiveca42cd3c…/external62b12c03… . Real accepted-source lineage
proof7da7066c… pins74inputs;24/24forcedfreshderivatives8f873e6b… passed. No
status override/refresh under native; routine6 review is unblocked.

Observed233accepted/published,235qualified/2pending at the latest native
checkpoint; recheck live counters. Durable handoff
`operations/NATIVE_STEWARD_MUSEUM_OBJECTS_V3_RAW_HANDOFF.md` SHA
`5f68fd14f6d81ecf0b40d8dc4f843da6e35f8f2407dc1534ad41144fcdfe6502`.

Remaining Mall route is prepared/code-approved, dry only:
`operations/mall-saved-floor-planning/20261210T110549Z`, historical-helper3648…,
samplerc43228cb…/adopter1ed8edae…/dry42cd9eb0… .27focusedfixtures pass; Root
read full historical-chain/rerank/runtime-support/adopter changes.7471native
connected floor rows include6686never support-qualified.45exact reviewed
photo-proxy anchors yield522unprotected hypotheses, not usable locations.
Fresh5probe/interior/headroom/full8physical/depth/content/spacing/QA remain;
same old12poses. HistoricalC/fee+ba proofs use immutable approvals/archives,
never fabricated past-live state. Actual global-idle seal/Rootapproval/GO/
terminaladoption/formal remains later; no new scan/inventory required.

Root asked an optional user preference: flexible300total vs exactly100each
because Museum yield is limited. No answer yet: keep existing100each/config/
producer. Continue reviewed useful data without blocking on that optional
answer. The separate optional unrelated-GPU pause question is also unanswered;
no unrelated process was changed.

## 05:31 UTC Mall staged-production boundary

Museum partial generation finished at60accepted (23retained+37fresh), with
41actual pairs reviewed and4visualrejects preserved; global publication176.
Museum controller861620/Unreal862249 exited and the frozen CPU refresh left
zero unfinished assignments. External RAW decision writing returned to Root
before Mall; handback receipt `operations/museum-review-writer-handback.json`
SHA`b3e4db7019153a0cc52608cae8e911a7e97637eab720b6bbdb4a57dba76e18b2`.

Sole-steward Mall local-v2 scout990697/Unreal990801 is running under exact
source9ab182…/plan181c46…/stagedapproval2a540570… . Fresh1123columns yielded
579supported locations. All1m/physical/depth/range/renderer/content/spacing
guards and the frozen pixelproducer/config remain unchanged. Root actually
opened8initialcalibration originals (5positive/3negative), then wrote exact
stageGO SHA`3b4a5e7df48e8ca1aa30bc2caa03d4e21f3bdbee5bc16efc8b8b9555906f86c6`.
The named independent reviewer now actually opens routine originals and binds
truthful delegated decisions with root_personally_viewed:false. Latest witness
at150checked locations is29compatible new, from49positive originals/48locations;
it is a feasible lower bound, not a maximum or RAW acceptance.

To honor user urgency, Root set a concrete production boundary: safe-stop at
40compatible new, earlier on clear yield plateau, and no later than
**2026-12-10 05:46:19 UTC**. Preserve the entire579-point supportcache and
unvisited work for a later full-guard continuation. Exact boundary receipt is
`operations/mall-production-boundary-20261210.json`
SHA`731ab8795e0530299d034c3821878e12e906a057a78fd9576715bb374082ed2b`.
Then use separately Root-code-approved Mallhelper08d7f242… for exact truthful
partial adoption/formalarchive/firstactualRAWpreflight. No further discovery
hold for84orall579. Eventual100permap/300total remains;40Museum+84Mall are still
required at this checkpoint. No quality waiver or new acceptance is implied.

## 05:56 UTC Mall full RAW production released

Root stopped the healthy Mall scout early at a paired-frame boundary after
useful yield flattened. Controller990697/Unreal990801 exited; terminal catalog
`00d97fa9b1b18854e726945297fe1753313db3cfd622b40c36f965d361f45571`
preserves191placementchecks/151passes/1810poses/1589renders/984candidates and
all579cachedsupportpoints, including unvisited remainder. Exact replay
`operations/mall-visual/20261210T045200Z/terminal-exact-replay/exact-terminal-join.json`
SHA`43ab14970924d761811bda8dce8bfd94d75289305657fb5c22f0947a47c424dc`
joins62actualpositive originals/9negatives/34compatibleselected; original
True/False scores/poses/previews are unchanged. Root personally saw only the
initial8calibration images; allother review is truthfully named delegated review.

Reviewed strict helper08d7f242… produced final proposal
`operations/mall-catalog-planning/20261210T044758213510544Z/proposals/20261210T054426873431Z/`
SHA`6c4d062aebdce465e78a38e82e125855a5778575f88350437b1cc9a52f053c39`.
Root exactapproval bacc5a93… binds34selected/remaining50,84required/95preferred;
62strictguardrows/0rejects. Writer-locked fresh rederivation adopted canonical
SHA`b2a665cf6ad3a313f18d2163a5f9f718aa18a45842b841206c3f80e5f111619c`;
adoptionreceipt e2cbf5b2… . Formal61IDs/index5fbdee8e… received actual-validated
Rootapproval fa083dc0… . Generation receipt
`803c9a00d25c2c72a03ed058d4d2f694afea5c391134fb915233fbfae4d4d3ff`
archives68files, and the actual lineage resolver passed before launch.

One unchanged frozen collector1026212/Unreal1026986 launched in
`spear-rich300-capture-mall-v1`, log`capture-mall-v1.log`; launchreceipt
`operations/capture-mall-v1-launch.json`
SHA`c7d7ffc138efc85bf08104696817992c9127cf15a552f257764d4505db0cb98d`.
Firstactual`shopping_mall_scene-rich300-ca6fbe86cbe4d724-r01` SceneSHA
`02d2825e14e55c1c2b8091011968c7fdaf2396a8b073e2f58103724aedbe1d33`
passed technical/temporal/integrity QA and actual Root stereo inspection:
substantial folded products/shelving in both eyes, zero RAWclipping. Immutable
stereoindex12b78bb5…/page7859ed3e…/receiptf309105c… preserve exact evidence.
Fresh accepted firstscene lineage74pins/1manualFalse and forced24/24derivative
checks passed,0errors/nocachereuse; proof
`operations/first-mall-actual-proof-20261210T055414Z/receipt.json`
SHA`ed500f547f3ec901c49715feb8ac1e8b0f1a112ea635a1862245d7d14d24f55d`.

Root released `preflight-approval/shopping_mall_scene.json`
SHA`1d1f414b5cdf757a01352776c545c8d686925c2a73c91afa9c0d1318714c2fef`.
Bulk RAW continues. Exact handoff
`operations/mall-external-review-writer-handoff.json`
SHA`5f75ad299a6fa44c5232cf844452e49f4ce47449dcf308728b383a7052a78383`
names independent raw_stereo_reviewer sole externaldecisionwriter and routine
Mallcapturepageowner. Main remains solepilot/nativewriter; Root stands down
until handback. Everypair mustactuallyopen andbe immutably archived; clear
crop/blankwall rejects delegated, materialambiguity escalated, no autometric
acceptance. Global accepted177 at firstrelease is partial, not300completion.
Only necessary accepted-record-preserving cached-unvisited Mallcontinuation
preparation is delegated whileRAWproduces; no new floor scans/quality changes.

## 06:19 UTC first routine Mall batch

Independent actual stereo review accepted5clothing/shelfviews and rejected
counter`shopping_mall_scene-rich300-4b6bb03ed3ed599c-r01`; Root actually opened
its default and minimum-exposure supplement and concurred: brightnearstrip/
partialmonitorback with weakdarkcontext. Immutable5acceptbatch
SHA`64fd8f04e9227ac9bdefe85ea1a64c38dac8d96cba2554f4f98874aa7cce09c6`;
rejectbatch`00a756295fb13bed5364eb0cc337cd0a543a6fd7994e7effcb07f1164d528295`.
Main persisted decisions at its normal paired capture checkpoint; rejected
scene.json remains in`quarantine/shopping_mall_scene/` and is absent publicly.
Publication caught up at182accepted/published: Sewer100/Museum60/Mall22,
40,040stereopairs, freshstrictconsumerpassed,0publicationerrors. Native/reviewer
ownership remains unchanged; continuefullRAW and actualeverypairinspection.

## 06:30 UTC remaining continuation glue prepared

Root read and code-approved the remaining separate, nonpixel continuation
operators and admission helpers while Mall RAW production continued. These
are preparation approvals only; actual idle boundaries, sealed plans, scout
launch approvals, initial delegated stage GO, terminal proposals, adoption and
formal archives remain required. No future accepted counts were invented.

Mall cached continuation is under
`operations/mall-cached-continuation-planning/20261210T055519783833729Z`.
Sampler SHA `ece235861fe56e07d0e3e187c8b2599723c3285d637b57416fa04269f91f48ac`
reuses the exact579-point support cache and191 saved placement observations,
leaving388 genuinely unvisited original points/4,656 unchanged poses. There
is no new floor scan; all original zero/12.5degree poses and fresh native gates
remain. Dry plan SHA54309a1e… cannot launch. Nine sampler fixtures passed.
Strict accepted-record-preserving admission helper
`derive_cached_mall_generation.py`
SHA `a03e8a54d8068b6ebb0daed410000837c32a829112ba3a483c24b79594fc9c68`
passed13 fixtures and Root review. It pins old b2a665/fa083/803c9a generation,
all15 old actual-review documents, future exact cached source/approval/GO,
accepted dictionaries from selected+reserve, unused reference IDs, failed
location/ID exclusion, frozen compatibility and full locked atomic rederivation.

Museum heading admission is under
`operations/museum-heading-catalog-planning/20261210T061954324683259Z`.
`derive_museum_heading_generation.py`
SHA `258f1a6db732f408a5220da773cf75d3a49aca204047a2d1d74290be84f5ad93`
passed16 fixtures and Root review. It delegates all old three-parent source
admission, the exact failed-whole2 five-only exception,13 old actual-review
documents and source choices to unchanged31046. It adds only the exact future
abbb heading parent/plan/approval/stage snapshots/GO. Old accepted selected or
reserve bodies/references remain exact; failed IDs/locations are excluded with
frozen compatibility, and only unused references enter supplemental selection.
The approved abbb sampler and5ef dry plan remain unchanged. Final receipt
`artifact-receipt.json`
SHA `be6c6bd273cb7f2f0a927e3232ce6f094bd96329fe768e4bd2fe8a07c9c3d53a`
and `HANDOFF.md` describe the exact future commands/approval fields.

No further preparation iterations are required absent a concrete blocker.
Continue Mall actual-stereo-reviewed production, then choose and seal the
next actual stage at a fully reviewed, zero-unfinished, native-idle boundary.

## 06:35–06:40 UTC strict Mall temporal rejection

Routine stereo batch2 accepted5 and rejected the dominant blank display-plane
view `shopping_mall_scene-rich300-a257cbd3fb14ad24-r01`; all12 eye displays
were individually opened. Immutable delegated batch SHA
`3747de816679d9e57eaebaa27dbcc6bd11290bbc2709a68c455c78c2c92c69ab`.
Main persisted/quarantined normally;187accepted/published now comprise
Sewer100/Museum60/Mall27 (41,140pairs, fresh strict consumer passed).

One subsequent full sweep, `shopping_mall_scene-rich300-545e460601d40687-r01`,
was rejected by the unchanged engineering temporal gate. Signal passed with
95joint useful coordinates; only temporal RMS failed:86.284left/80.570right
unclipped equivalent synthetic RGGB DN versus64DN limits. Other temporal
quantiles passed, with no backend errors. All440capture records and exact
`quarantine/shopping_mall_scene/<scene>/qa/temporal_gate.json` remain preserved;
gate SHA `bab110e7314187cb69d7a84b22fd20fa822673853ba0edf2881cfc79a435c29e`.
This is not native sensor-code certification. The failed scene is not eligible
for semantic admission. Main immediately selected a replacement and
`shopping_mall_scene-rich300-5a2124163393573f-r01` qualified; native capture and
routine actual-stereo review continue without source, threshold or quality
changes. Root was notified of the measured isolated failure.

At06:53UTC, Mall routine batch3 added6actual-stereo accepts/0rejects;
immutable delegated batch SHA
`cb84a49832725d8ff173455c934f5bec07204cdca0310c9ebf1fc25bd729d76c`.
Main and publisher reached193accepted/published (Sewer100/Museum60/Mall33),
42,460pairs with the fresh strict consumer passing. No unresolved review
concern; the unchanged collector and sole external reviewer continue.

## 07:22 UTC bounded Museum framing revision

Root observed that the old abbb sampler supplied35/45degree controls only at
three historical crops, some now protected by accepted views. To improve the
chance of completing the remaining40Museum scenes in one useful round, Root
requested and code-approved one bounded framing-only revision while Mall RAW
continued. The preserved v3 preparation directory is
`operations/museum-heading-extension-planning/20261210T071442912022706Z-v3`.
Its `museum_heading_extension_v2.py` uses a supported unchanged basename,
SHA `826f1a9a65f94a1de21e225256dcb00b63e19e7ec5adfb734ebc03c4cd88495f`.
All303target-steered historical points now receive35/45degree base-yaw controls;
three recorded crop yaws substitute into the same two slots. These are framing
hypotheses, not semantic truth. All physical/runtime gates and1mheight remain
unchanged, with max6poses/point and2436scope. Actual dry counts are406locations/
1517poses, versus382/915 before;304points retain both high controls (including
one crop-only point). Five focused fixtures and the actual dry CPU validator
passed; full nonframing/safety AST equivalence passed.

New dry plan SHA
`acbb02f63331eac6ac9476e7fee4dd7314f65b93df9c57f4b7b2ee3c4dc205a0`
remains unsealed and cannot launch. The preserved Museum integration copy
`operations/museum-heading-catalog-planning/20261210T061954324683259Z/derive_museum_heading_generation_v2.py`
SHA `bb09d410fc3b9757b64a12dba55622e9bfaee34c6163f396758e8ebf985bc80a`
changes only the two sampler path/SHA pins. Originalabbb/dry5ef/J258 remain
historical and intact. Root instructed no further code iterations: finish
current Mall RAW, then seal this exact Museum v3 plan at the fully reviewed,
zero-unfinished, native-idle boundary and obtain exact scout-only approval.

## 07:38–07:44 UTC Mall partial close and Museum v3 launch

Mall final4actual stereo reviews added3accepts/1blank-display reject;
immutable batch SHA
`c512012b43f23b97d167a0e05bd835bbd7d494fee42085a69238280ab4c8c76f`.
All35technically qualified fresh Mall scenes were actually reviewed:
31accepted/4visualrejects; the separate temporal reject remained excluded.
The compatible pool exhausted naturally with DiscoveryCapacityError;
controller1026212/Unreal1026986 exited. Frozen CPU refresh applied the final4,
leaving zero pending/unfinished. Global publication reached207scenes/45,540pairs
(Sewer100/Museum60/Mall47), fresh strict consumer passed and0errors. This leaves
40Museum+53Mall acceptances toward300. All failures/source bytes remain intact.

The independent reviewer stopped every write/build/monitor and explicitly
returned sole external decision writing to Root. Immutable
`operations/mall-review-writer-handback.json`
SHA `0429b4b65f8aeab03ed7a5f0339ac6d93d25396c4d2131f220d82931c8c9ad0d`
pins external SHA`bbde1e3800f4f0eff6f653956f2b22d991b8eaa5ee9e0a5cd708283f3556a373`.

At the actual locked global-idle boundary, the v3 Museum sampler sealed
`heading-sealed-plan-826f1a9a65f9.json`
SHA `104178172b37064a74e399d61cec9860bf72f7cbf7c9c2b48a2b7686e60e0f46`.
Receipt `actual-boundary-seal-receipt.json`
SHA `6324d3261055d2efc89a219fb772200c328b08ddba933bf5bc293fe7c860e263`
records23retained+37accepted+4failed protected Museum locations. After actual
protection,233locations/862unusedposes remain;169locations retain both35/45°
controls. All376inputs were rechecked. Root independently ran the real
approval-aware validator and wrote scout-only approval
SHA `ce385a55ef6ab0639c297cf2783dbbc239d361a52970780bef774e08306da531`.

Only then one native scout launched: controller1089793/Unreal1089947,
tmux`spear-rich300-scout-museum-heading-v1`, log`scout-museum-heading-v1.log`.
Launch receipt `operations/scout-museum-heading-v1-launch.json`
SHA `b56911c6afd19b9bf31d9d95b6a6de4bc96d275d831ed0ec5974877b8d8a7437`.
This is sampling only, no source adoption/formal/RAW acceptance. Scout reviewer
is preparing the first compact actual-image calibration; routine delegated
content binding is held until exact Root stage GO. No cold floor rescan or
pixel/quality/config changes occurred. Root remains external RAW decision writer;
sole native/GPU authority remains the continuation steward.

## Museum object inventory and visibility findings

The heading pass plateaued at2new compatible content-positive locations and
was stopped at a paired-frame boundary. Both native processes exited. Terminal
`heading-v1/catalog.json` SHA
`30da51845dac9c9998f67a1f7d25cac37cda64948e2bb5fcac3a37e216593c34`
preserves227processed/228placementchecks/217passes/803poses/428renders/
291candidates, noerror. Exact replay SHA
`41f21eee6280ba1dc8dac52e7523ea4a5a359da6973da9ecd47dd361300b931e`
binds positives2/100 and Root negatives5/51/53. These remain uncollected
historical diagnostic evidence; no partial catalog or RAW was adopted.

Root approved one bounded metadata-only Museum inventory. Script under
`operations/museum-object-inventory-planning/20261210T075910201784019Z`
SHA `4a471c5a89b3e9a118d0af78536e4ffe8d588f687488ff643d68ccf067e6a6eb`,
plan b72aaed2…, Root approval fa26c376…; launch receipt36a23dfb….
Controller1104698 and its sole Unreal closed after complete metadata collection:
1306actors/1251meshcomponents,131exact-prior component matches covering15asset
names,0errors/NULLmeshes;246.357s wall/12.936s CPU. No images/floor scans/world
write calls occurred. Output is
`operations/museum-object-inventory/20261210T075910201784019Z`;
completion receipt SHA
`2e76fbdb2bff574f8e2eaa543e62bd7f0b15689949829633222407e8bf0a7338`.
Actor JSONL SHAe76acbb0…; component JSONL SHAa93304c5… . All matched actor
collision-only/all-component bounds are identical and pass the old XY test;
no collision-only omission was observed. General names were absent from the
old steering data. Names remain framing priors, not semantic or front proof.

Root-approved object-targeted scout preparation under
`operations/museum-object-scout-planning/20261210T082230426546571Z`
uses source4101abde…/sealedplanfd611dab…/targets87386526…/approval4b1e5ca3….
It generated335whole-bounds both-eye fitting poses at171historical points,
from80overlap-grouped object hypotheses, with all old native guards retained.
Controller1121824 ran to natural terminal; raw `objects-v1/catalog.json` SHA
`8a7cf803c921dbcc1e4c3f2e8c94e437b4f31edb63ec6f314a223137257da54a`
preserves171locations/319poseattempts/152renders/139hardrows/noerror/~294s.
Root actually inspected initial1/14/31/45 (negative),87 and137 (content-eligible
with obliqueness/outer-crop RAW holds). No exact routine stage GO was issued,
no routine binder authority used, and these two ACKs remain uncollected evidence.
No source/canonical/formal/RAW adoption occurred.

A read-only crosscheck of all131 transformed component boxes against native
single-component actor bounds found center/extent errors≤4.55e-13cm. The low
yield is not a demonstrated transform error. The first object plan used
horizontal standoff only:111/335targets are>5m true3D distance,18nearest optical
bounds>6.5m,157bboxareas<5%image. In139saved depth maps,43target ROIs have a
majority of pixels closer than the nearest intended bound (30over90%), using
max5cm/2%tolerance. First target was≥8.41m with0.37%bboxarea, behind actual
6.41m ROI median depth. Bounds fit does not prove visibility or useful framing.

Root requested true3D2.5–5m distance,≥8%bboxarea in both eyes, exclusion of
object bottoms>5m above floor, and native both-eye centerline LoS before RGB.
First blocking hit outside intended world AABB+20cm is rejected; valid no-hit
is only an unobstructed hypothesis. All old physical/depth/content/spacing
requirements remain. Existing-XYZ corrected draft under
`operations/museum-object-scout-planning/20261210T090247106832678Z-v2`
(source d684da17…, dry9808163a…) has85poses/66locations;9focused fixtures passed.
An exact spatial-only MILP gives an optimistic maximum47positions before
LoS/content/technical losses. Root explicitly instructed NOT to launch this
existing-only cycle and allowed fresh offset/frontal search positions.

## Current pivot: cached Mall live, combined Museum CPU-only

Global remains207accepted/published: Sewer100/Museum60/Mall47. Root owns the
external RAW decision file; no pending or unfinished RAW assignments exist.
Root pivoted GPU scheduling to the already reviewed cached-unvisited Mall
continuation while the Museum correction is prepared on CPU.

C=`operations/mall-cached-continuation-planning/20261210T055519783833729Z`.
Actual locked seal protects16retained+31accepted+5failed Mall locations and
leaves290unvisited compatible cached points/3480unchanged original12poses;
53actual acceptances remain. Sourceece23586…; sealed plan SHA
`bcd4521a02d1c1f0fd47f50765c1477117958c219ed16b0c5d5b5110ea833f17`;
seal receipt cc75ad72… . Root rehashed254inputs and ran actual approval-aware
validation; approval SHA
`b36a769917baea1ece41aec71be4cfd37c8c93e16da34d36a363b68757a1262d`.
One scout launched: controller1140976/Unreal1141200, tmux
`spear-rich300-scout-mall-cached-v1`, log`scout-mall-cached-v1.log`.
Launch receipt SHA
`7c9503bd1c014560486421290195fe87711420bb13aa96b72d98407d08fb52dd`.
No cold floor scan, source adoption or RAW acceptance. Scout reviewer is
preparing a small new cached-stage calibration; old stage GOs are invalid for
this identity. Initial Root calibration and exact cached-stage GO are required
before routine delegated binding; formal pages remain main-owned.

Museum CPU preparer is working only on ONE combined corrected geometry/LoS
operator with fresh object-centered offset/frontal floor positions. Draft is
`operations/museum-object-scout-planning/20261210T091149473387798Z-combined`.
Its initial position proposal has517unique explicit XY columns (<1200),100cm
grid offset[50,50], both signed object-normal hypotheses and3×3lateral offsets.
No floorZ, component or split truth is invented: frozen native floor-layer,
supported-component, qualification, five-probe footprint and headroom helpers
must establish them, then frozen150/300cm compatibility, true3D/size/stereo fit
and both-eye LoS apply. Bounds~700views/1800s, no generic whole-map search.
No Museum native launch or live data mutation is authorized before Root reads
the final minimal source/plan. No more existing-only blind-heading iterations.

## Cached Mall review and final frozen Museum preparation

Root actually reviewed cached Mall initial4 and acknowledged22, rejecting
1/13/19. Exact stage GO SHA
`debfd76273282751f6c39f1ce1645d4f73b5f73137a47464eb5398e68d5cdcf6`
binds ece/bcd/b36/config/new source identity. Initial Root-personal document
`operations/mall-visual/20261210T091635Z-cached-unvisited-v1/initial-calibration/content-decisions.json`
SHA `620bf3b51d80bd710f94da6559f34234a43dc3d56a67bf18c44739f7bc892c24`
preserves all original scores. Routine independent actual-image binding is
now authorized only for this cached stage, with Root-personal:false. Last
witness13supplemental compatible new acquisitions from18positive locations
excludes the already accepted31; it is not a maximum or RAW acceptance.
Continue toward53+margin while useful yield remains, preserving every source.

Authoritative FUTURE Museum sampler is now U, not earlier existing-only drafts:
`operations/museum-object-scout-planning/20261210T093034091184310Z-provenance/museum_heading_extension_v2.py`
SHA `0d9bcb19bb6132a0e7cafd997d436566108fec8b6597d278c0a0a4c4af4bac08`;
dry `objects-dry-plan-0d9bcb19bb61.json`
SHA `424c3f5955ffedf90046d72994f1399b2457d7d554ebcbd5c3d5f9933daec431`.
Root read and code-approved corrected true3D250–500cm, whole-bounds3%margin/
8%area in BOTH eyes,0..45pitch, both-eye native centerline LoS, and517fresh
object-relative offset floor columns. Frozen floor layers/components/regions,
actual five-probe support/headroom and all old capture/spatial/content gates
remain. Fresh and85historical corrected poses interleave within700views/1800s.
Fresh points truthfully bind actual `fresh-object-support.json` path/SHA and
point hash; cached points alone carry historical support provenance. Four
focused provenance fixtures passed; old Qc7/P2/4101 sources remain preserved.

The required runtime-aware Museum adopter is
`operations/museum-heading-catalog-planning/20261210T061954324683259Z/derive_museum_objects_runtime_generation.py`
SHA `9724c7fbec4022fb41da0f20cc99b4ea0f6244f60f7ecaa1c34baf49b27e1b1a`.
Root fully read and code-approved it with13focused tamper fixtures. It validates
actual fresh floor reconstruction/components/regions, runtime combined schedule
path/hash/count, actual point/pose/target membership and both-eye raw LoS replay.
Fresh poses are never claimed to be part of the initial85historical sealed plan.
Old three-parent31046 admission/whole2exception/13Root documents/source choices,
37accepted dictionaries/references, failed filters, unused references, frozen
selection, exact partial quotas and idle/locked atomic rederivation stay intact.
Final receipt `U/runtime-adopter-final-receipt.json`
SHA `43db89e8855a02d7b39f56d23acf980aca3952b4a7fe5d01136c688b6cdb24a8`.

All necessary Museum code is frozen. No further iteration is authorized absent
a concrete runtime blocker. Actual global-idle boundary seal and exact Root
scout approval are still required before Museum native launch. Current sole
native remains cached Mall controller1140976/Unreal1141200; external RAW decision
writer remains Root, global accepted/published207. No unfinished RAW assignments.
