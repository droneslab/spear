import copy
import sys
import unittest
import hashlib
import json
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "python"), str(ROOT / "examples/flashlight")]
import render_lumen_raw_path as lumen
import inspect_lumen_raw_path as inspector
import numpy as np


def valid_evidence():
    values = {k: v for k, v in lumen.orbit.PRODUCTION_RAW_GENERATED_COMPONENT_CONTRACT.items()
              if k != "long_name"}
    values.update(width=1920, height=1280, configuration_valid=False,
        lumen_configuration_valid=True, lumen_view_observed=True,
        always_persist_rendering_state=True, post_process_blend_weight=1.,
        temporal_state_disabled=False, post_process_configuration_intent_valid=False,
        pre_exposure_disabled=True, manual_exposure_configured=True,
        camera_cut_applied=False, capture_pre_exposure=1., capture_exposure_scale=1.,
        row_pitch_bytes=15360, mapped_buffer_height=1280, engine_frame_identity=100,
        capture_serial=42, capture_transaction_identity=42,
        orientation="unverified_requires_packaged_asymmetric_chart")
    return {"contract_version": lumen.VERSION, "readbacks": {
        key: {"method": method, "state": "verified", "actual": values[key]}
        for key, method in lumen.METHODS.items()}}


class LumenRawContractTests(unittest.TestCase):
    def test_separate_lumen_contract_passes(self):
        values = lumen.validate_evidence(valid_evidence(), 1920, 1280, 63.)
        self.assertFalse(values["configuration_valid"])
        self.assertTrue(values["lumen_configuration_valid"])
        for method in ("ConfigureLumenRawLinearCapture", "GetRuntimeLumenRawConfigurationValid",
                       "GetRuntimeLumenRawViewObserved"):
            self.assertTrue(lumen.orbit.flashlight_profiles.has_proven_ue55_reflected_signature(method, {}))

    def test_strict_validator_rejects_lumen_contract(self):
        with self.assertRaises(ValueError):
            lumen.orbit.validate_clid_raw_runtime_evidence(valid_evidence(), 1920, 1280)

    def test_all_critical_runtime_settings_fail_closed(self):
        for key, value in {
            "lumen_view_observed": False, "lumen_configuration_valid": False,
            "always_persist_rendering_state": False, "temporal_state_disabled": True,
            "configuration_valid": True, "capture_pre_exposure": 2.,
            "capture_exposure_scale": .5, "post_process_blend_weight": 0.,
            "srgb": True, "target_gamma": 2.2, "channel_data_type": "UInt8",
            "row_pitch_bytes": 15359, "mapped_buffer_height": 1279,
            "engine_frame_identity": -1, "capture_serial": True,
            "camera_cut_applied": True, "width": 888,
        }.items():
            with self.subTest(key=key):
                evidence = valid_evidence()
                evidence["readbacks"][key]["actual"] = value
                with self.assertRaises(ValueError):
                    lumen.validate_evidence(evidence, 1920, 1280, 63.)

    def test_getter_provenance_and_missing_evidence_rejected(self):
        for transform in (
            lambda e: e["readbacks"].pop("lumen_view_observed"),
            lambda e: e["readbacks"]["lumen_view_observed"].update(state="requested"),
            lambda e: e["readbacks"]["lumen_view_observed"].update(method="NotTheGetter"),
            lambda e: e.update(contract_version="spear.clid_raw_runtime_evidence.v1"),
        ):
            evidence = copy.deepcopy(valid_evidence())
            transform(evidence)
            with self.assertRaises(ValueError):
                lumen.validate_evidence(evidence, 1920, 1280, 63.)

    def test_cpp_mode_is_explicit_and_strict_remains_history_free(self):
        source = (ROOT / "cpp/unreal_plugins/SpUnrealTypes/Source/SpUnrealTypes/SpSceneCaptureComponent2D.cpp").read_text()
        strict = source.split("void USpSceneCaptureComponent2D::ConfigureCLIDRawLinearCapture()", 1)[1].split(
            "void USpSceneCaptureComponent2D::ConfigureLumenRawLinearCapture()", 1)[0]
        self.assertIn("bAlwaysPersistRenderingState = false;", strict)
        self.assertIn("lumen_raw_linear_capture_configured_ = false;", strict)
        self.assertIn("PostProcessBlendWeight = 0.0f;", strict)
        self.assertIn("bCameraCutThisFrame = !lumen_raw_linear_capture_configured_;", source)
        self.assertIn("getComponent()->observeLumenRawView_RenderThread(view);", source)

    def test_independent_inspector_recomputes_mosaic_and_rejects_tampering(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            raw = root / "frames/raw_bayer/frame_0000.bayer16le"
            fp = root / "frames/linear_rgba/frame_0000.npy"
            raw.parent.mkdir(parents=True)
            fp.parent.mkdir(parents=True)
            rgba = np.ones((2, 2, 4), dtype="<f2")
            packed = lumen.orbit.pack_scene_linear_rgb_to_rggb16le(rgba, 4096.)
            raw.write_bytes(packed["payload"])
            np.save(fp, rgba)
            sample = {"camera": {"camera_location": {"x": 0, "y": 0, "z": 0},
                       "camera_rotation": {"pitch": 0, "yaw": 0, "roll": 0}}, "index": 0}
            source = json.dumps({"samples": [sample]}).encode()
            (root / "source_path.json").write_bytes(source)
            evidence = valid_evidence()
            for key in ("width", "height"):
                evidence["readbacks"][key]["actual"] = 2
            frame = {"index": 0, "sample": sample, "capture_runtime_evidence": evidence,
                "optics": {key: {"translation_verdict": "pass", "rotation_verdict": "pass"}
                    for key in ("requested_to_actual_camera_transform_delta",
                                "requested_to_actual_light_transform_delta", "camera_to_light_transform_delta")},
                "bayer": {"path": str(raw.relative_to(root)), "sha256": packed["sha256"],
                    "size_bytes": 8, "saturation_count": 0, "negative_input_count": 0},
                "linear_rgba": {"path": str(fp.relative_to(root)),
                    "sha256": hashlib.sha256(fp.read_bytes()).hexdigest()},
                "bayer_policy": lumen.orbit.make_synthetic_bayer_policy(4096.)}
            frame["optics"].update(camera={"requested_transform": {
                "location": sample["camera"]["camera_location"],
                "rotation": sample["camera"]["camera_rotation"]}},
                spotlight_cone={"verdict": "pass", "actual_outer_full_angle_degrees": 60.})
            metadata = {"contract_version": lumen.VERSION, "status": "complete",
                "source_path_sha256": hashlib.sha256(source).hexdigest(),
                "frame_count_requested": 1, "frames": [frame], "fps": 30., "limitations": [],
                "camera_model": {"width": 2, "height": 2, "unreal_fov_degrees": 63.},
                "arguments": {"fixed_gain": 4096.}}
            def save():
                (root / "metadata.json").write_text(json.dumps(metadata))
                raw.with_suffix(".bayer16le.json").write_text(json.dumps(frame))
            save()
            self.assertEqual(inspector.validate_capture(root)["verdict"], "pass")
            # Even if an attacker updates the Bayer hash and matching sidecar,
            # recomputing the exact fixed-gain mosaic catches pixel alteration.
            raw.write_bytes(b"\0" * 8)
            frame["bayer"]["sha256"] = hashlib.sha256(raw.read_bytes()).hexdigest()
            save()
            with self.assertRaisesRegex(ValueError, "exact fixed-gain mosaic"):
                inspector.validate_capture(root)


if __name__ == "__main__":
    unittest.main()
