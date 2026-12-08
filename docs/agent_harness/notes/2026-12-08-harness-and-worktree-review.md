<!--
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
-->

# Harness adoption and full unstaged worktree review

Date: **2026-12-08**. Repository: `/home/yashturkar/Workspace/spear`.
Reference: `/home/yashturkar/Workspace/lightning` (read only).

Follow-up: the user chose a standalone docs workflow. The
[later decision](2026-12-08-standalone-harness.md) supersedes the initial
orchestration integration below; the source review and verification remain valid.

## Request and baseline

Review all unstaged work, establish whether an agent harness exists, and adapt
Lightning's documentation/memory pattern. Baseline branch `main`, HEAD
`bbb42885fd4fb2645f867c226c0fd169e50f6c9a`; no staged changes. Eight tracked
files had 196 insertions and 32 deletions; 501 files were untracked. The
[baseline inventory](2026-12-08-worktree-inventory.json) records every one of
those 509 paths, sizes, and SHA256 hashes before this task's documentation edits.

## Existing harness and resulting decision

Spear already has a substantial [Control Tower harness](../../../.control-tower/docs/overview.md):
specialist agents, typed packets, task/state records, L0/L1 memory, raw L2
sessions/transcripts, and a structured decision graph. Its
[configuration](../../../.control-tower/state/project.json) enables an adopted
docs harness rooted in `docs/` but has empty root-map/index lists. There was no
root `AGENTS.md` or `docs/agent_harness/` before this task.

Tower memory contains September checkpoints and inferred decision proposals;
these are historical evidence, not newly verified running jobs or accepted user
decisions. [Scribe](../../../.control-tower/agents/scribe/prompt.md) already makes
`docs/` durable truth and Tower memory operational state.

Lightning uses root `AGENTS.md`, `START_HERE.md`, short `L1.md`, durable `L2.md`,
and dated evidence notes. Its docs harness has no executable runtime to copy.
Adopt that structure here, preserve the Tower archive, and keep existing project
docs authoritative. No Lightning-specific scientific state, locks, holds,
services, or approvals were imported. Decision records: [L2](../L2.md).

## Complete original change inventory

| Path | Status and observed change |
| --- | --- |
| [README.md](../../../README.md) | Modified: world migration/dependencies, UE 5.5.4/source setup, matched beacon launch, and source-versus-cooked packaging instructions |
| [clid_path_collection.py](../../../examples/flashlight/clid_path_collection.py) | Modified: `target_per_environment` accepts an environment-to-count mapping |
| [clid_sim_capture.py](../../../examples/flashlight/clid_sim_capture.py) | Modified: removes 300 GiB fixed cap, threads optional reconciliation, skips full incremental callback/end audits, wraps startup failures, adds bounded batch-retry delay |
| [clid_sim_collect.py](../../../examples/flashlight/clid_sim_collect.py) | Modified: validates unequal target mappings, adds identity/state reconciliation fast path, enables incremental auditing for coordinator captures |
| [clid_sim_dataset.py](../../../examples/flashlight/clid_sim_dataset.py) | Modified: registers Cyberpunk Market/Home Interior, adds `DatasetWriter(reconcile=...)` |
| [instance.py](../../../python/spear/instance.py) | Modified: initializes process ownership and cleans up child/client on early launch/RPC-constructor failure |
| [test_clid_sim_capture.py](../../../tests/test_clid_sim_capture.py) | Modified: tests skipped incremental reconciliation and recoverable startup wrapper |
| [test_instance_shutdown.py](../../../tests/test_instance_shutdown.py) | Modified: tests owned-process cleanup after failed client initialization |
| [clid_sim_recorded_christo_2m_first_set.yaml](../../../examples/flashlight/configs/clid_sim_recorded_christo_2m_first_set.yaml) | Untracked: five-environment, 744-scene fast recorded-path collection |
| `cpp/unreal_projects/SpearSim/Content/SPEAR/Scenes/raanak_scene/` | Untracked: 500 binary `.uasset` files, 337,660,290 bytes (322.02 MiB) |

