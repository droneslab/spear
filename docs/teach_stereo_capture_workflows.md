# Teach, stereo replay, and interactive static sweeps

Active implementation objective, 2026-09-06. **Not yet a ready-to-use handoff.**
The user authorized organized check-ins of the complete current worktree and
these workflows. No NAS writes, including generated bags, previews, or metadata.
Use `/mnt/share/local/eph` for runs and validation samples.

## Current bounded-capture default (supersedes strict-only checkpoints below)

### First practical capture reviewed; editor timeout fix

User captured one pose at
`/mnt/share/local/eph/sewer-practical-scenes/scene_20260907_033220_857186`.
Independent `--pixels-only` reread passed all 110 RAW images, exact parent
derivation, calibrated rig geometry, unique stereo transactions and frozen time.
The runtime reports 0..3400 cd in 340 cd steps and a 30-degree outer half-cone
(60 degrees full). Baseline-subtracted mean linear signal at 100% is 2.0024x
50% in both eyes; exposure scaling passes exact round/clip checks. At 100% and
16 ms, saturated RAW samples occupy 0.2002% left / 0.1852% right.

Visual inspection: left eye at 0/50/100% at 4 ms, 100% at 16 ms, and right eye
100% at 4 ms. Geometry stays fixed across powers; stereo views show a consistent
scene with viewpoint differences. The near right wall, floor and ceiling catch
the beam while the leftward passage recedes into darkness. This is consistent
with the visible geometry, not proof of measured radiometric accuracy. The
beam boundary remains conspicuously circular and the foreground floor looks
blurred. Texture streaming/build activity in the crash log is a possible
contributor to texture quality, not a demonstrated cause from these images.
The synthetic RGGB sensor and 26/30-degree half-cone profile are still not fitted
to the supplied Mono8 hardware captures. Do not label this hardware-calibrated.

Final-pair mean relative changes: dark 0.639% left / 0.817% right, 100% light
0.136% / 0.125%. These observations do not establish full convergence; the dark
state exceeds the strict 0.3% mean-change threshold. Keep lighting uncertified.

After the sweep and viewers were saved, teleop failed on a 2-second RPC timeout
while Unreal logged texture builds. `run.py` now gives editor-backed sessions
a minimum 60-second RPC timeout, retaining larger configured values. Packaged
defaults remain unchanged, and no timed-out game-thread call is automatically
retried. Four timeout tests and ten sweep/lifecycle tests pass. No fresh editor
run has yet verified recovery under a real texture-build stall; restart is needed
to use the fix. All 110 preview PNGs and 110 clipping masks were also recomputed
in memory and matched the saved RAW exactly under the documented fixed display
curve; no per-frame normalization. The stored capture was not modified or regenerated.

The user approved practical static capture. `spear sweep` now defaults to
`--static-validation-mode capture`: at most 30 main-view warmup frames, then
exactly eight native stereo pairs per power, exporting the final pair at each
of 11 powers. It retains 22 renderer originals/linear parents and 110 synthetic
RAW images. Five exposure brackets are derived from each linear parent, not
five independent hardware-like integrations. No reverse pass, adaptive retry,
or multi-sample integration runs in this mode. Pixel derivation, rig geometry,
stereo joins and frozen-time checks remain mandatory. Final-pair change metrics
are observations only; manifests and viewers say lighting is **not certified**.

```bash
spear sweep sewer --output-dir /mnt/share/local/eph/sewer-practical-scenes -- --sewer-decal-fallback
```

Press Y/Triangle or Enter at a selected pose. The existing viewer supplies scene,
exposure and intensity selection. This new mode has unit coverage and a checked
launcher dry run, but has **not yet been tested on the live simulator**.
Do not claim a measured runtime. Strict certification remains explicit via
`--static-validation-mode strict`; sample integration additionally requires
that mode. It can be very expensive. Offline practical integrity recheck:
`python examples/flashlight/interactive_static_sweep.py SCENE --pixels-only`.
Without `--pixels-only`, the auditor refuses to certify a practical capture.

