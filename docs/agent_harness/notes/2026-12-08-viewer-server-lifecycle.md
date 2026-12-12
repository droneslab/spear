<!--
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
-->

# Viewer server lifecycle preference

Date: **2026-12-08**. The user explicitly requested that new HTML viewers replace
older servers instead of leaving new servers running after every turn.

Default: one current viewer per task/project. Reuse its existing server/port
when practical. If replacement needs a new server, verify it, then stop the
superseded viewers created for that task. Keep several active only when the
user explicitly requests them. Retain report files and receipts; closing a
server is not permission to delete artifacts. Preserve unrelated services.

Current audit: the only live Spear HTML service is the latest cleanup receipt,
`spear-capture-cleanup-proposal` at **http://100.90.92.76:8781/**. The older data
review (8780) and capture viewer (60517) were already stopped during approved
cleanup. No additional superseded Spear server required stopping in this turn.
The Lightning/thesis/sync services belong to other work and were preserved.

Updated root AGENTS and harness L1/L2 so the new lifecycle rule supersedes the
older broad instruction to leave each requested server running indefinitely.
No new viewer/server, capture, deletion, or commit was created for this update.
