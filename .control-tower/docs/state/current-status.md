# Current Status

## Sampling improvement implemented; full replay not rerendered

Latest viewer http://100.90.92.76:8778/ shows fixed-pose8-sample averaging,
2× spatial resolution and8192-page shadow pool. Stationary noise p95 reduced
88%; moving residual improved3.3%, so not a claim of eliminating all shimmer.
An earlier4096-page spatial probe overflowed and was stopped/rejected. Final
candidate had no overflow. All jobs stopped; total new artifacts~1.6GiB.
Opt-in sequence flags `--integration-samples 8 --render-scale 2` implemented,
tests pass; old captures/defaults unchanged. Mean output is explicitly derived,
not untouched native RAW. See `docs/sewer_sampling_fix_20260907.md`.

## Post-checkpoint flicker/shutdown investigation

Short probe completed: http://100.90.92.76:8777/,770MiB/271s renderer stage.
Both conditions actually had probe interpolation0, so NO changed-setting A/B
and no fix promoted. Stationary signal-noise p95 remains~16.6%; timing was not
the culprit. Runtime readbacks supersede assumptions from code presets. See
`docs/sewer_flicker_investigation_20260907.md`. No renderer remains active.

Checkpoint `45fa7464` committed, not pushed. User reports surface flicker across
the replay. Old/new video timing identical; exposure fixed; likely render
aliasing/Lumen sampling, not demonstrated GPU insufficiency. Native shutdown
race reproduced and source lifetime fix regression-tested; plugin NOT rebuilt.
See `docs/sewer_flicker_investigation_20260907.md`. No full rerender or new beam fit.

## Experimental sewer replay authorized (2026-09-07)

Delivered http://100.90.92.76:8776/: same five poses (550 RAW) and 301-frame
route (602 RAW + bag/video), existing v2 IES plus frozen nonlinear power curve.
Independent static and full sequence audits pass. About 36 GiB, 38 minutes overall;
all capture jobs finished under 90-minute/60-GiB guards. Unreal crashed during
post-frame-301 shutdown, but export/audit completed; shutdown bug remains open.
See `docs/sewer_powercurve_replay_20260907.md`. This is exploratory delivery,
not promotion of the failed hardware fit. No rerenders, commit or NAS writes.

## Corrected software integrated; regression still fails (2026-09-07)

Report http://100.90.92.76:8775/; see `docs/hardware_wall_corrected_pass_20260907.md`.
Corrected shared training geometry, frozen-layout validation, monotonic power
mapping and capture/audit integration implemented. Opt-in curve maps50%≈2177cd;
legacy default stays1700cd. IES switching clears cache/history; historical asset
audit uses recorded profile.58 targeted tests pass; new runtime not RHI-qualified.
Frozen-candidate reused validation errors6.3/15.3/23.0% FAIL10% gate (one better,
two worse). No new beam, engine run or sewer capture.1.9MiB artifacts. New approved
30min/2GiB attempt stopped_failed_validation; no automatic retry. Original goal
incomplete. Previous reports/outputs unchanged.

## Approved training diagnostics completed (2026-09-07)

Report http://100.90.92.76:8774/; details
`docs/hardware_wall_training_diagnostics_20260907.md`. New30min/2GiB attempt:
old detector sometimes traces inside tag border; line-based brackets plus shared
layout pass six TRAINING poses (0.39–0.72px RMS). Power10%≈25% output,50%≈64%
under frozen empirical response. Geometry+small aim improve training diagnostics,
but worst training pose remains14.4%; not calibration acceptance. No held-out
pixels reopened, no engine, no profile/RAW/production change.5.3MiB artifacts.
Old failed validation remains in force; next implementation/validation pass
needs direction. Original goal incomplete. Fourteen focused tests pass.

## Hardware-wall attempt: failed promotion gate (2026-09-07)

See `docs/hardware_wall_calibration_attempt_20260907.md`. Report :8773 on
100.90.92.76. Procedural wall/tag map built; real-RHI reference alignment passes
(four tags,0.76–1.44px RMS). Seven hardware poses pass geometry. Physical fit
uses midpoint/incidence and ONE training scale; held-out signal errors
8.2/13.0/21.1% fail10% gate. No beam promoted, no sewer recapture.
Ledger stopped_failed_validation; only evidence finalization allowed. Do not
reset original start1788761815/deadline+5400 or tune against held-out results.
Goal incomplete. Nine focused tests pass. New data~224MiB before report;
all capture/Unreal jobs exited. Previous :8772 report unchanged.

## Current decision: preserve checkpoint; beam remains provisional

User review: the softer beam removes the artificial sharp cutoff, but may be
wider and softer than the hardware, and the report wall view lacks a recognizable
circular footprint. Commit this work as a checkpoint, NOT completed sim-to-real
calibration. Keep the texture improvements. A passing Unreal wall test proves
agreement with our fitted curve, not agreement with the actual hardware beam.
Next: compare hardware and simulation on the same tag-derived wall geometry,
with matched camera/exposure and a common display scale that preserves the
edge. Revisit radial symmetry and unknown camera response before refitting the
edge transition. Preserve the hardware's round footprint; softness is not the
optimization target. No new run or refit is authorized by this checkpoint alone.

## Matched-beacon captures delivered (2026-09-07)

Report http://100.90.92.76:8772/; static chooser :8771. Full handoff and exact
paths: `docs/matched_beacon_goal.md`. Five original poses550RAW and same301frame
flythrough602RAW/302video frames independently checked; v2 matched IES and
texture preparation applied. Previous/new video comparison included. All
render/export processes closed.20min cap interrupted bag export only; recovered
from saved pixels, no rerender; partial bag preserved. ~7.5GiB static +29GiB
sequence. Lumen realism/beam improved; ideal synthetic RGGB is not calibrated
native FLIR output, and bounded settling does not certify strict convergence.
New taught path remains deferred. Older checkpoints below are historical.

## Wall response fit delivered; realism fixes remain partial

See `docs/wall_response_fit_20260907.md`. Offline fit used all297 Mono8 images,
six training / three held-out poses; held-out exposure-rate error improves
~17–20% to ~3%. Conditional beam improves held-out shape error but is NOT
installed: mask sensitivity and lens/emitter ambiguity remain. Viewer HTTP200:
http://100.90.92.76:8770/ (tmux wall-fit-http). Nine wall tests pass.
One 12-pair native dark probe hit its hard180s cap after startup, before completing
the burst, and shut down cleanly. No noise/texture fix validated; no full wall
simulation or sewer before/after produced. Do not restart large audits or claim
this is finished. Next use a warm live instance for bounded measurements.

## First practical scene passes RAW review; post-capture timeout patched

Saved scene `sewer-practical-scenes/scene_20260907_033220_857186` under local eph
passes independent 110-RAW integrity/rig/stereo/frozen-time reread. Visually
consistent near-wall illumination and stereo views, but circular beam cutoff,
blurred foreground texture and unfitted hardware response remain realism limits.
Dark final-pair drift ~0.64/0.82%; lighting not strictly certified. Capture saved
before teleop failed during texture builds on the 2s RPC default. Editor live
config now floors timeout at60s, preserves larger values, does not retry calls;
packaged config unchanged. Four new timeout tests plus ten sweep tests pass.
No new simulator launched; user must restart for the fix. See workflow review.

