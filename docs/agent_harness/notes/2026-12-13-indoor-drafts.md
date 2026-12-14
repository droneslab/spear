<!--
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
-->

# Indoor draft workflow, 2026-12-13

Local pre-feature commits 4d6186d2 and e8c37506 preserve World Studio and
Pool 0042. Raanak and concurrent Sewer capture and pause changes excluded.
New draft implementation remains uncommitted. Operator instructions in
/home/yashturkar/Workspace/spear/docs/WORLD_STUDIO.md.

Live at http://100.90.92.76:8782/?view=worlds. Browser checked walkthrough,
orbit, two bookmarks, settings, missing-key handling and pool access.
East Dock Warehouse uses a local example brief. Its second revision is in
/mnt/share/local/eph/clid-sim-dataset/world-studio/projects/06ecbaf7a912c46a.
No paid API calls, native draft preview, approvals or collection initiated.
Lighting, GLB previews and connected area are approximations. Asset kit uses
original modular designs and local Poly Haven textures. Infinigen Python
supplies trimesh for offline baking.

39 tests and 17 subtests passed. GPT and promotion tests use mocks.
Logs, initial browser screenshots and the temporary worker handoff are in
/mnt/share/local/eph/clid-sim-dataset/world-studio/runs/20261213-indoor.
Sewer collection was active. The web server was reloaded separately.
The tmux session spear-indoor-handoff checks once per minute for no running
or queued work and idle Unreal before replacing only the original worker
pane PID 3838533. Pending indoor jobs wait for the updated worker.
After reboot manual Studio startup loads the current implementation.

Recheck GPT account access after SSH configuration. Inspect a private
Unreal preview before trusting native appearance. Wait for explicit world
approval before full survey. No independent measurement of ambient lux.
