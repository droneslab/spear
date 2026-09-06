#
# Copyright (c) 2025 The SPEAR Development Team. Licensed under the MIT License <http://opensource.org/licenses/MIT>.
# Copyright (c) 2022 Intel. Licensed under the MIT License <http://opensource.org/licenses/MIT>.
#

from __future__ import annotations

import datetime
import json
import math
import os
import platform
import tempfile
import time


SCHEMA_VERSION = "1.0.0"
DOCUMENT_TYPE = "spear.teleop_camera_path"

CAPTURE_CHANNEL_DESCS = [
    {
        "name": "rgb",
        "kind": "color",
        "enabled_by_default": True,
        "component_long_name": "DefaultSceneRoot.final_tone_curve_hdr_",
        "storage": {
            "preview": "png",
            "raw": None,
        },
    },
    {
        "name": "depth_meters",
        "kind": "depth",
        "enabled_by_default": False,
        "component_long_name": "DefaultSceneRoot.sp_depth_meters_",
        "storage": {
            "preview": "png",
            "raw": "npy",
        },
    },
    {
        "name": "object_ids",
        "kind": "semantic_ids",
        "enabled_by_default": False,
        "component_long_name": "DefaultSceneRoot.sp_object_ids_uint8_",
        "storage": {
            "preview": "png",
            "raw": "npy",
        },
    },
]


def utc_timestamp():
    return datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")


def to_plain_dict(value):
    return json.loads(json.dumps(value))


def get_case_insensitive_value(desc, key_name):
    if not isinstance(desc, dict):
        raise ValueError(f"Expected object while reading {key_name}.")
    key_by_lower = {key.lower(): key for key in desc.keys()}
    key = key_by_lower.get(key_name.lower())
    if key is None:
        raise ValueError(f"Missing required key: {key_name}")
    return desc[key]


def parse_finite_float(value, context):
    if isinstance(value, bool):
        raise ValueError(f"{context} must be numeric, not boolean.")
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{context} must be numeric.") from exc
    if not math.isfinite(result):
        raise ValueError(f"{context} must be finite.")
    return result


def parse_positive_int(value, context):
    numeric_value = parse_finite_float(value=value, context=context)
    result = int(numeric_value)
    if float(result) != numeric_value:
        raise ValueError(f"{context} must be an integer.")
    if result <= 0:
        raise ValueError(f"{context} must be positive.")
    return result


def parse_nonnegative_int(value, context):
    numeric_value = parse_finite_float(value=value, context=context)
    result = int(numeric_value)
    if float(result) != numeric_value:
        raise ValueError(f"{context} must be an integer.")
    if result < 0:
        raise ValueError(f"{context} must be non-negative.")
    return result


def validate_vector_desc(desc, context):
    for key_name in ("X", "Y", "Z"):
        parse_finite_float(
            value=get_case_insensitive_value(desc=desc, key_name=key_name),
            context=f"{context}.{key_name}")


def validate_rotator_desc(desc, context):
    for key_name in ("Pitch", "Yaw", "Roll"):
        parse_finite_float(
            value=get_case_insensitive_value(desc=desc, key_name=key_name),
            context=f"{context}.{key_name}")


def make_camera_desc(viewport_desc):
    camera = {
        "camera_location": to_plain_dict(viewport_desc["camera_location"]),
        "camera_rotation": to_plain_dict(viewport_desc["camera_rotation"]),
    }
    optional_float_keys = (
        "fov_degrees",
        "fov_x_degrees",
        "fov_y_degrees",
        "aspect_ratio",
        "ortho_width",
    )
    optional_int_keys = (
        "viewport_size_x",
        "viewport_size_y",
    )
    optional_bool_keys = (
        "is_perspective",
    )
    for key in optional_float_keys:
        if key in viewport_desc and viewport_desc[key] is not None:
            camera[key] = float(viewport_desc[key])
    for key in optional_int_keys:
        if key in viewport_desc and viewport_desc[key] is not None:
            camera[key] = int(viewport_desc[key])
    for key in optional_bool_keys:
        if key in viewport_desc and viewport_desc[key] is not None:
            camera[key] = bool(viewport_desc[key])
    return camera