## Legacy diagnostic stopped and removed at user request

User explicitly authorized stopping the old diagnostic and clearing its large
data. Sent SIGINT to PID3757956; both it and child UnrealEditor PID3758421
exited. Deleted exactly
`/mnt/share/local/eph/infinigen-worlds/_spear_capture_validation/sewer-interactive-256-03-20260906`
(849,582,825,472 allocated bytes, about 792 GiB). Deletion completed; no trash
copy retained. The sibling `.console.log` remains. Other runs and wall captures
were not touched. This supersedes pending-stop notes below. No new sim launched.

## Practical capture approved and implemented; live check next

`spear sweep` defaults to bounded capture: <=30 warmup frames, eight native
stereo pairs per power, 22 exported parents / 110 RAW, no reverse sweep or
adaptive convergence retry. Mandatory pixel/rig/frozen-time integrity checks
remain; lighting is explicitly NOT certified in manifest and viewer. Strict
mode is opt-in and unchanged. No new real-RHI validation yet. Old diagnostic
PID3757956 was still running at one readiness check (5h47m); asked permission
to stop it and its simulator while preserving files before controller testing.
Do not poll repeatedly. Wall input and assumed-left identity are resolved;
unknown Gamma/LUT is not a reason to block software work. Physical beam/sensor
fit has not been installed. See workflow docs for the practical command.

## Bounded build resumed; controller and wall archive supplied

The user asked to build remaining items and offered controller/teleop validation.
Host now detects `8BitDo Ultimate 2 Wireless Controller` at `js0`/`event11`.
Wall archive extracted under `/mnt/share/local/eph/calib-captures`; nine fixed-pose
sessions, 33 FLIR uint8 PNG frames each, plus ZED UVC images and metadata.
User explained positional labels; beacon version, metric geometry and pixel
linearity still need confirmation. This is input received, not calibrated light.

Latest clarification supersedes that pending beacon/size question: new 60-degree
beacon, Mono8 configured by the capture code, and 121.5 mm outer black tag squares
(labels excluded). A nine-session offline inspector completed in 2.5 seconds;
four tests pass. Report is `calib-captures/spear-wall-inspection-20260906.json`
under `/mnt/share/local/eph`. Conditional camera-to-wall tag estimates are
roughly 1.2–3.4 m. Measured 2x-exposure signal response is 1.725–1.745x after
matching off subtraction and masking, so do not assume linear Mono8 values.
Wall camera serial and gamma/LUT state were asked; no beam/sensor fit installed.

User resolved camera selection by instruction: assume **left FLIR 25366346**.
Neither serial nor Gamma/LUT was logged. Record left as an assumption, not a
confirmed identity; do not ask again or block on it. Inspector now accepts
`--camera-model left`; the selected-model report preserves that distinction.

Future launches use the tested single-read verified NPY loader in integration
audits, and refresh the collection index after restoring live simulator state.
92 tests pass across sewer workflows, stereo/quality, integration, interactive
restoration, collection UI and the verified loader (67-test regression group
finished in 56.8 seconds; no engine run). No end-to-end speedup claimed.
The existing `-03` job was last observed live at 5h12m; it retains already-loaded
`ed73527a` code. Do not keep polling it or launch another long run without user
approval. Normal static capture versus opt-in strict certification has been
raised as an explicit user choice; strict thresholds/defaults are unchanged
pending that choice. Do not silently relabel unqualified captures as certified.

## Wrap-up requested by user (2026-09-06)

Stop expanding the work; provide a handoff. Sequence renderer independent audit
was reread: pass, 301 poses, 602 bag RAW images, 302 video frames, not truncated,
hardware calibration false. Fresh physical-controller teach exercise is still
unverified. Source/workflow changes are committed; raw imported Tower history
and historical ledger changes remain uncommitted and preserved. No push.

Static `-03` is still live at handoff: PID `3757956`, exec session `56626`,
elapsed 4 h 28 min at last check. All sampling finished; the expensive independent
audit is progressing through retained native inputs. Leave it running; do not
restart or declare accepted based on sampling alone. Root and console path are
below. No practical fast static-sweep handoff yet (~907 GB diagnostic output).
`a774aed0`/`7411f3f2` add/test the manual collection chooser; `0dafcd21` prepares
the single-read verified loader, not integrated into the live auditor. Next work
is audit verdict/restoration evidence, then a separately bounded practicality
fix, automatic collection refresh and physical-controller verification—not
another unbounded diagnostic expansion. Controlled wall capture is owed later
and does not block software fixes. NAS remains read-only.

## Current goal checkpoint: check-ins and stereo workflows (2026-09-06)

The user authorized direct implementation and organized check-ins, not a push.
Current commits: `95ae579e` source capture backend; `767b39ad` Poly Haven;
`9bd5ab3a` prior helper cleanup; `277055c4` CLID/stereo workflows;
`b1c783dc` existing lightweight Tower configuration. Harness memory/log curation
and full runtime qualification remain unfinished.

`spear sequence teach/render` and `spear sweep` are implemented. The complete
301-pose existing movie route passed integrated and standalone real-RHI
stereo/MCAP/video audits (602 RAW images, 302 video frames with final hold).
Renderer exited 0; download/view at <http://100.90.92.76:8769/>. This is an
authored route, not a fresh physical-controller teach exercise. Latest full
checkpoint: 461 tests, followed by 47 launcher
tests. Static dark-state convergence failed both default and denser sampling.
The AO-before-temporal-filter diagnostic at
`.control-tower/runs/sewer-quality-v2-temporal-ao-probe-20260906` also failed
initial 0% convergence after 120 captures (about 0.5–0.7% relative MAE).
Owned processes exited; retained failure arrays are not accepted capture data.
Four-probe interpolation and 32-frame averaging also failed at least one gate.
A no-fog diagnostic did not remove all variation; production fog remains on.

`0895546f` adds opt-in `--static-samples` for button-triggered sweeps. Every native
input is retained, averaged parents are explicitly derived, and independent
audits reject changed state, overlapping blocks and altered pixels. Defaults and
numerical thresholds remain unchanged. 468 regression tests passed; 28 stereo
tests passed after the final join check. The 384-frame native diagnostic at
`.control-tower/runs/sewer-native-384-20260906` exited 0 with all runtime states
verified. Three disjoint 128-sample means pass average-change gates but fail p99
(0.002847 versus 0.002). It is not accepted static data.

Latest: the 768-frame diagnostic passes all unchanged gates using three disjoint
256-sample means (relative MAE 0.000498; p99 0.001474). All runtime state and
pixel hashes verified; this is only the initial dark state. `079a1fca` adds scoped
settings/restore and real handler qualification; 474 tests pass. `0e068b82`
tests restoration from the normal 1700 cd live light. Full handler qualification
is now running at `/mnt/share/local/eph/infinigen-worlds/_spear_capture_validation/sewer-interactive-256-03-20260906`
(sibling `.console.log`), retaining native inputs on local storage. It is not
complete. No physical-controller test yet. Storage-retention and harness-history
choices are pending from the user.

