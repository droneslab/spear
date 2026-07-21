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

import numpy as np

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
CAPTURE_SYNCHRONIZATION_SCENE_CAPTURE_SINGLE_FRAME = "scene-capture-single-frame"
CAPTURE_SYNCHRONIZATION_VIEWPORT_HIGHRES_FINAL_POSE = "viewport-highres-shot-final-pose"
CAPTURE_SYNCHRONIZATION_RGB_ONLY = "rgb-only"
HIGH_RES_SCREENSHOT_SUFFIX_DIGITS = 5
VIEWPORT_SCREENSHOT_WAIT_FRAMES = 8
DATASET_CONFIG_SCHEMA_VERSION = "1.0.0"
KITTI_CAMERA_FROM_UNREAL_CAMERA = np.array([
    [0.0, 1.0, 0.0],
    [0.0, 0.0, -1.0],
    [1.0, 0.0, 0.0],
], dtype=np.float64)


def _channel_descriptor(
        name,
        component_long_name=None,
        source_name=None,
        dtype=None,
        shape=None,
        native_dtype=None,
        native_shape=None,
        preview_kind="rgb",
        aliases=(),
        derivation=None,
        dependencies=()):
    return {
        "name": name,
        "component_long_name": component_long_name,
        "source_name": source_name or name,
        "dtype": dtype,
        "shape": shape,
        "native_dtype": native_dtype or dtype,
        "native_shape": native_shape or shape,
        "preview_kind": preview_kind,
        "aliases": tuple(aliases),
        "derivation": derivation,
        "dependencies": tuple(dependencies),
    }


STRUCTURED_NATIVE_CHANNEL_DESCS = [
    _channel_descriptor(
        "depth_meters",
        component_long_name="DefaultSceneRoot.sp_depth_meters_",
        dtype="float16",
        shape="height,width,1",
        native_dtype="float32",
        native_shape="height,width",
        preview_kind="depth"),
    _channel_descriptor(
        "world_normal",
        component_long_name="DefaultSceneRoot.world_normal_",
        dtype="float16",
        shape="height,width,4",
        native_dtype="float32",
        native_shape="height,width,channels",
        preview_kind="normal"),
    _channel_descriptor(
        "world_position",
        component_long_name="DefaultSceneRoot.sp_world_position_",
        dtype="float16",
        shape="height,width,4",
        native_dtype="float32",
        native_shape="height,width,channels",
        preview_kind="position"),
    _channel_descriptor(
        "diffuse_color",
        component_long_name="DefaultSceneRoot.diffuse_color_",
        dtype="float16",
        shape="height,width,4",
        native_dtype="float32",
        native_shape="height,width,channels",
        preview_kind="float_rgb",
        aliases=("albedo",)),
    _channel_descriptor(
        "roughness",
        component_long_name="DefaultSceneRoot.roughness_",
        dtype="float16",
        shape="height,width,4",
        native_dtype="float32",
        native_shape="height,width,channels",
        preview_kind="scalar"),
    _channel_descriptor(
        "metallic",
        component_long_name="DefaultSceneRoot.metallic_",
        dtype="float16",
        shape="height,width,4",
        native_dtype="float32",
        native_shape="height,width,channels",
        preview_kind="scalar"),
    _channel_descriptor(
        "specular_for_lighting",
        component_long_name="DefaultSceneRoot.specular_for_lighting_",
        dtype="float16",
        shape="height,width,4",
        native_dtype="float32",
        native_shape="height,width,channels",
        preview_kind="scalar"),
    _channel_descriptor(
        "material_ao",
        component_long_name="DefaultSceneRoot.material_ao_",
        dtype="float16",
        shape="height,width,4",
        native_dtype="float32",
        native_shape="height,width,channels",
        preview_kind="scalar"),
    _channel_descriptor(
        "unlit",
        component_long_name="DefaultSceneRoot.sp_unlit_uint8_",
        dtype="uint8",
        shape="height,width,4",
        preview_kind="bgra"),
    _channel_descriptor(
        "object_ids_raw",
        component_long_name="DefaultSceneRoot.sp_object_ids_uint8_",
        source_name="object_ids_uint8",
        dtype="uint8",
        shape="height,width,4",
        preview_kind="object_ids",
        aliases=("object_ids_bgra_uint8",)),
    _channel_descriptor(
        "object_ids",
        component_long_name="DefaultSceneRoot.sp_object_ids_uint8_",
        source_name="object_ids_uint8",
        dtype="uint32",
        shape="height,width",
        native_dtype="uint8",
        native_shape="height,width,4",
        preview_kind="id_map",
        derivation="Decoded from the native BGRA uint8 object-id capture buffer."),
]
STRUCTURED_DERIVED_CHANNEL_DESCS = [
    _channel_descriptor(
        "non_diffuse_residual",
        dtype="float32",
        shape="height,width,channels",
        preview_kind="float_rgb",
        derivation=(
            "diffuse_and_specular_post_process_input_2 minus "
            "diffuse_only_post_process_input_2."),
        dependencies=(
            "diffuse_and_specular_post_process_input_2",
            "diffuse_only_post_process_input_2")),
]
STRUCTURED_INTERNAL_SOURCE_DESCS = {
    "diffuse_and_specular_post_process_input_2": _channel_descriptor(
        "diffuse_and_specular_post_process_input_2",
        component_long_name="DefaultSceneRoot.diffuse_and_specular_post_process_input_2_",
        dtype="float32",
        shape="height,width,channels",
        preview_kind="float_rgb"),
    "diffuse_only_post_process_input_2": _channel_descriptor(
        "diffuse_only_post_process_input_2",
        component_long_name="DefaultSceneRoot.diffuse_only_post_process_input_2_",
        dtype="float32",
        shape="height,width,channels",
        preview_kind="float_rgb"),
}
STRUCTURED_UNSUPPORTED_CHANNELS = {
    "semantic_ids": "Generic semantic IDs need explicit scene-specific mapping; no native SPEAR capture component is available.",
}
STRUCTURED_CHANNEL_REGISTRY = {}
for _desc in STRUCTURED_NATIVE_CHANNEL_DESCS + STRUCTURED_DERIVED_CHANNEL_DESCS:
    STRUCTURED_CHANNEL_REGISTRY[_desc["name"]] = _desc
    for _alias in _desc["aliases"]:
        STRUCTURED_CHANNEL_REGISTRY[_alias] = _desc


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
    parser.add_argument("--dataset-config", default=None)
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


