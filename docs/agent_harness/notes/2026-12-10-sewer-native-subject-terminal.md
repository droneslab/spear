<!--
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
-->

# Sewer native subject scout terminal recovery

Date: **2026-12-10 UTC**. This records the read-only recovery of the previously
authorized Sewer native subject scout after the daemon restart. It does not
approve a capture-generation adoption, a quota change, or any scene.

## Baseline and verified state

The Spear worktree was already dirty on `main` (`ahead 1`) with unrelated
documentation, CLID examples/tests, and scene assets. Those changes were
preserved. No source code, native configuration, map, calibration, pixels, or
campaign count policy was changed; no commit or push was made.

Run root:
`/mnt/share/local/eph/clid-sim-dataset/runs/rich-scenes-300-20261209T152736Z`.
At recovery, campaign progress was **280 accepted and qualified, 280 published,
zero review-pending**: Sewer100 / Museum76 / Mall104. The published export had
61,600 stereo pairs and 123,200 synthetic uint16 RGGB arrays, with a fresh
strict consumer pass. The publisher status remains `in_progress` because the
authorized 300-scene total is not complete. The count policy is still
100/76/124; its count-only file SHA256 is
`b2f59db579e6e5cf619c74fb7bf4c8f4522fa7234eb63ac13111a1bdab827889`.

The existing controller1510330 and Unreal1510897 exited before the recovery
inspection completed. Their exact source operation is
`operations/sewer-native-subject-planning/20261210T181036Z/`; source SHA256 is
`8a892ad6594d10d7d719a0c3670f9ec84a1a35f0191ee94cfc21bc9af61f6899`, sealed
plan SHA256 `cb38ecb1372953ace795786304ede57002ea84a94474ddc3d6aa1db53a960883`,
and scout-only approval SHA256
`23972793c6c63dbc1decfc607b2b70701ee6f9a1fcdc787dfc120c973eedb7b2`.

The terminal catalog
`discovery/sewer/stages/native-subject-v1/catalog.json` is SHA256
`7f33b4564fc941a375453f8e8ae29f14c542911c9a76bd3efcae95c506dd2b62`, with
status `boundary_stopped_preserved` and stop reason “Fixed Python operator CPU
budget reached; Unreal CPU is bounded by wall time separately”. It reports
4,571.6 elapsed seconds, 514 fresh-qualified locations, 1,117 candidate views,
and 1,876 attempted/rendered views. The final log records graceful Unreal and
SPEAR client teardown. At 2026-12-10 20:33 UTC, process, tmux-session, and
native-writer-lock checks found no live Sewer native controller or Unreal
process and no lock holder. The exit code was no longer available; no steward
stop request was sent.

Immutable terminal receipt:
`operations/sewer-native-subject-terminal-native-receipt-20261210T203303Z.json`,
SHA256 `4d22b44ab56a35a068494d57ba7fd10489005b19860759a0cf700c792147cd43`.
The requested viewer `http://100.90.92.76:8781/` and the count-aware publisher
remain running; neither was changed.

## Content evidence and boundary

The latest pre-recovery compatible-witness receipt has witness count20 and
source-catalog SHA256
`93c5424f9d627eb2e427ae19d9a5af063e01944982c10eeda109151f21232283`. All 20
selected candidate IDs remain in the terminal catalog, but the receipt is not
bound to the terminal catalog hash and does not authorize adoption or capture.
The newly authorized `review_recovery` reviewer added two content documents
bound to the exact terminal catalog. The second contains six individually
opened machinery/drum/pallet views over three positions. The complete fresh
compatible witness is
`operations/delegated-scout-review/sewer-native-subject-v1/witness-recovery-20261210T2036Z/witness.json`,
SHA256 `c0214d953e75f01b614c4b86dbcb89b9c75a3963223c59f846e6194f802423a0`.
It binds all eight decision/index documents (six preserved under the old
`/root/raw_review_terra` identity, two under `/root/review_recovery`) to the
terminal catalog and unchanged protected state. It records 44 actual-image
positive rows, 44 eligible rows, zero guard rejects, and 25 unique locations
selected by the frozen selector with 1.5 m same-split and 3 m cross-split spacing.
All document hashes were independently rechecked; every document records
`actual_image_review: true` and `auto_accept: false`. This remains a source
capacity witness, not adoption, formal scout, physical capture, or actual RAW
acceptance.

At this initial witness checkpoint, Root had not adopted the proposed
120/76/104 split or changed the count policy. The later approval and activation
below supersede that status. Existing physical, depth, spatial, temporal,
content, and integrity gates remain unchanged.

## Count-only transition proposal (21:05 UTC snapshot)

