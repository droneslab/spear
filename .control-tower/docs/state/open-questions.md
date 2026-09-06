# Open Questions

## Current workflow follow-ups (2026-09-06)

- Can bilinear four-probe interpolation remove the remaining static Lumen
  variation while preserving reverse-sweep/dark recovery and RAW provenance?
- Does a full taught route pass stereo-video/ROS2-GT export and controller
  return-to-teleop qualification, beyond the existing three-frame smoke?
- User owes controlled white-wall calibration data (not a software prerequisite).
- Should raw harness transcripts/logs remain local with only curated state in
  Git, or be included in the requested check-ins? Asked asynchronously.

## CLID collection program (2026-08-09)

## Sewer mono production follow-up (2026-09-05)

- How should the existing `camera_rigs[]` and per-eye synchronized-transaction seam be implemented and separately validated for stereo?
- Should the 1,712 Nanite/translucent `M_CrackDecalMaster` warnings be resolved or explicitly accepted before making texture-level visual-fidelity claims?

- What SPEAR raw representation will be versioned (packed Bayer or linear RGB), including black-level handling, bit-depth/range scaling, tensor normalization, resolution/crop, and color conversion?
- What radiometric calibration maps simulator light command to normalized CLID `k`, and how will commanded versus realized intensity be recorded?
- Should the strict 60° full cone intentionally leave the 63°×46° camera edges and 36.7° diagonal corners outside the light, or is a separate coverage policy required?
- Which ambient contributors (fixture, sky/environment, baked/static, emissive, fog/reflections, post-process) are controllable and verifiable for realistic low-light versus ambient-off conditions?
- What two environments and moving-path source will satisfy the first multi-environment runtime acceptance smoke?
- After the interactive Fab/Epic redownload, which authoritative artifact will be used for repair: `Content/CyberMarket/Textures/T_CokeBattery_N.uasset` or the provenance-matching `Source/CokeBattery/Textures/T_CokeBattery_N.png` (MD5 `a2f4c0da2b65e04f2dd26a2735c228f4`)?
- Once the replacement is available, can the targeted load/cook pass complete without `TryDecompressData` or `LockMipReadOnly` errors and produce a fresh archive for the approved viewport and planar gates?
- Can the separately provisioned UE5.5.4 source checkout be Setup-completed, patched, and compiled successfully with Engine/Renderer plus SPEAR while retaining binary-hash evidence?
- After source compilation, do packaged runtime probes confirm raw FP16 scene-color readback, exposure joins, orientation, shared-target staging, mapped height, and 10 Hz trajectory evidence on real RHI output?
- After source-editor attempt4 acceptance, can the isolated source checkout be compiled and then used for the separate packaged runtime, asymmetric-chart orientation/CFA, dataset, and repeated-capture soak gates?

- Should reachable/tracked Control Tower run artifacts and old helper-script history containing case-insensitive college/japanese-office references be kept as acceptable operational history, or should Git-master plan a second targeted purge?
- What exact post-purge recook and pak-verification evidence is required before Tower can tell the user a Linux package is clean to share?
- Should Experimenter directly revalidate `~/Dataspace/infinigen-worlds/infinigen-worlds -> /mnt/share/local/eph/infinigen-worlds` before Tower advises another developer to use the external world store?
- What scene semantic mapping/object-label source should back future repeat dataset `semantic_ids` output and nonzero object-diversity validation?
- What asset-retention policy should apply to generated Unreal scene assets, Tower runtime artifacts, imported sessions/transcripts, packet JSON, and run outputs?
- What future publish workflow should Git-master use after the force-updated public branch if the user asks for more pushes, tags, or cleanup rewrites?

## Resolved Preferences

- Project purpose and Tower routing preferences are recorded in `docs/tower_operating_preferences.md` and `.control-tower/docs/overview.md`.
- Git remote roles are recorded in `docs/tower_operating_preferences.md`: `origin` is the user's fork and `upstream` is `spear-sim/spear`.
- Current stale pre-purge Git divergence status is superseded: Scout confirmed local `main` and local `origin/main` at `a1606fa8`, with direct remote network recheck blocked by DNS/network resolution.

## Git integration review (2026-09-04)

- Which selective upstream patches, if any, should be ported after isolated review: showflag parity (`836f050a`), editor/RPC lifecycle hardening (`8d00a0bd`), RHI statistics (`f798c3fe`), collision/body setup (`26ab271d`), or targeted build fixes?
- What snapshot/partition policy should be used for the 854-entry dirty worktree before selective migration, especially 31 deleted LFS assets and 780 untracked entries?
- If the user later authorizes publication, should the fork remain based on local `origin/main` `a1606fa8`, or should a separately reviewed migration branch be pushed? No push is currently authorized.

## Imported-session clarifications (2026-08-09)

- The promoted UE5.5.4 install is restored and safe, but cannot validate Engine/Renderer source changes. Do not delete `InstalledBuild.txt` or convert it in place.
- The source patch is not a runtime result: exact dry-run success and non-Unreal tests do not establish compiled engine behavior or packaged CLID acceptance.
