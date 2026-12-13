<!-- Copyright (c) 2025 The SPEAR Development Team -->
<!-- Copyright (c) 2022 Intel -->

# Route Studio

Route Studio builds a measured floor map, proposes continuously steered camera
routes, and lets you review, approve and queue their collection. Sewer, Museum
and Mall are supported; the initial runtime work is Sewer only. Existing
datasets and the paused Museum/Mall campaign are preserved.

From an SSH session on this machine, run:

```bash
spear sequence studio
spear sequence build-map sewer
spear sequence propose sewer --motion-profile slam
spear sequence preview-route --route FILE
```

`spear` is the existing alias for
`/home/yashturkar/Workspace/spear/tools/spear-run`. Use that full executable path
in a noninteractive SSH command. For example:

```bash
ssh yashturkar@100.90.92.76 '/home/yashturkar/Workspace/spear/tools/spear-run sequence studio'
```

The first command starts or reuses durable tmux web and worker sessions and
prints the verified URL. The current endpoint is
[http://100.90.92.76:8782/](http://100.90.92.76:8782/); the command discovers the
Tailscale IPv4 address and chooses an available port when needed. It survives
SSH logout. Other commands enqueue jobs and return; wait for map completion
before proposing. `FILE` is the full route JSON path from Studio provenance,
or a Studio route ID. Imports still need native validation and approval.

## Review and collect

Use **Plan** to choose a layer and generate routes. Click a numbered route
to inspect it. Check two cards and choose **Compare 2** for motion, coverage
and scout metrics. **Run history** lists previous attempts and rejections.

**Review** opens the selected route with a synchronized map, player and motion
chart. On desktop, use Map width to resize the split. **Collect** lists approved
routes, sequence outputs, free disk space and audit status. **Jobs** opens
activity and available logs from any view. Time estimates cover only the
current stage when enough progress has been recorded.

1. Select the environment, map revision and floor layer. Inspect occupancy,
   floor height and additional clearance.
2. Generate candidates, optionally placing a start/heading and ordered
   waypoints. Defaults: 30 candidates, five shortlisted, 60 seconds at 10 Hz,
   camera 1 m above the floor.
3. Inspect the path and motion plots. Shortlisted routes automatically queue
   native validation. **Validate natively** retries it; **Render preview**
   queues missing validation before the movie.
4. Optionally review the movie, then explicitly select **Approve route**. Approval requires
   passing native validation for the exact route hash and current map/rig.
   Floor projection can create a new version, clearing approval and preview.
5. Select **Queue sequence** or **Queue approved**. Collection uses the existing
   `quality` profile, saved checkpoints and independent artifact audit.
   Duplicate requests are rejected; rejection cancels pending captures.

The SLAM profile uses forward continuous motion. Its default limits are:

| Quantity | Default |
| --- | --- |
| Moving speed | 0.2–0.5 m/s |
| Maximum yaw rate | 15 °/s |
| Maximum yaw acceleration | 10 °/s² |
| Maximum linear acceleration | 0.3 m/s² |
| Minimum turn radius | 0.8 m |
| Preferred turn radius | 2 m |

The preferred radius influences ranking. Both proposal checks and native
validation enforce the six hard limits: minimum/maximum speed, yaw rate, yaw
acceleration, linear acceleration and minimum turn radius. The planner rejects
stationary, reverse and pivot motion. Native validation sweeps every final
supported pose and connecting segment, then checks the motion limits and
stationary/reverse gates after floor projection. Visual scouting records
texture, features and depth relief. The depth/parallax score is a proxy;
sparse scout flow is diagnostic, not a SLAM evaluation.

Camera height is nominal above a smooth support profile. Individual grating
hits can vary by several centimetres, so the validator fits a low-frequency
height profile within the existing 20 cm native support tolerance, then sweeps
the fitted poses and checks full 3D speed/acceleration. It rejects a fit that
violates the support or motion limits. Each saved pose records the native
support height and its actual camera height above that support; the route
records the filter and maximum deviation.

The default preview is the calibrated left camera at **960 × 600**, rendered
at every route pose: 600 frames at **10 Hz** for a default route, with **50%
light**. It applies a temporally smoothed display auto exposure, with a 0.8 s
time constant, recording per-frame exposure. This display exposure is
independent of production settings. Custom routes use their own sample rate.
Production retains **1920 × 1200** stereo and the existing quality recipe,
including 8 samples and 2× rendering. Renderer-derived RGGB is synthetic,
not native sensor RAW.

## Map coverage and jobs

Open [the full Sewer survey](http://100.90.92.76:8782/?map=1be2be1c8fa1f54756ab)
for the combined view. Choose a height band under Floor layer before placing
pins. The 1 to 3.5 m layer includes the original corridor and the main loop.
The ten bands separate overlapping surfaces by world elevation. A path stays
within one band. Older routes open the map they were planned on.
The default Sewer build reuses the local survey with matching map and rig.
The separate bounded mapper below applies when there is no matching survey.

Maps use 10 cm cells and expand through 1 m tiles, with default limits of
120,000 queried fine cells and 20 minutes. Old Sewer support coordinates are
seeds for fresh queries. Occupancy values are **0 unknown**, **1 rig-center
free** and **2 queried blocked**. Unknown includes unvisited or budget-limited
space and is never assumed traversable. Partial maps do not establish complete
coverage.

Free cells already include the calibrated **46.48 cm** rig sphere. Do not
inflate them again. Adjacent cells require native swept-edge evidence and
floor steps no greater than 20 cm. Downward support uses a central ray with a
10 cm sphere fallback for grating. Connected layers retain actual floor
heights; additional clearance is a conservative grid estimate beyond the rig
sphere, with unknown treated as an obstacle.

Map coordinates are Unreal world **metres**: `origin_xy_m` is the **centre** of
row 0, column 0; columns increase +X and rows increase +Y. Arrays have shape
`[layer, row, column]`. Route JSON stores Unreal locations in **centimetres**;
the Studio displays them in metres.

One native job runs at a time. Ready previews precede validation, mapping and
pending collection, after their own validation completes. They run between
sequences without preempting capture. Proposals can run separately without
Unreal. **Pause** stops after a saved position or sequence; **Resume** continues
the checkpoint. A position pause does not complete a partial sequence. Pending
jobs can be cancelled. Existing Unreal processes block native startup;
unrelated services are preserved.

All Studio state is local under
`/mnt/share/local/eph/clid-sim-dataset/route-studio/`:

| Artifact | Absolute path or path template |
| --- | --- |
| Endpoint and sessions | `/mnt/share/local/eph/clid-sim-dataset/route-studio/endpoint.json` |
| Job/route catalog | `/mnt/share/local/eph/clid-sim-dataset/route-studio/studio.sqlite3` |
| Versioned map, grid and layer PNGs | `/mnt/share/local/eph/clid-sim-dataset/route-studio/maps/ENVIRONMENT/MAP_ID/` |
| Immutable route versions | `/mnt/share/local/eph/clid-sim-dataset/route-studio/routes/ROUTE_ID/ROUTE_SHA256.json` |
| Native validation receipt | `/mnt/share/local/eph/clid-sim-dataset/route-studio/validations/ROUTE_ID.json` |
| Preview movie and exposure metadata | `/mnt/share/local/eph/clid-sim-dataset/route-studio/previews/CACHE_KEY/preview.mp4` and `preview.json` |
| Worker and job logs | `/mnt/share/local/eph/clid-sim-dataset/route-studio/logs/` |
| New approved collections | `/mnt/share/local/eph/clid-sim-dataset/sequences/studio-ROUTE_ID-SUFFIX/` |

Uppercase names are generated identifiers. Default tmux sessions are
`spear-route-studio-web` and `spear-route-studio-worker`. Environment IDs are
`sewer`, `museum` and `shopping_mall_scene` (Mall in the UI). Successful job
submission does not establish runtime acceptance; inspect terminal status,
validation and preview. See
[component sequence details](COMPONENT_SEQUENCES.md) for the production data
contract and standalone collection commands.