The current policy draft is now durable at
`operations/flexible300-count-reallocation-v2/count-policy.json`, SHA256
`7a08fca368a70c01675707099d49937809ae9cf7bfbd12a8320712287bd2ba2a`. It
proposes targets Sewer120 / Museum76 / Mall104, a +20/0/−20 count delta, and
20 additional accepted Sewer scenes. Its prepared-artifact bindings for the
terminal catalog, 25-position witness, protected state, count controller,
dual-authority review adapter, and Sewer adopter all matched their files during
read-only inspection. The active run manifest still has 280 scene entries and
targets 100/76/124; the previous activation remains byte-identical and the new
activation file does not exist. The draft status is
`prepared_for_root_review_not_activated`; it has not authorized source
adoption, formal scout approval, publisher replacement, or capture.

## Proposal preview follow-up at 2026-12-10 21:05 UTC

The policy preparer attempted the source-pool preview at 20:55 UTC. It stopped
in the custom validation before writing a proposal directory because the draft
required the generation selector to reproduce the witness's exact
candidate/reference pairings (`source_rows != witness_rows`). The 25-position
witness is a lower-bound source-view witness; the generation selector performs
a separate fresh selection. The revised draft separates witness candidate and
location membership from validation of the actual 25 supplemental selector
results, while retaining exact review, catalog, physical, protected-boundary,
and unused-reference checks. No proposal was produced by the failed preview;
the manifest, active count policy, accepted scenes, and pixels were not changed.
At note time, the revised validator was still in `/tmp`; the durable adopter
path retained the earlier guard. At 21:05 UTC the updated validator still
needed review and a successful durable proposal run.

## Durable proposal follow-up at 2026-12-10 21:14 UTC

The corrected v2_1 preview succeeded and produced a review-only Sewer source
pool proposal at
`operations/sewer-native-subject-planning/sewer-count-reallocation-v2_1/proposals/20261210T211214743602Z/proposal.json`,
SHA256 `a112bd833a62d942944e7359df2aefb40ed30bc2771ff516a191e70cb56b159c`.
Its catalog SHA256 is
`08fce00c51dd04e9ab8b9ddffcc9f760aa4997bc6596c171fea1a33b90b3cfc6`; its
hardguard audit SHA256 is
`e66958b5faef17661db6f83d9fd89a796bf6326619b25c3ae816af9ed8496958`.
The frozen selector produced 109 fresh slots: the 84 current fresh accepted
Sewer scenes plus 25 new positions; 20 additional acceptances are required. All 44
reviewed positive source rows passed hardguard audit with zero rejects. The 25
supplemental rows are unique, point to 25 unique unused reference scenes, and
their candidate/location pairs match the terminal witness. The proposal keeps
`automatic_acceptance: false`, `manual_review_required: true`,
`formal_scout_approval_written: false`, and `canonical_replaced: false`.

The count-only plan is
`operations/flexible300-count-reallocation-v2_1/count-reallocation-plan.json`,
SHA256 `2d4d0262a46e9b1e1e6242065b90f5fe57b5f13a7a19a6ee83c94957a1007e3d`. It
binds the unchanged 280-scene state and manifest, proposes 120/76/104, requires
20 additional Sewer acceptances, identifies only environment target metadata
as a future manifest change, and records no pixel or scene-entry writes. The
At 21:14 UTC, the plan remained `proposal_only_not_activated` and the active
policy was 100/76/124. That status was later superseded by Root's activation.

## Count activation, source adoption, formal approval, and capture

At 2026-12-10 21:22 UTC, Root approved and activated the count-only
120/76/104 allocation. The Root approval is SHA256
`b8123d458a713f3097815344bac321b5af6867afac0b2d73a617452cb2b39811`; the
activation receipt is
`operations/flexible300-count-reallocation-v2_1/count-reallocation-activation-receipt-20261210T212238Z.json`,
SHA256 `dc8e7f746b01ab53457531e84dc1f4990f2d8d57ecd3b3c3282fd86e3c24b926`.
It changed only environment target metadata in the manifest. The manifest
retains280 scene entries; source images, scene ancestry, capture recipe and QA
were not changed. The previous count activation and manifest snapshot remain
preserved.

The owned old publisher1340256 was stopped at its idle boundary and replaced
with controller1603168 in tmux`spear-rich300-publication-flexible-v2_1` using
the approved count overlay. Its launch receipt SHA256 is
`c7fde5f373d83ac9d86944c819013e36715752adea4a85ceaadafccbe31b7e9c`. Viewer
468196 remains at **http://100.90.92.76:8781/**; Lightning was untouched. At the
last check, publication still reported the existing280 scenes /61,600 pairs /
123,200 arrays and strict consumer true while the new publisher refreshed its
count-policy binding.

