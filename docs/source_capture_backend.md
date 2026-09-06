# Source-engine capture backend

The capture plugin now targets the patched UE **5.5.4 source build**. Apply and
build the version-pinned patch in `editor/ue5.5.4-patches` before building the
project plugin. A stock launcher editor is not an interchangeable backend.
See that directory's README for patch application and build instructions.

The backend supports exact FP16 scene-color readback, renderer-current
pre-exposure joins, ordered transaction identities, pitched/shared-target
staging, and calibrated off-axis projection readback. The generated camera
Blueprint has the dedicated RAW component; regenerate it with
`editor/create_asset_bp_camera_sensor.py` when changing that component contract.

There are separate capture domains:

- Strict CLID isolation disables temporal lighting state and is not equivalent
  to a realistic Lumen view.
- Lumen scene-linear capture keeps GI/reflection history while returning
  pre-tonemap linear color. It is not native sensor RAW or history-free data.

World-pause and completed-view projection methods support stereo/static
workflows. Python shutdown now has bounded graceful/terminate/kill handling
for the process owned by the instance; it does not kill unrelated processes.

Verification at the backend checkpoint: 12 renderer-contract tests and 5
shutdown tests pass. Source-engine stereo smoke evidence is recorded in
`docs/teach_stereo_capture_workflows.md`; a three-pose render produced six
native-sized stereo images whose exported ROS2 payloads recomputed exactly.
This does **not** establish static dark-state stability or hardware radiometry.

The user still owes controlled matte/white-wall RAW captures for the real
60-degree beacon. The known 3400 lux at 1 m center reading constrains center
intensity, not the full beam profile or camera response. No hardware-accuracy
claim follows from these engine changes. Workflow integration and broader
runtime qualification are tracked separately from this backend checkpoint.
