# Beacon realism goal — direct execution

User explicitly asked to step out of Tower, work directly, inspect real and simulated images with vision, fix the beacon, and deliver a sewer flythrough video. NAS `/mnt/share/nas/eph` is strictly read-only. Preserve existing dirty implementation and assets; no commits authorized.

Active evidence workspace: `.control-tower/runs/beacon-realism-20260906/`.

The previous report correction was useful progress, but visual realism remained FAIL. The old 595-frame path travels only about 6.7 m toward a fan and is not a sufficient scenic tour.

Direct visual inspection of 113through frames 0 and 297 confirms the real beacon DOES show a cone boundary on nearby walls. Do not widen the 60-degree light merely to cover the 63-degree rectangular camera. Improve distance falloff, material/specular response, bounce, surrounding illumination, and exposure.

Read-only static comparison selected complete 220/220-pair Birch-Puma, Rose-Owl, and Oak-Heron Davis runs. Local derivatives pair P0/P1 at identical 16667 us, 12 dB, R001, left. Explicit OpenCV RGGB demosaic + fixed standard sRGB transfer; no per-image normalization. Manifest and source hashes are in the local references folder. Static data may represent older hardware; it does not by itself establish the new beacon angular profile. Lotus-Puma remains excluded.

Probe01 tried inverse-square, 1500 intensity, 30 m attenuation, indirect scale 1, 26/30-degree half cones, 2 cm source, scene-light scale .02, Lumen hardware ray tracing and viewport AE. Failed before capture: viewport actual 888x500, HFOV 78.446 instead of 1920x1280/63. Added `-forceres` in isolated wrapper for probe02. No product defaults changed yet. Runtime source editor and project reuse current uncommitted raw backend; experiments are isolated new files so no stale HEAD worktree or asset copy is substituted.

## Verified progress

- Probe02 forced resolution correctly but HFOV still read 69.165 because default spectator camera aspect reset to 1.33333. UE5.5 PlayerCameraManager.cpp confirms POV.AspectRatio is reset from DefaultAspectRatio each update. Probe03 sets the manager default to 1.5 and passes 1920x1280/63-degree checks; product replay now applies this and `-forceres` for viewport captures.
- Explicit candela units matter: UE5.5 SpotLightComponent.cpp multiplies candelas by 10000 and legacy unitless by 16 with inverse-square enabled. Old 1500 unitless was only 2.4 cd. Survey01 at 1500 cd exposed an enormous white circular fog veil in all 13 authored views. Survey02 disabled only the beacon fog coupling (plus intensity reduced to 300 cd); material detail reappeared.
- Authored sewer post-process volume had min=max exposure 1, bias +2.5, FFT bloom intensity 1, dirt mask intensity 3.2. Thus enabling AE at the CLI did not unlock the map's fixed exposure. Survey03 unlocked histogram exposure (-6..16 EV, bias 0, percentiles70/90), bloom .15; nearby textures and metal no longer clipped white. Product opt-in physical profile now applies these display-only runtime settings and disables bloom dirt mask. Manual/RAW stays fixed.
- Inspected real paired references and 13 authored sewer locations using VLM. Generated smooth 30-second/900-frame/30fps central chamber route and a 13-frame preflight. Route01 shows a clear scenic traverse from catwalk view toward control panels, without sampled geometry intersection. Full continuous path still needs movie inspection.
- Added opt-in `beacon_physical_60`: 300 cd, inverse-square, 30 m attenuation, indirect scale 1, 26/30-degree half cones, 2cm source, volumetric scattering 0. Legacy defaults retained. Shared profile controls cover live and replay; physical units/scattering are fail-closed and read back on real UE proxy.
- Focused tests passed 233 before additional config/exposure tests. Broad selected tests being refreshed in `regression.log`.
- Added replay `--user-config` for reproducible direct source-editor launch without monkeypatching configuration.
- Route02 attempted runtime fallback for specifically named SM_Pillar04/SM_CornerCrack03 Nanite decals; actor-map enumeration hit default 2s RPC timeout, orderly shutdown followed. Route03 reruns with local timeout30s and integrated product controls; tmux `beacon-realism-route03`, log `route03.log`. No source assets edited.

## Follow-up evidence

