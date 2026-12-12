<!--
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
-->

# Direct render versus component reconstruction

Date: **2026-12-12 04:11 UTC**. User authorized a bounded test comparing
component reconstruction against independently rendered references, with
PSNR/SSIM and visual inspection. Naming: **direct render** and **component
reconstruction**. This advances the prior assessment, not the full 10–15
moving-sequence production proposal.

## Baseline, scope and output

Spear's pre-existing dirty tracked/untracked source/docs/test/scene work was
preserved. Added one CPU experiment script, its HTML template and four unit
tests. Shared VSLAM/Lightning source, calibration and captured pixels were not
edited. No Unreal, inference, SLAM, GPU work, commit, push or NAS write occurred.

Output directory:
`/mnt/share/local/eph/clid-sim-dataset/experiments/component-reconstruction-20261212T040002Z`.

Canonical implementation:
`/home/yashturkar/Workspace/spear/examples/flashlight/clid_component_reconstruction.py`.
HTML template:
`/home/yashturkar/Workspace/spear/examples/flashlight/clid_component_comparison.html`.
Tests:
`/home/yashturkar/Workspace/spear/tests/test_clid_component_reconstruction.py`.

Input run:
`/mnt/share/local/eph/clid-sim-dataset/runs/rich-scenes-300-20261209T152736Z`.
One complete scene at the manifest midpoint per environment was selected before
fitting or metric inspection:

- `/mnt/share/local/eph/clid-sim-dataset/runs/rich-scenes-300-20261209T152736Z/dataset/sewer/sewer-rich300-62c5f496a8927454-r01`
- `/mnt/share/local/eph/clid-sim-dataset/runs/rich-scenes-300-20261209T152736Z/dataset/museum/museum-rich300-55970d0b692f676c-r01`
- `/mnt/share/local/eph/clid-sim-dataset/runs/rich-scenes-300-20261209T152736Z/dataset/shopping_mall_scene/shopping_mall_scene-rich300-7735418effeadcca-r01`

All are fixed poses, with existing independent per-power HDR parents from
8-sample / 2× rendering. Exposures use the existing declared linear synthetic
response; they are not independent physical exposure integrations. Both eyes,
10 nonzero powers, and exposures 250/1,000/4,000/16,667/66,667 µs at 12 dB give
300 reference images and 600 model comparisons. Input metadata, per-eye parent
hashes and RAW checksums were verified. Parent geometry/projection/frozen-world
state matched across powers. Scene hashes remained unchanged afterward.

## Method and units

Compare the two-anchor ambient+flash model with a four-component polynomial.

`H(q)=A+q*F+q*(1-q)*C1+q*(1-q)*(2*q-1)*C2`.

q is commanded power/100, identity effective-power response, confirmed by
saved source intensity 0/1020/2380/3400 cd at 0/30/70/100%. H is normalized
unclipped synthetic CFA signal at 4,000 µs, 12 dB, with 1 representing
65,535 equivalent DN. The parent-to-H scale is 4096/65535. Plane order is
R/G1/G2/B. A is P0, F=P100-A; solve C1/C2 from residuals at P30/P70. No
held-out light values participate in fitting. The two-anchor model uses only
P0/P100 and zero correction maps.

Store fits as float32, quantize to FP16, then call the **unchanged**
`linear_bayer`, `bayer_from_linear`, and `display_bayer` in
`/home/yashturkar/Workspace/VSLAM-LAB/Utilities/clid_renderer.py`.
Renderer SHA256:
`0ef914c2fddd8f7ec6e2c66d075c2ae2048f163bcf6d0e17b999a2c3fe1fbe2b`.
EV=log2(exposure_us/4000); multiply by 2^EV once before clipping. Synthetic
Bayer exponents are 1; real-camera calibration was not substituted.

All aggregate results use the **same seven held-out powers**
10/20/40/50/60/80/90%: 210 comparisons per model, 420 total. Additional anchor
settings are labelled fit controls and excluded from aggregate reporting.

- RAW PSNR: native 1920×1200 uint16 CFA, fixed data range 65,535.
- RGB PSNR/SSIM: shared CFA demosaic and gamma 1/2.2, then INTER_AREA half-size
  960×600 uint8 RGB, fixed data range 255. SSIM uses Gaussian sigma 1.5,
  population covariance, channel_axis=2. No per-image normalization.