The legacy 256-sample diagnostic was still running at a single readiness check
(5h47m, PID 3757956); it uses old loaded code. Stop permission has been requested
before a new interactive run, preserving its existing files. No new GPU run was
launched. Wall captures are received; user authorized assuming the left camera.
Gamma/LUT is unknown, and beam/sensor fitting remains separate pending work.

## Required end state and acceptance

| Requirement | Evidence required | Current state |
| --- | --- | --- |
| Teach a path by controller teleoperation | Live run recording timed poses and clean shutdown/save | CLI integrated and tested; physical-controller exercise pending |
| Render calibrated stereo video along the taught path | Fresh real-RHI stereo replay, synchronized images, native calibration, playable video | Complete 301-pose existing route passed; fresh controller-taught route still pending |
| Fixed exposure and 50% beacon for sequence capture | Per-frame actual light/capture readbacks, fixed exposure metadata and exact RAW derivation | Verified over 301 poses at 4 ms, 1700 cd (50% of 3400 cd) |
| ROS2 bags similar to 113through | MCAP bag reread; stereo RAW/calibration/preview topics, consistent timestamps and GT odometry/TF | Complete route passed integrated and standalone audits: 602 RAW payloads, calibration, GT/TF and timestamps |
| Separate `spear` static-sweep command | Teleop to arbitrary pose, controller button starts complete sweep, captures at that pose, resumes teleop | Command and button integration implemented; lifecycle unit tests pass; runtime qualification pending |
| Static layout like clid-v2-dataset | 0..100% inclusive in 10% steps; -2,-1,0,+1,+2 EV; both eyes; matching file metadata/naming, original linear parents | Existing fixed-location exporter; interactive integration pending |
| Sim ready to use | Commands tested on source editor and controller, no falsely accepted data | Not proven; dark Lumen stability remains unresolved |
| Clean organized check-ins | Reviewed source/docs/assets and commits; no generated dataset dump | Main code/docs/assets checked in; raw harness-history policy and curation remain pending |
| Record calibration debt | Explicit durable note, no fabricated hardware accuracy | Recorded below |

Defaults under implementation: 1920x1200 calibrated stereo; 10 Hz sequences
(the reference has roughly 595 paired frames in 60 seconds); fixed 4 ms and
12 dB ideal-model reference. These are simulation choices, not measured sensor
sensitivity. Expose exposure/frequency as explicit arguments. A taught path's
timing must survive replay/resampling, not be replaced with arbitrary per-pose
timestamps. Camera pose ground truth must come from verified applied poses.

## Wall-capture inputs and remaining calibration details

The user supplied `/mnt/share/local/eph/calib-captures/wall-calib-captures.zip`,
SHA-256 `1b9068478ddc5d905e5890df950c529ae3bcbed0967452872d540bfc70b211a5`.
It was extracted beside the archive without overwriting files; only `__MACOSX`
metadata was omitted. Nine `light_calib_out_*_20260720_*` sessions each contain
33 FLIR frames: 0..100% in 10% steps at actual 3999/7997/15994 us and roughly
12 dB gain, with CSV/JSON settings and companion ZED UVC images. Sampled FLIR
files are 1920x1200 uint8 grayscale PNGs. The user confirms the capture code
configures Mono8, not BayerRG16 or BGR; gamma/LUT state is not recorded.
Do not call them native 16-bit RAW or assume radiometric linearity.

User clarification: each session was held static; leading `m` is mostly
meaningless, `mm` means middle, `mc` means closer in the middle, and `l/r` mean
left/right camera positions relative to the wall. These are different poses,
not repeats at one shared distance. The user confirms the **new 60-degree beacon**
and a **121.5 mm square tag**, measuring the outer black square including its
internal white pattern but excluding surrounding labels. One sampled image was
visually inspected: wall with four calibration tags and an observable beam
footprint. No physical calibration has been fitted from the archive yet.

Bounded offline inspection is implemented in
`examples/flashlight/inspect_wall_calibration.py`; four tests pass, including
synthetic metric tag-pose recovery and linear/nonlinear exposure checks. It
finished the nine sessions in 2.5 seconds without a simulator or any audit polling.
Results: `/mnt/share/local/eph/calib-captures/spear-wall-inspection-20260906.json`.
AprilTag 36h11 detections provide conditional camera-to-wall normal-distance
estimates around 1.2–3.4 m using the supplied FLIR intrinsics; both left/right
models are reported because the wall camera serial is not confirmed. These are
not beacon-to-wall measurements, nor independently recovered camera intrinsics.
Some poses have only one or two detected tags in the selected image.

