#!/usr/bin/env bash
set -u

REPO_ROOT="/home/yashturkar/Workspace/spear"
RUN_DIR="${REPO_ROOT}/.control-tower/runs/repeat_dataset_structured_smoke_exact_after_fix_20260719T014722Z"
OUTPUT_DIR="${RUN_DIR}/outputs"
PATH_FILE="${REPO_ROOT}/.control-tower/runs/20260718T032608Z-teach-repeat-smoke/outputs/teleop_camera_path.json"
DATASET_CONFIG="${RUN_DIR}/dataset_config.json"
LOG_FILE="${RUN_DIR}/logs/runtime.log"
VERIFY_LOG_FILE="${RUN_DIR}/logs/verification.log"
EXIT_STATUS_FILE="${RUN_DIR}/exit_status.txt"
VERIFY_STATUS_FILE="${RUN_DIR}/verification_exit_status.txt"

cd "${REPO_ROOT}" || exit 1

{
  echo "started_at_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "repo_root=${REPO_ROOT}"
  echo "run_dir=${RUN_DIR}"
  echo "path_file=${PATH_FILE}"
  echo "dataset_config=${DATASET_CONFIG}"
  echo "output_dir=${OUTPUT_DIR}"
  echo "command=./tools/spear-run repeat ${PATH_FILE} --beacon --output-dir ${OUTPUT_DIR} -- --max-frames 3 --dataset-config ${DATASET_CONFIG} --rgb-capture-source viewport"
} | tee "${LOG_FILE}"

set +e
./tools/spear-run repeat "${PATH_FILE}" \
  --beacon \
  --output-dir "${OUTPUT_DIR}" \
  -- \
  --max-frames 3 \
  --dataset-config "${DATASET_CONFIG}" \
  --rgb-capture-source viewport 2>&1 | tee -a "${LOG_FILE}"
render_status=${PIPESTATUS[0]}
echo "${render_status}" > "${EXIT_STATUS_FILE}"
echo "render_exit_status=${render_status}" | tee -a "${LOG_FILE}"

if [[ "${render_status}" -eq 0 ]]; then
  python "${RUN_DIR}/verify_outputs.py" 2>&1 | tee "${VERIFY_LOG_FILE}"
  verify_status=${PIPESTATUS[0]}
else
  echo "Skipping verification because render failed with status ${render_status}." | tee "${VERIFY_LOG_FILE}"
  verify_status=99
fi
echo "${verify_status}" > "${VERIFY_STATUS_FILE}"
echo "verification_exit_status=${verify_status}" | tee -a "${LOG_FILE}"
echo "finished_at_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)" | tee -a "${LOG_FILE}"

if [[ "${render_status}" -ne 0 ]]; then
  exit "${render_status}"
fi
exit "${verify_status}"
