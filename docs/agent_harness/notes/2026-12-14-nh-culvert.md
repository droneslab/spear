<!--
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
-->

# Culvert 110 independent reconstruction, Dec 14 local / Dec 15 UTC

## Resume from the saved branch

- Branch `origin/feature/nh-culvert-preview`, based on `6688a332`.
  Source commit `bf285265` tracks the standalone viewer and reconstruction
  code under [examples/nh_culvert_preview](../../../examples/nh_culvert_preview/).
- Working project `/home/yashturkar/Workspace/nh-culvert`.
  Restore and rebuild instructions
  [README](../../../examples/nh_culvert_preview/README.md).
- Local checkpoint
  `/home/yashturkar/Workspace/nh-culvert-checkpoints/nh-culvert-2026-12-14.tar.zst`.
  The adjacent `.sha256` verifies the archive and the adjacent `.manifest`
  lists the files. The checkpoint includes the ready-to-serve site,
  Blender models, private field inputs, generated assets and run evidence.
  Git carries the source and handoff. Keep the large files local.
- The viewer was stopped at handoff. The tmux session
  `nh-culvert-preview` was terminated and port `8784` was verified closed.
  Restart manually from the project README. Prior viewer URLs below
  describe views available after a restart.
- Verified archive integrity, source syntax and a bundle build. The branch
  source reproduces the same JavaScript bundle as the saved site.

From `main`, read this handoff using
`git show origin/feature/nh-culvert-preview:docs/agent_harness/notes/2026-12-14-nh-culvert.md`.

## Reconstruction record

The initial work was developed in the standalone workspace on the host.
The source was saved to the SPEAR feature branch at handoff. The scene is
still standalone. Keep the original scan and field alignment for comparison.

Assumptions and visual plan in /home/yashturkar/Workspace/nh-culvert/PLAN.md.
Edited copy /home/yashturkar/Workspace/nh-culvert/model/Culvert110_review.blend.
Source /home/yashturkar/Workspace/nh-culvert/input/culvert.blend preserved.
The NightHawk, VISION and INSPECTOR folders and publications inform the fit.

User selected the paper's 66 m bore and separate original scan comparison.
Nominal ID 1.20 m, registered stereo median ≈1.215 m. Barrel beyond
roughly 16.5 m, inferred exit and grade remain unverified. Near corrugation
spacing ≈67 mm. The 100 m wire guide is illustrative. Blender checks after
clipping a bank fragment at 58.3 m found nine clear sightlines and 4,400
radial hits. Chromium checked traversal, cutaway, field comparisons, source
mesh, direction and light toggle. These tests applied to the initial layout.

## Photoreal entrance and creek revision

The user prioritizes placement and realism and allows artistic materials,
leaves and vegetation. Keep people and robots out of the built environment.
The initial detailed Traverse layer disabled the surrounding trees, revealing
a clipped channel and meadow when the user turned around. May DJI 0001 at
135–155 s and GoPro GX010080/GX010081 show a narrow stream bending into
deciduous woods with three large light stones near the apron. The viewer
uses a person-free and robot-free crop from 145 s. The uploaded phone
archive is local under /home/yashturkar/Workspace/nh-culvert/input/phone.
The VISION and INSPECTOR project videos supplied additional visual context.

- Source /mnt/share/nas/per/INSPECTOR/Canals-Media-WFR++/DJI_202505091310_002/DJI_20250509131308_0001_V.MP4
- Fitted camera report /home/yashturkar/Workspace/nh-culvert/work/dronefit/README.md
- Packed scene /home/yashturkar/Workspace/nh-culvert/model/Culvert110_woodland.blend
- Front study /home/yashturkar/Workspace/nh-culvert/model/Culvert110_natural.blend
- First Cycles version /home/yashturkar/Workspace/nh-culvert/model/Culvert110_portal.blend

24 registered drone views gave 8,902 sparse tracks. 4,076 informed the
inlet terrain. Landmark positions at the first creek bend were estimated
from frame 1_155 on a nominal plane 0.07 m above the invert. Channel,
trunks, moss, rocks, ground cover and reflection lighting are estimates.
Three.js and Blender share the creek generator. Species and distant scenery
use Poly Haven CC0 assets and seeded geometry. Texture light, shadows,
reflections and display exposures are approximate. The offline front stills
and 162-frame, 18 fps flight use the natural model. The creek still and four
exterior panoramas use the woodland version. Ten still positions and seven
panoramas are available. See the local project README for rebuild commands.

- Interactive http://100.90.92.76:8784/explore.html?face=creek
- Panorama http://100.90.92.76:8784/?shot=Creek&mode=sphere
- Earlier and current scene http://100.90.92.76:8784/?shot=Creek&mode=previous

Chromium checked the wooded view, reverse toward the opening, Reset,
Turn around, Compare and the creek panorama. See
/home/yashturkar/Workspace/nh-culvert/work/wood/reviewed.png,
 /home/yashturkar/Workspace/nh-culvert/work/wood/pairedFinal.png and
 /home/yashturkar/Workspace/nh-culvert/work/look/creekpano.png.
Build logs are in /home/yashturkar/Workspace/nh-culvert/work/natural
and /home/yashturkar/Workspace/nh-culvert/work/wood. The original scan
and the broader 66 m site remain available separately in Explore 3D.
Awaiting human review. No native integration or physical verification.

## Distant woods and live light, later Dec 14 local

User identified a poor distant green backdrop and cited
[Afterlight](https://afterlight-piscine-des-ormes.openai.chatgpt.site/)
as a visual target. Compared its live view to the existing creek, side
banks, interior and inferred exit. No Afterlight assets were imported.
The earlier panorama was blurry at the side angles. Some close leaves
were flat polygons and the outlet reverted to the original basic scene.

Current expanded model /home/yashturkar/Workspace/nh-culvert/model/Culvert110_grove.blend.
Reproduction notes /home/yashturkar/Workspace/nh-culvert/README.md.
Rendered distant trees and terrain to a 6144 × 3072 sky layer in
/home/yashturkar/Workspace/nh-culvert/site/grove/horizon.jpg.
The model extends to about 63 m radius. Live projection assumes 23 m
distance, so background parallax remains approximate. New exterior
panoramas and creek still are in /home/yashturkar/Workspace/nh-culvert/site/grove.
The gallery's creek comparison uses the previous woodland render.

Traverse uses alpha-tested leaves, baked daylight shadows and ambient
visibility, volumetric sun sampling, a reflected camera at 0.043 m, two
artistic daylight settings and optional camera optics. Lining materials use
the Blender surface maps and an interactive beam with approximate bounce.
The unobserved outlet now uses the reflected inlet assembly with minor
vegetation and rock variations. This is a visual placeholder. Original
broad site and scan views remain separate. No simulation integration.

Chromium verified the live creek, new distant view, entrance, interior,
daylight selection, optics and reflection toggles, panorama and comparison.
Before and after WebGL checks in /home/yashturkar/Workspace/nh-culvert/work/day.
Live examples /home/yashturkar/Workspace/nh-culvert/work/day/distant-final.png
and /home/yashturkar/Workspace/nh-culvert/work/wood/grove-live.png.
Camera reference and production captures are local. No end-user GPU
performance measurement, visual acceptance or calibrated-light claim.
