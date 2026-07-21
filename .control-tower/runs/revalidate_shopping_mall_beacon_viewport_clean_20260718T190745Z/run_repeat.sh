#!/usr/bin/env bash
set -o pipefail

RUN_DIR="/home/yashturkar/Workspace/spear/.control-tower/runs/revalidate_shopping_mall_beacon_viewport_clean_20260718T190745Z"
LOG_DIR="${RUN_DIR}/logs"
OUTPUT_DIR="/tmp/shopping_mall_replay_beacon_x2_viewport_clean"
STATUS_FILE="${RUN_DIR}/status.env"
COMMAND_FILE="${RUN_DIR}/command.txt"
LOG_FILE="${LOG_DIR}/repeat.log"

mkdir -p "${LOG_DIR}"
rm -f "${STATUS_FILE}"

{
  printf 'run_id=revalidate_shopping_mall_beacon_viewport_clean_20260718T190745Z\n'
  printf 'started_at_utc=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  printf 'output_dir=%s\n' "${OUTPUT_DIR}"
  printf 'command=tools/spear-run repeat /tmp/shopping_mall_path.json --beacon --output-dir /tmp/shopping_mall_replay_beacon_x2_viewport_clean -- --width 1345 --height 1000 --fps 10 --fov-degrees 63 --outer-cone-angle 30 --inner-cone-angle 24\n'
} > "${COMMAND_FILE}"

if [ -d "${OUTPUT_DIR}" ]; then
  rm -rf "${OUTPUT_DIR}"
fi

cd /home/yashturkar/Workspace/spear || exit 97

{
  printf 'started_at_utc=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  printf 'output_dir=%s\n' "${OUTPUT_DIR}"
  printf 'command: tools/spear-run repeat /tmp/shopping_mall_path.json --beacon --output-dir /tmp/shopping_mall_replay_beacon_x2_viewport_clean -- --width 1345 --height 1000 --fps 10 --fov-degrees 63 --outer-cone-angle 30 --inner-cone-angle 24\n'
  tools/spear-run repeat /tmp/shopping_mall_path.json --beacon --output-dir /tmp/shopping_mall_replay_beacon_x2_viewport_clean -- --width 1345 --height 1000 --fps 10 --fov-degrees 63 --outer-cone-angle 30 --inner-cone-angle 24
  status=$?
  printf 'exit_status=%s\n' "${status}" | tee "${STATUS_FILE}"
  printf 'finished_at_utc=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" | tee -a "${STATUS_FILE}"
  exit "${status}"
} 2>&1 | tee "${LOG_FILE}"
