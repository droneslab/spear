# Experimental replay, 2026-09-07

The user requested the same five saved sewer poses and the same 301-frame route,
without teleoperation. This authorizes exploratory capture despite the failed
hardware fit gates; it does not certify the light or sensor model.

Use the existing `BeaconMatchedCandidate_v2` IES and the frozen power curve from
`hardware-wall-corrected-20260907/calibration/candidate-frozen.power.json`.
The latest analytical beam candidate has not been exported to Unreal.

Output root: `/mnt/share/local/eph/infinigen-worlds/_spear_capture_validation/sewer-v2-powercurve-replay-20260907`.
Persistent watchdog: 90 minutes overall, 60 GiB overall, 100 GiB free-space floor;
15 minutes static, 25 minutes sequence. No automatic full rerenders. Preserve old
outputs and write no NAS data. Export recovery may reuse saved pixels.

An initial static preflight failed before engine launch because provenance assumed
the external power-curve path was inside the repository. Path handling was fixed
and checked; capture uses the fresh `scenes-capture` directory.

Capture finished: five original poses, 550 static RAW images; original 301-frame
route, 602 bag RAW images, 302 preview video frames including terminal hold.
Sequence full integrity audit and independent static collection audit pass
(`sequence/audit.json`, `job-004.log`). About 36 GiB, 38 minutes overall;
static capture 458 seconds, sequence plus export/audit 1405 seconds, static audit
59 seconds. All jobs finished; no Unreal process remains.

Viewer: http://100.90.92.76:8776/ (tmux `sewer-powercurve-replay-http`). It links
the prior v2 capture for comparison. New route brightness is 2177.0825 cd at 50%.
Static matrix retains 0–100% in 10% steps and 1/2/4/8/16 ms, stereo 1920×1200.

Visual review: all five 50%/4ms left previews and route frames 25/150/270/300
checked. Original viewpoints retained, softer footprint and textures present;
near reflective cables/chain can saturate, and bounded lighting remains uncertified.

Unreal SIGSEGV occurred after frame 301 during requested shutdown in
`WorkQueue::run`/`io_context::restart` (`job-003.log`). Client continued through
bag/video export and full audit successfully. This is an unresolved shutdown
defect, not a claimed clean engine exit. No frame rerender or export recovery.
The user did not request an engine rebuild in this replay task.
