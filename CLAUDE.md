# Agent Documentation

`CLAUDE.md` and `.cursor/rules/local-style.mdc` must always be kept in sync. These files are intentionally lightweight. More detailed documentation lives in `docs/` so `CLAUDE.md` and `local-style.mdc` can point to the same source of truth:

- `docs/agents.md` — SPEAR programming model (read always).
- `docs/agents.mcp_usage.md` — MCP tool usage, API patterns, and rendering. Read once at the start of a session that uses SPEAR MCP tools.
- `docs/agents.style_guide.md` — code style conventions. Read when writing or reviewing code that will be checked in.
- `docs/agent_harness/START_HERE.md` — current context, L1/L2 memory, decisions, and dated evidence. Start here when resuming project work.

`.claudeignore` and `.cursorignore` must always be kept in sync with each other. These are separate from `.gitignore` and should not be synchronized with it.

Shared knowledge belongs in checked-in `docs/`: programming and MCP guidance in `docs/agents*.md`, and working context, decisions, and evidence in `docs/agent_harness/`. Personal agent memories are appropriate only for per-user preferences (e.g., communication style, role context).
