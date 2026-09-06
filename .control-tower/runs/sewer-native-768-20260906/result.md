# 256-sample dark-state qualification — 2026-09-06

The 768-native-frame source-editor Vulkan diagnostic completed with exit 0.
All records independently verified unchanged rig/light/projection, unique
transactions, paired stereo engine frames and frozen world time. Every native
and warped pixel file was hash-checked. Three disjoint 256-frame means pass all
four unchanged numerical gates, including first-versus-last comparison.

Worst over both eyes and three block comparisons:

- Absolute MAE: 0.00000389925344 (limit 0.005).
- Relative MAE: 0.000497529992 (limit 0.003).
- p99 delta / p99 signal: 0.00147383935 (limit 0.002).
- Changed fraction above 1% p99 signal: 0.00153139468 (limit 0.005).

Full measurements: `block_analysis.json`; per-frame evidence:
`native_samples/manifest.json`; process log: `console.log`.

```bash
/home/yashturkar/miniconda3/envs/spear-env/bin/python examples/flashlight/render_sewer_static_stereo_raw.py \
  --stage preflight --output-dir .control-tower/runs/sewer-native-768-20260906 \
  --user-config examples/flashlight/user_config.yaml \
  --user-config editor/sewer_source_editor_config.yaml \
  --capture-binary /home/yashturkar/UnrealEngine-5.5.4-source/Engine/Binaries/Linux/UnrealEditor \
  --diagnostic-location corridor --diagnostic-native-frames 768 \
  --temporal-ao-quality --sewer-decal-fallback
```

This proves one dark-state sampling result, not a complete sweep or hardware
radiometric calibration. Production fog stayed on. No light energy/profile
change or threshold relaxation was used. The user owes wall data. NAS read-only.

First handler run (now failed before capture, not accepted):
`/mnt/share/local/eph/infinigen-worlds/_spear_capture_validation/sewer-interactive-256-20260906`.
Arguments replace the native count with `--diagnostic-interactive-sweep
--static-samples 256`, retaining the other flags above. Console is the sibling
`sewer-interactive-256-20260906.console.log`. It calls the controller handler,
not a physical gamepad, and checks 110 RAW images, reverse/dark recovery,
restoration of the 1700 cd live beacon, CVars and unpaused world.

Software: `079a1fca` scoped settings/qualification driver (474 tests pass),
`0e068b82` nonzero live-beacon restoration (12 focused quality tests pass).
Pending user questions: connect controller; compact versus full intermediate
retention; raw harness-history check-in policy. No push or NAS writes.

Correction: first handler run exited 1 on YACS type mismatch when remerging an
active normalized config. Fix `ea6564d8` passes that config directly to dependency
binding. Fresh retry is `sewer-interactive-256-02-20260906` under the same local
parent, with a matching sibling console log. It is live, not complete. 475 tests
pass; no failed capture was overwritten.

Next checkpoint: `-02` reached native capture and was deliberately interrupted
(exit 130), not rejected by a numerical gate. `ed73527a` adds the missing fallback
option to teleop and records it in the inner static manifest. Fresh `-03` is live
under the same parent, with sibling console log. 476 tests pass. Monitor `-03`,
not the two terminal attempts. The capture implementation is now held fixed.