def load_dataset_config(dataset_config_file):
    if dataset_config_file is None:
        return make_default_dataset_config()
    dataset_config_file = os.path.realpath(dataset_config_file)
    with open(dataset_config_file, "r", encoding="utf-8") as f:
        raw_config = json.load(f)
    return validate_dataset_config(raw_config=raw_config, dataset_config_file=dataset_config_file)


def make_default_dataset_config():
    return {
        "schema_version": DATASET_CONFIG_SCHEMA_VERSION,
        "dataset_config_file": None,
        "trajectory": {
            "kitti_poses": False,
        },
        "structured_channels": {
            "enabled": False,
            "channels": [],
            "save_previews": False,
            "allow_unsupported": False,
            "requested": [],
            "unsupported": [],
            "descriptors": [],
        },
    }


def _require_bool(value, context):
    if not isinstance(value, bool):
        raise ValueError(f"{context} must be a boolean.")
    return value


def _optional_bool(raw_config, key, default, context):
    if key not in raw_config:
        return default
    return _require_bool(raw_config[key], context)


def _as_string_list(value, context):
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError(f"{context} must be a list of strings.")
    return list(value)


def get_structured_channel_desc(channel_name):
    return STRUCTURED_CHANNEL_REGISTRY.get(channel_name)


def normalize_structured_channels_config(raw_structured):
    if raw_structured is None:
        raw_structured = {}
    if isinstance(raw_structured, list):
        raw_structured = {
            "enabled": True,
            "channels": raw_structured,
        }
    if not isinstance(raw_structured, dict):
        raise ValueError("structured_channels must be an object or list of channel names.")

    channels = _as_string_list(raw_structured.get("channels", []), "structured_channels.channels")
    derived_channels = _as_string_list(
        raw_structured.get("derived_channels", []),
        "structured_channels.derived_channels")
    requested_channels = channels + derived_channels
    enabled = _optional_bool(
        raw_config=raw_structured,
        key="enabled",
        default=bool(requested_channels),
        context="structured_channels.enabled")
    if "save_previews" in raw_structured:
        save_previews = _require_bool(
            raw_structured["save_previews"],
            "structured_channels.save_previews")
    elif "previews" in raw_structured:
        save_previews = _require_bool(
            raw_structured["previews"],
            "structured_channels.previews")
    else:
        save_previews = raw_structured.get("preview_format") == "png"
    if "allow_unsupported" in raw_structured:
        allow_unsupported = _require_bool(
            raw_structured["allow_unsupported"],
            "structured_channels.allow_unsupported")
    elif "report_unsupported" in raw_structured:
        allow_unsupported = _require_bool(
            raw_structured["report_unsupported"],
            "structured_channels.report_unsupported")
    else:
        allow_unsupported = False

    canonical_channels = []
    descriptors = []
    unsupported = []
    seen_channels = set()
    for requested_name in requested_channels:
        if requested_name == "rgb":
            raise ValueError("rgb is not allowed in structured_channels; use --rgb-capture-source for replay RGB.")
        if requested_name in STRUCTURED_UNSUPPORTED_CHANNELS:
            unsupported.append({
                "name": requested_name,
                "status": "unsupported_future",
                "reason": STRUCTURED_UNSUPPORTED_CHANNELS[requested_name],
            })
            continue
        desc = get_structured_channel_desc(channel_name=requested_name)
        if desc is None:
            unsupported.append({
                "name": requested_name,
                "status": "unknown",
                "reason": "No repeat dataset structured channel registry entry exists.",
            })
            continue
        canonical_name = desc["name"]
        if canonical_name not in seen_channels:
            seen_channels.add(canonical_name)
            canonical_channels.append(canonical_name)
            descriptors.append(make_structured_channel_metadata_desc(desc=desc))

    if unsupported and not allow_unsupported:
        unsupported_names = ", ".join(item["name"] for item in unsupported)
        raise ValueError(
            "Unsupported structured dataset channel(s): "
            f"{unsupported_names}. Set structured_channels.allow_unsupported=true to report them in metadata only.")

    return {
        "enabled": enabled and bool(canonical_channels),
        "channels": canonical_channels,
        "save_previews": save_previews,
        "allow_unsupported": allow_unsupported,
        "requested": list(requested_channels),
        "unsupported": unsupported,
        "descriptors": descriptors,
    }


def validate_dataset_config(raw_config, dataset_config_file=None):
    if not isinstance(raw_config, dict):
        raise ValueError("dataset config must be a JSON object.")
    schema_version = raw_config.get("schema_version", DATASET_CONFIG_SCHEMA_VERSION)
    if schema_version != DATASET_CONFIG_SCHEMA_VERSION:
        raise ValueError(
            f"dataset config schema_version must be {DATASET_CONFIG_SCHEMA_VERSION!r}.")
    trajectory = raw_config.get("trajectory", {})
    if trajectory is None:
        trajectory = {}
    if not isinstance(trajectory, dict):
        raise ValueError("trajectory must be an object.")
    normalized = make_default_dataset_config()
    normalized["dataset_config_file"] = (
        os.path.realpath(dataset_config_file)
        if dataset_config_file is not None
        else None)
    normalized["trajectory"] = {
        "kitti_poses": bool(trajectory.get("kitti_poses", False)),
    }
    if "kitti_poses" in trajectory:
        normalized["trajectory"]["kitti_poses"] = _require_bool(
            trajectory["kitti_poses"],
            "trajectory.kitti_poses")
    normalized["structured_channels"] = normalize_structured_channels_config(
        raw_structured=raw_config.get("structured_channels", {}))
    return normalized


