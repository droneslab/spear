# Checkpoint: delivered captures, provisional hardware beam match

## User review and next sim-to-real step

The user has mixed feelings: removing the sharp circle helps realism, but the
new spread appears wider/softer than the hardware and the wall comparison lacks
a recognizable circular footprint. Preserve this version and the texture fixes
as a reproducible checkpoint; do not treat the hardware match as finished.
The ~2.3% runtime wall result validates Unreal against the fitted model, not the
model against hardware. Next compare hardware versus simulation at the same
tag-derived wall pose, camera/exposure and edge-preserving display scale.
Account for pose/incidence, camera-response uncertainty and the radial-symmetry
assumption. Fit the hardware's circular footprint and transition, rather than
optimizing for softness. Existing data delivery/RAW audits remain valid; they
do not establish photometric realism. New calibration work follows this commit.

## Final handoff (supersedes the progress checkpoints below)

Report: http://100.90.92.76:8772/ (tmux `matched-report-http`). Static-only
chooser remains http://100.90.92.76:8771/. Both are bound to the Tailscale IP.
Report root: `/mnt/share/local/eph/infinigen-worlds/_spear_capture_validation/sewer-matched-report-20260907`.
Contains scene/exposure/light selection, same-time previous/new video switch,
RAW/linear downloads, ROS2 bag, measured wall comparison and limitations.
HTTP200 checked for report, scene page, both videos, beam page and sequence audit;
report JavaScript syntax checked. No automated browser interaction test available.
Sequential video decode yielded302 frames; seven source-preview comparisons
(0,25,90,150,210,270,300) have mean absolute compression errors1.53–2.22/255.
OpenCV random frame seeking was inaccurate at270, so validation used sequential
decode instead. This was a seek diagnostic artifact, not a dropped video frame.

Five original authored poses:550RAW,7.5GiB, all independently re-audited against
source poses, runtime v2 IES hash, original-to-warp-to-RAW derivation and stereo
joins. Output `sewer-matched-scenes-20260907`; independent log is sibling
`sewer-matched-scenes-20260907-independent-audit.log`.
Sequence:301frames,602bagRAW,302video frames including terminal hold, unchanged
source route hash/timing,50%/1700cd and4ms. Full audit PASSED in
`sewer-matched-sequence-20260907/audit.json`; ~29GiB including preserved partial
bag. Twenty-minute outer cap interrupted first bag export after all rendering
and Unreal shutdown. `finalize_saved_stereo_sequence.py` rebuilt the bag/video
from saved frames, then verified everything; no renderer relaunched. Partial
bag retained as `bag_interrupted`, original failure manifest retained. Final
manifest complete. No render/export jobs remain live.

VLM inspected all five static views and sequence samples25,90,150,210,270,300:
texture detail present, smoother beam falloff, physical distance shading and
reflections retained; close highlights can clip with the chosen exposures.
Measured beam shape passes v2 wall gate (~2.3%p95 vs desired radial curve).
This is a reference-fitted radial beacon with Lumen rendering, NOT a certified
FLIR sensor/absolute-radiometry calibration. Static settling is bounded and
not strict convergence certification; dark residual fluctuations are disclosed.
No NAS writes, Git commits/push, product rebuild or hundreds-GB sampling run.
Historical progress notes below are retained as provenance, not current tasks.

## Latest: final five-scene capture running with texture preparation

UPDATE: five-scene job completed exit0, engine closed; collection status
captured_requires_visual_review, five passing per-scene110RAW audits (550total),
7.5GiB including parents/previews. VLM viewed all five (remaining clutter100%1ms
and chamber100%4ms): detailed control equipment, lit near brick with smooth
falloff into chamber; specular clipping at close surfaces remains exposure-
dependent. Source poses preserved. Served static chooser at100.90.92.76:8771
via tmux matched-scenes-http; verify HTTP response if initial startup raced.

FULL SEQUENCE NOW STARTED, exec session29045,1200s hard cap. Output local root
`sewer-matched-sequence-20260907`, siblinglog. Command render_stereo_sequence.py
--path-file .control-tower/runs/stereo-sequence-full-route-20260906/source_path.json
--matched-beacon --texture-ready --sewer-decal-fallback --startup-frames30.
Default301frames10Hz,4ms,50%/1700cd, six settling pairs,30view warmupframes.
Do not restart without checking actual process/session; next observe progress,
inspect sequence VLM and bag/RAW checks, then generate/serve finalreport.
Report generator present but not executed. Full goal NOT yet complete.

Previous goal turn was progress (v2 wall pass and bounded sewer A/B). Added
`capture_texture_readiness.py`, scoped Editor.AsyncTextureCompilation=0,
r.Streaming.FullyLoadUsedTextures=1 and r.MaxAnisotropy=16; invokes registered
Editor.AsyncTextureCompilationFinishAll then30 view warmup frames. Verified
console implementation in UE5.5 TextureCompiler/AsyncCompilationHelpers source.
Not a per-texture mip-count certificate. Runtime readbacks succeed; first
preparation3.1s. This avoids compilation placeholders during final captures.

