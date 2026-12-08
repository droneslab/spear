# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"examples"/"flashlight"))
import generate_camera_route as route
import clid_path_collection
import stereo_sequence_io
import clid_sim_capture
import spear


class Navigation:
    def bounds(self):
        return [(np.array([0.0, 0.0, 30.0]), np.array([500.0, 500.0, 30.0]))]

    def project(self, point):
        return np.array([point[0], point[1], point[0]/10.0])

    def path(self, start, end):
        return [start, end]

    def camera_point(self, point, height):
        return np.asarray(point) + np.array([0.0, 0.0, height])

    def clear(self, start, end):
        return True


class GenerateCameraRouteTests(unittest.TestCase):
    def runtime_query(self):
        query = route.RuntimeNavigation.__new__(route.RuntimeNavigation)
        query.nav = object.__new__(spear.UnrealObject)
        object.__setattr__(query.nav, "uobject", 0x1234)
        query.library = mock.Mock()
        query.game = mock.Mock()
        query.capture = clid_sim_capture
        query._query = lambda operation: operation()
        return query

    def test_project_serializes_navigation_and_null_class_as_typed_pointers(self):
        query = self.runtime_query()
        query.library.call.return_value = {"ReturnValue": True,
                                            "ProjectedLocation": {"X": 1., "Y": 2., "Z": 3.}}
        np.testing.assert_array_equal(query.project(np.zeros(3)), [1., 2., 3.])
        called = query.library.call.call_args
        self.assertEqual(called.args, ("K2_ProjectPointToNavigation",))
        serialized = spear.to_json_strings(objs=called.kwargs["args"])
        # Exercise the actual SDK wire encoder: plain integer zero becomes
        # "0", which triggers the native pointer parser's interactive assert.
        self.assertTrue(serialized["FilterClass"].startswith("0x"))
        self.assertEqual(int(serialized["FilterClass"], 16), 0)
        self.assertEqual(int(serialized["NavData"], 16), 0x1234)

    def test_path_uses_same_typed_nav_context_and_handles_null_result(self):
        query = self.runtime_query()
        query.library.call.return_value = 0
        self.assertIsNone(query.path(np.zeros(3), np.ones(3)))
        serialized = spear.to_json_strings(objs=query.library.call.call_args.kwargs["args"])
        self.assertTrue(serialized["FilterClass"].startswith("0x"))
        self.assertEqual(int(serialized["FilterClass"], 16), 0)
        self.assertEqual(int(serialized["PathfindingContext"], 16), 0x1234)
        query.game.get_unreal_object.assert_not_called()

    def test_query_completes_healthy_frame_before_raising_planning_failure(self):
        from spear.services.engine_service import EngineService
        engine = EngineService(client=None, config=None)
        engine._frame_state = "idle"
        engine._begin_frame_impl = mock.Mock(return_value=True)
        engine._execute_frame_impl = mock.Mock(return_value=True)
        engine._end_frame_impl = mock.Mock(return_value=True)
        query = route.RuntimeNavigation.__new__(route.RuntimeNavigation)
        query.instance = SimpleNamespace(begin_frame=engine.begin_frame, end_frame=engine.end_frame)
        query.game = object()
        query.capture = clid_sim_capture
        query._check_deadline = mock.Mock()
        failure = ValueError("navigation unavailable")
        operation = mock.Mock(side_effect=failure)
        with mock.patch("spear.__can_import_unreal__", False), \
                mock.patch("spear.__can_import_spear_ext__", True):
            with self.assertRaises(ValueError) as raised:
                query._query(operation)
        self.assertIs(raised.exception, failure)
        self.assertEqual(engine._frame_state, "request_begin_next_frame")
        engine._end_frame_impl.assert_called_once_with(single_step=True)

    def generate(self, query=None, **kwargs):
        return route.generate_document(query or Navigation(), "museum", "/Game/Museum/Maps/Demo", **kwargs)

    def test_seeded_route_is_bounded_and_preserves_multilevel_elevation(self):
        first = self.generate(length_m=3.0, speed_mps=0.5, seed=42)
        second = self.generate(length_m=3.0, speed_mps=0.5, seed=42)
        self.assertEqual(first["samples"], second["samples"])
        self.assertAlmostEqual(first["summary"]["duration_seconds"], 6.0)
        points = [sample["camera"]["camera_location"] for sample in first["samples"]]
        for point in points:
            self.assertAlmostEqual(point["Z"], point["X"]/10.0 + 100.0)
        self.assertGreater(len(points), 2)

    def test_route_can_be_replayed_without_unreal(self):
        document = self.generate(length_m=1.0)
        route.path_recording.validate_recorded_path(document)
        replay = stereo_sequence_io.sample_teach_path(document, 10.0)
        self.assertGreaterEqual(len(replay), 20)
        self.assertAlmostEqual(replay[-1]["time_seconds"], 2.0)
        self.assertEqual(replay[-1]["pose"]["location"]["z"],
                         document["samples"][-1]["camera"]["camera_location"]["Z"])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"generated.json"
            path.write_text(json.dumps(document))
            static = clid_path_collection.load_recorded_path(
                path, environment_id="museum", expected_map_path="/Game/Museum/Maps/Demo")
            self.assertEqual(len(static.samples), len(document["samples"]))

    def test_disconnected_partial_or_null_paths_exhaust_budget(self):
        for failed_path in (None, [], [np.zeros(3)]):
            with self.subTest(path=failed_path):
                query = Navigation()
                query.path = mock.Mock(return_value=failed_path)
                with self.assertRaisesRegex(RuntimeError, "teach a route"):
                    self.generate(query, max_attempts=4)
                self.assertLessEqual(query.path.call_count, 3)

    def test_obstacles_reject_the_entire_candidate_segment(self):
        query = Navigation()
        query.clear = lambda start, end: np.array_equal(start, end)
        with self.assertRaisesRegex(RuntimeError, "clearance"):
            self.generate(query, max_attempts=4)

    def test_missing_navigation_projection_does_not_create_a_route(self):
        query = Navigation()
        query.project = lambda point: None
        with self.assertRaisesRegex(RuntimeError, "projection"):
            self.generate(query, max_attempts=3)

    def test_cancellation_propagates_without_retry(self):
        query = Navigation()
        query.project = mock.Mock(side_effect=KeyboardInterrupt())
        with self.assertRaises(KeyboardInterrupt):
            self.generate(query)
        query.project.assert_called_once()

    def test_trace_hit_without_metadata_is_never_treated_as_clear(self):
        query = route.RuntimeNavigation.__new__(route.RuntimeNavigation)
        query.capture = mock.Mock()
        query.capture._sphere_trace.return_value = {"ReturnValue": True}
        query.capture._trace_blocks.return_value = False
        query.game, query.radius_cm = object(), 45.0
        query._query = lambda operation: operation()
        self.assertFalse(query.clear(np.zeros(3), np.ones(3)))

    def test_invalid_configuration_rejected_before_queries(self):
        for kwargs in ({"length_m": 0}, {"speed_mps": float("nan")},
                       {"camera_height_m": -1}, {"max_attempts": 1}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.generate(**kwargs)


if __name__ == "__main__":
    unittest.main()