def make_structured_channel_metadata_desc(desc, observed_array=None):
    result = {
        "name": desc["name"],
        "source_name": desc["source_name"],
        "component_long_name": desc["component_long_name"],
        "raw_format": "npy",
        "preview_format": "png",
        "dtype": desc["dtype"],
        "shape": desc["shape"],
        "native_dtype": desc["native_dtype"],
        "native_shape": desc["native_shape"],
        "derivation": desc["derivation"],
    }
    if observed_array is not None:
        array = np.asarray(observed_array)
        result["observed_dtype"] = str(array.dtype)
        result["observed_shape"] = list(array.shape)
    return result


def get_structured_output_channels(dataset_config):
    structured = dataset_config.get("structured_channels", {})
    if not structured.get("enabled"):
        return []
    return list(structured.get("channels", []))


def get_structured_raw_frame_file(output_dir, channel_name, frame_index):
    return os.path.join(
        output_dir,
        "frames",
        channel_name,
        f"frame_{int(frame_index):04d}.npy")


def get_structured_preview_frame_file(output_dir, channel_name, frame_index):
    return os.path.join(
        output_dir,
        "previews",
        channel_name,
        f"frame_{int(frame_index):04d}.png")


def prepare_dataset_output_dirs(output_dir, dataset_config):
    structured = dataset_config.get("structured_channels", {})
    for channel_name in get_structured_output_channels(dataset_config=dataset_config):
        os.makedirs(os.path.join(output_dir, "frames", channel_name), exist_ok=True)
        if structured.get("save_previews"):
            os.makedirs(os.path.join(output_dir, "previews", channel_name), exist_ok=True)
    if dataset_config.get("trajectory", {}).get("kitti_poses"):
        os.makedirs(get_kitti_trajectory_dir(output_dir=output_dir), exist_ok=True)


def get_kitti_trajectory_dir(output_dir):
    return os.path.join(output_dir, "trajectory", "kitti")


def get_kitti_poses_file(output_dir):
    return os.path.join(get_kitti_trajectory_dir(output_dir=output_dir), "poses.txt")


def get_kitti_metadata_file(output_dir):
    return os.path.join(get_kitti_trajectory_dir(output_dir=output_dir), "metadata.json")


def vector_to_numpy_meters(vector):
    vector = normalize_vector_desc(vector=vector)
    return np.array([
        float(vector["X"]),
        float(vector["Y"]),
        float(vector["Z"]),
    ], dtype=np.float64) / 100.0


def normalize_vector_desc(vector):
    return {
        "X": float(path_recording.get_case_insensitive_value(desc=vector, key_name="X")),
        "Y": float(path_recording.get_case_insensitive_value(desc=vector, key_name="Y")),
        "Z": float(path_recording.get_case_insensitive_value(desc=vector, key_name="Z")),
    }


def normalize_rotator_desc(rotation):
    return {
        "Pitch": float(path_recording.get_case_insensitive_value(desc=rotation, key_name="Pitch")),
        "Yaw": float(path_recording.get_case_insensitive_value(desc=rotation, key_name="Yaw")),
        "Roll": float(path_recording.get_case_insensitive_value(desc=rotation, key_name="Roll")),
    }


def rotator_to_unreal_camera_from_local(rotation):
    rotation = normalize_rotator_desc(rotation=rotation)
    pitch = math.radians(float(rotation["Pitch"]))
    yaw = math.radians(float(rotation["Yaw"]))
    roll = math.radians(float(rotation["Roll"]))
    cp, sp = math.cos(pitch), math.sin(pitch)
    cy, sy = math.cos(yaw), math.sin(yaw)
    cr, sr = math.cos(roll), math.sin(roll)
    r_yaw = np.array([
        [cy, -sy, 0.0],
        [sy, cy, 0.0],
        [0.0, 0.0, 1.0],
    ], dtype=np.float64)
    r_pitch = np.array([
        [cp, 0.0, -sp],
        [0.0, 1.0, 0.0],
        [sp, 0.0, cp],
    ], dtype=np.float64)
    r_roll = np.array([
        [1.0, 0.0, 0.0],
        [0.0, cr, -sr],
        [0.0, sr, cr],
    ], dtype=np.float64)
    return r_yaw @ r_pitch @ r_roll


def sample_to_kitti_world_pose(sample):
    camera = path_recording.get_sample_camera(sample=sample)
    r_unreal_world_from_camera = rotator_to_unreal_camera_from_local(
        rotation=camera["camera_rotation"])
    t_unreal_world_meters = vector_to_numpy_meters(camera["camera_location"])
    return r_unreal_world_from_camera, t_unreal_world_meters


def make_kitti_pose_rows(samples):
    first_r_unreal_world_from_camera, first_t_unreal_world_meters = sample_to_kitti_world_pose(samples[0])
    rows = []
    for sample in samples:
        r_unreal_world_from_camera, t_unreal_world_meters = sample_to_kitti_world_pose(sample)
        r_relative = (
            KITTI_CAMERA_FROM_UNREAL_CAMERA
            @ first_r_unreal_world_from_camera.T
            @ r_unreal_world_from_camera
            @ KITTI_CAMERA_FROM_UNREAL_CAMERA.T)
        t_relative = (
            KITTI_CAMERA_FROM_UNREAL_CAMERA
            @ first_r_unreal_world_from_camera.T
            @ (t_unreal_world_meters - first_t_unreal_world_meters))
        pose = np.eye(4, dtype=np.float64)
        pose[:3, :3] = r_relative
        pose[:3, 3] = t_relative
        rows.append(pose[:3, :].reshape(-1))
    if rows:
        rows[0] = np.array([
            1.0, 0.0, 0.0, 0.0,
            0.0, 1.0, 0.0, 0.0,
            0.0, 0.0, 1.0, 0.0,
        ], dtype=np.float64)
    return rows


