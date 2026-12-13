<!--
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
-->

# Point cloud loading, 2026-12-13 UTC

Baseline 033ddbc2. Preserved the existing untracked World Studio note and
Raanak assets. Studio now prepares content-addressed gzip copies of the ten
vertex byte planes. Original buffers remain in place. The browser reconstructs
the same interleaved GPU buffers and culls tile bounds outside the camera
frustum. Old clients and clouds without stream.json use the original format.

Prepared 174 tiles with
`/home/yashturkar/miniconda3/envs/spear-env/bin/python /home/yashturkar/Workspace/spear/examples/flashlight/route_studio/stream_tiles.py /mnt/share/local/eph/clid-sim-dataset/route-studio/clouds/*/public`.
Every decoded tile matched its original bytes. The rendered scene crop for
route-47c7fc8b4d68 also matched with both transports. Restart initially picked
8783. Restored and verified port 8782 with the worker healthy and queue idle.

One cold and one repeat navigation per build on local Chromium with software
WebGL, simulated 100 Mbps and 30 ms latency. Time from navigation until
detail indicator cleared was 8.84 to 2.64 seconds cold and 8.83 to 2.08
seconds on reload. Tile transfer was 76.73 to 12.33 MB cold and 76.73 to
0 MB on reload. This is a single view, not a client performance guarantee.
Evidence under /mnt/share/local/eph/clid-sim-dataset/route-studio/runs/detail-speed-20261213/
includes bench.cjs, new.cjs, before.txt, after.txt and compare.cjs.
