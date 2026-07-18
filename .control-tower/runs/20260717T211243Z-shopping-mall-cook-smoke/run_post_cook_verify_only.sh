#!/usr/bin/env bash
set -euo pipefail

REPO="/home/yashturkar/Workspace/spear"
RUN_DIR="$REPO/.control-tower/runs/20260717T211243Z-shopping-mall-cook-smoke"
UE_DIR="/home/yashturkar/Linux_Unreal_Engine_5.5.4"
UNREAL_PAK="$UE_DIR/Engine/Binaries/Linux/UnrealPak"

cd "$REPO"
mkdir -p "$RUN_DIR"/logs "$RUN_DIR"/manifests "$RUN_DIR"/status

{
  echo "verify_only_start_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "license_note=Produced pak evidence is local-only because it may include licensed Fab Shopping_Mall_Scene content."
  echo
  echo "## pak state"
} | tee "$RUN_DIR/logs/post_cook_verify_only.log"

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
done | tee "$RUN_DIR/manifests/post_cook_paks.tsv" | tee -a "$RUN_DIR/logs/post_cook_verify_only.log"

while IFS=$'\t' read -r bytes sha mtime pak; do
  [ -n "${pak:-}" ] || continue
  inventory="$RUN_DIR/manifests/$(basename "$pak").inventory.txt"
  "$UNREAL_PAK" "$pak" -List > "$inventory" 2>&1
  grep -Ei 'Shopping_Mall_Scene|SHOPPING_MALL|BuiltData|CollegeCafeteria|JapaneseOffice' "$inventory" > "$inventory.filtered.txt" || true
done < "$RUN_DIR/manifests/post_cook_paks.tsv"

cat "$RUN_DIR"/manifests/*.inventory.txt.filtered.txt > "$RUN_DIR/manifests/pak_inventory_relevant_entries.txt" 2>/dev/null || true

shopping_entries="$( (grep -Ei 'Shopping_Mall_Scene|SHOPPING_MALL' "$RUN_DIR/manifests/pak_inventory_relevant_entries.txt" || true) | wc -l | tr -d ' ')"
map_entries="$( (grep -Ei 'SHOPPING_MALL\\.(umap|uexp|ubulk)|SHOPPING_MALL ' "$RUN_DIR/manifests/pak_inventory_relevant_entries.txt" || true) | wc -l | tr -d ' ')"
builtdata_entries="$( (grep -Ei 'SHOPPING_MALL_BuiltData|BuiltData' "$RUN_DIR/manifests/pak_inventory_relevant_entries.txt" || true) | wc -l | tr -d ' ')"
old_env_entries="$( (grep -Ei 'CollegeCafeteria|JapaneseOffice' "$RUN_DIR/manifests/pak_inventory_relevant_entries.txt" || true) | wc -l | tr -d ' ')"

{
  echo
  echo "shopping_mall_inventory_entries=$shopping_entries"
  echo "shopping_mall_map_inventory_entries=$map_entries"
  echo "builtdata_or_adjacent_inventory_entries=$builtdata_entries"
  echo "old_collegecafeteria_or_japaneseoffice_inventory_entries=$old_env_entries"
  echo "verify_only_end_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
} | tee -a "$RUN_DIR/logs/post_cook_verify_only.log" | tee "$RUN_DIR/status/post_cook_verify.status"

if [ "$shopping_entries" = "0" ]; then
  exit 31
fi

exit 0
