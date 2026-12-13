<!-- Copyright (c) 2025 The SPEAR Development Team -->
<!-- Copyright (c) 2022 Intel -->

# Route proposals and component sequences

For the browser workflow, start [Route Studio](ROUTE_STUDIO.md) with
`/home/yashturkar/Workspace/spear/tools/spear-run sequence studio`.
Studio records versioned decisions and starts production only when the operator
selects approved routes in **Collect** and starts a batch. Use
`spear sequence propose sewer --motion-profile slam` to enqueue a connected
route search on a saved Studio survey.

The commands below use the standalone file workflow. The `spear` shell alias
runs `/home/yashturkar/Workspace/spear/tools/spear-run`. Without
`--motion-profile slam`, the proposer writes to the specified directory.
Direct `collect-components` commands launch capture without going through
Studio's decision ledger or batch duplicate checks. See the
[two-pose acceptance record](agent_harness/notes/2026-12-13-studio-v1.md)
for the tested configuration and scope.

Use the existing `spear-env` capture installation. Additional dependencies are
`mcap`, `mcap-ros2-support`, `scikit-image` (the shared renderer imports MCAP
helpers even though these exports need no bag). They were installed in spear-env.

Propose one exploration route (this command launches Unreal):

```bash
spear sequence propose sewer --count 1 --output-dir /mnt/share/local/eph/clid-sim-dataset/sequences/routes/sewer-proposal-001
```

Defaults: 60 seconds, 10 Hz, 0.5 m/s, 1 m height, seed0, four candidates per route,
600-second proposal query budget. Override with `--duration`, `--fps`, `--speed`,
`--height`, `--seed`, `--candidates`, `--timeout`. Candidate selection favours new
metre-scale cells then observable content. Safe navigation is preferred; the
fallback probes supported floors and sweeps graph edges. Smoothing is rechecked,
turns above60 degrees/s are rejected, and routes are not silently shortened.
Optional inspection: open the generated index.html; its previews and world-XY
trace require no JavaScript. To inspect remotely, explicitly serve that proposal
directory on an available Tailscale port. The orange marker is the start.

Print a non-capturing plan:

```bash
spear sequence plan-components --route /mnt/share/local/eph/clid-sim-dataset/sequences/routes/sewer-proposal-001/route-000.json --output-dir /mnt/share/local/eph/clid-sim-dataset/sequences/captures/sewer-001
```

Collect that exact route (explicitly launches Unreal):

```bash
spear sequence collect-components --route /mnt/share/local/eph/clid-sim-dataset/sequences/routes/sewer-proposal-001/route-000.json --output-dir /mnt/share/local/eph/clid-sim-dataset/sequences/captures/sewer-001
```

Use `spear sequence resume-components` with identical route/output arguments after interruption. A completed resume
verifies payloads without opening Unreal. `--route` accepts an explicit list;
multiple routes produce one child directory per route filename (use distinct
filenames). The collector never plans or replaces routes. `spear sequence audit-components --output-dir` fully
checks recorded artifact hashes; `spear sequence component-status --output-dir` only reads progress.

Direct pipeline per-invocation limits: `--max-seconds 7200`, `--max-bytes 107374182400`,
`--minimum-free-bytes 536870912000`. Set these explicitly for longer routes.
A host lock at `/tmp/spear-component-native-writer.lock` serializes these tools;
other detected Unreal processes block startup without being stopped.

## Capture and data contract

Each pose uses8 integration samples,2x rendering,30 warmup frames and64 actual
off captures. World animation is frozen; renderer history can reset on resume
and is recorded by capture-session identity. At each timestamp capture
0/30/70/100% linear HDR anchors plus a direct P50/4ms/12dB reference stereo pair.
Fit normalized CFA A/F/C1/C2 using the benchmarked synthetic response. Store
float32 `[4,600,960]` components for native1920x1200 output. Consumer quantizes
components to FP16 before using unchanged shared VSLAM renderer functions.

Store calibrated stereo optical-axis depth in metres, uint8 validity masks and
float16 unit surface normals derived from depth in camera right/down/forward
coordinates. Normals face the camera; invalid/discontinuous neighborhoods are
masked. These are geometric normals, not GBuffer material normal maps. Depth is
native SCS_SceneDepth/R32f, lens-warped with nearest interpolation and checked
against calibrated collision rays. Supported depth range is0..20m;0 is invalid.

