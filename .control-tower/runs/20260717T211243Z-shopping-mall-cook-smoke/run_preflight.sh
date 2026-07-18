#!/usr/bin/env bash
set -euo pipefail

REPO="/home/yashturkar/Workspace/spear"
RUN_DIR="$REPO/.control-tower/runs/20260717T211243Z-shopping-mall-cook-smoke"
CONTENT_ROOT="cpp/unreal_projects/SpearSim/Content/Shopping_Mall_Scene"
MAP_PATH="/Game/Shopping_Mall_Scene/Maps/SHOPPING_MALL"

cd "$REPO"
mkdir -p "$RUN_DIR"/logs "$RUN_DIR"/manifests "$RUN_DIR"/status

{
  echo "preflight_start_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "repo=$REPO"
  echo "content_root=$CONTENT_ROOT"
  echo "map_path=$MAP_PATH"
  echo

  echo "## content root"
  test -d "$CONTENT_ROOT"
  realpath "$CONTENT_ROOT"
  find "$CONTENT_ROOT" -maxdepth 2 -type d | sort | sed -n '1,80p'
  echo

  echo "## tracked files under content root"
  git ls-files -- "$CONTENT_ROOT" | tee "$RUN_DIR/manifests/shopping_mall_tracked_files.txt"
  tracked_count="$(git ls-files -- "$CONTENT_ROOT" | wc -l)"
  echo "tracked_count=$tracked_count"
  echo

  echo "## non-ignored untracked files under content root"
  git ls-files -o --exclude-standard -- "$CONTENT_ROOT" | tee "$RUN_DIR/manifests/shopping_mall_nonignored_untracked_files.txt"
  nonignored_count="$(git ls-files -o --exclude-standard -- "$CONTENT_ROOT" | wc -l)"
  echo "nonignored_untracked_count=$nonignored_count"
  echo

  echo "## ignored status under content root"
  git status --short --untracked-files=all --ignored -- "$CONTENT_ROOT" | tee "$RUN_DIR/manifests/shopping_mall_git_status_ignored.txt"
  echo

  echo "## ignore provenance"
  git check-ignore -v \
    "$CONTENT_ROOT/Maps/SHOPPING_MALL.umap" \
    "$CONTENT_ROOT/Maps/SHOPPING_MALL_BuiltData.uasset" \
    "$CONTENT_ROOT/Materials" \
    | tee "$RUN_DIR/manifests/shopping_mall_check_ignore.txt"
  echo

  echo "## live launcher dry run"
  python tools/spear-run live shopping_mall_scene --dry-run | tee "$RUN_DIR/manifests/live_dry_run.txt"
  echo

  echo "## cook launcher dry run"
  python tools/spear-run cook shopping_mall_scene --dry-run | tee "$RUN_DIR/manifests/cook_dry_run.txt"
  echo

  echo "## existing pak state before cook"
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
  done | tee "$RUN_DIR/manifests/pre_cook_paks.tsv"
  echo

  echo "## existing archive/staging metadata before cook"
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
  done | tee "$RUN_DIR/manifests/pre_cook_package_metadata.tsv"
  echo

  if [ "$tracked_count" != "0" ] || [ "$nonignored_count" != "0" ]; then
    echo "preflight_result=failed"
    exit 20
  fi

  echo "preflight_result=success"
  echo "preflight_end_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
} 2>&1 | tee "$RUN_DIR/logs/preflight.log"

echo "success" > "$RUN_DIR/status/preflight.status"