- HDR relative RMSE: 100×RMS(error)/RMS(reference), before clipping, percent.
- Difference preview: max-channel absolute display RGB error, fixed 8× gain,
  magma colour map. It is a diagnostic, not an independent display exposure.

## Results

| Model | Held-out RAW PSNR median / worst (dB) | Display SSIM median / worst | HDR relative RMSE median / worst (%) |
| --- | --- | --- | --- |
| Ambient + flash, FP16 | 67.059 / 25.170 | 0.999863 / 0.926905 | 0.209 / 4.126 |
| Four components, FP16 | 68.844 / 29.693 | 0.999846 / 0.940523 | 0.175 / 2.202 |

Four-component held-out SSIM median by map: Sewer 0.999907, Museum 0.999880,
Mall 0.995388. Mall's two-anchor median was 0.973532, so corrections help
there. The overall display SSIM median is slightly lower for four components;
do not claim it uniformly wins every metric or map.

The worst held-out SSIM for both models occurs at Mall, left eye, P10,
66,667 µs. Four components: RAW PSNR 30.633 dB, RGB PSNR 28.196 dB, SSIM
0.940523, HDR relative RMSE 2.109%, reference clipping 9.54%. Visual inspection
shows differences in dark recesses/reflections and low-light illumination,
despite similar overall appearance. The global minimum RAW PSNR is a separate
comparison, so it differs from this selected worst-SSIM case.

No perceptual or numeric production-acceptance threshold was predefined.
This establishes measured interpolation quality at three fixed poses, not
production moving-sequence acceptance. More direct low-power references and
repeat-render variability would help distinguish model mismatch from renderer
history/noise before choosing a capture recipe.

## Checks and durable receipts

- **Passed:** four synthetic unit tests: recovery of a known polynomial at
  held-out powers, two-anchor isolation, CFA packing/scale, fixed-range PSNR.
- **Passed:** original synthetic response regenerates the six selected
  P50/4ms RAW images exactly from their saved HDR parents.
- **Passed:** all 300 references agree with the shared synthetic response
  adapter to at most one uint16 DN (floating-point / rounding control).
- **Passed:** source snapshot/run SHA and final results receipt hash agree;
  all three source scene hashes unchanged. No infinite-PSNR rows occur in the
  held-out summaries.
- **Passed:** Chromium controls for scene/eye/light/exposure/model, wipe,
  worst-case selector, downloads, 390 px layout, default no-JavaScript
  images/metrics/table, path confinement; zero page errors. Default and worst
  screenshots were visually inspected.
- **Passed:** `git diff --check`, comparison HTTP 200, original gallery HTTP 200.
- **Not run:** fresh native capture, moving trajectory, exposure-time motion
  blur, coefficient inference, production archive import or SLAM.

Experiment completed in **230.145 s**, about **894 MB** before browser evidence,
within its 900 s / 2 GiB plan. Saved 1,500 lossless comparison/difference PNGs.
The CPU process exited. Exact command, immutable plan, source snapshots,
environment versions, progress/log, selected inputs/hashes, coefficients,
per-setting CSV/JSON and browser script/receipts live in the output directory.

`results.json` SHA256:
`76617d78ea3b33ead5a788a470115a515b9167fb6df3262f372785042a8b9372`.
Completion: `completion.json`. Browser passed at `2026-12-12T04:10:09.197Z`.

## Viewer and next action

Viewer: **http://100.90.92.76:8781/comparison/**.
The original dataset gallery remains at **http://100.90.92.76:8781/**.
Verified old viewer PID 2422618 exited; replacement combined server PID
**2717811** runs in the same durable tmux `spear-rich300-viewer`, same port.
No extra HTML server remains. Lightning and unrelated services were untouched.

The native [4,600,960] components exercise renderer functions at full simulator
resolution. The production archive reader still requires [4,400,640]; these
test archives are **not** claimed to be drop-in Lightning exports. Keep the
viewer running. Decide on further low-power validation and the output geometry
before implementing the full coefficient sequence exporter or bulk collection.
