import copy
import json
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "python"), str(ROOT / "examples/flashlight")]
import sewer_stereo_raw as stereo
import sewer_stereo_chart as stereo_chart
import render_sewer_static_stereo_raw as runner
from spear.utils import math_utils


class SewerStereoRawTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rig = "/home/yashturkar/Downloads/camera-rig_20260816_145419"
        cls.calibration = stereo.load_calibration(cls.rig)

    def test_measured_asymmetric_intrinsics_drive_off_axis_projection(self):
        left = self.calibration["cameras"]["flir_left"]
        right = self.calibration["cameras"]["flir_right"]
        self.assertNotEqual(left["K"], right["K"])
        wl = stereo.lens_warp(left)
        wr = stereo.lens_warp(right)
        pl = stereo.unreal_projection_matrix(wl["K"], wl["width"], wl["height"])
        pr = stereo.unreal_projection_matrix(wr["K"], wr["width"], wr["height"])
        self.assertFalse(np.array_equal(pl, pr))
        self.assertNotEqual(pl[2, 0], 0.0)  # principal point is not silently centered
        self.assertEqual(pl[2, 3], 1.0)
        # Exercise UE's independent NDC-to-raster equation, not a second copy
        # of the configured-matrix comparison.
        x, y = stereo.ue_ndc_to_pixel(pl[2, 0], pl[2, 1], wl["width"], wl["height"])
        self.assertAlmostEqual(x, wl["K"][0, 2], places=9)
        self.assertAlmostEqual(y, wl["K"][1, 2], places=9)

    def test_root_to_secondary_transform_convention(self):
        pose = {"location": {"x": 10., "y": 20., "z": 30.},
                "rotation": {"pitch": 0., "yaw": 0., "roll": 0.}}
        rig = stereo.stereo_eye_poses(pose, self.calibration)
        r = np.asarray(self.calibration["R_left_to_right"])
        t = np.asarray(self.calibration["T_left_to_right_m"])
        self.assertTrue(np.allclose(rig["right_center_in_left_cv_m"], -r.T @ t))
        self.assertTrue(np.allclose(rig["right_rotation_in_left_cv"], r.T))
        self.assertAlmostEqual(rig["baseline_m"], np.linalg.norm(t), places=10)
        left = np.array([rig["left"]["location"][k] for k in "xyz"])
        right = np.array([rig["right"]["location"][k] for k in "xyz"])
        midpoint = np.array([rig["light"]["location"][k] for k in "xyz"])
        self.assertTrue(np.allclose(midpoint, (left + right) / 2))
        self.assertEqual(rig["light"]["rotation"], pose["rotation"])

    def test_nonzero_unreal_rotator_uses_established_roll_pitch_signs(self):
        pose = {"location": {"x": -1700.372, "y": -1742.771, "z": 695.182},
                "rotation": {"pitch": -40.5269, "yaw": -121.9469, "roll": 7.25}}
        rig = stereo.stereo_eye_poses(pose, self.calibration)
        left_r = np.asarray(math_utils.to_numpy_matrix_from_spear_rotator(pose["rotation"]))
        r = np.asarray(self.calibration["R_left_to_right"])
        t = np.asarray(self.calibration["T_left_to_right_m"])
        expected_center = np.array([pose["location"][key] for key in "xyz"]) + left_r @ (
            stereo.CV_FROM_UE.T @ (-r.T @ t) * 100)
        expected_rotation = math_utils.to_spear_rotator_from_numpy_matrix(
            left_r @ stereo.CV_FROM_UE.T @ r.T @ stereo.CV_FROM_UE)
        self.assertTrue(np.allclose([rig["right"]["location"][key] for key in "xyz"], expected_center))
        self.assertTrue(np.allclose([rig["right"]["rotation"][key] for key in ("pitch", "yaw", "roll")],
                                    [expected_rotation[key.title()] for key in ("pitch", "yaw", "roll")]))

    def test_lens_maps_cover_native_target_and_are_calibration_sensitive(self):
        left = stereo.lens_warp(self.calibration["cameras"]["flir_left"])
        self.assertEqual(left["map_x"].shape, (stereo.HEIGHT, stereo.WIDTH))
        self.assertGreaterEqual(left["map_x"].min(), 0)
        self.assertLess(left["map_x"].max(), left["width"])
        changed = copy.deepcopy(self.calibration["cameras"]["flir_left"])
        changed["D"][0] += .02
        self.assertNotEqual(left["map_sha256"], stereo.lens_warp(changed)["map_sha256"])

    def test_rggb_round_clip_and_exposure_scaling(self):
        rgb = np.zeros((stereo.HEIGHT, stereo.WIDTH, 3), dtype=np.float32)
        rgb[..., 0], rgb[..., 1], rgb[..., 2] = .25, .5, 1.
        raw_4 = stereo.rggb_from_linear(rgb, 4000)
        self.assertEqual(int(raw_4[0, 0]), 1024)
        self.assertEqual(int(raw_4[0, 1]), 2048)
        self.assertEqual(int(raw_4[1, 0]), 2048)
        self.assertEqual(int(raw_4[1, 1]), 4096)
        raw_8 = stereo.rggb_from_linear(rgb, 8000)
        self.assertTrue(np.array_equal(raw_8, raw_4 * 2))
        rgb[0, 0, 0] = 100
        self.assertEqual(int(stereo.rggb_from_linear(rgb, 16000)[0, 0]), 65535)

    def test_parent_audit_detects_raw_and_parent_tampering(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            rgb = np.full((stereo.HEIGHT, stereo.WIDTH, 3), .01, dtype=np.float32)
            provenance = {"location": "x", "power_percent": 10, "transaction_identity": 1,
                          "dataset_name": "test_x", "eye": "left"}
            record = stereo.export_parent(root, "test", "x", 10, "left", rgb, provenance)
            self.assertEqual(stereo.audit_parent_record(root, record)["raw_checked"], 5)
            raw = root / record["outputs"][0]["raw"]
            altered = np.load(raw)
            altered[0, 0] += 1
            np.save(raw, altered)
            with self.assertRaisesRegex(ValueError, "RAW hash mismatch"):
                stereo.audit_parent_record(root, record)

            # Restore child then tamper with the shared FP16 parent.
            metadata = json.loads((root / record["outputs"][0]["metadata"]).read_text())
            np.save(raw, stereo.rggb_from_linear(rgb.astype("<f2"), metadata["capture"]["exposure_us"]))
            metadata["raw"]["sha256"] = stereo.sha256_file(raw)
            (root / record["outputs"][0]["metadata"]).write_text(json.dumps(metadata))
            record["outputs"][0]["metadata_sha256"] = stereo.sha256_file(
                root / record["outputs"][0]["metadata"])
            parent = root / record["parent"]
            parent_data = np.load(parent)
            parent_data[0, 0, 0] += .01
            np.save(parent, parent_data)
            with self.assertRaisesRegex(ValueError, "Parent hash mismatch"):
                stereo.audit_parent_record(root, record)

    def test_nonlinear_power_roundtrips_metadata_and_audit(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            curve=stereo.beacon_power_response.from_training_fractions(
                [[0,.25,.35,.45,.55,.64,.72,.8,.88,.94,1]],'a'*64)
            response=dict(curve=curve,source_sha256='b'*64)
            provenance=dict(location='x',power_percent=50,transaction_identity=1,
                dataset_name='test_x',eye='left',power_response=response)
            rgb=np.full((stereo.HEIGHT,stereo.WIDTH,3),.01,np.float32)
            record=stereo.export_parent(root,'test','x',50,'left',rgb,provenance)
            self.assertEqual(stereo.audit_parent_record(root,record)['raw_checked'],5)
            metadata=json.loads((root/record['outputs'][0]['metadata']).read_text())
            self.assertEqual(metadata['light']['intensity_cd'],2176)
            self.assertEqual(metadata['light']['power_response'],response)

    def test_parent_audit_detects_original_and_nested_metadata_tampering(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            rgb = np.full((stereo.HEIGHT, stereo.WIDTH, 3), .01, dtype=np.float32)
            provenance = {"location": "x", "power_percent": 10, "transaction_identity": 4,
                          "dataset_name": "test_x", "eye": "left"}
            record = stereo.export_parent(root, "test", "x", 10, "left", rgb, provenance)
            original = root / record["renderer_original"]
            data = np.load(original)
            data[0, 0, 0] += 1
            np.save(original, data)
            with self.assertRaisesRegex(ValueError, "Renderer original hash mismatch"):
                stereo.audit_parent_record(root, record)
            record["renderer_original_sha256"] = stereo.sha256_file(original)
            metadata_path = root / record["outputs"][0]["metadata"]
            metadata = json.loads(metadata_path.read_text())
            metadata["renderer_original"]["sha256"] = record["renderer_original_sha256"]
            metadata["camera"]["gain_db"] = 99
            metadata_path.write_text(json.dumps(metadata))
            record["outputs"][0]["metadata_sha256"] = stereo.sha256_file(metadata_path)
            with self.assertRaisesRegex(ValueError, "Camera metadata mismatch"):
                stereo.audit_parent_record(root, record)

    def test_uint16_browser_previews_and_real_selectors(self):
        raw = np.zeros((stereo.HEIGHT, stereo.WIDTH), dtype=np.uint16)
        raw[::2, ::2] = 4000
        self.assertTrue(stereo._preview_png(raw).startswith(b"\x89PNG"))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "manifest.json").write_text(json.dumps({
                "dataset_name": "test", "locations": [{"id": "x", "label": "X"}],
                "light_levels_percent": [0]}))
            with mock.patch.object(stereo.np, "load", return_value=raw):
                page_path = stereo.write_browser(root)
            page = page_path.read_text()
            self.assertIn('id="location"', page)
            self.assertIn('id="power"', page)
            self.assertIn('id="exposure"', page)
            self.assertNotIn("data:image", page)
            self.assertEqual(len(list((root / "previews_v2").glob("*.png"))), 20)

    def test_exact_parent_matrix_rejects_duplicate_missing_and_extra(self):
        records = [{"capture_provenance": {"location": location,
                    "power_percent": power, "eye": eye}}
                   for location in ("a", "b", "c", "d", "e")
                   for power in stereo.LIGHT_LEVELS for eye in ("left", "right")]
        self.assertEqual(len(stereo.validate_parent_key_matrix(
            records, ["a", "b", "c", "d", "e"])), 110)
        for mutation in (records[:-1], records + [records[0]],
                         records + [{"capture_provenance": {
                             "location": "extra", "power_percent": 0, "eye": "left"}}]):
            with self.assertRaisesRegex(ValueError, "duplicate, missing, or extra"):
                stereo.validate_parent_key_matrix(mutation, ["a", "b", "c", "d", "e"])

    def test_preflight_binding_changes_for_every_capture_input(self):
        values = [character * 64 for character in "abcde"]
        baseline = stereo.preflight_binding_sha256(*values)
        for index in range(5):
            changed = list(values)
            changed[index] = "f" * 64
            self.assertNotEqual(stereo.preflight_binding_sha256(*changed), baseline)

    def test_product_pose_manifest_uses_experimenter_selection(self):
        manifest = json.loads((ROOT / "examples/flashlight/sewer_static_pose_manifest.json").read_text())
        self.assertEqual({item["id"]: item["authored_camera"] for item in manifest["locations"]},
                         {"corridor": "Camera01", "near-wall": "Camera12",
                          "reflective-water": "Camera9", "clutter-pipes": "Camera8",
                          "larger-chamber": "Camera7"})
        source = (ROOT / "examples/flashlight/render_sewer_static_stereo_raw.py").read_text()
        self.assertIn('"map_path": "/Game/ASewerage/Maps/Sewerage"', source)

    def test_chart_predictions_are_asymmetric_and_use_calibrated_rt(self):
        warps = {eye: stereo.lens_warp(self.calibration["cameras"][f"flir_{eye}"])
                 for eye in ("left", "right")}
        projected = stereo_chart.expected_pixels(self.calibration, warps)
        self.assertEqual(projected["left"].shape, (5, 2))
        self.assertFalse(np.allclose(projected["left"], projected["right"]))
        self.assertGreater(np.ptp(projected["left"][:, 0]), 100)
        self.assertGreater(np.ptp(projected["left"][:, 1]), 100)

    def test_unpaused_warmup_omits_only_pause_acceptance(self):
        warp = {"width": 4, "height": 2, "K": np.array([[2., 0, 1.], [0, 2., 1.], [0, 0, 1.]])}
        matrix = stereo.unreal_projection_matrix(warp["K"], 4, 2)
        def runtime(_component, names):
            values = {"GetRuntimeCalibratedOffAxisProjectionValid": True,
                      "GetRuntimeCaptureWorldPaused": False,
                      "GetRuntimeCaptureWorldTimeSeconds": 3.0,
                      "GetRuntimeEffectiveProjectionMatrixCsv": ",".join(map(str, matrix.ravel())),
                      "GetRuntimeEffectiveProjectionWidth": 4,
                      "GetRuntimeEffectiveProjectionHeight": 2}
            return {"state": "verified", "actual": values[names[0]]}
        evidence_values = {"capture_transaction_identity": 1, "engine_frame_identity": 2}
        with mock.patch.object(runner.lumen, "collect_evidence", return_value={}), \
                mock.patch.object(runner.lumen, "validate_evidence", return_value=evidence_values), \
                mock.patch.object(runner.orbit, "read_runtime_method", side_effect=runtime):
            runner._capture_evidence(object(), warp, require_paused=False)
            with self.assertRaisesRegex(ValueError, "frozen-world"):
                runner._capture_evidence(object(), warp, require_paused=True)

    def test_cpp_projection_pause_contract_present(self):
        header = (ROOT / "cpp/unreal_plugins/SpUnrealTypes/Source/SpUnrealTypes/SpSceneCaptureComponent2D.h").read_text()
        source = (ROOT / "cpp/unreal_plugins/SpUnrealTypes/Source/SpUnrealTypes/SpSceneCaptureComponent2D.cpp").read_text()
        self.assertIn("ConfigureCalibratedOffAxisProjection", header)
        self.assertIn("bUseCustomProjectionMatrix = true", source)
        self.assertIn("UGameplayStatics::SetGamePaused", source)
        self.assertIn("GetRuntimeCaptureWorldTimeSeconds", source)
        post_update = source[source.index("postUpdatePreExposure_RenderThread("):]
        self.assertIn("observeEffectiveProjection_RenderThread(view)", post_update)
        self.assertIn("GetRuntimeEffectiveProjectionMatrixCsv", header)


if __name__ == "__main__":
    unittest.main()
