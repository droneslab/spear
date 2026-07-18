# Current Status

## Operating Baseline

- Control Tower bootstrap is initialized.
- Graph-backed memory is enabled through `.control-tower/state/decision-graph/`.
- Project purpose: spear is for building and setting up a simulator for active illumination research.
- Tower should operate lean by default: quick discussion, Builder implements, user runs the simulator to check.
- Experimenter is the default route for long-running local process execution and monitoring; use `tower-run create-packet experimenter ...` and `tower-run delegate experimenter --packet <path>`.
- Inspector is not a default route; use only for requested review/QA or high-risk changes.
- Scout is reserved for research during deep technical discussions.
- Commit policy recorded 2026-06-25: do not create commits, check-ins, or route Git-master to commit unless the user explicitly asks for a commit/check-in. Git-master can still inspect repository status, review diffs, and report Git risks when requested; creating a commit requires explicit user authorization.

## Post-Purge Source State

- Scout result `scout-audit-since-last-tower-20260717-result` is the current operational source for post-Tower state.
- Since Tower session `019f3d8f-2a2c-77f2-8dcc-a470aa31594e`, `main` was rewritten and `origin/main` was force-updated to `a1606fa8` (`Purge licensed environments from public state`) to purge licensed `CollegeCafeteria`/`JapaneseOffice` public content dirs, stop tracking `.umap` files, and remove public launcher/docs aliases for those environments.
- Scout confirmed local `main` and local `origin/main` both resolve to `a1606fa8`; its direct over-network remote recheck failed due DNS/network resolution, so the remote state was not freshly reverified over the network during the audit.
- Current tracked state contains no tracked `.umap` files and no tracked `cpp/unreal_projects/SpearSim/Content/CollegeCafeteria/**` or `cpp/unreal_projects/SpearSim/Content/JapaneseOffice/**` dirs.
- Public aliases for `college_cafeteria`, `japanese_office`, and `japanese_office_dark` are removed from `docs/environment_ledger.json` and `tools/spear-run env list`.

## Public Environment Ledger

- `docs/environment_ledger.json` lists 7 public non-licensed environments plus 3 local licensed Fab aliases:
- `apartment_0000`
- `infinigen_indoors_0000`
- `cafeteria_500sqft_v2`
- `cafeteria_500sqft_v2_flashlight_validation_dark`
- `infinigen_1dcacf23`
- `infinigen_189cc130`
- `infinigen_189cc130_realistic`
- `shopping_mall_scene` is local-only licensed Fab content, not a public/shareable environment.
- `public_parking` is local-only licensed Fab content under ignored `Content/Fab/Public_Parking_3D_Model`, not a public/shareable environment.
- `industrial_studio` is local-only licensed Fab content under ignored `Content/Fab/Modern_Industrial_Studio_Interior_3D_Model`, not a public/shareable environment.
- `docs/world_ledger.md` now uses concise `--default` / `--beacon` commands, includes the 2026-07-18 active local Fab package snapshot, and omits `CollegeCafeteria` / `JapaneseOffice` public rows.

## Local Fab Shopping Mall

- Actual local content path: `cpp/unreal_projects/SpearSim/Content/Shopping_Mall_Scene`.
- Launcher alias: `shopping_mall_scene` -> `/Game/Shopping_Mall_Scene/Maps/SHOPPING_MALL`; launcher dry-run uses `--map-path`.
- The asset payload is ignored/untracked and must not be staged, committed, published, renamed, moved, or deleted by broad cleanup.
- Cook/package succeeded on 2026-07-17 for `/Game/Shopping_Mall_Scene/Maps/SHOPPING_MALL`. Staged and archived paks both have sha256 `32830db4390d33e80565d3b787f2b6d6709d70f30b843a9fe9d684ee9d233b1a`, size `4742170278` bytes.
- Pak inventory includes `SHOPPING_MALL.umap`, `SHOPPING_MALL.uexp`, and `SHOPPING_MALL_BuiltData` `uasset`/`ubulk`/`uexp` entries.
- Runtime smoke is blocked, not passed: existing UnrealEditor/SpearSim PID `1022526` answered RPC during live startup. Rerun live smoke after closing that process.
- The later 2026-07-18 active full-ledger local package includes `shopping_mall_scene`; all generated paks, inventories, and screenshots from local Fab runs remain local-only licensed Fab evidence and must not be treated as clean public package evidence.