The first handler attempt exited 1 before capture: active normalized config
contains dictionary-valued fields that cannot be remerged into raw YACS string
defaults. `ea6564d8` binds dependencies directly from the active config instead.
The `-02` retry reached native capture, then was deliberately interrupted (exit
130) to fix parity between the qualification launcher and normal teleop command.
`ed73527a` exposes the runtime sewer fallback in teleop and records the flag and
affected meshes in static provenance. Fresh `-03` is live; 476 tests pass. Do not
restart it based on a prior attempt's terminal status. Prior data is preserved.

The user owes controlled white-wall beacon captures for hardware calibration.
That debt does not block software fixes. NAS remains strictly read-only.
Authoritative workflow notes: `docs/teach_stereo_capture_workflows.md`.

`a774aed0` adds the standalone `static_sweep_collection.py` scene chooser over
completed per-scene viewers. Eight focused tests now pass, including Node
execution of generated scene-switching/empty-state JavaScript (not a browser
visual test). It does not touch the active capture implementation or pixels.
Automatic collection-index regeneration after captures remains to integrate
after `-03` finishes; currently the documented utility is run manually.

## Historical v1 sewer static data delivery — acceptance superseded (2026-09-06)

Later review invalidated the original static-quality acceptance: dark references
disagreed and convergence coverage was incomplete. The 550 RAW files remain
legacy exploratory data, not v2-accepted captures. The original report below is
retained as historical context only; it does not override this correction.

The accepted target spec is five diverse authored views at 1920x1200 stereo
using the measured rig: 11 light levels from 0 through 100, with 3400 cd at
level 100 derived from 3400 lux at 1 m; 60° full cone; ambient scale 0.1;
fixed 12 dB at 1/2/4/8/16 ms; 275 stereo pairs / 550 RAW images, plus the
untouched original overscanned FP16 RGBA parents. The intended representation
is ideal, noise-free, uncalibrated synthetic DN with scale 4096 at 4 ms,
parallel left eye, root-left authored pose, and the light at the eye midpoint.
NAS was read-only and commits were not authorized at the original delivery.
The prior mono 900-frame delivery remains untouched.

The source-editor plugin and capture pipeline were repaired, built, and verified
against real Vulkan/RHI output. Bound chart preflight `chart-preflight-direct19`
passed calibrated projection/transform, asymmetric stereo chart, fixed-light
stability, and Lumen on-to-off residual gates. The accepted dataset is
`.control-tower/runs/sewer-stereo-scenes-20260906/full-direct02`: status
`complete`, 110 FP16 eye parents, 275 stereo pairs, and 550 uint16 RGGB images.
An independent read-only re-audit checked hashes, parent recomputation,
geometry/projection, stereo synchronization, intensity, exposure ratios,
clipping, freeze, and residual lighting and returned `verdict: pass`. The full
433-test suite passes. Failed/obsolete attempts remain clearly marked and are
not accepted evidence. NAS inputs were read-only and no commit was created.

The interactive browser is served from tmux session `sewer-stereo-http` at
`http://100.90.92.76:8768/` while that host/session remains alive. For future
generated-dataset inspection, bind a Python HTTP server to `0.0.0.0` (or the
current `tailscale0` address), verify localhost HTTP 200, and report the current
100.x Tailscale URL rather than assuming a permanent address.

## Beacon realism: original video and Lumen RAW companion delivered (2026-09-06)

User explicitly authorized the separate Lumen scene-linear mode and exact delivered movie trajectory in RAW. Completed900/900 poses,1920x1280 mono, nominal30fps/30seconds, camera63HFOV/beacon60fullcone. Float16RGBA originals and fixedgain4096 RGGB16 are saved under `.control-tower/runs/beacon-realism-20260906/lumen_movie01`. All900 pass independent hash/mosaic/runtime/pose audit. Original movie runtime positions match exactly; maximum angular component delta0.000848deg. Strict no-history CLID is unchanged and rejects the new mode. NAS stayed read-only; no commits or source asset saves.

Comparison and downloads: `http://100.90.92.76:8767/raw-comparison.html` (same running Tailscale HTTP server). Both new MP4s full-decode900frames; Bayer-only ZIP2.73GB CRC/hash verified, Float16 parents separately linked. VLM checked11 distributed/adjacent frames and decoded comparison600. Display differences are explicit: original auto-exposure versus fixed +4EV/filmic/sRGB developed RAW; no imageAA causes rougher fine edges. RAW is renderer-derived, not native/calibrated sensor data. Packaged asymmetric-chart orientation is still unverified. Full419 tests pass. Detailed evidence: [beacon realism memory](../../memory/beacon-realism-20260906.md). No simulation or encoding job remains; HTTP server stays available.

## Operating Baseline

September6 continuation: opt-in strict-RAW main-view texture warmup remains available. The subsequent user-approved Lumen RAW companion is delivered above; the prior decision blocker is resolved. Stereo workflows are implemented but remain under qualification as described in the current checkpoint.

- Control Tower bootstrap is initialized.
- Graph-backed memory is enabled through `.control-tower/state/decision-graph/`.
- Project purpose: spear is for building and setting up a simulator for active illumination research.
- Tower should operate lean by default: quick discussion, Builder implements, user runs the simulator to check.
- Experimenter is the default route for long-running local process execution and monitoring; use `tower-run create-packet experimenter ...` and `tower-run delegate experimenter --packet <path>`.
- Inspector is not a default route; use only for requested review/QA or high-risk changes.
- Scout is reserved for research during deep technical discussions.
- Commit policy recorded 2026-06-25: do not create commits, check-ins, or route Git-master to commit unless the user explicitly asks for a commit/check-in. Git-master can still inspect repository status, review diffs, and report Git risks when requested; creating a commit requires explicit user authorization.

## Remote CLID Dashboard Inspection

- When the user requests remote inspection of generated CLID user-test dashboards, serve them over the current `tailscale0` 100.x IPv4 rather than assuming a permanent address. The reusable copy-paste procedure is in [`docs/CLID_USER_TEST_GUIDE.md`](../../../docs/CLID_USER_TEST_GUIDE.md).
- Verified on 2026-09-04: dashboard root `/mnt/share/local/eph/infinigen-worlds/_spear_ue_builds/user-test-dashboards/20260904T175659Z-raw-capture-dashboards` was served at `http://100.90.92.76:8765/` by Python `http.server` in tmux session `spear-clid-dashboards-20260904T185928Z/server`; both dashboard pages and representative PGM/PPM assets returned HTTP 200.
- Remote access requires an inspecting peer authorized on the same Tailscale tailnet. Availability lasts only while the host and tmux/session process remain alive; attach/restart commands and run evidence are documented in the guide and `.control-tower/runs/serve-clid-dashboards-20260904T185928Z/`.

## Post-Purge Source State

