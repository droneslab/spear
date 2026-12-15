# Culvert 110 standalone preview

## Resume the saved project

This directory tracks source for the standalone prototype. Blender scenes,
field media, fitted geometry, texture bakes, renders and the ready-to-serve
site are in /home/yashturkar/Workspace/nh-culvert. The preview was shut down
at the December 14 handoff. Use the restart command below when needed.

The local checkpoint includes the source and prepared site along with the
inputs, models, and evidence. It omits installed dependencies and caches.
Use an empty recovery directory to extract a separate copy.

```sh
cd /home/yashturkar/Workspace/nh-culvert-checkpoints
sha256sum -c nh-culvert-2026-12-14.tar.zst.sha256
recovery_dir=$(mktemp -d /home/yashturkar/Workspace/nh-culvert-recovery.XXXXXX)
tar --zstd -xf /home/yashturkar/Workspace/nh-culvert-checkpoints/nh-culvert-2026-12-14.tar.zst -C "$recovery_dir"
```

Checkpoint path
`/home/yashturkar/Workspace/nh-culvert-checkpoints/nh-culvert-2026-12-14.tar.zst`.
The ready-to-serve site works straight from the checkpoint. For edits,
update `src/` and the tracked `site/` files in the working copy, run
`npm ci` and `bash build.sh` there, and copy changes back into this
source directory before committing. Use `requirements-blender.txt`
to recreate `.venv` with Python 3.11 if needed. Scripts using OpenCV or
ffmpeg use the existing `spear-env`. Use the documented rebuild commands
from the project root.

The `reconstruction/` directory preserves the one-off source helpers.
The checkpoint has their original working directories under
`work/dronefit`, `input/forest`, `work/plants`, and `work/wood`.
The grove build has its own supplementary notes in
[reconstruction/grove.md](reconstruction/grove.md).

## View the site after restarting

Open http://100.90.92.76:8784/explore.html?face=creek for the interactive
woodland or http://100.90.92.76:8784/?shot=Creek&mode=sphere for a 360°
render. Turn around in Traverse switches between the creek and the inlet.
Compare places a May drone crop next to the live view. The two cameras differ.

The current editable woodland is
/home/yashturkar/Workspace/nh-culvert/model/Culvert110_grove.blend.
Open http://100.90.92.76:8784/explore.html?face=trees to inspect the
canopy. The Daylight menu switches between filtered sun and overcast.
Disable Live water reflections to save one render pass on slower GPUs.
Use /home/yashturkar/Workspace/nh-culvert/model/Culvert110_review.blend
for the full scanned banks and the 66 m layout. Read
/home/yashturkar/Workspace/nh-culvert/PLAN.md for evidence and limitations.

The viewer needs WebGL 2. Only the site directory is served. After reboot,
from SSH, if the address and port still match:

```sh
cd /home/yashturkar/Workspace/nh-culvert
tmux new-session -d -s nh-culvert-preview "python -m http.server 8784 --bind $(tailscale ip -4 | head -1) --directory site >work/http.log 2>&1"
```

Keep this project separate. Optional regeneration commands below replace
derived outputs. Back up manual changes to the review copy first. Blender
opens the original with embedded scripts disabled. The source remains
in /home/yashturkar/Workspace/nh-culvert/input/culvert.blend.

```sh
cd /home/yashturkar/Workspace/nh-culvert
(cd input && sha256sum -c SHA256SUMS)
npm ci
mkdir -p work/mesh model
.venv/bin/python src/inspect_blend.py
.venv/bin/python src/survey.py
.venv/bin/python src/prepare.py
node src/pack.mjs
/home/yashturkar/miniconda3/envs/spear-env/bin/python src/materials.py
bash build.sh
node src/export.mjs
.venv/bin/python src/blend.py
.venv/bin/python src/check_blend.py
```

Source review filenames and input paths are listed in PLAN.md. Retain
the field stills in site/field, local fonts, and Three and meshoptimizer
license notices when rebuilding. Scripts and site assets stay outside the
SPEAR repository. The front-end bundle does not require CDN access.

## Rebuild the detailed portal and woodland

The detailed model uses the existing camera fit and ground data in
/home/yashturkar/Workspace/nh-culvert/work/dronefit and the cached material
library in /home/yashturkar/Workspace/nh-culvert/input/assets. The compact
tree models are in /home/yashturkar/Workspace/nh-culvert/site/forest.
Keep /home/yashturkar/Workspace/nh-culvert/work/wood for the HDRI, logs
and exterior panorama staging. The following commands regenerate the
derived files using Blender 4.5 and OptiX. The video script resumes existing
frames in /home/yashturkar/Workspace/nh-culvert/work/natural/frames.
Move that directory aside before changing video content.

```sh
cd /home/yashturkar/Workspace/nh-culvert
.venv/bin/python src/pbr_maps.py
/home/yashturkar/miniconda3/envs/spear-env/bin/python src/weathering.py
NATURAL=1 .venv/bin/python src/hero.py
bash src/stills.sh
NATURAL=1 bash src/clip.sh
.venv/bin/python src/realtime.py
bash src/woodland.sh
```

The wooded build loads the packed natural version, adds the creek and
riparian meshes, and writes a separate Blender file. Its creek geometry
comes from the same generator as the WebGL scene. The browser uses a
lighter canopy, a local reflection probe and an approximate light model.
Use the 360° option for the Cycles view, or Explore 3D for free movement.

## Daylight and exterior detail

The current live build uses the woodland geometry, relief textures,
a shadow bake from that geometry, and a separate distant grove. Keep the
existing woodland and Cycles files. The 6K panorama holds only the distant
part of the environment. Rebuild from the cached source assets after the
woodland step above. The shadow code needs a C++ compiler.

```sh
cd /home/yashturkar/Workspace/nh-culvert
mkdir -p work/grove site/grove work/shadow
.venv/bin/python src/distant_blend.py --make --width 6144 --samples 25 horizon >work/grove/horizon.log 2>&1
.venv/bin/python src/distant_blend.py --compose --save --width 4096 --samples 15 Creek Creek-sphere 3_066-sphere >work/grove/final.log 2>&1
.venv/bin/python src/distant_blend.py --width 4096 --samples 17 Runoff-sphere Phone-sphere >work/grove/additional.log 2>&1
ff=$(/home/yashturkar/miniconda3/envs/spear-env/bin/python -c 'import imageio_ffmpeg;print(imageio_ffmpeg.get_ffmpeg_exe())')
"$ff" -y -loglevel error -i site/grove/Creek.png -vf scale=360:-2 -q:v 3 -frames:v 1 site/grove/Creek-thumb.jpg
OPENBLAS_NUM_THREADS=1 .venv/bin/python -B src/occlusion.py >work/shadow/log 2>&1
/home/yashturkar/miniconda3/envs/spear-env/bin/python src/bore-maps.py
bash build.sh
```

The 3D approach is shared between ends for live traversal. The unmeasured
outlet mirrors the inlet with changes to vegetation and stones. Site and
Cutaway retain the original simplified layout. Field evidence is still
limited to the previously recorded observations. The flashlight and
daylight are qualitative. The viewer is designed for desktop WebGL 2.
