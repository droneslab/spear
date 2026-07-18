#!/usr/bin/env bash
set -uo pipefail

REPO="/home/yashturkar/Workspace/spear"
RUN_DIR="$REPO/.control-tower/runs/fab_public_parking_industrial_studio_cook_20260718T015741Z"
CONDA_SH="/home/yashturkar/miniconda3/etc/profile.d/conda.sh"
SESSION="fab_fab_smoke_015741"
WINDOW="live_smoke"
STATUS_FILE="$RUN_DIR/status/launcher_style_smoke.status"

cd "$REPO" || exit 2
mkdir -p "$RUN_DIR/logs" "$RUN_DIR/manifests" "$RUN_DIR/status"

run_one() {
  local alias="$1"
  local map_path="$2"
  local log="$RUN_DIR/logs/launcher_style_smoke_${alias}.log"
  local status="$RUN_DIR/status/launcher_style_smoke_${alias}.status"

  {
    echo "alias=$alias"
    echo "map_path=$map_path"
    echo "started_at=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
    echo "command=source $CONDA_SH && conda activate spear-env && timeout --kill-after=20s 120s python examples/flashlight/run.py --map-path $map_path --movement-speed 600 --enable-auto-exposure --disable-flashlight --startup-warmup-seconds 1"
    echo
  } | tee "$log"

  source "$CONDA_SH"
  conda activate spear-env
  timeout --kill-after=20s 120s python examples/flashlight/run.py \
    --map-path "$map_path" \
    --movement-speed 600 \
    --enable-auto-exposure \
    --disable-flashlight \
    --startup-warmup-seconds 1 \
    2>&1 | tee -a "$log"
  local rc=${PIPESTATUS[0]}

  local ready="no"
  local fatal="no"
  if grep -q "Camera flashlight disabled" "$log"; then
    ready="yes"
  fi
  if grep -Eiq "Fatal error|SIGABRT|Assertion|Traceback|ERROR: Couldn't connect|Couldn't get value for key" "$log"; then
    fatal="yes"
  fi

  local result="failed"
  local normalized_rc="$rc"
  if [[ "$ready" == "yes" && "$fatal" == "no" ]]; then
    result="ready_then_timeout"
    normalized_rc=0
  fi

  {
    echo "alias=$alias"
    echo "raw_exit_status=$rc"
    echo "normalized_exit_status=$normalized_rc"
    echo "ready_marker=$ready"
    echo "fatal_marker=$fatal"
    echo "result=$result"
    echo "finished_at=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
    echo "log=$log"
  } | tee "$status"
  return "$normalized_rc"
}

{
  echo "run_id=fab_public_parking_industrial_studio_cook_20260718T015741Z"
  echo "status=running"
  echo "tmux_session=$SESSION"
  echo "tmux_window=$WINDOW"
  echo "attach_command=tmux attach -t $SESSION"
  echo "started_at=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
} | tee "$STATUS_FILE"

run_one "public_parking" "/Game/Fab/Public_Parking_3D_Model/Maps/Public_Parking_3D_Model"
public_rc=$?

run_one "industrial_studio" "/Game/Fab/Modern_Industrial_Studio_Interior_3D_Model/Maps/Modern_Industrial_Studio_Interior_3D_Model"
industrial_rc=$?

final_status="success"
exit_code=0
if [[ "$public_rc" -ne 0 || "$industrial_rc" -ne 0 ]]; then
  final_status="failed"
  exit_code=1
fi

{
  echo "run_id=fab_public_parking_industrial_studio_cook_20260718T015741Z"
  echo "status=$final_status"
  echo "public_parking_exit_status=$public_rc"
  echo "industrial_studio_exit_status=$industrial_rc"
  echo "tmux_session=$SESSION"
  echo "tmux_window=$WINDOW"
  echo "attach_command=tmux attach -t $SESSION"
  echo "finished_at=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "public_log=$RUN_DIR/logs/launcher_style_smoke_public_parking.log"
  echo "industrial_log=$RUN_DIR/logs/launcher_style_smoke_industrial_studio.log"
} | tee "$STATUS_FILE"

exit "$exit_code"
