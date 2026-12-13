<!--
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
-->

# Route Studio implementation — 2026-12-12

## Authorization and baseline

User requested a local checkpoint followed by the accepted smooth-route and web
review plan, with focused checks and no added engineering scope. Local commit
`423f9e2f` saves previous collection/performance work. Existing untracked Raanak
binary assets were excluded. No push. New Studio implementation remains in the
working tree. Historical L1 snapshot is in the rollout run directory below.

## Implemented behavior

- Native layered 10 cm collision maps expand through 1 m tiles beyond the old
  sparse Sewer support seeds. Unqueried cells remain blocked for planning.
  Sphere clearance is included once; map versions bind source/rig/query hashes.
- Continuous forward steering uses occupancy and swept adjacency, bounded
  curvature and acceleration, optional start/heading/ordered waypoint pins.
  Defaults are 30 candidates, shortlist5, 60 s at10 Hz. Native floor projection
  checks every final pose/segment and rechecks all six motion limits, no pivots,
  reverse or stationary padding. Version changes clear approval and preview.
- Twelve calibrated RGB/depth scouts per validated route supply texture,
  corner features and depth relief. Depth/parallax ranking is explicitly a depth
  relief proxy; sparse inter-scout optical flow is only diagnostic.
- SQLite catalog, separate offline planner process, one native worker, FastAPI
  and plain Canvas UI use local Lightning theme assets. The UI has map layers,
  all route states, metrics, pins, synchronized video/plots, explicit approval,
  and queue/pause/resume controls. Preview is optional for approval.
- Preview captures left960×600 at every pose with fixed light50% by default.
  Log exposure targets60th-percentile luminance0.18, clamps EV to[-8,8], smooths
  with time constant0.8 s, then uses Reinhard display mapping and gamma1/2.2.
  Exposure metadata is saved. This is independent display processing, not
  production RAW modification or certified radiometry.
- The existing quality collector and independent audit are reused unchanged.
  Previews take priority between completed sequences; capture is not preempted.
  Queueing requires explicit approval bound to current route/map/rig identity.

## Runtime handles and checks

Current URL: http://100.90.92.76:8782/ . Tailscale IPv4 verified with
`tailscale ip -4`. Durable tmux sessions:
`spear-route-studio-web`, `spear-route-studio-worker`, and bounded initial
`spear-route-studio-rollout` preparation script. Existing8781/8504 preserved.

State root: `/mnt/share/local/eph/clid-sim-dataset/route-studio/`.
Initial rollout commands, budget, logs, receipt and historical L1:
`/mnt/share/local/eph/clid-sim-dataset/route-studio/runs/20261212-sewer-rollout/`.
`prepare_sewer.py` waits for native map job, restarts only its own Studio services
at the idle boundary, imports the original route as unapproved comparison,
proposes30 seed42 routes, validates the shortlist and renders one preview.
It never approves or starts production collection. Default native map budget is
120,000 cells/1,200 s; partial coverage is labeled honestly.

Focused mapping, planner, CLI, approval/version/queue tests and existing launcher
regressions pass. Real Chromium checks cover desktop/mobile layout and API
loading; interaction fixtures created no actual approvals/jobs. Evidence:
`/tmp/route-studio-ui-check/interaction-results.json`.
At23:08 UTC native Sewer map build is still running; final native proposal,
validation, preview and actual browser results must be appended after completion.
No production collection has been run through this new UI.

First native map completed at the1,200s budget: one440×160 layer,33,683 rig-clear
cells (336.83m²), explicitly partial coverage. Cache:
`/mnt/share/local/eph/clid-sim-dataset/route-studio/maps/sewer/2f7a87ccf9d1d1746706/`.
All30 seed42 geometric proposals succeeded. Native final checks rejected the
first shortlist because independently snapped grating support hits caused
vertical camera jumps, breaking full3D speed/acceleration despite smoothXY.
The corrective implementation fits a bounded smooth support-height profile,
resweeps the fitted route and retains all motion limits. Nominal1m height and
per-pose measured support/actual relative height are distinct recorded fields.
The retry passed for all five routes:600 support probes, bounded fitted heights,
600 final native support/rig sweeps and599 connecting segments each, followed by
12 scouts per route. First route has12/12 observable samples, full3D speed
0.199996–0.375636m/s, peakacceleration0.298500m/s², yaw15°/s, yawacceleration10°/s²,
no stationary/reverse samples, maxmeasuredsupportdeviation0.068691m. Route:
`/mnt/share/local/eph/clid-sim-dataset/route-studio/routes/route-c9d1d19f59b5/af323008e4528e62408146794f75b82a85dd1f67d900cdceba053e4048d49523.json`.
Native gates use the existing1e-3 numerical tolerance; fourthroute maxspeed is
0.50004492m/s. No physical limit was changed to pass terrain jitter.

