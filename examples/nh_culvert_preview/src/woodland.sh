#!/bin/bash
# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
set -euo pipefail
cd "$(dirname "$0")"/..
mkdir -p work/wood site/real
ff=$(/home/yashturkar/miniconda3/envs/spear-env/bin/python -c 'import imageio_ffmpeg;print(imageio_ffmpeg.get_ffmpeg_exe())')
node src/creek-export.mjs
.venv/bin/python -u src/woods_blend.py --width 1920 --samples 48 --final --ev 2.15 >work/wood/creek-final.log 2>&1
OUT=site/look .venv/bin/python -u src/render.py 16 1920 Creek >work/wood/earlier.log 2>&1
"$ff" -y -loglevel error -i site/real/Creek.png -vf scale=360:-2 -q:v 3 -frames:v 1 site/real/Creek-thumb.jpg
WOODLAND=1 PANO_SAMPLES=17 OUT=work/wood .venv/bin/python -u src/panorama.py Creek Phone 3_066 Runoff >work/wood/panoramas.log 2>&1
cp work/wood/{Creek,Phone,3_066,Runoff}-sphere.jpg site/real/
"$ff" -y -loglevel error -i site/real/Creek-sphere.jpg -vf scale=1536:768 -q:v 2 -frames:v 1 site/forest/bounce.jpg
.venv/bin/python src/briars.py
node src/extra.mjs
bash build.sh