- Full regression suite: 411 tests passed in 76.716s (`full-tests.log`); selected suites 278 passed.
- Route04 completed all three detailed poses and orderly shutdown. Exact StaticMesh pointer matching applied runtime Nanite fallback to 34 components; actor-name matching in route03 had applied zero. Visually inspected midpoint and end, with clear surfaces/specular response and no uniform fog veil. Wall damage/posters remain authored scene details, not a proven texture-corruption bug.
- Reconfirmed Lotus-Puma manifest: only 100/220 pairs, error `KeyboardInterrupt`. Not a healthy reference.
- Reopened original RAW 297/594: realism still FAIL. New derivatives use explicit `COLOR_BayerRGGB2BGR` plus fixed sRGB transfer, correcting both the earlier short-alias channel ordering and gamma-1 display mismatch. No source RAW changes. Visible gray veil persists after proper display and is not merely a dark-preview artifact.
- Updated review served at `http://100.90.92.76:8767/` in tmux `beacon-realism-http`; old port8766 report now links to it with a superseded warning. New page and source provenance live in this run directory. NAS remains strictly read-only.
- Full movie is running in tmux `beacon-realism-movie01`; exact command `run_movie.sh`, log `movie01.log`, exit status `movie01.exit` when finished. 900 samples, 30 fps, 1920x1280 mono, physical profile 300cd, scene scale0.1, 3 settle frames, 5s nominal warmup. Source-editor backend with runtime decal fallback; no assets saved.

## Movie delivered; RAW follow-up in progress

- Movie01 completed 900/900 frames and exit0, then H.264 yuv420p faststart encoding and full decode passed. Video: `sewer_beacon_flythrough.mp4`, 37,001,646 bytes, SHA-256 `5c937f8ceff7ae1c9474b2e9ab85e6176ddf164d0efed1e1dcde1b9bb39344f5`, 30 seconds at30fps, 1920x1280. Verified HTTP200 at `http://100.90.92.76:8767/sewer_beacon_flythrough.mp4`.
- VLM inspected actual movie frames0/100/200/300/400/500/600/750/899 plus adjacent226/227 (largest frame-difference checkpoint), and the nine-frame contact sheet. No sampled camera/geometry intersections or old uniform gray fog veil; surface highlights and bounce are visible. No claim of measured hardware calibration or perfect photorealism. Existing vendor material/art quality remains a limitation.
- Runtime metadata confirms actual1920x1280, cameraHFOV63, spotlight52-degree inner full cone /60-degree outer full cone, colocated light/camera and verified transforms. Analytic camera model and actual runtime readbacks are separate fields; do not misread the analytic field's `runtime_readback_performed=false` as absence of runtime evidence.
- `movie-verification.json` contains full decode statistics. Maximum near-white pixel fraction across decoded movie frames is0.00011556 (0.01156%); this display-domain number is NOT RAW saturation evidence.
- Initial RAW probe01 did not launch Unreal: conflicting mutually exclusive AE flags in the isolated wrapper. Fixed wrapper with `BEACON_RAW=1`; probe02 now runs manual exposure/history-disabled RAW, 3 start/mid/end poses, same physical beacon and runtime Nanite fallback. Exact command `run_raw_probe02.sh`, log `raw_probe02.log`. No production defaults changed for this wrapper correction.

## RAW-specific finding and next decision

- Raw_probe02 completed3/3 and exit0. Shared standalone validator passed; all capture/getter/pose/hash/geometry/exposure gates retained. Metadata SHA-256 `d552af87d86d6de92169f4152cc8cd06caec28d00150bb1c83104dde3916a20a`. Gain4096, mean code292.9..1447.7, maximum clipped fraction0.00001546224 (0.001546%). `raw_probe02_review.json` and three fixed-sRGB derivatives are local.
- VLM inspected all three fresh RAW derivatives. They no longer have the old gray fog disk, but their material/lighting appearance is noticeably weaker than the viewport. Visual matching is NOT accepted; no300-frame companion was launched merely because the integrity validator passed.
- Audited exact installed UE5.5 source: `Engine/Source/Runtime/Renderer/Private/SceneCaptureRendering.cpp` around900 explicitly sets GI/reflection methods to None for scene captures before blending component post-process settings. Around1424 it requires view state (`bCaptureEveryFrame` or `bAlwaysPersistRenderingState`) for Lumen data. Our `ConfigureCLIDRawLinearCapture` explicitly sets post-process blend weight0 and both persistence/every-frame flagsfalse. This is a genuine difference between strict RAW and the viewport, not fixed by tuning beacon intensity. Other texture/streaming differences are not fully diagnosed; do not attribute all detail loss exclusively to Lumen.
- Preserve the existing scientific no-history RAW contract and validators. User direction is needed before introducing a separate photorealistic RAW mode that allows persistent Lumen lighting state. Such a mode must remain scene-linear, expose its history/exposure semantics, and not masquerade as old strict RAW acceptance.
- Video goal deliverable has been handed over with HTTP200 and full decode evidence; broad RAW visual-equivalence work is NOT complete. Goal remains active, not marked complete or prematurely blocked. No Unreal process should remain after probe02; only the report server is intended to stay running.

