#!/usr/bin/env bash
set -uo pipefail

RUN_DIR="/home/yashturkar/Workspace/spear/.control-tower/runs/repeat_dataset_structured_smoke_20260719T013916Z"
LOG="$RUN_DIR/logs/repeat.log"
STATUS="$RUN_DIR/exit_status.txt"
OUTPUT_DIR="$RUN_DIR/outputs"
PATH_FILE="/home/yashturkar/Workspace/spear/.control-tower/runs/20260718T032608Z-teach-repeat-smoke/outputs/teleop_camera_path.json"
DATASET_CONFIG="$RUN_DIR/dataset_config.json"

cd /home/yashturkar/Workspace/spear || exit 127

{
  echo "started_at=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "cwd=$(pwd)"
  echo "tmux_session=repeat_dataset_structured_smoke_013916"
  echo "tmux_window=runner"
  echo "command=tools/spear-run repeat $PATH_FILE --beacon --output-dir $OUTPUT_DIR -- --dataset-config $DATASET_CONFIG --max-frames 3 --rgb-capture-source viewport"
  echo
} | tee "$LOG"

if [ -e "$OUTPUT_DIR" ]; then
  echo "ERROR: output directory already exists: $OUTPUT_DIR" | tee -a "$LOG"
  echo "exit_status=98" > "$STATUS"
  echo "finished_at=$(date -u +%Y-%m-%dT%H:%M:%SZ)" >> "$STATUS"
  exit 98
fi

tools/spear-run repeat "$PATH_FILE" --beacon --output-dir "$OUTPUT_DIR" -- \
  --dataset-config "$DATASET_CONFIG" \
  --max-frames 3 \
  --rgb-capture-source viewport 2>&1 | tee -a "$LOG"
cmd_status=${PIPESTATUS[0]}

{
  echo "exit_status=$cmd_status"
  echo "finished_at=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
} > "$STATUS"

exit "$cmd_status"