- Scout result `scout-audit-since-last-tower-20260717-result` is the current operational source for post-Tower state.
- Since Tower session `019f3d8f-2a2c-77f2-8dcc-a470aa31594e`, `main` was rewritten and `origin/main` was force-updated to `a1606fa8` (`Purge licensed environments from public state`) to purge licensed `CollegeCafeteria`/`JapaneseOffice` public content dirs, stop tracking `.umap` files, and remove public launcher/docs aliases for those environments.
- Scout confirmed local `main` and local `origin/main` both resolve to `a1606fa8`; its direct over-network remote recheck failed due DNS/network resolution, so the remote state was not freshly reverified over the network during the audit.
- Current tracked state contains no tracked `.umap` files and no tracked `cpp/unreal_projects/SpearSim/Content/CollegeCafeteria/**` or `cpp/unreal_projects/SpearSim/Content/JapaneseOffice/**` dirs.
- Public aliases for `college_cafeteria`, `japanese_office`, and `japanese_office_dark` are removed from `docs/environment_ledger.json` and `tools/spear-run env list`.

## Public Environment Ledger

- `docs/environment_ledger.json` lists 8 public non-licensed environments plus 5 local licensed Fab aliases:
- `apartment_0000`
- `infinigen_indoors_0000`
- `cafeteria_500sqft_v2`
- `cafeteria_500sqft_v2_flashlight_validation_dark`
- `infinigen_1dcacf23`
- `infinigen_189cc130`
- `infinigen_189cc130_realistic`
- `infinigen_189cc130_polyhaven_v1` is listed for launcher convenience and included in the active local package for user runtime retry; package coverage and launcher dry-run passed, but do not treat it as runtime-validated or screenshot visually validated.
- `shopping_mall_scene`, `public_parking`, `industrial_studio`, `sewer`, and `museum` are local-only licensed Fab content, not public/shareable environments.
- `docs/world_ledger.md` now uses concise `--default` / `--beacon` commands, includes the active local package snapshot, and omits `CollegeCafeteria` / `JapaneseOffice` public rows.

## Local Fab Shopping Mall

- Actual local content path: `cpp/unreal_projects/SpearSim/Content/Shopping_Mall_Scene`.
- Launcher alias: `shopping_mall_scene` -> `/Game/Shopping_Mall_Scene/Maps/SHOPPING_MALL`; launcher dry-run uses `--map-path`.
- The asset payload is ignored/untracked and must not be staged, committed, published, renamed, moved, or deleted by broad cleanup.
- Cook/package succeeded on 2026-07-17 for `/Game/Shopping_Mall_Scene/Maps/SHOPPING_MALL`. Staged and archived paks both have sha256 `32830db4390d33e80565d3b787f2b6d6709d70f30b843a9fe9d684ee9d233b1a`, size `4742170278` bytes.
- Pak inventory includes `SHOPPING_MALL.umap`, `SHOPPING_MALL.uexp`, and `SHOPPING_MALL_BuiltData` `uasset`/`ubulk`/`uexp` entries.
- Teach-repeat runtime smoke passed on 2026-07-18: `spear record` on `shopping_mall_scene` produced a valid `teleop_camera_path.json` with 246 samples over 34.19s, then replay succeeded with both `--default` and `--beacon`.
- Smoke artifacts live under `.control-tower/runs/20260718T032608Z-teach-repeat-smoke`: each replay produced 6 RGB PNG frames at 320x180 plus a non-empty `rgb.mp4`.
- Caveat: the automated record path had no camera movement; first and last camera pose were both origin rotation/location. This validates recorder/replay/output plumbing, not navigation-quality teach behavior.
- Inspector accepted the later 2026-07-18 `shopping_mall_scene` 300-frame `repeat --beacon` render-history validation: frame `0271` comparison/stats support no globally over-bright replay, metadata preserved JSON-safe startup-warmup/post-process/runtime-lighting fields, while localized emissive saturation and sequence-wide perceptual coverage remain caveats.
- The `/tmp/shopping_mall_replay_beacon_x2` repeat output was bad because `repeat --beacon` still captured RGB through the off-screen scene-capture path, which did not match the live viewport under realistic/beacon lighting.
- Final Inspector approval on 2026-07-18 accepts the cleaned fix output at `/tmp/shopping_mall_replay_beacon_x2_viewport_clean`: command exit `0`, RGB capture source `viewport`, HighResShot capture, FOV applied (`63.0` requested), 433 canonical PNGs covering `frame_0000.png` through `frame_0432.png`, zero suffixed HighResShot duplicates, zero hidden temp PNGs, and non-empty `rgb.mp4` present.
- The then-active 2026-07-18 full-ledger local package included `shopping_mall_scene`; all generated paks, inventories, and screenshots from local Fab runs remain local-only licensed Fab evidence and must not be treated as clean public package evidence.

## Local Fab Public Parking And Industrial Studio

- Local content paths: `cpp/unreal_projects/SpearSim/Content/Fab/Public_Parking_3D_Model` and `cpp/unreal_projects/SpearSim/Content/Fab/Modern_Industrial_Studio_Interior_3D_Model`.
- Launcher aliases use map-path semantics:
- `public_parking` -> `/Game/Fab/Public_Parking_3D_Model/Maps/Public_Parking_3D_Model`
- `industrial_studio` -> `/Game/Fab/Modern_Industrial_Studio_Interior_3D_Model/Maps/Modern_Industrial_Studio_Interior_3D_Model`
- Local maps were created and editor load-validated on 2026-07-18. Their licensed payload dirs are ignored/untracked and must not be staged, committed, published, renamed, moved, or deleted by broad cleanup.
- Launcher-style live readiness passed for both aliases, but visual quality, navigation, collision, and image-capture validation remain pending.
- `public_parking` still has an unresolved collision caveat: Experimenter reported `simple_collision_count=0` for `parking_new` despite component collision being enabled.

## Local Vendor Detective Office And Home Interior

- `detective_office` resolves to `/Game/Detective_Office/Maps/NewMap`; `home_interior` resolves to `/Game/Home_Interior/Maps/Home_Interior`.
- Both aliases use direct `--map-path` launcher arguments, are visible by default, and are currently `editor-load-validated-needs-runtime-validation` after read-only Unreal commandlet loads on 2026-08-08.
- Detective Office loaded with 1,172 actors and one `NetworkPlayerStart`; Home Interior loaded with 280 actors and zero PlayerStarts. Neither map has a map-specific GameMode override.
- Cook/package, packaged startup, runtime startup, user visual, collision, navigation, and simulation validation remain open for both. Home Interior specifically requires runtime fallback-spawn validation.
- The vendor payload roots are ignored/untracked; `Home_Interior.tmp0` remains present and untouched.

## Launcher State

- `tools/spear-run` supports `spear live ENV --default` for normal no-flashlight launch and `spear live ENV --beacon` for realistic flashlight launch.
- As of 2026-08-09, `spear live` and `spear record` also accept mutually exclusive `--editor` / `--game` backend flags. `--editor` validates the configured Linux UnrealEditor executable and `SpearSim.uproject`, then launches the runner with editor game mode; packaged game mode remains the default.
- Builder dry-run evidence verified editor command construction, record support, backend conflict/missing-path validation, and unchanged camera passthrough. This is launcher/source evidence only; no Unreal process was launched and no editor runtime or visual QA claim follows.
- `--setting` remains deprecated compatibility. Prefer `--default` and `--beacon` in current guidance.
- Scout dry-run validation passed for `cafeteria_500sqft_v2 --default` and `cafeteria_500sqft_v2 --beacon`.

## Teach-Repeat Record/Replay

