# Creek woodland extension

The 66 m culvert and measured camera references stay in the original coordinate system. The source is
/home/yashturkar/Workspace/nh-culvert/model/Culvert110_woodland.blend.
The independent packed result is
/home/yashturkar/Workspace/nh-culvert/model/Culvert110_grove.blend.

The creek channel, near trunks and stepping stones retain the previous fit. New crowns, shrubs, leaf positions and terrain beyond the approach are seeded visual estimates for spring. Trunks and small twigs carry geometric leaves. The 3D forest extends to about 63 m. The physical foreground objects occlude parts of it. Forest light is artistic with AgX and +2.15 display EV. The pure sky shown between the treetops is procedural. Poly Haven CC0 assets used for soil, bark and environmental lighting are recorded at
/home/yashturkar/Workspace/nh-culvert/work/wood/credits.json.

The panorama at /home/yashturkar/Workspace/nh-culvert/site/grove/horizon.jpg
omits foreground trees and culvert. It uses a separate forest floor below the horizon that should be hidden by real-time terrain. Background projection approximates parallax from a single point. The source is 6144 × 3072. Position in Blender is (−0.66, 0.08, 1.32) m and in Three.js it is (−0.66, 1.32, −0.08) m. At the horizon u = 0.5 looks toward −X. Increasing u turns toward Three.js −Z. The upper edge points up. A 23 m radius is a reasonable first shell for virtual parallax.

To regenerate from these source assets with Blender 4.5 and OptiX, run

```sh
cd /home/yashturkar/Workspace/nh-culvert
.venv/bin/python src/distant_blend.py --make --width 6144 --samples 25 horizon > work/grove/horizon.log 2>&1
.venv/bin/python src/distant_blend.py --compose --save --width 4096 --samples 15 Creek Creek-sphere 3_066-sphere > work/grove/final.log 2>&1
```

Both commands overwrite only their derivative outputs. The second command saves the new Blender model and produces a 1920 × 1080 still at 42 samples plus two equirectangular panoramas at 4096 × 2048 and 15 samples. Creek-sphere faces −X and 3_066-sphere faces +X. It leaves earlier files in /home/yashturkar/Workspace/nh-culvert/site/real untouched.
