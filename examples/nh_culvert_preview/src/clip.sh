#!/bin/bash
# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
set -euo pipefail
cd "$(dirname "$0")"/..
frames=work/passage
site=site/look
if [[ -n "${NATURAL:-}" ]]; then frames=work/natural/frames; site=site/real; fi
mkdir -p "$frames" "$site"
.venv/bin/python -u src/passage.py >"$frames"/passage.log 2>&1
ff=$(/home/yashturkar/miniconda3/envs/spear-env/bin/python -c 'import imageio_ffmpeg;print(imageio_ffmpeg.get_ffmpeg_exe())')
"$ff" -loglevel error -y -framerate 18 -i "$frames"/%04d.jpg -c:v libx264 -threads 6 -pix_fmt yuv420p -crf 16 -g 18 -movflags +faststart "$frames"/passage.mp4
mv "$frames"/passage.mp4 "$site"/passage.mp4