def make_pose_sample(index, session_start_monotonic, viewport_desc, monotonic_fn=time.monotonic):
    return {
        "index": int(index),
        "time_seconds": float(max(monotonic_fn() - session_start_monotonic, 0.0)),
        "wall_time": utc_timestamp(),
        "camera": make_camera_desc(viewport_desc=viewport_desc),
        "annotations": {},
    }


def make_recording_settings(args, map_path):
    return {
        "source": "examples/flashlight/run.py",
        "map": args.map,
        "map_path": map_path,
        "movement_speed": float(args.movement_speed),
        "record_path": bool(args.record_path),
        "path_sample_period_seconds": float(args.path_sample_period_seconds),
        "capture_manual_poses": bool(args.capture_poses),
        "capture_key": args.capture_key,
        "manual_pose_output_file": os.path.realpath(args.pose_output_file) if args.capture_poses else None,
        "lighting": {
            "live_lighting_mode": args.live_lighting_mode,
            "disable_flashlight": bool(args.disable_flashlight),
            "disable_auto_exposure": bool(args.disable_auto_exposure),
            "disable_scene_lights": bool(args.disable_scene_lights),
            "scene_light_intensity_scale": float(args.scene_light_intensity_scale),
            "flashlight_profile": to_plain_dict(getattr(args, "flashlight_profile_desc", None)),
            "flashlight_cone": {
                "unreal_inner_half_angle_degrees": float(args.inner_cone_angle),
                "unreal_outer_half_angle_degrees": float(args.outer_cone_angle),
                "inner_full_cone_fov_degrees": float(args.inner_cone_angle) * 2.0,
                "outer_full_cone_fov_degrees": float(args.outer_cone_angle) * 2.0,
                "inner_cone_role": "fully-bright-core-boundary",
                "outer_cone_role": "outer-support-cutoff",
            },
        },
        "camera_overrides": {
            "resx": args.resx,
            "resy": args.resy,
            "camera_hfov": args.camera_hfov,
            "camera_vfov": args.camera_vfov,
        },
    }


def make_recorded_path_document(args, map_path, created_at=None):
    return {
        "schema_version": SCHEMA_VERSION,
        "type": DOCUMENT_TYPE,
        "created_at": created_at or utc_timestamp(),
        "closed_at": None,
        "generator": {
            "name": "examples/flashlight/run.py",
            "hostname": platform.node(),
            "platform": platform.platform(),
        },
        "map": args.map,
        "map_path": map_path,
        "recording_settings": make_recording_settings(args=args, map_path=map_path),
        "replay_defaults": {
            "camera": {
                "width": args.resx,
                "height": args.resy,
                "hfov": args.camera_hfov,
                "vfov": args.camera_vfov,
            },
            "channels": ["rgb"],
            "video": {
                "container": "mp4",
                "codec": "mp4v",
            },
        },
        "capture_channels": [to_plain_dict(desc) for desc in CAPTURE_CHANNEL_DESCS],
        "samples": [],
        "manual_poses": {
            "enabled": bool(args.capture_poses),
            "output_file": os.path.realpath(args.pose_output_file) if args.capture_poses else None,
            "count": 0,
        },
        "summary": {
            "sample_count": 0,
            "duration_seconds": 0.0,
            "sample_rate_hz": None,
        },
    }


def finalize_recorded_path_document(document, closed_at=None):
    samples = document.get("samples", [])
    document["closed_at"] = closed_at or utc_timestamp()
    sample_count = len(samples)
    duration_seconds = 0.0
    sample_rate_hz = None
    if sample_count:
        duration_seconds = float(samples[-1]["time_seconds"])
        if sample_count > 1 and duration_seconds > 0.0:
            sample_rate_hz = float((sample_count - 1) / duration_seconds)
    document["summary"] = {
        "sample_count": int(sample_count),
        "duration_seconds": duration_seconds,
        "sample_rate_hz": sample_rate_hz,
    }
    return document


