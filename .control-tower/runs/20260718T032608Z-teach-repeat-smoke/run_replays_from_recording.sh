#!/usr/bin/env bash
set -u

REPO_ROOT="/home/yashturkar/Workspace/spear"
RUN_DIR="${REPO_ROOT}/.control-tower/runs/20260718T032608Z-teach-repeat-smoke"
LOG_DIR="${RUN_DIR}/logs"
OUTPUT_DIR="${RUN_DIR}/outputs"
PATH_FILE="${OUTPUT_DIR}/teleop_camera_path.json"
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

write_status "running" "path_summary"
python - "${PATH_FILE}" <<'PY' | tee "${LOG_DIR}/path_summary.log"
import json
import os
import sys
path = sys.argv[1]
with open(path, "r", encoding="utf-8") as f:
    data = json.load(f)
summary = data.get("summary", {})
print(json.dumps({
    "path_file": path,
    "size_bytes": os.path.getsize(path),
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

python - "${RUN_DIR}" <<'PY' | tee "${LOG_DIR}/verify_outputs.log"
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
