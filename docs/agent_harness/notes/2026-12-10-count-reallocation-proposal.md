<!--
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
-->

# Flexible 300 count reallocation proposal

Task/date: prepare a count-only Sewer source pool and count-transition plan for
the user's flexible 300-scene allocation, 2026-12-10.

Baseline Git state: `main...origin/main [ahead 1]` with unrelated modified and
untracked work already present. This task changed no repository code; this note
is its only repository edit. Run artifacts were written under the existing
campaign's `operations/` tree. No commit or push was made.

## Verified facts

- User's flexible total permits the proposed target counts **Sewer 120 / Museum
  76 / Mall 104**. At the proposal boundary, accepted counts were **100 / 76 /
  104** (280 total), leaving 20 Sewer acceptances.
- The active policy, controller, and activation remain unchanged at
  100 / 76 / 124. Their hashes remain respectively `b2f59db579e6e5cf619c74fb7bf4c8f4522fa7234eb63ac13111a1bdab827889`,
  `99b7bf60e0bb44f077e8252dd8179806656aa6a8c3775fa8c3683e97ca953d8b`, and
  `fb2d41f1e2c452529dda0069f74337fe4945aa39df0345fb43d50208d8aad538`.
- The exact terminal lower-bound source witness is
  `/mnt/share/local/eph/clid-sim-dataset/runs/rich-scenes-300-20261209T152736Z/operations/delegated-scout-review/sewer-native-subject-v1/witness-recovery-20261210T2036Z/witness.json`
  SHA `c0214d953e75f01b614c4b86dbcb89b9c75a3963223c59f846e6194f802423a0`.
  It binds the terminal source catalog SHA `7f33b4564fc941a375453f8e8ae29f14c542911c9a76bd3efcae95c506dd2b62`,
  protected pilot-state SHA `48faa6984ac99f95d6cafbe91756c069cfe013ca1fb1b66a032218c828c701c2`,
  44 positive reviewed rows, and 25 compatible source positions. It is a
  lower-bound witness; the resulting selector's actual candidate/reference
  tuples are preserved separately in the generated catalog.
- The dual authority adapter validates the six immutable historical
  `/root/raw_review_terra` documents against their original delegation/GO/binder
  and the two `/root/review_recovery` documents against the recovery
  delegation/GO/binder. It checks per-batch snapshots against exact source
  bytes, preserves truthful reviewer names, and calls the unchanged shared
  decision join once across all eight documents.

## Prepared artifacts

- Policy:
  `/mnt/share/local/eph/clid-sim-dataset/runs/rich-scenes-300-20261209T152736Z/operations/flexible300-count-reallocation-v2_1/count-policy.json`
  SHA `c2f2420e1daa8f01a72b73063d5dc9dd4d07f10931cba3793ae7cbd03841c65e`.
- Controller:
  `/mnt/share/local/eph/clid-sim-dataset/runs/rich-scenes-300-20261209T152736Z/operations/flexible300-count-reallocation-v2_1/clid_scene_campaign_flexible.py`
  SHA `c0204bc9634d1fd53ce2e4ea8d71a3f70cb577c8e9b1ab3b62a12efd8fb2df7b`.
- Count adopter:
  `/mnt/share/local/eph/clid-sim-dataset/runs/rich-scenes-300-20261209T152736Z/operations/sewer-native-subject-planning/sewer-count-reallocation-v2_1/derive_sewer_count_reallocation_overlay.py`
  SHA `1f8d6c9ab5e6f54b679e967f3193fd0deec806adce4d184b2a680936ea778e5c`.
- Dual authority overlay:
  `/mnt/share/local/eph/clid-sim-dataset/runs/rich-scenes-300-20261209T152736Z/operations/sewer-native-subject-planning/delegated-review-dual-v1/derive_sewer_delegated_review_dual_overlay.py`
  SHA `f821a0cfb53ab5f90a5a5c09018f2a14b312190d009244436db1a9752e7c11d2`.
- Source proposal directory:
  `/mnt/share/local/eph/clid-sim-dataset/runs/rich-scenes-300-20261209T152736Z/operations/sewer-native-subject-planning/sewer-count-reallocation-v2_1/proposals/20261210T211214743602Z/`.
  `proposal.json` SHA `a112bd833a62d942944e7359df2aefb40ed30bc2771ff516a191e70cb56b159c`,
  `catalog.json` SHA `08fce00c51dd04e9ab8b9ddffcc9f760aa4997bc6596c171fea1a33b90b3cfc6`,
  and `hardguard-audit.json` SHA `e66958b5faef17661db6f83d9fd89a796bf6326619b25c3ae816af9ed8496958`.
  The proposal holds 109 source slots (84 accepted before stage plus 25 fresh),
  20 actual acceptances remaining, 44 exact reviewed/hardguard-passed rows, and
  zero hardguard rejects. Automatic acceptance is false and manual review is
  required.
- Idle transition plan:
  `/mnt/share/local/eph/clid-sim-dataset/runs/rich-scenes-300-20261209T152736Z/operations/flexible300-count-reallocation-v2_1/count-reallocation-plan.json`
  SHA `2d4d0262a46e9b1e1e6242065b90f5fe57b5f13a7a19a6ee83c94957a1007e3d`.
  It records accepted 100 / 76 / 104 and targets 120 / 76 / 104 with status
  `proposal_only_not_activated`. Its policy SHA is the current `c2f2420e…`,
  controller SHA is `c0204bc9…`, state SHA is `48faa698…`, and manifest SHA is
  `12aed81078b5b0f551cd27d6e478d7eceb47a7655316526a3d861fb6eec39ab8`.

## Checks and limits

- `/tmp/count_reallocation_20261210/test_count_reallocation_synthetic.py`:
  **5 passed** under `/home/yashturkar/miniconda3/envs/spear-env/bin/python`.
  Checks cover count-only source review, frozen acquisition block byte and AST
  identity, synthetic source-pool and idle-boundary guards, preview-only adopter
  construction, and actual read-only dispatch of all eight witness-bound
  review documents (44 positive rows).
- Static `review_bundle()` reports 12 count-only functions changed and eight
  pixel/source/QA callables unchanged. The frozen acquisition tail is
  byte-identical at SHA `25ddf8238e8bce8143bca3a119c88a40708554da2499dc0399d7dbe7d6c7a697`;
  the AST equality check also passes.
- The proposal's canonical catalog snapshot still matches the current
  canonical catalog. The new activation receipt
  `/mnt/share/local/eph/clid-sim-dataset/runs/rich-scenes-300-20261209T152736Z/flexible300-count-policy-reallocation-v2.json`
  does not exist. No manifest, scene bytes, publisher state, canonical scout
  catalog, formal scout approval, or capture process was changed or launched.
- Commands and logs are retained at `/tmp/count_reallocation_20261210/`,
  including `run_count_adopter_proposal_v2_1_attempt4.sh`,
  `proposal-v2_1-run-attempt4.log`, `plan-v2_1-run.log`, and the test script.

## Deferred work and next action

This is a proposal, not an activation. Root must create and review the exact
approval bound to policy SHA `c2f2420e…`, controller SHA `c0204bc9…`, transition
plan SHA `2d4d0262…`, accepted-count snapshot, source-pool proposal SHA
`a112bd83…`, and catalog SHA `08fce00c…`. Only after that approval and a fresh
idle-boundary check may the controller change `environments[*].target_scene_count`
to 120 / 76 / 104. The separate source catalog still needs formal scout review
and subsequent physical capture/actual stereo acceptance; the 25 positions
are source candidates, not accepted scenes.