Every frame includes requested UE poses, actual eye/light capture transforms,
reference image/geometry provenance, ROS ground truth in metres/quaternion xyzw,
and finite-difference body velocities in m/s and rad/s. Calibration, map/native/
source hashes, recipe and exact route are in manifest.json. No LiDAR, robot
status, fake hardware calibration or IllumiNet checkpoint identity is generated.

First/middle/final positions retain HDR anchors and direct held-out P10/P50/P90
references. QA records RAW PSNR plus fixed-gamma960x600 display PSNR/SSIM across
250/1000/4000/16667/66667us exposures. No numerical pass threshold is invented.
The prior benchmark was user-accepted but showed Mall low-light discrepancies.
No exposure-time motion blur, sensor noise or physical radiometry is claimed.

Frame payloads are fsynced and committed together. Interrupted staging and
unindexed committed directories are preserved as orphan directories on resume.
Changed route/map/rig/native/source identities or corrupt committed payloads
block resume rather than overwriting data.

## Bag-free native consumer

`/home/yashturkar/Workspace/spear/examples/flashlight/spear_component_sequence.py`
provides `ComponentSequence(directory)` and `.render(index, eye, light,
exposure_us)`, returning native uint16 CFA. It reads synthetic calibration and
components directly, without the fixed-size IllumiNet archive validator.
The existing real-data Lightning/VSLAM workflows are unchanged; this explicit
adapter is the entry point for simulator data, not an automatic real-data import.

```bash
/home/yashturkar/miniconda3/envs/spear-env/bin/python /home/yashturkar/Workspace/spear/examples/flashlight/spear_component_sequence.py --sequence /mnt/share/local/eph/clid-sim-dataset/sequences/captures/sewer-001 --index 0 --eye left --light 0.1 --exposure-us 66667 --output /mnt/share/local/eph/clid-sim-dataset/sequences/example-left.npy
```

Sewer runtime correction: a navigation-data object may exist while every projection
fails. The proposer now falls back to bounded floor probes in that case, too.
Each run writes diagnostics.json with candidate stage/rejection reasons.
Failed proposal directories remain preserved; use a fresh output directory on retry.

Long routes can use smooth turn-in-place manoeuvres on checked straight segments
when rounded fillets would clip obstacles. Nominal speed is a maximum; actual
distance and turn samples are recorded. Support queries try a central ray, then
an upward-facing10cm floor-support sweep near the expected height for grated
walkways. This does not replace the full calibrated rig-sphere/segment collision
checks. Native collision/depth receipts are saved with every position. Floor
candidate discovery is bounded by --floor-columns (default256); progress is
printed. --floor-seeds accepts untrusted support coordinates for revalidation,
not bypass of geometry checks. Producer source changes invalidate capture resume.

## Managed background collection

The launcher manages component collection in an ordinary Python worker. No
Codex goal or agent polling is needed. A detached worker survives SSH logout.
Job state, logs, stage timings and a static interactive dashboard live beside
the dataset in `OUTPUT.job`. Dataset manifests count durable committed positions.

```bash
/home/yashturkar/Workspace/spear/tools/spear-run sequence collect-components \
  --route /mnt/share/local/eph/clid-sim-dataset/routes/sewer/route-000.json \
  --output-dir /mnt/share/local/eph/clid-sim-dataset/sequences/sewer-001 \
  --profile quality --detach --max-seconds 86400 \
  --dashboard-dir /mnt/share/local/eph/clid-sim-dataset/experiments/component-reconstruction-20261212T040002Z/jobs/sewer-001
```

The existing server makes that dashboard available at
http://100.90.92.76:8781/comparison/jobs/sewer-001/ once the command is run on this
host. Use a fresh dashboard subdirectory. The mirror writes `index.html`,
`progress.json` and preview JPGs there. It does not start another HTTP server.
The dashboard presents fixed reference display exposure, metric depth and
normal displays, route positions, CPU/RAM/GPU/disk observations and stage times.
Stage medians and percentiles use up to the latest 512 samples, and counts/means cover the
whole worker session. GPU sampling is optional when nvidia-smi is unavailable.

`--route` accepts an explicit list of immutable route files. A single route
writes directly to the requested output. A queue writes one subdirectory per route filename stem. If filenames repeat,
all queue folders receive ordered numeric prefixes to keep outputs distinct. `--stop-after 1` completes and audits one new
sequence before holding the remaining queue. Route generation stays separate.
The foreground command remains blocking and also performs the final audit.
Managed jobs default to a 24-hour capture budget per sequence. Explicit resource
limits override that default.

