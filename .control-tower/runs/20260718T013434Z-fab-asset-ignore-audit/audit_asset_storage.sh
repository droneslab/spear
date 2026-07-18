#!/usr/bin/env bash
set -u

ROOT="/home/yashturkar/Workspace/spear"
RUN_DIR="$ROOT/.control-tower/runs/20260718T013434Z-fab-asset-ignore-audit"
LOG="$RUN_DIR/audit.log"

mkdir -p "$RUN_DIR"
cd "$ROOT" || exit 2
exec > >(tee -a "$LOG") 2>&1

section() {
  printf '\n===== %s =====\n' "$1"
}

run() {
  printf '+'
  printf ' %q' "$@"
  printf '\n'
  "$@"
}

describe_path() {
  local path="$1"
  printf 'PATH: %s\n' "$path"
  if [ -e "$path" ] || [ -L "$path" ]; then
    run ls -ld "$path"
    if [ -L "$path" ]; then
      printf 'SYMLINK_TARGET: %s\n' "$(readlink "$path")"
    else
      printf 'SYMLINK_TARGET: <not-a-symlink>\n'
    fi
    printf 'REALPATH: '
    realpath -e "$path" 2>/dev/null || realpath -m "$path"
  else
    printf 'STATUS: missing\n'
    printf 'REALPATH_PARENT: '
    realpath -m "$path"
  fi
}

count_tree() {
  local path="$1"
  if [ -d "$path" ]; then
    printf 'FILE_COUNT: '
    find "$path" -type f 2>/dev/null | wc -l
    printf 'DIR_COUNT: '
    find "$path" -type d 2>/dev/null | wc -l
    printf 'TOP_LEVEL_SAMPLE:\n'
    find "$path" -maxdepth 2 -mindepth 1 -printf '%y %p\n' 2>/dev/null | sort | head -80
  fi
}

check_ignore_one() {
  local path="$1"
  printf 'CHECK_IGNORE: %s\n' "$path"
  git check-ignore -v -n --no-index -- "$path" || true
  printf 'TRACKED_COUNT: '
  git ls-files -- "$path" | wc -l
}

project_dir_report() {
  local path="$1"
  section "PROJECT DIR $path"
  describe_path "$path"
  count_tree "$path"
  if [ -d "$path" ]; then
    printf 'SYMLINKS_WITHIN_MAXDEPTH_3:\n'
    find "$path" -maxdepth 3 -type l -printf '%p -> %l\n' 2>/dev/null | sort | head -100
    printf 'UMAPS:\n'
    find "$path" -type f -name '*.umap' -printf '%p\n' 2>/dev/null | sort
    printf 'FIRST_REPRESENTATIVE_FILE: '
    find "$path" -type f 2>/dev/null | sort | head -1
  fi
}

section "RUN METADATA"
printf 'ROOT: %s\n' "$ROOT"
printf 'RUN_DIR: %s\n' "$RUN_DIR"
printf 'START_UTC: %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
printf 'HOST: %s\n' "$(hostname)"
printf 'USER: %s\n' "$(id -un)"
printf 'GIT_HEAD: '
git rev-parse HEAD

section "INPUT FILE SNAPSHOT"
run sed -n '1,220p' .gitignore
run python3 - <<'PY'
import json
from pathlib import Path
p = Path("docs/environment_ledger.json")
data = json.loads(p.read_text())
for key in ("schema_version", "default_package_version"):
    print(f"{key}: {data.get(key)}")
print("active_package:", data.get("active_package", {}).get("package_version"))
for env in data.get("environments", []):
    alias = env.get("alias", "")
    if any(s in alias.lower() for s in ("shopping", "parking", "industrial", "mall")):
        print("relevant_ledger_entry:", alias, env.get("unreal_map_path"), env.get("local_umap_path"), env.get("status"))
PY

section "EXTERNAL WORLD STORE"
EXT="$HOME/Dataspace/infinigen-worlds/infinigen-worlds"
describe_path "$EXT"
if [ -e "$EXT" ] || [ -L "$EXT" ]; then
  RESOLVED="$(realpath -e "$EXT" 2>/dev/null || true)"
  if [ -n "$RESOLVED" ]; then
    printf 'RESOLVED_STORE: %s\n' "$RESOLVED"
    printf 'MATCHING_ASSET_DIRS_MAXDEPTH_7:\n'
    find "$RESOLVED" -maxdepth 7 -type d \( \
      -iname '*Shopping*Mall*' -o \
      -iname '*Public*Parking*' -o \
      -iname '*Modern*Industrial*Studio*' -o \
      -iname '*Industrial*Studio*' \
    \) -printf '%p\n' 2>/dev/null | sort
    for candidate in \
      "$RESOLVED/Shopping_Mall_Scene" \
      "$RESOLVED/Fab Public Parking" \
      "$RESOLVED/Fab Modern Industrial Studio" \
      "$RESOLVED/Public_Parking_3D_Model" \
      "$RESOLVED/Modern_Industrial_Studio_Interior_3D_Model"
    do
      if [ -e "$candidate" ] || [ -L "$candidate" ]; then
        section "EXTERNAL CANDIDATE $candidate"
        describe_path "$candidate"
        count_tree "$candidate"
      fi
    done
  fi
