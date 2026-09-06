# World Ledger

Last updated: 2026-09-05

Canonical command/alias data lives in
[`docs/environment_ledger.json`](environment_ledger.json). This markdown ledger
is retained as a human-readable companion for SPEAR worlds and generated/local
scene sources on this workstation. Launchers and automation should use the JSON
ledger for environment aliases, runnable map paths, cook evidence, package
versions, and validation caveats.

Recommended local alias:

```console
alias spear=/home/yashturkar/Workspace/spear/tools/spear-run
```

Concise examples:

```console
spear env list
spear live cafeteria_500sqft_v2 --default
spear live cafeteria_500sqft_v2 --beacon
spear live infinigen_indoors_0000 --beacon
spear live infinigen_1dcacf23 --beacon
spear live infinigen_189cc130 --default
spear live infinigen_189cc130_realistic --default
spear live infinigen_189cc130_polyhaven_v1 --default
spear live shopping_mall_scene --dry-run
spear live public_parking --dry-run
spear live industrial_studio --dry-run
spear live detective_office --default
spear live home_interior --default
spear live cyberpunk_market --default
spear record shopping_mall_scene --default --dry-run
spear repeat examples/flashlight/teleop_camera_path.json --beacon --dry-run
spear orbit render cafeteria_500sqft_v2_flashlight_validation_dark
```

## Active Package Snapshot

The active package in the JSON ledger is
`infinigen_helper_repair_20260808T041354Z`, produced after the authorized
Infinigen helper repair and verified at `2026-08-08T04:28:10Z`. It reports 20,916 pak entries for 13 requested target maps (not an exact total map count). Archive and staged Linux paks match with SHA-256
`35e3ece909396b4c6233e17757521bacc4f3ef80fb44ae3e3dc2cd28a49caad0` and size
`8327644106` bytes. Both contain the explicitly requested Sewerage and Museum
map payloads; package evidence remains local-only because it includes licensed
content.

The cook blocker was the 31 malformed Infinigen helper assets, not a Sewer or
Museum dependency. The authorized repair removed 52 empty helper actors from
four maps and deleted those 31 malformed assets after backup; final recovery
proof recorded guard `28/28`, isolated restore `35/35`, unchanged protected
state, and final Inspector approval. Five canonical Infinigen maps still load.

This package includes local licensed Fab content (`shopping_mall_scene`,
`public_parking`, `industrial_studio`, `sewer`, and `museum`). Treat generated paks, staged builds,
inventories, and local Fab payload evidence as local-only licensed evidence, not
clean public-shareable package evidence. Before representing package coverage as
public/shareable, recook and verify a package that excludes local licensed Fab
payloads.

## Sewer mono RAW production milestone (2026-09-05)

The independently approved authoritative production dataset is
`/mnt/share/local/eph/infinigen-worlds/_spear_ue_builds/sewer-595-final-20260905T010121Z/output_retry`.
It contains exactly 595 mono 1920x1280 RGGB16LE frames and 595 matching
sidecars at nominal 10 Hz. Strict validation and Inspector review passed for
RAW runtime integrity; this is timestamp cadence, not measured wall-clock
throughput. Metadata SHA-256 is
`5a098207de9866815cbb48a6ab513b411934bdc9b48fdeb847217b4f6f0fe5aa` and the
immutable trajectory/path SHA-256 is
`73cfd332bf1cc89d3401e9477b5ea6ff03ad2e6331428416a2dfdf589b895521`.

The accepted runtime contract includes fixed exposure, HFOV 63 degrees,
square-pixel aspect 1.5, `k=1` with reference/runtime intensity 1500,
inner/outer readbacks 26/30 degrees, and synchronized transaction evidence
for every frame. The complete 1,192-entry hash manifest is retained with the
run under `.control-tower/runs/sewer-595-final-20260905T010121Z/`.
Stereo is not implemented: the next phase must use the existing
`camera_rigs[]` extension seam and separately validate per-eye synchronized
transaction evidence. The capture logged 1,712 Nanite/translucent
`M_CrackDecalMaster` warnings, which remain a visual-fidelity limitation and
do not invalidate RAW integrity. Report: http://100.90.92.76:8766/. The
113through root has no standalone still, so the report uses manifest/MCAP
comparison rather than a direct still-image match.

`infinigen_189cc130_polyhaven_v1` is a public non-licensed ledger alias and is
included in the active package for user runtime retry. Its accepted evidence is
package coverage and launcher command construction only: visual/runtime
screenshot QA, navigation, collision, and image-capture validation remain
pending. See
[`polyhaven_infinigen_189cc130_lookdev.md`](polyhaven_infinigen_189cc130_lookdev.md)
for detailed lookdev evidence.

