# CLID user test guide

This guide exercises the accepted source-built UE 5.5.4 real-Vulkan evidence and its inspection artifacts. It does not create a fresh packaged build.

## Open the durable dashboards

One-frame attempt4:

```bash
xdg-open '/mnt/share/local/eph/infinigen-worlds/_spear_ue_builds/user-test-dashboards/20260904T175659Z-raw-capture-dashboards/one-frame-attempt4/index.html'
```

Moving-pose, 40 frames:

```bash
xdg-open '/mnt/share/local/eph/infinigen-worlds/_spear_ue_builds/user-test-dashboards/20260904T175659Z-raw-capture-dashboards/moving-pose-vulkan-40-frame/index.html'
```

The currently verified remote server is serving both dashboards over Tailscale:

- Root: `http://100.90.92.76:8765/`
- One-frame attempt4: `http://100.90.92.76:8765/one-frame-attempt4/index.html`
- Moving-pose, 40 frames: `http://100.90.92.76:8765/moving-pose-vulkan-40-frame/index.html`
- Bind: `100.90.92.76:8765` on `tailscale0`
- tmux session/window: `spear-clid-dashboards-20260904T185928Z/server`
- Run evidence: `.control-tower/runs/serve-clid-dashboards-20260904T185928Z/`

These URLs require the inspecting peer to be authorized on the same Tailscale tailnet. The server is not a permanently hosted service: it remains available only while the host and its tmux/session process remain alive.

For a local-only server, use loopback:

```bash
python3 -m http.server 8765 --bind 127.0.0.1 --directory '/mnt/share/local/eph/infinigen-worlds/_spear_ue_builds/user-test-dashboards/20260904T175659Z-raw-capture-dashboards'
```

Then open `http://127.0.0.1:8765/one-frame-attempt4/index.html` and `http://127.0.0.1:8765/moving-pose-vulkan-40-frame/index.html`.

### Reusable Tailscale serving procedure

Discover the current `tailscale0` IPv4 each time; do not permanently copy a previously observed `100.x` address. The following starts a detached tmux server with a timestamped session name:

```bash
DASHBOARD_ROOT='/mnt/share/local/eph/infinigen-worlds/_spear_ue_builds/user-test-dashboards/20260904T175659Z-raw-capture-dashboards'
TAILSCALE_IP="$(ip -4 -o addr show dev tailscale0 | awk '$4 ~ /^100\./ {sub(/\/.*/, "", $4); print $4; exit}')"
test -n "$TAILSCALE_IP" || { echo 'No 100.x IPv4 found on tailscale0' >&2; exit 1; }
TMUX_SESSION="spear-clid-dashboards-$(date -u +%Y%m%dT%H%M%SZ)"
tmux new-session -d -s "$TMUX_SESSION" -n server \
  "python3 -u -m http.server 8765 --bind $TAILSCALE_IP --directory '$DASHBOARD_ROOT'"
echo "Open http://$TAILSCALE_IP:8765/"
echo "Attach: tmux attach -t $TMUX_SESSION"
```

For the currently running verified session, attach with:

```bash
tmux attach -t spear-clid-dashboards-20260904T185928Z
```

If that session is absent and the saved run wrapper is still appropriate, restart it with:

```bash
tmux new-session -d -s spear-clid-dashboards-20260904T185928Z -n server '/home/yashturkar/Workspace/spear/.control-tower/runs/serve-clid-dashboards-20260904T185928Z/run-server.sh'
```

The saved wrapper reproduces the verified address for this run; for a later run, use the dynamic discovery procedure above so an address change does not break remote inspection. Check for an existing session with `tmux has-session -t <session>` before restarting with the same name.

## Regenerate and validate the visualizers

The reproducible dashboard runner regenerates both standalone reports and validates their inventories:

```bash
bash /home/yashturkar/Workspace/spear/.control-tower/runs/20260904T175659Z-raw-capture-dashboards/run_dashboards.sh
```

To regenerate either report directly:

```bash
env PYTHONPATH=python:examples/flashlight /home/yashturkar/miniconda3/envs/spear-env/bin/python examples/flashlight/inspect_clid_capture.py --standalone '/mnt/share/local/eph/infinigen-worlds/_spear_ue_builds/20260904T165815Z-shared-transaction-attempt4/raw-capture-attempt4' --output '/mnt/share/local/eph/infinigen-worlds/_spear_ue_builds/user-test-dashboards/20260904T175659Z-raw-capture-dashboards/one-frame-attempt4'

env PYTHONPATH=python:examples/flashlight /home/yashturkar/miniconda3/envs/spear-env/bin/python examples/flashlight/inspect_clid_capture.py --standalone '/mnt/share/local/eph/infinigen-worlds/_spear_ue_builds/20260904T172710Z-moving-pose-vulkan/output' --output '/mnt/share/local/eph/infinigen-worlds/_spear_ue_builds/user-test-dashboards/20260904T175659Z-raw-capture-dashboards/moving-pose-vulkan-40-frame'
```

The accepted retry validator is:

```bash
bash /home/yashturkar/Workspace/spear/.control-tower/runs/20260904T175659Z-raw-capture-dashboards/run_validation_retry.sh
```

## Run focused and full tests

```bash
python -m unittest tests.test_clid_collection
python -m unittest discover -s tests
```

The accepted focused collection suite reported 59 passing tests; the relevant full discovery has also passed. The standalone attempt4 CLI independently reports one 1282x888 frame and 36 verified runtime readbacks.

## Inspect retained live-run terminals

```bash
tmux attach -t spear-transaction-20260904T165815Z
tmux attach -t spear-moving-pose-20260904T172710Z
tmux attach -t spear-raw-soak-20260904T171142Z
tmux attach -t spear-raw-dashboards-20260904T175659Z
```

## What is complete and what remains

The source build, one-frame attempt4 real-Vulkan acceptance, 100-frame repeated-pose static soak, and 40-frame changing-pose real-Vulkan acceptance are complete. The moving run has 40/40 frames, 1,440 verified getter records, consecutive identities, unique poses and raw payloads, and valid artifact hashes. “10 Hz” is declared timestamp/video cadence, not measured wall-clock 10 Hz: end-to-end throughput was 1.536890478 frames/second and per-frame wall-clock capture timing was not recorded.

The only remaining packaged-runtime blocker is the corrupt licensed CyberMarket asset `/Game/CyberMarket/Textures/T_CokeBattery_N`. The user action is to redownload/reinstall Cyberpunk Market/AzovStal through Fab/Epic, or provide a clean `T_CokeBattery_N.uasset` / provenance-matching `T_CokeBattery_N.png` with MD5 `a2f4c0da2b65e04f2dd26a2735c228f4`. After replacement, rerun the bounded cook/package and packaged acceptance checks. The asymmetric orientation/CFA gate is blocked by that package; auxiliary structured production collection acceptance remains separate and is not proven by these raw-RGB runs.

The recurring single 2,293,760-byte Vulkan ImageRT message occurs during teardown and did not grow from one to 100 frames. Without in-run GPU-memory telemetry it is not evidence of long-duration memory stability.
