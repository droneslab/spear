# Known Risks

## Current stereo workflow risks (2026-09-06)

- Static capture is not accepted: default, denser-probe and temporal-AO
  diagnostics fail the unchanged initial-dark stability gate. Do not promote
  experimental presets or relabel legacy v1 data as passing.
- The full existing 301-pose route now passes; a fresh controller-taught path
  and physical-controller exercise remain separate acceptance gaps.
- Geometric calibration is measured; radiometry/noise/beam spill remain ideal
  models pending the user's controlled white-wall data.
- Source-engine compilation and real-RHI scene-linear capture are now verified;
  older statements below that compilation is unavailable are historical.
  This does not prove packaged runtime qualification or CyberMarket repair.
- Raw harness-history check-in policy is awaiting user clarification; preserve
  all local transcripts/logs and do not bulk-stage them while it is unresolved.

## CLID collection program (2026-08-09)

- **Info (closed for CLID collect):** the collection orchestrator uses owned roots, atomic manifests, strict validation, and tamper-resistant resume. The separate legacy `run_orbit_collection.prepare_setting_output_dir` deletion path remains outside this completion and must not be conflated with `spear collect`.
- **High:** current repeat/orbit RGB is final-tone/HighResShot PNG, not verified scene-linear/raw CLID input.
- **Info (closed for CLID collect):** autonomous two-or-more-environment, four-condition recorded-path orchestration, atomic manifests, and checksum-based resume are implemented and dry-run validated. Runtime execution and output acceptance remain open.
- **High:** replay FOV does not guarantee 63°×46° across capture paths. Unreal cone arguments are half-angles; strict 60° full cone requires 30° outer half-angle, with edge/corner coverage implications.
- **Warning:** the paper does not specify preprocessing, normalization, packing, or a released file contract. SPEAR choices must be explicit and versioned.
- **Critical:** packaged CLID acceptance is blocked before runtime validation by corrupt `/Game/CyberMarket/Textures/T_CokeBattery_N` source mip data (`PayloadSize=0`, expected `67,108,864` bytes). No fresh package exists.
- **High:** the retained package is stale and `cpp/unreal_projects/SpearSim/Standalone-Development` is absent after the failed clean cook; runtime collection against the stale package can validate preview plumbing only.
- **Warning:** the retained two-environment smoke artifact uses obsolete 1280x887 camera geometry and 0.1-degree tolerance. Current collection intent is 1282x888, approximately 45.999272-degree effective VFOV, and 0.05-degree tolerance.
- **Critical:** the installed UE5.5.4 engine is restored to unpatched sources. A separate authorized shallow source checkout now exists and matches the six pinned bases, but Setup, patch application, Engine/Renderer compilation, and renderer-current runtime proof remain incomplete; production raw acceptance is still unavailable.
- **High:** local recovery cannot reconstruct the missing source payload. The original asset is restored byte-for-byte; only an interactive Fab/Epic Cyberpunk Market redownload can provide an authoritative replacement.
- **Warning:** rendered PNGs are evidence of prior rendering only; they must not be represented as scene-linear BayerRG16/no-demosaic CLID input.

