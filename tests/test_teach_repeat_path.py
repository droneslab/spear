import importlib.util
import io
import json
import math
import os
import sys
import tempfile
import unittest
import uuid
from contextlib import redirect_stderr
from unittest import mock

import numpy as np


ROOT_DIR = os.path.realpath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT_DIR, "python"))
sys.path.insert(0, os.path.join(ROOT_DIR, "examples", "flashlight"))

PATH_RECORDING_FILE = os.path.join(ROOT_DIR, "examples", "flashlight", "path_recording.py")
PATH_SPEC = importlib.util.spec_from_file_location("path_recording", PATH_RECORDING_FILE)
path_recording = importlib.util.module_from_spec(PATH_SPEC)
sys.modules[PATH_SPEC.name] = path_recording
PATH_SPEC.loader.exec_module(path_recording)

RENDER_RECORDED_PATH_FILE = os.path.join(ROOT_DIR, "examples", "flashlight", "render_recorded_path.py")
RENDER_SPEC = importlib.util.spec_from_file_location("render_recorded_path", RENDER_RECORDED_PATH_FILE)
render_recorded_path = importlib.util.module_from_spec(RENDER_SPEC)
sys.modules[RENDER_SPEC.name] = render_recorded_path
RENDER_SPEC.loader.exec_module(render_recorded_path)

from spear.services.rendering_service import GameRenderingService, RenderingService


class Args:
    map = "cafeteria_500sqft_v2"
    map_path = None
    movement_speed = 600.0
    record_path = True
    path_sample_period_seconds = 1.0 / 30.0
    capture_poses = True
    capture_key = "Gamepad_FaceButton_Top"
    pose_output_file = "/tmp/manual_poses.jsonl"
    live_lighting_mode = "default"
    disable_flashlight = True
    disable_auto_exposure = False
    disable_scene_lights = False
    scene_light_intensity_scale = 1.0
    flashlight_profile_desc = {"profile_name": "clid_collection_60_full"}
    inner_cone_angle = 29.0
    outer_cone_angle = 30.0
    resx = 640
    resy = 480
    camera_hfov = None
    camera_vfov = None


class NonJsonSerializable:
    pass


class FakeFrameContext:
    def __init__(self, events, name):
        self.events = events
        self.name = name

    def __enter__(self):
        self.events.append(f"begin:{self.name}")
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.events.append(f"end:{self.name}")
        return False


class FakeInstance:
    def __init__(self, running=True):
        self.events = []
        self.running = running

    def begin_frame(self):
        return FakeFrameContext(events=self.events, name="begin_frame")

    def end_frame(self, single_step=False):
        self.events.append(f"single_step:{single_step}")
        return FakeFrameContext(events=self.events, name="end_frame")

    def is_running(self):
        return self.running

    def step(self):
        self.events.append("step")

    def close(self):
        self.events.append("close")


class FakePawn:
    def __init__(self):
        self.locations = []

    def K2_SetActorLocation(self, NewLocation):
        self.locations.append(NewLocation)


class FakePlayerController:
    def __init__(self):
        self.rotations = []

    def SetControlRotation(self, NewRotation):
        self.rotations.append(NewRotation)


class FakeFovPlayerController:
    def __init__(self):
        self.property_values = []

    def get_property_value(self, property_name, as_unreal_object=None):
        if property_name != "PlayerCameraManager":
            raise AttributeError(property_name)
        if as_unreal_object != "APlayerCameraManager":
            raise AssertionError("camera manager must be materialized with its known class")
        return None

    def set_property_value(self, property_name, value):
        self.property_values.append((property_name, value))
        if property_name.endswith("aspectRatio"):
            raise RuntimeError("lowercase reflected property unavailable")


class FakeCameraSensor:
    def __init__(self):
        self.pose_calls = []

    def K2_SetActorLocationAndRotation(self, **kwargs):
        self.pose_calls.append(kwargs)


class PackagedCrashFaithfulPlayerController:
    def __init__(self, camera_manager):
        self.camera_manager = camera_manager
        self.events = []

    def __getattribute__(self, name):
        if name == "PlayerCameraManager":
            object.__getattribute__(self, "events").append("unsafe-attribute-resolution")
            raise AssertionError("packaged static-class lookup crash")
        return object.__getattribute__(self, name)

    def get_property_value(self, property_name, as_unreal_object=None):
        self.events.append(("safe-property-materialization", property_name, as_unreal_object))
        if property_name != "PlayerCameraManager" or as_unreal_object != "APlayerCameraManager":
            raise AssertionError("unexpected property materialization request")
        return self.camera_manager


class PackagedCrashFaithfulAbsentMethodObject(render_recorded_path.orbit_collection.spear.UnrealObject):
    """Mimic UnrealObject's fatal unknown-method attribute resolution."""
    __setattr__ = object.__setattr__

    def __init__(self):
        self.derived_state = {
            "unqualified_function_descs": {},
            "qualified_function_descs": {},
        }
        self.events = []

    def __getattribute__(self, name):
        if name in {"SetFOV", "ConsoleCommand"}:
            object.__getattribute__(self, "events").append(
                ("unsafe-attribute-resolution", name))
            raise AssertionError("packaged static-class lookup crash")
        return object.__getattribute__(self, name)

    def call(self, *args, **kwargs):
        self.events.append(("unexpected-call", args, kwargs))
        raise AssertionError("an absent reflected method must not be called")


class PackagedCrashFaithfulAbsentFovController(PackagedCrashFaithfulAbsentMethodObject):
    def __init__(self, camera_manager):
        super().__init__()
        self.camera_manager = camera_manager

    def set_property_value(self, property_name, value):
        self.events.append(("unavailable-property-write", property_name, value))
        raise AttributeError(property_name)

    def get_property_value(self, property_name, as_unreal_object=None):
        self.events.append(("safe-property-materialization", property_name, as_unreal_object))
        if property_name != "PlayerCameraManager" or as_unreal_object != "APlayerCameraManager":
            raise AssertionError("unexpected property materialization request")
        return self.camera_manager


class FakeCameraComponent:
    pass


class FakeFlashlight:
    def __init__(self):
        self.poses = []

    def K2_SetActorLocationAndRotation(self, **kwargs):
        self.poses.append(kwargs)


class FakeSpotLightComponent:
    def __init__(self):
        self.intensities = []
        self.visibilities = []

    def SetIntensity(self, NewIntensity):
        self.intensities.append(NewIntensity)

    def SetVisibility(self, bNewVisibility, bPropagateToChildren):
        self.visibilities.append((bNewVisibility, bPropagateToChildren))


class FakeCleanupComponent:
    def __init__(self, fail_terminate_sp_funcs=False, fail_terminate=False):
        self.fail_terminate_sp_funcs = fail_terminate_sp_funcs
        self.fail_terminate = fail_terminate
        self.terminate_sp_funcs_count = 0
        self.terminate_count = 0

    def terminate_sp_funcs(self):
        self.terminate_sp_funcs_count += 1
        if self.fail_terminate_sp_funcs:
            raise RuntimeError("terminate_sp_funcs failed")

    def Terminate(self):
        self.terminate_count += 1
        if self.fail_terminate:
            raise RuntimeError("Terminate failed")


class FakeUnrealService:
    def __init__(self):
        self.destroyed_actors = []

    def destroy_actor(self, actor):
        self.destroyed_actors.append(actor)


class FakeRenderingService:
    def __init__(self):
        self.align_calls = []

    def align_camera_with_viewport(self, **kwargs):
        self.align_calls.append(kwargs)


class FakeGame:
    def __init__(self, rendering_service=None):
        self.unreal_service = FakeUnrealService()
        self.rendering_service = rendering_service


class FakeSceneCaptureComponent:
    def __init__(self, name="depth_meters"):
        self.name = name
        self.capture_count = 0

    def CaptureScene(self):
        self.capture_count += 1

    def read_pixels(self):
        return {
            "arrays": {
                "data": np.full((1, 1, 1), self.capture_count, dtype=np.float32),
            },
        }


def make_viewport_desc(x=1.0):
    return {
        "viewport_size_x": 640,
        "viewport_size_y": 480,
        "camera_location": {"X": x, "Y": 2.0, "Z": 3.0},
        "camera_rotation": {"Pitch": 4.0, "Yaw": 5.0, "Roll": 6.0},
        "is_perspective": True,
        "fov_degrees": 80.0,
        "fov_x_degrees": 80.0,
        "fov_y_degrees": 61.9,
        "aspect_ratio": 4.0 / 3.0,
        "ortho_width": None,
    }


def get_highres_request_file(command):
    return command.split('filename="', 1)[1].rsplit('"', 1)[0]


def make_recorded_path():
    args = Args()
    document = path_recording.make_recorded_path_document(
        args=args,
        map_path="/Game/SPEAR/Scenes/cafeteria_500sqft_v2/Maps/cafeteria_500sqft_v2",
        created_at="2026-07-18T03:00:00Z")
    document["samples"].append(path_recording.make_pose_sample(
        index=0,
        session_start_monotonic=10.0,
        viewport_desc=make_viewport_desc(x=1.0),
        monotonic_fn=lambda: 10.0))
    document["samples"].append(path_recording.make_pose_sample(
        index=1,
        session_start_monotonic=10.0,
        viewport_desc=make_viewport_desc(x=2.0),
        monotonic_fn=lambda: 10.5))
    return path_recording.finalize_recorded_path_document(document=document, closed_at="2026-07-18T03:00:01Z")


