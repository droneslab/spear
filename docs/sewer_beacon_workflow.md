# Mono Sewer beacon workflow

The authoritative preset is
`examples/flashlight/sewer_beacon_workflow.json`. It fixes a mono 1920x1280
square-pixel raster, preserves 63 degrees horizontal FOV, and truthfully derives
44.4433546936895 degrees vertical FOV. The ordinary Unreal projection does not
produce 63x46 degrees at 3:2, so this workflow never claims that it does.

The beacon retains exact 60-degree full angular support
(`OuterConeAngle=30`). Production is locked to the independently approved
`InnerConeAngle=26` (52-degree fully bright core). Calibration provenance remains
unchanged: the bounded sweep contains 29, 28, 27, and 26 degrees without changing
outer support. The corrective
calibration uses the dedicated `clid_planar_calibration_60_full` profile at
intensity 250, distances 300/400/500 cm, fixed gain 4096, and attenuation radius
2000 cm. The largest 30-degree slant range is 577.350 cm (28.9% of the radius),
keeping the whole footprint well inside supported range. Settings remain fixed
within every off/on pair. Any future radial light function must be zero outside
30 degrees.

The approved `spear.sewer_planar_matrix.v3` result passed with a mean local
10–90 transition width of `2.561945533956589` degrees and distance spread of
`0.0064294508902946745` degrees for inner 26. These values are recorded in the
authoritative workflow preset and validated exactly.

To print (but not execute) the source-editor commands:

```console
python examples/flashlight/sewer_beacon_workflow.py plan \
  --path-file /path/to/immutable/sewer_path.json \
  --output-dir /path/to/output --include-k0
```

Add `--execute` only under the Experimenter role. Production is 595 frames at
nominal 10 Hz and realized `k=1.0`; the `k=0` replay is diagnostic. Runtime
metadata, frame sidecars, hashes, camera/light poses, transaction identities,
exposure, and light/cone readbacks are mandatory. Validation fails closed:
The path file must contain exactly 595 poses and its SHA-256 is checked during
planning, wrapper preflight, renderer loading, and final validation. Final
validation also derives every canonical pose hash from that digest-bound file
and requires exact equality with runtime-observed pose evidence.

Create the one-pose input at an isolated high-altitude location, aimed into
empty space, so the generated target is the only surface across the complete
30-degree footprint. For the Sewer map, use `(X=0, Y=0, Z=100000)` with zero
pitch/yaw/roll; `(0, 0, 200)` is inside the vendor scene and is not an isolated
calibration pose. The runtime gate remains authoritative: every capture must
record the `spear.planar_footprint_visibility.v2` trace contract, including the
start, constructed endpoint, and hit result for each center/perimeter trace, and
all 37 traces must be clear. The complete 12-pair / 24-capture calibration matrix (three distances, four bounded inner
angles, paired beacon off/on) is printed with:

```console
tools/spear-run sewer-beacon plan-calibration \
  --path-file /path/to/immutable_single_pose.json \
  --output-dir /path/to/calibration
```

Planning writes `calibration_pair_manifest.json`. Metrics require this manifest
and a pair identity, and verify the two metadata files, raw hashes, exact frame
sidecars, digest-bound canonical pose hashes, target mesh/material and runtime
transform, complete per-component scene-light isolation readback, exposure,
gain, cone/light readbacks, k states, and capture identities before subtraction:

```console
python examples/flashlight/sewer_beacon_workflow.py measure-planar \
  --manifest /path/to/calibration/calibration_pair_manifest.json \
  --pair-id d500_inner29 \
  --off /path/to/calibration/d500_inner29_off/frames/raw_bayer/frame_0000.bayer16le \
  --on /path/to/calibration/d500_inner29_on/frames/raw_bayer/frame_0000.bayer16le \
  --output /path/to/calibration/metrics/d500_inner29.json
```

The metric domain is a signed float32 difference of quantized synthetic
RGGB16LE code values divided by the fixed gain. It is not a retained
PF_FloatRGBA source-domain FP16 delta. A zero-code off sample paired with a
positive, unsaturated on sample is a valid physical dark reference. Saturated
samples and zero-code on samples are masked and reported in the counters.

