# Shopping Mall Cook And Smoke Validation

Run directory: `.control-tower/runs/20260717T211243Z-shopping-mall-cook-smoke`

Licensed-content note: outputs may contain or display the local Fab `Shopping_Mall_Scene` payload. Treat this run as local-only evidence, not clean/shareable public package evidence.

## Tmux Runs

- Preflight: `spear_mall_validate_20260717T211243Z:preflight`
  - Attach while running: `tmux attach -t spear_mall_validate_20260717T211243Z`
  - Final wrapper status: `.control-tower/runs/20260717T211243Z-shopping-mall-cook-smoke/status/preflight.exit` (`exit_status=0`)
- Cook attempt 1: `spear_mall_cook_20260717T211243Z:cook`
  - Attach while running: `tmux attach -t spear_mall_cook_20260717T211243Z`
  - Failed before UAT with bare-python `ModuleNotFoundError: No module named 'spear'`; preserved in `logs/cook_uat.first_attempt_no_conda.log`.
- Cook attempt 2: `spear_mall_cook2_20260717T211243Z:cook`
  - Attach while running: `tmux attach -t spear_mall_cook2_20260717T211243Z`
  - UAT succeeded with `ExitCode=0`; post-verify script then exited early on a no-match grep while checking old map absence.
- Post-cook verify-only: `spear_mall_verify_20260717T211243Z:verify`
  - Attach while running: `tmux attach -t spear_mall_verify_20260717T211243Z`
  - Final wrapper status: `.control-tower/runs/20260717T211243Z-shopping-mall-cook-smoke/status/post_cook_verify_wrapper.exit` (`exit_status=0`)
- Live smoke: `spear_mall_live_20260717T211243Z:live`
  - Attach while running: `tmux attach -t spear_mall_live_20260717T211243Z`
  - Final wrapper status: `.control-tower/runs/20260717T211243Z-shopping-mall-cook-smoke/status/live_smoke_wrapper.exit` (`exit_status=40`)

## Commands

- Preflight script: `.control-tower/runs/20260717T211243Z-shopping-mall-cook-smoke/run_preflight.sh`
- Cook command emitted by dry-run:
  - `python tools/run_uat.py --unreal-engine-dir /home/yashturkar/Linux_Unreal_Engine_5.5.4 --clean-archive-dir --cook-maps /Game/Shopping_Mall_Scene/Maps/SHOPPING_MALL -clean -cook -stage -package -archive -pak -skipbuild`
- Actual successful cook runner environment:
  - `source /home/yashturkar/miniconda3/etc/profile.d/conda.sh && conda activate spear-env && python tools/run_uat.py --unreal-engine-dir /home/yashturkar/Linux_Unreal_Engine_5.5.4 --clean-archive-dir --cook-maps /Game/Shopping_Mall_Scene/Maps/SHOPPING_MALL -clean -cook -stage -package -archive -pak -skipbuild`
- Live smoke command:
  - `python tools/spear-run live shopping_mall_scene --default`

## Preflight

- Content root exists: `cpp/unreal_projects/SpearSim/Content/Shopping_Mall_Scene`.
- Tracked payload files under content root: `0`.
- Non-ignored untracked payload files under content root: `0`.
- Ignore provenance: `.gitignore:24:cpp/unreal_projects/SpearSim/Content/Shopping_Mall_Scene/`.
- Live dry-run resolves to `examples/flashlight/run.py --map-path /Game/Shopping_Mall_Scene/Maps/SHOPPING_MALL --movement-speed 600 --enable-auto-exposure --disable-flashlight`.
- Cook dry-run resolves to the UAT command above.
- Pre-cook staged pak captured:
  - `cpp/unreal_projects/SpearSim/Saved/StagedBuilds/Linux/SpearSim/Content/Paks/SpearSim-Linux.pak`
  - size `3699594708`
  - sha256 `5c44c2fda2df011a3609a1cd9dd8e2038ed7d5440c92d31f61a5f116a2b5480b`

## Cook And Pak Evidence

- UAT status: `uat_exit_status=0`, `BUILD SUCCESSFUL`, `AutomationTool exiting with ExitCode=0`.
- Staged pak:
  - `cpp/unreal_projects/SpearSim/Saved/StagedBuilds/Linux/SpearSim/Content/Paks/SpearSim-Linux.pak`
  - size `4742170278`
  - sha256 `32830db4390d33e80565d3b787f2b6d6709d70f30b843a9fe9d684ee9d233b1a`
- Archived pak:
  - `cpp/unreal_projects/SpearSim/Standalone-Development/Linux/SpearSim/Content/Paks/SpearSim-Linux.pak`
  - size `4742170278`
  - sha256 `32830db4390d33e80565d3b787f2b6d6709d70f30b843a9fe9d684ee9d233b1a`
- Pak inventory evidence:
  - Full inventory: `manifests/SpearSim-Linux.pak.inventory.txt`
  - Relevant entries: `manifests/pak_inventory_relevant_entries.txt`
  - SHOPPING_MALL map entries: `manifests/pak_inventory_shopping_mall_map_entries.txt`
  - Shopping mall inventory entries: `3733`
  - Old `CollegeCafeteria`/`JapaneseOffice` filtered entries: `0`
- Direct SHOPPING_MALL map/built-data entries present:
  - `SpearSim/Content/Shopping_Mall_Scene/Maps/SHOPPING_MALL.uexp`
  - `SpearSim/Content/Shopping_Mall_Scene/Maps/SHOPPING_MALL.umap`
  - `SpearSim/Content/Shopping_Mall_Scene/Maps/SHOPPING_MALL_BuiltData.uasset`
  - `SpearSim/Content/Shopping_Mall_Scene/Maps/SHOPPING_MALL_BuiltData.ubulk`
  - `SpearSim/Content/Shopping_Mall_Scene/Maps/SHOPPING_MALL_BuiltData.uexp`

## Live Smoke Result

- Status: blocked.
- Live smoke launched the required `tools/spear-run live shopping_mall_scene --default` path, but did not reach readiness.
- Failure evidence from `logs/live_smoke.log`:
  - `engine_globals_service.call_sync_on_worker_thread.get_current_process_id returned 1022526 but the PID of the process we just launched is 1260562`
  - The runner raised `AssertionError` during `spear.Instance(...)` initialization.
- Blocking process evidence:
  - `manifests/blocking_existing_spearsim_process.txt`
  - PID `1022526`, started `Fri Jul 17 12:28:56 2026`
  - Command: `/home/yashturkar/Linux_Unreal_Engine_5.5.4/Engine/Binaries/Linux/UnrealEditor /home/yashturkar/Workspace/spear/cpp/unreal_projects/SpearSim/SpearSim.uproject`
- The launched smoke process was cleaned up by SPEAR; the pre-existing editor process was not terminated because it did not belong to this run.
- No map-not-found/load-failure line for `SHOPPING_MALL` was observed before the process-conflict abort.
- X11 root screenshot capture was attempted and saved as `visuals/live_smoke_root.xwd`, but it is not meaningful scene evidence because the smoke test aborted before readiness.

## Source-Control Guard

- Post-run tracked payload files under `Content/Shopping_Mall_Scene`: `0`.
- Post-run non-ignored untracked payload files under `Content/Shopping_Mall_Scene`: `0`.
- No source-control action was taken.

## Follow-Up

- Close or route cleanup for the pre-existing UnrealEditor/SpearSim process PID `1022526`, then rerun the live smoke step only.
- Do not treat the generated local paks or X11 capture as public/shareable package evidence because the package includes local licensed Fab content.