Completed preview path:
`/mnt/share/local/eph/clid-sim-dataset/route-studio/previews/aeb9338661874e17c6d7a5702db2469c8d6dcd8714f867197b21418f22cf24c3/preview.mp4`.
Independent OpenCV container/readback confirms600frames,960×600,10Hz; first,
middle and final frames decode. The root agent viewed all three. Actual Chromium
read-only acceptance passed route queryselection, all31rows (30new+original),
all three native map layers,60s video, frame301/30s seek, visible image and
synchronized map marker, with zeroJS/HTTP/asset errors or POSTs. Durable evidence:
`/mnt/share/local/eph/clid-sim-dataset/route-studio/runs/20261212-sewer-rollout/browser/actual-native-preview-result.json`
and `actual-native-preview.png` in the same directory. Userreview and route
approval remain separate; none was recorded. Zero collection jobs were created.

Worker was restarted only at the verified idle boundary after the rollout to
load final progress handling. Web8782 stays live; previous8781/8504 returned200.
Final focused API guards, planner height cases, launcher/CLI tests and syntax
checks passed. Museum/Mall native runtime and production capture through the
new UI were intentionally not run. Existing collector/audit evidence remains
the baseline for that integration. Approved collection jobs preserve their
review/validation record in `route-studio-review.json` in the job directory and
copy it alongside the completed dataset, separately from pixel artifact audit.

## Preservation and next action

Museum/Mall idle; prior600-pose Sewer and300-scene campaign remain untouched.
Synthetic RGGB, geometry support, technical validity and user visual approval
are separate claims. No speed or quality target was forced. Inspect terminal
rollout receipt, native failures if any, one complete preview and the actual
browser before reporting Studio runtime readiness. See
`/home/yashturkar/Workspace/spear/docs/ROUTE_STUDIO.md` for user commands.

## 2026-12-13 UTC · Sewer survey

The original 90 seeds were clustered in 6 × 7 m. That map timed out with
47 pending tiles and covered a single corridor. The earlier 33,683 cell
count in this note should read 33,738 according to the saved manifest.
The earlier camera preview still selects that original map.

The replacement uses a native PIE sweep over the 160 × 136 m Sewer footprint.
The null renderer failed during startup. An editor-only trial missed a ceiling
at X −20 m, Y −70 m and was discarded. In PIE the corresponding column hit
the 2.306 m floor and overhead geometry. The finished scan queried 2,178,961
columns at 10 cm spacing. Downward visibility rays continue 5 cm below each
hit. Surface normal Z must be at least 0.7. The scan uses a 46.48 cm sphere
at 1 m height and sweeps adjacent centers within 20 cm of elevation.
The display keeps enclosed surfaces and openings on mostly enclosed components,
favoring larger connected surfaces where they overlap in a height band.
These are ten display bands, not architectural floor IDs. The 571,276 free
layer cells project onto 3,810.28 m² counting overlapping XY once. All 120
published scene floor positions had support within 20 cm, with 25 nearest
supports blocked for the moving rig. Individual routes still need native checks.

Map /mnt/share/local/eph/clid-sim-dataset/route-studio/maps/sewer/1be2be1c8fa1f54756ab/
Native source, compile and run commands, reference data, scan, packing script
and browser screenshots /mnt/share/local/eph/clid-sim-dataset/route-studio/runs/sewer-wide-20261213/
The default Studio map job reuses the local survey while map and rig hashes match.
This scan is a local artifact. Regenerating from scratch requires the recorded
native workflow. Browser checked overview and bands 1, 3 and 8. No route jobs,
approvals, or collections were requested for this survey.

## 2026-12-13 UTC · Generation reporting

User run propose-b630f3fad322 on survey layer 3 returned 25 of 30 candidates.
Four paths were too short and one had no feasible steering continuation.
The old queue read completed/total while generation reported attempted/candidates.
The viewer now shows the latest map-specific run above the map with a link
to its layer, shortlist links, grouped rejection reasons and validation progress.
Read-only Chromium confirmed live support progress advanced from 448 to 512
of 600, the layer opened 25 candidates and the report fit a 390 px viewport.
No jobs were submitted or restarted. Validation was still running at inspection.

## 2026-12-13 UTC · Plan, Review and Collect

The five checks for propose-b630f3fad322 completed successfully. Changed the
live viewer to use mode navigation, a collapsible numbered library, comparison
of two checked routes, generation settings and history drawers, per-route
approval explanations, synchronized resizable review, and collection storage,
audit and job details. Job timing starts at claim. ETA estimates the active
stage from observed progress and excludes resumed captures. Full exposure
metadata stays at the preview endpoint. The jobs drawer reads bounded log
tails for planner and managed collection jobs. Native checks and previews
have status records. No production job was launched.

Reused 8782. Read-only browser checks on desktop and mobile covered comparison,
history, job details, storage and a real video seek to 30 s / frame 301.
Confirmed an unvalidated route disabled approval with a reason, and a validated
route enabled it. A browser fixture checked in-progress generation ETA.
Five queue/approval API tests passed. Browser evidence under
/mnt/share/local/eph/clid-sim-dataset/route-studio/runs/sewer-wide-20261213/
in ux.cjs, check.cjs and plan/review/mobile/collect PNGs.