Next best action: discuss the separate Lumen-enabled RAW mode versus preserving strict no-history rendering. Do not launch a longer strict RAW run and present it as matching the photographic video. Source edits are narrow changes in already dirty files; no Git commit, NAS write, or source asset save.

## Continuation: RAW texture residency fixed without relaxing capture policy

The prior turn was progress (video delivered and RAW limitation diagnosed). While the Lumen-mode choice remained unanswered, a safe additional probe moved/warmed the main viewport at each of3 RAW poses, leaving all strict component settings unchanged. `raw_stream_probe01` exited0 and passed the standalone validator. VLM inspection showed fine control-panel buttons, sign lettering, pipe corrugation and concrete textures return. This confirms a separate residency/view-warmup contribution; Lumen alone does not explain all prior detail loss.

Implemented opt-in replay `--raw-main-view-warmup-frames` (default0, RAW-only, nonnegative). It aligns the main camera, forces requested viewport resolution, renders the requested warmup frames per sample, includes them in the engine-frame budget, and records the option in render metadata. It does NOT enable RAW temporal history, change exposure, or enable Lumen. Additional steps can advance scene animations; documented explicitly.

Integrated runtime `raw_stream_integrated` completed3/3 and exit0 using the actual product option, not the diagnostic capture wrapper. Shared standalone validation passes; metadata SHA-256 `7ba65b3710c683d67ba00f1238910da97624c162d116c680c3e10fd75be487ff`, gain4096, max clipped fraction0.00004964193 (0.004964%). VLM checked the integrated final-pose derivative and confirmed restored fine detail. Evidence: `run_raw_stream_integrated.sh`, `raw_stream_integrated.log`, `raw_stream_integrated_review.json`.

Full regression suite now413 tests passed in76.137s (`full-tests-streaming.log`);80 focused replay tests passed. `git diff --check` passed for touched replay/test/docs files. No C++ or validator changes. Corrected HTML now includes a before/after residency comparison and retains RAW visual-match NOT accepted.

Next remains the user decision requested at prior handoff: allow a separate Lumen-enabled RAW mode or retain strict no-history behavior. This continuation made concrete progress but did not resolve that semantic choice. Do not silently treat an automatic goal continuation as approval for the new RAW contract. No simulation job is intended to remain running; HTTP8767 remains available.

## Goal blocked pending RAW-mode decision

The same unanswered RAW lighting-history decision has now persisted across three consecutive goal turns. The preceding turn made real progress on texture residency; this audit found no further in-scope implementation that resolves Lumen fidelity without deciding the new capture semantics. Marked the goal blocked, not complete.

Revalidated current evidence: movie SHA-256 still `5c937f8ceff7ae1c9474b2e9ab85e6176ddf164d0efed1e1dcde1b9bb39344f5`; report HTTP200;413-test passing log present; no Unreal/probe/encoder process remains. Do not restart finished jobs. The HTTP server is intentionally available for user inspection.

Resume when the user decides whether to add a separate scene-linear RAW mode with persistent Lumen lighting state while retaining the existing strict no-history mode. The new mode would need its own explicit runtime/metadata validation and a visually checked RAW sequence; it must not inherit the old mode's acceptance by assertion.

## User authorized Lumen RAW companion (September 6)

User: "Then hop back into goal mode and get on with it. I'd like the same trajectory you showed me video in RAW so I can see both." This resolves the preceding decision blocker. Continue direct work under the prior explicit Tower exception; NAS remains read-only and no commits are authorized. Goal tool still reports blocked and cannot be programmatically resumed; `create_goal` rejects replacement while unfinished. This tool-state limitation does not block the authorized work.

Exact delivered trajectory is `route_movie.json`, 900 poses at nominal30fps,1920x1280 mono, cameraHFOV63/lightfullcone60. Do not replace it with the earlier595 route or300 resampling. Separate opt-in C++ `ConfigureLumenRawLinearCapture` retains Lumen state and PPblend1, with scene-colorHDR/Float16/linear/exposuredisabled capture. Strict configuration/getter remains history-free and explicitly rejects Lumen mode. Exact-view hook records selected Lumen methods, view state and capture flags. Build succeeded in27.54s (`build-lumen-raw.log`). New standalone runner `examples/flashlight/render_lumen_raw_path.py` and separate read-only inspector avoid weakening strict CLID policy. Writes original Float16RGBA plus fixed-gain Bayer, not native sensor RAW. Orientation remains honestly unverified by a packaged asymmetric chart. Stereo later.