`public_parking` and `industrial_studio` passed launcher-style live readiness
only. Visual quality, navigation, collision, and image-capture validation remain
pending; `public_parking` also retains a simple-collision caveat.

`detective_office`, `home_interior`, and `cyberpunk_market` are local
vendor-licensed aliases whose
direct maps passed read-only Unreal editor-load validation on 2026-08-08. Their
launcher status remains editor-load-only: cook/package, packaged startup, runtime
startup, user visual, and simulation validation have not been performed. Use the
direct `--map-path` launcher resolution recorded in the JSON ledger. Home Interior
and Cyberpunk Market have no PlayerStart, so runtime fallback spawning remains an
explicit open risk. Cyberpunk Market contains extensive lighting (306 light
actors plus fog and post-processing), but its navigation, collision, and spawn
behavior remain unvalidated.

`sewer` and `museum` are packaged-startup-ready and were visually inspected by
the user on 2026-08-08; the user confirmed both environments look good. This is
bounded user visual QA, not formal image-metric validation. Movement, collision,
and navigation validation remain pending. Sewer's 746 repeated nonfatal
Nanite/translucent-material warnings remain technical debt and a visual-fidelity
risk despite the user's visual approval.

`shopping_mall_scene` has local-only runtime evidence beyond package coverage:
teach-repeat plumbing passed on 2026-07-18, and a later 300-frame
`repeat --beacon` validation accepted that frame `0271` was not globally
over-bright after preserving realistic replay render history. The accepted
replay also verified startup-warmup metadata, post-process volume inheritance,
and JSON-safe runtime lighting readbacks. This is still licensed local evidence
and not a full sequence-wide perceptual validation.

## Runnable Ledger

This ledger tracks practical use for active illumination data collection, not
just whether a map asset exists.

