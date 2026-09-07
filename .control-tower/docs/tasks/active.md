# Active Tasks

## Current user goal: stereo teach/replay, button-triggered static sweep, check-ins

- [x] Implement calibrated stereo RAW, fixed-exposure 50% beacon sequence export,
  ROS2 MCAP/ground-truth odometry/TF, and the stereo preview video.
- [x] Verify a three-pose real-RHI sequence smoke and independent payload audit.
- [x] Verify the entire existing 301-pose route, 602 RAW images, MCAP/GT/TF and
  302 video frames with independent re-audit; publish local Tailscale viewer.
- [x] Add `spear sweep` with controller/Enter trigger, restoration and RAW audit.
- [x] Add standalone collection scene chooser; eight focused tests including
  generated JavaScript scene switching and local-only/output preservation guards.
- [x] Automatically refresh the collection chooser after simulator restoration;
  viewer errors cannot invalidate a successfully saved capture (unit-tested).
- [x] Check in source backend, existing lookdev/helper cleanup, capture workflows
  and existing lightweight Tower rules in separate commits.
- [ ] Resolve static dark-state stability and verify all 110 RAW images per pose,
  reverse sweep, dark recovery and return to teleoperation on real RHI.
- [ ] Exercise a fresh controller-taught trajectory and controller-facing workflows.
- [ ] Finish harness memory/log curation and organized check-ins.
- [x] User supplies wall-image archive; extracted locally without overwrites.
- [x] Confirm new 60-degree beacon, Mono8 format and 121.5 mm tag size; run
  bounded offline tag/exposure inspection (2.5 seconds, four tests passing).
- [ ] Resolve wall camera identity/response and light-to-camera pose before
  fitting a hardware calibration; saved codes do not scale linearly with exposure.

No NAS writes; no push authorization. See `docs/teach_stereo_capture_workflows.md`.
Older tasks below are historical workstreams, not a claim of current readiness.

## CLID collection program — runtime acceptance blocked

- [x] Define and implement the versioned `static_clid_groups` / `sequence_runs` contract.
- [x] Make collection restartable with atomic manifests, checksum resume, strict portable paths, and tamper-resistant provenance.
- [x] Build and dry-run validate multi-environment recorded-path orchestration for all four canonical ambient/source-light conditions.
- [x] Add and verify a scene-linear BayerRG16/no-demosaic production raw backend; keep PNGs preview-only.
- [x] Verify source-editor real-Vulkan raw acceptance in attempt4: shared frame 463/transaction 3, all 36 runtime getters, exposure and mapped-height joins, and payload hash recorded.
- [x] Validate moving trajectories and runtime completion evidence for the source-built real-Vulkan gate; realized auxiliary structured-channel production acceptance remains separate.
- [ ] Complete packaged Unreal validation after CyberMarket asset recovery and a fresh package.

## CLID packaged validation — blocked on CyberMarket asset recovery

- [x] Implement CLID runtime lifecycle, typed readback, FOV/planar isolation, and bounded teardown repairs; Inspector approved the handoff.
- [x] Fresh UHT and packaged-target compilation exposed the new UFunctions; source validation recorded 245 tests with 1 skipped.
- [x] Exhaust local recovery safely and restore `T_CokeBattery_N` byte-for-byte after `ResavePackages` failure.
- [ ] User interactively redownloads Cyberpunk Market/AzovStal from Fab/Epic and provides an authoritative `.uasset` or provenance-matching PNG.
- [ ] Verify the replacement, rerun the clean cook/package, and then run the approved packaged viewport and planar acceptance gates. Do not claim a fresh package until those steps succeed.

## CLID raw backend / UE5.5.4 engine validation — blocked

- [x] Implement strict synthetic Bayer/raw provenance, fail-closed evidence validation, exact-view identity, shared-target staging, getter provenance, and mapped-height/readback guards.
- [x] Pass exact UE5.5.4 patch dry-run with fuzz and offsets disabled; preserve patch SHA-256 `3c2324a89d274fd9f610155952c8e1d66d94e1852e4b7c308120e75343a298a6`.
- [x] Restore the promoted installed engine to the six pinned unpatched hashes after the unsupported installed-build compile path was rejected.
- [x] Provision a separate Epic-authorized UE5.5.4 source checkout and verify all six pinned bases. The shallow checkout is `/home/yashturkar/UnrealEngine-5.5.4-source` at tag `5.5.4-release`, commit `2d53fcab0066b1f16dd956b227720841cad0f6f7`; it matches the pinned bases but is not the promoted CL `40574608` installation.
- [x] Apply the patch in the isolated source checkout, compile Engine/Renderer plus SPEAR, and retain changed binary hashes.
- [ ] Run packaged adversarial raw-capture/runtime gates before setting any production verification flag; blocked by the CyberMarket asset.
- [ ] Run packaged asymmetric-chart orientation/CFA validation; source-editor orientation remains `unverified_requires_packaged_asymmetric_chart`.

## Git integration review — selective migration pending

- [x] Audit local worktree, configured remotes, topology, and likely conflict areas.
- [x] Confirm local `HEAD` `97a8a9ab`, `origin/main` `a1606fa8`, and `upstream/main` `7439b07d`.
- [x] Confirm `upstream/main` has no merge-base with local `HEAD`; ordinary rebase or wholesale replacement is not a safe integration path.
- [ ] Review isolated patches for upstream showflag parity (`836f050a`), editor/RPC lifecycle hardening (`8d00a0bd`), and optional RHI/collision/build changes before any selective port.
- [ ] Separate or snapshot the 854-entry dirty worktree before migration; no commit, rebase, or push has been authorized.
