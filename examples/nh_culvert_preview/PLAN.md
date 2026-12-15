# Culvert 110 | Field reconstruction

The current milestone is an interactive portal and wooded creek study at
http://100.90.92.76:8784/. This project has its own directory at
/home/yashturkar/Workspace/nh-culvert. No simulator or World Studio import
has been performed.

## What to inspect now

- [Creek in Traverse](http://100.90.92.76:8784/explore.html?face=creek). Turn around to look into the inlet or choose Compare for the cropped drone reference.
- [Look around the creek](http://100.90.92.76:8784/?shot=Creek&mode=sphere) or [compare the two versions](http://100.90.92.76:8784/?shot=Creek&mode=previous).
- [Approach](http://100.90.92.76:8784/). Compare the cut of the bank, the flare, the apron and the stream with the May video.
- [Transition](http://100.90.92.76:8784/?m=13.6). Adjust the flashlight and look for a credible change from helical steel to the ochre liner. Press F to cut the beam.
- [Cutaway](http://100.90.92.76:8784/?view=section). Scrub the longitudinal profile. Colored evidence view distinguishes fitted surfaces, field-guided lining and inferred areas. Labels indicate nominal stations.
- [Source](http://100.90.92.76:8784/?view=raw). Inspect the input proportions. The plane and wire guide are diagrammatic. Browser positions are quantized and translated to a local frame. The original file is unchanged.

Drag to look around, scroll or use WASD for constrained inspection, or start Traverse. Orbit and pan in Site, Cutaway and Original scan. Compare uses indicative field views, not registered frames. Presentation lighting and display EV are illustrative.

## Source and fit

The Blender 4.5 source is /home/yashturkar/Workspace/nh-culvert/input/culvert.blend
(286,609,279 bytes, SHA-256 de094cc58f8e4cdaa0fd4ee76068c12ac01b1451e651faad9ee43eca2f6ccb27).
The editable review copy is /home/yashturkar/Workspace/nh-culvert/model/Culvert110_review.blend.
It contains 42 meshes in five surface groups and five cameras in a sixth group.
The materials are vertex-color approximations. The WebGL shader and cutaway
are viewer features. Neither asset has calibrated lighting or approved collision.

[NightHawk](https://droneslab.github.io/NH/) identifies Culvert 110, Medina.
[VISION](https://droneslab.github.io/vision/) reports 66 m length and 1.2 m
diameter. These are the adopted dimensions. Endpoints refer to the barrel,
excluding the flared approaches. The location convention here is local.
Blender X increases along the pipe, Y to the left and Z up. Origin is at
the first invert. The browser uses (X,Z,−Y). No geodetic registration.

- The source's 110-split mesh has 1,997,885 vertices. It covers both banks
  but misses the canal surface and part of the ground. Its 100 m wire cylinder
  is a guide. To fit the 66 m design, project Blender coordinates onto its
  horizontal axis (unit vector 0.9896372, 0.1435904, 0) from the guide start.
  Fitted station = (projected distance + 1.1) × 66 / 91.1. The opposite throat at
  guide station 90 is an assumption. Only the longitudinal bank dimension
  is compressed. The banks are simplified and clipped at openings.
- The separate culvert-1 scan has 224,210 vertices. The first cylindrical part
  fits roughly 1.10 m diameter. Apply 1.09× locally, level the axis and
  keep the flare and first 1.5 m before visible scan drift. Estimated helical
  repeat ≈61 mm before scaling and ≈67 mm after scaling.
- March NightHawk fixed-light frames are under
  /mnt/share/nas/per/NightHawk-Data/ros2-bags/3-11-2025/c2_s3_fixed-images.
  The pixer_run LiDAR sample suggests a diameter near 1.19 m at the lip.
- The May field source is /mnt/share/nas/per/INSPECTOR/Canals-Media-WFR++/DJI_202505091310_002/DJI_20250509132030_0003_V.MP4.
  A mostly unobstructed entrance appears around 66 s. Use the other two
  videos to understand the towpath and the slope. All three are 3840 × 2160.
- August VISION stereo observations under
  /mnt/share/nas/per/VISION-Data/8-23-2025/tum_export_run1
  give a median fitted diameter of 1.215 m across 32 RGB-D pairs.
  See /home/yashturkar/Workspace/nh-culvert/work/cylinder-fits.json.
  Registered depth uses millimetres. The paired color frames supply surface
  variation masks, not calibrated diffuse reflectance. The first lining change
  is estimated from the run1 video and ZED pose stream at about 14–15 m.
  Do not use the zero-filled groundtruth export as trajectory evidence.
- After 16.5 m use inferred smooth lining with approximate joints.
  Opposite flare, stream, lighting, grade, parts of the canopy, vegetation,
  water plane and subsurface fill are hypotheses. The visible far opening
  does not establish its construction. Local reference sheets are under
  /home/yashturkar/Workspace/nh-culvert/refs. Do not redistribute the footage.

The review mesh was reopened in Blender and checked at nine parallel
longitudinal sightlines and 4,400 radial samples. A low scan fragment near
58.3 m was removed in the fitted layer. The recheck found all nine sightlines
clear and median radial first hit 0.600 m. This is a geometry sanity check.

## Portal and woods, December 14, 2026

Use the 1.20 m bore and the placement of the banks, flare, stream and forest
edge as anchors. The material, light and seasonal planting are art directed.
The color atlas includes baked lighting and has local reconstruction errors.
The forest is in /home/yashturkar/Workspace/nh-culvert/model/Culvert110_grove.blend.
It keeps the 66 m barrel. The exterior detail concentrates on the inlet.
The landing page contains 10 viewpoints, 7 fixed 360° views, and a 9 s,
18 fps Cycles move from −3.85 to +5 m. The flight and front stills use the
natural entrance model. The creek shot and exterior panoramas include
the additional woodland. Lighting and exposure vary between these passes.
Before / after uses the earlier Cycles scene at the same pose. For the creek the earlier image shows the first woodland pass. Field photos
are separate views. People and equipment remain excluded from the reconstruction.

24 frames from three 4K drone clips produced 8,902 sparse points. A filtered
4,076 helped fit the sloping bank. See
/home/yashturkar/Workspace/nh-culvert/work/dronefit/README.md for scale,
angles, limitations and registration residuals. Review the camera fit against
the drone silhouettes rather than treating the fit as independent survey data.

For the reverse angle see
/mnt/share/nas/per/INSPECTOR/Canals-Media-WFR++/DJI_202505091310_002/DJI_20250509131308_0001_V.MP4
at 135 to 155 s. The field tab uses a crop at 145 s. GoPro clips GX010080 and
GX010081 show the shallow flow and tree line. Footage and local phone
photos under /home/yashturkar/Workspace/nh-culvert/input/phone were
reviewed for scene context. No person or robot is part of the new geometry.
Projecting landmarks from 1_155 to a nominal 0.07 m plane gave an initial
estimate of three pale stones near station −2.3 m and the stream bend.
The winding continuation, canopy, species and ground dressing are invented.

Material sources include [Poly Haven](https://polyhaven.com/license).
See /home/yashturkar/Workspace/nh-culvert/input/assets/sources.json,
 /home/yashturkar/Workspace/nh-culvert/input/assets/plants/CREDITS.json,
 /home/yashturkar/Workspace/nh-culvert/input/forest/CREDITS.json and
 /home/yashturkar/Workspace/nh-culvert/work/wood/credits.json.
The scene uses the Nature Reserve Forest world texture, low-detail
Tree Small 02 and Jacaranda Tree assets, procedural trunks, spring shrubs,
grass and nettle clumps. Tree species stand in for local deciduous trees.

## Live daylight revision

[View down the creek](http://100.90.92.76:8784/explore.html?face=trees)
or [look back from the outlet](http://100.90.92.76:8784/explore.html?face=outlet).
The latter uses an inferred, mirrored version of the near approach. The
landing page's Wooded creek comparison shows the two offline forest renders.
The earlier entrance flight remains available for assessing camera movement.

The gallery and live traversal share the 66 m layout. The grove extends
about 63 m from the entrance in Blender. In WebGL the distant layer uses
a 6144 × 3072 render reprojected onto a 23 m sphere, so translations give
approximate parallax. Nearby mesh geometry handles the banks and trees.
Direct shadows and ambient visibility are precomputed from the woodland
version. Individual plants and foreground shadows can differ. Live water
reflections use a horizontal plane at 0.043 m and a separate camera. The
slope, ripple, ambient illumination, scattering and lens models are visual
approximations. These outputs do not provide validated sensor intensities.

## Future simulation boundary

Only after visual approval, make an explicit simulator import plan. Check
handedness, scale, independently built collision shells, rig clearance,
lighting with the beacon off and registration of a reference pose. A centred
0.4648 m radius sphere in a nominal 0.60 m radius bore leaves 0.1352 m radial
clearance before corrugations or debris. The usual 1 m camera height would
put that sphere through the crown. Use a separate robot-height support
strategy and native validation. Do not reuse the 1 m house route assumptions.