`render_matched_sewer_scenes.py` runs the exact five authored poses with shared
session, matchedv2, scene lights0.1, decal fallback, bilinear/temporal-AO preset,
practical eight-pair native settling and110RAW perpose. Started with1200s hard
cap, active exec session13214 at time of note. Output local validation root
`sewer-matched-scenes-20260907`; sibling `.log`. Check collection.json, scene
manifests and current process before any relaunch. First three complete and
110RAW integrity audits pass each; fourth in progress. VLM viewed corridor
100%1ms, near-wall100%1ms, reflective-water100%4ms. Sharper materials and no
missing vent mask; close metallic chain clips at4ms. Historic semantic label
reflective-water is not visually a clear water shot; preserve exact pose as
requested, do not claim this proves water coverage. Dark pair mean changes
corridor0.69–0.74%, near-wall0.40–0.56%, third0.21–0.22%; not strict convergence.

Sequence runner now has opt-in `--texture-ready` using same helper, restores
settings on exit. Full route NOT launched yet. Use existing301frame route with
--matched-beacon --texture-ready --sewer-decal-fallback, original timing and
4ms/50% light. New `write_matched_beacon_report.py` creates compact linked HTML
only after five scenes and full matched301frame sequence are present; not yet
run. It uses local symlinks for datasets, no NAS writes. Need serve final report
on100.90.92.76 (8770 currently hosts old offline fit; choose free port).
Tests this turn: readiness1, scoped settings4, collection9, sequenceIO5 pass.
Full goal remains active; finish datasets, VLM sequence and all scenes, verify
RAW/bag/timing and report before completion claim.

## Latest: v2 beam passes real-RHI wall check

Quality probe subsequently COMPLETED exit0 (session68409 terminal), all three
presets and nine retained stereo pairs, under seven-minute cap. Root
`/mnt/share/local/eph/infinigen-worlds/_spear_capture_validation/matched-quality-20260907`.
VLM inspected baseline bright, resident bright, temporal bright and temporal
dark last: baseline vent panel lacked grille pattern; resident shows grille;
third preset has substantially sharper foreground pipe/concrete detail. Unreal
log shows texture compilation continuing through first two presets. Therefore
this is evidence that texture readiness is a real issue, NOT a clean isolated
causal A/B for anisotropy or temporal settings. Need prewarm until texture work
finishes before final capture and before attributing quality differences.
Dark median relative pair changes baseline0.700/0.789%, resident0.551/0.661%,
resident+temporal0.322/0.446% (left/right). Improvement observed but confounded
by residency/time; no strict convergence pass claimed. Dark VLM shows emissive
vent and small bright distant patches; bright4ms foreground clips heavily.
Use1ms previews from preserved linears for material review; do not normalize
frames or alter RAW. No production outputs yet. Next implement bounded texture
readiness/prewarm for final runs, qualify dark/material appearance with ready
textures, then five practical authored sweeps and301frame route plus report.
Tests now matched4, session5, RAW14, interactive10 pass; pytest unavailable,
tests were run directly with unittest. No commit or Git mutation.

V2 import verified brightness3400/multiplier1. Runtime default for opt-in matched
capture now selects v2, while historical v1 remains auditable. Bounded wall run
`/mnt/share/local/eph/infinigen-worlds/_spear_capture_validation/matched-wall-v2-20260907`
completed exit0 with all five states. Analysis passes both eyes: full-field
p95 shape error2.255/2.332%, versus v1~8%; central plateau p95~0.15%; center
brightness ratio~0.9998; power doubling error~0.03%. VLM inspected fixed1ms
new-beam preview: gradual radial falloff without old abrupt cone cutoff.
This proves imported shape fidelity on the test wall, not full sewer realism.

Added bounded `probe_sewer_matched_quality.py`: near-wall authored pose,
scene lights0.1, matched v2, decal fallback; baseline vs full used-texture
residency/16x anisotropy vs those settings plus existing temporal-AO/bilinear
probe preset. Each uses eight bright settle pairs, eight dark settle pairs,
twelve dark measurements; only bright and dark endpoints retained. Scoped
settings restored. Run launched with420s cap at local validation root
`matched-quality-20260907` (console sibling `.log`). Observe existing process
before restarting; inspect manifest and images. No final five-scene dataset or
route yet. Current work is progress, not completion.

## Latest: runtime v1 wall check and angular correction

Previous goal turn was progress (new radial fit/export/import). Current turn
wired `--matched-beacon` into shared stereo capture, static CLI and sequence CLI.
`matched_beacon.py` verifies assigned IES UObject identity, file hash, disabled
IES brightness override, multiplier1, brightness3400, and support cones88/89.
Those wide support cones let the IES determine the actual61deg beam shape.
Static metadata and sequence/static inspectors now distinguish matched versus
original cone contracts. Production defaults remain original until validation.