The user subsequently confirmed that serial and Gamma/LUT were not logged, but
remembers using the left camera and explicitly directed us to assume it. Use
`--camera-model left` (rig serial `25366346`) for subsequent inspection/fitting,
labelled a user-authorized working assumption, not measured identity. Do not
keep blocking on the missing serial. Gamma/LUT remains unknown; use empirical
bracket-response evidence rather than assuming gamma was disabled. The selected
model report is `calib-captures/spear-wall-inspection-left-20260906.json` under
`/mnt/share/local/eph`; the original two-model report is preserved.

At 50%/100% light, matching light-off subtraction and a common unsaturated-pixel
mask give 8ms/4ms signal ratios of about 1.725–1.745 rather than the linear
expectation 1.99975. This establishes an exposure-scaling discrepancy, not its
cause: Mono8 alone does not imply linearity; gamma/LUT, upstream clipping or
other response effects need resolving. Do not fit raw irradiance directly to
these codes or silently apply a guessed gamma. Camera serial, response settings
and beacon-to-camera offset/aim remain relevant before fitting the light model.

Need known distance/geometry, fixed exposure/gain, unsaturated RAW, beacon-off
reference and intensity sweep; another distance is useful for validation.
The supplied center measurement is 3400 lux at 1 m. The nominal new beacon is
60 degrees (old hardware was 120). Angular intensity distribution, spill,
spectrum and camera radiometric/noise response remain uncalibrated. Do not
hide this with preview brightness, fabricated hardware metadata, or relaxed
software acceptance thresholds. Renderer stability is a separate software
issue; wall data is not a prerequisite for investigating that issue.

## Experimental static sampling (not yet runtime-qualified)

The static sweep accepts `--static-samples N` (1 by default, up to 512), passed
through `spear sweep sewer --output-dir LOCAL -- --static-samples N`.
The additional `--static-offline-quality` flag temporarily applies the tested
denser Lumen/temporal-AO diagnostic preset. Old integer CVar values are read
before any change; new settings and restored values are verified. Failures and
interruptions still restore live settings and the original live beacon. This
does not change the sequence renderer or permanently enable static AO settings
for a moving viewport. It is experimental, not a claim of static acceptance.
Use `--sewer-decal-fallback` for parity with the sewer qualification and delivered
sequence. It disables Nanite at runtime only for `SM_Pillar04` and
`SM_CornerCrack03`; it does not save or replace assets. The live command rejects
this flag on other maps, and static manifests record the option and affected
mesh names. For example (still under runtime qualification):

```bash
spear sweep sewer --output-dir /path/to/local/scenes -- \
  --static-samples 256 --static-offline-quality --sewer-decal-fallback
```
For N greater than one, every capture is an independent block of native stereo
readbacks at a frozen pose, world time, projection and light state. Each native
FP16 RGBA array is retained under `integration_inputs`, with hashes and runtime
records. The calibrated warped FP16 samples are averaged using FP64 accumulation
and saved as a derived FP16 parent. The separately saved representative original
is the last native constituent, **not** the average. This is renderer sampling,
not a hardware exposure/noise model or a change to the exposure ladder.

The existing numerical thresholds remain unchanged. Three independent blocks
must agree; the experimental cap is eight blocks per light state. The auditor
recomputes means from native constituents and rejects overlapping convergence
blocks, changed state, mismatched metadata or tampered pixels. This can consume
hundreds of GB per pose; it remains opt-in until real-renderer qualification.
The earlier 32-sample diagnostic failed the p99 stability gate. A successful
pixel-derivation test does not establish lighting convergence or hardware accuracy.

The subsequent `.control-tower/runs/sewer-native-384-20260906` diagnostic completed
384 native stereo frames with fixed-state/clock/transaction verification. Three
disjoint 128-sample averages pass relative MAE (0.000897), absolute MAE and changed
fraction, but still fail p99 (0.002847 versus 0.002). Therefore this mode is not
promoted to a production default. Evidence and command are in that run's `result.md`.

