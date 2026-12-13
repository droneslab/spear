<!--
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
-->

# Sewer floor diagnosis, 2026-12-13

Read-only browser and geometry inspection requested before design changes.
Existing uncommitted RGB-D work was present after checkpoint 1e0fe543.
In Inside mode switching from 1–3.5 m to 3.5–7.5 m moved XY from
(−31.4, −42.2) to (−41.8, −41.9) m. The viewer chooses a station near
the last station, resets heading and pitch, and clips global Z from the
band minimum minus 0.25 m to maximum plus 2.5 m. Top-view captures of
neighboring bands showed repeated corridor geometry and sliced walls.

Replayed the packing logic on native.bin from
/mnt/share/local/eph/clid-sim-dataset/route-studio/runs/sewer-wide-20261213/
and compared the saved grid under
/mnt/share/local/eph/clid-sim-dataset/route-studio/maps/sewer/1be2be1c8fa1f54756ab/.
933 native swept adjacencies between retained cells crossed hand-picked
boundaries and were omitted. Original connected component 529 spans
three bands from 11.06 to 16.66 m. These edges require separate motion
and route validation. A component alone does not establish one floor.
No map, routes or viewer behavior changed.

## Offline diagnostic follow-up

The user requested a diagnostic before replacing planner layers. Live at
http://100.90.92.76:8782/?view=floors with the original map and routes intact.
Used the existing uncommitted RGB-D work after 1e0fe543. Run command

/home/yashturkar/miniconda3/envs/spear-env/bin/python /home/yashturkar/Workspace/spear/examples/flashlight/route_studio/floor_diagnostic.py /mnt/share/local/eph/clid-sim-dataset/route-studio/runs/sewer-wide-20261213 /mnt/share/local/eph/clid-sim-dataset/route-studio/clouds/1be2be1c8fa1f54756ab/public

Inputs include reference.json and native.bin under the wide run above.
Outputs are floors.json and floors.bin in the public directory. The native
adjacency flags encode direction, so the script uses the nearest compatible
support by stored order. Kept enclosed hits or components at least half
enclosed. Filtered lower supports less than 1.5 m below another return, then
computed connected surfaces over the remaining measured edges. At least 5 m²
left 160 regions covering 4,681.29 m² including stacked areas. 1,075.86 m²
of XY had multiple retained surfaces. The 5 m² cutoff reduced scene support
matches within 20 cm from 100 to 88 of 120. The earlier count of 95 used
the single nearest raw hit, including blocked hits, a different comparison.

Histogram weighted by 0.01 m² cells with local relief <=16 cm over a 7×7
cell window. At 30 cm smoothing, 12 peaks. Eight recur within 30 cm at
20, 30, 40 and 50 cm smoothing. Assign whole components by median flat
height within 60 cm. Components with a 5–95% height span >1.5 m and less
than 80% flat are possible transitions. 20 regions remain unassigned.
Selected 322628 rises from 11.06 to 16.66 m and includes 295 old cuts.
373727 is uneven and 861859 is fragmented in side projection. The RGB-D
support proximity test does not establish walkability. Chromium verified
histogram, selection, old cuts, focus, and side views. Evidence and browser
scripts under /mnt/share/local/eph/clid-sim-dataset/route-studio/clouds/1be2be1c8fa1f54756ab/
include floor-review.cjs, sections.cjs, section.jpg and floor-overview.jpg.
No Unreal launch, production changes, approvals or planner revisions.

## Whole-environment generation

The user clarified that a floor choice should never be necessary to generate
routes. Plan and 3D World now omit layer constraints. Height filters are visual.
The full survey network is stored separately from the immutable band grid in
/mnt/share/local/eph/clid-sim-dataset/route-studio/maps/sewer/1be2be1c8fa1f54756ab/network.npz
and was built with
/home/yashturkar/miniconda3/envs/spear-env/bin/python /home/yashturkar/Workspace/spear/examples/flashlight/route_studio/floor_diagnostic.py /mnt/share/local/eph/clid-sim-dataset/route-studio/runs/sewer-wide-20261213 /mnt/share/local/eph/clid-sim-dataset/route-studio/clouds/1be2be1c8fa1f54756ab/public --network-map /mnt/share/local/eph/clid-sim-dataset/route-studio/maps/sewer/1be2be1c8fa1f54756ab

The network reuses native direction flags before any band cuts, excluding
ambiguous neighbor heights. The diagnostic 5 m² threshold is not used for
routing. Pins must share a connected surface. Regions are sampled by extent,
size, prior scene evidence and previous use. Each is represented by a cropped
graph at original heights. Proposals reserve acceleration and speed for Z
changes and check a smoothed profile before native support checks and sweeps.

The bounded demonstration used
/home/yashturkar/Workspace/spear/tools/spear-run sequence propose sewer --motion-profile slam --seed 42 --map-id 1be2be1c8fa1f54756ab
Job propose-ce1cface4e8d kept 17/30 proposals in ten regions. No approval or
collection. An incline in region 322628 passed the 600-pose motion/sweep
checks, with a 4.05 m height span over 22.35 m. Scout images show exposed
backstage geometry, with only 8/12 observable views. This is not evidence of
an architectural staircase. After this run, added a ranking penalty for
regions lacking prior reviewed scene locations and a visible warning for
sparse scout views. The recorded run precedes that ranking adjustment.

12 planner tests passed including a synthetic 20-step climb under a stacked
deck and rejection after removing a swept edge. Six CLI tests passed.
Chromium verified whole-environment generation controls, optional region
restriction disabled by default, no camera jump and the sparse-view warning.
Browser probes network-review.cjs and network-final.cjs in
/mnt/share/local/eph/clid-sim-dataset/route-studio/clouds/1be2be1c8fa1f54756ab/
used no live submissions (intercepted proposal POST returned a deliberate 409).

All five native jobs completed successfully. Observable views by shortlist rank
were 12, 8, 12, 12 and 7 of 12. The other 13 attempts had insufficient path
length. The live viewer is still on port 8782.
