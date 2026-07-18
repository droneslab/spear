#
# Copyright (c) 2025 The SPEAR Development Team. Licensed under the MIT License <http://opensource.org/licenses/MIT>.
# Copyright (c) 2022 Intel. Licensed under the MIT License <http://opensource.org/licenses/MIT>.
#

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import sys

FLASHLIGHT_DIR = os.path.dirname(__file__)
if FLASHLIGHT_DIR not in sys.path:
    sys.path.insert(0, FLASHLIGHT_DIR)

import flashlight_profiles
import path_recording
import run as flashlight_live
import run_orbit_collection as orbit_collection
import spear


DEFAULT_OUTPUT_DIR = os.path.realpath(os.path.join(os.path.dirname(__file__), "recorded_path_output"))
RENDER_HISTORY_BOOLEAN_FLAGS = {"--disable-render-history", "--enable-render-history"}
RGB_CAPTURE_SOURCE_AUTO = "auto"
RGB_CAPTURE_SOURCE_SCENE_CAPTURE = "scene-capture"
RGB_CAPTURE_SOURCE_VIEWPORT = "viewport"
VIEWPORT_RGB_CAPTURE_METHOD_HIGH_RES_SHOT = "highres-shot"
HIGH_RES_SCREENSHOT_SUFFIX_DIGITS = 5
VIEWPORT_SCREENSHOT_WAIT_FRAMES = 8


