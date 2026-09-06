# Tower Operating Preferences

## Project Purpose

spear is for building and setting up a simulator for active illumination research.

## Default Operating Style

- Tower's main value is memory/context savings and concise orchestration, not heavyweight multi-agent workflow.
- Default flow: quick discussion with the user, Builder implements, then the user runs the simulator to check behavior.
- Builder should be the normal implementation route for code changes.
- Experimenter should run and monitor long, stateful, or evidence-heavy local processes, including Infinigen generation, Blender/FBX export, Unreal imports, SPEAR cooking/packaging, flythrough/video jobs, and simulator runtime validation helpers.
- Tower should delegate process work to Experimenter with `tower-run create-packet experimenter ...` and `tower-run delegate experimenter --packet <path>`.
- Experimenter-run long or user-observable processes must use named `tmux` sessions and durable logs under a run directory, normally `.control-tower/runs/`, with the attach command reported back.
- Tower may directly handle quick, low-risk operational conveniences such as serving static files over a local or Tailscale address, selecting/checking a port, and performing a few HTTP health checks. User visibility alone does not require Experimenter; delegate when sustained monitoring, durable run evidence, cleanup/recovery, or a simulator/build/capture/dataset workflow is involved.
- Inspector should almost never be sent by default. Use Inspector only when the user asks for review/QA or a high-risk change warrants it.
- Scout is for research during deep technical discussions, not routine implementation.

## Simulation Workflow Optimizations

- Keep the user-check loop lean: clarify the acceptance question, make the smallest implementation handoff, then return a concrete command and expected observation for the user’s simulator check. Add Experimenter only when execution is long-running, user-observable, or needs durable run evidence.
- Before an Experimenter run, record a concise preflight: target environment or map, package/source paths, launch mode, display or runtime prerequisites, output directory, frame or time budget, and acceptance checks. During and after the run, preserve the command, exit status, key log excerpts, artifact paths, and attach/inspection command under the run directory when applicable. This is operating guidance, not a claim that a preflight tool or automatic evidence capture already exists.
- Use fixed acceptance checks for each environment: launcher/map resolution, required package or asset availability, process readiness, clean exit or bounded shutdown, expected output count and format, and any environment-specific visual, collision, navigation, or lighting check. Mark checks as passed, failed, or not run rather than inferring success from process startup alone.
- Keep public and local package evidence separate. Public non-licensed environments and shareable package metadata may be discussed as public evidence; licensed Fab content, local-only payloads, and packages that include them remain local evidence and must not be presented as clean public packages.
- Invoke Inspector when the user requests review/QA, when acceptance evidence is ambiguous or conflicting, or when a high-risk change needs an independent verification pass. Do not add Inspector to ordinary Builder-plus-user-check flows merely because a simulator run occurred.

## Git And Commit Policy

- Do not create commits, check-ins, or route Git-master to commit unless the user explicitly asks for a commit/check-in.
- Git-master can still inspect repository status, review diffs, and report Git risks when requested; creating a commit requires explicit user authorization.
- Git-master should treat `origin` as the user's fork (`https://github.com/yashturkar/spear`) and `upstream` as the parent repository (`https://github.com/spear-sim/spear.git`).
- Local `main` tracks `origin/main`; after the 2026-06-25 rebase onto `upstream/main`, publishing rewritten `main` to `origin` still requires explicit user approval.