- `tools/spear-run record` now delegates to the flashlight live runner with continuous teleop path JSON capture by default, while preserving optional manual waypoint JSONL capture.
- `tools/spear-run repeat` and the `replay` alias consume saved path JSON and render RGB PNG frames plus `rgb.mp4`.
- Replay lighting is selected at replay time with `--default` or `--beacon` and is intentionally independent of the lighting mode used while recording.
- The current path schema includes metadata, sample validation, and replay-default capture descriptors for RGB/depth/object IDs; the broader structured replay channel registry is dataset-config driven.
- Realistic `repeat --beacon` preserves render history by default, runs a 3.0s startup warmup unless overridden, inherits live post-process volumes into replay view descriptors, and writes JSON-safe runtime metadata.
- Default repeat remains scene-capture/default lighting. Realistic/beacon repeat auto-routes RGB to live viewport capture; explicit `--rgb-capture-source scene-capture` remains available when comparing capture paths.
- `repeat -- --dataset-config <json>` now supports Hypersim-like structured capture scaffolding without claiming full Hypersim semantic/material ground truth.
- Dataset config can enable `trajectory.kitti_poses`, which writes `trajectory/kitti/poses.txt` plus `trajectory/kitti/metadata.json`; KITTI pose export accepts both Unreal-style uppercase and lower-case recorded path schemas.
- Structured channels use separate scene-capture components and do not change replay RGB source; live-faithful realistic/beacon RGB stays viewport HighResShot by default.
- Repeat dataset metadata records capture synchronization semantics. Scene-capture RGB plus structured outputs are captured in one scene-capture frame boundary with `same_unreal_frame=true`; viewport HighResShot RGB keeps live-faithful viewport output and aligns structured arrays to the same recorded pose on the final HighResShot wait boundary, but records `same_unreal_frame=false` because dynamic scene state can advance while Unreal waits for the PNG.
- Supported structured channels: `depth_meters`, `world_normal`, `world_position`, `diffuse_color`/`albedo`, `roughness`, `metallic`, `specular_for_lighting`, `material_ao`, `unlit`, `object_ids_raw`/`object_ids_bgra_uint8`, decoded `object_ids`, and derived `non_diffuse_residual`.
- `semantic_ids` remains unsupported until scene semantic mapping exists. `structured_channels.json` records descriptor metadata; when present, `observed_dtype`/`observed_shape` are authoritative for saved arrays, while `dtype`/`shape` describe the expected saved-output contract and `native_*` fields describe source-buffer hints.

## Package State

- `docs/environment_ledger.json` active package is `infinigen_helper_repair_20260808T041354Z`, verified at `2026-08-08T04:28:10Z`; the ledger reports 20,916 pak entries and 13 requested target maps, not an exact total map count.
- Archive and staged Linux paks match SHA-256 `35e3ece909396b4c6233e17757521bacc4f3ef80fb44ae3e3dc2cd28a49caad0` and size `8327644106` bytes; both contain the explicitly requested Sewerage and Museum map payloads.
- `tools/spear-run live sewer --default` and `tools/spear-run live museum --default` each completed packaged startup, world selection, RPC/client initialization, player/debug-camera creation, one-frame warmup, and camera FOV reporting before intentional SIGINT cleanup.
- The user visually inspected Sewer and Museum on 2026-08-08 and confirmed both environments look good. This records bounded user visual QA alongside packaged startup readiness; it is not formal image-metric validation.
- Movement, collision, and navigation remain explicitly unverified for both environments; do not claim scale or player-start certification.
- Sewer emitted 746 repeated nonfatal Nanite/translucent-material warnings; retain these as nonfatal technical debt and a visual-fidelity risk despite the user's visual approval.
- The package is local-only evidence because it includes licensed content; do not share it as a clean public package.

## Sewer And Museum Integration

- `sewer` is `/Game/ASewerage/Maps/Sewerage`; `museum` is `/Game/Museum/Maps/Demo`.
- Infinigen was involved only because 31 malformed helper assets blocked the project-wide cook; Sewer and Museum do not depend on Infinigen.
- The authorized repair removed 52 empty helper actors from four maps and deleted the 31 malformed helper assets after backup. Five canonical Infinigen maps still load.
- Final recovery proof passed guard `28/28` and isolated restore `35/35`; protected state was unchanged, and Inspector gave final approval.
- Current QA status: packaged startup plus user visual approval on 2026-08-08; movement, collision, and navigation validation remain open.

## Validated Sewer mono RAW milestone (2026-09-05)

- Inspector independently approved the authoritative production output at `/mnt/share/local/eph/infinigen-worlds/_spear_ue_builds/sewer-595-final-20260905T010121Z/output_retry` for production RAW runtime integrity.
- The output contains exactly 595 contiguous mono frames and 595 matching sidecars. The contract is 1920x1280 RGGB16LE, fixed exposure, HFOV 63, square-pixel aspect 1.5, `k=1`/reference and runtime intensity 1500, inner/outer readbacks 26/30, and synchronized transaction evidence on every frame.
- Strict validation and Inspector approval passed. All 1,192 `output-hashes.sha256` entries verified. Metadata SHA-256: `5a098207de9866815cbb48a6ab513b411934bdc9b48fdeb847217b4f6f0fe5aa`; immutable trajectory/path SHA-256: `73cfd332bf1cc89d3401e9477b5ea6ff03ad2e6331428416a2dfdf589b895521`; manifest SHA-256: `6dea8db5d4c862315eaaadd8b00fab628d41746ad5ed36785209c91ca4c2edc5`.
- Nominal 10 Hz is timestamp cadence, not measured wall-clock throughput. Stereo is explicitly future work: implement and separately validate the existing `camera_rigs[]` and per-eye synchronized-transaction seam.
- The accepted capture log contains 1,712 Nanite/translucent `M_CrackDecalMaster` warnings. Track these as a visual-fidelity follow-up; they do not imply RAW integrity failure. Report: http://100.90.92.76:8766/ . The 113through root lacks a standalone still, so the report references manifest/MCAP rather than a direct image comparison.

## External World Store

- Transcript `019f6dfd` records external world storage at `~/Dataspace/infinigen-worlds/infinigen-worlds -> /mnt/share/local/eph/infinigen-worlds`, with 5038 files, resolving local world symlinks, shareable `Content/SPEAR/Scenes`, and private licensed dirs stored outside tracked Git.
- Scout did not independently inspect the external path. Treat the world-store layout as transcript-confirmed until Tower/Experimenter directly revalidates it.

## Poly Haven Infinigen 189cc130 Lookdev

