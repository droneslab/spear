import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr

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
    flashlight_profile_desc = {"profile_name": "real_handheld_16in_16in"}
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
    def test_recorded_path_schema_round_trips_and_keeps_replay_channels_explicit(self):
        document = make_recorded_path()

        self.assertTrue(path_recording.validate_recorded_path(document))
        self.assertEqual(document["type"], "spear.teleop_camera_path")
        self.assertEqual(document["recording_settings"]["lighting"]["disable_flashlight"], True)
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
            request_file = render_recorded_path.make_viewport_screenshot_request_file(
                frame_file=frame_file)
            duplicate_file = render_recorded_path.make_high_res_screenshot_duplicate_file(
                frame_file=request_file)
            stale_frame_duplicate_file = render_recorded_path.make_high_res_screenshot_duplicate_file(
                frame_file=frame_file)
            with open(stale_frame_duplicate_file, "wb") as f:
                f.write(b"stale")

            def fake_execute_console_command(**kwargs):
                issued_commands.append(kwargs["command"])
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
            self.assertFalse(os.path.exists(request_file))
            self.assertFalse(os.path.exists(duplicate_file))
            self.assertFalse(os.path.exists(stale_frame_duplicate_file))
            self.assertEqual(screenshot_state["cleanup"]["removed_duplicate_count"], 2)

    def test_request_viewport_screenshot_promotes_highres_duplicate_to_canonical(self):
        instance = FakeInstance()
        original_execute = render_recorded_path.flashlight_live.try_execute_console_command

        with tempfile.TemporaryDirectory() as tmpdir:
            frame_file = os.path.join(tmpdir, "frame_0000.png")
            request_file = render_recorded_path.make_viewport_screenshot_request_file(
                frame_file=frame_file)
            duplicate_file = render_recorded_path.make_high_res_screenshot_duplicate_file(
                frame_file=request_file)

            def fake_execute_console_command(**kwargs):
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
            self.assertFalse(os.path.exists(request_file))
            self.assertFalse(os.path.exists(duplicate_file))
            self.assertEqual(screenshot_state["cleanup"]["promoted_duplicate_count"], 1)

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
            248)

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
                width=320,
                height=240,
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
        self.assertIn("step", instance.events)
        self.assertIn("close", instance.events)
        self.assertEqual(
            [error["operation"] for error in errors],
            ["structured_camera_components[0].terminate_sp_funcs"])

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
            request_file = render_recorded_path.make_viewport_screenshot_request_file(
                frame_file=frame_file)

            def fake_execute_console_command(**kwargs):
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


if __name__ == "__main__":
    unittest.main()
