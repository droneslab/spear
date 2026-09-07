# Bounded wall-response and realism work, 2026-09-07

Status: **partial implementation, not a completed simulator realism fix**.

## Delivered

`examples/flashlight/fit_wall_response.py` reads all 297 hardware Mono8 images,
hashes inputs, fits static exposure triplets, and emits JSON plus a compact HTML
review. No source PNG, saved simulation RAW, or default beam profile is changed.
Assumes the left FLIR as directed by the user; no new camera identity claim.

Six entire poses train the response; `mc2l2`, `mcr`, and `mm` are held out.
The fitted inverse response is `max(DN + 1.2139, 0)^1.27686`, in arbitrary units.
This is an empirical correction, **not a measured Gamma or black-level setting**.
Correction happens before ambient/off subtraction. Held-out median exposure-rate
errors fall from 17.49/20.44/18.74% to 2.90/3.17/2.98%. Nine wall inspection/fit
tests pass, including synthetic response and beam recovery, clipped/nonfinite
input rejection, source-array preservation and existing spot-edge behavior.

The conditional beam uses tag-derived wall planes, inverse-square/incidence
correction, conservative visually reviewed main-wall rectangles and expanded
tag-sheet exclusions. It assumes a camera-coincident emitter and uniform
Lambertian wall. Unknown lens shading, light offset and material response remain
confounded. Per-pose brightness normalization is applied to both old and new
models, including held-out poses: this validates relative shape, NOT absolute lux.
The user-supplied 3400 cd reference is retained as metadata, not recovered by fit.

Held-out shape errors, current squared-cosine 26/30-degree spot versus candidate:

| Pose | Current model | Conditional candidate |
| --- | --- | --- |
| mc2l2 | 10.31% | 7.29% |
| mcr | 14.23% | 6.53% |
| mm | 8.58% | 4.79% |

Do not install this candidate yet. Tag-hull versus wider-wall masks produce
substantially different width/shape estimates. Vertical edge coverage is limited
(roughly -23 to +17 degrees, not a complete nominal +/-30-degree beam).
The hardware itself shows a pronounced circular boundary; removing all circular
falloff from simulation would not be justified by the photos.

## Artifacts and reproduction

Viewer: <http://100.90.92.76:8770/> (HTTP200 checked; tmux `wall-fit-http`).
It serves only the report directory, not the full capture tree. Original wall
PNGs are embedded unchanged; plotted profiles are analytical models, **not
before/after Unreal renders**.

Local report:
`/mnt/share/local/eph/calib-captures/spear-wall-fit-review-20260907/`.
Earlier tag-hull and wide-mask exploratory outputs are preserved alongside it;
each HTML report is about 12 MB, not a generated large dataset.

```bash
OPENBLAS_NUM_THREADS=1 python examples/flashlight/fit_wall_response.py \
  --inspection /mnt/share/local/eph/calib-captures/spear-wall-inspection-left-20260906.json \
  --output-dir /path/to/fresh/local/report --wall-region-mode reviewed_wall
```

## Runtime and remaining work

One native dark burst was attempted at the authored corridor pose with 30 startup
frames and a target of 12 stereo pairs, under a hard 180s process limit. It reached
capture but the limit interrupted it before completing the burst; no successful
noise qualification. Engine shut down cleanly. Artifacts:
`/mnt/share/local/eph/infinigen-worlds/_spear_capture_validation/sewer-realism-dark-probe-20260907`.
The first launch could not create a directory directly under root-owned local
eph, so the actual attempt used the existing writable validation directory.
No retry beyond that timed attempt, no new large sweep, no NAS writes.

Source-editor offline config now has the same 60s bounded RPC timeout as the
live workflow. Inspection of `ConfigureLumenRawLinearCapture` shows capture AA,
temporal AA, motion blur and depth of field already disabled. Do not claim a
temporal-AA blur fix; isolate original texture mips/filtering and lens-resampling
effects next, with runtime residency evidence. No texture-quality default changed.

Still required: robust beam-edge/offset/lens-shading treatment, transient Unreal
wall validation, texture-residency A/B, complete bounded temporal burst, and a
real simulator before/after at the saved sewer pose. Prefer a probe on an already
warm live instance so startup does not consume the measurement budget. No claim
that hardware-like sensor output or the fitted beam is installed in simulation.