- Builder, Experimenter, and Inspector completed the Poly Haven material lookdev pipeline for `/Game/SPEAR/Scenes/infinigen_189cc130/Maps/infinigen_189cc130_polyhaven_v1` on 2026-07-22.
- The source map `/Game/SPEAR/Scenes/infinigen_189cc130/Maps/infinigen_189cc130_realistic` was protected and not saved or modified. Evidence from `.control-tower/runs/polyhaven_infinigen_189cc130_reapply_20260722T193647Z`: `save_results.source_map=false`, `map_state.source_was_saved=false`, and unchanged source `.umap` size/mtime before and after.
- Material validation passed at the editor asset/material-slot level: dry-run, apply, assignment summary, and persisted target material probe all exited `0`.
- Apply/probe evidence records 26 texture entries, 7 material instances, and 143 persisted target-map Poly Haven slots: walls=72, wood_furniture=52, ceilings=7, fabric=6, dark_electronics_metal_glass=3, lamp_shade=2, floors=1.
- The earlier `lamp_shade` overmatch was fixed and validated; only two DeskLamp/Lampshade slots remain assigned.
- Screenshot visual validation remains blocked, not passed. Full offscreen editor loaded the target map, but `QUIT_EDITOR` occurred before deferred `HighResShot` produced a screenshot or `visual_smoke_report.json`.
- Inspector approved 2026-07-24 package coverage for `infinigen_189cc130_polyhaven_v1` user runtime retry: archive/staged paks match and contain .umap/.uexp entries for all 10 prior active aliases plus the Poly Haven alias, and launcher dry-run resolves the alias to `/Game/SPEAR/Scenes/infinigen_189cc130/Maps/infinigen_189cc130_polyhaven_v1`.
- Do not claim live runtime screenshot QA or visual QA for `infinigen_189cc130_polyhaven_v1` until a separate runtime/screenshot visual validation run succeeds.

## Validation Snapshot

## CLID acceptance update (2026-09-04)

- The isolated UE 5.5.4 source build and SpearSimEditor compilation completed successfully. Source-built real-Vulkan acceptance is complete for attempt4 (one frame), the 100-frame repeated-pose static soak, and the 40-frame changing-pose run.
- The 40-frame run passed 40/40 frames, 1,440 verified getter records, synchronized consecutive identities, unique observed poses and raw payloads, and 123/123 artifact hashes. The 100-frame soak passed 3,600 verified getter records and 303/303 artifact hashes.
- The runs declare 10 Hz timestamps/video cadence; they do not measure wall-clock 10 Hz. Moving-run end-to-end throughput was 1.536890478 frames/second including startup, encoding, and shutdown, with no per-frame wall-clock capture timestamps.
- Standalone dashboards and exact user commands are documented in [`docs/CLID_USER_TEST_GUIDE.md`](../../../docs/CLID_USER_TEST_GUIDE.md). Dashboard evidence is inspection-only; it is not a CLID data or image-quality certification.
- Remaining packaged blocker: corrupt licensed CyberMarket `T_CokeBattery_N`; no fresh package exists. User must redownload/reinstall Cyberpunk Market/AzovStal through Fab/Epic, or provide a clean `T_CokeBattery_N.uasset` / provenance-matching `T_CokeBattery_N.png` with MD5 `a2f4c0da2b65e04f2dd26a2735c228f4`.
- Packaged asymmetric orientation/CFA remains blocked by that asset. Auxiliary structured production collection acceptance remains a separate unproven gate. The recurring 2,293,760-byte Vulkan ImageRT warning is teardown-only and unchanged across one, 40, and 100 frames; it does not establish long-duration memory stability without in-run GPU-memory telemetry.

## UE source-editor raw acceptance (attempt4, 2026-09-04)

- Inspector independently approved attempt4 for source-editor, real-Vulkan raw runtime acceptance. The authoritative run is `.control-tower/runs/20260904T165815Z-shared-transaction-attempt4/`; its attempt-specific engine/RHI/shutdown evidence is `logs/raw-capture.log` (with `logs/raw-sockets-processes.log` and zero exit files), not the archived `logs/SpearSim-engine.log`.
- Both completed capture components share `engine_frame_identity=463` and `capture_transaction_identity=3`; each has valid component-local `capture_serial=3`. The source build exited 0, raw harness exited 0, and no Unreal or harness process remained after orderly shutdown (`final_status=zombie`, TCP 30000 clear).
- The 2,276,832-byte payload is `/mnt/share/local/eph/infinigen-worlds/_spear_ue_builds/20260904T165815Z-shared-transaction-attempt4/raw-capture-attempt4/frames/raw_bayer/frame_0000.bayer16le`, SHA-256 `f24e94cb64827ffe3e47bb47e90feda90ac2cc4dae29701d35d1780be8c3a7fe`; its sidecar is the adjacent `.json` (14,948 bytes, SHA-256 `7e740662227d1d3796bdd7f7d58d99c6d179db37eb1c190f693c7f432fbcf46d`) and `metadata.json` is 35,224 bytes (SHA-256 `4715ef3d685e9e8a17c86fdde7ff0a92ac655e7fb249a357fccf1b93762151d0`). Policy is synthetic Bayer RGGB, top-left R, little-endian, top-to-bottom, with no gamma/tone mapping/white balance/normalization.
- All 36 CLID runtime getters were verified on both components: `GetRuntimeAlwaysPersistRenderingState`, `GetRuntimeBufferingModeDeclaration`, `GetRuntimeCameraCutAppliedToCompletedCapture`, `GetRuntimeCaptureEveryFrame`, `GetRuntimeCaptureExposureScale`, `GetRuntimeCaptureOnMovement`, `GetRuntimeCapturePreExposure`, `GetRuntimeCaptureSerial`, `GetRuntimeCaptureSourceDeclaration`, `GetRuntimeCaptureTransactionIdentity`, `GetRuntimeChannelDataTypeDeclaration`, `GetRuntimeCLIDRawConfigurationValid`, `GetRuntimeEngineFrameIdentity`, `GetRuntimeRenderTargetForceLinearGamma`, `GetRuntimeFOVAngle`, `GetRuntimeHeight`, `GetRuntimeManualExposureConfigured`, `GetRuntimeReadbackBufferHeight`, `GetRuntimeNumChannelsPerPixel`, `GetRuntimeReadbackOrientationDeclaration`, `GetRuntimeOverrideTextureRenderTargetForceLinearGamma`, `GetRuntimeOverrideTextureRenderTargetFormat`, `GetRuntimeOverrideTextureRenderTargetGamma`, `GetRuntimeOverrideTextureRenderTargetSRGB`, `GetRuntimePixelFormatDeclaration`, `GetRuntimePostProcessBlendWeight`, `GetRuntimePostProcessConfigurationIntentValid`, `GetRuntimePreExposureDisabled`, `GetRuntimeReadPixelData`, `GetRuntimeRenderTargetFormatDeclaration`, `GetRuntimeReadbackRowPitchBytes`, `GetRuntimeRenderTargetSRGB`, `GetRuntimeRenderTargetGamma`, `GetRuntimeTemporalStateDisabled`, `GetRuntimeUseSceneViewExtension`, and `GetRuntimeWidth`.
- Strict joins pass: `capture_pre_exposure=1` and `capture_exposure_scale=1` (`1 == 1/1`), and `height=888 == mapped_buffer_height=888`. Runtime declarations include `SCS_SceneColorHDR`, `RTF_RGBA16f`, `PF_FloatRGBA`, camera cut applied, temporal state disabled, and `always_persist_rendering_state=false`. The renderer module build artifact `libUnrealEditor-SpUnrealTypes.so` is SHA-256 `44bba1d47401ce67104503c0f81ac69e54433c058938be6103423dd600b371b3`.
- This is source-editor real-RHI acceptance only for the one-frame attempt4 gate; moving-pose and static-soak gates are recorded above. It does not close packaged-runtime acceptance, empirical asymmetric-chart orientation/CFA, or auxiliary structured-channel production acceptance. The orientation getter is verified only as the declaration `unverified_requires_packaged_asymmetric_chart`; RGGB/top-left-R remains policy pending the packaged asymmetric chart.
- Evidence-integrity warning: archived `logs/SpearSim-engine.log` is stale from `20260904T161212Z-bp-camera-regen-raw` and must not be cited for attempt4. `logs/raw-capture.log` is authoritative for live Vulkan/RHI identity (NVIDIA RTX PRO 4000 Blackwell, API 1.4.312, NVIDIA driver) and shutdown. A single Vulkan ImageRT teardown warning was nonfatal; repeated-capture soak remains untested.

