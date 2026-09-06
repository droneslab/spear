# Physical beacon rendering

`beacon_physical_60` is an opt-in profile for live and recorded-path rendering.
It uses a 60-degree full cone, 52-degree full inner core, inverse-square falloff,
300 candela intensity, 30 m attenuation radius, 2 cm source radius, normal
indirect bounce, and zero direct coupling into volumetric fog. The intensity is
a reference-informed visual starting point, not a measured hardware calibration.
Existing collection/calibration profiles retain their previous defaults.

For a photographic display preview, select the profile and enable auto exposure:

```text
--flashlight-profile beacon_physical_60 --enable-auto-exposure --enable-render-history --live-lighting-mode realistic
```

The existing `--beacon` launcher preset is intentionally unchanged. Explicitly
select the new profile when trying this work. On the current machine:

```bash
spear live sewer --editor --beacon -- \
  --editor-executable /home/yashturkar/UnrealEngine-5.5.4-source/Engine/Binaries/Linux/UnrealEditor \
  --flashlight-profile beacon_physical_60 \
  --enable-auto-exposure --enable-render-history \
  --scene-light-intensity-scale 0.1 \
  --resx 1920 --resy 1280 --camera-hfov 63
```

This interactive command's construction is checked, but exact live viewport
dimensions must be checked on the user's display; the 1920x1280 runtime evidence
below is for recorded-path replay. The experiment's two-mesh Nanite fallback is
currently in the isolated probe wrapper, not this live command.

This profile unlocks authored fixed exposure in post-process volumes at runtime:
histogram metering, -6..16 EV range, zero exposure compensation, reduced bloom,
and no bloom dirt mask. The Sewer map previously had minimum=maximum=1,
+2.5 stops compensation and a strong dirt mask. Merely enabling the renderer's
AE switch did not override those map settings. Runtime before/after settings
are retained in replay metadata. No source map assets are saved.

Manual/RAW capture does not apply these exposure overrides. RAW files remain
synthetic Bayer samples from renderer scene color; the photographic video is
a tone-mapped display product. Stereo is a later extension; the current target
is mono 1920x1280, 63-degree horizontal FOV, derived 44.443-degree vertical FOV.

The replay CLI accepts `--user-config PATH` (repeatable) to launch a particular
source editor. Viewport replay forces the requested render resolution and sets
the spectator camera manager's aspect ratio so 1920x1280 does not silently
become a desktop-sized viewport or a different horizontal FOV.

Physical controls can be overridden explicitly:

```text
--flashlight-intensity-units Candelas --intensity 300
--flashlight-volumetric-scattering 0
```

Physical units require inverse-square falloff. Missing runtime unit/scattering
setters are errors; legacy unitless profiles do not require those setters.

Evidence from the September 6 work is in
`.control-tower/runs/beacon-realism-20260906/`. Real CLID sources under
`/mnt/share/nas/eph` are read-only; all derived reference images and results are
written locally. Use complete run manifests before selecting static examples;
the interrupted Davis Lotus-Puma run must not be used as a healthy reference.
The 113through sequence establishes visual beam behavior; older static datasets
do not establish the new hardware's angular response.

## Delivered preview and strict RAW limitation

The September6 flythrough is `sewer_beacon_flythrough.mp4` in that evidence
directory: 900 decoded frames, 30fps, 30seconds, 1920x1280, H.264/yuv420p with
faststart. SHA-256:
`5c937f8ceff7ae1c9474b2e9ab85e6176ddf164d0efed1e1dcde1b9bb39344f5`.
The corrected report and movie are served on this host's current Tailscale IP
at `http://100.90.92.76:8767/` (tmux `beacon-realism-http`). Recheck the current
`tailscale0` address before restarting; the address is not a permanent contract.

