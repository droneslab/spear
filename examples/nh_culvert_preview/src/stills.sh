#!/bin/bash
# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
set -euo pipefail
cd "$(dirname "$0")"/..
export NATURAL=1 OUT=site/real
mkdir -p "$OUT" work/natural
.venv/bin/python -u src/render.py 42 1920 3_066 Runoff Field Entry 1_170 Inside Station5 Seam Phone Inside-low Inside-off >work/natural/final.log 2>&1
ff=$(/home/yashturkar/miniconda3/envs/spear-env/bin/python -c 'import imageio_ffmpeg;print(imageio_ffmpeg.get_ffmpeg_exe())')
for n in 3_066 Runoff 1_170 Field Entry Phone Inside Station5 Seam; do
    "$ff" -y -loglevel error -i "$OUT/$n.png" -vf scale=360:-2 -q:v 3 -frames:v 1 "$OUT/$n-thumb.jpg"
done
.venv/bin/python -u src/panorama.py Inside Station5 Seam >work/natural/pano.log 2>&1
