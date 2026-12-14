<!--
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
-->

# Start here

Keep replies short and use simple language. Lead with the result. The user
will ask for details if needed. Give full paths when referring to files.

This is Spear's standalone agent entry point, adapted from Lightning's
`docs/agent_harness`. Use these files directly for current context, decisions,
and evidence. Project commands and contracts stay in existing docs.

1. Read [AGENTS.md](../../AGENTS.md), [L1](L1.md), and the
   [SPEAR programming model](../agents.md).
2. Read relevant [L2](L2.md) entries, linked notes, and source. Inspect
   `git status --short` and the entire relevant diff before editing.
3. Work within the user's scope. Check real paths, manifests, units, and
   resource ownership before simulator or dataset work. For long runs, record
   commands, budgets, logs, output paths, and acceptance checks.
4. Run checks appropriate to the change. Mark checks as passed, failed, or
   not run; process startup alone does not establish runtime acceptance.
5. Write a dated [note](notes/). Update L2 for decisions or backlog changes,
   and L1 when the working state or next action changes. Report the result,
   evidence, and material limitations. Commit/push need explicit authorization.

## Where to go

| Need | Source |
| --- | --- |
| Current checkpoint and next action | [L1 memory](L1.md) |
| Durable decisions, risks, and deferred work | [L2 memory](L2.md) |
| Initial full worktree review and verification | [2026-12-08 review](notes/2026-12-08-harness-and-worktree-review.md) |
| Original changed-file inventory, sizes, and hashes | [Baseline inventory](notes/2026-12-08-worktree-inventory.json) |
| Programming model and frame transactions | [Agent guide](../agents.md) |
| Style and MCP usage | [Style guide](../agents.style_guide.md), [MCP guide](../agents.mcp_usage.md) |
| Setup, migration, and launch | [README](../../README.md), [Getting started](../getting_started.md) |
| Static CLID capture and recorded paths | [Dataset guide](../clid_sim_static_dataset.md), [collector](../../examples/flashlight/clid_sim_collect.py) |
| Collect, resume, export, generate routes, and validate sequences | [CLID simulator workflow](../CLID_SIM_WORKFLOW.md) |
| CLID scientific and file contract | [Collection contract](../CLID_COLLECTION_CONTRACT.md) |
| Stereo/teach/replay workflows | [Capture workflows](../teach_stereo_capture_workflows.md) |
| Beacon calibration history and limits | [Matched beacon goal](../matched_beacon_goal.md), [corrected wall pass](../hardware_wall_corrected_pass_20260907.md) |
| Environment/map provenance | [Environment ledger](../environment_ledger.json), [world ledger](../world_ledger.md) |

The simulator workflow describes current commands; the initial review remains
historical evidence of the original unstaged changes and subsequently fixed bugs.

## Memory layers

- **L1:** short, dated working state, verification limits, preserved state, and
  next action. Replace stale summaries with links to their evidence notes.
- **L2:** durable facts and decisions, rationale, unresolved work, and triggers
  for revisiting deferred choices. Link to evidence rather than copying logs.
- **Notes:** `notes/YYYY-MM-DD-short-topic.md` records what was actually found
  or changed. Preserve earlier evidence and identify superseded conclusions.

## Note template

Use these fields: task/date; baseline Git state; verified facts with source
links and full absolute data paths; decisions and rationale; changes; checks
and results; unresolved issues; next action. Include equations, scientific
units, approximations, and display exposure choices when relevant. Distinguish
saved metadata from newly verified runtime results. Link large artifacts and
logs instead of copying them; never store secrets in memory.