The 768-frame follow-up passes all gates for three disjoint 256-sample dark-state
means (relative MAE 0.000498, p99 0.001474), with hashes and fixed-state joins
verified. This is not yet a full sweep. The real-handler qualification is running
under `/mnt/share/local/eph/infinigen-worlds/_spear_capture_validation/sewer-interactive-256-03-20260906`.
The first attempt failed before capture while remerging normalized config;
`ea6564d8` fixes this by binding from the active instance config. 475 tests pass.
Retry `-02` reached native capture but was deliberately interrupted to align the
teleop fallback option/provenance with qualification (`ed73527a`). Fresh `-03`
is in progress; the latest full suite passes 476 tests. No prior data overwritten.
Retention of every native intermediate can approach 800 GB per pose at this
sampling level; normal-use retention policy has been raised with the user.

### Practicality gap observed during full-handler qualification

The `-03` acquisition finished all ascending/descending states and initial/final
dark checks, but its independent audit is still running. At 4 h 20 min elapsed
for the whole job, it had written roughly 907 GB including native intermediates.
This is diagnostic overhead, **not a practical ready-to-use static workflow**.
Do not promote N=256 as the normal default merely because this one pose passes.

A structural count from the actual scene manifest found 182 eye/block audit
calls for 134 unique eye/blocks: 48 duplicate integrations, or 46,592 native
image loads instead of 34,304 unique images. Each current `audit_block` separately
hashes the file and then loads it. These are optimization targets, not proof of
a faster implementation. Next: preserve all pixel/state/lineage checks while
removing redundant recomputation and reading/hash-checking the same byte stream;
separate heavy archival verification from ownership of the paused live viewport.
The larger capture-time/retention cost remains a separate problem. Neither
relaxed stability gates nor dropping intermediate evidence silently is accepted.
The existing `-03` process continues using its already-loaded capture/audit code
from `ed73527a`. After the user's renewed build request, future-launch software
changes are permitted; do not attribute those changes to the running diagnostic
or restart it automatically. No further long run without explicit approval.

`verified_array_io.load_verified_npy` is prepared separately for that I/O change:
one file read, SHA-256 verification, then decoding from the same immutable byte
snapshot with pickle disabled. Six focused tests pass, including modification
of the source path after the read, hash mismatch and non-NPY rejection. It also
matches the existing loader bit-for-bit on `-03` block 0, sample 0, left native
FP16 RGBA (1346x2152x4; 23,172,864-byte file). It is now wired into future
`audit_block` calls and included in capture source bindings. Four integration
tests pass, including constituent tampering and parent/gate recomputation. The
already-loaded long-running auditor is unchanged; no end-to-end speedup has
been measured and redundant block integrations remain to address.

For real-engine qualification without pretending that a controller was used,
the static renderer supports `--stage preflight --diagnostic-location corridor
--diagnostic-interactive-sweep --static-samples N --temporal-ao-quality` with
the usual source-editor config/output/binary arguments. This invokes the same
`StaticSweepController.capture` handler at the authored pose, runs its full
110-image/reverse/dark audit and independently verifies restored live settings,
light and unpaused world. It does not authorize the five-location production
preflight, and it is not a physical gamepad test. The engine frame budget now
accounts for the native sample count. Native-only diagnostics are bounded at
1536 frames, enough for three disjoint blocks of 512.

## Browse repeated teleop scene captures

Each completed interactive sweep generates its own stereo viewer with exposure
and light sliders. Build one collection-level scene chooser with:

```bash
python examples/flashlight/static_sweep_collection.py /path/to/local/scenes
python -m http.server 8768 --bind 100.90.92.76 --directory /path/to/local/scenes
```