## CLID Runtime Repair And Package Blocker (2026-08-09)

### Collection orchestration completion

- The strict CLID collection orchestration slice is complete and Inspector-approved. `tools/spear-run collect --dry-run` supports at least two environments and exactly four canonical ambient/source conditions per environment, with deterministic command reconstruction, portable path/schema parity, atomic condition-level manifests, checksum/tamper-resistant resume, and external attempt-authority provenance.
- Exact Experimenter evidence is retained in `.control-tower/runs/clid_two_environment_smoke_20260809T082018Z/`: 8/8 planned commands and all dry-run assertions passed; source-off uses `k=0.0`, source-on uses `k=0.5`; no Unreal or replay process launched.
- Inspector follow-up validation: 293 tests completed, 292 passed, 1 optional skip. This is a source/schema/launcher dry-run gate, not a runtime collection or CLID data acceptance result. The preferred non-CyberMarket preview environment is bundled `apartment_0000`.
- Non-mutating `record` and `repeat` dry-runs validated command construction without launching Unreal. Any interactive trajectory or replay run must be labeled preview-only unless a valid path and runtime evidence are produced.
- The current camera contract is 1282x888 with approximately 45.999272-degree effective VFOV and 0.05-degree tolerance. The retained two-environment smoke artifact uses obsolete 1280x887 geometry and must not be reused as current interface evidence.
- `--production-raw` safely exits 2 before output creation because no verified scene-linear BayerRG16/no-demosaic backend exists. Current format truth remains `preview_only_final_tone_png`; PNG previews are not paper-compliant CLID input.

- Builder implemented the CLID runtime lifecycle, typed readback, FOV/viewport, planar isolation, and bounded teardown repairs. Inspector approved the runtime handoff; fresh validation reported 245 tests with 1 skipped. This is source/UHT/compiled-target evidence only; packaged runtime validation is not complete.
- A fresh UHT pass and packaged-target compilation exposed the new `GetSpotLightOuterConeAngle`, `GetSpotLightIntensity`, and `GetRuntimeCLIDIsolationShowFlagsConfigured` UFunctions. The clean cook then failed before staging/package creation on `/Game/CyberMarket/Textures/T_CokeBattery_N`.
- The CyberMarket blocker is corrupt embedded source mip data: payload/in-buffer size `0` for an expected `67,108,864` bytes, producing `TryDecompressData` and `LockMipReadOnly` errors. No fresh package exists; do not reuse a stale package for acceptance.
- Bounded local recovery was exhausted safely. `ResavePackages` could not recover the asset and temporarily emitted a 7,935-byte invalid package; the original 19,849,270-byte asset was restored byte-for-byte (SHA-256 `342a1421680dbad23e2b660bb10f3142e974e68ecb07bb3555499cb3298f8645`, `cmp` exit 0). No local Fab/Epic VaultCache or authoritative source duplicate was found.
- Package provenance identifies `AzovStal/Source/CokeBattery/Textures/T_CokeBattery_N.png`, recorded MD5 `a2f4c0da2b65e04f2dd26a2735c228f4`. Current blocker/next action: interactively redownload Cyberpunk Market/AzovStal from Fab/Epic (or add it to a temporary UE 5.5-compatible project), then verify provenance and replace only this asset before a bounded cook retry.
- Existing rendered PNG evidence is not paper-compliant CLID data. Keep it distinct from future acceptance of scene-linear BayerRG16/no-demosaic input and do not infer the latter from PNG renders.

- Teach-repeat non-runtime Inspector review passed. Static/lightweight validation covered launcher command construction, path schema behavior, parser behavior, RGB/MP4 render flow by inspection, Python compilation, and unittests.
- The follow-up finite-float cleanup for `render_recorded_path.py --fps` and `--fov-degrees` was accepted by Inspector; focused parser probes and `python -m unittest tests.test_teach_repeat_path` passed.
- Display-capable Unreal teach-repeat smoke passed on 2026-07-18 for `shopping_mall_scene`: record/repeat validated teleop sampling, live RGB PNG output, `rgb.mp4` write behavior, and default/beacon replay lighting selection. The path was stationary, so movement-sensitive replay behavior still needs a stronger follow-up.
- Unreal-backed `shopping_mall_scene` repeat `--beacon` validation passed on 2026-07-18 after the render-history/post-process/metadata fixes: 300 RGB frames plus `rgb.mp4` were produced with exit status 0; metadata parsed as JSON with startup warmup, post-process volume inheritance, and JSON-safe flashlight ray-traced shadow readback; frame `0271` existed; and old/new frame stats did not show a global over-bright replay. Non-fatal shutdown warnings remain cleanup/CI-noise risks.
- Cleaned `shopping_mall_scene` x2 `repeat --beacon` viewport RGB validation passed on 2026-07-18: `/tmp/shopping_mall_replay_beacon_x2_viewport_clean` has 433 canonical HighResShot viewport PNGs, zero suffixed duplicates, FOV applied, and `rgb.mp4`; Inspector visually confirmed it matches the live-faithful dark viewport output rather than the prior bright/washed scene-capture output.
- Repeat dataset export static/unit coverage passed through Inspector on 2026-07-19: dataset config validation, structured channel metadata/output helpers, object-ID decoding, KITTI pose conventions, lower-case path schema support, replay frame budgeting, cleanup resilience, and orbit sensor override wiring were covered; focused suites reported up to `135` passing unittests after descriptor cleanup.
- Exact original-path Unreal smoke passed on 2026-07-19 at `.control-tower/runs/repeat_dataset_structured_smoke_exact_after_fix_20260719T014722Z`: `repeat --beacon -- --max-frames 3 --dataset-config ... --rgb-capture-source viewport` exited `0`, verification exited `0`, `metadata.json` reported `render.rgb_capture_source=viewport` and `render.frame_count=3`, RGB had 3 PNGs, KITTI `poses.txt` had 3 rows, and `depth_meters`, `world_normal`, and `object_ids` each had 3 raw NPY files plus 3 preview PNGs.
- The latest full Unreal smoke predates descriptor metadata wording cleanup; Inspector accepted the cleanup with static/unit evidence, but artifact-level descriptor evidence should be refreshed before external handoff if required.
- Inspector approved the repeat synchronization fix on 2026-07-19: scene-capture RGB and structured outputs now share one scene-capture frame boundary, viewport HighResShot structured capture no longer runs as a later standalone recorded-pose capture, and metadata explicitly reports the viewport `same_unreal_frame=false` limitation. Static verification passed `git diff --check`, `py_compile`, focused teach-repeat tests, and full `python -m unittest discover -s tests` with `164` tests.
- Inspector validations passed after the 2026-07-18 package_artifact normalization: `docs/environment_ledger.json` JSON parse, focused active-package consistency check, `python -m unittest tests.test_spear_launcher` with 22 tests, and live dry-runs for `public_parking` and `industrial_studio`.
- Earlier Scout validations passed: `docs/environment_ledger.json` JSON parse, whitespace/diff check, `tests.test_spear_launcher` 17 tests, `tools/spear-run env list`, and dry-runs for `cafeteria_500sqft_v2 --default` and `--beacon`.
- Transcript `019f6dfd` records full unittest discovery passing 110 tests after the purge, but Scout did not rerun full discovery.
- Inspector approved `infinigen_189cc130_polyhaven_v1` as applied/material-validated on 2026-07-22. The approval covers source-map protection, fixed `lamp_shade` assignment precision, and persisted target-map material counts; it does not cover screenshot visual QA or live runtime validation.
- Inspector approved `infinigen_189cc130_polyhaven_v1` package coverage for user runtime retry on 2026-07-24. The environment ledger now exposes it as a launcher alias resolving by `--map-path` to `/Game/SPEAR/Scenes/infinigen_189cc130/Maps/infinigen_189cc130_polyhaven_v1` with active package metadata.

