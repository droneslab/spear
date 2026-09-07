# Approved training-only diagnostic attempt

Report: http://100.90.92.76:8774/ (tmux `training-wall-diagnostics-http`).
Root: `/mnt/share/local/eph/infinigen-worlds/_spear_capture_validation/hardware-wall-diagnostics-20260907`.
User approved a new 30-minute/2-GiB training-data diagnostic attempt after the
previous failed validation gate. Start1788763553 (06:45:53 UTC); deadline+1800.
Previous run/validation unchanged. No Unreal, candidate IES, production capture,
RAW transformation changes, commit, deletion or NAS write in this attempt.

## Findings

1. **Exposure-dependent tag corner bias.** Old SUBPIX detection sometimes finds
   a smaller square inside the actual black border, especially at short exposure.
   Visual overlays show inward edges on tags0/2; corner jumps up to~10px have
   homography residuals~4–6px, inconsistent with simple coherent camera motion.
   This is not evidence that the user failed to hold sessions static.
   CORNER_REFINE_APRILTAG rejects some poorly detected frames and yields reliable
   brackets for all six training poses.
2. **Shared geometry now works on training data.** Joint fixed-size, fixed-camera
   planar layout with per-pose camera transforms passes all six poses:
   RMS0.388–0.723px. Five poses observe tags0/1/2/3; mcl observes0/1/3. Missing tag2
   is not counted as an observation. No held-out geometry/pixels were reprocessed.
3. **Power command is nonlinear.** With the previously training-fitted inverse
   response, off subtraction and unsaturated samples,10% command gives~25% of
   full signal,50% gives~64%, consistently across all six training sessions.
   See report summary.json and per-bracket data in training-diagnostics-final.json.
   This is conditional on the empirical response, not independent lux calibration.
   Ratios are normalized within session ONLY for power-response diagnosis, never
   to pass cross-pose brightness gates. Dark/misdetected frames use the stated
   static-session assumption when no reliable homography exists (recorded).
   This cannot explain the previous failures at100% power.
4. **Geometry and aim explain only part of the mismatch.** Frozen beam/response,
   identical four-pose cohort and masks, one global scale: mean training leave-
   one-pose-out error13.09% old geometry →11.73% shared geometry →10.66% with
   small aim adjustment. On all six training poses:9.61% →8.61% with aim; worst
   pose still14.38%. These CV scores are diagnostic because beam/response were
   already learned from these training poses; not independent validation.
   Fitted optical-axis offsets about−1.45°/−2.35° are not measured mounting angles.
   Simple radial lens attenuation does not improve average error. No joint
   beam-shape/aim/lens/reflectance fit was performed.

## Evidence and safeguards

- `training-diagnostics-final.json`:198 training input hashes, corner shifts,
  registration choices, power ratios and per-exposure values.
- `tag-refinement.json`: line-based detections per training bracket, geometry,
  and rejected frames; missing detections are explicit.
- `geometry-aim-final.json`: joint layout, observations and matched-cohort
  controlled comparisons. Earlier ablation artifacts omit the three-tag mcl
  pose and are superseded; use FINAL, which explicitly records pose counts.
- `corner-overlays/`: red short-frame vs green alternate-bracket SUBPIX corners;
  these overlays explain the old detector failure, not new detector accuracy.
- Persistent watchdog now honors stricter per-run limits from the ledger and
  rejects engine stages for diagnostic-only attempts. It cannot lower100GiB
  free floor or restart a completed diagnostic attempt.
- Fourteen focused tests pass:8 budget,4 original geometry/physical,2 new
  partial-tag joint-geometry and synthetic fixed-shape aim-recovery tests.
  No comprehensive product-regression or production-acceptance claim.
- About15 minutes to main findings;5.3MiB output before final docs. No large runs.

## Next work (not performed/authorized by this diagnostic approval)

Integrate robust bracket selection/shared geometry and monotonic measured power
mapping; refit beam shape on corrected training data while preserving hardware
edge/ring structure. Keep aim as a conditional small offset, not established
hardware calibration. Establish the next validation protocol explicitly before
reusing failed held-out data or promoting a profile. New sewer scenes/sequence
remain gated. This diagnostic subtask is complete; original end-to-end goal is not.
