#!/usr/bin/env bash
set -uo pipefail

REPO="/home/yashturkar/Workspace/spear"
RUN_DIR="$REPO/.control-tower/runs/fab_public_parking_industrial_studio_cook_20260718T015741Z"
UE_DIR="/home/yashturkar/Linux_Unreal_Engine_5.5.4"
CONDA_SH="/home/yashturkar/miniconda3/etc/profile.d/conda.sh"
SESSION="fab_fab_cook_015741"
WINDOW="cook_verify"

COOK_LOG="$RUN_DIR/logs/cook_uat.log"
PREFLIGHT_LOG="$RUN_DIR/logs/preflight.log"
VERIFY_LOG="$RUN_DIR/logs/verify_paks.log"
STATUS_FILE="$RUN_DIR/status/run.status"
EXIT_FILE="$RUN_DIR/status/exit_status.txt"
FAILURE_EXCERPT="$RUN_DIR/logs/failure_excerpt.log"

MAPS=(
  "/Game/SPEAR/Scenes/apartment_0000/Maps/apartment_0000"
  "/Game/SPEAR/Scenes/infinigen_indoors_0000/Maps/infinigen_indoors_0000"
  "/Game/SPEAR/Scenes/cafeteria_500sqft_v2/Maps/cafeteria_500sqft_v2"
  "/Game/SPEAR/Scenes/cafeteria_500sqft_v2/Maps/cafeteria_500sqft_v2_flashlight_validation_dark"
  "/Game/SPEAR/Scenes/infinigen_1dcacf23/Maps/infinigen_1dcacf23"
  "/Game/SPEAR/Scenes/infinigen_189cc130/Maps/infinigen_189cc130"
  "/Game/Shopping_Mall_Scene/Maps/SHOPPING_MALL"
  "/Game/Fab/Public_Parking_3D_Model/Maps/Public_Parking_3D_Model"
  "/Game/Fab/Modern_Industrial_Studio_Interior_3D_Model/Maps/Modern_Industrial_Studio_Interior_3D_Model"
  "/Game/SPEAR/Scenes/infinigen_189cc130/Maps/infinigen_189cc130_realistic"
)

cd "$REPO" || exit 2
mkdir -p "$RUN_DIR/logs" "$RUN_DIR/manifests" "$RUN_DIR/status"
chmod +x "$RUN_DIR/verify_paks.py" "$RUN_DIR/smoke_launch.py"

write_status() {
  local status="$1"
  {
    echo "run_id=fab_public_parking_industrial_studio_cook_20260718T015741Z"
    echo "status=$status"
    echo "updated_at=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
    echo "tmux_session=$SESSION"
    echo "tmux_window=$WINDOW"
    echo "attach_command=tmux attach -t $SESSION"
    echo "preflight_log=$PREFLIGHT_LOG"
    echo "cook_log=$COOK_LOG"
    echo "verify_log=$VERIFY_LOG"
    echo "verification_summary=$RUN_DIR/verification_summary.txt"
    echo "verification_summary_json=$RUN_DIR/verification_summary.json"
    echo "coverage_table=$RUN_DIR/coverage_table.md"
    echo "archive_pak=$REPO/cpp/unreal_projects/SpearSim/Standalone-Development/Linux/SpearSim/Content/Paks/SpearSim-Linux.pak"
    echo "staged_pak=$REPO/cpp/unreal_projects/SpearSim/Saved/StagedBuilds/Linux/SpearSim/Content/Paks/SpearSim-Linux.pak"
  } | tee "$STATUS_FILE"
}

write_status "running"

