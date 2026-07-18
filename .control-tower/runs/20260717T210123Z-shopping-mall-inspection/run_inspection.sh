#!/usr/bin/env bash
set -uo pipefail

ROOT="/home/yashturkar/Workspace/spear"
RUN_DIR="$ROOT/.control-tower/runs/20260717T210123Z-shopping-mall-inspection"
LOG="$RUN_DIR/inspection.log"
STATUS="$RUN_DIR/exit.status"

cd "$ROOT"
"$RUN_DIR/inspect_shopping_mall.sh" 2>&1 | tee "$LOG"
status="${PIPESTATUS[0]}"
printf '%s\n' "$status" > "$STATUS"
exit "$status"
