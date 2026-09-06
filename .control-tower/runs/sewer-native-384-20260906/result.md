# Native sampling checkpoint — 2026-09-06

Source-editor Vulkan diagnostic, corridor at 0% beacon, temporal-AO quality,
production fog retained. 384 native stereo captures completed; process exit 0.
No dataset acceptance or fresh controller exercise is claimed.

```bash
/home/yashturkar/miniconda3/envs/spear-env/bin/python examples/flashlight/render_sewer_static_stereo_raw.py \
  --stage preflight --output-dir .control-tower/runs/sewer-native-384-20260906 \
  --user-config examples/flashlight/user_config.yaml \
  --user-config editor/sewer_source_editor_config.yaml \
  --capture-binary /home/yashturkar/UnrealEngine-5.5.4-source/Engine/Binaries/Linux/UnrealEditor \
  --diagnostic-location corridor --diagnostic-native-frames 384 \
  --temporal-ao-quality --sewer-decal-fallback
```

Independent analysis verified all 384 runtime states: unchanged rig/light/
projection, unique transactions, paired stereo engine frames, frozen world time.
All native and warped array hashes were verified. Three non-overlapping
128-sample means were compared pairwise, including first versus last.
`block_analysis.json` stores the full measurements. Worst over eyes/comparisons:

- Relative mean absolute change: 0.00089692312 (passes 0.003).
- Absolute mean change: 0.000007062498 (passes 0.005).
- p99 delta / p99 signal: 0.00284697509 (**fails** 0.002).
- Fraction changing above 1% p99 signal: 0.00324450231 (passes 0.005).

This improves over the earlier 32-sample test but does not meet every gate.
No threshold was relaxed. Native inputs remain untouched; diagnostic averages
are not hardware exposures. Saved evidence uses approximately 27 GB locally.
No NAS writes. No Unreal process remains from this run.

Software checkpoint `0895546f`: opt-in integrated static capture with native
constituent retention, independent mean/RAW recomputation and non-overlap checks.
468 regression tests passed; subsequent focused 28 stereo and 11 quality tests
passed. The integrated interactive workflow itself remains runtime-unqualified.
Controlled white-wall beacon calibration and a fresh physical-controller test
remain outstanding, independently of the numerical renderer issue.
