import contextlib
import json
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

from examples.flashlight import clid_sim_capture as capture


class ClidSimCapturePlanTests(unittest.TestCase):
    def frame_runtime(self):
        from spear.services.engine_service import EngineService
        engine = EngineService(client=None, config=None)
        engine._frame_state = "idle"
        engine._begin_frame_impl = mock.Mock(return_value=True)
        engine._execute_frame_impl = mock.Mock(return_value=True)
        engine._end_frame_impl = mock.Mock(return_value=True)
        instance = SimpleNamespace(begin_frame=engine.begin_frame, end_frame=engine.end_frame,
                                   close=mock.Mock())
        return engine, instance

    def test_expected_pose_preparation_failure_leaves_capture_frame_healthy(self):
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch("spear.__can_import_unreal__", False), \
                mock.patch("spear.__can_import_spear_ext__", True):
            root = Path(directory)
            failure = RuntimeError("selected exactly 1 poses required, found 0")
            prepare = mock.Mock(side_effect=failure)
            args = SimpleNamespace(
                output=root, matched_beacon_asset=None, beacon_power_curve=None,
                startup_frames=0, warmup_frames=0, custom_quotas={"sewer": 1},
                pilot=False, qa=False, production=False, dry_run=False,
                batch_size=1, max_retries=0, rig=Path("/rig"), editor=Path("/editor"),
                recorded_pose_preparer=prepare, path_collection_manifest={}, incremental_audit=True)
            writer = capture.dataset.DatasetWriter(root)
            engine, instance = self.frame_runtime()
            session = mock.Mock()
            plan = {"existing_counts": {"sewer": 0}, "scenes": [{
                "environment_id": "sewer", "scene_id": "sewer-scene-000001", "candidate_seed": 0}]}
            with mock.patch.object(capture, "build_plan", return_value=plan), \
                    mock.patch.object(capture, "_ensure_writer", return_value=writer), \
                    mock.patch.object(capture, "_make_runtime", return_value=(instance, object(), object())), \
                    mock.patch("render_recorded_path.flashlight_live.get_player_controller"), \
                    mock.patch("render_recorded_path.flashlight_live.apply_live_runtime_render_config"), \
                    mock.patch("render_recorded_path.flashlight_live.scale_scene_light_intensities",
                               return_value=(1, 0)), \
                    mock.patch("stereo_capture_session.StereoCaptureSession", return_value=session), \
                    mock.patch("static_render_settings.StaticRenderSettings"), \
                    mock.patch("sewer_stereo_raw.load_calibration", return_value={}):
                with self.assertRaises(RuntimeError) as raised:
                    capture.capture(args)
            self.assertIs(raised.exception, failure)
            self.assertEqual(engine._frame_state, "request_begin_next_frame")
            self.assertEqual(engine._execute_frame_impl.call_count, 2)
            self.assertEqual(engine._end_frame_impl.call_args_list,
                             [mock.call(single_step=True), mock.call(single_step=True)])
            prepare.assert_called_once()
            session.close.assert_called_once()
            instance.close.assert_called_once()

    def test_pose_preparation_success_returns_record_after_paired_frame(self):
        with mock.patch("spear.__can_import_unreal__", False), \
                mock.patch("spear.__can_import_spear_ext__", True):
            engine, instance = self.frame_runtime()
            record = {"selected": [{"completion_key": "safe"}]}
            prepare = mock.Mock(return_value=record)
            result = capture._prepare_recorded_path_in_frame(instance, None, "sewer", prepare, 1)
            self.assertIs(result, record)
            self.assertEqual(engine._frame_state, "request_begin_next_frame")
            engine._end_frame_impl.assert_called_once_with(single_step=True)

    def test_pose_preparation_retains_primary_error_when_frame_rpc_fails(self):
        with mock.patch("spear.__can_import_unreal__", False), \
                mock.patch("spear.__can_import_spear_ext__", True):
            engine, instance = self.frame_runtime()
            failure = RuntimeError("no safe poses")
            rpc_failure = RuntimeError("rpc::timeout while completing frame")
            engine._execute_frame_impl.side_effect = rpc_failure
            with self.assertRaises(RuntimeError) as raised:
                capture._prepare_recorded_path_in_frame(
                    instance, None, "sewer", mock.Mock(side_effect=failure), 1)
            self.assertIs(raised.exception, failure)
            self.assertIs(raised.exception.__cause__, rpc_failure)
            self.assertEqual(engine._frame_state, "error")
            # EngineService already attempts recovery; do not issue a second
            # end_frame transaction against the poisoned runtime.
            engine._end_frame_impl.assert_called_once_with()

    def test_pose_preparation_does_not_convert_process_cancellation(self):
        for cancellation in (KeyboardInterrupt, SystemExit):
            with self.subTest(cancellation=cancellation.__name__), \
                    mock.patch("spear.__can_import_unreal__", False), \
                    mock.patch("spear.__can_import_spear_ext__", True):
                engine, instance = self.frame_runtime()
                failure = cancellation("cancel requested")
                prepare = mock.Mock(side_effect=failure)
                with self.assertRaises(cancellation) as raised:
                    capture._prepare_recorded_path_in_frame(instance, None, "sewer", prepare, 1)
                self.assertIs(raised.exception, failure)
                prepare.assert_called_once()
                engine._execute_frame_impl.assert_not_called()
                engine._end_frame_impl.assert_not_called()

    def test_outdoor_floor_and_camera_height_do_not_require_ceiling_enclosure(self):
        candidate = {"pose": {"location": {"x": 0, "y": 0, "z": 100},
                              "rotation": {"pitch": 0, "yaw": 0, "roll": 0}}}
        evidence = capture.RecordedPathRuntimeEvidence(object())
        floor = (np.zeros(3), np.array([0., 0., 1.]), {})
        with mock.patch.object(evidence, "_floor", return_value=floor), \
                mock.patch.object(capture, "_interior_evidence", return_value={
                    "accepted": False, "ceiling": {"hit": False}}) as interior:
            self.assertTrue(evidence.check("floor_support", candidate, {})[0])
            self.assertTrue(evidence.check("expected_camera_height", candidate, {})[0])
            interior.assert_not_called()
            self.assertFalse(evidence.check("ceiling_enclosure", candidate, {})[0])
            interior.assert_called_once()

    def test_visibility_trace_channel_uses_reflected_call_not_python_attribute(self):
        class EngineTypes:
            # Deliberately no ConvertToTraceType Python method: this mirrors
            # SPEAR's UnrealObject proxy when reflection metadata is absent.
            def __init__(self): self.calls = []
            def call(self, name, args=None, **kwargs):
                self.calls.append((name, args, kwargs))
                return "TraceTypeQuery7"
        engine_types = EngineTypes()
        game = mock.Mock()
        game.get_unreal_object.return_value = engine_types
        channel, evidence = capture._visibility_trace_channel(game)
        self.assertEqual(channel, "TraceTypeQuery7")
        self.assertEqual(evidence["source"], "UEngineTypes.ConvertToTraceType")
        self.assertEqual(engine_types.calls, [("ConvertToTraceType",
                                               {"CollisionChannel": "ECC_Visibility"},
                                               {"as_value": True})])

    def test_trace_result_requires_return_value_instead_of_silently_looking_clear(self):
        library = mock.Mock()
        library.call.return_value = {"OutHit": {}}
        game = mock.Mock()
        game.get_unreal_object.return_value = library
        with self.assertRaisesRegex(capture.TraceQueryError, "omitted ReturnValue"):
            capture._trace_result(game, "LineTraceSingle", {})

    def test_explicit_nonblocking_sphere_result_does_not_reject_rig(self):
        calibration = {
            "R_left_to_right": np.eye(3).tolist(), "T_left_to_right_m": [-.2, 0, 0],
            "cameras": {eye: {"K": [[100, 0, 50], [0, 100, 50], [0, 0, 1]],
                                "image_size": [100, 100]}
                        for eye in ("flir_left", "flir_right")}}
        candidate = {"pose": {"location": {"x": 0, "y": 0, "z": 100},
                                "rotation": {"pitch": 0, "yaw": 0, "roll": 0}},
                     "route_id": "route"}
        evidence = capture.RecordedPathRuntimeEvidence(object(), calibration=calibration)
        response = {"ReturnValue": True, "OutHit": {"bBlockingHit": False}}
        with mock.patch.object(capture, "_sphere_trace", return_value=response):
            accepted, details = evidence.check("rig_collision_clearance", candidate, {})
        self.assertTrue(accepted)
        self.assertFalse(any(item["hit"] for item in details["sweeps"]))

    def test_runtime_health_probes_real_spear_process_and_client_state(self):
        class Process:
            def __init__(self, running): self.running = running
            def is_running(self): return self.running
            def status(self): return "running" if self.running else "dead"
        dead = Process(False)
        instance = type("Instance", (), {"_process": dead, "_client": None})()
        self.assertFalse(capture.runtime_is_healthy(instance))
        live = Process(True)
        client = mock.Mock()
        client.ping.return_value = "ping"
        instance = type("Instance", (), {"_process": live, "_client": client})()
        self.assertTrue(capture.runtime_is_healthy(instance))
        client.ping.side_effect = RuntimeError("rpc lost")
        self.assertFalse(capture.runtime_is_healthy(instance))

    def test_running_process_without_client_is_unhealthy(self):
        process = mock.Mock()
        process.poll.return_value = None
        instance = type("Instance", (), {"_process": process, "_client": None})()
        self.assertFalse(capture.runtime_is_healthy(instance))

    def test_distorted_near_plane_rays_hit_exact_axial_endpoints_for_both_eyes(self):
        calibration = {
            # Repository calibration values exercise the small nonzero
            # right-eye roll that exposed the former hand-derived sign error.
            "R_left_to_right": [
                [.999888138333105, -.011548903824955482, .009504401148909223],
                [.01128220071661852, .9995539457129878, .027651791200342033],
                [-.009819509547191798, -.02754146746343247, .9995724309934789]],
            "T_left_to_right_m": [-.16477062610704896, 1.7104643245552197e-06,
                                    .0011046270386535614],
            "cameras": {
                "flir_left": {"K": [[915., 0, 961.], [0, 918., 603.], [0, 0, 1]],
                              "D": [-.18, .045, .0012, -.0008, -.006],
                              "image_size": [1920, 1200]},
                "flir_right": {"K": [[908., 0, 956.], [0, 912., 598.], [0, 0, 1]],
                               "D": [-.16, .039, -.001, .0007, -.004],
                               "image_size": [1920, 1200]},
            }}
        pose = {"location": {"x": 10., "y": 20., "z": 100.},
                "rotation": {"pitch": 0., "yaw": 0., "roll": 0.}}
        evidence = capture.RecordedPathRuntimeEvidence(object(), calibration=calibration)
        candidate = {"pose": pose, "route_id": "route"}
        depth = 30.
        from spear.utils import math_utils
        stereo = __import__("examples.flashlight.sewer_stereo_raw",
                            fromlist=["stereo_eye_poses"])
        for eye in ("left", "right"):
            segments = evidence._eye_near_plane_rays(candidate, eye, depth)
            eye_pose = stereo.stereo_eye_poses(pose, calibration)[eye]
            origin = np.array([eye_pose["location"][axis] for axis in "xyz"])
            rotation = math_utils.to_numpy_matrix_from_spear_rotator(eye_pose["rotation"])
            if eye == "right":
                self.assertGreater(abs(float(eye_pose["rotation"]["roll"])), .5)
            camera = calibration["cameras"][f"flir_{eye}"]
            pixels = np.array([[[camera["K"][0][2], camera["K"][1][2]]],
                               [[0., 0.]], [[1919., 0.]],
                               [[0., 1199.]], [[1919., 1199.]]])
            ideal = cv2.undistortPoints(pixels, np.asarray(camera["K"]),
                                        np.asarray(camera["D"])).reshape(-1, 2)
            expected = [origin + depth * (rotation @ np.array([1., x, -y]))
                        for x, y in ideal]
            for (_, endpoint), wanted in zip(segments, expected):
                np.testing.assert_allclose(endpoint, wanted, rtol=0, atol=1e-9)
                self.assertAlmostEqual(np.dot(endpoint - origin, rotation[:, 0]), depth)

            # A collision at the canonical corner endpoint covers the thin
            # fringe missed when right-eye roll used the opposite sign.
            exact_endpoint = expected[-1]
            def endpoint_hit(_game, _start, end):
                if np.allclose(end, exact_endpoint, rtol=0, atol=1e-9):
                    return {"ReturnValue": True, "OutHit": {
                        "ImpactPoint": dict(zip("XYZ", exact_endpoint)),
                        "Normal": {"X": -1, "Y": 0, "Z": 0}}}
                return {"ReturnValue": False}
            with mock.patch.object(capture, "_line_trace", side_effect=endpoint_hit):
                accepted, details = evidence.check(f"{eye}_near_plane", candidate,
                                                   {"near_plane_probe_cm": depth})
            self.assertFalse(accepted)
            self.assertTrue(details["distortion_aware"])

    def test_calibrated_eye_corner_and_beacon_edge_collisions_reject_center_clearance(self):
        calibration = {
            "R_left_to_right": np.eye(3).tolist(), "T_left_to_right_m": [-.1, 0, 0],
            "cameras": {eye: {"K": [[100, 0, 50], [0, 100, 50], [0, 0, 1]],
                                "image_size": [100, 100]}
                        for eye in ("flir_left", "flir_right")}}
        pose = {"location": {"x": 0, "y": 0, "z": 100},
                "rotation": {"pitch": 0, "yaw": 0, "roll": 0}}
        candidate = {"pose": pose, "route_id": "route"}
        game = object()
        evidence = capture.RecordedPathRuntimeEvidence(game, calibration=calibration)

        def corner_hit(_game, start, end):
            delta = np.asarray(end) - np.asarray(start)
            if abs(delta[1]) > 1 or abs(delta[2]) > 1:
                point = np.asarray(start) + delta * .5
                return {"ReturnValue": True, "OutHit": {"ImpactPoint": dict(zip("XYZ", point)),
                                                          "Normal": {"X": 0, "Y": 0, "Z": 1}}}
            return {"ReturnValue": False}
        with mock.patch.object(capture, "_line_trace", side_effect=corner_hit):
            accepted, eye = evidence.check("left_near_plane", candidate, {"near_plane_probe_cm": 30})
            self.assertFalse(accepted)
            self.assertEqual(eye["ray_count"], 5)
            accepted, beam = evidence.check("beacon_footprint_clearance", candidate, {
                "beacon_min_distance_cm": 30, "beacon_footprint_ray_count": 8,
                "beacon_footprint_half_angle_degrees": 30})
            self.assertFalse(accepted)
            self.assertEqual(beam["ray_count"], 9)

    def test_full_rig_clearance_rejects_off_ray_obstacle(self):
        calibration = {
            "R_left_to_right": np.eye(3).tolist(), "T_left_to_right_m": [-.2, 0, 0],
            "cameras": {eye: {"K": [[100, 0, 50], [0, 100, 50], [0, 0, 1]],
                                "image_size": [100, 100]}
                        for eye in ("flir_left", "flir_right")}}
        candidate = {"pose": {"location": {"x": 0, "y": 0, "z": 100},
                                "rotation": {"pitch": 0, "yaw": 0, "roll": 0}},
                     "route_id": "route"}
        evidence = capture.RecordedPathRuntimeEvidence(object(), calibration=calibration)

        calls = []
        def off_ray_hit(_game, start, end, radius):
            calls.append((np.asarray(start), np.asarray(end), radius))
            # A point ten centimetres perpendicular to the middle of the
            # baseline is inside the swept radius but does not lie on a ray.
            if len(calls) == 1:
                midpoint = (np.asarray(start) + np.asarray(end)) / 2
                point = midpoint + np.array([0., 0., 10.])
                return {"ReturnValue": True, "OutHit": {"ImpactPoint": dict(zip("XYZ", point))}}
            return {"ReturnValue": False}

        with mock.patch.object(capture, "_sphere_trace", side_effect=off_ray_hit):
            accepted, details = evidence.check("rig_collision_clearance", candidate, {})
        self.assertFalse(accepted)
        self.assertEqual(details["model"], "calibrated_anchor_capsule_sweeps")
        self.assertAlmostEqual(details["calibrated_baseline_cm"], 20.0)
        self.assertEqual(details["shape_query"], "UKismetSystemLibrary.SphereTraceSingle")
        self.assertEqual(details["sweep_count"], 3)
        self.assertTrue(all(radius == 30 for _, _, radius in calls))

    def test_full_rig_clearance_rejects_between_anchor_obstacle(self):
        calibration = {
            "R_left_to_right": np.eye(3).tolist(), "T_left_to_right_m": [-.8, 0, 0],
            "cameras": {eye: {"K": [[100, 0, 50], [0, 100, 50], [0, 0, 1]],
                                "image_size": [100, 100]}
                        for eye in ("flir_left", "flir_right")}}
        candidate = {"pose": {"location": {"x": 0, "y": 0, "z": 100},
                                "rotation": {"pitch": 0, "yaw": 0, "roll": 0}},
                     "route_id": "route"}
        evidence = capture.RecordedPathRuntimeEvidence(object(), calibration=calibration)

        def between_anchor_hit(_game, start, end, _radius):
            start, end = np.asarray(start), np.asarray(end)
            if np.linalg.norm(end - start) > 70:
                point = start + .5 * (end - start)
                return {"ReturnValue": True, "OutHit": {"ImpactPoint": dict(zip("XYZ", point))}}
            return {"ReturnValue": False}

        with mock.patch.object(capture, "_sphere_trace", side_effect=between_anchor_hit):
            accepted, details = evidence.check(
                "rig_collision_clearance", candidate, {"rig_minimum_clearance_cm": 10})
        self.assertFalse(accepted)
        self.assertTrue(details["sweeps"][0]["hit"])

    def test_descriptor_uses_hit_normals_and_marks_semantics_unavailable(self):
        pose = {"location": {"x": 0, "y": 0, "z": 100},
                "rotation": {"pitch": 0, "yaw": 0, "roll": 0}}
        evidence = capture.RecordedPathRuntimeEvidence(object())
        call = {"index": 0}

        def hit(_game, start, end):
            index = call["index"]
            call["index"] += 1
            point = np.asarray(start) + (np.asarray(end) - np.asarray(start)) * .5
            normal = ({"X": 1, "Y": 0, "Z": 0} if index % 2 == 0 else
                      {"X": 0, "Y": 1, "Z": 0})
            return {"ReturnValue": True, "OutHit": {
                "ImpactPoint": dict(zip("XYZ", point)), "Normal": normal}}

        with mock.patch.object(capture, "_line_trace", side_effect=hit):
            descriptor = evidence.extract({"pose": pose, "route_id": "route"})
        normals = descriptor["surface_normal_variation"]
        self.assertAlmostEqual(normals["value"], .5)
        self.assertEqual(normals["provenance"]["method"], "runtime_hit_normal_angular_variation")
        self.assertIsNone(descriptor["semantic_configuration"]["value"])
        self.assertIn("no supported semantic classifier",
                      descriptor["semantic_configuration"]["unavailable_reason"])

    def test_descriptor_does_not_fabricate_missing_hit_normals(self):
        pose = {"location": {"x": 0, "y": 0, "z": 100},
                "rotation": {"pitch": 0, "yaw": 0, "roll": 0}}
        evidence = capture.RecordedPathRuntimeEvidence(object())

        def point_only_hit(_game, start, end):
            point = np.asarray(start) + (np.asarray(end) - np.asarray(start)) * .5
            return {"ReturnValue": True, "OutHit": {"ImpactPoint": dict(zip("XYZ", point))}}

        with mock.patch.object(capture, "_line_trace", side_effect=point_only_hit):
            descriptor = evidence.extract({"pose": pose, "route_id": "route"})
        normals = descriptor["surface_normal_variation"]
        self.assertIsNone(normals["value"])
        self.assertNotIn("provenance", normals)
        self.assertEqual(normals["unavailable_reason"], "fewer than two runtime hit normals")

    def test_resume_identity_includes_exact_qualified_selection_hashes(self):
        prepared = {"map_path": "/Game/Map", "routes": [{"route_id": "r", "sha256": "source"}],
                    "selection_identity": [{"completion_key": "qualified-a", "pose_sha256": "pose-a",
                                            "route_id": "r", "split": "validation"}]}
        frozen = capture._prepared_path_identity(prepared)
        drifted = {**prepared, "selection_identity": [{**prepared["selection_identity"][0],
                                                         "pose_sha256": "pose-b"}]}
        self.assertNotEqual(frozen, capture._prepared_path_identity(drifted))
        self.assertEqual(frozen["selected_qualified_identities"][0]["completion_key"], "qualified-a")

    def test_recorded_batch_restarts_poisoned_runtime_and_exhausts_bound(self):
        pose = {"location": {"x": 0, "y": 0, "z": 100},
                "rotation": {"pitch": 0, "yaw": 0, "roll": 0}}
        args = type("Args", (), {"output": Path("/tmp/unit-clid-restart"), "batch_size": 1,
                                  "integration_samples": 8, "render_scale": 2,
                                  "max_retries": 1})()
        outcomes = [capture.RuntimeUnhealthyError("poisoned"), {"completed": ["scene"], "audit": {}}]
        with mock.patch.object(capture, "_existing_counts", return_value={"sewer": 0}), \
                mock.patch.object(capture, "capture_custom", side_effect=outcomes) as call:
            result = capture.capture_pose_batch(args, "sewer", [{"pose": pose}],
                                                path_collection_manifest={})
        self.assertEqual(result["runtime_restarts"], 1)
        self.assertEqual(call.call_count, 2)
        with mock.patch.object(capture, "_existing_counts", return_value={"sewer": 0}), \
                mock.patch.object(capture, "capture_custom",
                                  side_effect=capture.RuntimeUnhealthyError("poisoned")):
            with self.assertRaises(capture.RuntimeUnhealthyError):
                capture.capture_pose_batch(args, "sewer", [{"pose": pose}],
                                           path_collection_manifest={})

    def test_incremental_notification_does_not_reconcile_entire_dataset(self):
        with tempfile.TemporaryDirectory() as directory:
            writer = capture.dataset.DatasetWriter(directory)
            writer.manifest["timing"] = {"live_only": 5}
            callback = mock.Mock()
            args = type("Args", (), {"scene_completed_callback": callback,
                                      "incremental_audit": True})()
            with mock.patch.object(writer, "reconcile_scenes") as reconcile:
                capture._notify_scene_completed(args, writer, Path("scene"), 1.0)
            callback.assert_called_once()
            reconcile.assert_not_called()
            self.assertEqual(writer.manifest["timing"], {"live_only": 5})

    def test_make_runtime_converts_launch_failure_to_recoverable_runtime_error(self):
        environment = capture.dataset.EnvironmentSpec.from_id("sewer")
        policy = capture.CapturePolicy()
        fake_config = mock.MagicMock()
        fake_config.SPEAR.INSTANCE.CLIENT_INTERNAL_TIMEOUT_SECONDS = 2
        with mock.patch.dict(sys.modules, {"render_recorded_path": mock.MagicMock()}), \
                mock.patch.object(capture, "REPO", Path("/tmp")), \
                mock.patch("spear.configure_system"), \
                mock.patch("spear.Instance", side_effect=AssertionError("rpc unavailable")):
            replay = sys.modules["render_recorded_path"]
            replay.parse_args.return_value = mock.MagicMock()
            replay.build_config.return_value = fake_config
            with self.assertRaisesRegex(capture.RuntimeUnhealthyError,
                                        "Unreal launch or RPC initialization failed"):
                capture._make_runtime(environment, policy, Path("/tmp/rig"), Path("/tmp/editor"))

    def test_make_runtime_propagates_process_cancellation(self):
        for cancellation in (KeyboardInterrupt, SystemExit):
            with self.subTest(cancellation=cancellation.__name__):
                environment = capture.dataset.EnvironmentSpec.from_id("sewer")
                fake_config = mock.MagicMock()
                fake_config.SPEAR.INSTANCE.CLIENT_INTERNAL_TIMEOUT_SECONDS = 2
                with mock.patch.dict(sys.modules, {"render_recorded_path": mock.MagicMock()}), \
                        mock.patch("spear.configure_system"), \
                        mock.patch("spear.Instance", side_effect=cancellation("cancel requested")):
                    replay = sys.modules["render_recorded_path"]
                    replay.parse_args.return_value = mock.MagicMock()
                    replay.build_config.return_value = fake_config
                    with self.assertRaises(cancellation):
                        capture._make_runtime(environment, capture.CapturePolicy(),
                                              Path("/tmp/rig"), Path("/tmp/editor"))

    def test_scene_cancellation_closes_runtime_without_health_probe_or_retry(self):
        for cancellation in (KeyboardInterrupt, SystemExit):
            with self.subTest(cancellation=cancellation.__name__), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                pose = {"location": {"x": 0, "y": 0, "z": 100},
                        "rotation": {"pitch": 0, "yaw": 0, "roll": 0}}
                args = SimpleNamespace(
                    output=root, matched_beacon_asset=None, beacon_power_curve=None,
                    startup_frames=0, warmup_frames=0, custom_quotas={"sewer": 1},
                    pilot=False, qa=False, production=False, dry_run=False,
                    batch_size=1, max_retries=3, rig=Path("/rig"), editor=Path("/editor"),
                    predetermined_poses={"sewer": [{"pose": pose}]}, incremental_audit=True)
                writer = capture.dataset.DatasetWriter(root)
                instance, session = mock.Mock(), mock.Mock()
                instance.begin_frame.return_value = contextlib.nullcontext()
                instance.end_frame.return_value = contextlib.nullcontext()
                plan = {"existing_counts": {"sewer": 0}, "scenes": [{
                    "environment_id": "sewer", "scene_id": "sewer-scene-000001", "candidate_seed": 0}]}
                with mock.patch.object(capture, "build_plan", return_value=plan), \
                        mock.patch.object(capture, "_ensure_writer", return_value=writer), \
                        mock.patch.object(capture, "_make_runtime", return_value=(instance, object(), object())), \
                        mock.patch.object(capture, "_capture_one_scene",
                                          side_effect=cancellation("cancel requested")) as capture_scene, \
                        mock.patch.object(capture, "runtime_is_healthy") as health, \
                        mock.patch.object(capture.time, "sleep") as sleep, \
                        mock.patch("render_recorded_path.flashlight_live.get_player_controller"), \
                        mock.patch("render_recorded_path.flashlight_live.apply_live_runtime_render_config"), \
                        mock.patch("render_recorded_path.flashlight_live.scale_scene_light_intensities",
                                   return_value=(1, 0)), \
                        mock.patch("stereo_capture_session.StereoCaptureSession", return_value=session), \
                        mock.patch("static_render_settings.StaticRenderSettings"), \
                        mock.patch("sewer_stereo_raw.load_calibration", return_value={}):
                    with self.assertRaises(cancellation):
                        capture.capture(args)
                capture_scene.assert_called_once()
                health.assert_not_called()
                sleep.assert_not_called()
                session.close.assert_called_once()
                instance.close.assert_called_once()

    def test_partial_completion_restart_prepares_only_remaining_without_duplication(self):
        args = type("Args", (), {"output": Path("/tmp/unit-clid-partial-restart"), "batch_size": 2,
                                  "integration_samples": 8, "render_scale": 2,
                                  "max_retries": 1})()
        counts, selected, completed = [], [], []
        records = [{"pose": {}, "completion_key": key} for key in ("a", "b")]
        def prepare(_instance, _game, _environment, *, count):
            counts.append(count)
            pending = [item for item in records if item["completion_key"] not in completed]
            chosen = pending[:count]
            selected.extend(item["completion_key"] for item in chosen)
            return {"selected": chosen}
        calls = 0
        def fake_capture(runtime_args, quotas):
            nonlocal calls
            calls += 1
            remaining = quotas["sewer"] - len(completed)
            prepared = runtime_args.recorded_pose_preparer(None, None, "sewer", count=remaining)
            if calls == 1:
                completed.append(prepared["selected"][0]["completion_key"])
                raise capture.RuntimeUnhealthyError("second scene poisoned runtime")
            completed.extend(item["completion_key"] for item in prepared["selected"])
            return {"completed": list(completed), "audit": {}}
        with mock.patch.object(capture, "_existing_counts", return_value={"sewer": 0}), \
                mock.patch.object(capture, "capture_custom", side_effect=fake_capture) as call:
            result = capture.capture_pose_batch(args, "sewer", [], path_collection_manifest={},
                                                recorded_pose_preparer=prepare, expected_count=2)
        self.assertEqual(call.call_args_list[0].args[1], {"sewer": 2})
        self.assertEqual(call.call_args_list[1].args[1], {"sewer": 2})
        self.assertEqual(counts, [2, 1])
        self.assertEqual(completed, ["a", "b"])
        self.assertEqual(selected, ["a", "b", "b"])
        self.assertEqual(len(completed), len(set(completed)))
        self.assertEqual(result["runtime_restarts"], 1)

    def test_recorded_batch_rejects_reduced_quality(self):
        args = type("Args", (), {"output": Path("/tmp/unit-clid-quality"), "batch_size": 1,
                                  "integration_samples": 4, "render_scale": 2})()
        with self.assertRaisesRegex(ValueError, "full-quality"):
            capture.capture_pose_batch(args, "sewer", [{"pose": {}}], path_collection_manifest={})

    def test_predetermined_batch_entrypoint_uses_cumulative_quota_and_lightweight_records(self):
        pose = {"location": {"x": 0, "y": 0, "z": 100},
                "rotation": {"pitch": 0, "yaw": 0, "roll": 0}}
        args = type("Args", (), {"output": Path("/tmp/unit-clid-batch"), "batch_size": 10})()
        with mock.patch.object(capture, "_existing_counts", return_value={"sewer": 2}), \
                mock.patch.object(capture, "capture_custom", return_value={"completed": []}) as call:
            capture.capture_pose_batch(args, "sewer", [{"pose": pose, "pose_sha256": "a"}],
                                       path_collection_manifest={"selector_version": "v1"})
        self.assertEqual(call.call_args.args[1], {"sewer": 3})
        self.assertEqual(len(args.predetermined_poses["sewer"]), 3)
        self.assertEqual(args.predetermined_poses["sewer"][-1]["pose_sha256"], "a")

    def test_plan_accepts_nested_output_whose_parents_do_not_exist(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "runs" / "new-collection"
            plan = capture.build_plan(root, {"sewer": 1}, capture.CapturePolicy())
        self.assertEqual(plan["requested_scene_count"], 1)
        self.assertGreater(plan["disk_guard"]["free_bytes"], 0)

    def test_navmesh_queries_are_bracketed_by_one_frame_transaction(self):
        class Frame:
            def __init__(self, instance, end=False):
                self.instance = instance
                self.end = end

            def __enter__(self):
                self.instance.in_frame = not self.end

            def __exit__(self, exc_type, exc, tb):
                self.instance.in_frame = False

        class Instance:
            def __init__(self):
                self.in_frame = False
                self.begin_calls = 0
                self.end_calls = 0

            def begin_frame(self):
                self.begin_calls += 1
                return Frame(self)

            def end_frame(self, single_step=False):
                self.end_calls += 1
                self.assert_single_step = single_step
                return Frame(self, end=True)

        class UnrealService:
            def __init__(self, instance):
                self.instance = instance

            def find_actors_by_class(self, uclass):
                if not self.instance.in_frame:
                    raise AssertionError("find_actors_by_class called outside a frame")
                return [object()]

        class NavigationService:
            def __init__(self, instance):
                self.instance = instance

            def get_random_points(self, navigation_data, num_points):
                if not self.instance.in_frame:
                    raise AssertionError("get_random_points called outside a frame")
                return [[0.0, 0.0, 0.0], [100.0, 0.0, 0.0]]

        instance = Instance()
        game = type("Game", (), {})()
        game.unreal_service = UnrealService(instance)
        game.navigation_service = NavigationService(instance)
        poses = capture._navmesh_poses_in_frame(instance, game, "sewer", 1, 0)
        self.assertEqual(len(poses), 1)
        self.assertEqual(instance.begin_calls, 1)
        self.assertEqual(instance.end_calls, 1)
        self.assertTrue(instance.assert_single_step)

    def test_navmesh_sampling_uses_multiple_rounds_and_reports_density(self):
        class UnrealService:
            def find_actors_by_class(self, uclass):
                return [object()]

        class NavigationService:
            def __init__(self):
                self.calls = 0

            def get_random_points(self, navigation_data, num_points):
                self.calls += 1
                return [[0.0, 0.0, 0.0], [100.0, 0.0, 0.0]]

        game = type("Game", (), {})()
        game.unreal_service = UnrealService()
        game.navigation_service = NavigationService()
        diagnostics = {}
        poses = capture._navmesh_poses(game, "sewer", 2, 0, diagnostics)
        self.assertEqual(len(poses), 2)
        self.assertEqual(game.navigation_service.calls, 8)
        self.assertEqual(diagnostics["requested"], 2)
        self.assertEqual(diagnostics["returned"], 8 * 2)
        self.assertEqual(diagnostics["unique"], 2)
        self.assertEqual(diagnostics["spatially_accepted"], 2)
        self.assertEqual(diagnostics["yaw_variant_fallback"], 0)

    def test_navmesh_sampling_rejects_yaw_only_fallback_when_map_is_compact(self):
        class UnrealService:
            def find_actors_by_class(self, uclass):
                return [object()]

        class NavigationService:
            def get_random_points(self, navigation_data, num_points):
                return [[0.0, 0.0, 0.0]]

        game = type("Game", (), {})()
        game.unreal_service = UnrealService()
        game.navigation_service = NavigationService()
        diagnostics = {}
        with self.assertRaisesRegex(RuntimeError, "floor sampler|colliding static-mesh"):
            capture._navmesh_poses(game, "sewer", 2, 0, diagnostics)
        self.assertEqual(diagnostics["navmesh_spatially_accepted"], 0)
        self.assertEqual(diagnostics["yaw_variant_fallback"], 0)

    def test_navmesh_sampler_uses_transient_default_agent_build(self):
        class NavigationSystem:
            class Flag:
                def get(self):
                    return False
            bSupportRebuilding = Flag()

        class SpNavigation:
            def __init__(self):
                self.system = NavigationSystem()
                self.builds = 0
            def GetNavigationSystem(self):
                return self.system
            def Build(self, NavigationSystem):
                self.builds += 1
            def GetNavDataForAgentName(self, NavigationSystem, AgentName):
                return object()

        sp_navigation = SpNavigation()
        class UnrealService:
            def find_actors_by_class(self, uclass):
                return [object()]
        class NavigationService:
            def get_random_points(self, navigation_data, num_points):
                return [[float(index * 100), 0.0, 10.0] for index in range(num_points)]
        game = type("Game", (), {})()
        game.unreal_service = UnrealService()
        game.navigation_service = NavigationService()
        game.get_unreal_object = lambda uclass: sp_navigation
        diagnostics = {}
        poses = capture._navmesh_poses(game, "sewer", 3, 0, diagnostics)
        self.assertEqual(len(poses), 3)
        self.assertEqual(sp_navigation.builds, 1)
        self.assertEqual(diagnostics["navigation_data_source"], "transient_default_agent")
        self.assertEqual(diagnostics["yaw_variant_fallback"], 0)

    def test_world_bounds_floor_trace_lifts_height_and_separates(self):
        class Actor:
            def __init__(self, x):
                self.x = x
            def call(self, function_name, args, as_dict):
                self.assertEqual(function_name, "GetActorBounds")
                return {"Origin": {"X": self.x, "Y": 0.0, "Z": 100.0},
                        "BoxExtent": {"X": 40.0, "Y": 40.0, "Z": 100.0}}
            def assertEqual(self, left, right):
                if left != right:
                    raise AssertionError((left, right))
        class UnrealService:
            def find_actors_by_class(self, uclass, as_unreal_object=False):
                return [Actor(-100.0), Actor(100.0)]
        class Library:
            def call(self, function_name, args, as_dict):
                start = args["Start"]
                end = args["End"]
                if end["Z"] > start["Z"]:
                    return {"ReturnValue": True, "OutHit": {
                        "ImpactPoint": {"X": start["X"], "Y": start["Y"], "Z": start["Z"] + 300.0},
                        "Normal": {"X": 0.0, "Y": 0.0, "Z": -1.0},
                        "Actor": "Ceiling"}}
                if end["Z"] == start["Z"]:
                    # A bounded room: every horizontal direction reaches a
                    # wall at the far endpoint while preserving clearance.
                    return {"ReturnValue": True, "OutHit": {
                        "ImpactPoint": end, "Normal": {"X": 0.0, "Y": 0.0, "Z": 0.0},
                        "Actor": "Wall"}}
                return {"ReturnValue": True, "OutHit": {
                    "ImpactPoint": {"X": start["X"], "Y": start["Y"], "Z": 0.0},
                    "Normal": {"X": 0.0, "Y": 0.0, "Z": 1.0}, "Actor": "Floor"}}
        game = type("Game", (), {})()
        game.unreal_service = UnrealService()
        game.get_unreal_object = lambda uclass: Library()
        diagnostics = {}
        poses = capture._world_bounds_poses(game, "sewer", 2, 4, diagnostics=diagnostics)
        self.assertEqual(len(poses), 2)
        self.assertTrue(all(item["location"]["z"] == 100.0 for item in poses))
        self.assertGreaterEqual(
            abs(poses[0]["location"]["x"] - poses[1]["location"]["x"]),
            capture.POSE_MIN_SEPARATION_CM)
        self.assertEqual(diagnostics["pose_source"], "world_bounds_downward_floor_trace")

    def test_world_bounds_rejects_open_roof_surface(self):
        class Actor:
            def call(self, function_name, args, as_dict):
                return {"Origin": {"X": 0.0, "Y": 0.0, "Z": 100.0},
                        "BoxExtent": {"X": 100.0, "Y": 100.0, "Z": 100.0}}
        class UnrealService:
            def find_actors_by_class(self, uclass, as_unreal_object=False):
                return [Actor()]
        class Library:
            def call(self, function_name, args, as_dict):
                # The downward floor hit exists, but the camera sees open sky.
                if args["End"]["Z"] > args["Start"]["Z"]:
                    return {"ReturnValue": False}
                if args["End"]["Z"] == args["Start"]["Z"]:
                    return {"ReturnValue": False}
                return {"ReturnValue": True, "OutHit": {
                    "ImpactPoint": {"X": args["Start"]["X"], "Y": args["Start"]["Y"], "Z": 0.0},
                    "Normal": {"X": 0.0, "Y": 0.0, "Z": 1.0}}}
        game = type("Game", (), {})()
        game.unreal_service = UnrealService()
        game.get_unreal_object = lambda uclass: Library()
        diagnostics = {}
        with self.assertRaisesRegex(RuntimeError, "floor sampler found 0"):
            capture._world_bounds_poses(game, "museum", 1, 2, diagnostics=diagnostics)
        self.assertEqual(diagnostics["interior_rejections"], 200)

    def test_interior_evidence_records_ceiling_and_horizontal_enclosure(self):
        class Library:
            def call(self, function_name, args, as_dict):
                start, end = args["Start"], args["End"]
                if end["Z"] > start["Z"]:
                    return {"ReturnValue": True, "OutHit": {
                        "ImpactPoint": {"X": start["X"], "Y": start["Y"], "Z": start["Z"] + 250.0},
                        "Normal": {"X": 0.0, "Y": 0.0, "Z": -1.0},
                        "Actor": "CeilingActor"}}
                if end["Z"] == start["Z"]:
                    return {"ReturnValue": True, "OutHit": {
                        "ImpactPoint": end, "Normal": {"X": 0.0, "Y": 0.0, "Z": 0.0},
                        "Actor": "WallActor"}}
                return {"ReturnValue": True, "OutHit": {
                    "ImpactPoint": {"X": start["X"], "Y": start["Y"], "Z": 0.0},
                    "Normal": {"X": 0.0, "Y": 0.0, "Z": 1.0},
                    "Actor": "FloorActor", "PhysicalMaterial": "Concrete"}}
        game = type("Game", (), {})()
        game.get_unreal_object = lambda uclass: Library()
        floor_result = {"ReturnValue": True, "OutHit": {
            "ImpactPoint": {"X": 0.0, "Y": 0.0, "Z": 0.0},
            "Normal": {"X": 0.0, "Y": 0.0, "Z": 1.0},
            "Actor": "FloorActor", "PhysicalMaterial": "Concrete"}}
        evidence = capture._interior_evidence(
            game, np.array([0.0, 0.0, 0.0]), np.array([0.0, 0.0, 1.0]), floor_result)
        self.assertTrue(evidence["accepted"])
        self.assertEqual(evidence["contract"], capture.INTERIOR_EVIDENCE_CONTRACT)
        self.assertEqual(evidence["ceiling"]["distance_cm"], 250.0)
        self.assertEqual(evidence["horizontal"]["hit_count"], 8)
        self.assertEqual(evidence["horizontal"]["opposing_pairs"], 4)
        self.assertEqual(evidence["floor"]["physical_material_identity"], "Concrete")

    def test_pilot_is_exactly_five_and_uses_authoritative_maps(self):
        with tempfile.TemporaryDirectory() as root:
            policy = capture.CapturePolicy()
            plan = capture.build_plan(Path(root), capture.PILOT_QUOTAS, policy)
        self.assertEqual(plan["requested_scene_count"], 5)
        self.assertEqual(plan["quotas"], {"sewer": 2, "museum": 2, "shopping_mall_scene": 1})
        self.assertEqual([item["map_path"] for item in plan["environments"]], [
            "/Game/ASewerage/Maps/Sewerage",
            "/Game/Museum/Maps/Demo",
            "/Game/Shopping_Mall_Scene/Maps/SHOPPING_MALL",
        ])

    def test_qa_quota_is_fifty_with_17_17_16_distribution(self):
        self.assertEqual(capture._quota_plan(pilot=False, qa=True, production=False,
                                             environment=None, limit=None),
                         {"sewer": 17, "museum": 17, "shopping_mall_scene": 16})

    def test_plan_projects_the_declared_schedule_and_guards(self):
        with tempfile.TemporaryDirectory() as root:
            plan = capture.build_plan(Path(root), {"sewer": 1}, capture.CapturePolicy())
        self.assertEqual(plan["schedule"]["pairs_per_scene"], 55)
        self.assertEqual(plan["schedule"]["arrays_per_scene"], 110)
        self.assertEqual(plan["schedule"]["width"], 1920)
        self.assertEqual(plan["schedule"]["height"], 1200)
        self.assertEqual(plan["schedule"]["integration_samples"], 8)
        self.assertEqual(plan["schedule"]["render_scale"], 2)
        self.assertGreater(plan["disk_guard"]["projected_bytes"], 0)

    def test_dry_run_has_no_unreal_side_effect_and_includes_map_command(self):
        with tempfile.TemporaryDirectory() as root:
            args = capture.main([
                "capture", "--pilot", "--dry-run", "--output", root,
                "--editor", "/tmp/UnrealEditor", "--rig", "/tmp/rig",
            ])
        self.assertEqual(args, 0)

    def test_quota_limit_is_bounded_and_ordered(self):
        self.assertEqual(capture._quota_plan(pilot=True, production=False,
                                             environment=None, limit=3),
                         {"sewer": 2, "museum": 1})
        with self.assertRaises(ValueError):
            capture._quota_plan(pilot=True, production=True, environment=None, limit=None)

    def test_phase_gates_require_pilot_before_qa_and_qa_before_production(self):
        with tempfile.TemporaryDirectory() as root_name:
            root = Path(root_name)
            writer = capture._ensure_writer(root, capture.CapturePolicy())
            writer.manifest["scenes"] = [
                {"environment_id": env, "scene_id": f"{env}-scene-{i:06d}",
                 "state": "complete", "path": f"{env}/{env}-scene-{i:06d}"}
                for env, count in capture.PILOT_QUOTAS.items()
                for i in range(1, count + 1)]
            capture._set_manifest_phase(writer, "pilot_complete")
            self.assertEqual(capture._phase_gate(root, "qa", quotas=capture.QA_QUOTAS)["phase"], "qa")
            with self.assertRaisesRegex(RuntimeError, "gated"):
                capture._phase_gate(root, "production", quotas=capture.PRODUCTION_QUOTAS)

    def test_resume_pins_calibration_and_beacon_asset_hash(self):
        with tempfile.TemporaryDirectory() as root_name:
            root = Path(root_name)
            writer = capture._ensure_writer(root, capture.CapturePolicy())
            writer.manifest["calibration"]["source_sha256"] = "0" * 64
            writer._write_manifest()
            with self.assertRaisesRegex(RuntimeError, "calibration SHA256"):
                capture._ensure_writer(root, capture.CapturePolicy())

    def test_config_scoped_writer_uses_exact_environment_targets(self):
        with tempfile.TemporaryDirectory() as root_name:
            writer = capture._ensure_writer(
                Path(root_name), capture.CapturePolicy(),
                environment_targets={"sewer": 3})
        self.assertEqual(
            [(item["environment_id"], item["target_scene_count"])
             for item in writer.manifest["environments"]],
            [("sewer", 3)])

    def test_registry_growth_keeps_legacy_production_and_resume_at_five_hundred(self):
        self.assertEqual(capture.PRODUCTION_QUOTAS,
                         {"sewer": 167, "museum": 167, "shopping_mall_scene": 166})
        self.assertEqual(sum(capture.PRODUCTION_QUOTAS.values()), 500)
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(capture, "_sanitized_calibration", return_value={"source_sha256": "a" * 64}), \
                mock.patch.object(capture, "_resolved_beacon_policy", return_value={}):
            root = Path(directory)
            first = capture._ensure_writer(root, capture.CapturePolicy())
            saved = first.manifest["environments"]
            self.assertEqual([item["environment_id"] for item in saved],
                             ["sewer", "museum", "shopping_mall_scene"])
            resumed = capture._ensure_writer(root, capture.CapturePolicy())
            self.assertEqual(resumed.manifest["environments"], saved)
        with self.assertRaisesRegex(ValueError, "collection config"):
            capture._quota_plan(pilot=True, environment="home_interior", limit=None)

    def test_config_scoped_five_environment_targets_resume_without_expanding(self):
        targets = {"sewer": 331, "cyberpunk_market": 179, "museum": 119,
                   "shopping_mall_scene": 99, "home_interior": 16}
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(capture, "_sanitized_calibration", return_value={"source_sha256": "a" * 64}), \
                mock.patch.object(capture, "_resolved_beacon_policy", return_value={}):
            root = Path(directory)
            first = capture._ensure_writer(root, capture.CapturePolicy(), environment_targets=targets)
            resumed = capture._ensure_writer(root, capture.CapturePolicy(), environment_targets=targets)
            self.assertEqual({item["environment_id"]: item["target_scene_count"]
                              for item in resumed.manifest["environments"]}, targets)
            self.assertEqual(sum(targets.values()), 744)
            with self.assertRaisesRegex(RuntimeError, "identities/maps/targets"):
                capture._ensure_writer(root, capture.CapturePolicy(),
                                       environment_targets={**targets, "home_interior": 17})

    def test_scene_ids_use_maximum_known_final_or_in_progress_id(self):
        with tempfile.TemporaryDirectory() as root_name:
            root = Path(root_name)
            (root / "sewer" / ".sewer-scene-000010.in_progress").mkdir(parents=True)
            plan = capture.build_plan(root, {"sewer": 1}, capture.CapturePolicy())
        self.assertEqual(plan["scenes"][0]["scene_id"], "sewer-scene-000011")

    def test_review_status_is_atomic_and_acceptance_is_explicit(self):
        with tempfile.TemporaryDirectory() as root_name:
            root = Path(root_name)
            writer = capture._ensure_writer(root, capture.CapturePolicy())
            review = {"schema_version": "1.0.0", "state": "review_required",
                      "scenes": [{"key": "sewer/sewer-scene-000001", "status": "pending"}]}
            capture._atomic_text(root / capture.QA_REVIEW_NAME,
                                 json.dumps(review) + "\n")
            updated = capture.update_qa_review(root, "sewer/sewer-scene-000001", "accepted", "looks valid")
            self.assertEqual(updated["state"], "accepted")

    def test_viewer_entrypoint_bootstraps_repo_root_without_pythonpath(self):
        environment = dict(os.environ)
        environment.pop("PYTHONPATH", None)
        result = subprocess.run(
            [sys.executable, str(Path(capture.__file__).resolve()), "viewer",
             "--output", "/tmp/does-not-exist-clid-sim-viewer"],
            cwd="/tmp", env=environment, text=True, capture_output=True, timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("dataset root is not a directory", result.stderr)
        self.assertNotIn("ModuleNotFoundError", result.stderr)


if __name__ == "__main__":
    unittest.main()
