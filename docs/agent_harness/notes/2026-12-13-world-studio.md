<!--
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
-->

# World Studio proposal — procedural environments for SPEAR

Recorded 2026-12-13 UTC. This is a design idea for future experiments.
The user asked to document the idea. No generator was implemented or run.
The harness had no pending changes before this note.

## What Afterlight demonstrates

[Afterlight · Piscine des Ormes](https://afterlight-piscine-des-ormes.openai.chatgpt.site/)
is a walkable abandoned swimming pool with a flashlight, body camera effects,
exposure controls, reflections and indirect lighting. Its public JavaScript
uses Three.js revision 185 and WebGL. Separate modules for the pool, adjoining
wing, textiles, debris and other spaces contain mesh construction routines,
placement loops, embedded coordinate data and references to color and normal
textures. This suggests a substantial portion of the scene was built in code.

The [lighting manifest](https://afterlight-piscine-des-ormes.openai.chatgpt.site/light/charts.json)
reported 768 samples, five bounces and 2,054 lightmap charts. It lists
irradiance, specular, volume and contact data. The browser combines
precomputed lighting with interactive effects. Those figures describe
the recorded bake, not the work performed on each frame.

The public build does not establish how much was hand-authored, whether
AI was involved, or whether the creators released a reusable world generator.
No license for reusing the site's assets was verified. Use the construction
techniques as inspiration for original environments.

## Proposed SPEAR workflow

Build a Python tool called **World Studio** that turns a scene specification
and random seed into a persistent Unreal map. The goal is to generate
reproducible environments for visual SLAM and relighting research without
buying a new environment for every experiment.

1. Generate a connected layout with rooms, doors, corridors, stairs and ramps.
   Reserve clearance for the calibrated stereo rig before adding clutter.
2. Construct modular geometry in Unreal or generate it in Blender and import
   meshes, transforms, materials and textures. Generate collision geometry.
3. Dress the scene with plausible fixtures, machinery, wear and debris.
   Use separate seeds for layout, materials, clutter and illumination so
   experiments can vary one factor while holding the others fixed.
4. Save a new map revision and a manifest with dimensions in metres, seeds,
   generator version, source asset IDs, licenses, hashes and lighting settings.
   Register the map in the SPEAR environment ledger.
5. Use Route Studio to survey collision geometry, build the RGB-D point cloud,
   propose smooth routes, validate motion and inspect visual content.
   Preserve explicit human approval and manual production batch start.

Illustrative command only. This interface does not exist yet.

```bash
spear world generate --type abandoned_pool --seed 42 --size 80x60 --floors 2 --clutter high --condition abandoned
```

## Candidate environment families

| Environment | Parameters worth varying |
| --- | --- |
| Municipal swimming pool | Pool dimensions, tiled walls, windows, damage, wet surfaces |
| Underground parking | Pillar spacing, vehicle placement, ramps, lighting |
| Sewer network | Tunnels, junctions, pipes, water and walkways |
| Hospital | Corridor lengths, room layouts, fixtures and equipment |
| Warehouse | Shelving, inventory density, aisle widths and repeated patterns |
| Subway station | Platforms, entrances, tunnels and signs |
| Industrial facility | Machinery, catwalks, railings and structural layout |
| Office building | Cubicles, furniture, meeting rooms and partitions |

## Existing building blocks

- [Infinigen](https://github.com/princeton-vl/infinigen) provides procedural
  scene generation. Check the licenses of any additional assets used.
  The existing SPEAR Unreal FBX importer is
  `/home/yashturkar/Workspace/spear/examples/flashlight/setup_infinigen_indoors.py`.
- [Poly Haven](https://polyhaven.com/license) offers CC0 textures, models
  and HDRIs. Local material work is documented in
  `/home/yashturkar/Workspace/spear/docs/polyhaven_infinigen_189cc130_lookdev.md`.
  The previous map-specific script is
  `/home/yashturkar/Workspace/spear/editor/lookdev/apply_infinigen_189cc130_polyhaven_v1.py`.
  The historical texture cache is `/mnt/share/local/eph/materials/polyhaven`.
- Environment registration lives in
  `/home/yashturkar/Workspace/spear/docs/environment_ledger.json`.
  The survey and collection guide is
  `/home/yashturkar/Workspace/spear/docs/ROUTE_STUDIO.md`.

## First experiment

Start with one original pool hall, a service corridor and a connected pump
room. Include repeated tiles, a low-texture wall and mechanically detailed
areas. Keep flashlight illumination and shadows out of base-color textures.
Use SPEAR's moving calibrated light and fixed capture recipe. Check identical
poses at several light levels before using the world for relighting research.

Regenerate the same seed and compare geometry and object transforms. Change
only the clutter seed and verify the layout remains fixed. Measure connected
area, feasible 60-second routes, texture coverage, valid depth, brightness
response, build time and storage. Visually inspect a route for exposed
geometry, unnatural repetition and unusable corners before expanding to more
seeds. Free assets can reduce acquisition costs. Generation, material work,
validation, rendering and storage still have costs.
