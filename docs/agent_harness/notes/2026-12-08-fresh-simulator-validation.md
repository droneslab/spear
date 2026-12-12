<!--
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
-->

# Fresh simulator validation after GPU release

**Later status:** the user approved deleting the captured outputs after review.
See the [cleanup receipt](2026-12-08-capture-cleanup-proposal.md). The technical
results below remain historical evidence; their payload paths and data-viewer
URLs no longer represent available captures.

Date: **2026-12-08**. User reported the GPU free and authorized continuing the
already agreed bounded validation. Training PID 3456548 is gone. PID 262989 is
the preserved idle continuous-blur viewer on port 8508, not training; its
explicit exception is bound to command SHA256 and process start ticks.
Other processes retain the normal GPU guard. No unrelated service was stopped.

## Native runtime repair

Initial run:
`/mnt/share/local/eph/clid-sim-dataset/acceptance/20261208182407Z`.
Sewer's pixels/exports/audits passed, but native shutdown crashed. The deployed
September 4 SpServices library lacked September 7's already-committed WorkQueue
lifetime fix. Disassembly confirmed the old unique-pointer restart without a
retirement guard; the crash address matched it. Current source and its native
regression were already correct, so no C++ source patch was added.

Rebuilt `SpearSimEditor Linux Development -Module=SpServices
-MaxParallelActions=12 -WaitMutex -NoHotReload` with the local source UE 5.5.4
Build.sh between renderer stages. Two actions completed successfully in 191 s.
Backups and before/after fingerprints are in the initial run's `native-build/`.

- Old SpServices SHA256: `f2f243e5c5f003d2cf0669b0b92fa0113ec4d6a3ad60bfb25f5d9df0f7a00770`.
- New SHA256: `4359bfacc9ba37691b7c9e25ebb49e39a60df671d503c05d94c8feb6991957e5`.
- New ELF Build ID: `da1fbaa09f384a07`.
- WorkQueue source SHA256: `7eb95fef14d814ac8e60ebe0dbb90829b42e2726f80c78e0b8abd93d0ef255fc`.

## Source fixes driven by live checks

- Expected route rejection now completes its frame transaction before raising;
  actual EngineService-state regression and all 46 capture tests pass. Home's
  real zero-pose rejection subsequently shut down cleanly without poisoning.
- Acceptance rejects native crash markers even when the Python parent exits 0.
- Ten sequence frames must actually move. Copied excerpts skip idle prefixes,
  preserve original source hash/time interval, and are anchored after the accepted
  static pose. Original taught routes remain unchanged.
- Automatic navigation uses SDK typed pointers, including hex-encoded null
  FilterClass, rather than integer 0. The initial live probe caught an interactive
  C++ pointer assertion; only its owned client/engine were stopped. The fix and
  paired-query cleanup pass 11 tests, including the actual SDK serializer.
  The fresh retry then generated a real safe route and captured from it.

## Current fresh results

Rebuilt run:
`/mnt/share/local/eph/clid-sim-dataset/acceptance/20261208184225Z-rebuilt`.

Sewer, Museum, and Shopping Mall pass full static capture (110 arrays each),
unchanged-payload resume, strict CLID export, ten moving frames, sequence resume,
native/consumer audits, and clean native shutdown. Representative stereo images
and first/last sequence previews show coherent interiors and parallax, without
blank eyes or outside-world voids. This is technical smoke/visual inspection,
not hardware radiometry or dataset-wide diversity acceptance.

- Sewer observed movement: 0.548695 m and 85.0560 degrees.
- Museum: 1.078203 m; its old first ten source frames were idle, so the new
  excerpt uses original source time 10.7385–11.6385 s with recorded provenance.
- Mall: 1.135469 m and 7.56515 degrees, full pass.

Home's first route proposal pass failed: 13 floor misses and 3 height violations.
Queries were healthy. Original route samples contain intermediate valid-height
poses omitted by 2 m proposals. A fresh nested `home-dense-validation/` run uses
0.25 m proposals and the same height/clearance gates. Full static capture,
resume/export, moving sequence, no-op resume and both audits now pass. Its
observed movement is 0.244677 m and 42.9660 degrees.

Market remains blocked: 72 candidates yielded 32 height violations, 39 floor
misses, and one initial rig penetration. Its `T_CokeBattery_N` source texture
also fails decompression (zero source payload vs 67,108,864 expected bytes).
Current 19,849,270-byte asset SHA256 is
`342a1421680dbad23e2b660bb10f3142e974e68ecb07bb3555499cb3298f8645`.
No intact local asset or authoritative PNG was found in targeted source/download
locations. A clean owned asset or original PNG (historical MD5
`a2f4c0da2b65e04f2dd26a2735c228f4`) is needed; a text question for its path is
pending. No substitute texture or weakened safety gate was used.

## Live artifacts and next checks

Viewer: **http://100.90.92.76:60517/fresh-runtime/viewer/**.
HTTP server tmux: `spear-clid-acceptance-http` (preserved).
Viewer builder: rebuilt run's `build_viewer.py`, CPU-only, cached fixed-white-
level 65535/gamma 1/2.2 display variants. RAW remains unchanged. A CPU-only browser
check verified controls, previews, raw/audit links, and stale-image clearing.

Final extra checks passed in `extra-checks-retry/receipt.json`. Apartment's real
navigation generated a 3 m route at 0.5 m/s and 1 m height in 10 attempts,
rejecting five clearance failures and one disconnected path. It produced a
110-array static sweep, passed no-op resume and strict CLID export, then captured
the first ten moving frames of the generated route (0.449991 m observed).

The client was deliberately interrupted after three committed frames (exit -2).
Resume completed ten frames across two capture sessions without changing any of
the 18 saved prefix payloads or their checkpoints. Independent CLID synthetic
audit passed. Cancellation emitted expected frame-state diagnostics and bounded
owned-process cleanup; it did not crash the rebuilt native library or retry.
No owned Unreal/GPU job remains; PID 262989's pre-existing idle service remains.

Five qualified cases total **550 static arrays / 275 static pairs and 50 sequence
frames**. Final targeted regressions: **68 passed, zero failures/errors/skips**
in `tests-runtime-fixes.log`. All 18 registry entries are available, but the
remaining maps are not thereby runtime-qualified.

The viewer now has 275 variants and five videos; its CPU-only browser checks
passed selectors, raw/audit links, receipt selection, and stale-image clearing.
Home and Apartment bright closeups clip significantly at 50%/4 ms (about 45% and
28% of RAW samples respectively); at 1 ms this falls to about 1.4% and 0.002%.
These limitations are measured and displayed without modifying RAW. Technical
acceptance is separate from per-exposure training quality and hardware radiometry.

The public acceptance CLI now exposes the successful Home proposal density as
`--proposal-distance-m 0.25`; final 12 acceptance tests pass, including invalid
values failing before output creation and unchanged physical gate selection.

Everything remains uncommitted. The original 719-scene manifest, first-set YAML,
500 scene assets, and taught routes remain untouched. Next: obtain Market's
clean asset source and safe route, review exposure/scene quality before any bulk
campaign, and remind the user to make clean separate commits when ready.