def format_kitti_pose_row(row):
    return " ".join(f"{0.0 if abs(float(value)) < 5.0e-13 else float(value):.12g}" for value in row)


def write_kitti_trajectory(output_dir, samples, recorded_path):
    os.makedirs(get_kitti_trajectory_dir(output_dir=output_dir), exist_ok=True)
    poses_file = get_kitti_poses_file(output_dir=output_dir)
    rows = make_kitti_pose_rows(samples=samples)
    with open(poses_file, "w", encoding="utf-8") as f:
        for row in rows:
            f.write(format_kitti_pose_row(row=row))
            f.write("\n")
    metadata = {
        "schema_version": DATASET_CONFIG_SCHEMA_VERSION,
        "format": "kitti_odometry_poses",
        "coordinate_frame": "first_camera_kitti_camera0",
        "units": "meters",
        "pose_type": "camera_to_world_relative_to_first_frame",
        "frame_count": len(rows),
        "path_schema_version": recorded_path.get("schema_version"),
        "path_type": recorded_path.get("type"),
        "poses_file": os.path.realpath(poses_file),
    }
    metadata_file = get_kitti_metadata_file(output_dir=output_dir)
    with open(metadata_file, "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2, sort_keys=True)
        f.write("\n")
    return {
        "poses_file": poses_file,
        "metadata_file": metadata_file,
        "frame_count": len(rows),
    }


def get_structured_capture_source_descs(channel_names):
    source_descs = {}
    for channel_name in channel_names:
        desc = get_structured_channel_desc(channel_name=channel_name)
        if desc is None:
            continue
        if desc["component_long_name"] is not None:
            source_descs[desc["source_name"]] = desc
        for dependency_name in desc["dependencies"]:
            source_descs[dependency_name] = STRUCTURED_INTERNAL_SOURCE_DESCS[dependency_name]
    return [
        {
            "name": source_name,
            "long_name": desc["component_long_name"],
        }
        for source_name, desc in source_descs.items()
    ]


def as_uint8_image(image):
    return (np.clip(image, 0.0, 1.0) * 255.0).astype(np.uint8)


def decode_object_ids_bgra_uint8(data):
    data = np.ascontiguousarray(data)
    return data.view(np.uint32).reshape(data.shape[:2]) & np.uint32(0x00ffffff)


def make_id_preview(data):
    ids = np.asarray(data, dtype=np.uint32)
    return np.stack([
        ((ids * np.uint32(37)) % np.uint32(255)).astype(np.uint8),
        ((ids * np.uint32(17) + np.uint32(73)) % np.uint32(255)).astype(np.uint8),
        ((ids * np.uint32(97) + np.uint32(31)) % np.uint32(255)).astype(np.uint8),
    ], axis=-1)


def visualize_structured_channel(data, preview_kind):
    cv2 = orbit_collection.import_cv2()
    data = np.asarray(data)
    if preview_kind == "depth":
        depth = orbit_collection.depth_to_meters(data=data)
        valid = np.isfinite(depth)
        if np.any(valid):
            lower = float(np.min(depth[valid]))
            upper = float(np.max(depth[valid]))
            image = orbit_collection.visualize_depth_viridis(
                depth=depth,
                min_depth=lower,
                max_depth=upper)
            return image
        return cv2.cvtColor(np.zeros(depth.shape, dtype=np.uint8), cv2.COLOR_GRAY2BGR)
    if preview_kind == "normal":
        return as_uint8_image((data[:, :, :3] + 1.0) / 2.0)
    if preview_kind == "position":
        position = data[:, :, :3]
        valid = np.isfinite(position)
        if not np.any(valid):
            return np.zeros(position.shape, dtype=np.uint8)
        min_position = float(np.min(position[valid]))
        max_position = float(np.max(position[valid]))
        return as_uint8_image((position - min_position) / max(max_position - min_position, 1.0e-6))
    if preview_kind == "scalar":
        scalar = data[:, :, 0] if data.ndim == 3 else data
        return cv2.cvtColor(as_uint8_image(scalar), cv2.COLOR_GRAY2BGR)
    if preview_kind == "bgra":
        return data[:, :, :3]
    if preview_kind == "object_ids":
        return data[:, :, :3]
    if preview_kind == "id_map":
        rgb = make_id_preview(data=data)
        return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    rgb = as_uint8_image(data[:, :, :3])
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)


def make_structured_output_data(channel_name, component_data):
    desc = get_structured_channel_desc(channel_name=channel_name)
    if desc["name"] == "object_ids":
        return decode_object_ids_bgra_uint8(data=component_data[desc["source_name"]])
    if desc["name"] == "non_diffuse_residual":
        diffuse_and_specular = np.asarray(
            component_data["diffuse_and_specular_post_process_input_2"],
            dtype=np.float32)
        diffuse_only = np.asarray(
            component_data["diffuse_only_post_process_input_2"],
            dtype=np.float32)
        return np.maximum(diffuse_and_specular[:, :, :3] - diffuse_only[:, :, :3], 0.0)
    return component_data[desc["source_name"]]