Use an available port if 8768 is already serving another dataset. Open the
server root in the browser. Future capture-handler launches automatically
refresh the collection page after restoring the simulator. A page-generation
error reports a warning without invalidating saved capture data. The manual
command also rebuilds existing collections. The
utility only reads small manifests and links existing viewers: no RAW rewriting
or repeated heavy image audit. It lists scenes only when their manifest records
`complete`, a passing 110-RAW audit, and an existing local viewer. This is a
recorded status, not independent re-verification or hardware calibration.
Unfinished/failed captures appear separately. NAS output, symlinked NAS output,
and overwriting unrelated index pages are rejected. Eight focused tests pass,
including executing the generated scene-switching JavaScript under Node with a
minimal DOM harness. This is not browser rendering/visual verification.

## ROS2 export contract implemented so far

Calibration provenance: `CameraInfo` K/D and the stereo extrinsics originate
from the user's FLIR `camera_rig` calibration. They configure the simulated
off-axis projections and relative camera poses; the supplied distortion model
is applied to rendered images in software. Runtime projection/pose readbacks
verify that setup, and rectification R/P are computed from the supplied model.
These are not independently estimated calibration parameters recovered from
simulation images. No rendered checkerboard recalibration has been performed;
runtime/model consistency must not be described as that independent validation.

