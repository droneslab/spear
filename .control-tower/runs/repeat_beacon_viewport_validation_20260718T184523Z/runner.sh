#!/usr/bin/env bash
set -uo pipefail

RUN_DIR="/home/yashturkar/Workspace/spear/.control-tower/runs/repeat_beacon_viewport_validation_20260718T184523Z"
LOG="$RUN_DIR/logs/repeat.log"
STATUS="$RUN_DIR/exit_status.txt"
OUTPUT_DIR="/tmp/shopping_mall_replay_beacon_x2_viewport"

cd /home/yashturkar/Workspace/spear || exit 127

{
  echo "started_at=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "cwd=$(pwd)"
  echo "tmux_session=repeat_beacon_viewport_184523"
  echo "tmux_window=runner"
  echo "command=tools/spear-run repeat /tmp/shopping_mall_path.json --beacon --output-dir /tmp/shopping_mall_replay_beacon_x2_viewport -- --width 1345 --height 1000 --fps 10 --fov-degrees 63 --outer-cone-angle 30 --inner-cone-angle 24"
  echo
} | tee "$LOG"

if [ -e "$OUTPUT_DIR" ]; then
  echo "ERROR: output directory already exists: $OUTPUT_DIR" | tee -a "$LOG"
  echo "exit_status=98" > "$STATUS"
  echo "finished_at=$(date -u +%Y-%m-%dT%H:%M:%SZ)" >> "$STATUS"
  exit 98
fi

tools/spear-run repeat /tmp/shopping_mall_path.json --beacon --output-dir /tmp/shopping_mall_replay_beacon_x2_viewport -- --width 1345 --height 1000 --fps 10 --fov-degrees 63 --outer-cone-angle 30 --inner-cone-angle 24 2>&1 | tee -a "$LOG"
cmd_status=${PIPESTATUS[0]}

{
  echo "exit_status=$cmd_status"
  echo "finished_at=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
} > "$STATUS"

exit "$cmd_status"