fi

project_dir_report "cpp/unreal_projects/SpearSim/Content/Shopping_Mall_Scene"
project_dir_report "cpp/unreal_projects/SpearSim/Content/Fab/Public_Parking_3D_Model"
project_dir_report "cpp/unreal_projects/SpearSim/Content/Fab/Modern_Industrial_Studio_Interior_3D_Model"

section "CANDIDATE MAP PATHS"
for base in \
  "cpp/unreal_projects/SpearSim/Content/Fab/Public_Parking_3D_Model" \
  "cpp/unreal_projects/SpearSim/Content/Fab/Modern_Industrial_Studio_Interior_3D_Model"
do
  if [ -d "$base" ]; then
    find "$base" -type f -name '*.umap' -printf '%p\n' 2>/dev/null | sort | while IFS= read -r umap; do
      game="/Game/${umap#cpp/unreal_projects/SpearSim/Content/}"
      game="${game%.umap}"
      printf 'LOCAL_UMAP: %s\nUNREAL_MAP_PATH: %s\n' "$umap" "$game"
    done
  fi
done

section "GIT IGNORE CHECKS"
check_ignore_one "cpp/unreal_projects/SpearSim/Content/Shopping_Mall_Scene/"
first="$(find cpp/unreal_projects/SpearSim/Content/Shopping_Mall_Scene -type f 2>/dev/null | sort | head -1 || true)"
[ -n "$first" ] && check_ignore_one "$first"
check_ignore_one "cpp/unreal_projects/SpearSim/Content/Fab/"
check_ignore_one "cpp/unreal_projects/SpearSim/Content/Fab/Public_Parking_3D_Model/"
first="$(find cpp/unreal_projects/SpearSim/Content/Fab/Public_Parking_3D_Model -type f 2>/dev/null | sort | head -1 || true)"
[ -n "$first" ] && check_ignore_one "$first"
check_ignore_one "cpp/unreal_projects/SpearSim/Content/Fab/Public_Parking_3D_Model/__audit_probe__.uasset"
check_ignore_one "cpp/unreal_projects/SpearSim/Content/Fab/Public_Parking_3D_Model/__audit_probe__.umap"
check_ignore_one "cpp/unreal_projects/SpearSim/Content/Fab/Modern_Industrial_Studio_Interior_3D_Model/"
first="$(find cpp/unreal_projects/SpearSim/Content/Fab/Modern_Industrial_Studio_Interior_3D_Model -type f 2>/dev/null | sort | head -1 || true)"
[ -n "$first" ] && check_ignore_one "$first"
check_ignore_one "cpp/unreal_projects/SpearSim/Content/Fab/Modern_Industrial_Studio_Interior_3D_Model/__audit_probe__.uasset"
check_ignore_one "cpp/unreal_projects/SpearSim/Content/Fab/Modern_Industrial_Studio_Interior_3D_Model/__audit_probe__.umap"
check_ignore_one "cpp/unreal_projects/SpearSim/Standalone-Development/"
check_ignore_one "cpp/unreal_projects/SpearSim/Standalone-Development/Linux/SpearSim/Content/Paks/SpearSim-Linux.pak"
check_ignore_one "cpp/unreal_projects/SpearSim/Saved/"
check_ignore_one "cpp/unreal_projects/SpearSim/Saved/StagedBuilds/Linux/SpearSim/Content/Paks/SpearSim-Linux.pak"
check_ignore_one "cpp/unreal_projects/SpearSim/Saved/Cooked/Linux/SpearSim/Content/Paks/SpearSim-Linux.pak"

section "GIT STATUS LIMITED"
run git status --short --ignored -- cpp/unreal_projects/SpearSim/Content/Shopping_Mall_Scene cpp/unreal_projects/SpearSim/Content/Fab cpp/unreal_projects/SpearSim/Standalone-Development cpp/unreal_projects/SpearSim/Saved .control-tower/runs/20260718T013434Z-fab-asset-ignore-audit

section "DONE"
printf 'END_UTC: %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
