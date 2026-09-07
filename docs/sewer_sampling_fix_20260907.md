# Sampling fix: implemented, short-probe improvement, full replay pending

Viewer: http://100.90.92.76:8778/ (`sewer-flicker-fix-http` tmux).
User requested an actual flicker fix, not another unchanged-setting test.

## Implementation

`render_stereo_sequence.py --integration-samples 8 --render-scale 2` opts into
fixed-pose linear sample averaging and 2× spatial resolution per axis followed
by area filtering before calibrated lens remapping. Same output camera size,
rig, path, exposure and beacon. No mixing across trajectory frames. Default
sampling remains unchanged pending user visual acceptance of the moving clip.

High-resolution mode sets/readbacks/restores8192 virtual shadow-map pages.
Source means are explicitly labelled derivatives, not untouched RHI readbacks.
Native constituent state and pixel hashes are recorded; constituent images
are not retained, so mean recomputation is NOT an independent audit guarantee.
Sequence integrity audit checks the sample-state joins and final warp/RAW/bag
derivation. Averaged renderer output stores RGB, omitting unused alpha.

Tests cover averaging versus last readback, duplicate transaction rejection,
count caps, supersampling pixel centres and checkerboard area filtering.
Existing stereo camera/RAW/sequence IO regression tests pass. Real-RHI probes
verify the supersampled projection and frozen stereo state during capture.
No engine rebuild needed for this sampling change. Prior C++ shutdown fix
remains source-only and separate. No commit/push in this turn.

## Evidence and limits

All runs use local validation-root subdirectories and separate10-minute/2-GiB
guards. No old captures overwritten and no full route rerendered.

1. `sewer-flicker-mean8-20260907`: last sample versus8-sample mean. Stationary
   relative-noise p95 falls16.64%→4.28% (74% reduction); moving flow residual
   unchanged19.09. This isolates a real reduction in stochastic noise.
2. `sewer-flicker-spatial2-20260907`: spatial candidate produced repeated
   virtual-shadow pool overflow at4096 pages. Stopped early; partial output
   preserved and rejected. This warning was not found in the delivered route
   log; it arose in the new higher-resolution probe, not a proven explanation
   for the original complaint.
3. `sewer-flicker-spatial2-pool8192-20260907`: reused completed baseline from2,
   reran only candidate with8192-page pool. All20 candidate samples complete;
   no overflow warnings. Stationary relative-noise p95 16.68%→1.95% (88%
   reduction); median0.163%→0.040%. Moving flow-residual metric19.09→18.45
   (3.3% improvement). This metric includes motion/disocclusion and specular
   changes; it does not prove every visible flicker or trail is eliminated.

Viewer shows a1.2-second loop, current on left and candidate on right, with
full-resolution selectable stereo samples below. VLM inspected candidate
moving frame6: reduced fine aliasing, retained scene structure; single-frame
inspection cannot certify absence of trails. User should inspect loop motion.

Do not silently promote this to a fully fixed301-frame sequence. The short
probe demonstrates noise reduction; moving-surface improvement is modest by
the current metric. Full supersampled replay would also need a larger runtime
allowance than the existing25-minute sequence-stage cap and storage forecast.
