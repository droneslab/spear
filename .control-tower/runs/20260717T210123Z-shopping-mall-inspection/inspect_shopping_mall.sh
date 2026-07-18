#!/usr/bin/env bash
set -eu

ROOT="/home/yashturkar/Workspace/spear"
TARGET="cpp/unreal_projects/SpearSim/Content/Shopping_Mall_Scene"
RUN_DIR="$ROOT/.control-tower/runs/20260717T210123Z-shopping-mall-inspection"

cd "$ROOT"

section() {
  printf '\n===== %s =====\n' "$1"
}

section "run_context"
date -u '+%Y-%m-%dT%H:%M:%SZ'
printf 'root=%s\n' "$ROOT"
printf 'target=%s\n' "$TARGET"
printf 'run_dir=%s\n' "$RUN_DIR"

section "target_realpath_and_symlink_status"
if [ -e "$TARGET" ]; then
  ls -ld "$TARGET"
  realpath "$TARGET"
  if [ -L "$TARGET" ]; then
    printf 'target_is_symlink=yes\n'
  else
    printf 'target_is_symlink=no\n'
  fi
else
  printf 'target_missing=yes\n'
fi

section "top_level_layout"
find "$TARGET" -mindepth 1 -maxdepth 2 -type d -printf '%P\n' | sort | sed -n '1,120p'

section "asset_counts_by_extension"
find "$TARGET" -type f -printf '%f\n' \
  | awk '
    {
      name=$0
      n=split(name, parts, ".")
      if (n == 1) ext="[no_ext]"; else ext=tolower(parts[n])
      counts[ext]++
    }
    END {
      for (ext in counts) printf "%s %d\n", ext, counts[ext]
    }
  ' | sort

section "total_files_and_size"
find "$TARGET" -type f | wc -l | awk '{print "file_count=" $1}'
du -sh "$TARGET"

section "largest_files_top_20"
find "$TARGET" -type f -printf '%s %p\n' | sort -nr | head -20 | awk '{size=$1; $1=""; sub(/^ /,""); printf "%12d %s\n", size, $0}'

section "candidate_umaps"
find "$TARGET" -type f -name '*.umap' -printf '%s %p\n' | sort -nr | awk '{size=$1; $1=""; sub(/^ /,""); printf "%12d %s\n", size, $0}'

section "candidate_map_package_paths"
find "$TARGET" -type f -name '*.umap' -printf '%p\n' | sort | sed -E 's#^cpp/unreal_projects/SpearSim/Content/#/Game/#; s#\.umap$##'

section "asset_references_from_umaps_strings"
if find "$TARGET" -type f -name '*.umap' | grep -q .; then
  while IFS= read -r map; do
    printf '\n--- %s ---\n' "$map"
    strings "$map" | rg -o '/Game/[A-Za-z0-9_./-]+' | sort -u | sed -n '1,120p'
  done < <(find "$TARGET" -type f -name '*.umap' | sort)
else
  printf 'no_umaps_found=yes\n'
fi

section "git_tracking_under_target"
git ls-files -- "$TARGET" | sed -n '1,120p'
tracked_count="$(git ls-files -- "$TARGET" | wc -l | awk '{print $1}')"
printf 'tracked_count=%s\n' "$tracked_count"

section "git_status_under_target"
git status --short --ignored -- "$TARGET" | sed -n '1,160p'

section "git_check_ignore_target_samples"
git check-ignore -v "$TARGET" 2>&1 || true
git check-ignore -v "$TARGET/" 2>&1 || true
find "$TARGET" -type f | sort | sed -n '1,20p' | while IFS= read -r path; do
  git check-ignore -v "$path" 2>&1 || true
done

section "repo_ignore_context"
rg -n 'shopping_mall_scene|Fab|Content/|\\.uasset|\\.umap|DerivedDataCache|Saved|Intermediate' .gitignore cpp/unreal_projects/SpearSim/.gitignore 2>/dev/null || true

section "environment_ledger_context"
if [ -f docs/environment_ledger.json ]; then
  rg -n 'shopping|mall|Fab|SpearSim|Content' docs/environment_ledger.json || true
else
  printf 'docs/environment_ledger.json missing\n'
fi

section "launcher_context_readonly"
rg -n 'map|umap|/Game|SPEAR|scene|environment|launch|package' cpp python scripts config docs 2>/dev/null | rg -n 'launcher|Launch|map|umap|/Game|environment|scene' | sed -n '1,220p' || true

section "complete"
date -u '+%Y-%m-%dT%H:%M:%SZ'
