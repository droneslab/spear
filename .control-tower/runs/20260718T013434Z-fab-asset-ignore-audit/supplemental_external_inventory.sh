#!/usr/bin/env bash
set -u

ROOT="/home/yashturkar/Workspace/spear"
RUN_DIR="$ROOT/.control-tower/runs/20260718T013434Z-fab-asset-ignore-audit"
LOG="$RUN_DIR/supplemental_external_inventory.log"

cd "$ROOT" || exit 2
exec > >(tee -a "$LOG") 2>&1

section() {
  printf '\n===== %s =====\n' "$1"
}

EXT="$HOME/Dataspace/infinigen-worlds/infinigen-worlds"
RESOLVED="$(realpath -e "$EXT" 2>/dev/null || true)"

section "SUPPLEMENTAL METADATA"
printf 'START_UTC: %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
printf 'EXT: %s\n' "$EXT"
printf 'RESOLVED: %s\n' "${RESOLVED:-<missing>}"

if [ -z "$RESOLVED" ]; then
  printf 'BLOCKER: external store path does not resolve.\n'
  exit 0
fi

section "RESOLVED STORE TOP LEVEL"
find "$RESOLVED" -maxdepth 2 -mindepth 1 -printf '%y %p\n' 2>/dev/null | sort | head -300

section "BROAD DIR NAME MATCHES"
find "$RESOLVED" -maxdepth 10 -type d \( \
  -iname '*fab*' -o \
  -iname '*shopping*' -o \
  -iname '*mall*' -o \
  -iname '*parking*' -o \
  -iname '*industrial*' -o \
  -iname '*studio*' \
\) -printf '%p\n' 2>/dev/null | sort | head -500

section "BROAD FILE NAME MATCHES"
find "$RESOLVED" -maxdepth 10 -type f \( \
  -iname '*fab*' -o \
  -iname '*shopping*' -o \
  -iname '*mall*' -o \
  -iname '*parking*' -o \
  -iname '*industrial*' -o \
  -iname '*studio*' \
\) -printf '%p\n' 2>/dev/null | sort | head -500

section "EXACT EXPECTED BASENAMES ANY DEPTH"
for name in \
  "Shopping_Mall_Scene" \
  "Fab Public Parking" \
  "Fab Modern Industrial Studio" \
  "Public_Parking_3D_Model" \
  "Modern_Industrial_Studio_Interior_3D_Model"
do
  printf 'NAME: %s\n' "$name"
  find "$RESOLVED" -name "$name" -printf '%y %p\n' 2>/dev/null | sort | head -100
done

section "DONE"
printf 'END_UTC: %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
