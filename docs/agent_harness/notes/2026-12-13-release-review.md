<!--
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
-->

# Route Studio local release review, 2026-12-13 UTC

The user requested review, README and documentation updates, and a local
commit. Baseline 1e0fe543 included the original Studio checkpoint. The release
includes subsequent Studio work and excludes the unrelated untracked tree
at /home/yashturkar/Workspace/spear/cpp/unreal_projects/SpearSim/Content/SPEAR/Scenes/raanak_scene/.

Review found that a validation receipt could reflect a newer rig than the
saved survey. Validation now checks identity before and after native work.
Approval and collection compare the route and stored map against the current
environment and calibrated rig. An isolated regression test rejected a stale
survey even when its receipt matched the current rig. All 31 Route Studio
tests passed. All 73 live route documents matched their surveys. Local links
in the README and both guides resolved.

Restarted idle Studio sessions and verified web and worker health on
http://100.90.92.76:8782/. No new capture or user decisions. The earlier
[bounded capture and browser checks](2026-12-13-studio-v1.md) remain the
runtime evidence. Human verification and a full production batch through
the interface remain pending.