Three fresh `raw_probe02` frames pass standalone RAW integrity with gain4096
and a maximum clipped sample fraction of0.001546%. They are **not visually
accepted as equivalents of the viewport video**. The current strict component
sets `PostProcessBlendWeight=0`, `bAlwaysPersistRenderingState=false`, and
`bCaptureEveryFrame=false`. UE5.5 `SceneCaptureRendering.cpp` disables scene
capture GI/reflections by default and requires view state to allocate Lumen
scene data. Thus the viewport's Lumen appearance is not automatically available
in strict RAW, even with identical beacon settings.

Do not silently relax the existing RAW validators or claim that enabling a
better light profile closes this gap. The user subsequently authorized the
separate Lumen scene-linear mode below. The legacy RAW mode and its acceptance
contract remain unchanged; its three-pose results are historical strict-mode
evidence, not acceptance of the new mode.

### Optional RAW texture-streaming warmup

`--raw-main-view-warmup-frames 60` moves the main viewport to each recorded RAW
pose and renders60 warmup frames before capturing. A three-position probe
restored missing fine texture detail without changing the strict RAW component
or its integrity gates. This option defaults to0, is restricted to RAW replay,
forces the requested main-view resolution, adds the extra steps to the engine
frame budget, and records its use in render metadata.

This is texture residency assistance, not Lumen enablement or an exposure fix.
Extra engine steps can advance fans, water, or other animated scene content;
nominal output timestamps are not wall-clock or animation-time certification.

Integrated runtime verification: `raw_stream_integrated` completed all3 poses
and passed the unchanged standalone RAW validator; VLM inspection confirmed
restored fine detail. The full regression suite now passes413 tests. This does
not itself close the separate Lumen/RAW visual-equivalence question.

## Separate Lumen scene-linear replay

`render_lumen_raw_path.py` explicitly opts into persistent Lumen GI/reflection
state. It saves the original pre-tonemap Float16 RGBA renderer output (`.npy`)
and its fixed-gain synthetic RGGB16 mosaic (`.bayer16le`, little-endian).
Capture eye adaptation, tone mapping, gamma, white balance, motion blur and
image AA remain disabled. The main viewport can use photographic exposure;
that is independent of the capture's renderer-observed pre-exposure of1.
This is not native sensor RAW or strict history-free CLID output.

Example for the exact delivered900-pose movie path on this machine:

```bash
PYTHONPATH=python /home/yashturkar/miniconda3/envs/spear-env/bin/python \
  examples/flashlight/render_lumen_raw_path.py \
  --path-file .control-tower/runs/beacon-realism-20260906/route_movie.json \
  --user-config .control-tower/runs/sewer-595-final-20260905T010121Z/source_editor_config.yaml \
  --output-dir /YOUR/NEW/LOCAL/OUTPUT \
  --fps 30 --width 1920 --height 1280 --camera-hfov 63 \
  --intensity 300 --scene-light-intensity-scale 0.1 \
  --main-view-warmup-frames 1 --lumen-settle-captures 3 --startup-frames 90 \
  --sewer-decal-fallback
```

The output directory must not already exist. The sewer fallback affects only
the two known translucent crack meshes at runtime and never saves assets.
Warmups keep texture residency and lighting state; extra engine ticks advance
animations. Poses and nominal timestamps match the source path, but animated
objects need not match the earlier movie's exact engine time. Mono now; stereo
remains future work. RAW can look dark on a display without exposure/development.

Read-only independent verification recomputes every Bayer payload from its
Float16 parent, checks both hashes, exact recorded poses, completed-buffer
identities, runtime camera/light alignment, and the separate Lumen contract:

```bash
PYTHONPATH=python /home/yashturkar/miniconda3/envs/spear-env/bin/python \
  examples/flashlight/inspect_lumen_raw_path.py /YOUR/LOCAL/OUTPUT \
  --reference-path .control-tower/runs/beacon-realism-20260906/route_movie.json
```

The backend still declares orientation unverified by a packaged asymmetric
chart. Visual orientation/route checks are separate evidence, not a replacement
for that calibration. Scene radiometry is not calibrated to physical CLID
hardware. Display derivatives must disclose their exposure and tone curve and
must never be substituted for either RAW artifact.