def save_structured_channel_frame(output_dir, channel_name, frame_index, data, save_preview):
    raw_frame_file = get_structured_raw_frame_file(
        output_dir=output_dir,
        channel_name=channel_name,
        frame_index=frame_index)
    os.makedirs(os.path.dirname(raw_frame_file), exist_ok=True)
    np.save(raw_frame_file, data)
    preview_frame_file = None
    if save_preview:
        preview_frame_file = get_structured_preview_frame_file(
            output_dir=output_dir,
            channel_name=channel_name,
            frame_index=frame_index)
        os.makedirs(os.path.dirname(preview_frame_file), exist_ok=True)
        preview = visualize_structured_channel(
            data=data,
            preview_kind=get_structured_channel_desc(channel_name=channel_name)["preview_kind"])
        orbit_collection.import_cv2().imwrite(preview_frame_file, preview)
    return {
        "raw_frame_file": raw_frame_file,
        "preview_frame_file": preview_frame_file,
    }


def make_capture_synchronization_metadata(rgb_capture_source, structured_enabled):
    if not structured_enabled:
        return {
            "mode": CAPTURE_SYNCHRONIZATION_RGB_ONLY,
            "same_recorded_sample_pose": True,
            "same_unreal_frame": None,
            "rgb_sequence": "RGB only; no structured channels requested.",
            "structured_sequence": "disabled",
            "runtime_limitations": [],
        }
    if rgb_capture_source == RGB_CAPTURE_SOURCE_VIEWPORT:
        return {
            "mode": CAPTURE_SYNCHRONIZATION_VIEWPORT_HIGHRES_FINAL_POSE,
            "same_recorded_sample_pose": True,
            "same_unreal_frame": False,
            "rgb_sequence": (
                "Live viewport is aligned to the recorded sample, settled, then captured with Unreal HighResShot. "
                "The screenshot file may appear after one or more engine frame boundaries."),
            "structured_sequence": (
                "Structured scene-capture components are aligned to the same recorded sample viewport description "
                "on every HighResShot wait boundary; the saved arrays come from the final boundary observed before "
                "the RGB file is promoted to its canonical output path."),
            "runtime_limitations": [
                "Unreal HighResShot does not expose a direct same-frame pixel buffer through this script.",
                "Dynamic scene state may advance while HighResShot waits for the PNG, but replay never advances to a later recorded pose.",
            ],
        }
    return {
        "mode": CAPTURE_SYNCHRONIZATION_SCENE_CAPTURE_SINGLE_FRAME,
        "same_recorded_sample_pose": True,
        "same_unreal_frame": True,
        "rgb_sequence": (
            "RGB and structured scene-capture components are aligned to the same recorded sample and captured "
            "within one begin_frame/end_frame boundary."),
        "structured_sequence": (
            "Structured arrays are read from the same scene-capture frame boundary as the RGB scene-capture frame."),
        "runtime_limitations": [],
    }


def write_structured_channels_metadata(
        output_dir,
        dataset_config,
        observed_arrays=None,
        capture_synchronization=None):
    observed_arrays = observed_arrays or {}
    structured = dataset_config.get("structured_channels", {})
    output_channels = get_structured_output_channels(dataset_config=dataset_config)
    descriptors = []
    for channel_name in output_channels:
        desc = get_structured_channel_desc(channel_name=channel_name)
        descriptors.append(make_structured_channel_metadata_desc(
            desc=desc,
            observed_array=observed_arrays.get(channel_name)))
    metadata = {
        "schema_version": DATASET_CONFIG_SCHEMA_VERSION,
        "structured_channels": {
            "enabled": bool(structured.get("enabled")),
            "requested": list(structured.get("requested", [])),
            "channels": output_channels,
            "save_previews": bool(structured.get("save_previews")),
            "raw_layout": "frames/<channel>/frame_%04d.npy",
            "preview_layout": "previews/<channel>/frame_%04d.png",
            "capture_source": "scene-capture",
            "rgb_control": "--rgb-capture-source",
            "capture_synchronization": path_recording.to_plain_dict(capture_synchronization),
        },
        "descriptors": descriptors,
        "unsupported": list(structured.get("unsupported", [])),
    }
    metadata_file = os.path.join(output_dir, "structured_channels.json")
    with open(metadata_file, "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2, sort_keys=True)
        f.write("\n")
    return metadata_file


def calculate_replay_benchmarking_max_num_frames(
        frame_count,
        startup_warmup_frames,
        settle_frames,
        rgb_capture_source,
        structured_enabled,
        extra_margin=16):
    settle_frame_count = max(int(settle_frames), 0)
    startup_warmup_frame_count = max(int(startup_warmup_frames), 0)
    frame_count = max(int(frame_count), 0)
    rgb_capture_frames_per_sample = (
        VIEWPORT_SCREENSHOT_WAIT_FRAMES + 4
        if rgb_capture_source == RGB_CAPTURE_SOURCE_VIEWPORT
        else 2)
    per_sample_frames = settle_frame_count + rgb_capture_frames_per_sample
    warmup_frames = startup_warmup_frame_count + settle_frame_count
    if structured_enabled:
        per_sample_frames += 2
        warmup_frames += startup_warmup_frame_count + settle_frame_count
    return frame_count * per_sample_frames + warmup_frames + max(int(extra_margin), 0)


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


def write_replay_metadata(
        output_dir,
        args,
        recorded_path,
        width,
        height,
        fps,
        frame_count,
        map_path,
        rgb_capture_source,
        dataset_config=None,
        dataset_outputs=None,
        capture_synchronization=None):
    dataset_config = dataset_config or make_default_dataset_config()
    dataset_outputs = dataset_outputs or {}
    output_channels = ["rgb"] + get_structured_output_channels(dataset_config=dataset_config)
    structured_output_channels = get_structured_output_channels(dataset_config=dataset_config)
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
            "output_channels": output_channels,
            "rgb_capture_source": rgb_capture_source,
            "disable_auto_exposure": bool(args.disable_auto_exposure),
            "disable_flashlight": bool(args.disable_flashlight),
            "disable_scene_lights": bool(args.disable_scene_lights),
            "scene_light_intensity_scale": float(args.scene_light_intensity_scale),
            "startup_warmup_seconds": float(get_replay_startup_warmup_seconds(args=args)),
            "live_lighting_mode": args.live_lighting_mode,
            "flashlight_profile": flashlight_profiles.get_resolved_flashlight_settings(args),
            "capture_synchronization": path_recording.to_plain_dict(capture_synchronization),
        },
        "recording_settings": path_recording.to_plain_dict(recorded_path.get("recording_settings", {})),
        "dataset": {
            "config_file": dataset_config.get("dataset_config_file"),
            "trajectory": path_recording.to_plain_dict(dataset_config.get("trajectory", {})),
            "structured_channels": {
                "enabled": bool(dataset_config.get("structured_channels", {}).get("enabled")),
                "channels": structured_output_channels,
                "unsupported": list(dataset_config.get("structured_channels", {}).get("unsupported", [])),
            },
            "outputs": path_recording.to_plain_dict(dataset_outputs),
        },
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


