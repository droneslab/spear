<!--
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
-->

# Spear agent harness

Start at [docs/agent_harness/START_HERE.md](docs/agent_harness/START_HERE.md).
Read [L1 memory](docs/agent_harness/L1.md) for current state, then the relevant
[L2 memory](docs/agent_harness/L2.md), evidence note, and source before acting.

## Repository guidance

- Read [the SPEAR programming model](docs/agents.md) in every session. Follow
  [the style guide](docs/agents.style_guide.md) when reviewing or changing code.
  Read [MCP guidance](docs/agents.mcp_usage.md) when using SPEAR MCP tools.
- Keep `CLAUDE.md` and `.cursor/rules/local-style.mdc` instructions synchronized.
  Keep `.claudeignore` and `.cursorignore` synchronized with each other.
- Inspect Git state before edits; preserve unrelated work and binary assets.
  Commit and push only with explicit user authorization for those actions.
- Work directly from the task and repository docs. For long simulator, import,
  build, capture, and experiment runs, preserve commands, budgets, logs, output
  paths, and acceptance evidence in a durable run directory.
- Pair every `instance.begin_frame()` block with exactly one `end_frame()`
  block. Verify map identity, calibration, units, source/package paths, and
  existing processes before runtime work. Distinguish synthetic RGGB from
  native sensor RAW and technical audits from visual or physical acceptance.

## User preferences

For visualizations and experiment results, prefer a polished interactive HTML
viewer on this machine's Tailscale `100.x` IPv4 address. Discover the address
with `tailscale ip -4`, use an available port, and provide the clickable URL.
Keep the current requested viewer running in a durable background session.
Reuse its server/port when practical. When a new viewer replaces an older one,
verify the replacement and stop the superseded viewer servers you started for
this task; do not accumulate old HTML servers across turns. Keep multiple
viewers only when explicitly requested. Preserve unrelated project services.
Preserve scientific units; label approximations and independent display exposures.

## Memory protocol

After meaningful investigation or changes, write a dated evidence note under
[docs/agent_harness/notes/](docs/agent_harness/notes/). Record decisions and
deferred work with rationale and revisit conditions in L2; keep L1 short and
current. Distinguish observed facts, user decisions, proposals, and historical
evidence. Recheck dated status before treating it as live state.
