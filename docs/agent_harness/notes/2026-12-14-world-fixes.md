# World Studio checks, 2026-12-14 UTC

Baseline e8c37506 with existing Studio, capture, documentation and Raanak
changes. Added generated-package ignore rule. No tracked assets removed.
CLI status and resume cover both kinds of jobs. The server and UI match
draft IDs to keep copies independent, including copies of legacy pools.
25 tests passed. Browser check with simulated duplicate rows showed both
copies in Draft state while originals retained preview and publication.

Isolated native test used a small warehouse, private registry and test DB.
Run directory /mnt/share/local/eph/clid-sim-dataset/world-studio/runs/20261214-publication
contains smoke.py, smoke.log, private registry and test-studio. From the repo
root, ran timeout 1200 with PYTHONPATH=examples/flashlight and spear-env Python
on smoke.py. Verified Unreal build, connected survey, RGB-D fusion, private
publication, package hashes and 25 routes proposed. Five validation jobs were
queued in the isolated database only. No production jobs or live approvals.
