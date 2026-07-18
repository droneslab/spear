import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr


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
    def __init__(self):
        self.events = []

    def begin_frame(self):
        return FakeFrameContext(events=self.events, name="begin_frame")

    def end_frame(self, single_step=False):
        self.events.append(f"single_step:{single_step}")
        return FakeFrameContext(events=self.events, name="end_frame")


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

    def test_render_recorded_path_metadata_records_rgb_capture_source(self):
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
                rgb_capture_source="viewport")
            with open(metadata_file, "r", encoding="utf-8") as f:
                metadata = json.load(f)

        self.assertEqual(metadata["render"]["rgb_capture_source"], "viewport")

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
