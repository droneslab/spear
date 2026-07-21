#!/usr/bin/env bash
set -uo pipefail

RUN_DIR="/home/yashturkar/Workspace/spear/.control-tower/runs/experimenter-shopping-mall-repeat-beacon-postprocess-warmup-20260718T180126Z"
OUTPUT_DIR="/tmp/shopping_mall_replay_beacon_postprocess_warmup_check"
STALE_DIR="/tmp/shopping_mall_replay_beacon_postprocess_warmup_check.pre_20260718T180126Z"
CMD=(tools/spear-run repeat /tmp/shopping_mall_path.json --beacon --output-dir "$OUTPUT_DIR" -- --width 1345 --height 1000 --fps 30 --fov-degrees 63 --outer-cone-angle 30 --inner-cone-angle 24 --max-frames 300)

cd /home/yashturkar/Workspace/spear || exit 2

{
  echo "started_at_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "cwd=$(pwd)"
  echo "output_dir=$OUTPUT_DIR"
  echo "command=${CMD[*]}"
  if [[ -e "$OUTPUT_DIR" ]]; then
    rm -rf "$STALE_DIR"
    mv "$OUTPUT_DIR" "$STALE_DIR"
    echo "moved_existing_output_to=$STALE_DIR"
  fi
  "${CMD[@]}"
  status=$?
  echo "exit_status=$status"
  echo "$status" > "$RUN_DIR/exit_status.txt"
  echo "finished_at_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  exit "$status"
} 2>&1 | tee "$RUN_DIR/repeat_beacon.log"

status=${PIPESTATUS[0]}
echo "$status" > "$RUN_DIR/exit_status.txt"
exit "$status"
