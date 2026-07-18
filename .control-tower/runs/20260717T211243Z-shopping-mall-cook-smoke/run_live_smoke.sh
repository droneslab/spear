#!/usr/bin/env bash
set -euo pipefail

REPO="/home/yashturkar/Workspace/spear"
RUN_DIR="$REPO/.control-tower/runs/20260717T211243Z-shopping-mall-cook-smoke"
LOG="$RUN_DIR/logs/live_smoke.log"

cd "$REPO"
mkdir -p "$RUN_DIR"/logs "$RUN_DIR"/manifests "$RUN_DIR"/status "$RUN_DIR"/visuals

COMMAND="python tools/spear-run live shopping_mall_scene --default"
printf '%s\n' "$COMMAND" > "$RUN_DIR/manifests/live_smoke_command.txt"
python tools/spear-run live shopping_mall_scene --default --dry-run > "$RUN_DIR/manifests/live_smoke_dry_run.txt"

{
  echo "live_smoke_start_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "command=$COMMAND"
  echo "timeout_seconds=90"
  echo "display=${DISPLAY:-}"
  echo "license_note=Runtime visual evidence is local-only because it may display licensed Fab Shopping_Mall_Scene content."
  echo
} | tee "$LOG"

set +e
timeout -s INT -k 20s 90s python tools/spear-run live shopping_mall_scene --default > >(tee -a "$LOG") 2>&1 &
live_pid=$!

ready=0
for _ in $(seq 1 75); do
  if grep -Eq 'Camera flashlight disabled|Live lighting mode|Camera movement speed|Startup warmup before live control' "$LOG"; then
    ready=1
    break
  fi
  if ! kill -0 "$live_pid" 2>/dev/null; then
    break
  fi
  sleep 1
done

echo "readiness_observed=$ready" | tee -a "$LOG"

if [ -n "${DISPLAY:-}" ] && command -v xwd >/dev/null 2>&1; then
  xwd -root -silent -out "$RUN_DIR/visuals/live_smoke_root.xwd" 2>>"$LOG" || true
  python - <<'PY' 2>>"$LOG" || true
from PIL import Image
from pathlib import Path
run_dir = Path("/home/yashturkar/Workspace/spear/.control-tower/runs/20260717T211243Z-shopping-mall-cook-smoke")
xwd = run_dir / "visuals" / "live_smoke_root.xwd"
png = run_dir / "visuals" / "live_smoke_root.png"
if xwd.exists() and xwd.stat().st_size > 0:
    Image.open(xwd).save(png)
    print(f"saved_png={png}")
PY
fi

wait "$live_pid"
live_status=$?
set -e

map_failures="$( (grep -Ei 'map.*not found|failed to load map|failed.*Shopping_Mall|Can.t find file.*SHOPPING_MALL|Can.t find file.*Shopping_Mall|Fatal error|Assertion failed' "$LOG" || true) | wc -l | tr -d ' ')"
ready_lines="$( (grep -Ei 'Camera flashlight disabled|Live lighting mode|Camera movement speed|Startup warmup before live control|GameDefaultMap|SHOPPING_MALL' "$LOG" || true) | wc -l | tr -d ' ')"

{
  echo "live_exit_status=$live_status"
  echo "readiness_observed=$ready"
  echo "readiness_or_map_lines=$ready_lines"
  echo "map_failure_or_fatal_lines=$map_failures"
  echo "screenshot_xwd=$RUN_DIR/visuals/live_smoke_root.xwd"
  if [ -f "$RUN_DIR/visuals/live_smoke_root.png" ]; then
    echo "screenshot_png=$RUN_DIR/visuals/live_smoke_root.png"
  fi
  echo "live_smoke_end_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
} | tee "$RUN_DIR/status/live_smoke.status" | tee -a "$LOG"

if [ "$ready" != "1" ] || [ "$map_failures" != "0" ]; then
  exit 40
fi

exit 0