def parse_args(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--path-file", required=True)
    parser.add_argument("--map", choices=sorted(flashlight_live.MAPS.keys()), default=None)
    parser.add_argument("--map-path", default=None)
    parser.add_argument("--width", type=int, default=None)
    parser.add_argument("--height", type=int, default=None)
    parser.add_argument("--fps", type=float, default=None)
    parser.add_argument("--fov-degrees", type=float, default=None)
    parser.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--keep-existing-output", action="store_true")
    parser.add_argument("--max-frames", type=int, default=None)
    parser.add_argument("--intensity", type=float, default=None)
    parser.add_argument("--attenuation-radius", type=float, default=None)
    parser.add_argument("--indirect-lighting-intensity", type=float, default=None)
    parser.add_argument("--inner-cone-angle", type=float, default=None)
    parser.add_argument("--outer-cone-angle", type=float, default=None)
    parser.add_argument("--source-radius", type=float, default=None)
    parser.add_argument("--soft-source-radius", type=float, default=None)
    flashlight_profiles.add_flashlight_profile_args(parser)
    parser.add_argument("--disable-scene-lights", action="store_true")
    parser.add_argument("--scene-light-intensity-scale", type=float, default=1.0)
    parser.add_argument("--live-lighting-mode", choices=["default", "realistic"], default="default")
    parser.add_argument("--disable-hardware-ray-tracing", action="store_true")
    parser.add_argument("--startup-warmup-seconds", type=float, default=None)
    flashlight_group = parser.add_mutually_exclusive_group()
    flashlight_group.add_argument("--enable-flashlight", dest="disable_flashlight", action="store_false", default=True)
    flashlight_group.add_argument("--disable-flashlight", dest="disable_flashlight", action="store_true")
    auto_exposure_group = parser.add_mutually_exclusive_group()
    auto_exposure_group.add_argument("--disable-auto-exposure", dest="disable_auto_exposure", action="store_true", default=True)
    auto_exposure_group.add_argument("--enable-auto-exposure", dest="disable_auto_exposure", action="store_false")
    render_history_group = parser.add_mutually_exclusive_group()
    render_history_group.add_argument("--disable-render-history", dest="disable_render_history", action="store_true", default=True)
    render_history_group.add_argument("--enable-render-history", dest="disable_render_history", action="store_false")
    parser.add_argument(
        "--rgb-capture-source",
        choices=[RGB_CAPTURE_SOURCE_AUTO, RGB_CAPTURE_SOURCE_SCENE_CAPTURE, RGB_CAPTURE_SOURCE_VIEWPORT],
        default=RGB_CAPTURE_SOURCE_AUTO,
        help=(
            "RGB source for repeat renders. auto uses the live game viewport for realistic beacon replay "
            "and the scene-capture sensor otherwise."))
    parser.add_argument("--settle-frames", type=int, default=2)
    raw_argv = sys.argv[1:] if argv is None else list(argv)
    args = parser.parse_args(argv)
    try:
        flashlight_profiles.apply_profile_to_args(args=args, argv=raw_argv)
    except ValueError as exc:
        parser.error(str(exc))

    explicit_flags = flashlight_profiles.get_explicit_cli_flags(raw_argv)
    if args.live_lighting_mode == "realistic" and not (
            RENDER_HISTORY_BOOLEAN_FLAGS & explicit_flags):
        args.disable_render_history = False

    if args.map is not None and args.map_path is not None:
        parser.error("--map and --map-path are mutually exclusive")
    if args.width is not None and args.width <= 0:
        parser.error("--width must be positive")
    if args.height is not None and args.height <= 0:
        parser.error("--height must be positive")
    if args.fps is not None and (
            not math.isfinite(args.fps) or args.fps <= 0.0):
        parser.error("--fps must be a finite positive value")
    if args.fov_degrees is not None and (
            not math.isfinite(args.fov_degrees) or args.fov_degrees <= 0.0):
        parser.error("--fov-degrees must be a finite positive value")
    if args.max_frames is not None and args.max_frames <= 0:
        parser.error("--max-frames must be positive")
    if not math.isfinite(args.intensity) or args.intensity < 0.0:
        parser.error("--intensity must be a finite non-negative value")
    if not math.isfinite(args.attenuation_radius) or args.attenuation_radius <= 0.0:
        parser.error("--attenuation-radius must be a finite positive value")
    if not math.isfinite(args.indirect_lighting_intensity) or args.indirect_lighting_intensity < 0.0:
        parser.error("--indirect-lighting-intensity must be a finite non-negative value")
    if not math.isfinite(args.inner_cone_angle) or args.inner_cone_angle < 0.0:
        parser.error("--inner-cone-angle must be a finite non-negative value")
    if not math.isfinite(args.outer_cone_angle) or args.outer_cone_angle < args.inner_cone_angle:
        parser.error("--outer-cone-angle must be finite and greater than or equal to --inner-cone-angle")
    if not math.isfinite(args.source_radius) or args.source_radius < 0.0:
        parser.error("--source-radius must be a finite non-negative value")
    if not math.isfinite(args.soft_source_radius) or args.soft_source_radius < 0.0:
        parser.error("--soft-source-radius must be a finite non-negative value")
    if not math.isfinite(args.contact_shadow_length) or args.contact_shadow_length < 0.0:
        parser.error("--contact-shadow-length must be a finite non-negative value")
    if not math.isfinite(args.scene_light_intensity_scale) or args.scene_light_intensity_scale < 0.0:
        parser.error("--scene-light-intensity-scale must be a finite non-negative value")
    if args.startup_warmup_seconds is not None and (
            not math.isfinite(args.startup_warmup_seconds) or args.startup_warmup_seconds < 0.0):
        parser.error("--startup-warmup-seconds must be a finite non-negative value")
    if args.settle_frames < 0:
        parser.error("--settle-frames must be non-negative")
    return args


def get_recorded_map_path(args, recorded_path):
    if args.map_path is not None:
        return args.map_path
    if args.map is not None:
        return flashlight_live.MAPS[args.map]
    map_path = recorded_path.get("map_path")
    if map_path:
        return map_path
    map_name = recorded_path.get("map")
    if map_name in flashlight_live.MAPS:
        return flashlight_live.MAPS[map_name]
    return None


def get_first_sample_camera(recorded_path):
    return path_recording.get_sample_camera(recorded_path["samples"][0])


def get_render_width(args, recorded_path):
    if args.width is not None:
        return int(args.width)
    camera = get_first_sample_camera(recorded_path=recorded_path)
    if camera.get("viewport_size_x") is not None:
        return int(camera["viewport_size_x"])
    return 1280


def get_render_height(args, recorded_path):
    if args.height is not None:
        return int(args.height)
    camera = get_first_sample_camera(recorded_path=recorded_path)
    if camera.get("viewport_size_y") is not None:
        return int(camera["viewport_size_y"])
    return 720


def get_render_fov_degrees(args, recorded_path):
    if args.fov_degrees is not None:
        return float(args.fov_degrees)
    camera = get_first_sample_camera(recorded_path=recorded_path)
    if camera.get("fov_degrees") is not None:
        return float(camera["fov_degrees"])
    return 80.0


def get_render_fps(args, recorded_path):
    if args.fps is not None:
        return float(args.fps)
    return path_recording.get_sample_frame_rate(document=recorded_path, fallback=30.0)


def make_viewport_desc_from_sample(sample, width, height, fov_degrees, post_process_volumes=None):
    camera = path_recording.get_sample_camera(sample=sample)
    return {
        "viewport_size_x": int(width),
        "viewport_size_y": int(height),
        "camera_location": path_recording.to_plain_dict(camera["camera_location"]),
        "camera_rotation": path_recording.to_plain_dict(camera["camera_rotation"]),
        "is_perspective": bool(camera.get("is_perspective", True)),
        "fov_degrees": float(fov_degrees),
        "aspect_ratio": float(width) / float(height),
        "ortho_width": camera.get("ortho_width"),
        "post_process_volumes": list(post_process_volumes or []),
    }


def get_replay_startup_warmup_seconds(args):
    if args.startup_warmup_seconds is not None:
        return float(args.startup_warmup_seconds)
    if flashlight_live.is_realistic_live_mode(args=args):
        return flashlight_live.DEFAULT_REALISTIC_LIVE_WARMUP_SECONDS
    return 0.0


def get_replay_startup_warmup_frame_count(args, fps):
    return int(round(get_replay_startup_warmup_seconds(args=args) * float(fps)))


def get_rgb_capture_source(args):
    if args.rgb_capture_source != RGB_CAPTURE_SOURCE_AUTO:
        return args.rgb_capture_source
    if flashlight_live.is_realistic_live_mode(args=args) and not args.disable_flashlight:
        return RGB_CAPTURE_SOURCE_VIEWPORT
    return RGB_CAPTURE_SOURCE_SCENE_CAPTURE


def build_config(args, recorded_path, width, height, max_num_frames):
    config = spear.get_config(user_config_files=[os.path.realpath(os.path.join(os.path.dirname(__file__), "user_config.yaml"))])
    config.defrost()
    flashlight_live.ensure_legacy_sp_core_ini_config_values(config=config)
    flashlight_live.apply_auto_exposure_config(config=config, args=args)
    flashlight_live.apply_realistic_live_renderer_config(config=config, args=args)
    config.SPEAR.INSTANCE.COMMAND_LINE_ARGS.resx = int(width)
    config.SPEAR.INSTANCE.COMMAND_LINE_ARGS.resy = int(height)
    config.SP_SERVICES.INITIALIZE_ENGINE_SERVICE.OVERRIDE_BENCHMARKING = True
    config.SP_SERVICES.INITIALIZE_ENGINE_SERVICE.BENCHMARKING = True
    config.SP_SERVICES.INITIALIZE_ENGINE_SERVICE.BENCHMARKING_MAX_NUM_FRAMES = int(max_num_frames)
    map_path = get_recorded_map_path(args=args, recorded_path=recorded_path)
    if map_path is not None:
        config.SP_SERVICES.INITIALIZE_ENGINE_SERVICE.OVERRIDE_GAME_DEFAULT_MAP = True
        config.SP_SERVICES.INITIALIZE_ENGINE_SERVICE.GAME_DEFAULT_MAP = map_path
    config.freeze()
    return config


def prepare_output_dirs(output_dir, keep_existing_output):
    if os.path.exists(output_dir) and not keep_existing_output:
        shutil.rmtree(output_dir)
    frames_dir = os.path.join(output_dir, "frames", "rgb")
    os.makedirs(frames_dir, exist_ok=True)
    return frames_dir


def write_replay_metadata(output_dir, args, recorded_path, width, height, fps, frame_count, map_path, rgb_capture_source):
    metadata = {
        "schema_version": "1.0.0",
        "path_file": os.path.realpath(args.path_file),
        "path_schema_version": recorded_path.get("schema_version"),
        "path_type": recorded_path.get("type"),
        "map": args.map if args.map is not None else recorded_path.get("map"),
        "map_path": map_path,
        "render": {
            "width": int(width),
            "height": int(height),
            "fps": float(fps),
            "frame_count": int(frame_count),
            "output_channels": ["rgb"],
            "rgb_capture_source": rgb_capture_source,
            "disable_auto_exposure": bool(args.disable_auto_exposure),
            "disable_flashlight": bool(args.disable_flashlight),
            "disable_scene_lights": bool(args.disable_scene_lights),
            "scene_light_intensity_scale": float(args.scene_light_intensity_scale),
            "startup_warmup_seconds": float(get_replay_startup_warmup_seconds(args=args)),
            "live_lighting_mode": args.live_lighting_mode,
            "flashlight_profile": flashlight_profiles.get_resolved_flashlight_settings(args),
        },
        "recording_settings": path_recording.to_plain_dict(recorded_path.get("recording_settings", {})),
    }
    metadata_file = os.path.join(output_dir, "metadata.json")
    with open(metadata_file, "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2, sort_keys=True)
        f.write("\n")
    return metadata_file


def make_replay_runtime_metadata_updates(
        args,
        runtime_render_config_state,
        scene_light_state,
        startup_warmup_frames,
        post_process_volumes,
        light_ray_traced_shadow_state):
    return orbit_collection.to_json_metadata_value({
        "runtime_render_config_state": runtime_render_config_state,
        "scene_light_state": scene_light_state,
        "replay_startup_warmup": {
            "seconds": float(get_replay_startup_warmup_seconds(args=args)),
            "frames": int(startup_warmup_frames),
        },
        "post_process_volume_inheritance": {
            "requested": True,
            "volume_count": int(len(post_process_volumes)),
        },
        "flashlight_ray_traced_shadow_state": light_ray_traced_shadow_state,
    })


def set_replay_viewport_pose(pawn, player_controller, viewport_desc):
    pawn.K2_SetActorLocation(NewLocation=viewport_desc["camera_location"])
    player_controller.SetControlRotation(NewRotation=viewport_desc["camera_rotation"])


def set_replay_camera_fov(player_controller, fov_degrees):
    state = {
        "requested": float(fov_degrees),
        "applied": False,
    }
    for property_name in (
            "PlayerCameraManager.ViewTarget.POV.fOV",
            "PlayerCameraManager.ViewTarget.POV.firstPersonFOV"):
        try:
            player_controller.set_property_value(property_name, float(fov_degrees))
            state["applied"] = True
        except Exception:
            pass
    player_camera_manager = getattr(player_controller, "PlayerCameraManager", None)
    if player_camera_manager is not None:
        state["applied"] = (
            state["applied"]
            or flashlight_live.try_call_method(
                player_camera_manager,
                "SetFOV",
                NewFOV=float(fov_degrees)))
    state["applied"] = (
        state["applied"]
        or flashlight_live.try_call_method(
            player_controller,
            "ConsoleCommand",
            Command=f"fov {float(fov_degrees)}",
            bWriteToLog=True)
        or flashlight_live.try_call_method(
            player_controller,
            "ConsoleCommand",
            Cmd=f"fov {float(fov_degrees)}",
            bWriteToLog=True))
    return state


def step_live_viewport_frame(
        instance,
        pawn,
        player_controller,
        viewport_desc,
        flashlight,
        spot_light_component,
        command):
    with instance.begin_frame():
        set_replay_viewport_pose(
            pawn=pawn,
            player_controller=player_controller,
            viewport_desc=viewport_desc)
        if flashlight is not None and spot_light_component is not None:
            flashlight.K2_SetActorLocationAndRotation(
                NewLocation=viewport_desc["camera_location"],
                NewRotation=orbit_collection.build_light_rotation(
                    camera_rotation=viewport_desc["camera_rotation"],
                    command=command),
                bSweep=False,
                bTeleport=True)
            orbit_collection.set_light_enabled(
                spot_light_component=spot_light_component,
                command=command)
    with instance.end_frame(single_step=True):
        pass


def run_live_viewport_warmup(
        instance,
        pawn,
        player_controller,
        viewport_desc,
        flashlight,
        spot_light_component,
        command,
        frame_count):
    for _ in range(int(frame_count)):
        step_live_viewport_frame(
            instance=instance,
            pawn=pawn,
            player_controller=player_controller,
            viewport_desc=viewport_desc,
            flashlight=flashlight,
            spot_light_component=spot_light_component,
            command=command)


def make_viewport_screenshot_request_file(frame_file):
    frame_file = os.path.realpath(frame_file)
    frame_dir, frame_name = os.path.split(frame_file)
    return os.path.join(frame_dir, f".spear_viewport_capture_{frame_name}")


def make_high_res_screenshot_duplicate_file(frame_file, suffix_index=0):
    root, ext = os.path.splitext(os.path.realpath(frame_file))
    return f"{root}{int(suffix_index):0{HIGH_RES_SCREENSHOT_SUFFIX_DIGITS}d}{ext}"


def find_high_res_screenshot_duplicate_files(frame_file):
    frame_file = os.path.realpath(frame_file)
    frame_dir, frame_name = os.path.split(frame_file)
    if not os.path.isdir(frame_dir):
        return []
    stem, ext = os.path.splitext(frame_name)
    duplicate_pattern = re.compile(
        rf"^{re.escape(stem)}\d{{{HIGH_RES_SCREENSHOT_SUFFIX_DIGITS}}}{re.escape(ext)}$")
    return [
        os.path.join(frame_dir, candidate_name)
        for candidate_name in sorted(os.listdir(frame_dir))
        if duplicate_pattern.match(candidate_name)
    ]


def make_viewport_screenshot_cleanup_state():
    return {
        "promoted_duplicate_files": [],
        "removed_duplicate_files": [],
    }


def merge_viewport_screenshot_cleanup_state(target, source):
    target["promoted_duplicate_files"].extend(source.get("promoted_duplicate_files", []))
    target["removed_duplicate_files"].extend(source.get("removed_duplicate_files", []))
    return target


def remove_high_res_screenshot_duplicates(frame_file):
    cleanup_state = make_viewport_screenshot_cleanup_state()
    for duplicate_file in find_high_res_screenshot_duplicate_files(frame_file=frame_file):
        if os.path.exists(duplicate_file):
            os.remove(duplicate_file)
            cleanup_state["removed_duplicate_files"].append(os.path.realpath(duplicate_file))
    return cleanup_state


def normalize_high_res_screenshot_output(frame_file):
    frame_file = os.path.realpath(frame_file)
    cleanup_state = make_viewport_screenshot_cleanup_state()
    saved = os.path.exists(frame_file) and os.path.getsize(frame_file) > 0
    duplicate_files = find_high_res_screenshot_duplicate_files(frame_file=frame_file)
    if not saved:
        for duplicate_file in duplicate_files:
            if os.path.exists(duplicate_file) and os.path.getsize(duplicate_file) > 0:
                os.replace(duplicate_file, frame_file)
                cleanup_state["promoted_duplicate_files"].append(os.path.realpath(duplicate_file))
                saved = True
                break
    if saved:
        merge_viewport_screenshot_cleanup_state(
            cleanup_state,
            remove_high_res_screenshot_duplicates(frame_file=frame_file))
    return {
        "saved": saved,
        "cleanup": cleanup_state,
    }


def finalize_viewport_screenshot_output(request_file, frame_file):
    request_file = os.path.realpath(request_file)
    frame_file = os.path.realpath(frame_file)
    request_state = normalize_high_res_screenshot_output(frame_file=request_file)
    cleanup_state = request_state["cleanup"]
    if not request_state["saved"]:
        return {
            "saved": False,
            "cleanup": cleanup_state,
        }
    if os.path.exists(frame_file):
        os.remove(frame_file)
    os.replace(request_file, frame_file)
    merge_viewport_screenshot_cleanup_state(
        cleanup_state,
        remove_high_res_screenshot_duplicates(frame_file=request_file))
    merge_viewport_screenshot_cleanup_state(
        cleanup_state,
        remove_high_res_screenshot_duplicates(frame_file=frame_file))
    return {
        "saved": os.path.exists(frame_file) and os.path.getsize(frame_file) > 0,
        "cleanup": cleanup_state,
    }


def summarize_viewport_screenshot_cleanup(cleanup_state):
    return {
        "promoted_duplicate_count": len(cleanup_state.get("promoted_duplicate_files", [])),
        "removed_duplicate_count": len(cleanup_state.get("removed_duplicate_files", [])),
        "promoted_duplicate_files": cleanup_state.get("promoted_duplicate_files", []),
        "removed_duplicate_files": cleanup_state.get("removed_duplicate_files", []),
    }


def make_viewport_screenshot_commands(frame_file, width, height):
    screenshot_file = os.path.realpath(make_viewport_screenshot_request_file(frame_file=frame_file)).replace("\\", "/")
    return [
        f'HighResShot {int(width)}x{int(height)} filename="{screenshot_file}"',
    ]


def wait_for_viewport_screenshot(instance, frame_file, max_wait_frames=VIEWPORT_SCREENSHOT_WAIT_FRAMES):
    cleanup_state = make_viewport_screenshot_cleanup_state()
    for wait_frame in range(int(max_wait_frames) + 1):
        output_state = normalize_high_res_screenshot_output(frame_file=frame_file)
        merge_viewport_screenshot_cleanup_state(cleanup_state, output_state["cleanup"])
        if output_state["saved"]:
            return {
                "saved": True,
                "wait_frames": wait_frame,
                "cleanup": cleanup_state,
            }
        if wait_frame == max_wait_frames:
            break
        with instance.begin_frame():
            pass
        with instance.end_frame(single_step=True):
            pass
    return {
        "saved": False,
        "wait_frames": int(max_wait_frames),
        "cleanup": cleanup_state,
    }


def request_viewport_screenshot(instance, game, player_controller, frame_file, width, height):
    request_file = make_viewport_screenshot_request_file(frame_file=frame_file)
    cleanup_state = make_viewport_screenshot_cleanup_state()
    if os.path.exists(frame_file):
        os.remove(frame_file)
    if os.path.exists(request_file):
        os.remove(request_file)
    merge_viewport_screenshot_cleanup_state(
        cleanup_state,
        remove_high_res_screenshot_duplicates(frame_file=frame_file))
    merge_viewport_screenshot_cleanup_state(
        cleanup_state,
        remove_high_res_screenshot_duplicates(frame_file=request_file))
    attempts = []
    for command in make_viewport_screenshot_commands(frame_file=frame_file, width=width, height=height):
        with instance.begin_frame():
            applied = flashlight_live.try_execute_console_command(
                game=game,
                player_controller=player_controller,
                command=command)
        with instance.end_frame(single_step=True):
            pass
        wait_state = wait_for_viewport_screenshot(
            instance=instance,
            frame_file=request_file)
        merge_viewport_screenshot_cleanup_state(cleanup_state, wait_state["cleanup"])
        output_state = finalize_viewport_screenshot_output(
            request_file=request_file,
            frame_file=frame_file)
        merge_viewport_screenshot_cleanup_state(cleanup_state, output_state["cleanup"])
        attempts.append({
            "method": VIEWPORT_RGB_CAPTURE_METHOD_HIGH_RES_SHOT,
            "command": command,
            "request_file": os.path.realpath(request_file),
            "output_file": os.path.realpath(frame_file),
            "applied": applied,
            "saved": output_state["saved"],
            "wait_frames": wait_state["wait_frames"],
            "cleanup": summarize_viewport_screenshot_cleanup(cleanup_state),
        })
        if output_state["saved"]:
            return {
                "saved": True,
                "method": VIEWPORT_RGB_CAPTURE_METHOD_HIGH_RES_SHOT,
                "command": command,
                "attempts": attempts,
                "cleanup": summarize_viewport_screenshot_cleanup(cleanup_state),
            }
    return {
        "saved": False,
        "method": None,
        "command": None,
        "attempts": attempts,
        "cleanup": summarize_viewport_screenshot_cleanup(cleanup_state),
    }


def capture_replay_viewport_rgb_frame(
        instance,
        game,
        pawn,
        player_controller,
        viewport_desc,
        width,
        height,
        flashlight,
        spot_light_component,
        command,
        frame_file,
        settle_frames):
    step_live_viewport_frame(
        instance=instance,
        pawn=pawn,
        player_controller=player_controller,
        viewport_desc=viewport_desc,
        flashlight=flashlight,
        spot_light_component=spot_light_component,
        command=command)
    run_live_viewport_warmup(
        instance=instance,
        pawn=pawn,
        player_controller=player_controller,
        viewport_desc=viewport_desc,
        flashlight=flashlight,
        spot_light_component=spot_light_component,
        command=command,
        frame_count=max(int(settle_frames), 0))
    screenshot_state = request_viewport_screenshot(
        instance=instance,
        game=game,
        player_controller=player_controller,
        frame_file=frame_file,
        width=width,
        height=height)
    if not screenshot_state["saved"]:
        raise RuntimeError(
            "Unable to save live viewport RGB frame. Screenshot attempts: "
            f"{screenshot_state['attempts']}")
    return screenshot_state


def run_render(args):
    recorded_path = path_recording.read_recorded_path(path_file=args.path_file)
    samples = list(recorded_path["samples"])
    if args.max_frames is not None:
        samples = samples[:args.max_frames]
    if not samples:
        raise RuntimeError("Recorded path has no samples to render.")

    width = get_render_width(args=args, recorded_path=recorded_path)
    height = get_render_height(args=args, recorded_path=recorded_path)
    fov_degrees = get_render_fov_degrees(args=args, recorded_path=recorded_path)
    fps = get_render_fps(args=args, recorded_path=recorded_path)
    rgb_capture_source = get_rgb_capture_source(args=args)
    frame_count = len(samples)
    startup_warmup_frames = get_replay_startup_warmup_frame_count(args=args, fps=fps)
    map_path = get_recorded_map_path(args=args, recorded_path=recorded_path)
    frames_dir = prepare_output_dirs(output_dir=args.output_dir, keep_existing_output=args.keep_existing_output)
    video_file = os.path.join(args.output_dir, "rgb.mp4")
    per_frame_budget = max(args.settle_frames, 0) + (
        VIEWPORT_SCREENSHOT_WAIT_FRAMES + 4
        if rgb_capture_source == RGB_CAPTURE_SOURCE_VIEWPORT
        else 2)
    max_num_frames = frame_count * per_frame_budget + startup_warmup_frames + 16

    config = build_config(
        args=args,
        recorded_path=recorded_path,
        width=width,
        height=height,
        max_num_frames=max_num_frames)
    spear.configure_system(config=config)
    instance = spear.Instance(config=config)
    game = instance.get_game()
    camera_sensor = None
    camera_components = []
    flashlight = None
    spot_light_component = None
    player_controller = None
    pawn = None
    viewport_capture_diagnostics = {
        "source": rgb_capture_source,
        "capture_method": (
            VIEWPORT_RGB_CAPTURE_METHOD_HIGH_RES_SHOT
            if rgb_capture_source == RGB_CAPTURE_SOURCE_VIEWPORT
            else None),
        "fov_state": None,
        "cleanup": {
            "promoted_duplicate_count": 0,
            "removed_duplicate_count": 0,
        },
        "screenshot_commands": [],
    }

    try:
        with instance.begin_frame():
            player_controller = flashlight_live.get_player_controller(game=game)
            pawn = player_controller.K2_GetPawn()
            runtime_render_config_state = flashlight_live.apply_live_runtime_render_config(
                game=game,
                player_controller=player_controller,
                args=args)
            live_viewport_desc = game.rendering_service.get_current_viewport_desc(only_get_pose=False)
            post_process_volumes = list(live_viewport_desc.get("post_process_volumes", []))
            initial_viewport_desc = make_viewport_desc_from_sample(
                sample=samples[0],
                width=width,
                height=height,
                fov_degrees=fov_degrees,
                post_process_volumes=post_process_volumes)
            scene_light_state = {
                "disabled_components": 0,
                "scaled_components": 0,
                "skipped_components": 0,
                "scale": args.scene_light_intensity_scale,
            }
            if args.disable_scene_lights:
                scene_light_state["disabled_components"] = flashlight_live.disable_scene_lights(game=game)
            elif args.scene_light_intensity_scale != 1.0:
                scaled_components, skipped_components = flashlight_live.scale_scene_light_intensities(
                    game=game,
                    intensity_scale=args.scene_light_intensity_scale)
                scene_light_state["scaled_components"] = scaled_components
                scene_light_state["skipped_components"] = skipped_components

            if rgb_capture_source == RGB_CAPTURE_SOURCE_SCENE_CAPTURE:
                camera_sensor, component_descs, camera_components = orbit_collection.setup_camera_sensor(
                    game=game,
                    width=width,
                    height=height,
                    initial_viewport_desc=initial_viewport_desc,
                    disable_render_history=args.disable_render_history,
                    scene_off_lighting_isolation=False,
                    apply_post_process_volumes=True)
            else:
                component_descs = []
                viewport_capture_diagnostics["fov_state"] = set_replay_camera_fov(
                    player_controller=player_controller,
                    fov_degrees=fov_degrees)
                set_replay_viewport_pose(
                    pawn=pawn,
                    player_controller=player_controller,
                    viewport_desc=initial_viewport_desc)

            command = orbit_collection.LightCommand(
                enabled=not args.disable_flashlight,
                intensity=float(args.intensity),
                yaw_offset_degrees=0.0,
                pitch_offset_degrees=0.0)
            light_ray_traced_shadow_state = None
            if not args.disable_flashlight:
                flashlight, spot_light_component = orbit_collection.spawn_flashlight(
                    game=game,
                    location=initial_viewport_desc["camera_location"],
                    rotation=initial_viewport_desc["camera_rotation"],
                    args=args,
                    command=command,
                    stable_name="Debug/RecordedPathReplayFlashlight")
                light_ray_traced_shadow_state = flashlight_live.apply_live_spot_light_ray_traced_shadow_intent(
                    spot_light_component=spot_light_component,
                    args=args,
                    runtime_render_config_state=runtime_render_config_state)
        with instance.end_frame(single_step=True):
            pass

        if rgb_capture_source == RGB_CAPTURE_SOURCE_SCENE_CAPTURE:
            orbit_collection.discard_warmup_captures(
                instance=instance,
                game=game,
                camera_sensor=camera_sensor,
                camera_components=camera_components,
                component_descs=component_descs,
                viewport_desc=initial_viewport_desc,
                width=width,
                height=height,
                flashlight=flashlight,
                spot_light_component=spot_light_component,
                command=command,
                disable_render_history=args.disable_render_history,
                num_captures=startup_warmup_frames,
                apply_post_process_volumes=True)
            orbit_collection.discard_warmup_captures(
                instance=instance,
                game=game,
                camera_sensor=camera_sensor,
                camera_components=camera_components,
                component_descs=component_descs,
                viewport_desc=initial_viewport_desc,
                width=width,
                height=height,
                flashlight=flashlight,
                spot_light_component=spot_light_component,
                command=command,
                disable_render_history=args.disable_render_history,
                num_captures=max(args.settle_frames, 0),
                apply_post_process_volumes=True)
        else:
            run_live_viewport_warmup(
                instance=instance,
                pawn=pawn,
                player_controller=player_controller,
                viewport_desc=initial_viewport_desc,
                flashlight=flashlight,
                spot_light_component=spot_light_component,
                command=command,
                frame_count=startup_warmup_frames + max(args.settle_frames, 0))

        for frame_index, sample in enumerate(samples):
            viewport_desc = make_viewport_desc_from_sample(
                sample=sample,
                width=width,
                height=height,
                fov_degrees=fov_degrees,
                post_process_volumes=post_process_volumes)
            frame_file = os.path.join(frames_dir, f"frame_{frame_index:04d}.png")
            if rgb_capture_source == RGB_CAPTURE_SOURCE_SCENE_CAPTURE:
                component_data = orbit_collection.capture_orbit_frame(
                    instance=instance,
                    game=game,
                    camera_sensor=camera_sensor,
                    camera_components=camera_components,
                    component_descs=component_descs,
                    viewport_desc=viewport_desc,
                    width=width,
                    height=height,
                    flashlight=flashlight,
                    spot_light_component=spot_light_component,
                    command=command,
                    disable_render_history=args.disable_render_history,
                    apply_post_process_volumes=True)
                rgb_component_desc = orbit_collection.get_rgb_capture_component_desc(component_descs=component_descs)
                rgb_frame = orbit_collection.visualize_rgb(
                    data=component_data["rgb"],
                    capture_profile=rgb_component_desc["capture_profile"])
                orbit_collection.import_cv2().imwrite(frame_file, rgb_frame)
            else:
                screenshot_state = capture_replay_viewport_rgb_frame(
                    instance=instance,
                    game=game,
                    pawn=pawn,
                    player_controller=player_controller,
                    viewport_desc=viewport_desc,
                    width=width,
                    height=height,
                    flashlight=flashlight,
                    spot_light_component=spot_light_component,
                    command=command,
                    frame_file=frame_file,
                    settle_frames=args.settle_frames)
                viewport_capture_diagnostics["screenshot_commands"].append({
                    "frame_index": frame_index,
                    "method": screenshot_state["method"],
                    "command": screenshot_state["command"],
                    "cleanup": screenshot_state["cleanup"],
                    "attempts": screenshot_state["attempts"],
                })
                viewport_capture_diagnostics["cleanup"]["promoted_duplicate_count"] += (
                    screenshot_state["cleanup"]["promoted_duplicate_count"])
                viewport_capture_diagnostics["cleanup"]["removed_duplicate_count"] += (
                    screenshot_state["cleanup"]["removed_duplicate_count"])
            if frame_index % max(int(round(fps)), 1) == 0:
                spear.log(f"Rendered recorded-path frame {frame_index + 1}/{frame_count}: {frame_file}")

        wrote_video = orbit_collection.write_video(
            frames_dir=frames_dir,
            video_file=video_file,
            frame_count=frame_count,
            fps=fps)
        if wrote_video:
            spear.log("Wrote recorded-path video: ", video_file)
        metadata_file = write_replay_metadata(
            output_dir=args.output_dir,
            args=args,
            recorded_path=recorded_path,
            width=width,
            height=height,
            fps=fps,
            frame_count=frame_count,
            map_path=map_path,
            rgb_capture_source=rgb_capture_source)
        orbit_collection.update_setting_metadata(
            metadata_file=metadata_file,
            updates=make_replay_runtime_metadata_updates(
                args=args,
                runtime_render_config_state=runtime_render_config_state,
                scene_light_state=scene_light_state,
                startup_warmup_frames=startup_warmup_frames,
                post_process_volumes=post_process_volumes,
                light_ray_traced_shadow_state=light_ray_traced_shadow_state)
            | {
                "viewport_rgb_capture": orbit_collection.to_json_metadata_value(
                    viewport_capture_diagnostics),
            })
        spear.log("Wrote recorded-path frames: ", frames_dir)

    finally:
        if instance.is_running():
            with instance.begin_frame():
                pass
            with instance.end_frame(single_step=True):
                for component in camera_components:
                    component.terminate_sp_funcs()
                    component.Terminate()
                if camera_sensor is not None:
                    game.unreal_service.destroy_actor(actor=camera_sensor)
                if flashlight is not None:
                    game.unreal_service.destroy_actor(actor=flashlight)
            instance.step()
        instance.close()


if __name__ == "__main__":
    run_render(args=parse_args())
    spear.log("Done.")