`examples/flashlight/stereo_sequence_io.py` writes MCAP ROS2 bags, using
`rosbags==0.11.3` (install `examples/flashlight/requirements-capture.txt`).
It is also available through the Python package's `capture` extra.
No ROS daemon or ROS installation is required for export. APIs follow the
[Rosbags writer documentation](https://ternaris.gitlab.io/rosbags/api/rosbags.rosbag2.html).

- `/cam_sync/cam0/image_raw`, `/cam_sync/cam1/image_raw`: native uint16 RGGB,
  `bayer_rggb16`, little-endian; synchronized header and bag timestamps.
- Matching `/camera_info` topics contain measured raw K/D and computed stereo
  rectification R/P. Raw images themselves remain unrectified.
- Matching `/image_preview/compressed` topics are explicitly display derivatives
  (DN/65535, gamma 1/2.2); never per-frame normalized.
- `/spear/ground_truth/odometry`: left-camera rig origin, not Spot chassis and
  not estimated lidar odometry. World/rig use ROS FLU axes and meters. Velocity
  is finite-differenced from sampled ground truth and expressed in the rig frame.
- `/tf`: world to rig. `/tf_static`: rig to both optical camera frames, with
  transient-local QoS and measured stereo extrinsics.
- `/spear/capture_metadata`: explicit synthetic provenance, fixed exposure and
  beacon level. No fabricated FLIR hardware chunk messages, IMU, Ouster or robot
  state topics. Do not alias ground truth as `/lidar_odometry/pose`.

NAS reference inspected read-only:
`clid-v2-sequences/113through/113through-3_20260826_214558/113through-3_baseline_ae_beacon_001_20260826_215052_768782/research-bag/metadata.yaml`.
It uses MCAP and the camera topic names above. Similarity of topic layout is
not a claim of equivalent hardware sensing or of compatibility with every
downstream consumer that also requires absent robot/lidar topics.

## Next implementation steps

Sequence commands are now implemented, but not yet a full runtime-qualified
handoff:

```bash
spear sequence teach sewer --path-file /path/to/local/new-route.json
spear sequence render --path-file /path/to/local/new-route.json \
  --output-dir /path/to/local/new-stereo-run --fps 10 --exposure-us 4000 \
  --sewer-decal-fallback
```

Teach uses the source editor and existing controller teleoperation, recording
at a nominal 30 Hz. Render resamples taught timing to the requested frequency,
uses the calibrated stereo rig at fixed 50%/1700 cd, and pauses scene animation
while moving cameras along the path. It saves original FP16 renderer buffers,
warped linear parents, synthetic RAW, MCAP and a variable-timing stereo preview.
The preview uses a 1 ms time base and an additional terminal hold frame.
Expect substantial local storage use (roughly 80 MB per stereo frame including
originals and parents, before the bag/video). No NAS writes or overwrites.

`examples/flashlight/inspect_stereo_sequence.py <run>` independently checks
applied poses, clock, physical light settings, RAW derivation, bag image bytes,
calibration/TF/odometry and video decoding. This is a sequence integrity audit,
not static-sweep convergence or hardware radiometric acceptance.

The existing static runner now shares its pixel readback implementation with
`stereo_capture_session.py`. A session takes the existing game handle explicitly:
calling `instance.get_game()` mid-workflow reinitializes frame state and is invalid.
That lifecycle issue was caught by the first real-engine smoke and corrected.
The failed smoke remains at `.control-tower/runs/stereo-sequence-rhi-smoke-20260906`.
The corrected three-frame diagnostic is at
`.control-tower/runs/stereo-sequence-rhi-smoke02-20260906`; inspect its current
manifest and audit rather than assuming success from this document.
It finished successfully: 3 rendered poses, 6 native stereo RAW images, matching
MCAP payloads/GT/TF, and 4 video frames including the final display hold. The
independent inspector returned `pass` with `diagnostic_truncation: true` and
`hardware_calibrated: false`. The stereo preview was visually inspected. This
is useful integrated evidence, not a full-length replay or controller test.

The shared-session checkpoint passed 455 tests in 86.731 seconds, including
video decoding/timing, partial-open cleanup, no reinitialization of the game
handle, and CLI/NAS guards. Controller-triggered static capture and check-ins
are still pending; the rendering-stability issue has not been declared fixed.
An additional focused test then verified that a submillisecond final path
interval does not drop the terminal pose from the video; the five shared-session
tests pass. Video display times are rounded to milliseconds with a minimum
1 ms separation, while bag timestamps keep the original nanosecond timeline.

Checkpoint evidence: five focused tests pass, covering coordinate handedness,
units/body velocity, exact ROS image payloads, stereo timestamps, calibration,
TF baseline, fixed settings and failure/no-overwrite/NAS guards. A native
1920x1200 stereo pair was exported and independently read back with byte-exact
RAW equality at `.control-tower/runs/stereo-sequence-io-smoke-20260906/bag`.
This is explicitly a legacy-static-pair compatibility smoke, **not** a taught
trajectory or new accepted capture. The preferred `/mnt/share/local/eph` root
was not writable by the process; the repository-local run directory was used.
The full suite passed 449 tests before the fifth focused resampling test was
added; the complete five-test sequence module then passed. Resampling now uses
taught timestamps and quaternion shortest-arc interpolation, includes the exact
last pose, and exposes a potentially shorter final interval. Video/bag consumers
must use those returned times, not blindly replace them with frame index/FPS.

Backend check-in `95ae579e` records the source-engine renderer hook, calibrated
camera Blueprint/projection, world pause, exact readback identity and bounded
shutdown. Its 12 renderer-contract and 5 shutdown tests pass. Other workflow
changes remain under review; this is not a goal-completion claim.

The new interactive entry point is:

```bash
spear sweep sewer --output-dir /path/to/local/static-scenes
```

Teleop to a pose, then press Y/Triangle or Enter. The sweep pauses world time,
hides the live beacon, creates the calibrated stereo capture rig, and captures
11 powers (0–100% inclusive) with 5 exposures per eye: 110 RAW images. It also
runs reverse-order and dark-recovery checks. Each button press gets a fresh
scene directory and, on success, a scene/exposure/intensity HTML browser.
The capture rig is removed and live light restored even on failure/interruption.
Three focused tests cover restoration, partial initialization failure and
durable convergence-failure evidence. Closed stdin no longer triggers a sweep.
This command is **not yet runtime-qualified**: dark-state Lumen convergence
remains unresolved and will produce a failed manifest rather than accepted data.
Controlled-wall calibration is still owed by the user, independently of that
software issue. The shared quality auditor now also verifies dark-reference
artifact hashes instead of trusting an otherwise unjoined baseline file.
The full suite passed 459 tests in 75.101 seconds at this checkpoint. A subsequent
independent `interactive_static_sweep.audit_sweep(output)` entry point rereads the
packaged calibration, requires a unique 22-parent stereo/intensity matrix,
recomputes all 110 RAW images and quality evidence, and rejects failed sweeps.
Its three focused workflow tests pass after integration; a complete real-engine
static sweep still has not passed the dark-stability gate.
The auditor is also available without launching Unreal:

```bash
python examples/flashlight/interactive_static_sweep.py /path/to/local/static-scenes/scene_TIMESTAMP
```

It checks stereo frame joins and unique transactions across intensity states;
four focused workflow tests now cover those checks and the restoration paths.
The older Poly Haven tools/assets were separately checked in as `767b39ad`
(34 verified LFS assets, 12 helper tests). This does not imply the static capture
or complete workflow check-in is finished.

Historical helper-mesh cleanup is separately recorded in `9bd5ab3a`; see
`infinigen_helper_cleanup.md` for backup and audit provenance. No additional
asset removal or current package acceptance is implied.

An additional bounded renderer diagnostic is running at
`.control-tower/runs/sewer-quality-v2-dense-probe-20260906` using
`--stage preflight --diagnostic-location corridor --dense-lumen-quality`.
The new opt-in preset changes screen-probe spacing from 8 to 4 pixels compared
with the earlier offline probe, retaining tracing resolution 16 and temporal
history 32. Physical lighting and acceptance thresholds are unchanged; it does
not pin jitter to manufacture repeatability. Source UE 5.5.4
`LumenScreenProbeGather.cpp` confirms 4 is the normal minimum probe spacing.
The 11 quality tests pass. At this checkpoint the process reached initial 0%
convergence; inspect its final manifest/evidence before drawing conclusions.
It subsequently failed at 120 captures: relative MAE 0.6145–0.7694%, p99
delta/signal 1.016–1.367%. The diagnostic's `result.md` records the command and
terminal result; `failed_convergence/` retains exact pixels and runtime records.

The next diagnostic is
`.control-tower/runs/sewer-quality-v2-temporal-ao-probe-20260906`, using
`--temporal-ao-quality` with otherwise unchanged acceptance. Engine source
documents `r.Lumen.ScreenProbeGather.ShortRangeAO.ApplyDuringIntegration=1` as
applying AO before the temporal filter, with possible moving-object streaking.
The preset retains short-range AO, lighting energy, unfixed jitter and the
earlier 8-pixel offline probe spacing. It is not enabled for sequence rendering.
Await runtime evidence before promoting this option to the static workflow.
Result: the temporal-AO probe also exited 1 at initial 0% after 120 captures,
with roughly 0.5–0.7% relative MAE. The slight improvement does not pass the
unchanged gates. Neither diagnostic preset is a production fix. Engine source
also exposes stochastic (one-probe) versus bilinear (four-probe) interpolation;
that remains a candidate to investigate, not a demonstrated solution.

Capture-workflow check-in checkpoint: the full suite passed 461 tests in
77.024 seconds; all 47 launcher tests then passed after adding direct and
symlink NAS guards for `spear sweep`. Logs are under
`.control-tower/runs/capture-workflow-checkin-20260906/`. Four focused interactive
tests additionally check calibrated rig-pose mismatches, stereo transaction
joins, failure evidence and restoration. The checkpoint preserves the coupled
CLID/mono/stereo capture implementation, commands, schemas and existing ledger
updates; it is not a production-readiness or hardware-calibration declaration.

The bilinear four-probe diagnostic subsequently failed at 120 initial-dark
captures too: `.control-tower/runs/sewer-quality-v2-bilinear-probe-20260906`.
Its console log is retained alongside that directory. No tested experimental
quality preset is promoted to normal capture.

Next measurement: `.control-tower/runs/sewer-native-sampling-20260906`, a bounded
96-frame native diagnostic at frozen corridor/0% using the temporal-AO preset.
`--diagnostic-native-frames` requires a single diagnostic preflight location and
cannot produce a passing preflight. Every native FP16 readback and warped image
is stored with hashes and runtime records. `static_sampling_diagnostics.py`
compares disjoint block averages and always reports `dataset_accepted: false`;
an average is explicitly derived, never labeled an untouched renderer readback
or hardware exposure. Two focused tests cover preservation, hash tampering,
derived averaging and capture failure; 11 quality tests cover diagnostic guards.
This is measurement work, not an implemented production accumulation backend.
The 96-frame diagnostic completed with exit 0, `diagnostic_samples_complete`
outer status and `captured` sample status. Its capture-helper snapshot is retained
as `capture_implementation.py`. Block analysis is separate and currently running.

The full existing sewer movie route is now being rendered through the public
launcher at `.control-tower/runs/stereo-sequence-full-route-20260906`:

```bash
tools/spear-run sequence render \
  --path-file .control-tower/runs/beacon-realism-20260906/route_movie.json \
  --output-dir .control-tower/runs/stereo-sequence-full-route-20260906 \
  --fps 10 --exposure-us 4000 --sewer-decal-fallback
```

Expected: 301 stereo poses covering all 29.9666667 seconds of the 900-sample
source route, fixed 50% beacon, 602 RAW images, MCAP ground truth and full video.
This existing route is authored movie-path data, not a fresh physical-controller
teach recording. Console output is in the sibling `.console.log`; inspect the
current manifest and final audit rather than inferring completion from launch.

The 96-frame block analysis completed successfully as a diagnostic only.
`block_analysis.json` records maximum relative MAE / p99 ratio for block sizes:
1: 0.7906% / 1.3736%; 2: 0.6265% / 1.2091%; 4: 0.5094% / 1.0669%;
8: 0.3994% / 0.8535%; 16: 0.3159% / 0.7102%; 32: 0.2341% / 0.4972%.
No block size passed all unchanged numerical gates. In particular, the
32-sample mean-relative check passed but its p99 and changed-fraction checks
did not. Do not promote averaging to a production fix from these results.

Spatial inspection of `sampling_spatial_diagnostic.png` shows the residual
concentrated near bright cyan fixtures/hazy regions, not uniformly across the
image. Its +6 EV display gain is diagnostic only. All 96 runtime records were
independently checked for unchanged applied geometry/projection/light, frozen
time, unique transactions and paired engine frames. This supports investigating
rendering noise rather than camera movement, but does not identify one renderer
component conclusively.

Fog isolation is running in `.control-tower/runs/sewer-fog-isolation-20260906`:
24 native stereo samples with `r.VolumetricFog=0`, explicitly diagnostic-only.
The normal full-route sequence keeps fog enabled. Isolation uses RPC 31001,
shared-memory initial ID 1000000000, a separate temp directory and absolute log
path; both ports 30000/31001 and ample GPU headroom were checked. The source
runner verifies the fog CVar readback and rejects fog isolation outside native
diagnostics. Eleven quality tests pass. No production fog removal is proposed.
The full-route run's 29 bound Python implementation hashes match commit
`778b3073`, independently verified before starting the isolated experiment.

## Full-route sequence qualified (2026-09-06)

The full-route renderer exited 0 and the manifest is `complete`: 301 poses,
602 RAW images in the bag, no diagnostic truncation, 302 decoded video frames
including the final hold. Both `audit.json` and the separate
`independent-audit.json` report pass. Hardware calibration and static-sweep
acceptance remain false, as intended. A saved stereo pair was visually checked.
The ROS2 bag ZIP (about 2.9 GiB) was independently CRC-tested.

Viewer/downloads: <http://100.90.92.76:8769/> (HTTP 200 verified). It is served
from the completed run directory by tmux session `stereo-sequence-http`, bound
only to the current Tailscale address. Attach with:

```bash
tmux attach -t stereo-sequence-http
```

The no-fog diagnostic also completed but did not pass numerical stability.
For single frames its maximum relative MAE was 1.861% and p99 ratio 0.487%;
8-frame blocks reached 0.793% and 0.228%. Normalization changes because fog
removal changes scene brightness, so these relative values cannot alone quantify
fog's contribution. Initial-pair absolute MAE stayed similar while p99 absolute
delta fell. Fog is not established as the only noise source; production fog is
unchanged. Results live in that run's `block_analysis.json`.

1. Integrate a reusable calibrated stereo capture session with live controller
   capture and recorded-path replay; preserve RAW parent and readback evidence.
2. Resolve the dark-state rendering acceptance issue; do not bypass the v2 gates.
3. Add the two CLI workflows, button-triggered sweep lifecycle and safe resume.
4. Export real replay frames through the bag writer; audit native image payloads,
   timings, applied trajectory/GT/TF and video playback end-to-end.
5. Review and group all dirty source/assets/docs into explicit check-ins. Keep
   generated data out; retain concise evidence and outstanding calibration debt.
