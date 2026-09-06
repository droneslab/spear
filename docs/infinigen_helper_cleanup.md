# Existing Infinigen helper cleanup

Check-in provenance, 2026-09-06. This records an already-applied August repair;
no additional assets were deleted during the check-in.

The 31 absent tracked helper meshes (`hoof_parent_temp*` and
`place_cam_overhead`) span `infinigen_189cc130`, `infinigen_1dcacf23` and
`infinigen_indoors_0000`. Their exact path set matches the assets in the historical
fresh reference audit at:

`.control-tower/runs/infinigen_helper_repair_20260808T041354Z/fresh_bad_mesh_reference_audit.json`

That audit reports all 31 absent with zero referencers. The similarly named
`post_bad_mesh_reference_audit.json` is stale pre-repair evidence and must not be
used as proof of repair; see that run's `AUDIT_EVIDENCE_STATUS.json`.

At check-in, all 31 local backup files remain present under the run's
`backups/files/Content/` tree. Previous Git revisions also retain the removed
assets. No new Unreal reference scan, cook or package qualification was run for
these unrelated historical environments. Current source-editor sewer capture
does not depend on these helper meshes.
