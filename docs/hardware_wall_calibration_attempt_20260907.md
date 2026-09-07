# Hardware wall calibration attempt: not accepted

Report: http://100.90.92.76:8773/ (tmux `hardware-wall-report-http`).
Run root: `/mnt/share/local/eph/infinigen-worlds/_spear_capture_validation/hardware-wall-calibration-20260907`.
Original attempt start: Unix 1788761815; deadline remains start +5400 seconds.
Do not reset this deadline or run a new calibration attempt automatically.

## Built and verified

- Persistent watchdog: stage deadlines, owned process-group shutdown, allocated
  storage/free-space checks, candidate counter and job ledger. Calibration cap
  30 minutes; overall 90 minutes; 12 GiB calibration/60 GiB total; 100 GiB free
  floor. Failed validation permits only evidence finalization.
- All 297 Mono8 inputs and nine CSVs hashed; exposure/power matrix checked.
- Bracket-selected AprilTags and joint per-session planar reconstruction:
  seven accepted poses (four training, three validation). Two training poses
  fail 2px RMS gate. Shared-layout refinement is NOT implemented.
- Procedural `/Game/SpearCalibration/Maps/HardwareWall_v2`: 20m diffuse wall,
  no sky/fog, four actual 121.5mm tags from 256 cube cells, SPEAR game mode.
  Earlier v1 map is a superseded coordinate prototype, not validated.
- Real-RHI reference-pose alignment/off/on stereo capture using EXISTING beam
  v2; eight pairs/state, final pair retained. Four rendered tag IDs detected;
  RMS 0.76–1.44px, max corner error1.93px. Only reference pose is verified.
- Physical proposal uses full rig midpoint, fixed optical-axis aim, beacon-wall
  distance/incidence and ONE global training scale. No per-pose brightness fit.
  Inverse response precedes light-off subtraction. Renderer RAW unchanged.
- Flat-core/transition and monotonic radial models compared using training CV.
  Flexible model did not improve enough; selected core17.2594deg/transition
  14.4809deg. This is NOT an installed IES.
- One-shot held-out signal errors8.20/12.97/21.13% FAIL10% gate; response errors
  2.75/3.25/2.18% pass5% gate. Calibration overall is NOT accepted.
- VLM inspected real alignment and four hardware/analytical pairs. Hardware
  rings/spill absent from smooth model; distant-pose brightness mismatch visible.
  These observations do not identify a cause or authorize held-out-guided tuning.

## Stopping rule and remaining work

The plan prohibits promotion/expensive sewer recapture after failed held-out
acceptance. No thresholds relaxed, no held-out scale refit, no optimization after
evaluation, no new beam installed, no production rerender. This is a partial
implementation and failed attempt, NOT goal completion.

Remaining: shared-layout refinement; rejected-pose motion diagnostics; power
response; edge widths/coverage; old/v2/new edge comparison; candidate IES and
explicit profile/cache integration; all-pose engine comparison; production
preflight; same five-scene/301-frame recaptures; final RAW/bag/video audits.

Unknown Gamma/LUT, lens shading, wall reflectance and assumed aim remain possible
confounds. Left camera is assumed as instructed; do not ask for serial again.
Before another attempt, agree on revised validation: training-only investigation
and/or additional independent validation captures. Do not reclassify failed
validation data as training while claiming it remains independent validation.
No engine build is required.

Report model panels are analytical predictions through frozen response, NOT
Unreal renders. Only alignment section is newly rendered (existing v2 profile).
Initial preview conversion was overexposed; finite saved linear arrays were
unaffected. Fixed400-linear-unit alignment diagnostics use saved arrays, no
rerender. Hardware/model DN panels share0–255 display, no per-image normalization.

## Reproduction and evidence

Original commands, PIDs, deadlines/statuses/logs: run-root `budget.json`.
Entry points in `examples/flashlight`: `calibration_budget.py`,
`reconstruct_wall_geometry.py`, `fit_physical_wall_beam.py`,
`validate_physical_wall_beam.py`, `probe_hardware_wall_map.py`,
`audit_wall_alignment.py`, `write_hardware_wall_report.py`.
Asset generator: `editor/create_hardware_wall_map.py`.

Nine focused new tests pass (five budget, four geometry/physical recovery).
No full regression/production claim. All render jobs exited. ~224MiB before
small report. No commit, push, NAS write, rebuild or deletion. Existing outputs
and unrelated Tower-history changes are untouched.