class TeachRepeatPathTests(unittest.TestCase):
    def test_calibrated_camera_63x46_derives_required_aspect_and_dimensions(self):
        model = render_recorded_path.camera_calibration.resolve_camera_model(
            width=1280,
            height=720,
            camera_hfov=63.0,
            camera_vfov=46.0)

        self.assertAlmostEqual(model["requested_aspect_ratio"], 1.4436681865181191)
        self.assertEqual((model["width"], model["height"]), (1280, 887))
        self.assertAlmostEqual(model["effective_hfov_degrees"], 63.0)
        self.assertAlmostEqual(model["effective_vfov_degrees"], 46.0, delta=0.05)
        self.assertFalse(model["readback"]["runtime_readback_performed"])
        self.assertEqual(model["readback"]["state"], "analytically-derived")

    def test_calibrated_camera_rejects_inconsistent_constrained_dimensions(self):
        with self.assertRaisesRegex(ValueError, "inconsistent with constrained render dimensions"):
            render_recorded_path.camera_calibration.resolve_camera_model(
                width=1920,
                height=1080,
                camera_hfov=63.0,
                camera_vfov=46.0,
                width_constrained=True,
                height_constrained=True)

    def test_deprecated_fov_preserves_dimensions_and_derives_vertical_fov(self):
        model = render_recorded_path.camera_calibration.resolve_camera_model(
            width=1920,
            height=1080,
            legacy_fov_degrees=63.0,
            width_constrained=True,
            height_constrained=True)

        self.assertEqual((model["width"], model["height"]), (1920, 1080))
        self.assertAlmostEqual(model["effective_hfov_degrees"], 63.0)
        self.assertAlmostEqual(model["effective_vfov_degrees"], 38.03819036, places=5)
        self.assertIn("deprecated", model["conversion_method"])

    def test_canonical_production_geometry_reaches_replay_camera_resolver(self):
        document = make_recorded_path()
        args = render_recorded_path.parse_args([
            "--path-file", "/tmp/path.json",
            "--width", "1282", "--height", "888",
            "--camera-hfov", "63", "--camera-vfov", "46",
            "--rgb-format", "bayer_rggb16le",
            "--rgb-capture-source", "scene-capture",
        ])
        model = render_recorded_path.get_render_camera_model(
            args=args, recorded_path=document)
        self.assertEqual((model["width"], model["height"]), (1282, 888))
        self.assertLess(abs(model["effective_vfov_degrees"] - 46.0), 0.05)

    def test_live_viewport_fov_application_sets_optics_and_reports_no_readback(self):
        document = make_recorded_path()
        args = render_recorded_path.parse_args([
            "--path-file", "/tmp/path.json",
            "--camera-hfov", "63",
            "--camera-vfov", "46",
        ])
        model = render_recorded_path.get_render_camera_model(args=args, recorded_path=document)
        controller = FakeFovPlayerController()

        state = render_recorded_path.set_replay_camera_fov(
            player_controller=controller,
            fov_degrees=model["unreal_fov_degrees"],
            camera_model=model)

        self.assertFalse(state["applied"])
        self.assertTrue(state["command_dispatched"])
        self.assertTrue(state["aspect_ratio_applied"])
        self.assertEqual(state["effective_hfov_degrees"], 63.0)
        self.assertFalse(state["readback"]["runtime_readback_performed"])
        self.assertEqual(state["readback"]["state"], "not-performed")
        self.assertIn(
            ("PlayerCameraManager.ViewTarget.POV.AspectRatio", model["effective_aspect_ratio"]),
            controller.property_values)
        self.assertIn(
            ("PlayerCameraManager.ViewTarget.POV.fOV", 63.0),
            controller.property_values)

    def test_camera_manager_uses_typed_property_materialization_before_any_attribute_resolution(self):
        manager = object()
        controller = PackagedCrashFaithfulPlayerController(camera_manager=manager)

        actual = render_recorded_path.orbit_collection.materialize_player_camera_manager(controller)

        self.assertIs(actual, manager)
        self.assertEqual(controller.events, [
            ("safe-property-materialization", "PlayerCameraManager", "APlayerCameraManager")])

    def test_replay_fov_absent_methods_never_resolve_unreal_proxy_attributes(self):
        manager = PackagedCrashFaithfulAbsentMethodObject()
        controller = PackagedCrashFaithfulAbsentFovController(camera_manager=manager)

        state = render_recorded_path.set_replay_camera_fov(
            player_controller=controller,
            fov_degrees=63.0)

        self.assertFalse(state["applied"])
        self.assertFalse(state["readback"]["runtime_readback_performed"])
        self.assertEqual(state["readback"]["state"], "not-performed")
        self.assertEqual(state["optional_property_writes"], "not-performed-for-spear-proxy")
        self.assertFalse(any(event[0] == "unavailable-property-write" for event in controller.events))
        self.assertFalse(any(event[0] == "unsafe-attribute-resolution" for event in controller.events))
        self.assertFalse(any(event[0] == "unexpected-call" for event in controller.events))
        self.assertEqual(manager.events, [])

    def test_viewport_fov_readback_is_truthful_with_point_one_degree_tolerance(self):
        viewport_desc = make_viewport_desc(x=0.0)

        class RenderingService:
            def __init__(self, hfov):
                self.hfov = hfov

            def get_current_viewport_desc(self, only_get_pose):
                return {
                    "fov_x_degrees": self.hfov,
                    "viewport_size_x": viewport_desc["viewport_size_x"],
                    "viewport_size_y": viewport_desc["viewport_size_y"],
                }

        class Game:
            def __init__(self, hfov):
                self.rendering_service = RenderingService(hfov)

        passed = render_recorded_path.verify_replay_viewport_fov(
            game=Game(viewport_desc["fov_x_degrees"] + 0.099),
            viewport_desc=viewport_desc)
        failed = render_recorded_path.verify_replay_viewport_fov(
            game=Game(viewport_desc["fov_x_degrees"] + 0.101),
            viewport_desc=viewport_desc)

        self.assertEqual(passed["verdict"], "pass")
        self.assertEqual(failed["verdict"], "fail")
        self.assertTrue(passed["runtime_readback_performed"])

    def test_live_fov_absent_methods_preserve_observed_state_without_proxy_resolution(self):
        class RenderingService:
            def get_current_viewport_desc(self, only_get_pose):
                self.only_get_pose = only_get_pose
                return {
                    "viewport_size_x": 1280,
                    "viewport_size_y": 720,
                    "aspect_ratio": 16.0 / 9.0,
                    "fov_degrees": 80.0,
                    "fov_x_degrees": 80.0,
                    "fov_y_degrees": 50.53401585,
                }

        class Game:
            rendering_service = RenderingService()

        manager = PackagedCrashFaithfulAbsentMethodObject()
        controller = PackagedCrashFaithfulAbsentFovController(camera_manager=manager)

        state = render_recorded_path.flashlight_live.get_camera_fov_state(
            game=Game(),
            player_controller=controller,
            target_hfov=63.0,
            target_vfov=None)

        self.assertFalse(state["applied"])
        self.assertEqual(state["fov_degrees"], 80.0)
        self.assertEqual(state["hfov"], 80.0)
        self.assertEqual(state["vfov"], 50.53401585)
        self.assertFalse(any(event[0] == "unsafe-attribute-resolution" for event in controller.events))
        self.assertFalse(any(event[0] == "unexpected-call" for event in controller.events))
        self.assertEqual(manager.events, [])

    def test_game_rendering_service_viewport_desc_never_resolves_camera_manager_attribute(self):
        class CameraManager:
            def GetFOVAngle(self):
                return 63.0

        class Controller:
            def __init__(self):
                self.events = []

            def __getattribute__(self, name):
                if name == "PlayerCameraManager":
                    object.__getattribute__(self, "events").append("unsafe-attribute-resolution")
                    raise AssertionError("packaged static-class lookup crash")
                return object.__getattribute__(self, name)

            def get_property_value(self, property_name, as_value=None, as_unreal_object=None):
                self.events.append((property_name, as_value, as_unreal_object))
                if property_name == "PlayerCameraManager.ViewTarget.POV" and as_value is True:
                    return {
                        "location": {"x": 1.0, "y": 2.0, "z": 3.0},
                        "rotation": {"pitch": 4.0, "yaw": 5.0, "roll": 6.0},
                        "projectionMode": "Perspective",
                        "aspectRatio": 16.0 / 9.0,
                        "orthoWidth": 512.0,
                    }
                if (property_name == "PlayerCameraManager" and
                        as_unreal_object == "APlayerCameraManager"):
                    return CameraManager()
                raise AssertionError("unexpected property read")

        class GameplayStatics:
            def __init__(self, controller):
                self.controller = controller

            def GetPlayerController(self, PlayerIndex):
                self.player_index = PlayerIndex
                return self.controller

        class Viewport:
            def GetViewportSize(self, GameViewportClient, as_dict):
                return {"ViewportSize": {"x": 1920, "y": 1080}}

        class UnrealService:
            def find_actors_by_class(self, uclass):
                return [uclass]

        controller = Controller()
        service = object.__new__(GameRenderingService)
        service._gameplay_statics = GameplayStatics(controller)
        service._sp_game_viewport = Viewport()
        service._game_viewport_client = object()
        service.unreal_service = UnrealService()

        desc = service.get_current_viewport_desc()

        self.assertNotIn("unsafe-attribute-resolution", controller.events)
        self.assertEqual(controller.events, [
            ("PlayerCameraManager.ViewTarget.POV", True, None),
            ("PlayerCameraManager", None, "APlayerCameraManager"),
        ])
        self.assertEqual(desc["camera_location"], {"x": 1.0, "y": 2.0, "z": 3.0})
        self.assertEqual(desc["fov_degrees"], 63.0)
        self.assertEqual((desc["viewport_size_x"], desc["viewport_size_y"]), (1920, 1080))

    def test_scene_capture_alignment_adjusts_fov_for_render_target_aspect(self):
        document = make_recorded_path()
        args = render_recorded_path.parse_args([
            "--path-file", "/tmp/path.json",
            "--camera-hfov", "63",
            "--camera-vfov", "46",
        ])
        model = render_recorded_path.get_render_camera_model(args=args, recorded_path=document)
        viewport_desc = render_recorded_path.make_viewport_desc_from_sample(
            sample=document["samples"][0],
            width=model["width"],
            height=model["height"],
            camera_model=model)
        sensor = FakeCameraSensor()
        component = FakeCameraComponent()

        RenderingService.align_camera_with_viewport(
            None,
            camera_sensor=sensor,
            camera_components=component,
            viewport_desc=viewport_desc,
            widths=640,
            heights=480)

        expected_fov = math.degrees(2.0 * math.atan(
            math.tan(math.radians(63.0 / 2.0))
            * (640.0 / 480.0) / model["effective_aspect_ratio"]))
        self.assertEqual((component.Width, component.Height), (640, 480))
        self.assertEqual(component.ProjectionType, "Perspective")
        self.assertAlmostEqual(component.FOVAngle, expected_fov)
        self.assertNotAlmostEqual(component.FOVAngle, 63.0)
        self.assertEqual(sensor.pose_calls[0]["NewRotation"]["Yaw"], 5.0)

    def test_no_override_replay_preserves_recorded_legacy_optics_and_dimensions(self):
        document = make_recorded_path()
        args = render_recorded_path.parse_args(["--path-file", "/tmp/path.json"])

        model = render_recorded_path.get_render_camera_model(args=args, recorded_path=document)

        self.assertEqual((model["width"], model["height"]), (640, 480))
        self.assertEqual(model["effective_hfov_degrees"], 80.0)
        self.assertAlmostEqual(model["effective_vfov_degrees"], 64.36644377)
        self.assertEqual(model["dimension_method"], "preserved-legacy-width-height")

    def test_explicit_63x46_replay_flags_use_calibrated_optics(self):
        document = make_recorded_path()
        args = render_recorded_path.parse_args([
            "--path-file", "/tmp/path.json",
            "--camera-hfov", "63",
            "--camera-vfov", "46",
        ])

        model = render_recorded_path.get_render_camera_model(args=args, recorded_path=document)

        self.assertEqual((model["width"], model["height"]), (640, 443))
        self.assertEqual(model["effective_hfov_degrees"], 63.0)
        self.assertAlmostEqual(model["effective_vfov_degrees"], 45.9707, places=4)

    def test_replay_explicit_named_legacy_profile_preserves_its_cone_contract(self):
        args = render_recorded_path.parse_args([
            "--path-file", "/tmp/path.json",
            "--flashlight-profile", "high_contrast_spot",
        ])

        self.assertEqual(args.flashlight_profile, "high_contrast_spot")
        self.assertEqual(args.outer_cone_angle, 27.0)

    def test_constrained_dimensions_reject_fov_error_above_declared_tolerance(self):
        with self.assertRaisesRegex(ValueError, "Effective camera optics exceed the FOV tolerance"):
            render_recorded_path.camera_calibration.resolve_camera_model(
                width=1280,
                height=884,
                camera_hfov=63.0,
                camera_vfov=46.0,
                width_constrained=True,
                height_constrained=True)

    def test_recorded_path_output_overwrite_requires_matching_owner_marker(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            unowned = os.path.join(tmpdir, "unowned")
            os.makedirs(unowned)
            sentinel = os.path.join(unowned, "sentinel.txt")
            with open(sentinel, "w", encoding="utf-8") as f:
                f.write("preserve")
            with self.assertRaisesRegex(ValueError, "unowned existing output"):
                render_recorded_path.prepare_output_dirs(unowned, keep_existing_output=False)
            self.assertTrue(os.path.exists(sentinel))
            render_recorded_path.prepare_output_dirs(unowned, keep_existing_output=True)
            self.assertFalse(os.path.exists(os.path.join(unowned, render_recorded_path.OUTPUT_OWNER_MARKER)))
            with self.assertRaisesRegex(ValueError, "unowned existing output"):
                render_recorded_path.prepare_output_dirs(unowned, keep_existing_output=False)

            owned = os.path.join(tmpdir, "owned")
            render_recorded_path.prepare_output_dirs(owned, keep_existing_output=False)
            stale = os.path.join(owned, "stale.txt")
            with open(stale, "w", encoding="utf-8") as f:
                f.write("remove")
            render_recorded_path.prepare_output_dirs(owned, keep_existing_output=False)
            self.assertFalse(os.path.exists(stale))
            self.assertTrue(os.path.isfile(os.path.join(owned, render_recorded_path.OUTPUT_OWNER_MARKER)))

            forged = os.path.join(tmpdir, "forged")
            os.makedirs(forged)
            with open(os.path.join(forged, render_recorded_path.OUTPUT_OWNER_MARKER), "w", encoding="utf-8") as f:
                json.dump({
                    "owner": render_recorded_path.OUTPUT_OWNER_ID,
                    "output_realpath": owned,
                }, f)
            with self.assertRaisesRegex(ValueError, "ownership marker does not match"):
                render_recorded_path.prepare_output_dirs(forged, keep_existing_output=False)

            with open(os.path.join(owned, render_recorded_path.OUTPUT_OWNER_MARKER), "r", encoding="utf-8") as f:
                marker = json.load(f)
            self.assertIn("not cryptographic", marker["threat_model"])
            self.assertIn("same-principal marker forgery", marker["threat_model"])
            self.assertIn("lock bypass", marker["threat_model"])
            self.assertIn("private staging, quarantine, or child names", marker["threat_model"])

    @unittest.skipUnless(sys.platform.startswith("linux"), "fcntl.flock output lock is Linux-only")
    def test_output_lock_contention_prevents_keep_existing_render_before_preparation(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            output = os.path.join(tmpdir, "output")
            args = mock.Mock(output_dir=output, keep_existing_output=True)
            with render_recorded_path.OutputLock(output_dir=output, run_id="first-run") as output_lock:
                with open(output_lock.lock_file, "r", encoding="utf-8") as f:
                    identity = json.load(f)
                self.assertEqual(identity["output_realpath"], output)
                self.assertEqual(identity["pid"], os.getpid())
                self.assertEqual(identity["run_id"], "first-run")
                with mock.patch.object(render_recorded_path, "_run_render_locked") as render:
                    with self.assertRaisesRegex(RuntimeError, "locked by another SPEAR render") as raised:
                        render_recorded_path.run_render(args=args)
            render.assert_not_called()
            self.assertFalse(os.path.lexists(output))
            self.assertIn("first-run", str(raised.exception))

    @unittest.skipUnless(sys.platform.startswith("linux"), "fcntl.flock output lock is Linux-only")
    def test_output_lock_releases_after_render_success_and_exception(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            for side_effect in (None, RuntimeError("render failed")):
                output = os.path.join(tmpdir, uuid.uuid4().hex)
                args = mock.Mock(output_dir=output)
                with mock.patch.object(
                        render_recorded_path,
                        "_run_render_locked",
                        side_effect=side_effect,
                        return_value="complete"):
                    if side_effect is None:
                        self.assertEqual(render_recorded_path.run_render(args=args), "complete")
                    else:
                        with self.assertRaisesRegex(RuntimeError, "render failed"):
                            render_recorded_path.run_render(args=args)
                with render_recorded_path.OutputLock(output_dir=output):
                    pass

    def test_quarantine_move_does_not_replace_appearing_destination(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            output = os.path.join(tmpdir, "output")
            render_recorded_path.prepare_output_dirs(output, keep_existing_output=False)
            sentinel = os.path.join(output, "original.txt")
            with open(sentinel, "w", encoding="utf-8") as f:
                f.write("preserve original")
            publish = render_recorded_path._publish_directory_no_replace
            destination_sentinel = None

            def create_destination_then_publish(parent_fd, source_name, destination_name):
                nonlocal destination_sentinel
                destination = os.path.join(tmpdir, destination_name)
                os.makedirs(destination)
                destination_sentinel = os.path.join(destination, "appeared.txt")
                with open(destination_sentinel, "w", encoding="utf-8") as f:
                    f.write("preserve destination")
                return publish(parent_fd, source_name, destination_name)

            with mock.patch.object(
                    render_recorded_path,
                    "_publish_directory_no_replace",
                    side_effect=create_destination_then_publish):
                with self.assertRaisesRegex(ValueError, "selected destination appeared"):
                    render_recorded_path.quarantine_and_delete_owned_output_dir(output)

            self.assertTrue(os.path.isfile(sentinel))
            self.assertTrue(os.path.isfile(destination_sentinel))

    def test_output_replacement_race_never_deletes_unowned_replacement(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            output = os.path.join(tmpdir, "output")
            render_recorded_path.prepare_output_dirs(output, keep_existing_output=False)
            victim_sentinel = os.path.join(output, "victim.txt")
            validate_quarantine = render_recorded_path.validate_output_dir_for_overwrite

            def replace_original_then_validate(*args, **kwargs):
                os.makedirs(output)
                with open(victim_sentinel, "w", encoding="utf-8") as f:
                    f.write("must survive")
                return validate_quarantine(*args, **kwargs)

            with mock.patch.object(
                    render_recorded_path,
                    "validate_output_dir_for_overwrite",
                    side_effect=replace_original_then_validate):
                with self.assertRaisesRegex(ValueError, "final path appeared"):
                    render_recorded_path.prepare_output_dirs(output, keep_existing_output=False)

            self.assertTrue(os.path.isfile(victim_sentinel))
            self.assertFalse(os.path.exists(os.path.join(output, render_recorded_path.OUTPUT_OWNER_MARKER)))

    def test_quarantine_replacement_before_validation_is_never_deleted_or_restored(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            output = os.path.join(tmpdir, "output")
            render_recorded_path.prepare_output_dirs(output, keep_existing_output=False)
            displaced = os.path.join(tmpdir, "expected-displaced")
            replacement_sentinel = None
            validate_quarantine = render_recorded_path.validate_output_dir_for_overwrite

            def replace_before_validation(*args, **kwargs):
                nonlocal replacement_sentinel
                quarantine = kwargs["output_dir"]
                os.rename(quarantine, displaced)
                os.makedirs(quarantine)
                replacement_sentinel = os.path.join(quarantine, "replacement.txt")
                with open(replacement_sentinel, "w", encoding="utf-8") as f:
                    f.write("must survive")
                return validate_quarantine(*args, **kwargs)

            with mock.patch.object(
                    render_recorded_path,
                    "validate_output_dir_for_overwrite",
                    side_effect=replace_before_validation):
                with self.assertRaisesRegex(ValueError, "expected-displaced"):
                    render_recorded_path.prepare_output_dirs(output, keep_existing_output=False)

            self.assertTrue(os.path.isfile(replacement_sentinel))
            self.assertTrue(os.path.isfile(os.path.join(displaced, render_recorded_path.OUTPUT_OWNER_MARKER)))
            self.assertFalse(os.path.lexists(output))

    def test_quarantine_replacement_after_validation_is_never_recursively_deleted(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            output = os.path.join(tmpdir, "output")
            render_recorded_path.prepare_output_dirs(output, keep_existing_output=False)
            displaced = os.path.join(tmpdir, "expected-displaced")
            replacement_sentinel = None
            validate_quarantine = render_recorded_path.validate_output_dir_for_overwrite

            def replace_after_validation(*args, **kwargs):
                nonlocal replacement_sentinel
                result = validate_quarantine(*args, **kwargs)
                quarantine = kwargs["output_dir"]
                os.rename(quarantine, displaced)
                os.makedirs(os.path.join(quarantine, "nested"))
                replacement_sentinel = os.path.join(quarantine, "nested", "replacement.txt")
                with open(replacement_sentinel, "w", encoding="utf-8") as f:
                    f.write("must survive")
                return result

            with mock.patch.object(
                    render_recorded_path,
                    "validate_output_dir_for_overwrite",
                    side_effect=replace_after_validation):
                with self.assertRaisesRegex(ValueError, "expected-displaced"):
                    render_recorded_path.prepare_output_dirs(output, keep_existing_output=False)

            self.assertTrue(os.path.isfile(replacement_sentinel))
            self.assertTrue(os.path.isfile(os.path.join(displaced, render_recorded_path.OUTPUT_OWNER_MARKER)))
            self.assertFalse(os.path.lexists(output))

    def test_post_stage_create_final_swap_does_not_populate_or_mark_replacement(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            output = os.path.join(tmpdir, "output")
            replacement_sentinel = os.path.join(output, "replacement.txt")
            publish = render_recorded_path._publish_directory_no_replace

            def install_replacement_then_publish(parent_fd, source_name, destination_name):
                os.makedirs(output)
                with open(replacement_sentinel, "w", encoding="utf-8") as f:
                    f.write("must survive")
                return publish(parent_fd, source_name, destination_name)

            with mock.patch.object(
                    render_recorded_path,
                    "_publish_directory_no_replace",
                    side_effect=install_replacement_then_publish):
                with self.assertRaisesRegex(ValueError, "private staged tool output remains"):
                    render_recorded_path.prepare_output_dirs(output, keep_existing_output=False)

            self.assertTrue(os.path.isfile(replacement_sentinel))
            self.assertFalse(os.path.exists(os.path.join(output, "frames")))
            self.assertFalse(os.path.exists(os.path.join(output, render_recorded_path.OUTPUT_OWNER_MARKER)))
            staged = [name for name in os.listdir(tmpdir) if ".spear-stage-" in name]
            self.assertEqual(len(staged), 1)
            staged_path = os.path.join(tmpdir, staged[0])
            self.assertTrue(os.path.isdir(os.path.join(staged_path, "frames", "rgb")))
            with open(os.path.join(staged_path, render_recorded_path.OUTPUT_OWNER_MARKER), "r", encoding="utf-8") as f:
                marker = json.load(f)
            self.assertEqual(marker["output_realpath"], output)

    def test_recorded_path_output_rejects_broad_and_symlink_escape_paths(self):
        with self.assertRaisesRegex(ValueError, "broad or protected"):
            render_recorded_path.validate_output_path_safety(ROOT_DIR)
        with self.assertRaisesRegex(ValueError, "broad or protected"):
            render_recorded_path.validate_output_path_safety(os.path.dirname(ROOT_DIR))
        with self.assertRaisesRegex(ValueError, "broad or protected"):
            render_recorded_path.validate_output_path_safety(os.path.expanduser("~"))
        with tempfile.TemporaryDirectory() as tmpdir:
            target = os.path.join(tmpdir, "target")
            os.makedirs(target)
            link = os.path.join(tmpdir, "link")
            os.symlink(target, link)
            with self.assertRaisesRegex(ValueError, "symlink component"):
                render_recorded_path.prepare_output_dirs(
                    os.path.join(link, "escaped-output"),
                    keep_existing_output=False)

    def test_strict_cone_coverage_almost_fills_63x46_frame(self):
        camera_model = render_recorded_path.camera_calibration.resolve_camera_model(
            width=1282,
            height=888,
            camera_hfov=63.0,
            camera_vfov=46.0,
            width_constrained=True,
            height_constrained=True)
        coverage = render_recorded_path.camera_calibration.centered_cone_coverage(
            camera_model["effective_hfov_degrees"],
            camera_model["effective_vfov_degrees"],
            outer_half_angle_degrees=30.0,
            inner_half_angle_degrees=29.0)

        self.assertAlmostEqual(coverage["horizontal_edge_reach_fraction"], 0.9421500108)
        self.assertFalse(coverage["horizontal_edges_reached"])
        self.assertGreater(coverage["vertical_overscan_fraction"], 1.0)
        self.assertAlmostEqual(coverage["diagonal_corner_half_angle_degrees"], 36.70272730)
        self.assertFalse(coverage["diagonal_corners_reached"])
        self.assertAlmostEqual(
            coverage["projected_rectangular_frame_area_fraction"], 0.8485486191,
            places=9)
        self.assertAlmostEqual(
            coverage["inner_cone_bright_core"]
            ["projected_rectangular_frame_area_fraction"],
            0.8060243329,
            places=9)

    def test_recorded_path_schema_round_trips_and_keeps_replay_channels_explicit(self):
        document = make_recorded_path()

        self.assertTrue(path_recording.validate_recorded_path(document))
        self.assertEqual(document["type"], "spear.teleop_camera_path")
        self.assertEqual(document["recording_settings"]["lighting"]["disable_flashlight"], True)
        self.assertEqual(
            document["recording_settings"]["lighting"]["flashlight_cone"]["outer_full_cone_fov_degrees"],
            60.0)
        self.assertEqual(document["replay_defaults"]["channels"], ["rgb"])
        self.assertIn("depth_meters", {channel["name"] for channel in document["capture_channels"]})
        self.assertIn("object_ids", {channel["name"] for channel in document["capture_channels"]})
        self.assertEqual(document["summary"]["sample_count"], 2)

    def test_recorded_path_validation_rejects_non_monotonic_samples(self):
        document = make_recorded_path()
        document["samples"][1]["time_seconds"] = -1.0

        with self.assertRaisesRegex(ValueError, "non-negative"):
            path_recording.validate_recorded_path(document)

    def test_recorded_path_file_read_validates_schema(self):
        document = make_recorded_path()
        with tempfile.TemporaryDirectory() as tmpdir:
            path_file = os.path.join(tmpdir, "path.json")
            path_recording.write_recorded_path_document(path_file=path_file, document=document)
            loaded = path_recording.read_recorded_path(path_file=path_file)

        self.assertEqual(loaded["samples"][1]["camera"]["camera_location"]["X"], 2.0)

    def test_render_recorded_path_uses_path_map_and_camera_defaults(self):
        document = make_recorded_path()
        args = render_recorded_path.parse_args([
            "--path-file",
            "/tmp/path.json",
            "--enable-auto-exposure",
            "--disable-flashlight",
        ])

        self.assertEqual(
            render_recorded_path.get_recorded_map_path(args=args, recorded_path=document),
            "/Game/SPEAR/Scenes/cafeteria_500sqft_v2/Maps/cafeteria_500sqft_v2")
        self.assertEqual(render_recorded_path.get_render_width(args=args, recorded_path=document), 640)
        self.assertEqual(render_recorded_path.get_render_height(args=args, recorded_path=document), 480)
        self.assertAlmostEqual(render_recorded_path.get_render_fps(args=args, recorded_path=document), 2.0)
        viewport_desc = render_recorded_path.make_viewport_desc_from_sample(
            sample=document["samples"][0],
            width=320,
            height=240,
            fov_degrees=70.0)
        self.assertEqual(viewport_desc["viewport_size_x"], 320)
        self.assertEqual(viewport_desc["fov_degrees"], 70.0)
        self.assertEqual(viewport_desc["camera_rotation"]["Yaw"], 5.0)
        self.assertEqual(viewport_desc["post_process_volumes"], [])

    def test_render_recorded_path_cli_allows_lighting_independent_of_recording(self):
        args = render_recorded_path.parse_args([
            "--path-file",
            "/tmp/path.json",
            "--live-lighting-mode",
            "realistic",
            "--enable-flashlight",
            "--disable-auto-exposure",
            "--scene-light-intensity-scale",
            "0.0005",
        ])

        self.assertFalse(args.disable_flashlight)
        self.assertTrue(args.disable_auto_exposure)
        self.assertEqual(args.live_lighting_mode, "realistic")
        self.assertEqual(args.scene_light_intensity_scale, 0.0005)

    def test_render_recorded_path_realistic_mode_preserves_render_history_by_default(self):
        args = render_recorded_path.parse_args([
            "--path-file",
            "/tmp/path.json",
            "--live-lighting-mode",
            "realistic",
        ])

        self.assertFalse(args.disable_render_history)
        self.assertEqual(
            render_recorded_path.get_replay_startup_warmup_seconds(args=args),
            3.0)
        self.assertEqual(
            render_recorded_path.get_replay_startup_warmup_frame_count(args=args, fps=30.0),
            90)

    def test_render_recorded_path_realistic_mode_allows_explicit_render_history_override(self):
        args = render_recorded_path.parse_args([
            "--path-file",
            "/tmp/path.json",
            "--live-lighting-mode",
            "realistic",
            "--disable-render-history",
        ])

        self.assertTrue(args.disable_render_history)

    def test_render_recorded_path_rejects_production_raw_with_render_history(self):
        stderr = io.StringIO()
        with redirect_stderr(stderr), self.assertRaises(SystemExit) as cm:
            render_recorded_path.parse_args([
                "--path-file", "/tmp/path.json",
                "--rgb-format", "bayer_rggb16le",
                "--rgb-capture-source", "scene-capture",
                "--enable-render-history",
            ])

        self.assertEqual(cm.exception.code, 2)
        self.assertIn(
            "bayer_rggb16le requires --disable-render-history",
            stderr.getvalue())

    def test_render_recorded_path_default_mode_keeps_deterministic_capture_default(self):
        args = render_recorded_path.parse_args([
            "--path-file",
            "/tmp/path.json",
        ])

        self.assertTrue(args.disable_render_history)
        self.assertEqual(
            render_recorded_path.get_rgb_capture_source(args),
            "scene-capture")
        self.assertEqual(
            render_recorded_path.get_replay_startup_warmup_seconds(args=args),
            0.0)

    def test_render_recorded_path_beacon_auto_uses_live_viewport_rgb_capture(self):
        args = render_recorded_path.parse_args([
            "--path-file",
            "/tmp/path.json",
            "--live-lighting-mode",
            "realistic",
            "--enable-flashlight",
        ])

        self.assertEqual(
            render_recorded_path.get_rgb_capture_source(args),
            "viewport")

    def test_render_recorded_path_dataset_config_does_not_mutate_beacon_auto_rgb(self):
        config = render_recorded_path.validate_dataset_config({
            "schema_version": "1.0.0",
            "structured_channels": {
                "enabled": True,
                "channels": ["depth_meters", "world_normal"],
                "save_previews": True,
            },
        })
        args = render_recorded_path.parse_args([
            "--path-file",
            "/tmp/path.json",
            "--live-lighting-mode",
            "realistic",
            "--enable-flashlight",
            "--dataset-config",
            "/tmp/dataset.json",
        ])

        self.assertEqual(config["structured_channels"]["channels"], ["depth_meters", "world_normal"])
        self.assertEqual(
            render_recorded_path.get_rgb_capture_source(args),
            "viewport")

    def test_dataset_config_validation_rejects_unknown_channel_by_default(self):
        with self.assertRaisesRegex(ValueError, "Unsupported structured dataset channel"):
            render_recorded_path.validate_dataset_config({
                "schema_version": "1.0.0",
                "structured_channels": {
                    "channels": ["definitely_not_a_channel"],
                },
            })

    def test_dataset_config_validation_reports_unknown_when_explicitly_allowed(self):
        config = render_recorded_path.validate_dataset_config({
            "schema_version": "1.0.0",
            "structured_channels": {
                "channels": ["semantic_ids", "not_native"],
                "allow_unsupported": True,
            },
        })

        self.assertFalse(config["structured_channels"]["enabled"])
        self.assertEqual(
            [item["name"] for item in config["structured_channels"]["unsupported"]],
            ["semantic_ids", "not_native"])

    def test_dataset_config_validation_rejects_string_booleans(self):
        for field_name in ("enabled", "save_previews", "allow_unsupported"):
            with self.subTest(field_name=field_name):
                with self.assertRaisesRegex(
                        ValueError,
                        f"structured_channels.{field_name} must be a boolean"):
                    render_recorded_path.validate_dataset_config({
                        "schema_version": "1.0.0",
                        "structured_channels": {
                            "channels": ["depth_meters"],
                            field_name: "false",
                        },
                    })

    def test_dataset_config_validation_rejects_rgb_structured_channel(self):
        with self.assertRaisesRegex(ValueError, "rgb is not allowed"):
            render_recorded_path.validate_dataset_config({
                "schema_version": "1.0.0",
                "structured_channels": {
                    "channels": ["rgb"],
                    "allow_unsupported": True,
                },
            })

    def test_dataset_config_loads_and_normalizes_json_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            config_file = os.path.join(tmpdir, "dataset.json")
            with open(config_file, "w", encoding="utf-8") as f:
                json.dump({
                    "schema_version": "1.0.0",
                    "trajectory": {"kitti_poses": True},
                    "structured_channels": ["albedo", "object_ids"],
                }, f)

            config = render_recorded_path.load_dataset_config(config_file)

        self.assertTrue(config["trajectory"]["kitti_poses"])
        self.assertEqual(config["structured_channels"]["channels"], ["diffuse_color", "object_ids"])
        self.assertEqual(config["dataset_config_file"], os.path.realpath(config_file))

    def test_disabled_structured_channels_are_not_advertised_as_outputs(self):
        config = render_recorded_path.validate_dataset_config({
            "schema_version": "1.0.0",
            "structured_channels": {
                "enabled": False,
                "channels": ["depth_meters", "world_normal"],
                "save_previews": True,
            },
        })

        self.assertFalse(config["structured_channels"]["enabled"])
        self.assertEqual(config["structured_channels"]["channels"], ["depth_meters", "world_normal"])
        self.assertEqual(render_recorded_path.get_structured_output_channels(config), [])
        with tempfile.TemporaryDirectory() as tmpdir:
            args = render_recorded_path.parse_args([
                "--path-file",
                "/tmp/path.json",
            ])
            metadata_file = render_recorded_path.write_replay_metadata(
                output_dir=tmpdir,
                args=args,
                recorded_path=make_recorded_path(),
                width=320,
                height=240,
                fps=30.0,
                frame_count=2,
                map_path="/Game/Test/Map",
                rgb_capture_source="scene-capture",
                dataset_config=config)
            structured_metadata_file = render_recorded_path.write_structured_channels_metadata(
                output_dir=tmpdir,
                dataset_config=config)
            with open(metadata_file, "r", encoding="utf-8") as f:
                metadata = json.load(f)
            with open(structured_metadata_file, "r", encoding="utf-8") as f:
                structured_metadata = json.load(f)

        self.assertEqual(metadata["render"]["output_channels"], ["rgb"])
        self.assertEqual(metadata["dataset"]["structured_channels"]["channels"], [])
        self.assertEqual(structured_metadata["structured_channels"]["channels"], [])
        self.assertEqual(structured_metadata["descriptors"], [])

    def test_structured_output_layout_helpers(self):
        self.assertEqual(
            render_recorded_path.get_structured_raw_frame_file("/tmp/out", "depth_meters", 7),
            "/tmp/out/frames/depth_meters/frame_0007.npy")
        self.assertEqual(
            render_recorded_path.get_structured_preview_frame_file("/tmp/out", "depth_meters", 7),
            "/tmp/out/previews/depth_meters/frame_0007.png")

    def test_structured_channel_metadata_describes_saved_output_contract(self):
        config = render_recorded_path.validate_dataset_config({
            "schema_version": "1.0.0",
            "structured_channels": {
                "channels": ["depth_meters", "world_normal", "object_ids"],
            },
        })
        observed_arrays = {
            "depth_meters": np.zeros((2, 3, 1), dtype=np.float16),
            "world_normal": np.zeros((2, 3, 4), dtype=np.float16),
            "object_ids": np.zeros((2, 3), dtype=np.uint32),
        }

        with tempfile.TemporaryDirectory() as tmpdir:
            metadata_file = render_recorded_path.write_structured_channels_metadata(
                output_dir=tmpdir,
                dataset_config=config,
                observed_arrays=observed_arrays)
            with open(metadata_file, "r", encoding="utf-8") as f:
                metadata = json.load(f)

        descriptors = {
            descriptor["name"]: descriptor
            for descriptor in metadata["descriptors"]
        }
        self.assertEqual(descriptors["depth_meters"]["dtype"], "float16")
        self.assertEqual(descriptors["depth_meters"]["shape"], "height,width,1")
        self.assertEqual(descriptors["depth_meters"]["native_dtype"], "float32")
        self.assertEqual(descriptors["depth_meters"]["native_shape"], "height,width")
        self.assertEqual(descriptors["depth_meters"]["observed_dtype"], "float16")
        self.assertEqual(descriptors["depth_meters"]["observed_shape"], [2, 3, 1])
        self.assertEqual(descriptors["world_normal"]["dtype"], "float16")
        self.assertEqual(descriptors["world_normal"]["shape"], "height,width,4")
        self.assertEqual(descriptors["world_normal"]["native_dtype"], "float32")
        self.assertEqual(descriptors["world_normal"]["native_shape"], "height,width,channels")
        self.assertEqual(descriptors["world_normal"]["observed_dtype"], "float16")
        self.assertEqual(descriptors["world_normal"]["observed_shape"], [2, 3, 4])
        self.assertEqual(descriptors["object_ids"]["dtype"], "uint32")
        self.assertEqual(descriptors["object_ids"]["shape"], "height,width")
        self.assertEqual(descriptors["object_ids"]["native_dtype"], "uint8")
        self.assertEqual(descriptors["object_ids"]["native_shape"], "height,width,4")
        self.assertEqual(descriptors["object_ids"]["observed_dtype"], "uint32")
        self.assertEqual(descriptors["object_ids"]["observed_shape"], [2, 3])

    def test_structured_capture_source_descs_deduplicate_shared_components(self):
        component_descs = render_recorded_path.get_structured_capture_source_descs([
            "object_ids_raw",
            "object_ids",
            "non_diffuse_residual",
        ])

        self.assertEqual(
            [desc["name"] for desc in component_descs],
            [
                "object_ids_uint8",
                "diffuse_and_specular_post_process_input_2",
                "diffuse_only_post_process_input_2",
            ])

    def test_object_ids_decoding_uses_native_bgra_layout(self):
        data = np.array([[[1, 2, 3, 255], [4, 5, 6, 0]]], dtype=np.uint8)

        decoded = render_recorded_path.decode_object_ids_bgra_uint8(data=data)

        np.testing.assert_array_equal(
            decoded,
            np.array([[0x030201, 0x060504]], dtype=np.uint32))

    def test_kitti_pose_helpers_normalize_recorded_lowercase_pose_fields(self):
        np.testing.assert_array_equal(
            render_recorded_path.vector_to_numpy_meters({"x": 100.0, "y": 200.0, "z": -50.0}),
            np.array([1.0, 2.0, -0.5], dtype=np.float64))
        self.assertEqual(
            render_recorded_path.normalize_rotator_desc(
                {"pitch": "1.5", "yaw": 2, "roll": -3.25}),
            {"Pitch": 1.5, "Yaw": 2.0, "Roll": -3.25})

    def test_kitti_pose_formatting_writes_identity_first_row_and_meter_translation(self):
        document = make_recorded_path()
        for index, sample in enumerate(document["samples"]):
            sample["camera"]["camera_location"] = {"X": float(index * 100), "Y": 0.0, "Z": 0.0}
            sample["camera"]["camera_rotation"] = {"Pitch": 0.0, "Yaw": 0.0, "Roll": 0.0}

        with tempfile.TemporaryDirectory() as tmpdir:
            result = render_recorded_path.write_kitti_trajectory(
                output_dir=tmpdir,
                samples=document["samples"],
                recorded_path=document)
            with open(result["poses_file"], "r", encoding="utf-8") as f:
                lines = [line.strip() for line in f.readlines()]
            with open(result["metadata_file"], "r", encoding="utf-8") as f:
                metadata = json.load(f)

        self.assertEqual(
            lines[0],
            "1 0 0 0 0 1 0 0 0 0 1 0")
        second_values = [float(value) for value in lines[1].split()]
        self.assertEqual(
            [second_values[index] for index in (0, 1, 2, 4, 5, 6, 8, 9, 10)],
            [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0])
        self.assertAlmostEqual(second_values[11], 1.0)
        self.assertEqual(metadata["units"], "meters")
        self.assertEqual(metadata["frame_count"], 2)

    def test_kitti_pose_export_accepts_recorded_path_lowercase_rotation_schema(self):
        document = make_recorded_path()
        document["samples"] = document["samples"][:2]
        document["samples"][0]["camera"]["camera_location"] = {"x": 0.0, "y": 0.0, "z": 0.0}
        document["samples"][0]["camera"]["camera_rotation"] = {"pitch": 0.0, "yaw": 0.0, "roll": 0.0}
        document["samples"][1]["camera"]["camera_location"] = {"x": 0.0, "y": 100.0, "z": 0.0}
        document["samples"][1]["camera"]["camera_rotation"] = {"pitch": 0.0, "yaw": 90.0, "roll": 0.0}

        with tempfile.TemporaryDirectory() as tmpdir:
            result = render_recorded_path.write_kitti_trajectory(
                output_dir=tmpdir,
                samples=document["samples"],
                recorded_path=document)
            with open(result["poses_file"], "r", encoding="utf-8") as f:
                lines = [line.strip() for line in f.readlines()]
            with open(result["metadata_file"], "r", encoding="utf-8") as f:
                metadata = json.load(f)

        self.assertEqual(len(lines), 2)
        self.assertEqual(metadata["frame_count"], 2)
        self.assertEqual(result["frame_count"], 2)
        second_pose = np.asarray([float(value) for value in lines[1].split()], dtype=np.float64).reshape(3, 4)
        np.testing.assert_allclose(
            second_pose[:3, :3],
            np.array([
                [0.0, 0.0, 1.0],
                [0.0, 1.0, 0.0],
                [-1.0, 0.0, 0.0],
            ], dtype=np.float64),
            atol=1.0e-12)
        np.testing.assert_allclose(
            second_pose[:3, 3],
            np.array([1.0, 0.0, 0.0], dtype=np.float64),
            atol=1.0e-12)

    def test_kitti_pose_rotation_matches_orbit_forward_pitch_yaw_convention(self):
        document = make_recorded_path()
        document["samples"] = document["samples"][:2]
        document["samples"][0]["camera"]["camera_location"] = {"X": 0.0, "Y": 0.0, "Z": 0.0}
        document["samples"][0]["camera"]["camera_rotation"] = {"Pitch": 0.0, "Yaw": 0.0, "Roll": 0.0}
        document["samples"][1]["camera"]["camera_location"] = {"X": 0.0, "Y": 0.0, "Z": 0.0}
        document["samples"][1]["camera"]["camera_rotation"] = {"Pitch": 30.0, "Yaw": 45.0, "Roll": 0.0}

        row = render_recorded_path.make_kitti_pose_rows(document["samples"])[1]
        kitti_rotation = np.asarray(row, dtype=np.float64).reshape(3, 4)[:3, :3]
        pitch = np.radians(30.0)
        yaw = np.radians(45.0)

        np.testing.assert_allclose(
            kitti_rotation @ np.array([0.0, 0.0, 1.0], dtype=np.float64),
            np.array([
                np.cos(pitch) * np.sin(yaw),
                -np.sin(pitch),
                np.cos(pitch) * np.cos(yaw),
            ], dtype=np.float64),
            atol=1.0e-12)

    def test_render_recorded_path_rgb_capture_source_override_is_respected(self):
        args = render_recorded_path.parse_args([
            "--path-file",
            "/tmp/path.json",
            "--live-lighting-mode",
            "realistic",
            "--enable-flashlight",
            "--rgb-capture-source",
            "scene-capture",
        ])

        self.assertEqual(
            render_recorded_path.get_rgb_capture_source(args),
            "scene-capture")

    def test_viewport_screenshot_uses_highres_temp_target_only(self):
        commands = render_recorded_path.make_viewport_screenshot_commands(
            frame_file="/tmp/replay frame.png",
            width=1345,
            height=1000)

        request_file = render_recorded_path.make_viewport_screenshot_request_file(
            frame_file="/tmp/replay frame.png").replace("\\", "/")
        self.assertEqual(
            commands,
            [f'HighResShot 1345x1000 filename="{request_file}"'])
        self.assertIn("/.spear_viewport_capture_replay frame.png", request_file)

    def test_request_viewport_screenshot_cleans_highres_duplicate_output(self):
        instance = FakeInstance()
        original_execute = render_recorded_path.flashlight_live.try_execute_console_command
        issued_commands = []

        with tempfile.TemporaryDirectory() as tmpdir:
            frame_file = os.path.join(tmpdir, "frame_0000.png")
            request_files = []
            duplicate_files = []
            stale_frame_duplicate_file = render_recorded_path.make_high_res_screenshot_duplicate_file(
                frame_file=frame_file)
            with open(stale_frame_duplicate_file, "wb") as f:
                f.write(b"stale")

            def fake_execute_console_command(**kwargs):
                issued_commands.append(kwargs["command"])
                request_file = get_highres_request_file(kwargs["command"])
                duplicate_file = render_recorded_path.make_high_res_screenshot_duplicate_file(
                    frame_file=request_file)
                request_files.append(request_file)
                duplicate_files.append(duplicate_file)
                with open(request_file, "wb") as f:
                    f.write(b"canonical")
                with open(duplicate_file, "wb") as f:
                    f.write(b"duplicate")
                return True

            render_recorded_path.flashlight_live.try_execute_console_command = fake_execute_console_command
            try:
                screenshot_state = render_recorded_path.request_viewport_screenshot(
                    instance=instance,
                    game=object(),
                    player_controller=object(),
                    frame_file=frame_file,
                    width=320,
                    height=240)
            finally:
                render_recorded_path.flashlight_live.try_execute_console_command = original_execute

            self.assertTrue(screenshot_state["saved"])
            self.assertEqual(screenshot_state["method"], "highres-shot")
            self.assertEqual(len(issued_commands), 1)
            self.assertIn("HighResShot 320x240", issued_commands[0])
            self.assertTrue(os.path.exists(frame_file))
            self.assertFalse(os.path.exists(request_files[0]))
            self.assertFalse(os.path.exists(duplicate_files[0]))
            self.assertFalse(os.path.exists(stale_frame_duplicate_file))
            self.assertEqual(screenshot_state["cleanup"]["removed_duplicate_count"], 2)

    def test_request_viewport_screenshot_promotes_highres_duplicate_to_canonical(self):
        instance = FakeInstance()
        original_execute = render_recorded_path.flashlight_live.try_execute_console_command

        with tempfile.TemporaryDirectory() as tmpdir:
            frame_file = os.path.join(tmpdir, "frame_0000.png")
            request_files = []
            duplicate_files = []

            def fake_execute_console_command(**kwargs):
                request_file = get_highres_request_file(kwargs["command"])
                duplicate_file = render_recorded_path.make_high_res_screenshot_duplicate_file(
                    frame_file=request_file)
                request_files.append(request_file)
                duplicate_files.append(duplicate_file)
                with open(duplicate_file, "wb") as f:
                    f.write(b"duplicate-only")
                return True

            render_recorded_path.flashlight_live.try_execute_console_command = fake_execute_console_command
            try:
                screenshot_state = render_recorded_path.request_viewport_screenshot(
                    instance=instance,
                    game=object(),
                    player_controller=object(),
                    frame_file=frame_file,
                    width=320,
                    height=240)
            finally:
                render_recorded_path.flashlight_live.try_execute_console_command = original_execute

            self.assertTrue(screenshot_state["saved"])
            self.assertTrue(os.path.exists(frame_file))
            self.assertFalse(os.path.exists(request_files[0]))
            self.assertFalse(os.path.exists(duplicate_files[0]))
            self.assertEqual(screenshot_state["cleanup"]["promoted_duplicate_count"], 1)

    def test_viewport_screenshot_accepts_valid_arrival_after_legacy_eight_frame_boundary(self):
        instance = FakeInstance()
        with tempfile.TemporaryDirectory() as tmpdir:
            request_file = os.path.join(tmpdir, "requested.png")
            boundary_count = 0

            def boundary_callback():
                nonlocal boundary_count
                boundary_count += 1
                if boundary_count == 9:
                    with open(request_file, "wb") as f:
                        f.write(b"late-but-valid")
                return {"boundary": boundary_count}

            state = render_recorded_path.wait_for_viewport_screenshot(
                instance=instance,
                frame_file=request_file,
                timeout_seconds=1.0,
                poll_interval_seconds=0.0,
                max_wait_frames=20,
                boundary_callback=boundary_callback,
                monotonic_fn=lambda: 0.0)

        self.assertTrue(state["saved"])
        self.assertEqual(state["wait_frames"], 9)
        self.assertEqual(state["poll_attempts"], 10)
        self.assertGreater(state["wait_frames"], render_recorded_path.VIEWPORT_SCREENSHOT_WAIT_FRAMES)
        self.assertEqual(state["boundary_state"], {"boundary": 9})

    def test_rgb_only_request_advances_nine_real_boundaries_and_reapplies_pose(self):
        instance = FakeInstance()
        pawn = FakePawn()
        player_controller = FakePlayerController()
        viewport_desc = make_viewport_desc(x=9.0)
        original_execute = render_recorded_path.flashlight_live.try_execute_console_command
        original_boundary = render_recorded_path.capture_viewport_boundary
        request_file = None
        boundary_count = 0

        with tempfile.TemporaryDirectory() as tmpdir:
            frame_file = os.path.join(tmpdir, "frame_0000.png")

            def fake_execute_console_command(**kwargs):
                nonlocal request_file
                request_file = get_highres_request_file(kwargs["command"])
                return True

            def delayed_boundary(**kwargs):
                nonlocal boundary_count
                state = original_boundary(**kwargs)
                boundary_count += 1
                if boundary_count == 10:
                    with open(request_file, "wb") as f:
                        f.write(b"arrived-after-nine-wait-boundaries")
                return state

            render_recorded_path.flashlight_live.try_execute_console_command = fake_execute_console_command
            render_recorded_path.capture_viewport_boundary = delayed_boundary
            try:
                state = render_recorded_path.request_viewport_screenshot(
                    instance=instance,
                    game=object(),
                    player_controller=player_controller,
                    frame_file=frame_file,
                    width=320,
                    height=240,
                    replay_pose_context={
                        "pawn": pawn,
                        "viewport_desc": viewport_desc,
                        "flashlight": None,
                        "spot_light_component": None,
                        "command": None,
                    },
                    timeout_seconds=1.0,
                    poll_interval_seconds=0.0)
            finally:
                render_recorded_path.capture_viewport_boundary = original_boundary
                render_recorded_path.flashlight_live.try_execute_console_command = original_execute

        self.assertTrue(state["saved"])
        self.assertEqual(state["attempts"][0]["wait_frames"], 9)
        self.assertEqual(boundary_count, 10)
        self.assertEqual(instance.events.count("begin:begin_frame"), 10)
        self.assertEqual(instance.events.count("begin:end_frame"), 10)
        self.assertEqual(pawn.locations, [viewport_desc["camera_location"]] * 10)
        self.assertEqual(player_controller.rotations, [viewport_desc["camera_rotation"]] * 10)

    def test_viewport_screenshot_rejects_symlink_without_touching_target(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            outside_file = os.path.join(tmpdir, "outside.png")
            request_file = os.path.join(tmpdir, "requested.png")
            with open(outside_file, "wb") as f:
                f.write(b"external-target")
            os.symlink(outside_file, request_file)

            state = render_recorded_path.normalize_high_res_screenshot_output(request_file)

            self.assertFalse(state["saved"])
            self.assertFalse(os.path.lexists(request_file))
            with open(outside_file, "rb") as f:
                self.assertEqual(f.read(), b"external-target")
            self.assertEqual(len(state["cleanup"]["rejected_non_regular_files"]), 1)

    def test_viewport_screenshot_rejects_directory_and_fifo_entries(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            directory_entry = os.path.join(tmpdir, "requested.png")
            os.mkdir(directory_entry)
            directory_state = render_recorded_path.normalize_high_res_screenshot_output(directory_entry)
            self.assertFalse(directory_state["saved"])
            self.assertTrue(os.path.isdir(directory_entry))
            self.assertEqual(len(directory_state["cleanup"]["rejected_non_regular_files"]), 1)

            if hasattr(os, "mkfifo"):
                fifo_entry = os.path.join(tmpdir, "fifo.png")
                os.mkfifo(fifo_entry)
                fifo_state = render_recorded_path.normalize_high_res_screenshot_output(fifo_entry)
                self.assertFalse(fifo_state["saved"])
                self.assertFalse(os.path.lexists(fifo_entry))
                self.assertEqual(len(fifo_state["cleanup"]["rejected_non_regular_files"]), 1)

    def test_viewport_screenshot_rejects_duplicate_symlink_without_promotion(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            outside_file = os.path.join(tmpdir, "outside.png")
            request_file = os.path.join(tmpdir, "requested.png")
            duplicate_file = render_recorded_path.make_high_res_screenshot_duplicate_file(request_file)
            with open(outside_file, "wb") as f:
                f.write(b"external-target")
            os.symlink(outside_file, duplicate_file)

            state = render_recorded_path.normalize_high_res_screenshot_output(request_file)

            self.assertFalse(state["saved"])
            self.assertFalse(os.path.lexists(duplicate_file))
            self.assertFalse(os.path.exists(request_file))
            with open(outside_file, "rb") as f:
                self.assertEqual(f.read(), b"external-target")
            self.assertEqual(state["cleanup"]["promoted_duplicate_files"], [])
            self.assertEqual(len(state["cleanup"]["rejected_non_regular_files"]), 1)

    def test_viewport_screenshot_rejects_stale_requested_file(self):
        instance = FakeInstance()
        with tempfile.TemporaryDirectory() as tmpdir:
            request_file = os.path.join(tmpdir, "requested.png")
            with open(request_file, "wb") as f:
                f.write(b"stale")
            os.utime(request_file, ns=(1_000_000_000, 1_000_000_000))

            state = render_recorded_path.wait_for_viewport_screenshot(
                instance=instance,
                frame_file=request_file,
                timeout_seconds=1.0,
                poll_interval_seconds=0.0,
                max_wait_frames=0,
                not_before_time_ns=2_000_000_000,
                monotonic_fn=lambda: 0.0)

        self.assertFalse(state["saved"])
        self.assertEqual(state["timeout_reason"], "engine-frame-limit")
        self.assertEqual(len(state["cleanup"]["rejected_stale_files"]), 1)

    def test_viewport_screenshot_reports_true_elapsed_timeout(self):
        instance = FakeInstance()
        clock_values = iter((0.0, 0.6, 1.2, 1.8))
        with tempfile.TemporaryDirectory() as tmpdir:
            state = render_recorded_path.wait_for_viewport_screenshot(
                instance=instance,
                frame_file=os.path.join(tmpdir, "missing.png"),
                timeout_seconds=1.0,
                poll_interval_seconds=0.0,
                max_wait_frames=100,
                monotonic_fn=lambda: next(clock_values))

        self.assertFalse(state["saved"])
        self.assertEqual(state["timeout_reason"], "elapsed-time-limit")
        self.assertEqual(state["poll_attempts"], 2)
        self.assertGreaterEqual(state["wait_duration_seconds"], 1.0)

    def test_render_recorded_path_preserves_runtime_post_process_volumes_in_view_desc(self):
        volumes = [object()]

        viewport_desc = render_recorded_path.make_viewport_desc_from_sample(
            sample=make_recorded_path()["samples"][0],
            width=320,
            height=240,
            fov_degrees=70.0,
            post_process_volumes=volumes)

        self.assertEqual(viewport_desc["post_process_volumes"], volumes)

    def test_render_recorded_path_runtime_metadata_updates_are_json_safe(self):
        args = render_recorded_path.parse_args([
            "--path-file",
            "/tmp/path.json",
            "--live-lighting-mode",
            "realistic",
        ])
        stand_in = NonJsonSerializable()

        updates = render_recorded_path.make_replay_runtime_metadata_updates(
            args=args,
            runtime_render_config_state={
                "hardware_ray_tracing": {
                    "readback": {"value": stand_in},
                },
            },
            scene_light_state={"disabled_components": 0},
            startup_warmup_frames=90,
            post_process_volumes=[NonJsonSerializable(), NonJsonSerializable()],
            light_ray_traced_shadow_state={
                "applied": True,
                "intent": {"readback_value": stand_in},
            })

        json.dumps(updates, sort_keys=True)
        self.assertEqual(
            updates["replay_startup_warmup"],
            {"seconds": 3.0, "frames": 90})
        self.assertEqual(
            updates["post_process_volume_inheritance"],
            {"requested": True, "volume_count": 2})
        self.assertEqual(
            updates["flashlight_ray_traced_shadow_state"]["intent"]["readback_value"]["unserializable_type"],
            "NonJsonSerializable")

    def test_replay_benchmarking_budget_counts_structured_warmup(self):
        self.assertEqual(
            render_recorded_path.calculate_replay_benchmarking_max_num_frames(
                frame_count=3,
                startup_warmup_frames=90,
                settle_frames=2,
                rgb_capture_source="viewport",
                structured_enabled=True),
            944)

    def test_replay_orchestration_setup_budgets_exact_240_frame_viewport_policy(self):
        setup = render_recorded_path.make_replay_orchestration_setup(
            frame_count=1,
            startup_warmup_frames=0,
            settle_frames=0,
            rgb_capture_source="viewport",
            structured_enabled=False)

        self.assertEqual(setup["max_num_frames"], 260)
        self.assertEqual(setup["capture_synchronization"]["mode"], "rgb-only")

    def test_render_recorded_path_metadata_records_rgb_capture_source(self):
        capture_synchronization = render_recorded_path.make_capture_synchronization_metadata(
            rgb_capture_source="viewport",
            structured_enabled=True)
        with tempfile.TemporaryDirectory() as tmpdir:
            args = render_recorded_path.parse_args([
                "--path-file",
                "/tmp/path.json",
                "--live-lighting-mode",
                "realistic",
                "--enable-flashlight",
            ])
            metadata_file = render_recorded_path.write_replay_metadata(
                output_dir=tmpdir,
                args=args,
                recorded_path=make_recorded_path(),
                width=640,
                height=480,
                fps=30.0,
                frame_count=2,
                map_path="/Game/Test/Map",
                rgb_capture_source="viewport",
                capture_synchronization=capture_synchronization)
            with open(metadata_file, "r", encoding="utf-8") as f:
                metadata = json.load(f)

        self.assertEqual(metadata["render"]["rgb_capture_source"], "viewport")
        self.assertEqual(
            metadata["render"]["capture_synchronization"]["mode"],
            "viewport-highres-shot-final-pose")
        self.assertFalse(metadata["render"]["capture_synchronization"]["same_unreal_frame"])
        self.assertEqual(metadata["render"]["camera"]["requested_hfov_degrees"], 80.0)
        self.assertAlmostEqual(metadata["render"]["camera"]["requested_vfov_degrees"], 64.36644377)
        self.assertFalse(metadata["render"]["camera"]["readback"]["runtime_readback_performed"])
        self.assertEqual(
            metadata["render"]["flashlight_profile"]["cone_semantics"]["outer_full_cone_fov_degrees"],
            60.0)
        self.assertFalse(metadata["render"]["camera_light_coverage"]["horizontal_edges_reached"])

    def test_structured_channels_metadata_records_capture_synchronization(self):
        config = render_recorded_path.validate_dataset_config({
            "schema_version": "1.0.0",
            "structured_channels": {
                "channels": ["depth_meters"],
            },
        })
        capture_synchronization = render_recorded_path.make_capture_synchronization_metadata(
            rgb_capture_source="scene-capture",
            structured_enabled=True)

        with tempfile.TemporaryDirectory() as tmpdir:
            metadata_file = render_recorded_path.write_structured_channels_metadata(
                output_dir=tmpdir,
                dataset_config=config,
                capture_synchronization=capture_synchronization)
            with open(metadata_file, "r", encoding="utf-8") as f:
                metadata = json.load(f)

        self.assertEqual(
            metadata["structured_channels"]["capture_synchronization"]["mode"],
            "scene-capture-single-frame")
        self.assertTrue(
            metadata["structured_channels"]["capture_synchronization"]["same_unreal_frame"])

    def test_replay_cleanup_continues_after_component_failure_and_closes_instance(self):
        instance = FakeInstance()
        game = FakeGame()
        failing_component = FakeCleanupComponent(fail_terminate_sp_funcs=True)
        rgb_component = FakeCleanupComponent()
        structured_sensor = object()
        rgb_sensor = object()
        flashlight = object()

        errors = render_recorded_path.cleanup_replay_resources(
            instance=instance,
            game=game,
            camera_components=[rgb_component],
            camera_sensor=rgb_sensor,
            structured_camera_components=[failing_component],
            structured_camera_sensor=structured_sensor,
            flashlight=flashlight)

        self.assertEqual(failing_component.terminate_sp_funcs_count, 1)
        self.assertEqual(failing_component.terminate_count, 1)
        self.assertEqual(rgb_component.terminate_sp_funcs_count, 1)
        self.assertEqual(rgb_component.terminate_count, 1)
        self.assertEqual(
            game.unreal_service.destroyed_actors,
            [structured_sensor, rgb_sensor, flashlight])
        self.assertNotIn("step", instance.events)
        self.assertIn("single_step:False", instance.events)
        self.assertIn("close", instance.events)
        self.assertEqual(
            [error["operation"] for error in errors],
            ["structured_camera_components[0].terminate_sp_funcs"])

    def test_replay_cleanup_never_pings_from_pending_single_step_state(self):
        class PendingFrameInstance(FakeInstance):
            def is_running(self):
                raise AssertionError("worker ping is illegal in request_begin_next_frame")

        instance = PendingFrameInstance()
        component = FakeCleanupComponent()
        errors = render_recorded_path.cleanup_replay_resources(
            instance=instance,
            game=FakeGame(),
            camera_components=[component],
            camera_sensor=None,
            structured_camera_components=[],
            structured_camera_sensor=None,
            flashlight=None)

        self.assertEqual(errors, [])
        self.assertEqual(component.terminate_count, 1)
        self.assertIn("single_step:False", instance.events)
        self.assertEqual(instance.events[-1], "close")

    def test_replay_viewport_frame_capture_moves_live_camera_and_flashlight_before_screenshot(self):
        instance = FakeInstance()
        pawn = FakePawn()
        player_controller = FakePlayerController()
        flashlight = FakeFlashlight()
        spot_light_component = FakeSpotLightComponent()
        viewport_desc = make_viewport_desc(x=3.0)
        command = render_recorded_path.orbit_collection.LightCommand(
            enabled=True,
            intensity=123.0,
            yaw_offset_degrees=4.0,
            pitch_offset_degrees=5.0)
        screenshot_calls = []
        original_request = render_recorded_path.request_viewport_screenshot

        def fake_request(**kwargs):
            screenshot_calls.append(kwargs)
            return {
                "saved": True,
                "command": "Shot filename=\"/tmp/frame.png\" nosuffix",
                "attempts": [],
            }

        render_recorded_path.request_viewport_screenshot = fake_request
        try:
            original_verify = render_recorded_path.verify_replay_viewport_fov
            render_recorded_path.verify_replay_viewport_fov = lambda **kwargs: {
                "verdict": "pass", "dimensions_verdict": "pass"}
            render_recorded_path.capture_replay_viewport_rgb_frame(
                instance=instance,
                game=object(),
                pawn=pawn,
                player_controller=player_controller,
                viewport_desc=viewport_desc,
                width=320,
                height=240,
                flashlight=flashlight,
                spot_light_component=spot_light_component,
                command=command,
                frame_file="/tmp/frame.png",
                settle_frames=0)
        finally:
            render_recorded_path.verify_replay_viewport_fov = original_verify
            render_recorded_path.request_viewport_screenshot = original_request

        self.assertEqual(pawn.locations, [viewport_desc["camera_location"]])
        self.assertEqual(player_controller.rotations, [viewport_desc["camera_rotation"]])
        self.assertEqual(flashlight.poses[0]["NewLocation"], viewport_desc["camera_location"])
        self.assertEqual(flashlight.poses[0]["NewRotation"]["Yaw"], 9.0)
        self.assertEqual(flashlight.poses[0]["NewRotation"]["Pitch"], 9.0)
        self.assertEqual(spot_light_component.intensities, [123.0])
        self.assertEqual(spot_light_component.visibilities, [(True, True)])
        self.assertEqual(screenshot_calls[0]["frame_file"], "/tmp/frame.png")

    def test_viewport_highres_structured_capture_uses_same_sample_viewport_desc(self):
        rendering_service = FakeRenderingService()
        game = FakeGame(rendering_service=rendering_service)
        instance = FakeInstance()
        pawn = FakePawn()
        player_controller = FakePlayerController()
        viewport_desc = make_viewport_desc(x=4.0)
        component = FakeSceneCaptureComponent()
        component_descs = [{
            "name": "depth_meters",
            "component": component,
        }]
        original_execute = render_recorded_path.flashlight_live.try_execute_console_command

        with tempfile.TemporaryDirectory() as tmpdir:
            frame_file = os.path.join(tmpdir, "frame_0000.png")

            def fake_execute_console_command(**kwargs):
                request_file = get_highres_request_file(kwargs["command"])
                with open(request_file, "wb") as f:
                    f.write(b"rgb")
                return True

            render_recorded_path.flashlight_live.try_execute_console_command = fake_execute_console_command
            try:
                screenshot_state = render_recorded_path.request_viewport_screenshot(
                    instance=instance,
                    game=game,
                    player_controller=player_controller,
                    frame_file=frame_file,
                    width=320,
                    height=240,
                    structured_capture_context={
                        "pawn": pawn,
                        "viewport_desc": viewport_desc,
                        "flashlight": None,
                        "spot_light_component": None,
                        "command": None,
                        "camera_sensor": object(),
                        "camera_components": [component],
                        "component_descs": component_descs,
                        "width": 320,
                        "height": 240,
                        "disable_render_history": True,
                        "apply_post_process_volumes": True,
                    })
            finally:
                render_recorded_path.flashlight_live.try_execute_console_command = original_execute

        self.assertTrue(screenshot_state["saved"])
        self.assertIs(
            rendering_service.align_calls[0]["viewport_desc"],
            viewport_desc)
        self.assertEqual(pawn.locations, [viewport_desc["camera_location"]])
        self.assertEqual(player_controller.rotations, [viewport_desc["camera_rotation"]])
        self.assertEqual(component.capture_count, 1)
        self.assertIn("depth_meters", screenshot_state["structured_component_data"])
        self.assertEqual(
            screenshot_state["structured_component_data"]["depth_meters"].item(),
            1.0)
        self.assertTrue(
            screenshot_state["attempts"][0]["structured_capture_frame_boundary"])

    def test_render_recorded_path_allows_startup_warmup_override(self):
        args = render_recorded_path.parse_args([
            "--path-file",
            "/tmp/path.json",
            "--live-lighting-mode",
            "realistic",
            "--startup-warmup-seconds",
            "0",
        ])

        self.assertEqual(
            render_recorded_path.get_replay_startup_warmup_seconds(args=args),
            0.0)

    def test_raw_main_view_warmup_is_opt_in_and_raw_only(self):
        base = ["--path-file", "/tmp/path.json"]
        self.assertEqual(render_recorded_path.parse_args(base).raw_main_view_warmup_frames, 0)
        raw = base + ["--rgb-format", "bayer_rggb16le",
                      "--rgb-capture-source", "scene-capture", "--disable-render-history",
                      "--format-truth", "renderer_scene_color_hdr_then_rggb_sample",
                      "--raw-main-view-warmup-frames", "60"]
        args = render_recorded_path.parse_args(raw)
        self.assertEqual(args.raw_main_view_warmup_frames, 60)
        self.assertTrue(args.disable_auto_exposure)
        self.assertTrue(args.disable_render_history)
        for flags in (["--raw-main-view-warmup-frames", "-1"],
                      ["--raw-main-view-warmup-frames", "60"]):
            with self.subTest(flags=flags), redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:
                    render_recorded_path.parse_args(base + flags)
                self.assertEqual(error.exception.code, 2)

    def test_raw_main_view_warmup_is_in_engine_frame_budget(self):
        kwargs = dict(frame_count=3, startup_warmup_frames=1, settle_frames=2,
                      rgb_capture_source="scene-capture", structured_enabled=False)
        baseline = render_recorded_path.make_replay_orchestration_setup(**kwargs)
        warmed = render_recorded_path.make_replay_orchestration_setup(
            **kwargs, raw_main_view_warmup_frames=60)
        self.assertEqual(warmed["max_num_frames"] - baseline["max_num_frames"], 180)
        self.assertEqual(warmed["capture_synchronization"], baseline["capture_synchronization"])

    def test_render_recorded_path_rejects_non_finite_startup_warmup(self):
        for warmup_args in [
                ["--startup-warmup-seconds", "nan"],
                ["--startup-warmup-seconds", "inf"],
                ["--startup-warmup-seconds", "-1"]]:
            with self.subTest(warmup_args=warmup_args):
                stderr = io.StringIO()
                with redirect_stderr(stderr), self.assertRaises(SystemExit) as cm:
                    render_recorded_path.parse_args(
                        ["--path-file", "/tmp/path.json"] + warmup_args)

                self.assertEqual(cm.exception.code, 2)
                self.assertIn("--startup-warmup-seconds must be a finite non-negative value", stderr.getvalue())

    def test_render_recorded_path_rejects_non_finite_fps(self):
        for fps_args in [
                ["--fps", "nan"],
                ["--fps", "inf"],
                ["--fps", "1e309"],
                ["--fps=-inf"],
                ["--fps=-1e309"]]:
            with self.subTest(fps_args=fps_args):
                stderr = io.StringIO()
                with redirect_stderr(stderr), self.assertRaises(SystemExit) as cm:
                    render_recorded_path.parse_args(
                        ["--path-file", "/tmp/path.json"] + fps_args)

                self.assertEqual(cm.exception.code, 2)
                self.assertIn("--fps must be a finite positive value", stderr.getvalue())

    def test_render_recorded_path_rejects_non_finite_fov_degrees(self):
        for fov_args in [
                ["--fov-degrees", "nan"],
                ["--fov-degrees", "inf"],
                ["--fov-degrees", "1e309"],
                ["--fov-degrees=-inf"],
                ["--fov-degrees=-1e309"]]:
            with self.subTest(fov_args=fov_args):
                stderr = io.StringIO()
                with redirect_stderr(stderr), self.assertRaises(SystemExit) as cm:
                    render_recorded_path.parse_args(
                        ["--path-file", "/tmp/path.json"] + fov_args)

                self.assertEqual(cm.exception.code, 2)
                self.assertIn("--fov-degrees must be a finite positive value", stderr.getvalue())

    def test_collection_provenance_is_written_to_replay_metadata(self):
        digest = "a" * 64
        args = render_recorded_path.parse_args([
            "--path-file", "/tmp/path.json",
            "--camera-hfov", "63",
            "--camera-vfov", "46",
            "--outer-cone-angle", "30",
            "--sequence-run-id", "sequence-1",
            "--condition-id", "ambient_off_source_on",
            "--ambient-state", "off",
            "--source-state", "on",
            "--source-k", "0.5",
            "--calibrated-reference-intensity", "1000",
            "--exposure-contract-intent", "fixed_exposure_requested",
            "--format-truth", "preview_only_final_tone_png",
            "--plan-digest", digest,
            "--input-digest", digest,
        ])
        with tempfile.TemporaryDirectory() as tmpdir:
            metadata_file = render_recorded_path.write_replay_metadata(
                output_dir=tmpdir,
                args=args,
                recorded_path=make_recorded_path(),
                width=320,
                height=240,
                fps=10.0,
                frame_count=2,
                map_path="/Game/Test/Map",
                rgb_capture_source="scene-capture")
            with open(metadata_file, "r", encoding="utf-8") as f:
                provenance = json.load(f)["collection_provenance"]

        self.assertEqual(provenance["sequence_run_id"], "sequence-1")
        self.assertEqual(provenance["condition_id"], "ambient_off_source_on")
        self.assertEqual(provenance["ambient_state"], "off")
        self.assertEqual(provenance["source_state"], "on")
        self.assertEqual(provenance["source_k"], 0.5)
        self.assertEqual(provenance["calibrated_reference_intensity"], 1000.0)
        self.assertEqual(provenance["exposure_contract_intent"], "fixed_exposure_requested")
        self.assertEqual(provenance["camera_intent"]["requested_hfov_degrees"], 63.0)
        self.assertEqual(provenance["camera_intent"]["requested_vfov_degrees"], 46.0)
        self.assertEqual(provenance["cone_intent"]["unreal_outer_half_angle_degrees"], 30.0)
        self.assertEqual(provenance["format_truth"], "preview_only_final_tone_png")
        self.assertEqual(provenance["plan_digest"], digest)
        self.assertEqual(provenance["input_digest"], digest)


class GroupedProductionCaptureTests(unittest.TestCase):
    def test_structured_auxiliary_setup_inherits_raw_transaction_mode(self):
        with open(RENDER_RECORDED_PATH_FILE, encoding="utf-8") as stream:
            text = stream.read()
        setup = text.split("if structured_enabled:", 1)[1].split(
            "command = orbit_collection.LightCommand", 1)[0]
        self.assertIn("production_raw=production_raw", setup)

    def test_grouped_capture_forwards_one_to_one_trusted_descriptors(self):
        instance = mock.MagicMock()
        instance.begin_frame.return_value = mock.MagicMock()
        instance.end_frame.return_value = mock.MagicMock()
        raw_component = object()
        generic_component = object()
        raw_desc = {"component": raw_component, "production_raw": True}
        generic_desc = {"component": generic_component, "production_raw": False}
        groups = [
            {"name": "raw", "camera_sensor": object(),
             "camera_components": [raw_component], "component_descs": [raw_desc],
             "apply_post_process_volumes": False},
            {"name": "structured", "camera_sensor": object(),
             "camera_components": [generic_component], "component_descs": [generic_desc],
             "apply_post_process_volumes": False},
        ]
        with mock.patch.object(render_recorded_path, "align_structured_scene_capture"), \
                mock.patch.object(render_recorded_path, "update_replay_flashlight_pose"), \
                mock.patch.object(render_recorded_path, "read_capture_component_data", return_value={}), \
                mock.patch.object(render_recorded_path.orbit_collection, "try_call_method", return_value=True), \
                mock.patch.object(render_recorded_path.orbit_collection, "capture_scene") as capture, \
                mock.patch.object(render_recorded_path.orbit_collection, "read_runtime_method"), \
                mock.patch.object(render_recorded_path.orbit_collection,
                                  "collect_clid_raw_runtime_evidence", return_value={}):
            render_recorded_path.capture_replay_scene_capture_groups(
                instance, object(), groups, {}, 2, 2, object(), object(), object(), False)

        capture.assert_called_once_with(
            camera_components=[raw_component, generic_component],
            component_descs=[raw_desc, generic_desc],
            disable_render_history=False)


if __name__ == "__main__":
    unittest.main()
