<!--
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
-->

# Decision ledger and startup, 2026-12-13 UTC

Prior Studio and cloud edits remained uncommitted. No historical approval
or rejection events or active/queued jobs were found. SQLite backup passed
quick_check at /mnt/share/local/eph/clid-sim-dataset/route-studio/backups/pre-ledger-20261213.sqlite3.
The new decisions table in /mnt/share/local/eph/clid-sim-dataset/route-studio/studio.sqlite3
records explicit decisions, optional notes and exact version metadata in the
same transaction as the current route state. Update and delete triggers
guard against accidental changes. No reviewer authentication or remote backup.

User chose manual SSH startup. Restarted only the two idle Studio tmux sessions
with /home/yashturkar/Workspace/spear/tools/spear-run sequence studio. Repeating
that command reused both sessions. Live state retained 73 routes, 2 maps,
25 jobs, zero decisions. Six API tests passed including database reopen,
superseded approval and stale version rejection. Chromium read the real empty
ledger, downloaded JSON and exercised a browser-only sample entry. No live
decisions. No reboot or production capture recovery test. Worker startup now
checks for the specific offline planner process before trusting a recorded PID.