def read_capture_component_data(component_descs):
    component_data = {}
    for component_desc in component_descs:
        data_bundle = component_desc["component"].read_pixels()
        component_data[component_desc["name"]] = data_bundle["arrays"]["data"].copy()
    return component_data


def align_structured_scene_capture(
        game,
        camera_sensor,
        camera_components,
        component_descs,
        viewport_desc,
        width,
        height,
        apply_post_process_volumes=True):
    game.rendering_service.align_camera_with_viewport(
        camera_sensor=camera_sensor,
        camera_components=camera_components,
        viewport_desc=viewport_desc,
        widths=[width for _ in camera_components],
        heights=[height for _ in camera_components],
        post_processing_components=(
            orbit_collection.get_post_processing_capture_components(component_descs)
            if apply_post_process_volumes
            else None))


def update_replay_flashlight_pose(flashlight, spot_light_component, viewport_desc, command):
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


def capture_viewport_boundary(
        instance,
        game,
        player_controller,
        console_command=None,
        structured_capture_context=None):
    boundary_state = {
        "console_command_applied": None,
        "structured_component_data": None,
    }
    with instance.begin_frame():
        if structured_capture_context is not None:
            set_replay_viewport_pose(
                pawn=structured_capture_context["pawn"],
                player_controller=player_controller,
                viewport_desc=structured_capture_context["viewport_desc"])
            update_replay_flashlight_pose(
                flashlight=structured_capture_context["flashlight"],
                spot_light_component=structured_capture_context["spot_light_component"],
                viewport_desc=structured_capture_context["viewport_desc"],
                command=structured_capture_context["command"])
            align_structured_scene_capture(
                game=game,
                camera_sensor=structured_capture_context["camera_sensor"],
                camera_components=structured_capture_context["camera_components"],
                component_descs=structured_capture_context["component_descs"],
                viewport_desc=structured_capture_context["viewport_desc"],
                width=structured_capture_context["width"],
                height=structured_capture_context["height"],
                apply_post_process_volumes=structured_capture_context["apply_post_process_volumes"])
        if console_command is not None:
            boundary_state["console_command_applied"] = flashlight_live.try_execute_console_command(
                game=game,
                player_controller=player_controller,
                command=console_command)
        if structured_capture_context is not None:
            orbit_collection.capture_scene(
                camera_components=structured_capture_context["camera_components"],
                disable_render_history=structured_capture_context["disable_render_history"])
    with instance.end_frame(single_step=True):
        if structured_capture_context is not None:
            boundary_state["structured_component_data"] = read_capture_component_data(
                component_descs=structured_capture_context["component_descs"])
    return boundary_state


def wait_for_viewport_screenshot(
        instance,
        frame_file,
        max_wait_frames=VIEWPORT_SCREENSHOT_WAIT_FRAMES,
        boundary_callback=None,
        latest_boundary_state=None):
    cleanup_state = make_viewport_screenshot_cleanup_state()
    for wait_frame in range(int(max_wait_frames) + 1):
        output_state = normalize_high_res_screenshot_output(frame_file=frame_file)
        merge_viewport_screenshot_cleanup_state(cleanup_state, output_state["cleanup"])
        if output_state["saved"]:
            return {
                "saved": True,
                "wait_frames": wait_frame,
                "cleanup": cleanup_state,
                "boundary_state": latest_boundary_state,
            }
        if wait_frame == max_wait_frames:
            break
        if boundary_callback is None:
            with instance.begin_frame():
                pass
            with instance.end_frame(single_step=True):
                pass
        else:
            latest_boundary_state = boundary_callback()
    return {
        "saved": False,
        "wait_frames": int(max_wait_frames),
        "cleanup": cleanup_state,
        "boundary_state": latest_boundary_state,
    }


def request_viewport_screenshot(
        instance,
        game,
        player_controller,
        frame_file,
        width,
        height,
        structured_capture_context=None):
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
        command_boundary_state = capture_viewport_boundary(
            instance=instance,
            game=game,
            player_controller=player_controller,
            console_command=command,
            structured_capture_context=structured_capture_context)
        wait_state = wait_for_viewport_screenshot(
            instance=instance,
            frame_file=request_file,
            boundary_callback=(
                lambda: capture_viewport_boundary(
                    instance=instance,
                    game=game,
                    player_controller=player_controller,
                    structured_capture_context=structured_capture_context)
                if structured_capture_context is not None
                else None),
            latest_boundary_state=command_boundary_state)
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
            "applied": command_boundary_state["console_command_applied"],
            "saved": output_state["saved"],
            "wait_frames": wait_state["wait_frames"],
            "cleanup": summarize_viewport_screenshot_cleanup(cleanup_state),
            "structured_capture_frame_boundary": (
                structured_capture_context is not None
                and wait_state.get("boundary_state") is not None),
        })
        if output_state["saved"]:
            return {
                "saved": True,
                "method": VIEWPORT_RGB_CAPTURE_METHOD_HIGH_RES_SHOT,
                "command": command,
                "attempts": attempts,
                "cleanup": summarize_viewport_screenshot_cleanup(cleanup_state),
                "structured_component_data": (
                    wait_state.get("boundary_state", {}) or {}).get("structured_component_data"),
            }
    return {
        "saved": False,
        "method": None,
        "command": None,
        "attempts": attempts,
        "cleanup": summarize_viewport_screenshot_cleanup(cleanup_state),
        "structured_component_data": None,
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
        settle_frames,
        structured_capture_context=None):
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
        height=height,
        structured_capture_context=structured_capture_context)
    if not screenshot_state["saved"]:
        raise RuntimeError(
            "Unable to save live viewport RGB frame. Screenshot attempts: "
            f"{screenshot_state['attempts']}")
    return screenshot_state


