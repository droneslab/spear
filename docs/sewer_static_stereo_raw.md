# Sewer static stereo RAW

Ideal synthetic RGGB derived from scene-linear FP16 Lumen captures, with
measured geometric calibration. Hardware beam shape, sensitivity, spectral
response, noise and black level remain uncalibrated; wall calibration is pending.
Exposure brackets are scaled derivatives, not independent sensor integrations.

## Existing data and viewer

The v1 dataset is at
`.control-tower/runs/sewer-stereo-scenes-20260906/full-direct02`.
It contains 5 locations, 11 powers (0–100 inclusive), 5 exposures (1/2/4/8/16 ms),
two eyes, and 1920x1200 uint16 RGGB. Review found dark-reference disagreement
and incomplete validation. This is legacy exploratory data, **not v2 accepted
data**. Do not relabel or overwrite its RAW files or manifest.

Viewer: <http://100.90.92.76:8768/>. New `previews_v2` derivatives are full
resolution, DN/65535 then gamma 1/2.2 at default 1x brightness. Optional display
gain is labeled and affects the 8-bit preview only. Magenta marks saturated
RAW samples, not display clipping. No per-image normalization.
`sewer_stereo_raw.write_browser(root)` rebuilds legacy viewers without
granting the captures a new acceptance verdict.

## v2 quality gates

Runtime status (2026-09-06): the default-quality source-engine preflight
correctly stopped at the corridor's initial beacon-off state after 120 captures.
Final comparisons had about 0.66–0.93% mean relative pixel variation, above the
0.3% gate. Diagnostic originals and warped frames are preserved under
`.control-tower/runs/sewer-quality-v2-preflight-final-20260906/failed_convergence`.
No v2 dataset is accepted. Do not treat the following commands as already
runtime-qualified production recipes.

- Main viewport moves to every location for texture warm-up.
- Every power in ascending and descending sweeps must converge: three frames,
  adjacent and endpoint comparisons; minimum 6 and maximum 120 captures.
  No automatic threshold relaxation.
- Save convergence windows; independently recompute acceptance from pixels.
- Compare initial dark references with settled on-to-off and exported off
  images. Dark-relative mean error limit 5%; reverse-sweep limit 3%.
  These are engineering thresholds, not hardware accuracy claims.
- Independently join frozen times and parent transactions to geometry records.
- Bind capture helpers, physical profiles, renderer/plugin binaries, engine
  shaders, project source assets/configs and patch inputs. Viewer function
  changes alone do not invalidate preflight.
- Read back radius, inverse-square mode, bounce, scattering, source size,
  shadows, intensity, units and cone angles.

The poses remain candidates. In particular, `reflective-water` has not been
established as a meaningful water view. Do not claim five validated semantic
scene types until the selection is corrected/approved.

## Reproduction

Use the patched UE5.5.4 source editor and built project plugin. These v2 Python
fixes require no new C++ build. `--capture-binary` must be the configured
UnrealEditor executable, not just the plugin .so. Both stages must use the
same configs and bound dependencies. Hashing assets/libraries can take minutes.

```bash
cd /home/yashturkar/Workspace/spear
/home/yashturkar/miniconda3/envs/spear-env/bin/python examples/flashlight/render_sewer_static_stereo_raw.py \
  --stage chart-preflight \
  --output-dir /mnt/share/local/eph/sewer-stereo-v2-chart \
  --user-config editor/sewer_source_editor_config.yaml \
  --capture-binary /home/yashturkar/UnrealEngine-5.5.4-source/Engine/Binaries/Linux/UnrealEditor \
  --rig-dir /home/yashturkar/Downloads/camera-rig_20260816_145419 \
  --sewer-decal-fallback
```

Only after successful preflight and visual acceptance:

```bash
/home/yashturkar/miniconda3/envs/spear-env/bin/python examples/flashlight/render_sewer_static_stereo_raw.py \
  --stage full \
  --output-dir /mnt/share/local/eph/sewer-stereo-v2-full \
  --preflight-artifact /mnt/share/local/eph/sewer-stereo-v2-chart/manifest.json \
  --user-config editor/sewer_source_editor_config.yaml \
  --capture-binary /home/yashturkar/UnrealEngine-5.5.4-source/Engine/Binaries/Linux/UnrealEditor \
  --rig-dir /home/yashturkar/Downloads/camera-rig_20260816_145419 \
  --sewer-decal-fallback

/home/yashturkar/miniconda3/envs/spear-env/bin/python examples/flashlight/inspect_sewer_static_stereo_raw.py \
  /mnt/share/local/eph/sewer-stereo-v2-full --write-browser
```

Output directories must be new and local. NAS is read-only. Convergence and
reverse-sweep evidence increase storage/time. The v2 auditor rejects v1 data
rather than inventing missing evidence.

Optional `--offline-lumen-quality` increases screen-probe sampling density and
temporal accumulation (downsample factor 8, tracing resolution 16, 32 accumulated
frames). It does not alter beam energy/shape, and does not bypass any gate.
This is an experimental quality option, not established accuracy. For a bounded
single-location investigation use `--stage preflight --diagnostic-location corridor`;
this diagnostic cannot authorize a full capture. An offline-quality diagnostic
is recorded at `.control-tower/runs/sewer-quality-v2-offline-probe-20260906`.
That diagnostic also stopped at the initial off state after 120 captures:
roughly 0.62–0.78% relative mean variation remained. It is not a demonstrated
fix for dark-state stability and remains opt-in. No full recapture was started.
Further renderer/integration work is needed independently of the pending
hardware wall calibration; loosening a gate is not that work.

## Interactive inspection

```bash
spear live sewer --editor --beacon
```

Now selects the source editor, physical 60-degree profile, 3400 cd at full
power, 30 m range and 0.1 ambient scene-light scaling. The packaged-game path
is rejected for this mode because it is not equivalent.

The live viewport is still tone-mapped and uses different exposure and camera/
light placement from the calibrated stereo capture. It is a lighting inspection
tool, **not a RAW-equivalent display**. The assumed beam profile remains
uncalibrated; matching software settings does not establish hardware accuracy.
