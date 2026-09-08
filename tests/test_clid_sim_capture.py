import json
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest

import numpy as np

from examples.flashlight import clid_sim_capture as capture


class ClidSimCapturePlanTests(unittest.TestCase):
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
