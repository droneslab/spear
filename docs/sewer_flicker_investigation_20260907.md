# Post-checkpoint diagnostics

## Short probe outcome

Viewer: http://100.90.92.76:8777/ (tmux `sewer-flicker-http`). Local run
`sewer-flicker-ab-20260907`: 271 seconds renderer stage, about 770 MiB;
600-second/2-GiB attempt guard. Engine exited, no renderer left active.

IMPORTANT: both condition readbacks were `StochasticInterpolation=0`. The
proposed intervention was already active; these are repeats, not a valid
changed-setting comparison. No improvement is claimed or promoted. Added an
early guard against collecting an unchanged setting on future probe runs.
This corrects the earlier suggestion that toggling this CVar would change the
current sequence. The runner not explicitly applying a preset does not imply
the effective runtime value differs.

Eight stationary and twelve moving samples per repeat, source frames230–241.
Stationary left-linear per-pixel relative standard deviation: median0.158% /
0.143%, p95 16.63% /16.67%. Mask mean signal(0.01,2). Moving compensated p95
residual mean identical19.09 gray levels. Noise tail persists at fixed camera;
this supports a render-stability issue, not video FPS. It does not distinguish
AO/GI, reflections or aliasing. VLM inspected matching moving frame6 previews.
No full rerender, build, beam refit, or production sampling change.

Next distinct experiment should compare last-sample capture with a bounded
stationary accumulation diagnostic, then test spatial sampling on a short
moving segment; do not silently average across trajectory frames. Preserve
all original RAW meanings and expose any sensor-integration assumptions.

Baseline checkpoint: `45fa7464`. No full render or engine rebuild in this pass.

## Surface flicker, not missing video frames

User reports flickering surfaces throughout the latest route. Compared
`sewer-matched-sequence-20260907` with
`sewer-v2-powercurve-replay-20260907/sequence`, under the local validation root.

- Both videos sequentially decode to 302 frames: 300 intervals of 100 ms and one
  67 ms endpoint interval. Same source-route hash and sampling/settling settings.
- Saved exposure scale is 1 for every frame, both runs; recorded camera cuts
  are false for every retained frame. No exposure pumping or recurrent cut
  evidenced by these fields.
- Decoded video versus source PNG mean absolute byte error at frames
  25/90/150/210/270/300: old 1.63–2.22, new 1.68–2.36 out of 255.
  Compression is not absent, but these checks do not indicate gross corruption.
- Exploratory motion-compensated source-PNG comparison: every tenth adjacent
  pair from 10 through 290; left view resized to 480×300; backward Farneback
  flow; mask excludes border and gray values outside (10,230). Average pairwise
  median residual 1.21 gray levels for both; average p95 12.21 old, 13.52 new.
  This is NOT a calibrated flicker metric: motion, disocclusion, view-dependent
  reflections and increased brightness confound it. It supports looking at
  source rendering, not blaming video timing.

Source findings: `ConfigureLumenRawLinearCapture` retains lighting history but
explicitly disables AA, temporal AA, motion blur and tone mapping. Sequence
retains only the last of six captures per pose; it does not average them.
The static runner applies `BILINEAR_PROBE_CVARS`; the sequence runner does not.
Those static settings include AO integration and non-stochastic probe
interpolation, with an explicit warning that moving-camera streaking requires
separate qualification. Do not blindly apply the whole static preset to video.

Working hypotheses: spatial/specular aliasing and stochastic Lumen/AO history,
made more visible by 2177 rather than 1700 cd. Exact contributions are unproven.
RAW storage itself does not impose playback FPS; this capture path omits some
display smoothing. The GPU reports RTX PRO 4000 Blackwell, 24467 MiB; there is no
evidence here that insufficient GPU capacity caused playback stutter.

Next renderer experiment: same short route segment, baseline versus one sampling
change at a time. First separate stationary lighting noise from moving-edge
shimmer; then test stable probe interpolation and spatial supersampling. Keep
RAW/linear outputs unchanged in meaning; no arbitrary temporal blur of dataset
frames. Cap this at 10 minutes/2 GiB; no full five-scene/301-frame rerender.

## Shutdown race

Actual WorkQueue header compiled with minimal Unreal-independent shims and
system Boost. A callback is held open while the worker terminates the queue,
then released. Original header reproducibly exits SIGSEGV (-11); core dumps
disabled. Regression does not launch Unreal or allocate large artifacts.

Source fix retains a shared context for run/poll/post, stops retired contexts,
and prevents a retired run from restarting the current queue. Twenty termination
cycles plus reinitialization/reset pass. This is native regression evidence,
NOT a rebuilt-plugin or live Unreal shutdown validation. Changes remain local.

## Beam fitting remains separate

The prior 6.3/15.3/23.0% errors are hardware signal-fit errors, not frame-rate
or video quality scores. No candidate refit, held-out retuning or promotion in
this pass. Camera shading, wall reflectance and emitter assumptions remain
confounded; flicker must not be 'fixed' by changing the hardware beam fit.
