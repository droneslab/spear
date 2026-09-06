# Poly Haven Infinigen 189cc130 Lookdev

September 6 check-in note: the package hashes and runtime results below are
historical July evidence, not proof of current package coverage. Source scripts,
manifest and 34 imported material/texture assets are being preserved separately
from the capture workflow. No new apply, cook or visual acceptance is implied.
Cache/report destinations now reject NAS paths, including symlink aliases.

This material lookdev variant copies the protected realistic map from:

`/Game/SPEAR/Scenes/infinigen_189cc130/Maps/infinigen_189cc130_realistic`

to:

`/Game/SPEAR/Scenes/infinigen_189cc130/Maps/infinigen_189cc130_polyhaven_v1`

Builder, Experimenter, and Inspector completed the Poly Haven material lookdev
pipeline for the target map on 2026-07-22. The source map guardrail held:
`/Game/SPEAR/Scenes/infinigen_189cc130/Maps/infinigen_189cc130_realistic` was
not saved or modified. The script still refuses other source/target paths by
default so the existing realistic map is not overwritten or saved in place.

Poly Haven raw texture files are cached outside the repository at:

`/mnt/share/local/eph/materials/polyhaven`

Imported Unreal assets are kept under:

`/Game/SPEAR/MaterialLibrary/PolyHaven`

As of 2026-07-24, the JSON environment ledger exposes launcher alias
`infinigen_189cc130_polyhaven_v1` for this target map and includes it in the
active local Linux package for user runtime retry. The launcher falls back to
`--map-path` because the current flashlight scripts do not expose this map
through a short `--map` alias:

```console
spear live infinigen_189cc130_polyhaven_v1 --default
```

Package coverage run:

`.control-tower/runs/polyhaven_alias_linux_package_20260724T190857Z`

Inspector approved package coverage for runtime retry only. Archive and staged
Linux paks match sha256
`d2f4e7be41e530734ff21a47c21f122f917c1828f6dcfb94b823aec21662625b`, size
`4765472371` bytes, and `17562` entries. The post-verification summary reports
.umap and .uexp entries for all 10 prior active-package aliases plus
`infinigen_189cc130_polyhaven_v1`, and a launcher dry-run resolves the alias to
`/Game/SPEAR/Scenes/infinigen_189cc130/Maps/infinigen_189cc130_polyhaven_v1`.

Completed validation run:

`.control-tower/runs/polyhaven_infinigen_189cc130_reapply_20260722T193647Z`

Material validation evidence from that run:

- Dry-run, apply, assignment summary, and target material probe all exited `0`.
- Apply report recorded 26 imported/downloaded texture entries and 7 material instances.
- Persisted target-map probe loaded `/Game/SPEAR/Scenes/infinigen_189cc130/Maps/infinigen_189cc130_polyhaven_v1` and found 143 Poly Haven material slots.
- Persisted slot counts: walls=72, wood_furniture=52, ceilings=7, fabric=6, dark_electronics_metal_glass=3, lamp_shade=2, floors=1.
- The earlier `lamp_shade` overmatch was fixed and validated: only two DeskLamp/Lampshade slots remain assigned.
- Source protection evidence: apply report had `save_results.source_map=false` and `map_state.source_was_saved=false`; source `.umap` size and mtime were unchanged before/after.

Screenshot visual validation is blocked, not passed. The full offscreen editor
loaded the target map and ran callbacks, then issued `QUIT_EDITOR` before the
deferred `HighResShot` phase produced a screenshot or `visual_smoke_report.json`.
Do not claim live runtime screenshot QA or visual QA for this variant until that
separate validation is completed.

Reference dry-run command:

```bash
python tools/run_editor_script.py \
  --unreal-engine-dir /home/yashturkar/Linux_Unreal_Engine_5.5.4 \
  --script editor/lookdev/apply_infinigen_189cc130_polyhaven_v1.py \
  --dry-run \
  --raw-cache-root /mnt/share/local/eph/materials/polyhaven \
  --report .control-tower/runs/polyhaven_infinigen_189cc130_reapply_20260722T193647Z/reports/polyhaven_lookdev_dry_run.json
```

Reference apply command from a fresh duplicate of the realistic map:

```bash
python tools/run_editor_script.py \
  --unreal-engine-dir /home/yashturkar/Linux_Unreal_Engine_5.5.4 \
  --script editor/lookdev/apply_infinigen_189cc130_polyhaven_v1.py \
  --replace-target \
  --raw-cache-root /mnt/share/local/eph/materials/polyhaven \
  --report .control-tower/runs/polyhaven_infinigen_189cc130_reapply_20260722T193647Z/reports/polyhaven_lookdev_report.json
```