| Alias | Runtime map path | Local SPEAR path | Source / provenance | Date | Status | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| `apartment_0000` | `/Game/SPEAR/Scenes/apartment_0000/Maps/apartment_0000` | `cpp/unreal_projects/SpearSim/Content/SPEAR/Scenes/apartment_0000/Maps/apartment_0000.umap` | Bundled SPEAR scene with materials/textures under `Content/SPEAR/Scenes/apartment_0000` | pre-existing | usable | Textured upstream SPEAR apartment scene; included in the active local package. |
| `infinigen_indoors_0000` | `/Game/SPEAR/Scenes/infinigen_indoors_0000/Maps/infinigen_indoors_0000` | `cpp/unreal_projects/SpearSim/Content/SPEAR/Scenes/infinigen_indoors_0000/Maps/infinigen_indoors_0000.umap` | `/home/yashturkar/Workspace/infinigen/outputs/indoors_gpu/coarse`; FBX at `/home/yashturkar/Workspace/infinigen/outputs/spear_export/export_scene.blend/export_scene.fbx` | validated 2026-06-25 | runnable | First validated Infinigen indoor import; launcher uses `--map-path`; included in the active local package. |
| `cafeteria_500sqft_v2` | `/Game/SPEAR/Scenes/cafeteria_500sqft_v2/Maps/cafeteria_500sqft_v2` | `cpp/unreal_projects/SpearSim/Content/SPEAR/Scenes/cafeteria_500sqft_v2/Maps/cafeteria_500sqft_v2.umap` | Infinigen cafeteria v2 from `/home/yashturkar/Workspace/infinigen/outputs/cafeteria_500sqft_v2`; import/cook evidence in `.control-tower/runs/cook_cafeteria_vulkan_sm6_hwrt_20260708T180416Z` and later ledger cooks | generated/imported/cooked 2026-07-01; VULKAN_SM6 package verified 2026-07-08 | preferred-needs-live-validation | Preferred cafeteria replacement; omit `--disable-scene-lights` to see authored fixtures; included in the active local package. |
| `cafeteria_500sqft_v2_flashlight_validation_dark` | `/Game/SPEAR/Scenes/cafeteria_500sqft_v2/Maps/cafeteria_500sqft_v2_flashlight_validation_dark` | `cpp/unreal_projects/SpearSim/Content/SPEAR/Scenes/cafeteria_500sqft_v2/Maps/cafeteria_500sqft_v2_flashlight_validation_dark.umap` | Dark validation variant created from `cafeteria_500sqft_v2` for flashlight-only orbit checks | created/cooked/validated 2026-07-01; VULKAN_SM6 package verified 2026-07-08 | preferred-orbit-validation | Default orbit validation map for flashlight-only checks; launcher uses `--map-path`; included in the active local package. |
| `infinigen_1dcacf23` | `/Game/SPEAR/Scenes/infinigen_1dcacf23/Maps/infinigen_1dcacf23` | `cpp/unreal_projects/SpearSim/Content/SPEAR/Scenes/infinigen_1dcacf23/Maps/infinigen_1dcacf23.umap` | `/home/yashturkar/Workspace/infinigen/outputs/1dcacf23/fine/scene.blend`; import, cleanup, and recook logs under `.control-tower/runs/infinigen_1dcacf23_*` | imported/cooked 2026-07-12 UTC; spawn/light fix recooked 2026-07-13 UTC | needs-runtime-visual-validation | Cleaned single-room Infinigen scene with corrected PlayerStart and disabled generated ceiling RectLights; launch with `spear live infinigen_1dcacf23 --beacon`; included in the active local package. |
| `infinigen_189cc130` | `/Game/SPEAR/Scenes/infinigen_189cc130/Maps/infinigen_189cc130` | `cpp/unreal_projects/SpearSim/Content/SPEAR/Scenes/infinigen_189cc130/Maps/infinigen_189cc130.umap` | `/home/yashturkar/Workspace/infinigen/outputs/189cc130/fine/scene.blend1`; import logs under `.control-tower/runs/infinigen_189cc130_import_20260713T235505Z`; table-lamp-only logs under `.control-tower/runs/infinigen_189cc130_table_lamp_only_20260714T002136Z` | exported/imported 2026-07-13; user-edited table-lamp-only version cooked 2026-07-13 | needs-runtime-visual-validation | Preserves the user-edited single room with table-lamp lighting and disabled setup sun/skylight; launch with `spear live infinigen_189cc130 --default`; included in the active local package. |
| `infinigen_189cc130_polyhaven_v1` | `/Game/SPEAR/Scenes/infinigen_189cc130/Maps/infinigen_189cc130_polyhaven_v1` | `cpp/unreal_projects/SpearSim/Content/SPEAR/Scenes/infinigen_189cc130/Maps/infinigen_189cc130_polyhaven_v1.umap` | Duplicated from protected `/Game/SPEAR/Scenes/infinigen_189cc130/Maps/infinigen_189cc130_realistic` by `editor/lookdev/apply_infinigen_189cc130_polyhaven_v1.py`; Poly Haven materials imported under `/Game/SPEAR/MaterialLibrary/PolyHaven` | material/editor-slot validated 2026-07-22; package coverage approved 2026-07-24 | needs-runtime-visual-validation | Material lookdev variant with 143 persisted Poly Haven slots. Launcher resolves by `--map-path`; package coverage passed for user runtime retry with `spear live infinigen_189cc130_polyhaven_v1 --default`. It is not runtime-validated or screenshot visually validated. |
| `shopping_mall_scene` | `/Game/Shopping_Mall_Scene/Maps/SHOPPING_MALL` | `cpp/unreal_projects/SpearSim/Content/Shopping_Mall_Scene/Maps/SHOPPING_MALL.umap` | Local licensed Fab shopping mall content under ignored `Content/Shopping_Mall_Scene` | local payload inspected/cooked 2026-07-17; teach-repeat and beacon replay validated 2026-07-18 | local-only-licensed-fab | Ignored/untracked licensed payload. Teach-repeat smoke produced path/replay artifacts, and the accepted 300-frame `repeat --beacon` run produced RGB frames/video with startup-warmup metadata, post-process volume inheritance, JSON-safe runtime readbacks, and frame `0271` not globally over-bright after the render-history fix; localized emissive saturation and sequence-wide perceptual validation remain caveats. Included in the active local package as local-only evidence. |
| `public_parking` | `/Game/Fab/Public_Parking_3D_Model/Maps/Public_Parking_3D_Model` | `cpp/unreal_projects/SpearSim/Content/Fab/Public_Parking_3D_Model/Maps/Public_Parking_3D_Model.umap` | Local licensed Fab Public Parking 3D Model content under ignored `Content/Fab/Public_Parking_3D_Model` | local map created and load-validated 2026-07-18 | needs-runtime-visual-validation | Launcher dry-run resolves through `--map-path`; launcher-style readiness passed. Visual quality, navigation, collision, and image capture remain pending; `simple_collision_count=0` remains unresolved. |
| `industrial_studio` | `/Game/Fab/Modern_Industrial_Studio_Interior_3D_Model/Maps/Modern_Industrial_Studio_Interior_3D_Model` | `cpp/unreal_projects/SpearSim/Content/Fab/Modern_Industrial_Studio_Interior_3D_Model/Maps/Modern_Industrial_Studio_Interior_3D_Model.umap` | Local licensed Fab Modern Industrial Studio Interior content under ignored `Content/Fab/Modern_Industrial_Studio_Interior_3D_Model` | local map created and load-validated 2026-07-18 | needs-runtime-visual-validation | Launcher dry-run resolves through `--map-path`; launcher-style readiness passed. Visual quality, navigation, collision, and image capture remain pending. |
| `detective_office` | `/Game/Detective_Office/Maps/NewMap` | `cpp/unreal_projects/SpearSim/Content/Detective_Office/Maps/NewMap.umap` | Local vendor-licensed Detective Office payload under ignored `Content/Detective_Office` | editor-load validated 2026-08-08 | editor-load-validated-needs-runtime-validation | Read-only Unreal commandlet load passed with 1,172 actors and one `NetworkPlayerStart`. No map-specific GameMode override; runtime, cook/package, visual, collision, navigation, and simulation validation remain pending. |
| `home_interior` | `/Game/Home_Interior/Maps/Home_Interior` | `cpp/unreal_projects/SpearSim/Content/Home_Interior/Maps/Home_Interior.umap` | Local vendor-licensed Home Interior payload under ignored `Content/Home_Interior` | editor-load validated 2026-08-08 | editor-load-validated-needs-runtime-validation | Read-only Unreal commandlet load passed with 280 actors and zero PlayerStarts. No map-specific GameMode override; runtime fallback spawning, cook/package, visual, collision, navigation, and simulation validation remain pending. `Home_Interior.tmp0` was left untouched. |
| `cyberpunk_market` | `/Game/CyberMarket/Maps/CiberUndergroundMarket` | `cpp/unreal_projects/SpearSim/Content/CyberMarket/Maps/CiberUndergroundMarket.umap` | Local vendor-licensed CyberMarket payload under ignored content and external actor/object roots | editor-load validated 2026-08-08 | editor-load-validated-needs-runtime-validation | Read-only Unreal commandlet load passed with 20,377 actors, zero PlayerStarts, no map-specific GameMode override, and extensive lighting (306 light actors plus fog and post-processing). Cook/package, packaged startup, runtime startup, user visual, navigation, collision, spawn behavior, and simulation validation remain pending. The vendor spelling `Ciber` is preserved in the map path. |
| `sewer` | `/Game/ASewerage/Maps/Sewerage` | `cpp/unreal_projects/SpearSim/Content/ASewerage/Maps/Sewerage.umap` | Local licensed Fab/purchased ASewerage payload | cooked and packaged 2026-08-08; user visual QA approved 2026-08-08 | packaged-startup-ready-user-visual-approved-needs-simulation-validation | Archive/staged paks match at 8327644106 bytes and SHA-256 `35e3ece909396b4c6233e17757521bacc4f3ef80fb44ae3e3dc2cd28a49caad0`. Packaged startup smoke passed; the user visually inspected the environment and confirmed it looks good. This is not formal image-metric validation. Movement, collision, and navigation remain unverified. Sewer emitted 746 repeated nonfatal Nanite/translucent-material warnings, retained as technical debt and a visual-fidelity risk. |
| `museum` | `/Game/Museum/Maps/Demo` | `cpp/unreal_projects/SpearSim/Content/Museum/Maps/Demo.umap` | Local licensed Fab/purchased Museum payload | cooked and packaged 2026-08-08; user visual QA approved 2026-08-08 | packaged-startup-ready-user-visual-approved-needs-simulation-validation | Archive/staged paks match at 8327644106 bytes and SHA-256 `35e3ece909396b4c6233e17757521bacc4f3ef80fb44ae3e3dc2cd28a49caad0`. Packaged startup smoke passed; the user visually inspected the environment and confirmed it looks good. This is not formal image-metric validation. Movement, collision, and navigation remain unverified. |
| `infinigen_189cc130_realistic` | `/Game/SPEAR/Scenes/infinigen_189cc130/Maps/infinigen_189cc130_realistic` | `cpp/unreal_projects/SpearSim/Content/SPEAR/Scenes/infinigen_189cc130/Maps/infinigen_189cc130_realistic.umap` | Duplicated from edited `infinigen_189cc130` by `editor/lookdev/apply_infinigen_189cc130_realistic.py`; `apartment_0000` used as tone/material reference only | lookdev variant authored, lamp-fixed, and cooked 2026-07-16 | needs-runtime-visual-validation | Lamp-fix lookdev variant for visible mid-low room lighting; launch with `spear live infinigen_189cc130_realistic --default`; included in the active local package. |