`probe_matched_beacon_wall.py` completed a real-RHI five-state comparison on a
temporary8m neutral wall3m ahead, 30 warmup frames then five x eight pairs,
retaining only final pairs. Root:
`/mnt/share/local/eph/infinigen-worlds/_spear_capture_validation/matched-wall-20260907`.
Exit0,360MiB; all five states, both eyes. Engine closed. VLM inspected clipped4ms
and fair unclipped1ms previews: new beam has a gradual tail, original hard edge.
`analyze_matched_beacon_wall.py` rereads/hashes source arrays and makes HTML.
Center brightness ratio new/old~0.9998, power doubling error~0.028%, central
profile-ratio p95 error1.34%. Expanded wall-angle check to38deg FAILED the5%
gate: p95 error~8%. Do not misreport its overall analysis as passing.

Diagnosis: UE5.5.4 IES importer evaluates256-wide texels at k*180/256 degrees,
but shader samples theta/180 without a half-texel offset. Expected half-texel
broadening0.3515625deg explains most edge error (outer observed/ideal~1.085,
observed/shifted~1.023). Added optional exporter precompensation; center remains
3400cd. Four IES tests pass, including explicit importer+sampler reconstruction.
V2 artifact exported at local `calib-captures/spear-beacon-ies-v2-20260907`.
Versioned non-overwriting import commandlet was launched for
`/Game/SpearCalibration/BeaconMatchedCandidate_v2`; check its `unreal-import.json`
and log/session before proceeding. Code still selects v1. Next select v2 while
preserving audit support for historical v1, repeat bounded wall A/B and require
outer-angle check. Then texture/dark measurement and final static/flythrough.
Tests this turn: matched3, stereo session5, RAW exporter14, interactive10 passed;
later IES4 passed. No full suite claim. No final datasets yet.

User goal on 2026-09-07: achieve photorealism, generate the same static scenes
and same existing flythrough using the new matched beacon, and deliver HTML.
New controller-taught paths are deferred. This goal is NOT complete.

## Required final evidence

- Runtime-verified matched light shape/brightness on a neutral wall before sewer
  capture. Compare held-out hardware poses; retain camera-response and geometric
  assumptions instead of claiming certified absolute calibration.
- Texture/residency and dark temporal behavior measured with bounded tests;
  visually inspect results. No hundreds-of-GB intermediate sampling campaign.
- Same five authored poses in `examples/flashlight/sewer_static_pose_manifest.json`:
  corridor, near-wall, reflective-water, clutter-pipes, larger-chamber. Preserve
  0..100% by10 and five exposure brackets per eye, 1920x1200 stereo RAW.
- Same existing route as
  `.control-tower/runs/stereo-sequence-full-route-20260906/source_path.json`, with
  matching timing; previous reference is301 stereo frames at10Hz. New matched
  beacon render, linear parents, RAW, preview video and existing bag export.
- HTML comparing old/new views, selectable static exposure/light/scene, matching
  flythrough, measured checks, remaining limitations, and downloadable artifacts.
- All generated data on local eph, no NAS writes. Independent pixel/geometry
  checks do not by themselves prove visual realism; VLM inspection is required.

## Current progress

Previous pre-goal turn produced useful offline fit evidence and one capped
runtime attempt; it was progress, not completion. No active old simulation job
was found at the start of this goal turn.

Added explicit radial-symmetry fit to avoid unconstrained independent vertical
spread. Fit on six poses, validation on three whole held-out poses. Result:
width parameter33.1839deg, shape2.2074, FWHM61.0806deg. Fitted image-center
offset(+0.869,-2.406deg) is not a measured mount rotation. Held-out shape errors
6.92%,7.27%,4.48% (per-pose brightness normalized) versus current spot model
10.31%,14.23%,8.58%. Source:
`/mnt/share/local/eph/calib-captures/spear-wall-fit-radial-20260907/fit.json`.

`export_beacon_ies.py` exports a centered radial LM-63 candidate with3400cd
on-axis, a smooth tail and zero backward light. Candidate omits unmeasured
mount offset explicitly; radial symmetry and extrapolated tails are assumptions.
Artifact: `/mnt/share/local/eph/calib-captures/spear-beacon-ies-20260907/`.
Three IES tests and ten wall tests pass. Engine5.5.4 IES loader and light component
source checked: imported profile is max-normalized, multiplied into light
brightness; runtime normalization and orientation still require a wall test.

`editor/import_beacon_ies_candidate.py` imports only a NEW asset at
`/Game/SpearCalibration/BeaconMatchedCandidate_v1`, never overwrites. A bounded
180s NullRHI Python commandlet import was launched; check `unreal-import.json`
and `unreal-import.log` in the candidate artifact directory, not just exit status.
Import completed: commandlet exit0, imported `TextureLightProfile`, brightness
3400 and texture multiplier1.0 verified in `unreal-import.json`. Asset is12KiB.
The candidate is NOT yet wired into static or sequence rendering. Existing
26/30-degree half-cone photometry gates must be extended explicitly with matched
profile identity/effective intensity evidence, never silently disabled.

Next: finish import, wire opt-in profile consistently through shared stereo
capture, verify imported photometry on a small transient neutral wall, then
texture/noise comparison and final five-scene/full-route captures. Keep the
complete objective active across turns; do not substitute offline fitting for
the requested final simulator outputs.
