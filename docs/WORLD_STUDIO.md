<!--
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
-->

# World Studio

Open the **Worlds** tab in Route Studio. The initial family is a single-level,
drained municipal pool with a service corridor, storage and pump room. The default
building is 42 × 30 m, with a 25 × 12.5 m basin. The dashed line in the metric plan
shows the intended circulation loop. Native collision checks happen after building.

## SSH startup

```bash
/home/yashturkar/Workspace/spear/tools/spear-run sequence studio --port 8782
```

Use the printed Tailscale URL with `?view=worlds`. The current endpoint is
[World Studio](http://100.90.92.76:8782/?view=worlds).
The existing tmux worker and web server survive SSH logout. Run the command again
after a reboot. See /home/yashturkar/Workspace/spear/docs/ROUTE_STUDIO.md
for manual approval, production batch controls and recovery.

## Review a design

For a new design, choose **Build world**. A matching pending or running job
shows **Track build**. A failed or interrupted job shows **Review job**.
Once the survey is published, **Open in Plan** loads that revision with its
3D cloud. Check route validation separately. The environment selector may
list a saved Unreal level before its survey is complete.

Set the master seed. Lock individual seeds to retain layout, materials, clutter
or lighting while shuffling the others. The material seed drives tile wear and
surface marks. Clutter controls debris. Changing dimensions can move fixtures
even with the layout seed locked. Save JSON to reproduce all resolved inputs.
Loading a saved design locks its four streams.

The lighting model estimates direct light on upward-facing horizontal samples
1 m above the nominal walkable floor at 1 m spacing with the beacon off.
It uses approximate occlusion, a 15 m attenuation radius and the capture
pipeline's 0.5 scene-light multiplier. The mean is scaled to the requested value.
10 lux is a soft design target. Reflections and indirect light can change the
rendered response. The fixed-display images compare the beacon at 0, 10, 50
and 100 percent in three locations. They do not measure illuminance.

## CLI

```bash
/home/yashturkar/Workspace/spear/tools/spear-run world plan --seed 42
/home/yashturkar/Workspace/spear/tools/spear-run world plan --seed 42 --clutter-seed 91 --size 42x30 --lux 10
/home/yashturkar/Workspace/spear/tools/spear-run world generate --type abandoned_pool --seed 42
/home/yashturkar/Workspace/spear/tools/spear-run world status
/home/yashturkar/Workspace/spear/tools/spear-run world list
```

Plan works without Unreal. Generate submits to the default Studio queue. Both
accept `--config` with a JSON file, for example
/home/yashturkar/Workspace/spear/examples/flashlight/world_studio/presets/abandoned_pool.json.
Use `world inspect ALIAS` for a published manifest and
`world regenerate ALIAS --clutter-seed 91` to request a variant. Repeating
the same revision returns its existing job. A cancelled job can be resubmitted.

## Build and review

1. **Build world** reserves a revision from the scene, generator and material
   inputs. The worker waits for Unreal to become available. In **View jobs**
   use **Details** for logs or **Cancel** for a pending request.
2. The editor writes a separate source map and assets below
   /home/yashturkar/Workspace/spear/cpp/unreal_projects/SpearSim/Content/SPEAR/Scenes/Generated.
   Inspect the local overlay in /mnt/share/local/eph/clid-sim-dataset/world-studio/registry.json.
   The source environment ledger and packaged games stay unchanged.
3. The worker reopens the map, checks fixed poses and builds the collision
   survey and RGB-D cloud. Planning excludes the basin, a 0.5 m edge buffer
   and surfaces away from the designed floor. The loop points must be near
   the same measured navigable region.
4. The world job hands off to a separate proposal job with a budget of 30
   candidates, 60 s at 10 Hz. Up to five unique routes receive native checks.
   The review goal is three validated routes. Inspect the 3D playback and
   lighting before approval. Only a human can approve and start a batch.

Build inputs, hashes, logs, previews and reports live under
/mnt/share/local/eph/clid-sim-dataset/world-studio/worlds.
The queue lives in /mnt/share/local/eph/clid-sim-dataset/route-studio/studio.sqlite3.
Use **Resume** or `world resume JOB_ID` for failed or interrupted jobs.
If the editor left an incomplete map without a build receipt, inspect
the build log and package before retrying. The builder refuses to overwrite it.
A changed generator or asset requires a fresh preview and revision.
