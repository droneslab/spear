# Component display, 2026-12-13

Sewer 0033 complete. Checked 1,200 archives under
/mnt/share/local/eph/clid-sim-dataset/sequences/batch-190260230041/001-route-47c7fc8b4d68.
Each A, F, C1, C2 is float32 RGGB with shape (4,600,960).
For both eyes at indices 0, 300 and 599, A and F matched packed zero and
full minus zero anchors exactly. Old component displays averaged CFA planes
and applied a signed log palette. New display reads original precision and
uses the shared Bayer renderer for A, F and A + F. Negative F clips only
for display. Native A and A + F compared with direct displays at 4000 µs
differed by at most 2/255 with over 99.7% exact channel samples.
C1/C2 are signed, fixed-scale diagnostics with selectable amplification.

Browser checks on port 8782 included component selection, G2 and signed
views, and 3840 px stereo PNG export. Ten focused tests passed. Only the
web service reloaded. Existing uncommitted Studio and collector work preserved.

Original sewer import hidden in Sequence Explorer at user request. Its files
and route deduplication remain intact. Verified only the audited 600-frame
collect-e0dbd27f0856 remains in the live catalogue.