All 500 assets were inventoried and hashed. Directory counts: 265 `Meshes`,
141 `BakedMeshes`, 47 `BakedMaterials`, and 47 `BakedTextures`. Every asset has
the Unreal package magic bytes `c1 83 2a 9e`. These checks do not establish
dependency completeness, visual appearance, collision, or cook compatibility.

The local map
`/home/yashturkar/Workspace/spear/cpp/unreal_projects/SpearSim/Content/SPEAR/Scenes/raanak_scene/Maps/raanak_scene.umap`
exists but is ignored by `.gitignore:104` (`*.umap`), and no scene files are
tracked. Git's untracked asset listing therefore omits the map. Decide how to
include the map and dependencies before sharing/checking in this world;
`.gitattributes` already assigns `.uasset`/`.umap` to Git LFS.

## Findings remaining in the original source

### 1. Rejected scenes can be restored to the root manifest

[clid_sim_capture.py:1581](../../../examples/flashlight/clid_sim_capture.py#L1581)
skips live writer reconciliation after the completion callback in incremental
mode, now always selected by the coordinator. The rejection callback compacts
the scene, deletes its directory, and removes its on-disk root entry. The live
writer still holds that entry, and its later `_write_manifest()` at line 1861
restores it. This breaks accepted-scene accounting and later audits.

Reproduced in temporary data by enabling incremental mode in
`test_clid_sim_collect.ClidSimCollectTests.test_callback_failure_after_full_contract_compaction_cannot_restore_scene`:
wrap `_notify_scene_completed` to set `args.incremental_audit = True` before
calling the original function, then run that existing test. The rejected root
entry reappears. The existing regression uses default nonincremental mode,
so it continues to pass.
The supplied first-set config disables assessment; this finding affects the
shared assessment-enabled collector path rather than its normal accept branch.

### 2. Resume skips existing data integrity checks

[clid_sim_collect.py:290](../../../examples/flashlight/clid_sim_collect.py#L290)
compares scene IDs/state and returns `identity_state_fast_path` without checking
the arrays or hashes. The incremental writer also skips reconciliation. A
missing/corrupt array can therefore remain counted as complete and skipped on
resume until the final strict audit fails. The capture comment claiming full
reconciliation on resume no longer describes this path.

Reproduced with a valid temporary scene followed by corrupting one array:
`_reconcile_root_manifest` returned `reconciled: false`, `scene_count: 1`,
`verification: identity_state_fast_path`; `audit_scene` returned `failed`.
Restore validated resume accounting or define a cache contract that actually
establishes data integrity before trusting completion.

### 3. Startup cancellation is converted into a retryable failure

[clid_sim_capture.py:626](../../../examples/flashlight/clid_sim_capture.py#L626)
catches `BaseException`, including `KeyboardInterrupt` and `SystemExit`, and
wraps them in `RuntimeUnhealthyError`. Ctrl+C during startup can consequently
enter retry/backoff handling. Preserve cancellation; exception-safe resource
cleanup in `Instance` can still catch and re-raise `BaseException`.
Confirmed with mocked startup: `spear.Instance` raising `KeyboardInterrupt`
produces `RuntimeUnhealthyError` with `KeyboardInterrupt` as its cause.
No live startup/cancellation was run.

### 4. Global environment additions change legacy behavior

[clid_sim_dataset.py:65](../../../examples/flashlight/clid_sim_dataset.py#L65)
adds two environments to the shared registry. `PRODUCTION_QUOTAS` derives from
that registry, changing the legacy default from **500 to 695** scenes while
pilot/QA remain three-map schedules. `_ensure_writer` compares environment
sets, so an existing legacy three-map root cannot resume unchanged. The
configured 744-scene first set supplies its own five-map targets.

The [static dataset guide](../../clid_sim_static_dataset.md) still describes
500 production scenes, the removed 300 GiB cap, and older recorded-path limits.
Choose registry scoping or a migration policy, test legacy resume, and reconcile
the documentation before relying on those paths. No migration was attempted.

## New config and saved dataset status

Verified configuration:

| Environment | Target | Saved accepted/indexed | Remaining |
| --- | ---: | ---: | ---: |
| Sewer | 331 | 331 | 0 |
| Cyberpunk Market | 179 | 179 | 0 |
| Museum | 119 | 119 | 0 |
| Shopping Mall Scene | 99 | 90 | 9 |
| Home Interior | 16 | 0 | 16 |
| Total | 744 | 719 | 25 |

Config uses 2 m distance triggers, 100 Unreal location units/m, fixed path
order, no orientation augmentation, default train split, `fast_smoke`,
2 integration samples, render scale 1, and assessment disabled/deferred.
Each scene schedules 110 synthetic RGGB `uint16` arrays / 55 stereo pairs at
1920×1200: 11 powers × 5 exposures (1/2/4/8/16 ms) × 2 eyes. The plan's storage
estimate is **422,372,966,400 bytes (~393.4 GiB)**, an estimate rather than an
observed full-run size. Config guards are 1 TiB minimum free and a 700 GiB run
cap; removal of the lower-level 300 GiB cap does not remove these guards.

Verified existing absolute paths:

- Output root: `/mnt/share/local/eph/clid-sim-dataset`.
- Run root: `/mnt/share/local/eph/clid-sim-dataset/runs/recorded-christo-2m-first-set-v1`.
- Rig: `/home/yashturkar/Downloads/camera-rig_20260816_145419`.
- Editor: `/home/yashturkar/UnrealEngine-5.5.4-source/Engine/Binaries/Linux/UnrealEditor`.
- Route root: `/mnt/share/local/eph/clid-sim-dataset/paths/`; all 9 full route
  paths in the YAML exist and their recorded map paths match the five configured
  environment map identities. File existence does not certify runtime readiness.

The saved `collection_state.json` says **interrupted**, updated
`2026-09-13T08:37:11.610013Z`. `run_manifest.json` indexes the same 719 complete
scene records but remains `in_progress`; saved config identity matches the
current YAML. Counts were read from metadata, without re-auditing all arrays.
Saved `sim_audit.json` says complete but is dated `2026-09-11T11:21:35.475519Z`
and covers only **200 sewer scenes**, all marked legacy-unverified for interior
evidence. It does not establish integrity/completion of the current 719 scenes
or visual/physical acceptance. No run was resumed by this task.

## Changes made by this task

- Added root `AGENTS.md`, this `docs/agent_harness` layer, and a baseline
  inventory. L2 records adoption, retained contracts, viewer preference, and
  unresolved source/data issues.
- Linked the new entry point from both `CLAUDE.md` and the matching Cursor rule.
- Preserved every original modified/untracked source and binary asset. No
  product fixes, asset import/cook, dataset writes, commit, or push were made.

## Verification

Focused existing suites:

```bash
PYTHONPATH=python:. python -m unittest discover -s tests -p 'test_clid*.py'
PYTHONPATH=python:. python -m unittest discover -s tests -p 'test_instance_shutdown.py'
```

The CLID command ran 166 tests (165 passed, 1 skipped); instance shutdown ran
6 tests (all passed). Total: **172 run, 171 passed, 1 skipped**. Separate
temporary-data/mocked reproductions expose findings 1–3 despite these passing
suites. The new config loads and its read-only plan succeeds.

Harness verification passed: `git diff --check`, all 68 local Markdown targets,
synchronized Claude/Cursor instruction bodies, and copyright headers on new
Markdown files. SHA256 comparison confirms all **509** pre-existing changed
files are unchanged by this task; the staged diff remains empty. An independent
review found no material issues with the harness adaptation.
No Unreal, full scientific dataset audit, GPU experiment, or live visual
validation was run.

## Next action

Fix the four source findings with focused regressions and an explicit legacy
compatibility choice. Before any resumed capture, recheck processes, data,
storage budgets, saved identities, and the intended quality/assessment mode.
Keep the incomplete data and ignored scene map separate from claims of accepted
dataset quality or a reproducible shared world.