Root approved exact source adoption with
`operations/sewer-native-subject-planning/sewer-count-reallocation-v2_1/proposals/20261210T211214743602Z/root-adoption-approval.json`,
SHA256 `b653735572a7609dbd49694b4d951d2a9467bd1dcb40d9a8c822c85c4f6c67d7`.
The `1f8` adopter replaced the canonical Sewer catalog with the exact proposal
catalog SHA256 `08fce00c51dd04e9ab8b9ddffcc9f760aa4997bc6596c171fea1a33b90b3cfc6`.
The adoption receipt is
`operations/sewer-native-subject-planning/sewer-count-reallocation-v2_1/sewer-source-adoption-receipt-20261210T212539Z.json`,
SHA256 `010b1eba1ea65caf15c0caebf99cb110d9b1080427df1fa04c810a8aece80f4a`.
No scene payloads or RAW files were copied or changed.

Root then approved the formal scout review. The formal index is
`review-sheets/scout/sewer/stops0/index.json`, SHA256
`f5b47dfce641f0634e9687272c677b2d6c7e9d73ce1edf1c92059d254d2063d1`, bound to
catalog08fce0…b3cfc6. It contains200 rows; Root approved the109 selected
positions (84 prior fresh +25 new), with no reserve IDs approved. Exact selected
IDs and row hashes are in
`operations/sewer-native-subject-planning/sewer-count-reallocation-v2_1/formal-review-selected-ids-v2_1.json`,
SHA256 `8e8dda088379fe8aafc7cfb8195b3d1533c9f94ce8e402136003d32e26e74eb6`.
The previous stops0 sheet was preserved under the operations directory. The
new generation archive contains220 files and passed
`ScoutContentLineage.generation()` resolution. Its receipt SHA256 is
`e311b06db04f635b240845ff7ccc83ecfa76a1d0e717d7ecee4b5ef62b669ec9e`.

At 21:45 UTC, the sole approved Sewer capture controller1616730 started and
launched Unreal1619127. The first scene initially entered `.in_progress` as
`sewer-rich300-a9df8c86fa86307c-r01` (candidate
`eb48dd2a4fa69945b9e1`, location `a9df8c86fa86307c1c44`). At that initial
check it was still `pending` while writing linear parents; the following
section records review and acceptance. The current actual-RAW decision writer
is `/root/review_recovery` under fresh Root handoff SHA256
`026e21b57b29460efe009bcc21682d7754a57fa2599fa6265287cc146c660a5b`; the old
`b935…` handoff remains historical. Wait for the full immutable scene and
reviewer decision before treating it as accepted or launching another client.
Root assigned the first accepted-scene lineage/24-sample proof to the steward.
The earlier proof runner pinned to the old handoff was preserved and not run.

## Actual RAW review and first lineage proof at 2026-12-10 22:08 UTC

Under the fresh Root handoff, `/root/review_recovery` merged actual stereo
acceptance for the fan-grille scene `sewer-rich300-a9df8c86fa86307c-r01`
(SceneSHA `a6bb77c6bcd6f5eb95ebc343775541ff8f7131ca685a272fc63c979803ce0673`)
and the instrument-panel scene `sewer-rich300-60b5f5b8d15c47b3-r01`. Root
personally inspected both eyes and authorized the fourth qualified console
scene; its external decision SHA is
`de9d259ca972781ef9ccaf54aec02ba955dfda9f717d2d33ed21dc90526a4f78`. This
decision had not yet been applied to `pilot-state.json` at the latest progress
snapshot, so the campaign still reported283 accepted,284 qualified, and one
review-pending scene. The capture controller continued with one more pending
assignment.

The first accepted new scene passed a fresh lineage proof and forced24
synthetic RGGB derivative checks under the fresh handoff. Lineage proof SHA256
`3a15da9ee9cd67137ed8b20af94fbcf4f3842a8aad33c37163550921ab0b005f`; derivative
receipt SHA256 `b1ddd23c5d211efe9fb2b0038b7121aae9d1a4f20e773c320039933bd06f269d`.
The v2_2 proof runner is a separate copy with the exact new handoff path/SHA; the
old b935-bound runner remains untouched. At this checkpoint publication was
283 scenes /62,260 pairs /124,520 arrays with fresh strict consumer true and
zero errors. One native capture pair remained active.

## Capture progress at 2026-12-10 22:12 UTC

The campaign now reports 285 accepted, 286 qualified, and one awaiting actual
review (Sewer105 / Museum76 / Mall104). The c020 publisher has exported284
scenes / 62,480 pairs / 124,960 arrays with a fresh strict consumer pass and
zero publication errors. Fifteen Sewer acceptances remain. One native
controller/Unreal pair continues under the existing v2_1 session; no second
native client is active. The approved actual reviewer handoff remains
`sewer-restart-external-review-writer-handoff.json` SHA256
`026e21b57b29460efe009bcc21682d7754a57fa2599fa6265287cc146c660a5b`.

