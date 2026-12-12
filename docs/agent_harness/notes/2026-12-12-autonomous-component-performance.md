<!--
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
-->

# Autonomous component collection implementation

User authorized implementation after reviewing the full plan. User clarified
that no arbitrary speed target should change scientific quality. Keep full
quality defaults, eliminate wasted work, and run collection without routine
LLM polling. Museum and Mall remain held after the original Sewer sequence.
The user paused the Codex goal through the UI. Do not recreate an active goal
for ordinary collection.

Main producer Python is frozen until original Sewer capture and independent
audit finish. Development is isolated at
/home/yashturkar/Workspace/spear-performance-work
This detached worktree was overlaid with the actual dirty main sources,
preserving prior work. Main scene assets are shared through a Content symlink
for read-only game runtime. No original producer/native binary was edited.

The original Python baseline is preserved at
/mnt/share/local/eph/clid-sim-dataset/experiments/sequence-performance-20261212/baseline-source
Its cpp/python/docs links resolve main paths, so native provenance must be
recorded per benchmark run. Capture comparisons require identical immutable
subset routes, rebased timestamps and original source route/indices.

Implemented in the isolated checkout:

- Managed foreground/detached jobs with explicit route queues, PID/start-time
  ownership, stop-after, position/sequence pause, safe resume, automatic audits,
  cheap status and durable logs. Job state is the sibling OUTPUT.job directory.
- Bounded ordered background writes with atomic/fsynced commits, two pending
  positions, failure propagation, resume-safe storage accounting, and byte
  reservations for pending payloads.
- CPU capture modes skipping unused lens work/copies with identical integration
  order and constituent hashes. Capture begin errors always execute end_frame.
- Per-stage timings with bounded recent512 percentile samples and all-time
  counts/means. Local worker samples resources every30seconds without an agent.
- Interactive responsive route/stereo/geometry/resource/timing dashboard,
  existing-server directory mirroring, and comparison viewer under development.
- Opt-in native render-only fence completion. Receipts explicitly have no CPU
  pixels. Full-pixel path remains default. GPU accumulation is deferred until
  native measurements justify its shader/rounding/provenance changes.
- CPU replay, native-plan, bounded native baseline/candidate capture and all50
  reconstructed-state comparisons. Native benchmark completion alone does not
  accept quality. Repeat baseline rendering to estimate renderer variability.
- Capture identity includes native Sp-module hashes as well as Python, map,
  route and calibration inputs.

Evidence so far:

/mnt/share/local/eph/clid-sim-dataset/experiments/sequence-performance-20261212/cpu-replay/cpu-benchmark.json
Three fullresolution CPU replays alternate order. Median legacy lens-work path
5.7414s, optimized3.55445s, speedup1.6153; byte-identical pixels/evidence. These
are CPU-only measurements under concurrent system load. Earlier single-run
11.23/4.00s evidence is historical and must not be substituted for native speed.

/home/yashturkar/Workspace/spear-performance-work/tmp/native-render-only-build/native-build-result.json
Actual UE5.5.4 UHT and all52module units compiled with Werror and linked. Native
source/binary changes stay isolated. Runtime loader prerequisites pass. The
updated binary after the single-buffer guard fix has SHA256
664dde3790e1eaf0ffcbf059c1e0df6313b70eb0ec1e943b70245ce08cbf9c30.
Native runtime probe and benchmark are still pending, gated on original Sewer
readiness and actual Unreal process exit.

Root integration must preserve unrelated work and copy only explicitly changed
files with backups/hashes. Never change the active original producer before its
final identity check. Run native probe, bounded native benchmark, image/geometry
comparison and required tests before reporting native performance acceptance.

## Integration and native probe, 20:02–20:25 UTC