- Tower role leakage into direct implementation if delegation discipline is not maintained.
- Memory drift if imported sessions are not curated into docs and working summaries.
- Session ambiguity if Tower sessions are not resumed through `tower resume`.
- The 2026-08-08 active local package includes licensed Fab content (`shopping_mall_scene`, `public_parking`, `industrial_studio`, `sewer`, and `museum`). It is local-only evidence; do not publish/share active package files as clean public package evidence until a public recook is restored.
- The 2026-07-18 `shopping_mall_scene` teach-repeat validations are local-only licensed Fab evidence. The short smoke path was stationary, and the accepted 300-frame `repeat --beacon` runtime review verified output presence, JSON-safe metadata, and frame `0271` deltas rather than a full sequence-wide perceptual pass.
- The 2026-07-18 `shopping_mall_scene` repeat `--beacon` validation completed with exit status 0 but still logged non-fatal Unreal/SPEAR shutdown warnings. Treat recurring occurrences as cleanup/CI-noise risk, not as a failed render unless outputs or exit status regress.
- The cleaned 2026-07-18 `shopping_mall_scene` x2 `repeat --beacon` viewport RGB validation is user-visible fixed, but logs still include non-blocking cleanup/tooling risks: SPEAR shutdown `Unexpected frame state: request_begin_next_frame`, missing `MS_video_01` media warning, Vulkan unfreed allocation warnings, and missing `ffprobe` for MP4 stream metadata validation.
- Future teach/repeat work must keep RGB capture source choices separate from structured channels: live-faithful realistic/beacon RGB should stay on viewport capture, while structured outputs use separate scene-capture-style paths.
- Repeat dataset export is currently Hypersim-like structured capture scaffolding, not complete Hypersim parity. `semantic_ids` remains unsupported until scene semantic mapping exists, and the exact Unreal smoke validated export mechanics on 3 static poses with all-zero `object_ids`, not navigation quality or nonzero semantic/object diversity.
- The latest full repeat dataset Unreal smoke predates descriptor metadata wording cleanup. Inspector accepted the descriptor cleanup with static/unit coverage, so refresh a runtime artifact before external handoff if artifact-level descriptor evidence matters.
- Viewport HighResShot repeat output is live-faithful but not exact same-Unreal-frame synchronized with structured scene-capture arrays in dynamic scenes; metadata records `same_unreal_frame=false`, so use scene-capture RGB or run a constrained dynamic-scene smoke before making frame-perfect RGB/structured dataset claims.
- Case-insensitive scans still find reachable/tracked Control Tower run artifacts and deleted helper-script history with college/japanese-office references. These do not appear to be current licensed Unreal asset dirs, but they may fail a strict "no public references to licensed environments" cleanup standard.
- Transcript `019f6dfd` records external world storage at `~/Dataspace/infinigen-worlds/infinigen-worlds -> /mnt/share/local/eph/infinigen-worlds`, with local `.umap` symlinks and private licensed dirs outside tracked Git. Scout did not independently inspect that external path, so revalidate it before advising another developer to rely on it.
- Infinigen scenes are procedurally generated; each imported map still needs visual inspection for scale, collision, lighting, and player start placement before data collection.
- Sewer and Museum are packaged-startup-ready with user visual approval recorded on 2026-08-08; the user confirmed both environments look good. This does not constitute formal image-metric validation, scale/player-start certification, or movement, collision, or navigation validation. The accepted 2026-09-05 Sewer RAW capture logged 1,712 nonfatal Nanite/translucent `M_CrackDecalMaster` warnings; they remain visual-fidelity technical debt but do not invalidate RAW/runtime-integrity acceptance.
- `infinigen_189cc130_polyhaven_v1` is material/editor-slot validated and package-covered for user runtime retry. Screenshot visual validation is blocked because the full offscreen editor quits before deferred `HighResShot`; do not claim visual QA or live runtime validation until separate validation succeeds.
- `one_bed_apartment` has complete flythrough MP4s for visual review, but this does not validate interactive collision, scale, lighting, or player-start quality.
- Dark cafeteria orbit validation passed empirically, but capture render-history/show-flag readback remains unverified in metadata and the editor report could not directly clear map build data; keep luma/frame validation checks visible when applying the workflow to future maps.
- `examples/flashlight/README.md` has previously drifted outside the durable docs harness for some Scribe packets. Keep `docs/` and checked launcher/config files canonical unless a task explicitly includes examples docs.
- Realistic live cafeteria flashlight runtime validation remains unproved until run from a display-capable Vulkan/NVIDIA session. Do not imply visual behavior or hardware RT readback has passed until a live run logs the expected VULKAN_SM6/ray-tracing signatures.
- Active Linux paks can become stale after package overwrites even when durable docs say a map was previously cooked. For future `MapNotFound` reports on documented maps, verify active archive and staged pak listings before debugging launcher aliases or map names.
