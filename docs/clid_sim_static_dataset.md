# CLID simulation static dataset

The resumable capture driver is `examples/flashlight/clid_sim_capture.py`.
It writes renderer-derived synthetic RGGB `uint16` arrays; these are not native
FLIR RAW and no ZED/LiDAR records are fabricated.

Safe checks and the five-scene gate:

```bash
PYTHONPATH=python python examples/flashlight/clid_sim_capture.py plan --pilot
PYTHONPATH=python python examples/flashlight/clid_sim_capture.py preflight --dry-run
PYTHONPATH=python python examples/flashlight/clid_sim_capture.py preflight
PYTHONPATH=python python examples/flashlight/clid_sim_capture.py capture --pilot
PYTHONPATH=python python examples/flashlight/clid_sim_capture.py capture --qa
PYTHONPATH=python python examples/flashlight/clid_sim_capture.py qa-review
PYTHONPATH=python python examples/flashlight/clid_sim_capture.py qa-review-set sewer/sewer-scene-000001 --status accepted --reason "reviewed"
PYTHONPATH=python python examples/flashlight/clid_sim_capture.py audit
```

The pilot is exactly two Sewerage scenes, two Museum Demo scenes, and one
Shopping Mall Scene scene. The QA stage expands that to 17/17/16 (50 total).
Production is gated on a complete pilot and QA manifest phase and then expands
to 167/167/166 (500 total). It uses `/mnt/share/local/eph/clid-sim-dataset` by
default, 1920x1200 stereo, render scale 2, eight fixed-pose scene-linear mean
samples, 11 beacon powers (0–100% in 10% steps), and five exposures
(1/2/4/8/16 ms at 12 dB). Runtime environment lights are scaled to 0.5 and
the matched 60-degree beacon is enabled.

The world-bounds fallback has an interior acceptance gate. A candidate is
accepted only when its 100 cm camera center has a downward-facing ceiling hit
20–1200 cm above it, all eight horizontal rays keep at least 30 cm clearance,
and the 12 m rays show either an opposing enclosure pair or at least three
enclosure hits (with at least two hits required in all cases). New scene
manifests record floor, ceiling, and horizontal trace evidence under the
`spear.interior_pose_acceptance.v1` contract. Scenes captured before this gate
remain readable but are reported as `legacy_unverified`; they are not
retroactively certified.

After the pilot is visually accepted, run QA and inspect its 50 scenes:

```bash
PYTHONPATH=python python examples/flashlight/clid_sim_capture.py capture --qa
```

After QA is accepted, the bounded full run is:

```bash
PYTHONPATH=python python examples/flashlight/clid_sim_capture.py capture --production
```

Production requires 350 GiB free and refuses a projected dataset over 300 GiB;
it runs at most ten scenes per Unreal instance, retries a failed scene once,
and leaves atomic `.in_progress` scene directories for resumption. The viewer
is explicit and read-only:

```bash
PYTHONPATH=python python examples/flashlight/clid_sim_capture.py viewer --bind 127.0.0.1 --port 8778
```