## Local Fab Public Parking And Industrial Studio

- Local content paths: `cpp/unreal_projects/SpearSim/Content/Fab/Public_Parking_3D_Model` and `cpp/unreal_projects/SpearSim/Content/Fab/Modern_Industrial_Studio_Interior_3D_Model`.
- Launcher aliases use map-path semantics:
- `public_parking` -> `/Game/Fab/Public_Parking_3D_Model/Maps/Public_Parking_3D_Model`
- `industrial_studio` -> `/Game/Fab/Modern_Industrial_Studio_Interior_3D_Model/Maps/Modern_Industrial_Studio_Interior_3D_Model`
- Local maps were created and editor load-validated on 2026-07-18. Their licensed payload dirs are ignored/untracked and must not be staged, committed, published, renamed, moved, or deleted by broad cleanup.
- Launcher-style live readiness passed for both aliases, but visual quality, navigation, collision, and image-capture validation remain pending.
- `public_parking` still has an unresolved collision caveat: Experimenter reported `simple_collision_count=0` for `parking_new` despite component collision being enabled.

## Launcher State

- `tools/spear-run` supports `spear live ENV --default` for normal no-flashlight launch and `spear live ENV --beacon` for realistic flashlight launch.
- `--setting` remains deprecated compatibility. Prefer `--default` and `--beacon` in current guidance.
- Scout dry-run validation passed for `cafeteria_500sqft_v2 --default` and `cafeteria_500sqft_v2 --beacon`.

## Package State

- `docs/environment_ledger.json` active package is now `full_ledger_local_fab_public_parking_industrial_studio_linux_2026-07-18`.
- Archive and staged Linux paks match sha256 `19bfd7e93c83032890888ec7fbfa9cd51a72cb1114feee78bf4f12f885c2e89b`, size `4740691081` bytes, `entry_count` `17471`, and target count `10`.
- The active package includes all 10 scoped ledger aliases, including local licensed Fab `shopping_mall_scene`, `public_parking`, and `industrial_studio`.
- Inspector approved the package_artifact normalization cleanup: every active-package environment with nested `package_artifact` now matches `active_package` for package_version, sha256, size_bytes, and entry_count.
- Do not share `Standalone-Development/Linux` or staged/archive paks as clean public evidence until a public non-licensed recook is restored after the local Fab work.

## External World Store

- Transcript `019f6dfd` records external world storage at `~/Dataspace/infinigen-worlds/infinigen-worlds -> /mnt/share/local/eph/infinigen-worlds`, with 5038 files, resolving local world symlinks, shareable `Content/SPEAR/Scenes`, and private licensed dirs stored outside tracked Git.
- Scout did not independently inspect the external path. Treat the world-store layout as transcript-confirmed until Tower/Experimenter directly revalidates it.

## Validation Snapshot

- Inspector validations passed after the 2026-07-18 package_artifact normalization: `docs/environment_ledger.json` JSON parse, focused active-package consistency check, `python -m unittest tests.test_spear_launcher` with 22 tests, and live dry-runs for `public_parking` and `industrial_studio`.
- Earlier Scout validations passed: `docs/environment_ledger.json` JSON parse, whitespace/diff check, `tests.test_spear_launcher` 17 tests, `tools/spear-run env list`, and dry-runs for `cafeteria_500sqft_v2 --default` and `--beacon`.
- Transcript `019f6dfd` records full unittest discovery passing 110 tests after the purge, but Scout did not rerun full discovery.

## Current Next Best Action

- Separate source cleanliness from package shareability in all Tower responses.
- Source state is purged at `a1606fa8` for the current tracked tree, with 7 public non-licensed ledger environments and no tracked `.umap` or licensed content dirs.
- For shopping mall, close or route cleanup for existing PID `1022526`, then rerun the live smoke step without changing the ignored licensed payload.
- For public_parking and industrial_studio, run visual/image-capture validation before treating either alias as visually validated; verify or author public_parking collision if walking, physics, or navmesh behavior matters.
- Before sharing a cooked package as clean public evidence, restore/recook and verify the public non-licensed ledger maps after the local Fab paks are no longer the active package.
- Before declaring public cleanup strict-complete, decide whether remaining Control Tower run artifacts and old helper-script history containing case-insensitive college/japanese-office references are acceptable operational history or require a second targeted purge.
