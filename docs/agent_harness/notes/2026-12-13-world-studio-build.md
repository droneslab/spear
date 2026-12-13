<!--
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
-->

# World Studio implementation, 2026-12-13

User approved the single-level pool experiment in
/home/yashturkar/Workspace/spear/docs/agent_harness/notes/2026-12-13-world-studio.md
and clarified that 10 lux is approximate. The original two-floor example
remains historical. Current commands and limits are in
/home/yashturkar/Workspace/spear/docs/WORLD_STUDIO.md.

At 06:22 UTC, the browser at http://100.90.92.76:8782/?view=world-builder
served the seed 42 plan. Chromium verified that the layout seed can be locked,
the other streams shuffled, and the pending revision reloaded without enabling
a duplicate submission. Two offline preparations yielded equal geometry and
texture provenance. The clutter-only test preserved the room layout and fixtures.
35 focused Python tests and 17 subtests passed, with a Starlette deprecation
warning. Test log and browser capture are in
/mnt/share/local/eph/clid-sim-dataset/world-studio/runs/20261213-pool42.

Command submitted once

```bash
/home/yashturkar/Workspace/spear/tools/spear-run world generate --seed 42
```

World job world-8abf50ac8bb9 requested ws_pool_0042_b8e6e13e659377d9.
Prepared inputs and generated texture maps are in
/mnt/share/local/eph/clid-sim-dataset/world-studio/worlds/pool_0042/b8e6e13e659377d9.
386 modules, 28 point lights, 631 modeled sample sites. Direct-light estimates
for the deck, service corridor, storage and pump room were respectively
8.48, 12.58, 11.17 and 16.06 lux. These are design estimates only.

The existing collect-e0dbd27f0856 was running in spear-components-f833e1a7a674.
No collector restart, pause, or change to capture identity files.
The old Studio worker ignores pending world jobs. A one-time tmux session
spear-world-handoff checks for an idle queue and idle Unreal once a minute,
then replaces only the original Studio worker if its pane PID still matches.
Its script and log are under
/mnt/share/local/eph/clid-sim-dataset/world-studio/runs/20261213-pool42.
After a reboot the normal manual Studio command loads the new worker.

The editor has a 1,200 s build timeout. The standard survey budget applies.
Native build receipt, visual quality, light response, connected area, RGB-D
coverage, route counts, throughput and storage remain unverified. Check
World history and the separate proposal and validation jobs when Unreal is
available. Do not treat preparation or a successful editor save as acceptance.
No routes approved or collection started by World Studio.
