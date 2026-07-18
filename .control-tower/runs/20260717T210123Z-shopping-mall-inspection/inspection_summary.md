# Shopping Mall Scene Inspection

Run: 20260717T210123Z-shopping-mall-inspection
Session: spear_mall_inspect_20260717T210123Z
Window: inspect
Attach command while running: tmux attach -t spear_mall_inspect_20260717T210123Z

## Commands

- mkdir -p .control-tower/runs/20260717T210123Z-shopping-mall-inspection
- tmux new-session -d -s spear_mall_inspect_20260717T210123Z -n inspect '/home/yashturkar/Workspace/spear/.control-tower/runs/20260717T210123Z-shopping-mall-inspection/run_inspection.sh'
- git ls-files -- cpp/unreal_projects/SpearSim/Content/Shopping_Mall_Scene
- git status --short --untracked-files=all --ignored -- cpp/unreal_projects/SpearSim/Content/Shopping_Mall_Scene
- git check-ignore -v cpp/unreal_projects/SpearSim/Content/Shopping_Mall_Scene/Maps/SHOPPING_MALL.umap cpp/unreal_projects/SpearSim/Content/Shopping_Mall_Scene/Maps/Example_Map.umap

## Findings

- Requested lowercase path was not present; local content is at cpp/unreal_projects/SpearSim/Content/Shopping_Mall_Scene.
- The content directory is a real directory, not a symlink, with realpath /home/yashturkar/Workspace/spear/cpp/unreal_projects/SpearSim/Content/Shopping_Mall_Scene.
- Top-level layout: Blueprints, Blueprints/Animation, Maps, Materials, Materials/MF, Materials/MI, Media, Meshes, Meshes/Letters, Meshes/Numbers, Meshes/Symbol, Textures.
- Total local payload: 1427 files, 5.9G. Extension counts: 1424 .uasset, 2 .umap, 1 .mp4.
- Candidate Unreal map paths:
  - /Game/Shopping_Mall_Scene/Maps/SHOPPING_MALL
  - /Game/Shopping_Mall_Scene/Maps/Example_Map
- SHOPPING_MALL.umap is the likely primary map: 14,803,841 bytes, with SHOPPING_MALL_BuiltData.uasset at 881,218,360 bytes.
- Example_Map.umap is much smaller at 639,736 bytes and appears to be a sample/demo map.
- Git tracking count under the content root is 0.
- Git status with full untracked and ignored detail reports 1425 untracked files and 2 ignored files.
- The two .umap files are ignored only by the repo-wide .gitignore rule '*.umap' at line 91.
- The .uasset and .mp4 files are not ignored by the current .gitignore, so a broad git add could stage licensed Fab content unless a directory ignore is added first.

## Integration Recommendation

- Builder should first add a product-source ignore rule for cpp/unreal_projects/SpearSim/Content/Shopping_Mall_Scene/ or a broader local-Fab-content policy before any launcher or ledger changes are staged.
- After the ignore guard, Builder can add a docs/environment_ledger.json entry with alias shopping_mall_scene, unreal_map_path /Game/Shopping_Mall_Scene/Maps/SHOPPING_MALL, local_umap_path cpp/unreal_projects/SpearSim/Content/Shopping_Mall_Scene/Maps/SHOPPING_MALL.umap, category fab-local, and map_argument_preference --map-path.
- A launcher alias can be added safely as code/ledger only, but it should use --map-path fallback unless Builder also intentionally extends examples/flashlight MAPS and tools/spear-run supported alias sets.
- Experimenter should then run a cook/package validation for the selected map and a live startup/visual smoke test from a named tmux session, preserving package logs and pak inventory evidence under a new .control-tower/runs directory.
- Scribe should update docs/world ledger or memory after cook/runtime validation, not before, to avoid documenting an unvalidated licensed local asset as runnable.
