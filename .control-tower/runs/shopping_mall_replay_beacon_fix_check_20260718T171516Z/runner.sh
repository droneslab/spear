#!/usr/bin/env bash
set -o pipefail

RUN_DIR="/home/yashturkar/Workspace/spear/.control-tower/runs/shopping_mall_replay_beacon_fix_check_20260718T171516Z"
LOG_DIR="${RUN_DIR}/logs"
LOG_FILE="${LOG_DIR}/runtime.log"
EXIT_FILE="${RUN_DIR}/exit_status.txt"
OUTPUT_DIR="/tmp/shopping_mall_replay_beacon_fix_check"

mkdir -p "${LOG_DIR}"
rm -f "${EXIT_FILE}"

{
  echo "started_at_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "cwd=/home/yashturkar/Workspace/spear"
  echo "alias_command=spear repeat /tmp/shopping_mall_path.json --beacon --output-dir /tmp/shopping_mall_replay_beacon_fix_check -- --width 1345 --height 1000 --fps 30 --fov-degrees 63 --outer-cone-angle 30 --inner-cone-angle 24 --max-frames 300"
  echo "resolved_command=/home/yashturkar/Workspace/spear/tools/spear-run repeat /tmp/shopping_mall_path.json --beacon --output-dir /tmp/shopping_mall_replay_beacon_fix_check -- --width 1345 --height 1000 --fps 30 --fov-degrees 63 --outer-cone-angle 30 --inner-cone-angle 24 --max-frames 300"
  echo "output_dir=${OUTPUT_DIR}"
} | tee -a "${LOG_FILE}"

cd /home/yashturkar/Workspace/spear
/home/yashturkar/Workspace/spear/tools/spear-run repeat \
  /tmp/shopping_mall_path.json \
  --beacon \
  --output-dir /tmp/shopping_mall_replay_beacon_fix_check \
  -- \
  --width 1345 \
  --height 1000 \
  --fps 30 \
  --fov-degrees 63 \
  --outer-cone-angle 30 \
  --inner-cone-angle 24 \
  --max-frames 300 2>&1 | tee -a "${LOG_FILE}"
status=${PIPESTATUS[0]}
{
  echo "finished_at_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "exit_status=${status}"
} | tee "${EXIT_FILE}" | tee -a "${LOG_FILE}"
exit "${status}"