def write_recorded_path_document(path_file, document):
    path_file = os.path.realpath(path_file)
    os.makedirs(os.path.dirname(path_file), exist_ok=True)
    directory = os.path.dirname(path_file)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=directory, delete=False) as f:
        json.dump(document, f, indent=2, sort_keys=True)
        f.write("\n")
        temp_file = f.name
    os.replace(temp_file, path_file)
    return path_file


def read_recorded_path(path_file):
    with open(path_file, "r", encoding="utf-8") as f:
        document = json.load(f)
    validate_recorded_path(document)
    return document


def validate_camera_desc(camera, context):
    if not isinstance(camera, dict):
        raise ValueError(f"{context} must be an object.")
    validate_vector_desc(
        desc=get_case_insensitive_value(desc=camera, key_name="camera_location"),
        context=f"{context}.camera_location")
    validate_rotator_desc(
        desc=get_case_insensitive_value(desc=camera, key_name="camera_rotation"),
        context=f"{context}.camera_rotation")
    for key in ("viewport_size_x", "viewport_size_y"):
        if key in camera and camera[key] is not None:
            parse_positive_int(camera[key], f"{context}.{key}")
    for key in ("fov_degrees", "fov_x_degrees", "fov_y_degrees", "aspect_ratio", "ortho_width"):
        if key in camera and camera[key] is not None:
            parse_finite_float(camera[key], f"{context}.{key}")


def validate_pose_sample(sample, index):
    context = f"Path sample {index}"
    if not isinstance(sample, dict):
        raise ValueError(f"{context} must be an object.")
    sample_index = parse_nonnegative_int(sample.get("index", index), f"{context}.index")
    if sample_index != index:
        raise ValueError(f"{context}.index must match its array position.")
    if parse_finite_float(sample.get("time_seconds"), f"{context}.time_seconds") < 0.0:
        raise ValueError(f"{context}.time_seconds must be non-negative.")
    validate_camera_desc(
        camera=get_case_insensitive_value(desc=sample, key_name="camera"),
        context=f"{context}.camera")


def validate_recorded_path(document):
    if not isinstance(document, dict):
        raise ValueError("Recorded path JSON must be an object.")
    if document.get("schema_version") != SCHEMA_VERSION:
        raise ValueError(f"Recorded path schema_version must be {SCHEMA_VERSION}.")
    if document.get("type") != DOCUMENT_TYPE:
        raise ValueError(f"Recorded path type must be {DOCUMENT_TYPE}.")
    if "map" in document and document["map"] is not None and not isinstance(document["map"], str):
        raise ValueError("Recorded path map must be a string or null.")
    if "map_path" in document and document["map_path"] is not None and not isinstance(document["map_path"], str):
        raise ValueError("Recorded path map_path must be a string or null.")
    samples = document.get("samples")
    if not isinstance(samples, list):
        raise ValueError("Recorded path samples must be a list.")
    if not samples:
        raise ValueError("Recorded path must contain at least one sample.")
    previous_time = None
    for index, sample in enumerate(samples):
        validate_pose_sample(sample=sample, index=index)
        sample_time = float(sample["time_seconds"])
        if previous_time is not None and sample_time < previous_time:
            raise ValueError("Recorded path sample times must be monotonic.")
        previous_time = sample_time
    capture_channels = document.get("capture_channels", [])
    if capture_channels is not None and not isinstance(capture_channels, list):
        raise ValueError("Recorded path capture_channels must be a list.")
    return True


def get_sample_camera(sample):
    return sample["camera"]


def get_sample_frame_rate(document, fallback=30.0):
    summary = document.get("summary", {})
    sample_rate_hz = summary.get("sample_rate_hz")
    if sample_rate_hz is not None:
        sample_rate_hz = parse_finite_float(sample_rate_hz, "Recorded path summary.sample_rate_hz")
        if sample_rate_hz > 0.0:
            return sample_rate_hz

    samples = document.get("samples", [])
    if len(samples) > 1:
        duration_seconds = float(samples[-1]["time_seconds"]) - float(samples[0]["time_seconds"])
        if duration_seconds > 0.0:
            return float((len(samples) - 1) / duration_seconds)

    return float(fallback)
