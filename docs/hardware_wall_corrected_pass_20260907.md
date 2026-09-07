# Corrected implementation pass: software integrated, calibration fails

Report: http://100.90.92.76:8775/ (tmux `corrected-wall-report-http`).
Root: `/mnt/share/local/eph/infinigen-worlds/_spear_capture_validation/hardware-wall-corrected-20260907`.
User's “Go ahead” authorized integration/refit/validation after the training-only
diagnostics. Announced limits30min/2GiB, no production captures until gates pass.
Start1788789031 (13:50:31 UTC); no reset of older stopped attempts.

## Implemented

- Reproducible line-based, bracket-selected tag reconstruction with shared
  training layout (`prepare_corrected_wall_inputs.py`). Projected missing tags
  are masked as paper regions, not invented as detected observations.
- Validation geometry uses the TRAINING-FROZEN metric layout, fixed intrinsics
  and tag size (`prepare_wall_regression_geometry.py`). Positive depth and fixed
  2px RMS/5px maximum gates; no validation-driven layout refinement.
- Training-only refit compares core/transition, monotonic radial spline and
  ring-capable positive radial spline. Extra flexibility did not improve CV
  enough to select; frozen candidate remains core/transition model. No parameter
  changes after regression evaluation.
- Monotonic power-response estimation from response-corrected/off-subtracted
  training brackets. Explicit `--beacon-power-curve` integrated into interactive
  stereo sweeps, standalone static, five-scene batch and sequence entry points.
  Default remains linear. Frozen curve maps50% to~2177cd, not1700cd;100%=3400cd.
- Runtime record/RAW metadata includes curve and source hash; runtime intensity,
  parent RAW audit, static geometry audit and sequence checks use that recorded
  curve. Integration blocks reject profile/curve changes. Renderer-linear pixels
  and RAW exposure derivation unchanged. This is a light-command correction,
  not sensor calibration. Live free-running trigger UI is not remapped by this
  stereo-capture option.
- Explicit supported IES selection (`--matched-beacon-asset`); switching matched
  mode off clears cached IES, restores original cone and requests camera-history
  reset. Existing v1/v2 asset support only; no new unqualified IES imported.
- Historical matched-collection audit checks the asset recorded in each capture,
  not the current global default. Old linear captures remain supported.
- New bounded-implementation ledger profile:30min/2GiB and no static/sequence
  production stage. Previous stopped ledgers unchanged.

## Validation outcome — FAIL

Protocol explicitly announced as reused-validation regression, NOT a fresh blind
test. Candidate hash frozen before reading validation images:
`261d48f3057d1bd41fae1cfd78e20af076b72c9552faeccbe7ae8c4cf00d5cb6`.
Source: `calibration/candidate-frozen.json`; selected training input/masks:
`calibration/final-inputs/geometry.json`. Earlier candidate files are superseded
because final inputs also mask the projected, undetected fourth tag.

| Pose | Prior error | Corrected error | Signal gate10% |
| --- | ---: | ---: | --- |
| mc2l2 |8.20%|6.32%|pass|
| mcr |12.97%|15.28%|FAIL|
| mm |21.13%|23.03%|FAIL|

Response consistency remains2.2–3.3%, within5%. All three fixed-layout poses pass
geometry; normal wall distances~1.21/2.56/3.47m. Larger mismatch at farther poses
does not by itself identify a faulty distance law, wall response, sensor response
or emitter model. Nonlinear power correction cannot resolve100% failures.

No beam promotion, engine run, IES import, sewer recapture or build. No threshold
relaxation/per-validation-pose scale fitting. Edge/coverage gates and new-candidate
RHI qualification remain unperformed: failing signal gates already stop promotion.
Report images are analytical predictions through frozen empirical response,
not Unreal renders; VLM inspected all three predictions. Prior hardware images
remain unchanged. The beam is still NOT hardware-calibrated.

## Verification and handoff

58 targeted tests pass:4 power mapping,6 stereo session,4 matched beam,15 RAW,
4 integration,10 interactive sweep,5 sequence IO,2 fixed-layout regression
geometry,8 budget. Syntax compilation passes for changed capture/calibration
modules. Includes nonlinear parent export/audit and synthetic partial-tag pose
recovery. No new real-RHI or full production acceptance claim.

Report and curve download return HTTP200. About17 minutes to results/final checks,
1.9MiB durable new artifacts. Only lightweight report HTTP server remains;
no renderer or optimizer job active. No commit, push, deletion or NAS write.

Run stopped_failed_validation. Further capture/model experimentation requires
new direction; do not silently retry against the reused validation set. The next
useful investigation must distinguish distance-dependent emitter/wall response
from sensor/ambient assumptions, rather than add arbitrary per-pose brightness
factors. Original goal (accepted beam plus five scenes/full sequence) is incomplete.
