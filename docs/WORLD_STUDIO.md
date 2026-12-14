<!--
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
-->

# World Studio

Open [Worlds](http://100.90.92.76:8782/?view=worlds) in Route Studio.
The library combines private revisions and published environments.
Use **Manage** to rename, duplicate, archive or restore a project.
Archiving hides a project from the library while retaining its files and jobs.
Copies can reuse identical geometry. Each revision has independent preview
jobs and approval records. Generated Unreal packages stay local.
The East Dock Warehouse is a saved local example. Walk through it without
an API key. Click the viewport, use WASD, drag to look and click clear space
on the mini-map to jump. Orbit removes roofs. Browser light and exposure are
visual approximations.

## English descriptions and follow-up edits

Run this once in an interactive SSH terminal. Enter the key at the hidden prompt.

```bash
/home/yashturkar/Workspace/spear/tools/spear-run world configure
```

The server reads /home/yashturkar/.config/spear/openai.key (mode 0600).
Use **Settings** to choose a model and check access. The check queries
model metadata. Generation requires separate billing and model availability.
Restrict Studio access to trusted operators. Anyone with access to this
instance can initiate requests billed to the configured account.

Choose **New world**, describe rooms, contents and dimensions and submit.
GPT-6.2 Sol is the default. Each explicit GPT action sends your instructions,
the current structured brief when editing, and the catalogue vocabulary to
the Responses API with storage disabled. Local settings edits use no API tokens.
Review the generated world, warnings and recorded token usage. The generator
supports a single floor with rectangular rooms on either side of a common
corridor. It can add connecting doors between adjacent rooms. Furniture is
selected from a finite palette. Room fit and circulation take precedence over
full furnishing. Shutter props represent closed loading bays.

**Parameters → Save revision** saves a revision. Advanced seeds control layout,
wear, props and lights separately. Undo loads the parent and Redo returns to
the child. Click a history entry to inspect a saved revision. Double-click a
furnishing in Walk mode to put its room and coordinates in the prompt. The
model edits room descriptions and palettes, so verify individual changes. Draft data lives
in /mnt/share/local/eph/clid-sim-dataset/world-studio/projects with project
and parent identifiers per revision.

**Unreal preview** queues up to eight bookmarked cameras or up to three
automatic views at 960 × 600 with four beacon powers and a common display
transform. Named bookmarks and thumbnails are local to this browser and revision.
Review renders compares a browser view at the saved pose against a fixed-display
Unreal image. Projection, materials and lighting differ between the renderers. Preview levels remain
private. **Approve for Plan** authorizes the exact revision for native
survey, automatic proposal and shortlist validation. An existing preview
package is reused after hash checks. An editing change requires fresh review.
Production still requires route approval and manual batch start.

The browser uses Three.js 0.180.0 and GLTFLoader bundled locally with esbuild.
Original textured assemblies use Poly Haven CC0 diffuse maps from
/mnt/share/local/eph/materials/polyhaven and corresponding Unreal materials.
Regenerate the browser kit with the local Infinigen Python environment.

```bash
/home/yashturkar/Workspace/infinigen/.venv/bin/python /home/yashturkar/Workspace/spear/examples/flashlight/world_studio/kit.py
```

## Pool template

Choose **New world → Municipal pool template**. The same editor, revision
history and approval workflow apply. Adjust pool dimensions and wear through
Parameters. The template uses a single-level drained pool with a service
corridor, storage and pump room. The default footprint is 42 × 30 m with a
25 × 12.5 m basin. The CLI retains the original direct build command.

## SSH startup

```bash
/home/yashturkar/Workspace/spear/tools/spear-run sequence studio --port 8782
```

Use the printed Tailscale URL with `?view=worlds`. The current endpoint is
[World Studio](http://100.90.92.76:8782/?view=worlds).
The existing tmux worker and web server survive SSH logout. Run the command again
after a reboot. See /home/yashturkar/Workspace/spear/docs/ROUTE_STUDIO.md
for manual approval, production batch controls and recovery.

## Review a pool design

Open Pool 0042 in the library to inspect saved views. **Open in Plan**
loads its survey and routes. Draft changes require separate approval.

The lighting model estimates direct light on upward-facing horizontal samples
1 m above the nominal walkable floor at 1 m spacing with the beacon off.
It uses approximate occlusion, a 15 m attenuation radius and the capture
pipeline's 0.5 scene-light multiplier. The mean is scaled to the requested value.
10 lux is a soft design target. Reflections and indirect light can change the
rendered response. The fixed-display images compare the beacon at 0, 10, 50
and 100 percent in three locations. They do not measure illuminance.

## Pool CLI

```bash
/home/yashturkar/Workspace/spear/tools/spear-run world plan --seed 42
/home/yashturkar/Workspace/spear/tools/spear-run world plan --seed 42 --clutter-seed 91 --size 42x30 --lux 10
/home/yashturkar/Workspace/spear/tools/spear-run world generate --type abandoned_pool --seed 42
/home/yashturkar/Workspace/spear/tools/spear-run world status
/home/yashturkar/Workspace/spear/tools/spear-run world list
```

Plan works without Unreal. Generate submits to the default Studio queue. Both
accept `--config` with a JSON file, for example
/home/yashturkar/Workspace/spear/examples/flashlight/world_studio/presets/abandoned_pool.json.
Use `world inspect ALIAS` for a published manifest and
`world regenerate ALIAS --clutter-seed 91` to request a variant. Repeating
the same revision returns its existing job. A cancelled job can be resubmitted.

## Pool build and review

1. **Build world** reserves a revision from the scene, generator and material
   inputs. The worker waits for Unreal to become available. In **View jobs**
   use **Details** for logs or **Cancel** for a pending request.
2. The editor writes a separate source map and assets below
   /home/yashturkar/Workspace/spear/cpp/unreal_projects/SpearSim/Content/SPEAR/Scenes/Generated.
   Inspect the local overlay in /mnt/share/local/eph/clid-sim-dataset/world-studio/registry.json.
   The source environment ledger and packaged games stay unchanged.
3. The worker reopens the map, checks fixed poses and builds the collision
   survey and RGB-D cloud. Planning excludes the basin, a 0.5 m edge buffer
   and surfaces away from the designed floor. The loop points must be near
   the same measured navigable region.
4. The world job hands off to a separate proposal job with a budget of 30
   candidates, 60 s at 10 Hz. Up to five unique routes receive native checks.
   The review goal is three validated routes. Inspect the 3D playback and
   lighting before approval. Only a human can approve and start a batch.

Build inputs, hashes, logs, previews and reports live under
/mnt/share/local/eph/clid-sim-dataset/world-studio/worlds.
The queue lives in /mnt/share/local/eph/clid-sim-dataset/route-studio/studio.sqlite3.
Use `world status` to list both pool builds and indoor jobs. Use **Resume**
or `world resume JOB_ID` for a failed or interrupted build, preview or survey.
If the editor left an incomplete map without a build receipt, inspect
the build log and package before retrying. The builder refuses to overwrite it.
A changed generator or asset requires a fresh preview and revision.