Repeat that bounded measurement command for the 12 manifest pair identities,
then run the fail-closed selector:

```console
python examples/flashlight/sewer_beacon_workflow.py select-calibration \
  --manifest /path/to/calibration/calibration_pair_manifest.json \
  --metrics-dir /path/to/calibration/metrics \
  --output /path/to/calibration/matrix_summary.json
```

Selection uses the local `[InnerConeAngle,30]` transition normalized by the
adjacent inner plateau. The immediately adjacent valid pre-inner radial sample
is included only when interpolating a crossing at the inner boundary; coverage
and monotonicity remain scoped to `[InnerConeAngle,30]`. Every pair must have
at least 99.9% unsaturated
samples, at least 98% valid radial bins, at least 95% of projection-available
samples (and 1000 samples) in every transition radial bin, and at least 90%
of samples (and 3 samples) in every azimuth sector intersected by the actual
1920x1280/63-degree-HFOV projection. The expected sector set is derived per
candidate rather than assuming the vertically cropped annulus occupies all 36
sectors. Selection also requires a monotone profile, bounded centroid/azimuth
variance, one compatible manifest, and
candidate widths agreeing across distance within 0.25 degrees. Provenance,
configured-pair, projection, and evidence-consistency failures reject the
entire sweep. The selector requires `spear.planar_beacon_metrics.v2` and the
quantized synthetic RGGB16LE code-delta-divided-by-fixed-gain domain for every
report, rejects non-finite or out-of-range numeric evidence, and re-hashes each
manifest-bound off/on RAW artifact against the report digest. A quality failure
quarantines its inner-angle candidate across
all distances; selection proceeds among complete eligible candidates and fails
only if none remain. Local transition reports use contract
`spear.local_cone_transition.v2`, and matrix summaries use
`spear.sewer_planar_matrix.v3`.

```console
python examples/flashlight/sewer_beacon_workflow.py validate /path/to/output/k1
```

The dashboard keeps two acceptance domains separate. Real 113through frames are
auto-exposed BGR8; simulated previews must be labeled simulated AE/tone mapping
and cannot approve RAW. Static BayerRG16 P0/Pk data may only support
fixed-exposure monotonicity, black/saturation, CFA/channel, and normalized
response diagnostics. It cannot establish spatial registration or pixelwise
equivalence.

## Validated mono production milestone (2026-09-05)

Inspector independently approved the production RAW runtime-integrity dataset
at `/mnt/share/local/eph/infinigen-worlds/_spear_ue_builds/sewer-595-final-20260905T010121Z/output_retry`.
It contains exactly 595 contiguous mono 1920x1280 RGGB16LE frames and 595
matching sidecars. All 1,192 entries in `output-hashes.sha256` verify; the
manifest SHA-256 is
`6dea8db5d4c862315eaaadd8b00fab628d41746ad5ed36785209c91ca4c2edc5`, and the
metadata SHA-256 is
`5a098207de9866815cbb48a6ab513b411934bdc9b48fdeb847217b4f6f0fe5aa`.
The immutable trajectory/path SHA-256 is
`73cfd332bf1cc89d3401e9477b5ea6ff03ad2e6331428416a2dfdf589b895521`.

The accepted contract is nominal 10 Hz timestamp cadence (not measured
wall-clock throughput), fixed exposure, HFOV 63, square-pixel aspect 1.5,
`k=1`/reference and runtime intensity 1500, and inner/outer cone readbacks
26/30 degrees. Runtime transaction and engine-frame identities are synchronized
for every frame, and both the strict validator and Inspector approved the
dataset. Stereo remains unimplemented: implement and separately validate the
existing `camera_rigs[]` plus per-eye synchronized-transaction seam before
claiming stereo output.

The accepted capture log contains 1,712 Nanite/translucent
`M_CrackDecalMaster` warnings. They are a visual-fidelity follow-up and do not
invalidate RAW integrity. Report and preview evidence is available at
http://100.90.92.76:8766/. The 113through root has no standalone still, so the
current report references its manifest/MCAP rather than making a direct image
comparison.

Stereo is explicitly the next phase. The durable extension seam is a future
`camera_rigs[]` configuration plus per-eye synchronized transaction evidence;
this workflow creates only the mono rig.
