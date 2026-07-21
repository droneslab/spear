#!/usr/bin/env bash
set -uo pipefail

RUN_DIR="/home/yashturkar/Workspace/spear/.control-tower/runs/experimenter-shopping-mall-repeat-beacon-live-fidelity-20260718T174837Z"
OUT_DIR="/tmp/shopping_mall_replay_beacon_postprocess_warmup_check"
BACKUP_ROOT="$RUN_DIR/preexisting-output"
LOG="$RUN_DIR/replay.log"
STATUS_FILE="$RUN_DIR/exit_status.txt"

{
  echo "started_at_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "cwd=$(pwd)"
  echo "run_dir=$RUN_DIR"
  echo "output_dir=$OUT_DIR"
  echo "command=tools/spear-run repeat /tmp/shopping_mall_path.json --beacon --output-dir /tmp/shopping_mall_replay_beacon_postprocess_warmup_check -- --width 1345 --height 1000 --fps 30 --fov-degrees 63 --outer-cone-angle 30 --inner-cone-angle 24 --max-frames 300"
  if [ -e "$OUT_DIR" ]; then
    mkdir -p "$BACKUP_ROOT"
    BACKUP_PATH="$BACKUP_ROOT/shopping_mall_replay_beacon_postprocess_warmup_check_$(date -u +%Y%m%dT%H%M%SZ)"
    echo "preexisting_output_action=move"
    echo "preexisting_output_backup=$BACKUP_PATH"
    mv "$OUT_DIR" "$BACKUP_PATH"
  else
    echo "preexisting_output_action=none"
  fi
  echo "run_command_start_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  tools/spear-run repeat /tmp/shopping_mall_path.json --beacon --output-dir /tmp/shopping_mall_replay_beacon_postprocess_warmup_check -- --width 1345 --height 1000 --fps 30 --fov-degrees 63 --outer-cone-angle 30 --inner-cone-angle 24 --max-frames 300
  status=$?
  echo "run_command_end_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "exit_status=$status"
  printf "%s\n" "$status" > "$STATUS_FILE"
  exit "$status"
} 2>&1 | tee "$LOG"
