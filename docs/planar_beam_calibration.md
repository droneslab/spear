# Planar beam calibration

The flashlight orbit runner can generate a calibration target at runtime without
creating or changing a map. It places a 1000 cm by 1000 cm plane using Engine's
`BasicShapeMaterial` 500 cm along the camera/light axis. Its appearance and
uniformity are runtime-unverified. The prescribed camera pose is 100 m above the
`minimal_default` scene, points horizontally at the plane, and remains fixed for
every capture. This high-altitude setup is intended to avoid intervening geometry;
packaged depth evidence must confirm that the plane is unobstructed.

Run the light-off/light-on calibration pair from the repository root:

```bash
python examples/flashlight/run_orbit_collection.py \
  --mode render \
  --map minimal_default \
  --width 1282 --height 888 \
  --camera-hfov 63 --camera-vfov 46 \
  --flashlight-profile clid_planar_calibration_60_full \
  --outer-cone-angle 30 \
  --disable-auto-exposure --disable-scene-lights \
  --render-lighting-mode validation \
  --planar-calibration-target \
  --planar-target-distance-cm 500 \
  --planar-target-width-cm 1000 --planar-target-height-cm 1000 \
  --orbit-duration-seconds 1 --fps 1 \
  --orbit-spec-file examples/flashlight/planar_calibration_orbit_spec.json \
  --light-settings-file examples/flashlight/planar_calibration_light_settings.json \
  --output-dir planar_calibration_output
```

This command intentionally selects `minimal_default`; it does not inherit the
orbit workflow helper's cafeteria map. Likewise, its explicit
`clid_planar_calibration_60_full` profile is the low-intensity calibration
default. The general orbit workflow defaults to `real_handheld_16in_16in`, and
the Python orbit runner itself defaults to `clid_collection_60_full`. These are
separate entry-point defaults, not interchangeable calibration settings.

`InnerConeAngle=29` and `OuterConeAngle=30` are Unreal half-angles. The profile
therefore has a 58-degree fully bright inner cone and a strict 60-degree outer
cutoff, with only a one-degree penumbra on each side. The profile fixes exposure
and uses a low 250 intensity to limit saturation.

For the canonical 1282x888, 63° × 46° tangent-plane model, the analytic
expectations are 90.4550160804% of frame width and 80.6024333052% of rectangular
area for the 29° bright core, and 94.2150010841% of width and 84.8548619102% of
area for the 30° outer support. These are geometry expectations, not a substitute
for packaged runtime readback or image validation. The calibration and live
profiles `clid_planar_calibration_60_full`, `realistic_live_flashlight`, and
`realistic_live_flashlight_2x` retain strict 29°/30° geometry;
`soft_flood_validation` and other physical-beam
profiles intentionally retain their distinct settings. Production
`clid_collection_60_full` is independently approved and locked to 26°/30°.

When overriding only the outer angle, remember that the existing invariant
requires `inner_cone_angle <= outer_cone_angle`; a narrower custom cone must
override both values. A controlled packaged retest with direct runtime
`InnerConeAngle=29.0` and `OuterConeAngle=30.0` readback remains the calibration
acceptance follow-up; Sewer production requires 26.0/30.0.

The PNG output is rendered RGB, not Bayer sensor raw. Each setting's `metadata.json`
records the generated target dimensions, pose, camera-to-plane distance, source
assets, fixed-exposure state, cone semantics, and actual packaged-runtime optics
readback where Unreal exposes it.

For the packaged viewport timing rerun, repeat the preserved command in
`.control-tower/runs/clid-optics-rerun-20260809T042038Z/run_viewport.sh`. Camera
manager metadata remains explicitly unverified if packaged Unreal does not expose
the live object or requested fields; analytic camera values are never substituted
for runtime readback.