{
  echo "preflight_start_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "repo=$REPO"
  echo "ue_dir=$UE_DIR"
  echo "run_dir=$RUN_DIR"
  echo "tmux_session=$SESSION"
  echo "tmux_window=$WINDOW"
  echo "attach_command=tmux attach -t $SESSION"
  echo
  echo "## map scope"
  printf '%s\n' "${MAPS[@]}" | tee "$RUN_DIR/manifests/cook_maps.txt"
  echo
  echo "## source map files"
  for path in \
    cpp/unreal_projects/SpearSim/Content/Fab/Public_Parking_3D_Model/Maps/Public_Parking_3D_Model.umap \
    cpp/unreal_projects/SpearSim/Content/Fab/Modern_Industrial_Studio_Interior_3D_Model/Maps/Modern_Industrial_Studio_Interior_3D_Model.umap \
    cpp/unreal_projects/SpearSim/Content/Shopping_Mall_Scene/Maps/SHOPPING_MALL.umap \
    cpp/unreal_projects/SpearSim/Content/SPEAR/Scenes/apartment_0000/Maps/apartment_0000.umap \
    cpp/unreal_projects/SpearSim/Content/SPEAR/Scenes/infinigen_indoors_0000/Maps/infinigen_indoors_0000.umap \
    cpp/unreal_projects/SpearSim/Content/SPEAR/Scenes/cafeteria_500sqft_v2/Maps/cafeteria_500sqft_v2.umap \
    cpp/unreal_projects/SpearSim/Content/SPEAR/Scenes/cafeteria_500sqft_v2/Maps/cafeteria_500sqft_v2_flashlight_validation_dark.umap \
    cpp/unreal_projects/SpearSim/Content/SPEAR/Scenes/infinigen_1dcacf23/Maps/infinigen_1dcacf23.umap \
    cpp/unreal_projects/SpearSim/Content/SPEAR/Scenes/infinigen_189cc130/Maps/infinigen_189cc130.umap \
    cpp/unreal_projects/SpearSim/Content/SPEAR/Scenes/infinigen_189cc130/Maps/infinigen_189cc130_realistic.umap
  do
    if [[ -e "$path" ]]; then
      printf 'exists\t%s\t%s\n' "$(stat -c '%s' "$path")" "$path"
    else
      printf 'missing\t0\t%s\n' "$path"
    fi
  done | tee "$RUN_DIR/manifests/source_map_files.tsv"
  echo
  echo "## launcher dry-run checks"
  python tools/spear-run env show public_parking --json | tee "$RUN_DIR/manifests/env_show_public_parking.json"
  python tools/spear-run env show industrial_studio --json | tee "$RUN_DIR/manifests/env_show_industrial_studio.json"
  python tools/spear-run live public_parking --dry-run | tee "$RUN_DIR/manifests/live_public_parking_dry_run.txt"
  python tools/spear-run live industrial_studio --dry-run | tee "$RUN_DIR/manifests/live_industrial_studio_dry_run.txt"
  python tools/spear-run cook public_parking industrial_studio --dry-run | tee "$RUN_DIR/manifests/cook_new_aliases_dry_run.txt"
  echo
  echo "## active pak state before cook"
  for pak in \
    cpp/unreal_projects/SpearSim/Standalone-Development/Linux/SpearSim/Content/Paks/SpearSim-Linux.pak \
    cpp/unreal_projects/SpearSim/Saved/StagedBuilds/Linux/SpearSim/Content/Paks/SpearSim-Linux.pak
  do
    if [[ -f "$pak" ]]; then
      printf '%s\t%s\t%s\t%s\n' "$(stat -c '%s' "$pak")" "$(sha256sum "$pak" | awk '{print $1}')" "$(stat -c '%y' "$pak")" "$pak"
    else
      printf 'missing\tmissing\tmissing\t%s\n' "$pak"
    fi
  done | tee "$RUN_DIR/manifests/pre_cook_active_paks.tsv"
  echo "preflight_end_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
} 2>&1 | tee "$PREFLIGHT_LOG"
preflight_rc=${PIPESTATUS[0]}

{
  echo "preflight_exit_status=$preflight_rc"
  echo "cook_start_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "command=source $CONDA_SH && conda activate spear-env && python tools/run_uat.py --unreal-engine-dir $UE_DIR --clean-archive-dir --skip-cook-default-maps --cook-maps ${MAPS[*]} -clean -cook -stage -package -archive -pak -skipbuild"
  echo "license_note=This full ledger local cook intentionally includes licensed local Fab assets already present in ignored content directories. Generated paks, staged builds, and inventories are local-only evidence."
  echo
} | tee "$COOK_LOG"

