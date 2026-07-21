#!/usr/bin/env bash
set -u

REPO_ROOT="/home/yashturkar/Workspace/spear"
RUN_DIR="${REPO_ROOT}/.control-tower/runs/20260718T032608Z-teach-repeat-smoke"
LOG_DIR="${RUN_DIR}/logs"
OUTPUT_DIR="${RUN_DIR}/outputs"
PATH_FILE="${OUTPUT_DIR}/teleop_camera_path.json"
POSE_FILE="${OUTPUT_DIR}/camera_poses.jsonl"
SUMMARY_FILE="${RUN_DIR}/summary.json"
STATUS_FILE="${RUN_DIR}/status.env"

mkdir -p "${LOG_DIR}" "${OUTPUT_DIR}/default" "${OUTPUT_DIR}/beacon"
cd "${REPO_ROOT}" || exit 1

write_status() {
  {
    printf 'status=%q\n' "$1"
    printf 'step=%q\n' "$2"
    printf 'updated_at=%q\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  } > "${STATUS_FILE}"
}

run_step() {
  local step_name="$1"
  local log_file="$2"
  shift 2
  write_status "running" "${step_name}"
  printf '\n[%s] STEP %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "${step_name}" | tee -a "${log_file}"
  printf '[command] %q' "$@" | tee -a "${log_file}"
  printf '\n' | tee -a "${log_file}"
  "$@" > >(tee -a "${log_file}") 2> >(tee -a "${log_file}" >&2)
  local rc=$?
  printf '[%s] STEP %s exit=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "${step_name}" "${rc}" | tee -a "${log_file}"
  return "${rc}"
}

run_record_for_seconds() {
  local step_name="$1"
  local log_file="$2"
  local seconds="$3"
  shift 3
  write_status "running" "${step_name}"
  printf '\n[%s] STEP %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "${step_name}" | tee -a "${log_file}"
  printf '[command] %q' "$@" | tee -a "${log_file}"
  printf '\n[control] Recording for %s seconds, then sending Ctrl+C to tmux target teach_repeat_smoke_032608:smoke.\n' "${seconds}" | tee -a "${log_file}"
  (
    sleep "${seconds}"
    printf '[control] Sending tmux C-c at %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" >> "${log_file}"
    tmux send-keys -t teach_repeat_smoke_032608:smoke C-c
  ) &
  local timer_pid=$!
  "$@" > >(tee -a "${log_file}") 2> >(tee -a "${log_file}" >&2)
  local rc=$?
  kill "${timer_pid}" 2>/dev/null || true
  wait "${timer_pid}" 2>/dev/null || true
  printf '[%s] STEP %s exit=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "${step_name}" "${rc}" | tee -a "${log_file}"
  return "${rc}"
}

write_status "starting" "preflight"

{
  echo "run_dir=${RUN_DIR}"
  echo "tmux_session=teach_repeat_smoke_032608"
  echo "tmux_window=smoke"
  echo "display=${DISPLAY-}"
  echo "xauthority=${XAUTHORITY-}"
  echo "started_at=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  ./tools/spear-run env show shopping_mall_scene --json
  ./tools/spear-run record shopping_mall_scene --default --path-file "${PATH_FILE}" --no-manual-poses --sample-period-seconds 0.1 --dry-run -- --resx 320 --resy 180 --idle-period-seconds 0.05
  ./tools/spear-run repeat "${PATH_FILE}" --default --output-dir "${OUTPUT_DIR}/default" --dry-run -- --width 320 --height 180 --max-frames 6 --settle-frames 0
  ./tools/spear-run repeat "${PATH_FILE}" --beacon --output-dir "${OUTPUT_DIR}/beacon" --dry-run -- --width 320 --height 180 --max-frames 6 --settle-frames 0 --disable-hardware-ray-tracing
} | tee "${LOG_DIR}/preflight.log"

run_record_for_seconds "record_shopping_mall_default" "${LOG_DIR}/record.log" 45 \
  ./tools/spear-run record shopping_mall_scene --default \
  --path-file "${PATH_FILE}" \
  --pose-file "${POSE_FILE}" \
  --no-manual-poses \
  --sample-period-seconds 0.1 \
  -- \
  --resx 320 --resy 180 --idle-period-seconds 0.05
record_rc=$?
if [[ "${record_rc}" -ne 0 && "${record_rc}" -ne 124 ]]; then
  write_status "failed" "record_shopping_mall_default"
  exit "${record_rc}"
fi

if [[ ! -s "${PATH_FILE}" ]]; then
  write_status "failed" "record_output_missing"
  exit 90
fi

python - "${PATH_FILE}" <<'PY' | tee "${LOG_DIR}/path_summary.log"
import json
import sys
path = sys.argv[1]
with open(path, "r", encoding="utf-8") as f:
    data = json.load(f)
summary = data.get("summary", {})
print(json.dumps({
    "path_file": path,
    "sample_count": summary.get("sample_count", len(data.get("samples", []))),
    "duration_seconds": summary.get("duration_seconds"),
    "map": data.get("map"),
    "map_path": data.get("map_path"),
}, indent=2, sort_keys=True))
if len(data.get("samples", [])) < 2:
    raise SystemExit(91)
PY
path_summary_rc=$?
if [[ "${path_summary_rc}" -ne 0 ]]; then
  write_status "failed" "path_summary"
  exit "${path_summary_rc}"
fi

run_step "repeat_default" "${LOG_DIR}/repeat_default.log" \
  ./tools/spear-run repeat "${PATH_FILE}" --default \
  --output-dir "${OUTPUT_DIR}/default" \
  -- \
  --width 320 --height 180 --max-frames 6 --settle-frames 0
default_rc=$?
if [[ "${default_rc}" -ne 0 ]]; then
  write_status "failed" "repeat_default"
  exit "${default_rc}"
fi

run_step "repeat_beacon" "${LOG_DIR}/repeat_beacon.log" \
  ./tools/spear-run repeat "${PATH_FILE}" --beacon \
  --output-dir "${OUTPUT_DIR}/beacon" \
  -- \
  --width 320 --height 180 --max-frames 6 --settle-frames 0 --disable-hardware-ray-tracing
beacon_rc=$?
if [[ "${beacon_rc}" -ne 0 ]]; then
  write_status "failed" "repeat_beacon"
  exit "${beacon_rc}"
fi

python - "${RUN_DIR}" <<'PY'
import json
import os
import sys

run_dir = sys.argv[1]
output_dir = os.path.join(run_dir, "outputs")
result = {
    "run_dir": run_dir,
    "path_file": os.path.join(output_dir, "teleop_camera_path.json"),
    "replays": {},
}
for name in ("default", "beacon"):
    replay_dir = os.path.join(output_dir, name)
    frames_dir = os.path.join(replay_dir, "frames", "rgb")
    frames = sorted(
        os.path.join(frames_dir, item)
        for item in os.listdir(frames_dir)
        if item.endswith(".png")
    ) if os.path.isdir(frames_dir) else []
    video_file = os.path.join(replay_dir, "rgb.mp4")
    metadata_file = os.path.join(replay_dir, "metadata.json")
    result["replays"][name] = {
        "frames_dir": frames_dir,
        "png_count": len(frames),
        "rgb_mp4": video_file,
        "rgb_mp4_exists": os.path.exists(video_file),
        "rgb_mp4_size_bytes": os.path.getsize(video_file) if os.path.exists(video_file) else 0,
        "metadata_file": metadata_file,
        "metadata_exists": os.path.exists(metadata_file),
    }
with open(os.path.join(run_dir, "summary.json"), "w", encoding="utf-8") as f:
    json.dump(result, f, indent=2, sort_keys=True)
    f.write("\n")
print(json.dumps(result, indent=2, sort_keys=True))
if any(replay["png_count"] < 1 or not replay["rgb_mp4_exists"] or replay["rgb_mp4_size_bytes"] <= 0 for replay in result["replays"].values()):
    raise SystemExit(92)
PY
verify_rc=$?
if [[ "${verify_rc}" -ne 0 ]]; then
  write_status "failed" "verify_outputs"
  exit "${verify_rc}"
fi

write_status "success" "complete"