418 tests passed (`full-tests-lumen.log`), including5 new mode/strict-rejection tests. First probe stopped at a missing Python reflected-signature allowlist entry for the new getter; corrected exact no-argument signatures and launched fresh `lumen_probe02`. Full trajectory remains pending runtime/visual probe acceptance. New mode never inherits strict CLID acceptance.

### Full Lumen RAW capture completed; packaging in progress

`lumen_probe02` completed3/3 and passed its separate inspector. Fresh `lumen_movie01` then captured all900 exact `route_movie.json` poses,1920x1280 mono, nominal30fps. It exited0 and cleaned up Unreal. Each frame includes unmodified Float16RGBA `.npy` plus fixedgain4096 Bayer16 and runtime sidecar. All900 passed recomputed mosaic/hash validation, Lumen rendered-view checks, exposure1, dimensions63HFOV/full60cone, and monotonic completed-buffer identities. Source path SHA256 `00ab3d7766bcbfe15375afdb42f4c416c4c29c461480e85a9f75613c0427fdf8`; capture metadata SHA256 `db1b1aa08aa2621039afb490ec17bd344de903d8bdba9f4ea1523d375ea4d373`. Maximum Bayer clipping0.0225423%. Compared to the original movie's actual runtime poses, max positiondelta0cm and max angularcomponentdelta0.000848deg. `lumen_movie01_review.json` holds the full independent audit.

VLM inspected full-resolution developed views0,100,200,300,400,500,600,750,899: matching upright route, no sampled camera clipping/old grayveil, surface response and wet-floor reflections present. Fine wires/lights/hoses show aliasing without imageAA; fixed +4EV viewing development brightens close surfaces versus originalAE. These differences and patchy vendor wall textures are disclosed, not treated as perfect photorealism. `lumen-visual-review.json` records limits. RAW remains untouched. `finish_lumen.py` is encoding both fullres developed preview and side-by-side comparison, then full-decodes both and packages Bayer ZIP. Float16 parents remain separately available locally/HTTP. Final419-test suite passes (`full-tests-lumen-final.log`), plus6 focused tests and12 renderer-contract tests pass after final signature allowlist update. No NAS writes/assetsaves/commits.

### Final delivery verified

`finish_lumen.py` exited0. Both new MP4s decoded all900frames at30fps. Bayer-only ZIP CRC check passes. Delivery at `http://100.90.92.76:8767/raw-comparison.html`; root report now prominently links it and labels earlier strict-mode diagnostics historical. HTTP200 verified for page, both videos, ZIP, Float16 sample; downloaded Bayer sample bytes/hash match local evidence. Tailscale address freshly checked. Server remains tmux `beacon-realism-http`; no Unreal/capture/encoder remains.

- DevelopedRAW fullres MP4: `sewer_lumen_raw_developed.mp4`,86,527,619bytes, SHA256 `028633e1d3e3892e862c73bc31f046ae63120d176d06aabfed959042a1fef6b9`.
- Side-by-side original/RAW-developed: `sewer_video_vs_raw.mp4`,34,629,155bytes,1920x688 including labels, SHA256 `8e414bb413d6a63b20dd3464124f5eb3d1d79b9ee9c4d03a0842c4e63cc1d13a`.
- Bayer ZIP: `sewer_lumen_raw_bayer.zip`,2,732,111,108bytes, SHA256 `f39ebd74947b22f575d6f99568f649a6593a365daa2cce92a055b4eca7b62756`. Float16RGBA parents remain outside this Bayer-only archive in `lumen_movie01/frames/linear_rgba/`.
- Build/source hashes and tests: `lumen-build-provenance.json`. Built plugin SHA256 `18551c2be87e2aa3163177c7029be1945dee62e32b23afa0cd21d367f184bd6f`.

Additional VLM checks785/786 cover maximum decoded developed-preview framechange9.74/255: geometry remains continuous; fine-pattern aliasing/shimmer is disclosed. Decoded side-by-side600 checked for matching layout and correct labels. Total11 RAW-frame visual samples. All RAW parents are unchanged; display development is fixed and explicit. Goal's new requested RAW companion is now handled. No hardware calibration/stereo/native RAW equivalence is claimed.