def capture_replay_scene_capture_groups(
        instance,
        game,
        capture_groups,
        viewport_desc,
        width,
        height,
        flashlight,
        spot_light_component,
        command,
        disable_render_history):
    group_data = {}
    camera_components = []
    with instance.begin_frame():
        for group in capture_groups:
            align_structured_scene_capture(
                game=game,
                camera_sensor=group["camera_sensor"],
                camera_components=group["camera_components"],
                component_descs=group["component_descs"],
                viewport_desc=viewport_desc,
                width=width,
                height=height,
                apply_post_process_volumes=group["apply_post_process_volumes"])
            camera_components.extend(group["camera_components"])
        update_replay_flashlight_pose(
            flashlight=flashlight,
            spot_light_component=spot_light_component,
            viewport_desc=viewport_desc,
            command=command)
        orbit_collection.capture_scene(
            camera_components=camera_components,
            disable_render_history=disable_render_history)
    with instance.end_frame(single_step=True):
        for group in capture_groups:
            group_data[group["name"]] = read_capture_component_data(
                component_descs=group["component_descs"])
    return group_data


def cleanup_replay_resources(
        instance,
        game,
        camera_components,
        camera_sensor,
        structured_camera_components,
        structured_camera_sensor,
        flashlight):
    cleanup_errors = []

    def run_cleanup(label, cleanup_fn):
        try:
            cleanup_fn()
        except Exception as exc:
            cleanup_errors.append({
                "operation": label,
                "error": repr(exc),
            })

    try:
        instance_running = instance.is_running()
    except Exception as exc:
        cleanup_errors.append({
            "operation": "instance.is_running",
            "error": repr(exc),
        })
        instance_running = False

    if instance_running:
        try:
            with instance.begin_frame():
                pass
        except Exception as exc:
            cleanup_errors.append({
                "operation": "instance.begin_frame",
                "error": repr(exc),
            })
        try:
            with instance.end_frame(single_step=True):
                for component_index, component in enumerate(structured_camera_components):
                    run_cleanup(
                        f"structured_camera_components[{component_index}].terminate_sp_funcs",
                        component.terminate_sp_funcs)
                    run_cleanup(
                        f"structured_camera_components[{component_index}].Terminate",
                        component.Terminate)
                for component_index, component in enumerate(camera_components):
                    run_cleanup(
                        f"camera_components[{component_index}].terminate_sp_funcs",
                        component.terminate_sp_funcs)
                    run_cleanup(
                        f"camera_components[{component_index}].Terminate",
                        component.Terminate)
                if structured_camera_sensor is not None:
                    run_cleanup(
                        "structured_camera_sensor.destroy_actor",
                        lambda: game.unreal_service.destroy_actor(actor=structured_camera_sensor))
                if camera_sensor is not None:
                    run_cleanup(
                        "camera_sensor.destroy_actor",
                        lambda: game.unreal_service.destroy_actor(actor=camera_sensor))
                if flashlight is not None:
                    run_cleanup(
                        "flashlight.destroy_actor",
                        lambda: game.unreal_service.destroy_actor(actor=flashlight))
        except Exception as exc:
            cleanup_errors.append({
                "operation": "instance.end_frame",
                "error": repr(exc),
            })
        run_cleanup("instance.step", instance.step)
    run_cleanup("instance.close", instance.close)
    return cleanup_errors