## Current Next Best Action

### Imported-session update (2026-08-09)

- The CLID raw backend source work is now materially ahead of the prior status: strict synthetic Bayer policy, fail-closed validators, exact getter provenance, exact submission identity, and submission-owned GPU staging were implemented and Inspector-reviewed.
- The exact UE5.5.4 patch passes a no-fuzz/no-offset dry-run at SHA-256 `3c2324a89d274fd9f610155952c8e1d66d94e1852e4b7c308120e75343a298a6`. This is source-level evidence only.
- Experimenter verified the installed engine is a promoted/precompiled distribution and cannot rebuild the patched Engine/Renderer modules. It was restored to all six pinned unpatched hashes; do not use it for patched runtime claims.
- A separate shallow UE 5.5.4 source checkout was provisioned on 2026-09-04 at `/home/yashturkar/UnrealEngine-5.5.4-source`, tag `5.5.4-release`, commit `2d53fcab0066b1f16dd956b227720841cad0f6f7`. All six pinned patch bases matched, the zero-fuzz patch dry-run passed, and the patched source build plus SpearSimEditor compilation completed successfully. The promoted installed engine remains unchanged.
- The source tag is non-promoted and reports a different changelist from the protected promoted installation. It is suitable for the separately authorized source-build path because the exact pinned file hashes match; do not claim compiled-engine or runtime validation yet.
- The independent CyberMarket corrupt-mip cook blocker remains open. No fresh package or packaged production CLID acceptance exists; source-built real-Vulkan acceptance is complete as described above.

### Git integration review (2026-09-04)

- Read-only Git-master review found 854 uncommitted status entries: 43 modified, 31 deleted, and 780 untracked; no staged changes. The substantive cluster is CLID/raw-linear capture plus planar calibration, with Control Tower state, Unreal/LFS assets, and generated artifacts mixed into the worktree.
- Local `HEAD` is `97a8a9ab`; local `origin/main` is `a1606fa8`; configured `upstream/main` is `7439b07d`. Upstream has no merge-base with local `HEAD`, so this is unrelated-history migration, not an ordinary rebase. No Git refs, index, commit, rebase, or push were changed by the review.
- Recommended migration is selective and isolated. Highest-value candidates are upstream showflag parity `836f050a` and editor/RPC lifecycle hardening `8d00a0bd`; RHI statistics `f798c3fe`, collision/body setup `26ab271d`, and targeted build fixes are conditional. Preserve local CLID, flashlight, teach-repeat, dataset, launcher, environment-ledger, and Control Tower work.

### Active CLID collection program (2026-08-09)

- The active user-approved goal is autonomous, safe, restartable collection of teleoperation trajectories across environments, automated replay under four ambient/source-light conditions, CLID-compatible inverse-rendering outputs, and complete verification/provenance. Durable contract: [`docs/CLID_COLLECTION_CONTRACT.md`](../../../docs/CLID_COLLECTION_CONTRACT.md).
- Authoritative evidence: fixed exposure and scene-linear/raw input; 160 static multi-intensity scenes at 25-percent increments; moving sequences at 10 Hz with source `k=0.5`; no official v1 preprocessing/file contract. Keep `static_clid_groups` separate from `sequence_runs`.
- CLID predicts ambient RGB, scalar light contribution, and learned global light color. Geometry/material channels remain auxiliary unless separately trained.
- Source-built scene-linear/raw RGB acceptance and the one-frame, static-soak, and changing-pose runtime evidence gates are complete. Do not describe this as end-to-end CLID acceptance: packaged acceptance, asymmetric orientation/CFA, and auxiliary structured production acceptance remain open.
- The remaining packaged-runtime blocker is independent: corrupt CyberMarket `T_CokeBattery_N` source mip data means no fresh package exists.
- The only remaining package is stale (the fresh `Standalone-Development` package is absent); runtime collection against it cannot establish patched-renderer, pre-exposure, scene-linear Bayer, or production acceptance.

- For teach-repeat, rerun with injected or manual camera movement before treating the saved path or KITTI trajectory output as navigation-quality validation.
- For dataset export, run a future smoke on a moving path with known nonzero object/semantic diversity before claiming semantic-content richness; current exact smoke validates export mechanics on 3 static poses and all-zero object IDs only.
- For dynamic datasets requiring frame-perfect RGB/structured alignment, prefer scene-capture RGB or run a constrained Unreal repeat smoke before relying on viewport HighResShot outputs; the viewport path is live-faithful but records `same_unreal_frame=false`.
- Separate source cleanliness from package shareability in all Tower responses.
- Source state was purged at `a1606fa8` with 7 public non-licensed ledger environments and no tracked `.umap` or licensed content dirs; the current ledger now has 8 public non-licensed aliases, including package-covered/material-validated `infinigen_189cc130_polyhaven_v1`.
- For public_parking and industrial_studio, run visual/image-capture validation before treating either alias as visually validated; verify or author public_parking collision if walking, physics, or navmesh behavior matters.
- Before sharing a cooked package as clean public evidence, restore/recook and verify the public non-licensed ledger maps after the local Fab paks are no longer the active package.
- Before declaring public cleanup strict-complete, decide whether remaining Control Tower run artifacts and old helper-script history containing case-insensitive college/japanese-office references are acceptable operational history or require a second targeted purge.
- For `infinigen_189cc130_polyhaven_v1`, the next action is user runtime retry with `tools/spear-run live infinigen_189cc130_polyhaven_v1 --default`; fix or rerun the screenshot path before claiming visual QA, because screenshot validation remains blocked by early `QUIT_EDITOR` before deferred `HighResShot`.
- For sewer and museum, run separate movement/collision/navigation probes and visual QA before claiming simulation or visual certification; preserve the current startup-only limitation.
