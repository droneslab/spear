<!--
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
-->

# Standalone documentation harness

Date: **2026-12-08**. Repository: `/home/yashturkar/Workspace/spear`.

User clarification: "Dont really need control tower / tower stuff".

## Decision and changes

Use the Lightning-style documentation harness directly: root `AGENTS.md`,
`START_HERE.md`, short L1 memory, durable L2 decisions, and dated notes.
Removed Control Tower links, role/dispatch dependencies, and its operating
preferences from active instructions. Updated L1/L2 to record the user's choice.
The earlier investigation note remains an accurate historical record and links
here to identify the superseding decision.

Historical `.control-tower/` files and related old docs were preserved; the
active harness does not require reading or invoking them. No data, source,
asset, or runtime changes were needed.

## Verification

SPEAR MCP configuration contains no Tower auto-invocation; `.agents/` and
`.codex/` are empty. Claude/Cursor entry points already point at the docs
harness and contain no Tower guidance. Checked local Markdown targets,
entry-point synchronization, the absence of Tower dependencies in active
instructions, and `git diff --check`. No additional product tests are needed
for these documentation edits.

## Next action

Use the standalone entry point for future work. The source review's open
findings and saved dataset status remain recorded in L1/L2.