Original Sewer completed all600positions and full independent artifact/geometry/
trajectory audit at20:02. Minimum validnormalfraction0.8106762, support probes
598centralray+2supportsphere. Originaldata untouched, Museum/Mall held.
Native attempt1 failed because the three new functions were absent from Python's
reflection signature allowlist. Added the exact signatures in flashlight_profiles.py.
Attempt2 passed full/render-only/full/render-only actual stereo transactions.
A redundant probe callback missed completion_wait events, so reviewed receipt
binds its saved per-eye native evidence instead of launching a third probe.

/mnt/share/local/eph/clid-sim-dataset/experiments/sequence-performance-20261212/native-probe-attempt2/native-render-only-probe-reviewed.json

Integrated35explicitfiles into main with byteverified atomic replacements and
original backups. Deployment manifest identifies every old/newhash. Runtime .so,
.debug and.sym match and deploy together. Native SHA is now
1b26940a1f81f286e04c20c7faf9ed766ebdf51597f4bd4207edce33157d5e7a.
The same single HTTPserver was restarted on8781 to support nested dashboard
pages and JPGpreviews while preserving the original gallery/benchmark.

Auditor now verifies/decodes native artifacts from one diskread perfile. Geometry
calibration maps are cached without changing renders/warmups. Actualframe500
cached outputs match saved depth/mask/normals bitforbit forboth eyes. Explicit
selected-frame verification speeds comparisons and single-frame rendering while
default consumer construction still verifies allframes.

Paired pilot attempt1 failed before Unreal startup because the baseline snapshot
lacked its editor config directory. Added the editor symlink and preserved failed
artifacts. Paired attempt2 runs in tmux spear-performance-pilot2 from main.
After it, the local quality driver executes the planned12fixedviews+30continuous
positions, reusing original600baseline and scoped mapped comparisons. User asked
to follow the plan without further feature/validation expansion. Keep no new
production60s/othermap captures. Native render-only remains opt-in.

## Completed implementation and planned validation

Installed files match deployment-manifest.json. Planned12fixedviews+30continuous
positions completed through the main public managedCLI, all13datasets audited.
No other productionmap or full60ssequence was launched. Reports completed21:41UTC.
Default quality settings remain8samples,2xrendering,30viewportwarmups and64off
renders. Continuous30positions took1601.45s capture/init +28.996s independent
audit =1630.45s total (27.17min). Median position production50.17s, recent commit
interval56.22s. This is a short pilot, not a measured optimized600-position run.

Paired3-position native experiment used identical isolated nativebinary for old
Python/newPython: baseline416.80s includingaudit, candidate277.21s includingaudit.
Candidate used opt-in render-only warmups. 300comparisons medianRAWPSNR116.92dB,
minimum77.80dB; displaySSIMmedian0.9999999718/min0.9999998302. Depth/mask/normals
matched exactly. Both sides used the same independent audit. CPU replay3repeats
median5.741/3.554s (1.615x) retained exact pixels/evidence.

Historical600baseline comparison of12globalviews+3continuouskeyframes covers
1500reconstructed states/eye pairs: SSIMmedian0.99993237/min0.97847909; RAWPSNR
median76.6849/min40.6681dB. Depthq95 and maskdisagreement are0 for compared views.
This differs from the paired experiment; historical source input/renderstate
can differ. No automaticquality acceptance is claimed. Direct references and
temporal diagnostics for all30continuous positions are published. Inspected
worst-case view54 directP50 baseline/candidate previews; no gross scene mismatch.
GPU averaging remains deferred, and native render-only stays opt-in.

/mnt/share/local/eph/clid-sim-dataset/experiments/sequence-performance-20261212/implementation-completion.json
/mnt/share/local/eph/clid-sim-dataset/experiments/sequence-performance-20261212/quality-validation-summary.json
http://100.90.92.76:8781/comparison/performance/quality-results/

The user explicitly asked to stop expanding engineering/tests and follow the
plan. No further tests or features were added after planned validation finished.
Original600-position Sewer dataset remains intact and audited. User reports
sharpturns are unsuitable for SLAM; D-027 defers that discussion without route
changes. Codex goal stays userpaused, Museum/Mall held. No commit or push.
