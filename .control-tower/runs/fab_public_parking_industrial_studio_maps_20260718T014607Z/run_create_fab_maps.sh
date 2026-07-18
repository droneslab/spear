#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="/home/yashturkar/Workspace/spear"
RUN_DIR="${REPO_DIR}/.control-tower/runs/fab_public_parking_industrial_studio_maps_20260718T014607Z"
LOG_DIR="${RUN_DIR}/logs"
UE_DIR="/home/yashturkar/Linux_Unreal_Engine_5.5.4"
REPORT="${RUN_DIR}/validation_report.json"
SCRIPT="${RUN_DIR}/scripts/create_fab_maps.py"
LOG="${LOG_DIR}/editor_create_validate.log"
STATUS="${RUN_DIR}/status.txt"
EXIT_STATUS="${RUN_DIR}/exit_status.txt"

mkdir -p "${LOG_DIR}"
rm -f "${REPORT}" "${EXIT_STATUS}"

{
  echo "started_at=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "repo_dir=${REPO_DIR}"
  echo "run_dir=${RUN_DIR}"
  echo "tmux_session=fab_maps_20260718T014607Z"
  echo "tmux_window=editor"
  echo "attach_command=tmux attach -t fab_maps_20260718T014607Z"
  echo "command=cd ${REPO_DIR} && source /home/yashturkar/miniconda3/etc/profile.d/conda.sh && conda activate spear-env && python tools/run_editor_script.py --unreal-engine-dir ${UE_DIR} --launch-mode full --render-offscreen --script ${SCRIPT} --report ${REPORT}"
} > "${STATUS}"

set +e
(
  cd "${REPO_DIR}"
  source /home/yashturkar/miniconda3/etc/profile.d/conda.sh
  conda activate spear-env
  python tools/run_editor_script.py \
    --unreal-engine-dir "${UE_DIR}" \
    --launch-mode full \
    --render-offscreen \
    --script "${SCRIPT}" \
    --report "${REPORT}"
) 2>&1 | tee "${LOG}"
cmd_status=${PIPESTATUS[0]}
set -e

if [[ "${cmd_status}" == "0" ]]; then
  set +e
  python - "${REPORT}" <<'PY'
import json
import sys

report_path = sys.argv[1]
with open(report_path, "r", encoding="utf-8") as report_file:
    report = json.load(report_file)
if not report.get("success"):
    raise SystemExit(17)
PY
  cmd_status=$?
  set -e
fi

{
  echo "exit_status=${cmd_status}"
  echo "finished_at=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
} | tee "${EXIT_STATUS}" >> "${STATUS}"

exit "${cmd_status}"
