# Sewer stereo RAW continuity — 2026-09-06

## Accepted target

The active target is a separate measured-rig stereo dataset: five diverse
views at 1920x1200, 11 levels 0..100, 3400 cd at level 100 from 3400 lux at
1 m, 60° full cone, ambient scale 0.1, fixed 12 dB and exposures 1/2/4/8/16
ms. Deliver 275 stereo pairs / 550 ideal synthetic RAW images, retaining the
untouched original overscanned FP16 RGBA parents. The RAW is ideal, noise-free,
uncalibrated synthetic DN, with 4096 DN per scene-linear unit at 4 ms. The
light is at the eye midpoint, the left eye is parallel, and the authored root
pose is left. NAS remains read-only; no commits are authorized.

The prior mono 900-frame Lumen RAW delivery is valid and must remain untouched.

## Current state

Delivery is complete. Bound real-RHI chart preflight `chart-preflight-direct19`
passed, and `.control-tower/runs/sewer-stereo-scenes-20260906/full-direct02`
contains the accepted 110 parents / 275 stereo pairs / 550 RAW images. The
independent audit verdict is `pass`; all 433 repository tests pass. The browser
is served at `http://100.90.92.76:8768/` by tmux session `sewer-stereo-http`
while alive. No commit was created and NAS inputs remained read-only.

Important evidence and continuity paths:

- Run directory: `.control-tower/runs/sewer-stereo-scenes-20260906/`
- Build evidence: `.control-tower/runs/sewer-stereo-scenes-20260906/build01/`
- Initial Builder result: `.control-tower/packets/outbox/builder-sewer-stereo-scenes-20260906-result.json`
- Build result: `.control-tower/packets/outbox/experimenter-sewer-stereo-build-20260906-result.json`
- Active repair task: `.control-tower/packets/outbox/builder-sewer-stereo-repair-20260906.json`
- Inspector rejection: `.control-tower/packets/outbox/inspector-sewer-stereo-20260906-result.json`

## Resume sequence

No capture work remains. User review should use the browser and compare power
and exposure selectors across all five locations. The failed `full-direct01`
and earlier preflights are diagnostic history only; `full-direct02` is the
accepted artifact. Preserve the untouched overscanned RGBA parents separately
from the distorted RGB derivation parents and RAW outputs.
