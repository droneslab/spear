#!/usr/bin/env bash
set -euo pipefail

REPO="/home/yashturkar/Workspace/spear"
RUN_DIR="$REPO/.control-tower/runs/20260717T211243Z-shopping-mall-cook-smoke"
UE_DIR="/home/yashturkar/Linux_Unreal_Engine_5.5.4"
UNREAL_PAK="$UE_DIR/Engine/Binaries/Linux/UnrealPak"
MAP_PATH="/Game/Shopping_Mall_Scene/Maps/SHOPPING_MALL"

cd "$REPO"
mkdir -p "$RUN_DIR"/logs "$RUN_DIR"/manifests "$RUN_DIR"/status

COMMAND="python tools/run_uat.py --unreal-engine-dir $UE_DIR --clean-archive-dir --cook-maps $MAP_PATH -clean -cook -stage -package -archive -pak -skipbuild"
printf '%s\n' "$COMMAND" > "$RUN_DIR/manifests/cook_command.txt"
printf '%s\n' "source /home/yashturkar/miniconda3/etc/profile.d/conda.sh && conda activate spear-env && $COMMAND" > "$RUN_DIR/manifests/cook_runner_command.txt"

{
  echo "cook_start_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "command=$COMMAND"
  echo "runner_environment=source /home/yashturkar/miniconda3/etc/profile.d/conda.sh && conda activate spear-env"
  echo "license_note=This validation may produce a local package containing licensed Fab Shopping_Mall_Scene content. Treat produced package evidence as local-only and not clean/shareable public package evidence."
  echo
} | tee "$RUN_DIR/logs/cook_uat.log"

set +e
source /home/yashturkar/miniconda3/etc/profile.d/conda.sh
conda activate spear-env
python tools/run_uat.py \
  --unreal-engine-dir "$UE_DIR" \
  --clean-archive-dir \
  --cook-maps "$MAP_PATH" \
  -clean -cook -stage -package -archive -pak -skipbuild \
  2>&1 | tee -a "$RUN_DIR/logs/cook_uat.log"
uat_status="${PIPESTATUS[0]}"
set -e

{
  echo "uat_exit_status=$uat_status"
  echo "cook_end_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
} | tee "$RUN_DIR/status/cook.status" | tee -a "$RUN_DIR/logs/cook_uat.log"

if [ "$uat_status" != "0" ]; then
  exit "$uat_status"
fi

{
  echo "post_cook_verification_start_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo
  echo "## post-cook pak state"
} | tee "$RUN_DIR/logs/post_cook_verify.log"

for root in \
  cpp/unreal_projects/SpearSim/Saved \
  cpp/unreal_projects/SpearSim/ArchivedBuilds
do
  [ -d "$root" ] || continue
  find "$root" -path '*Paks*' -type f 2>/dev/null
done | sort -u | while IFS= read -r pak; do
  [ -n "$pak" ] || continue
  bytes="$(stat -c '%s' "$pak")"
  sha="$(sha256sum "$pak" | awk '{print $1}')"
  mtime="$(stat -c '%y' "$pak")"
  printf '%s\t%s\t%s\t%s\n' "$bytes" "$sha" "$mtime" "$pak"
done | tee "$RUN_DIR/manifests/post_cook_paks.tsv" | tee -a "$RUN_DIR/logs/post_cook_verify.log"

{
  echo
  echo "## post-cook package metadata"
} | tee -a "$RUN_DIR/logs/post_cook_verify.log"

for root in \
  cpp/unreal_projects/SpearSim/Saved/StagedBuilds \
  cpp/unreal_projects/SpearSim/Saved/ArchivedBuilds \
  cpp/unreal_projects/SpearSim/ArchivedBuilds
do
  [ -d "$root" ] || continue
  find "$root" -maxdepth 8 -type f \( -name '*.target' -o -name '*.receipt' -o -name '*.manifest' -o -name 'Manifest*.txt' -o -name '*.json' \) 2>/dev/null
done | sort -u | while IFS= read -r meta; do
  [ -n "$meta" ] || continue
  bytes="$(stat -c '%s' "$meta")"
  sha="$(sha256sum "$meta" | awk '{print $1}')"
  mtime="$(stat -c '%y' "$meta")"
  printf '%s\t%s\t%s\t%s\n' "$bytes" "$sha" "$mtime" "$meta"
done | tee "$RUN_DIR/manifests/post_cook_package_metadata.tsv" | tee -a "$RUN_DIR/logs/post_cook_verify.log"

pak_count="$(wc -l < "$RUN_DIR/manifests/post_cook_paks.tsv" | tr -d ' ')"
if [ "$pak_count" = "0" ]; then
  echo "post_cook_result=failed_no_paks" | tee -a "$RUN_DIR/logs/post_cook_verify.log"
  exit 30
fi

while IFS=$'\t' read -r bytes sha mtime pak; do
  [ -n "${pak:-}" ] || continue
  inventory="$RUN_DIR/manifests/$(basename "$pak").inventory.txt"
  "$UNREAL_PAK" "$pak" -List > "$inventory" 2>&1
  grep -Ei 'Shopping_Mall_Scene|SHOPPING_MALL|BuiltData|CollegeCafeteria|JapaneseOffice' "$inventory" > "$inventory.filtered.txt" || true
done < "$RUN_DIR/manifests/post_cook_paks.tsv"

cat "$RUN_DIR"/manifests/*.inventory.txt.filtered.txt > "$RUN_DIR/manifests/pak_inventory_relevant_entries.txt" 2>/dev/null || true

shopping_entries="$(grep -Ei 'Shopping_Mall_Scene|SHOPPING_MALL' "$RUN_DIR/manifests/pak_inventory_relevant_entries.txt" | wc -l | tr -d ' ')"
builtdata_entries="$(grep -Ei 'SHOPPING_MALL_BuiltData|BuiltData' "$RUN_DIR/manifests/pak_inventory_relevant_entries.txt" | wc -l | tr -d ' ')"
old_env_entries="$(grep -Ei 'CollegeCafeteria|JapaneseOffice' "$RUN_DIR/manifests/pak_inventory_relevant_entries.txt" | wc -l | tr -d ' ')"

{
  echo
  echo "shopping_mall_inventory_entries=$shopping_entries"
  echo "builtdata_or_adjacent_inventory_entries=$builtdata_entries"
  echo "old_collegecafeteria_or_japaneseoffice_inventory_entries=$old_env_entries"
  echo "post_cook_verification_end_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
} | tee -a "$RUN_DIR/logs/post_cook_verify.log" | tee "$RUN_DIR/status/post_cook_verify.status"

if [ "$shopping_entries" = "0" ]; then
  exit 31
fi

exit 0