## Capture progress at 2026-12-10 22:22 UTC

The campaign has advanced to288 accepted,289 qualified, and one scene awaiting
actual review (Sewer108 / Museum76 / Mall104);12 Sewer acceptances remain. The
publisher has exported287 scenes / 63,140 pairs / 126,280 arrays, strict
consumer true and zero errors, and is catching up with the latest accepted
scene. The single native capture pair remains active; no additional controller
or Unreal client is running.

At22:29 UTC, the latest checkpoint was290 accepted,291 qualified, and one
awaiting actual review (Sewer110 / Museum76 / Mall104). The publisher had
exported289 scenes /63,580 pairs /127,160 arrays with strict consumer pass and
zero errors; ten Sewer acceptances remain.

At 22:39 UTC, the checkpoint advanced to293 accepted,294 qualified, and one
actual-review pending (Sewer113 / Museum76 / Mall104). The publisher had
exported292 scenes /64,240 pairs /128,480 arrays with strict consumer pass and
zero errors. Seven Sewer acceptances remain under the same single native pair.

At 22:42 UTC, the checkpoint was294 accepted,295 qualified, and one
actual-review pending (Sewer114 / Museum76 / Mall104). The publisher had
exported293 scenes /64,460 pairs /128,920 arrays with strict consumer pass and
zero errors; six Sewer acceptances remain.

At 22:45 UTC, the checkpoint advanced to295 accepted,296 qualified, and one
actual-review pending (Sewer115 / Museum76 / Mall104). The publisher had
exported294 scenes /64,680 pairs /129,360 arrays with strict consumer pass and
zero errors; five Sewer acceptances remain. Reviewer merged the next source
scene decision and the capture controller applied it at the normal boundary.

At 22:48 UTC, native state advanced to296 accepted,297 qualified, and one
actual-review pending (Sewer116 / Museum76 / Mall104). The reviewer merged
scene16 and was opening scene17. The publisher had exported295 scenes /64,900
pairs /129,800 arrays with strict consumer pass and zero errors; four Sewer
acceptances remain.

At 22:52 UTC, native state advanced to297 accepted,298 qualified, and one
actual-review pending (Sewer117 / Museum76 / Mall104). The publisher had
exported296 scenes /65,120 pairs /130,240 arrays with strict consumer pass and
zero errors; three Sewer acceptances remain.

At 22:58 UTC, native state advanced to298 accepted,299 qualified, and one
actual-review pending (Sewer118 / Museum76 / Mall104). The publisher had
exported297 scenes /65,340 pairs /130,680 arrays with strict consumer pass and
zero errors; two Sewer acceptances remain.

## Final completion at 2026-12-10 23:18 UTC

The c020 count-aware finalizer and a separate fresh spear-env independent
verifier both passed. Final receipt
`final-completion-receipt.json` SHA256
`5f45b8996c4a1d8ab78f2bbce4973c028b1581e135542281f43efff94d50cf6f` records
state `complete_300_accepted_and_published_700_not_started`, with300 accepted
and qualified (Sewer120 / Museum76 / Mall104),66,000 pairs,132,000 arrays,
fresh strict CLID pass, fresh native integrity, and exactly7,200 sampled
derivatives (24 per scene). The scout content-lineage check covers245 fresh and
55 retained scenes and preserves original content scores.

The separate independent verifier receipt is
`final-independent-flexible300-receipt-v2_1.json`, SHA256
`eb3700aba6a6c0bbe538f93eb391fab7aece09196053333dd0c4e281870c3108`; it also
records `passed:true` and the same300-scene counts, split, strict consumer, and
7,200-derivative proof. Root independently verified this receipt. The final
actual-RAW reviewer returned external decision ownership to Root under
`operations/sewer-restart-reviewer-handback-20261210.json` SHA256
`c19b281b30d72eaa38bac7155c4d32cab5a1edb8ac27cc3ad5239d0a48d6fae7`.

At final process check, no capture controller, Unreal process, publisher, or
native-writer-lock holder remained. The requested viewer still returned
HTTP200 at **http://100.90.92.76:8781/**. Lightning was untouched.

## Checks and next action

The terminal recovery used read-only process/tmux/lock inspection, launch/log
review, SHA256 checks, and campaign/publication count inspection; no tests or
native client were started at that recovery boundary. Later count activation,
source adoption, formal indexing, capture, and first lineage proof are recorded
above.

The authorized300-scene task is complete. Preserve this final data and
verification; the remaining700 require a new user request. No commit, push,
upstream, NAS write, or further cleanup was performed.