uat_rc=99
if [[ "$preflight_rc" -eq 0 ]]; then
  {
    source "$CONDA_SH"
    conda activate spear-env
    python tools/run_uat.py \
      --unreal-engine-dir "$UE_DIR" \
      --clean-archive-dir \
      --skip-cook-default-maps \
      --cook-maps "${MAPS[@]}" \
      -clean -cook -stage -package -archive -pak -skipbuild
  } 2>&1 | tee -a "$COOK_LOG"
  uat_rc=${PIPESTATUS[0]}
fi

{
  echo "uat_exit_status=$uat_rc"
  echo "cook_end_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
} | tee "$EXIT_FILE" | tee -a "$COOK_LOG" >/dev/null

verify_rc=99
if [[ "$uat_rc" -eq 0 ]]; then
  python "$RUN_DIR/verify_paks.py" > "$VERIFY_LOG" 2>&1
  verify_rc=$?
fi

{
  echo "verify_exit_status=$verify_rc"
  echo "verify_end_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
} | tee -a "$EXIT_FILE" | tee -a "$COOK_LOG" >/dev/null

smoke_public_rc=99
smoke_industrial_rc=99
if [[ "$uat_rc" -eq 0 && "$verify_rc" -eq 0 ]]; then
  source "$CONDA_SH"
  conda activate spear-env
  timeout --kill-after=30s 240s python "$RUN_DIR/smoke_launch.py" \
    --alias public_parking \
    --map-path "/Game/Fab/Public_Parking_3D_Model/Maps/Public_Parking_3D_Model" \
    --seconds 4 \
    --output-json "$RUN_DIR/manifests/smoke_public_parking.json" \
    > "$RUN_DIR/logs/smoke_public_parking.log" 2>&1
  smoke_public_rc=$?

  timeout --kill-after=30s 240s python "$RUN_DIR/smoke_launch.py" \
    --alias industrial_studio \
    --map-path "/Game/Fab/Modern_Industrial_Studio_Interior_3D_Model/Maps/Modern_Industrial_Studio_Interior_3D_Model" \
    --seconds 4 \
    --output-json "$RUN_DIR/manifests/smoke_industrial_studio.json" \
    > "$RUN_DIR/logs/smoke_industrial_studio.log" 2>&1
  smoke_industrial_rc=$?
fi

{
  echo "smoke_public_parking_exit_status=$smoke_public_rc"
  echo "smoke_industrial_studio_exit_status=$smoke_industrial_rc"
  echo "finished_at=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
} | tee -a "$EXIT_FILE" | tee -a "$COOK_LOG" >/dev/null

if [[ "$uat_rc" -ne 0 || "$verify_rc" -ne 0 ]]; then
  {
    echo "first relevant error lines from logs"
    grep -nEi '(^|[^A-Za-z])(error|fatal|failed|ensure condition failed|unknown cook failure|cook failed|automationtool exiting with exitcode|traceback)' "$COOK_LOG" "$VERIFY_LOG" 2>/dev/null | head -120 || true
    echo
    echo "last 160 cook log lines"
    tail -160 "$COOK_LOG" || true
    echo
    echo "last 120 verify log lines"
    tail -120 "$VERIFY_LOG" || true
  } > "$FAILURE_EXCERPT"
fi

final_status="success"
exit_code=0
if [[ "$preflight_rc" -ne 0 ]]; then
  final_status="failed"
  exit_code="$preflight_rc"
elif [[ "$uat_rc" -ne 0 ]]; then
  final_status="failed"
  exit_code="$uat_rc"
elif [[ "$verify_rc" -ne 0 ]]; then
  final_status="failed"
  exit_code="$verify_rc"
fi

write_status "$final_status"
exit "$exit_code"