def run_render(args):
    dataset_config = load_dataset_config(dataset_config_file=args.dataset_config)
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
    prepare_dataset_output_dirs(output_dir=args.output_dir, dataset_config=dataset_config)
    video_file = os.path.join(args.output_dir, "rgb.mp4")
    structured_channels = get_structured_output_channels(dataset_config=dataset_config)
    structured_capture_component_descs = get_structured_capture_source_descs(
        channel_names=structured_channels)
    structured_enabled = bool(
        dataset_config.get("structured_channels", {}).get("enabled")
        and structured_capture_component_descs)
    capture_synchronization = make_capture_synchronization_metadata(
        rgb_capture_source=rgb_capture_source,
        structured_enabled=structured_enabled)
    max_num_frames = calculate_replay_benchmarking_max_num_frames(
        frame_count=frame_count,
        startup_warmup_frames=startup_warmup_frames,
        settle_frames=args.settle_frames,
        rgb_capture_source=rgb_capture_source,
        structured_enabled=structured_enabled)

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
    structured_camera_sensor = None
    structured_camera_components = []
    structured_component_descs = []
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
    dataset_outputs = {}
    structured_observed_arrays = {}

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
            if structured_enabled:
                structured_camera_sensor, structured_component_descs, structured_camera_components = (
                    orbit_collection.setup_camera_sensor(
                        game=game,
                        width=width,
                        height=height,
                        initial_viewport_desc=initial_viewport_desc,
                        disable_render_history=args.disable_render_history,
                        scene_off_lighting_isolation=False,
                        apply_post_process_volumes=True,
                        component_descs_override=structured_capture_component_descs,
                        stable_name="Debug/RecordedPathStructuredCameraSensor"))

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
        if structured_enabled:
            orbit_collection.discard_warmup_captures(
                instance=instance,
                game=game,
                camera_sensor=structured_camera_sensor,
                camera_components=structured_camera_components,
                component_descs=structured_component_descs,
                viewport_desc=initial_viewport_desc,
                width=width,
                height=height,
                flashlight=flashlight,
                spot_light_component=spot_light_component,
                command=command,
                disable_render_history=args.disable_render_history,
                num_captures=startup_warmup_frames + max(args.settle_frames, 0),
                apply_post_process_volumes=True)

        for frame_index, sample in enumerate(samples):
            viewport_desc = make_viewport_desc_from_sample(
                sample=sample,
                width=width,
                height=height,
                fov_degrees=fov_degrees,
                post_process_volumes=post_process_volumes)
            frame_file = os.path.join(frames_dir, f"frame_{frame_index:04d}.png")
            structured_component_data = None
            if rgb_capture_source == RGB_CAPTURE_SOURCE_SCENE_CAPTURE:
                capture_groups = [{
                    "name": "rgb",
                    "camera_sensor": camera_sensor,
                    "camera_components": camera_components,
                    "component_descs": component_descs,
                    "apply_post_process_volumes": True,
                }]
                if structured_enabled:
                    capture_groups.append({
                        "name": "structured",
                        "camera_sensor": structured_camera_sensor,
                        "camera_components": structured_camera_components,
                        "component_descs": structured_component_descs,
                        "apply_post_process_volumes": True,
                    })
                component_data_by_group = capture_replay_scene_capture_groups(
                    instance=instance,
                    game=game,
                    capture_groups=capture_groups,
                    viewport_desc=viewport_desc,
                    width=width,
                    height=height,
                    flashlight=flashlight,
                    spot_light_component=spot_light_component,
                    command=command,
                    disable_render_history=args.disable_render_history)
                component_data = component_data_by_group["rgb"]
                structured_component_data = component_data_by_group.get("structured")
                rgb_component_desc = orbit_collection.get_rgb_capture_component_desc(component_descs=component_descs)
                rgb_frame = orbit_collection.visualize_rgb(
                    data=component_data["rgb"],
                    capture_profile=rgb_component_desc["capture_profile"])
                orbit_collection.import_cv2().imwrite(frame_file, rgb_frame)
            else:
                structured_capture_context = None
                if structured_enabled:
                    structured_capture_context = {
                        "pawn": pawn,
                        "viewport_desc": viewport_desc,
                        "flashlight": flashlight,
                        "spot_light_component": spot_light_component,
                        "command": command,
                        "camera_sensor": structured_camera_sensor,
                        "camera_components": structured_camera_components,
                        "component_descs": structured_component_descs,
                        "width": width,
                        "height": height,
                        "disable_render_history": args.disable_render_history,
                        "apply_post_process_volumes": True,
                    }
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
                    settle_frames=args.settle_frames,
                    structured_capture_context=structured_capture_context)
                structured_component_data = screenshot_state.get("structured_component_data")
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
            if structured_enabled:
                if structured_component_data is None:
                    raise RuntimeError("Structured capture did not produce synchronized component data.")
                for channel_name in structured_channels:
                    channel_data = make_structured_output_data(
                        channel_name=channel_name,
                        component_data=structured_component_data)
                    structured_observed_arrays.setdefault(channel_name, channel_data)
                    save_structured_channel_frame(
                        output_dir=args.output_dir,
                        channel_name=channel_name,
                        frame_index=frame_index,
                        data=channel_data,
                        save_preview=dataset_config["structured_channels"]["save_previews"])
            if frame_index % max(int(round(fps)), 1) == 0:
                spear.log(f"Rendered recorded-path frame {frame_index + 1}/{frame_count}: {frame_file}")

        wrote_video = orbit_collection.write_video(
            frames_dir=frames_dir,
            video_file=video_file,
            frame_count=frame_count,
            fps=fps)
        if wrote_video:
            spear.log("Wrote recorded-path video: ", video_file)
        if dataset_config.get("trajectory", {}).get("kitti_poses"):
            dataset_outputs["kitti"] = write_kitti_trajectory(
                output_dir=args.output_dir,
                samples=samples,
                recorded_path=recorded_path)
        if dataset_config.get("structured_channels", {}).get("enabled") or dataset_config.get("structured_channels", {}).get("unsupported"):
            dataset_outputs["structured_channels_metadata_file"] = write_structured_channels_metadata(
                output_dir=args.output_dir,
                dataset_config=dataset_config,
                observed_arrays=structured_observed_arrays,
                capture_synchronization=capture_synchronization)
        metadata_file = write_replay_metadata(
            output_dir=args.output_dir,
            args=args,
            recorded_path=recorded_path,
            width=width,
            height=height,
            fps=fps,
            frame_count=frame_count,
            map_path=map_path,
            rgb_capture_source=rgb_capture_source,
            dataset_config=dataset_config,
            dataset_outputs=dataset_outputs,
            capture_synchronization=capture_synchronization)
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
                "capture_synchronization": orbit_collection.to_json_metadata_value(
                    capture_synchronization),
            })
        spear.log("Wrote recorded-path frames: ", frames_dir)

    finally:
        cleanup_errors = cleanup_replay_resources(
            instance=instance,
            game=game,
            camera_components=camera_components,
            camera_sensor=camera_sensor,
            structured_camera_components=structured_camera_components,
            structured_camera_sensor=structured_camera_sensor,
            flashlight=flashlight)
        for cleanup_error in cleanup_errors:
            spear.log("Recorded-path cleanup warning: ", cleanup_error)


if __name__ == "__main__":
    run_render(args=parse_args())
    spear.log("Done.")
