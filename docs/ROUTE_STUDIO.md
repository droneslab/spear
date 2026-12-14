<!-- Copyright (c) 2025 The SPEAR Development Team -->
<!-- Copyright (c) 2022 Intel -->

# Route Studio

Route Studio discovers measured ground and RGB-D surveys, proposes routes,
and runs approved batches. The operator starts production explicitly.
The current machine has saved surveys for Sewer, Cafeteria 500sqft v2 and
Home Interior. Open **Settings** for a live registry and disk summary.

From an SSH session on this machine, start the application:

```bash
spear sequence studio
```

`spear` is the existing alias for
`/home/yashturkar/Workspace/spear/tools/spear-run`. Use that full executable path
in a noninteractive SSH command. For example:

```bash
ssh yashturkar@100.90.92.76 '/home/yashturkar/Workspace/spear/tools/spear-run sequence studio'
```

The command starts or reuses durable tmux web and worker sessions and
prints the verified URL. The current endpoint is
[http://100.90.92.76:8782/](http://100.90.92.76:8782/); the command discovers the
Tailscale IPv4 address and chooses an available port when needed. It survives
SSH logout. Open **Plan** to select a map and generate routes, or use the
following optional commands. Each queues a separate job. Wait for the map
to finish before proposing routes.

```bash
spear sequence build-map sewer
spear sequence propose sewer --motion-profile slam
```

The optional `spear sequence preview-route --route FILE` command renders an
MP4 in Unreal. Replace `FILE` with an absolute route JSON path or a Studio
route ID. The **Review** tab uses saved 3D points and does not need that job.

## Operating commands

Run from SSH. A plain start reuses existing sessions. A restart checks for
active and queued jobs before stopping Studio. Pause or finish those first.

```bash
/home/yashturkar/Workspace/spear/tools/spear-run sequence studio
/home/yashturkar/Workspace/spear/tools/spear-run sequence studio status
/home/yashturkar/Workspace/spear/tools/spear-run sequence studio doctor
/home/yashturkar/Workspace/spear/tools/spear-run sequence studio backup
/home/yashturkar/Workspace/spear/tools/spear-run sequence studio restart
/home/yashturkar/Workspace/spear/tools/spear-run sequence studio stop
```

On a fresh installation, follow [Getting started](getting_started.md) and
the [capture prerequisites](COMPONENT_SEQUENCES.md). Install the web
dependencies in the same environment as SPEAR:

```bash
/home/yashturkar/miniconda3/envs/spear-env/bin/python -m pip install -r /home/yashturkar/Workspace/spear/examples/flashlight/route_studio/requirements.txt
```

The local setup also uses tmux, Tailscale, the project's source Unreal
Editor build, the calibrated rig and the shared renderer at
`/home/yashturkar/Workspace/VSLAM-LAB/Utilities/clid_renderer.py`.
Doctor reports storage, GPU, calibration, the UE editor and its compile response,
the database check and registered source packages. Backup uses SQLite's backup
API and checks the resulting database. Studio backs up before the initial
schema migration and on the first start of the day under
`/mnt/share/local/eph/clid-sim-dataset/route-studio/backups/`.
A database backup alone does not contain route JSON, maps or captured pixels.
Stop Studio and preserve the current files before restoring a database backup
together with its matching data directories.

## Preparing another environment

Register an installed local map using its unique alias, display name, local
package path and Unreal /Game path in
`/home/yashturkar/Workspace/spear/docs/environment_ledger.json`.
Follow the existing entries and restart Studio for registry changes.
Choose the environment in Plan. **Build map** creates the collision survey,
connection graph and tiled point cloud. **Load cached** verifies and reuses
a saved survey with matching source map and calibration. **Rebuild** makes
another revision, preserving earlier routes and decisions. Rebuild after
changes to dependent assets even when the top-level map file is unchanged.
For example:

```bash
/home/yashturkar/Workspace/spear/tools/spear-run sequence build-map home_interior
/home/yashturkar/Workspace/spear/tools/spear-run sequence build-map home_interior --force
```

The worker compiles a small local collision helper using the existing Linux
SpearSimEditor build and UE toolchain. It loads the registered world in PIE,
checks identity, discovers colliding actor bounds, scans 10 cm columns, and
sweeps support links. The 3D survey samples six calibrated views at stations
spaced about 2 m apart. Capture checkpoints and completed scan strips can
be reused by resuming that same job. An interrupted fusion restarts from
the saved observations. Outputs are registered only after the cloud is complete.
Use Jobs to inspect errors and resume. The default scan limit is 8 million
columns and 3,600 seconds, with a 30-million-cell display allocation limit.
This covers loaded static collision geometry. Unloaded streaming areas,
very large worlds, missing collision and unusual geometry need individual
verification. A map can be too small for a full minute of smooth motion.

## Decisions and manual restart

Open [Decisions](http://100.90.92.76:8782/?view=decisions) to filter the review
ledger or export JSON. An optional note can be entered beside Approve and
Reject. Each action records UTC, environment, map, route ID, version, SHA-256,
document path and the validation snapshot. Rejecting a previously approved
route preserves its approval in history. Route links open the current version.
The database records the source as Route Studio and has no reviewer login.
The ledger is the append-only decisions table in
`/mnt/share/local/eph/clid-sim-dataset/route-studio/studio.sqlite3`.
Use the JSON download or SQLite's backup command for a portable copy.

Startup is manual. After reboot, wait for the local dataset volume and
Tailscale, then run the same SSH command above. Running it again reuses
existing tmux sessions and starts any missing session. To check both:

```bash
tmux list-sessions
cat /mnt/share/local/eph/clid-sim-dataset/route-studio/endpoint.json
```

The web session serves the UI and API. The worker picks up queued jobs
and can reattach to or resume a previously started collection after
checking its approval. Interrupted non-collection jobs need a retry.
Paused collections wait for Resume. Approval alone never schedules a capture.
Web logs are in
`/mnt/share/local/eph/clid-sim-dataset/route-studio/logs/spear-route-studio-web.log`
and worker logs are in
`/mnt/share/local/eph/clid-sim-dataset/route-studio/logs/spear-route-studio-worker.log`.

## Prepare a route video

Select a validated route in **Map + 3D**. **Route video** opens its saved
preview or offers **Prepare**. Only Prepare queues work. New route videos are 900 × 600.
They use the 960 × 600 calibrated preview camera at 50% light with 30 pixels
cropped from each side. Matching audited sequences reuse their downsampled
left-eye references with the same crop. Stop preserves completed frames for reuse. The worker checks
for a stop between capture steps. The player downloads the completed video
before enabling Play. The older 960 × 600 previews remain playable and are
labelled with their size. The main Play button and timeline control both views. Close the video panel to play just the survey.

## Render a still

In **Map + 3D**, use the Inside camera and click **Render view** to
open the optional still panel. Playback pauses at the current pose.
Moving the survey camera leaves the still unchanged until **Render again**.
Closing the panel leaves submitted work in Jobs. On narrower screens
the panel appears below the map and survey.

Each request uses the calibrated stereo capture pipeline for one frozen
pose with the flashlight fixed at 50% (1,700 cd), eight samples and
1920 × 1200 left-eye output. Lighting warmup frames are discarded. The
PNG uses independent automatic display exposure and highlight compression.
The calibrated lens has a different field of view from the survey canvas.
A free-flight render does not validate a route or start a collection.

Unreal is shared with the collection queue. After a render the worker keeps
the scene loaded for up to 90 seconds, yielding to other native jobs.
Repeated requests for the same map, calibration, recipe and pose reuse the
saved PNG. Images and timing receipts live under
/mnt/share/local/eph/clid-sim-dataset/route-studio/stills.

## Explore Sewer in 3D

On landscape screens at least 1,100 CSS pixels wide, **Expand workspace**
hides the route list and setup rows. **Restore workspace** brings them back.
Adjust **Map width** to change the split. Fitted views follow the available
space until you manually pan or zoom.

Use **Map + 3D** in Plan to keep the route list, map and 3D survey together.
The cyan dot tracks the 3D camera on the floor map. Its white arrow shows
the horizontal viewing direction. **Center camera** pans the map to the camera
without moving it or changing zoom. The dot shows the camera projected onto
the map, including when flying above or below a walkable surface.
**Replay beside map** opens this layout for the inspected route. Select
another route to switch both panes. Scrub below the cloud to move the map
marker. Drag in the cloud for free flight and choose **Follow route** to
return to the current frame. The Map width slider adjusts the desktop split.
Narrow screens stack the two views. Open a shared route with
`?view=split&route=ROUTE_ID` on the Studio URL.

Open [Plan with 3D](http://100.90.92.76:8782/?view=split) and expand **3D controls**. The viewer reads a saved point cloud in the browser using
WebGL 2. Free flight works without a route and without Unreal running.

- Drag to look, scroll to move, or use WASD and Q/E. Hold Shift for faster flight.
- In fullscreen, click a navigator location to jump to the nearest surveyed viewpoint.
  The initial direction favors open space measured by the depth camera.
- Orbit and Top show the full cloud. Right drag pans. Use Height filter or Cut above
  to reveal hidden structures. The level selector clips by world height, so it
  can show nearby surfaces from adjacent levels. Height color runs from blue
  at low elevations through green to amber at high elevations.
- Choose a route from Free flight to preview its saved poses. Play or scrub
  the timeline. Manual motion returns to free flight. Review uses the same
  cloud for validation and approval. Native MP4 generation remains a CLI option.

The cloud uses calibrated left-camera RGB and optical-axis depth at 960 × 600.
Each station covers six headings with alternating pitch at 50% beacon power.
The capture saves every fourth pixel along each axis. It retains depths from
0.2 to 14 m, converts them to millimetres and records the camera pose.
Each view has its own display exposure. Colors include the moving flashlight,
so the same surface may have different brightness from different views.
Fusion removes depth discontinuities, unprojects using the lens calibration,
and averages observed positions and colors in 4 cm voxels. Browser tiles use
16 cm samples at a distance and 4 cm detail nearby. Holes and partial surfaces
are expected. The planner and native collision checks still use the measured
floor map and Unreal. The viewer uses the simulator's known poses and does
not estimate a SLAM trajectory.

Survey observations, metadata and display tiles are under
`/mnt/share/local/eph/clid-sim-dataset/route-studio/clouds/1be2be1c8fa1f54756ab/`.
The recorded commands are in
`/mnt/share/local/eph/clid-sim-dataset/route-studio/clouds/1be2be1c8fa1f54756ab/run.txt`.

## Review and collect

Select Sewer and use **Generate candidates** in Plan. The planner searches connected ground across the full survey.
Click a numbered route
to inspect it. Check two cards and choose **Compare 2** for motion, coverage
and scout metrics. **Run history** lists previous attempts and rejections.

**Review** opens the selected route with a synchronized map, player and motion
chart. On desktop, use Map width to resize the split. **Collect** lists approved
routes, sequence outputs, free disk space and audit status. **Jobs** opens
activity and available logs from any view. Time estimates cover only the
current stage when enough progress has been recorded.

1. Select the environment. Optional display filters show occupancy,
   floor height and additional clearance.
2. Generate candidates, optionally placing a start/heading and ordered
   waypoints. Defaults: 30 candidates, five shortlisted, 60 seconds at 10 Hz,
   camera 1 m above the floor.
3. Review the synchronized 3D survey, map and motion plots. Shortlisted routes
   automatically queue native collision and motion checks. Use **Validate** for
   other candidates. The map remains usable without a cloud.
4. **Approve route** saves a decision against the validated version. Approval
   does not start any processing. Reject records the decision and removes
   the route from the default list.
5. In [Collect](http://100.90.92.76:8782/?view=collect), select any number of
   approved routes and press **Start collection**. Inspect the pose count and
   estimated disk use first. The estimate uses the original 73 GiB Sewer run
   per 600 poses. Actual storage varies. The collector reserves 500 GiB free.
6. Selected jobs run in the displayed approval order. Each sequence has its
   own managed tmux session and independent audit. Collect shows the session,
   output path and saved position count. Jobs offers logs, pause and resume.
   A paused or failed sequence holds later jobs in that batch until resumed.
7. In [Sequences](http://100.90.92.76:8782/?view=sequences), open a completed
   sequence, click its trajectory or scrub the timeline. Relight either eye or
   both at any of the 50 scheduled light/exposure pairs at 12 dB. Compare to
   the saved reference or inspect metric depth, validity and normals. The
   server checks the audit against the manifest and checks accessed artifacts.
   RGB is displayed at 960 × 600 per eye with fixed gamma 1/2.2. Playback is
   limited by decoding and reconstruction time. No Unreal session is needed.

### Review and inspection

In Review, click a native scout thumbnail to jump to that pose. J/K navigate,
S skips, Space plays or pauses, arrows step, F fits and A/R record approval or
rejection. Keep focus outside input fields and the 3D camera for shortcuts.
Auto-advance is optional. Reconsider returns a rejected route to review
without deleting its decision. Decisions can be searched and exported.

Use **Pin settings for comparison** in Sequences and then adjust light or
exposure. Top is current, bottom is pinned. Native uses original resolution
for the regular image views. Save PNG exports a display image, not sensor RAW.
Trajectory CSV contains UE XYZ in metres, angles in degrees and timestamps in ns.
The sweep contact sheet samples coefficients for all 50 settings. A, F and A + F
show ambient, full flashlight contribution and full light respectively.
Exposure applies before Bayer display. Negative F clips only for display.
Choose R, G1, G2 or B to inspect individual planes. C1 and C2 use signed
linear colors with a fixed scale per amplification setting. Blue is negative,
orange positive. Use individual channels to avoid cancellation in the mean. **Measure frame**
computes native RAW statistics, a sampled response curve and depth histogram
for the selected eye (left in stereo). Direct and error views and PSNR/SSIM
require a corresponding saved reference or linear anchor. Error color clips
at 255 DN. Playback is on demand, with bounded caching and one-frame lookahead.

### Route reuse and settings

The optional settings file on this machine is
`/mnt/share/local/eph/clid-sim-dataset/route-studio/studio.json`.
| Setting | Purpose |
| --- | --- |
| `server` | Tailscale host and preferred port, normally 8782 |
| `planner` | Motion limits, duration, sample rate, candidate attempts and shortlist count |
| `survey` | Native scan timeout and maximum column count |
| `deduplication` | Match distance, overlap fraction and reverse-path policy |
| `collection` | Quality profile, free disk reserve and manual start |
| `sequence_root` | Absolute local output directory |
| `imports` | Previously audited captures. Set `hidden` to `true` on an import to keep only its path ledger entry |

Older flat threshold keys remain readable. Restart after changing server
settings and refresh the browser to pick up new form defaults.
Each imported capture supplies an id, name, absolute path and audit path.
The original Sewer dataset is already registered. Preserve its entry when
editing thresholds. If the source map or rig changes, regenerate routes
from a current survey before approving them.

Leave Random seed blank for fresh proposals. The job records its seed.
Studio resamples world XYZ every 20 cm or less. By default a match requires
at least 85% of both paths to fall within 0.5 m of the other in the same
environment. Reverse travel counts. Crossing paths and paths on separate
decks can remain distinct. This is a geometric heuristic.
Generation checks all saved routes including rejections and imported captures,
then the survivors of the current run. Starting a batch checks the selection
against itself, reserved jobs and collected sequences in one transaction.
Use **Path ledger** in Collect to see historical matches and export JSON.
The underlying ledger is `/mnt/share/local/eph/clid-sim-dataset/route-studio/studio.sqlite3`.
Keep the route documents with it. Historical matches remain available.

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

The optional command-line video preview is the calibrated left camera cropped to **900 × 600**, rendered
at every route pose: 600 frames at **10 Hz** for a default route, with **50%
light**. It applies a temporally smoothed display auto exposure, with a 0.8 s
time constant, recording per-frame exposure. This display exposure is
independent of production settings. Custom routes use their own sample rate.
Production retains **1920 × 1200** stereo and the existing quality recipe,
including 8 samples and 2× rendering. Renderer-derived RGGB is synthetic,
not native sensor RAW.

## Map coverage and jobs

Open [the full Sewer survey](http://100.90.92.76:8782/?map=1be2be1c8fa1f54756ab)
for the combined view. The ten height bands are optional display filters.
Changing the height filter in 3D preserves the camera position and direction.
The map pins constrain horizontal coordinates. Where floors overlap, every
region containing all pins is eligible. To target one region, open [the diagnostic](http://100.90.92.76:8782/?view=floors), choose a connected surface and check **Limit to the highlighted
region** in the generation settings. Older routes open their saved revision.

The full Sewer survey includes a separate navigation graph built from native
10 cm samples and swept links before slicing by height. The planner can
follow steps and slopes with up to 20 cm support change per adjacent sample.
It skips ambiguous stacked edges. Each route stays on one connected surface,
with elevation fitted and checked in 3D. Collision geometry can include roofs
and inaccessible scenery. Inspect the point cloud replay and scout evidence
before approval. The region preference uses prior interior scene locations.
Other maps without a network file use the earlier grid planner.
Whole environment shows the union of mapped support. Floor height and
clearance use the highest mapped support per XY. The grid values are 0 for
unknown, 1 for a free rig center, and 2 for blocked. Clearance is estimated
extra room beyond the calibrated 46.48 cm sphere. Use the height filter for
stacked areas. In Plan, click and drag to place a start and heading. Click
waypoints in order. Drag a pin to move it, right-click to delete, or Undo.
Coverage shows route density in 1 m XY cells, including projected overlaps.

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
| New collection outputs | `/mnt/share/local/eph/clid-sim-dataset/sequences/batch-BATCH_ID/NNN-ROUTE_ID/` |

Uppercase names are generated identifiers. Default tmux sessions are
`spear-route-studio-web` and `spear-route-studio-worker`. Environment IDs are
`sewer`, `museum` and `shopping_mall_scene` (Mall in the UI). Successful job
submission does not establish runtime acceptance; inspect terminal status,
validation and preview. See
[component sequence details](COMPONENT_SEQUENCES.md) for the production data
contract and standalone collection commands.