```bash
/home/yashturkar/Workspace/spear/tools/spear-run sequence component-status --output-dir /mnt/share/local/eph/clid-sim-dataset/sequences/sewer-001
/home/yashturkar/Workspace/spear/tools/spear-run sequence pause-components --output-dir /mnt/share/local/eph/clid-sim-dataset/sequences/sewer-001 --after position
/home/yashturkar/Workspace/spear/tools/spear-run sequence pause-components --output-dir /mnt/share/local/eph/clid-sim-dataset/sequences/sewer-001 --after sequence
/home/yashturkar/Workspace/spear/tools/spear-run sequence resume-components --route /mnt/share/local/eph/clid-sim-dataset/routes/sewer/route-000.json --output-dir /mnt/share/local/eph/clid-sim-dataset/sequences/sewer-001 --detach
```

A position pause drains already produced positions and releases the simulator.
A sequence pause includes the automatic audit and prevents the next route from
starting. Resume inherits the original capture settings. Resource budgets may
be increased independently. Changed routes, recipe or producer identity remain
errors. A dead owner is reported as interrupted. Capture/audit failures preserve
logs and checkpoints for investigation without automatically substituting routes.

## Performance implementation and benchmarks

The `quality` profile retains eight samples, 2x rendering, 30 viewport warmups,
64 off renders, four fitted HDR anchors, a direct P50 reference, both native
stereo eyes and all geometry/provenance checks. It is the only production profile.
No fixed completion-time target changes these settings.

The CPU path corrects the integrated HDR image once and avoids discarded image
copies and lens work. The writer overlaps compression and fsynced saves with
rendering using at most two pending positions. A single writer commits frames
in order. Storage accounting scans once on startup/resume, then accounts for
new artifacts and overwritten previews. Pending positions reserve a conservative
upper bound for encoding and metadata, so collection can stop slightly before
the configured byte cap when the next position cannot fit safely.

Native `--warmup-mode render-only` is experimental and requires a matching rebuilt
SpUnrealTypes plugin. It retains all off renders while using a GPU completion
fence instead of downloading discarded pixels. A render-only receipt explicitly
has no pixel payload and cannot be used as saved-image provenance. The default
`--warmup-mode readback` preserves the existing native synchronization path.
GPU averaging is deferred until native measurements justify its added shader,
rounding and per-sample provenance requirements.

```bash
/home/yashturkar/Workspace/spear/tools/spear-run sequence benchmark-components --output-dir /mnt/share/local/eph/clid-sim-dataset/experiments/sequence-speed/cpu --mode replay --repeats 3
/home/yashturkar/Workspace/spear/tools/spear-run sequence benchmark-components --route /mnt/share/local/eph/clid-sim-dataset/routes/sewer/route-000.json --output-dir /mnt/share/local/eph/clid-sim-dataset/experiments/sequence-speed/plan --mode plan
/home/yashturkar/Workspace/spear/tools/spear-run sequence benchmark-components --route /mnt/share/local/eph/clid-sim-dataset/routes/sewer/route-000.json --output-dir /mnt/share/local/eph/clid-sim-dataset/experiments/sequence-speed/native --mode native --baseline-source /mnt/share/local/eph/clid-sim-dataset/experiments/sequence-performance-20261212/baseline-source --positions 30 --warmup-mode render-only
```

Replay measures deterministic CPU processing only. Plan mode lists 12 representative
positions and a continuous 30-position interval without launching Unreal. Native
mode captures and audits a bounded contiguous subset in two implementations,
then compares both eyes across all 50 reconstructed lighting/exposure states,
direct references, metric depth, masks and normal angles. Subset routes retain
the original route hash and source indices and use rebased timestamps. Comparison
requires the same subset route in both runs. Native benchmark completion does
not automatically accept quality. Repeat baseline rendering to establish its
variability before accepting a new synchronization implementation.

First/middle/final held-out light checks remain in every capture recipe. The
comparison display uses shared fixed DN/65535 and gamma 1/2.2 transforms. Reports
preserve numerical units and distinguish CPU replay from measured native runs.

Perfect QA comparisons store null PSNR with an explicit byte-identical flag,
representing infinite PSNR without nonfinite JSON. SSIM remains numeric.

Managed capture and audit children use two OpenCV/OpenBLAS/OMP threads, matching
the measured recipe and avoiding excessive CPU thread creation. Thread limits
are recorded in job state. Completion and failure events are written locally.
Automatic chat delivery requires a host event integration, which is not
configured by this runner.
