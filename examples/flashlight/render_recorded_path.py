#
# Copyright (c) 2025 The SPEAR Development Team. Licensed under the MIT License <http://opensource.org/licenses/MIT>.
# Copyright (c) 2022 Intel. Licensed under the MIT License <http://opensource.org/licenses/MIT>.
#

from __future__ import annotations

import argparse
import copy
import ctypes
import errno
import hashlib
import json
import math
import os
import re
import shutil
import stat
import sys
import time
import uuid

try:
    import fcntl
except ImportError:  # pragma: no cover - exercised only on unsupported platforms.
    fcntl = None

import numpy as np

FLASHLIGHT_DIR = os.path.dirname(__file__)
if FLASHLIGHT_DIR not in sys.path:
    sys.path.insert(0, FLASHLIGHT_DIR)

import flashlight_profiles
import camera_calibration
import path_recording
import run as flashlight_live
import run_orbit_collection as orbit_collection
import spear


DEFAULT_OUTPUT_DIR = os.path.realpath(os.path.join(os.path.dirname(__file__), "recorded_path_output"))
OUTPUT_OWNER_MARKER = ".spear-recorded-path-output.json"
OUTPUT_OWNER_ID = "spear.render-recorded-path.v1"
OUTPUT_OWNER_THREAT_MODEL = (
    "Protections cover accidental wrong paths and cooperating SPEAR render processes "
    "using the output lock. They are not cryptographic or an adversarial filesystem "
    "boundary. Deliberate same-principal marker forgery, lock bypass, or mutation of "
    "private staging, quarantine, or child names is outside scope.")
OUTPUT_LOCK_SUFFIX = ".spear-output.lock"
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
VIEWPORT_SCREENSHOT_TIMEOUT_SECONDS = 10.0
VIEWPORT_SCREENSHOT_POLL_INTERVAL_SECONDS = 0.05
VIEWPORT_SCREENSHOT_MAX_WAIT_FRAMES = 240
VIEWPORT_SCREENSHOT_FRESHNESS_SLACK_SECONDS = 1.0
DATASET_CONFIG_SCHEMA_VERSION = "1.0.0"
KITTI_CAMERA_FROM_UNREAL_CAMERA = np.array([
    [0.0, 1.0, 0.0],
    [0.0, 0.0, -1.0],
    [1.0, 0.0, 0.0],
], dtype=np.float64)


def _canonical_runtime_pose(readback, frame_index):
    try:
        transform = readback["camera"]["actual_world_transform"]
        if transform.get("state") != "verified":
            raise ValueError("camera transform state is not verified")
        location = orbit_collection.vector_to_numpy(transform["location"]["actual"])
        rotation = orbit_collection.rotation_to_pitch_yaw_roll(transform["rotation"]["actual"])
        values = list(location) + list(rotation)
        if not all(math.isfinite(float(value)) for value in values):
            raise ValueError("camera transform contains non-finite values")
    except (KeyError, TypeError, ValueError) as exc:
        raise RuntimeError(
            f"Frame {frame_index} has no verified observed camera pose: {exc}") from exc
    return {
        "camera_location": {
            "X": round(float(location[0]), 6), "Y": round(float(location[1]), 6),
            "Z": round(float(location[2]), 6)},
        "camera_rotation": {
            "Pitch": round((float(rotation[0]) + 180.0) % 360.0 - 180.0, 6),
            "Yaw": round((float(rotation[1]) + 180.0) % 360.0 - 180.0, 6),
            "Roll": round((float(rotation[2]) + 180.0) % 360.0 - 180.0, 6)},
    }


def make_observed_pose_evidence(runtime_readbacks):
    hashes = []
    poses = []
    for index, readback in enumerate(runtime_readbacks):
        pose = _canonical_runtime_pose(readback, index)
        poses.append(pose)
        encoded = json.dumps(
            pose, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        hashes.append(hashlib.sha256(encoded).hexdigest())
    return {
        "state": "verified",
        "source": "runtime_world_transform_readback",
        "pose_hashes": hashes,
        "poses": poses,
    }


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
    parser.add_argument("--user-config", action="append", default=None,
                        help="SPEAR user YAML config; repeat to layer source-editor/runtime settings.")
    parser.add_argument("--map", choices=sorted(flashlight_live.MAPS.keys()), default=None)
    parser.add_argument("--map-path", default=None)
    parser.add_argument("--width", type=int, default=None)
    parser.add_argument("--height", type=int, default=None)
    parser.add_argument("--fps", type=float, default=None)
    parser.add_argument(
        "--camera-hfov",
        type=float,
        default=camera_calibration.DEFAULT_CAMERA_HFOV_DEGREES)
    parser.add_argument(
        "--camera-vfov",
        type=float,
        default=camera_calibration.DEFAULT_CAMERA_VFOV_DEGREES)
    parser.add_argument("--effective-aspect-contract", default=None)
    parser.add_argument(
        "--square-pixel-preserve-hfov",
        action="store_true",
        help=(
            "Keep explicit width/height and horizontal FOV, deriving truthful "
            "vertical FOV from square pixels. This cannot be combined with "
            "--camera-vfov or deprecated --fov-degrees."))
    parser.add_argument(
        "--fov-degrees",
        type=float,
        default=None,
        help="Deprecated compatibility option; interpreted as horizontal FOV and derives vertical FOV from output aspect.")
    parser.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--keep-existing-output", action="store_true")
    parser.add_argument("--max-frames", type=int, default=None)
    parser.add_argument("--dataset-config", default=None)
    parser.add_argument("--intensity", type=float, default=None)
    parser.add_argument("--attenuation-radius", type=float, default=None)
    parser.add_argument("--indirect-lighting-intensity", type=float, default=None)
    parser.add_argument(
        "--inner-cone-angle", type=float, default=None,
        help="Unreal spotlight inner half-angle in degrees.")
    parser.add_argument(
        "--outer-cone-angle", type=float, default=None,
        help="Unreal spotlight outer half-angle in degrees; full cone FOV is twice this value.")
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
    parser.add_argument(
        "--viewport-screenshot-timeout-seconds",
        type=float,
        default=VIEWPORT_SCREENSHOT_TIMEOUT_SECONDS)
    parser.add_argument(
        "--viewport-screenshot-poll-interval-seconds",
        type=float,
        default=VIEWPORT_SCREENSHOT_POLL_INTERVAL_SECONDS)
    parser.add_argument("--sequence-run-id", default=None)
    parser.add_argument("--condition-id", default=None)
    parser.add_argument("--ambient-state", choices=["on", "off"], default=None)
    parser.add_argument("--source-state", choices=["on", "off"], default=None)
    parser.add_argument("--source-k", type=float, default=None)
    parser.add_argument("--calibrated-reference-intensity", type=float, default=None)
    parser.add_argument("--exposure-contract-intent", default=None)
    parser.add_argument(
        "--format-truth",
        choices=["preview_only_final_tone_png", "renderer_scene_color_hdr_then_rggb_sample"],
        default=None)
    parser.add_argument(
        "--rgb-format",
        choices=["preview_only_final_tone_png", "bayer_rggb16le"],
        default="preview_only_final_tone_png")
    parser.add_argument("--synthetic-bayer-fixed-global-gain", type=float, default=4096.0)
    parser.add_argument("--raw-preview", action="store_true")
    parser.add_argument(
        "--raw-main-view-warmup-frames", type=int, default=0,
        help="Opt-in RAW texture-streaming warmup at each recorded pose; does not enable RAW temporal history or Lumen.")
    parser.add_argument(
        "--planar-calibration-target", action="store_true",
        help="Spawn the deterministic neutral planar target at the first replay pose.")
    parser.add_argument("--planar-target-distance-cm", type=float, default=500.0)
    parser.add_argument("--planar-target-width-cm", type=float, default=1400.0)
    parser.add_argument("--planar-target-height-cm", type=float, default=1000.0)
    parser.add_argument("--planar-target-thickness-cm", type=float, default=1.0)
    parser.add_argument("--plan-digest", default=None)
    parser.add_argument("--input-digest", default=None)
    parser.add_argument("--attempt-nonce", default=None)
    raw_argv = sys.argv[1:] if argv is None else list(argv)
    args = parser.parse_args(argv)
    args._explicit_cli_flags = flashlight_profiles.get_explicit_cli_flags(raw_argv)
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
            not math.isfinite(args.fov_degrees) or not 0.0 < args.fov_degrees < 180.0):
        parser.error("--fov-degrees must be a finite positive value in (0, 180)")
    if args.square_pixel_preserve_hfov and (
            "--camera-vfov" in explicit_flags or "--fov-degrees" in explicit_flags):
        parser.error(
            "--square-pixel-preserve-hfov cannot be combined with "
            "--camera-vfov or --fov-degrees")
    for field_name, flag_name in (("camera_hfov", "--camera-hfov"), ("camera_vfov", "--camera-vfov")):
        value = getattr(args, field_name)
        if not math.isfinite(value) or not 0.0 < value < 180.0:
            parser.error(f"{flag_name} must be finite and in (0, 180)")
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
    if args.raw_main_view_warmup_frames < 0:
        parser.error("--raw-main-view-warmup-frames must be non-negative")
    if args.raw_main_view_warmup_frames and args.rgb_format != "bayer_rggb16le":
        parser.error("--raw-main-view-warmup-frames requires bayer_rggb16le")
    if not math.isfinite(args.viewport_screenshot_timeout_seconds) or args.viewport_screenshot_timeout_seconds <= 0.0:
        parser.error("--viewport-screenshot-timeout-seconds must be a finite positive value")
    if not math.isfinite(args.viewport_screenshot_poll_interval_seconds) or args.viewport_screenshot_poll_interval_seconds < 0.0:
        parser.error("--viewport-screenshot-poll-interval-seconds must be a finite non-negative value")
    if args.source_k is not None and (not math.isfinite(args.source_k) or args.source_k < 0.0):
        parser.error("--source-k must be a finite non-negative value")
    if args.calibrated_reference_intensity is not None and (
            not math.isfinite(args.calibrated_reference_intensity)
            or args.calibrated_reference_intensity < 0.0):
        parser.error("--calibrated-reference-intensity must be a finite non-negative value")
    if (not math.isfinite(args.synthetic_bayer_fixed_global_gain)
            or args.synthetic_bayer_fixed_global_gain <= 0.0):
        parser.error("--synthetic-bayer-fixed-global-gain must be finite and positive")
    for name in ("planar_target_distance_cm", "planar_target_width_cm",
                 "planar_target_height_cm", "planar_target_thickness_cm"):
        if not math.isfinite(getattr(args, name)) or getattr(args, name) <= 0.0:
            parser.error(f"--{name.replace('_', '-')} must be finite and positive")
    if args.planar_calibration_target and not args.disable_scene_lights:
        parser.error("planar calibration requires --disable-scene-lights")
    if args.planar_calibration_target:
        required_slant_range = args.planar_target_distance_cm / math.cos(
            math.radians(args.outer_cone_angle))
        if args.attenuation_radius < required_slant_range:
            parser.error(
                "--attenuation-radius must cover the planar target center and "
                f"outer-cone footprint edge ({required_slant_range:.6f} cm required)")
    if args.rgb_format == "bayer_rggb16le":
        if args.rgb_capture_source not in (None, RGB_CAPTURE_SOURCE_SCENE_CAPTURE):
            parser.error("bayer_rggb16le requires --rgb-capture-source scene-capture")
        if args.format_truth not in (None, "renderer_scene_color_hdr_then_rggb_sample"):
            parser.error("bayer_rggb16le requires renderer synthetic Bayer format truth")
        if not args.disable_render_history:
            parser.error("bayer_rggb16le requires --disable-render-history")
    elif args.format_truth == "renderer_scene_color_hdr_then_rggb_sample":
        parser.error("renderer synthetic Bayer format truth requires --rgb-format bayer_rggb16le")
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
    return 1282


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


def get_render_camera_model(args, recorded_path):
    explicit_flags = getattr(args, "_explicit_cli_flags", set())
    camera_override_flags = {
        "--width", "--height", "--camera-hfov", "--camera-vfov", "--fov-degrees",
        "--square-pixel-preserve-hfov"}
    # A replay with no camera-related override is a compatibility replay: retain
    # the dimensions and horizontal optics stored by teach/recording workflows.
    # The calibrated 63x46 defaults apply as soon as a camera override is given.
    if not (camera_override_flags & explicit_flags):
        legacy_fov = get_render_fov_degrees(args=args, recorded_path=recorded_path)
    else:
        legacy_fov = args.fov_degrees if "--fov-degrees" in explicit_flags else None
    camera_hfov = None if legacy_fov is not None else args.camera_hfov
    camera_vfov = None if legacy_fov is not None else args.camera_vfov
    width = get_render_width(args=args, recorded_path=recorded_path)
    height = get_render_height(args=args, recorded_path=recorded_path)
    if args.square_pixel_preserve_hfov:
        model = camera_calibration.resolve_square_pixel_horizontal_fov_model(
            width=width, height=height,
            horizontal_fov_degrees=args.camera_hfov)
    else:
        model = camera_calibration.resolve_camera_model(
            width=width,
            height=height,
            camera_hfov=camera_hfov,
            camera_vfov=camera_vfov,
            legacy_fov_degrees=legacy_fov,
            width_constrained=("--width" in explicit_flags or not (camera_override_flags & explicit_flags)),
            height_constrained=("--height" in explicit_flags or not (camera_override_flags & explicit_flags)))
    if getattr(args, "rgb_format", "preview_only_final_tone_png") == "bayer_rggb16le":
        if "--width" in explicit_flags or "--height" in explicit_flags:
            if model["width"] % 2 or model["height"] % 2:
                raise ValueError(
                    "Explicit production Bayer dimensions must both be even.")
        elif model["width"] % 2 or model["height"] % 2:
            even_height = model["height"] + (model["height"] % 2)
            model = camera_calibration.resolve_camera_model(
                width=model["width"], height=even_height,
                camera_hfov=args.camera_hfov, camera_vfov=args.camera_vfov,
                width_constrained=False, height_constrained=True)
            if model["width"] % 2 or model["height"] % 2:
                raise ValueError(
                    "Unable to derive even production Bayer dimensions from requested optics.")
    return model


def get_render_fps(args, recorded_path):
    if args.fps is not None:
        return float(args.fps)
    return path_recording.get_sample_frame_rate(document=recorded_path, fallback=30.0)


def make_viewport_desc_from_sample(
        sample,
        width,
        height,
        fov_degrees=None,
        post_process_volumes=None,
        camera_model=None):
    camera = path_recording.get_sample_camera(sample=sample)
    if camera_model is None:
        camera_model = camera_calibration.resolve_camera_model(
            width=width,
            height=height,
            legacy_fov_degrees=fov_degrees,
            width_constrained=True,
            height_constrained=True)
    return {
        "viewport_size_x": int(width),
        "viewport_size_y": int(height),
        "camera_location": path_recording.to_plain_dict(camera["camera_location"]),
        "camera_rotation": path_recording.to_plain_dict(camera["camera_rotation"]),
        "is_perspective": bool(camera.get("is_perspective", True)),
        "fov_degrees": float(camera_model["unreal_fov_degrees"]),
        "fov_x_degrees": float(camera_model["effective_hfov_degrees"]),
        "fov_y_degrees": float(camera_model["effective_vfov_degrees"]),
        "aspect_ratio": float(camera_model["effective_aspect_ratio"]),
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
        viewport_screenshot_max_wait_frames=VIEWPORT_SCREENSHOT_MAX_WAIT_FRAMES,
        extra_margin=16,
        raw_main_view_warmup_frames=0):
    settle_frame_count = max(int(settle_frames), 0)
    startup_warmup_frame_count = max(int(startup_warmup_frames), 0)
    frame_count = max(int(frame_count), 0)
    rgb_capture_frames_per_sample = (
        int(viewport_screenshot_max_wait_frames) + 4
        if rgb_capture_source == RGB_CAPTURE_SOURCE_VIEWPORT
        else 2)
    per_sample_frames = (settle_frame_count + rgb_capture_frames_per_sample
                         + max(int(raw_main_view_warmup_frames), 0))
    warmup_frames = startup_warmup_frame_count + settle_frame_count
    if structured_enabled:
        per_sample_frames += 2
        warmup_frames += startup_warmup_frame_count + settle_frame_count
    return frame_count * per_sample_frames + warmup_frames + max(int(extra_margin), 0)


def make_replay_orchestration_setup(
        frame_count,
        startup_warmup_frames,
        settle_frames,
        rgb_capture_source,
        structured_enabled,
        raw_main_view_warmup_frames=0):
    """Build pre-Unreal capture metadata and its bounded engine-frame budget."""
    return {
        "capture_synchronization": make_capture_synchronization_metadata(
            rgb_capture_source=rgb_capture_source,
            structured_enabled=structured_enabled),
        "max_num_frames": calculate_replay_benchmarking_max_num_frames(
            frame_count=frame_count,
            startup_warmup_frames=startup_warmup_frames,
            settle_frames=settle_frames,
            rgb_capture_source=rgb_capture_source,
            structured_enabled=structured_enabled,
            raw_main_view_warmup_frames=raw_main_view_warmup_frames,
            viewport_screenshot_max_wait_frames=VIEWPORT_SCREENSHOT_MAX_WAIT_FRAMES),
    }


def build_config(args, recorded_path, width, height, max_num_frames):
    config = spear.get_config(user_config_files=(getattr(args, "user_config", None) or
        [os.path.realpath(os.path.join(os.path.dirname(__file__), "user_config.yaml"))]))
    config.defrost()
    flashlight_live.ensure_legacy_sp_core_ini_config_values(config=config)
    flashlight_live.apply_auto_exposure_config(config=config, args=args)
    flashlight_live.apply_realistic_live_renderer_config(config=config, args=args)
    config.SPEAR.INSTANCE.COMMAND_LINE_ARGS.resx = int(width)
    config.SPEAR.INSTANCE.COMMAND_LINE_ARGS.resy = int(height)
    if (get_rgb_capture_source(args=args) == RGB_CAPTURE_SOURCE_VIEWPORT
            or getattr(args, "raw_main_view_warmup_frames", 0)):
        # Offscreen SDL otherwise clamps the viewport to the host desktop.
        config.SPEAR.INSTANCE.COMMAND_LINE_ARGS.forceres = None
    config.SP_SERVICES.INITIALIZE_ENGINE_SERVICE.OVERRIDE_BENCHMARKING = True
    config.SP_SERVICES.INITIALIZE_ENGINE_SERVICE.BENCHMARKING = True
    config.SP_SERVICES.INITIALIZE_ENGINE_SERVICE.BENCHMARKING_MAX_NUM_FRAMES = int(max_num_frames)
    map_path = get_recorded_map_path(args=args, recorded_path=recorded_path)
    if map_path is not None:
        config.SP_SERVICES.INITIALIZE_ENGINE_SERVICE.OVERRIDE_GAME_DEFAULT_MAP = True
        config.SP_SERVICES.INITIALIZE_ENGINE_SERVICE.GAME_DEFAULT_MAP = map_path
    config.freeze()
    return config


def _find_repository_root(start_path):
    current = os.path.abspath(start_path)
    while True:
        if os.path.exists(os.path.join(current, ".git")):
            return os.path.realpath(current)
        parent = os.path.dirname(current)
        if parent == current:
            return None
        current = parent


def _path_has_symlink_component(path):
    current = os.path.abspath(path)
    parts = current.split(os.sep)
    probe = os.sep
    for part in parts:
        if not part:
            continue
        probe = os.path.join(probe, part)
        if os.path.lexists(probe) and os.path.islink(probe):
            return True
    return False


class OutputLock:
    """Cooperative whole-render lock for one final output path.

    This is an advisory Linux lock. It coordinates SPEAR processes that use this
    entry point; it does not prevent the same principal from bypassing the lock
    and mutating output, staging, quarantine, or child paths directly.
    """

    def __init__(self, output_dir, run_id=None):
        self.output_dir = validate_output_path_safety(output_dir=output_dir)
        self.run_id = run_id or uuid.uuid4().hex
        basename = os.path.basename(self.output_dir)
        self.lock_file = os.path.join(
            os.path.dirname(self.output_dir),
            f".{basename}{OUTPUT_LOCK_SUFFIX}")
        self._fd = None

    def acquire(self):
        if not sys.platform.startswith("linux") or fcntl is None:
            raise OSError(
                errno.ENOTSUP,
                "Recorded-path output locking requires Linux fcntl.flock support")
        flags = (
            os.O_RDWR | os.O_CREAT | getattr(os, "O_CLOEXEC", 0)
            | getattr(os, "O_NOFOLLOW", 0))
        fd = os.open(self.lock_file, flags, 0o600)
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise ValueError(f"Output lock path is not a regular file: {self.lock_file}")
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                os.lseek(fd, 0, os.SEEK_SET)
                holder = os.read(fd, 4096).decode("utf-8", errors="replace").strip()
                detail = holder or "holder identity unavailable"
                raise RuntimeError(
                    f"Output is locked by another SPEAR render: {self.output_dir}; {detail}") from exc
            identity = json.dumps({
                "output_realpath": self.output_dir,
                "pid": os.getpid(),
                "run_id": self.run_id,
            }, sort_keys=True).encode("utf-8") + b"\n"
            os.ftruncate(fd, 0)
            os.lseek(fd, 0, os.SEEK_SET)
            os.write(fd, identity)
            os.fsync(fd)
        except Exception:
            os.close(fd)
            raise
        self._fd = fd
        return self

    def release(self):
        if self._fd is None:
            return
        fd = self._fd
        self._fd = None
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)

    def __enter__(self):
        return self.acquire()

    def __exit__(self, exc_type, exc_value, traceback):
        self.release()


def validate_output_path_safety(output_dir):
    absolute = os.path.abspath(output_dir)
    real = os.path.realpath(absolute)
    home = os.path.realpath(os.path.expanduser("~"))
    repository_root = _find_repository_root(os.path.dirname(__file__))
    protected = {os.path.realpath(os.sep), home}
    if repository_root is not None:
        protected.add(repository_root)
    if _path_has_symlink_component(absolute) or absolute != real:
        raise ValueError(f"Refusing output path with a symlink component or escape: {output_dir}")
    for protected_path in protected:
        if real == protected_path or os.path.commonpath([protected_path, real]) == real:
            raise ValueError(f"Refusing broad or protected output directory: {output_dir}")
    return real


def validate_output_dir_for_overwrite(
        output_dir,
        *,
        expected_output_realpath=None,
        expected_identity=None):
    real = validate_output_path_safety(output_dir=output_dir)
    if expected_identity is not None:
        actual_stat = os.lstat(real)
        actual_identity = (actual_stat.st_dev, actual_stat.st_ino)
        if actual_identity != expected_identity:
            raise ValueError(
                f"Refusing output directory whose identity changed during quarantine: {output_dir}")
    marker_file = os.path.join(real, OUTPUT_OWNER_MARKER)
    if not os.path.isfile(marker_file) or os.path.islink(marker_file):
        raise ValueError(
            f"Refusing to delete unowned existing output directory: {output_dir}. "
            f"Expected run-owned marker {OUTPUT_OWNER_MARKER}.")
    try:
        with open(marker_file, "r", encoding="utf-8") as f:
            marker = json.load(f)
    except (OSError, ValueError) as exc:
        raise ValueError(f"Refusing output directory with invalid ownership marker: {output_dir}") from exc
    marker_realpath = real if expected_output_realpath is None else expected_output_realpath
    if marker.get("owner") != OUTPUT_OWNER_ID or marker.get("output_realpath") != marker_realpath:
        raise ValueError(
            f"Refusing output directory whose ownership marker does not match: {output_dir}. "
            f"Marker threat model: {OUTPUT_OWNER_THREAT_MODEL}")
    return real


def _write_output_owner_marker_fd(directory_fd, output_realpath):
    marker_fd = os.open(
        OUTPUT_OWNER_MARKER,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
        0o600,
        dir_fd=directory_fd)
    with os.fdopen(marker_fd, "w", encoding="utf-8") as f:
        json.dump({
            "owner": OUTPUT_OWNER_ID,
            "output_realpath": output_realpath,
            "threat_model": OUTPUT_OWNER_THREAT_MODEL,
        }, f, indent=2, sort_keys=True)
        f.write("\n")


def write_output_owner_marker(output_dir, output_realpath=None):
    real = os.path.realpath(output_dir)
    marker_realpath = real if output_realpath is None else os.path.realpath(output_realpath)
    directory_fd = os.open(
        real, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0))
    try:
        _write_output_owner_marker_fd(directory_fd, marker_realpath)
    finally:
        os.close(directory_fd)
    marker_file = os.path.join(real, OUTPUT_OWNER_MARKER)
    return marker_file


def _stat_identity(value):
    return (value.st_dev, value.st_ino)


def _open_directory_at(parent_fd, name):
    return os.open(
        name,
        os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0),
        dir_fd=parent_fd)


def _read_and_validate_owner_marker_fd(directory_fd, expected_output_realpath):
    try:
        marker_fd = os.open(
            OUTPUT_OWNER_MARKER,
            os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0),
            dir_fd=directory_fd)
    except OSError as exc:
        raise ValueError(
            f"Refusing to delete unowned existing output directory. "
            f"Expected run-owned marker {OUTPUT_OWNER_MARKER}.") from exc
    try:
        if not stat.S_ISREG(os.fstat(marker_fd).st_mode):
            raise ValueError("Refusing output directory with invalid ownership marker")
        with os.fdopen(marker_fd, "r", encoding="utf-8") as marker_stream:
            marker_fd = None
            marker = json.load(marker_stream)
    except (OSError, ValueError) as exc:
        raise ValueError("Refusing output directory with invalid ownership marker") from exc
    finally:
        if marker_fd is not None:
            os.close(marker_fd)
    if (marker.get("owner") != OUTPUT_OWNER_ID
            or marker.get("output_realpath") != expected_output_realpath):
        raise ValueError(
            "Refusing output directory whose ownership marker does not match. "
            f"Marker threat model: {OUTPUT_OWNER_THREAT_MODEL}")


def _identity_paths_in_parent(parent_fd, parent_path, expected_identity):
    paths = []
    with os.scandir(parent_fd) as entries:
        for entry in entries:
            try:
                if _stat_identity(entry.stat(follow_symlinks=False)) == expected_identity:
                    paths.append(os.path.join(parent_path, entry.name))
            except FileNotFoundError:
                continue
    return paths


def _root_name_matches(parent_fd, name, expected_identity):
    try:
        return _stat_identity(os.stat(name, dir_fd=parent_fd, follow_symlinks=False)) == expected_identity
    except FileNotFoundError:
        return False


def _delete_directory_contents_fd(directory_fd):
    """Recursively remove contents through pinned directory descriptors."""
    with os.scandir(directory_fd) as entries:
        names = [entry.name for entry in entries]
    for name in names:
        try:
            entry_stat = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
        except FileNotFoundError:
            continue
        if stat.S_ISDIR(entry_stat.st_mode):
            child_fd = _open_directory_at(directory_fd, name)
            try:
                child_identity = _stat_identity(os.fstat(child_fd))
                if child_identity != _stat_identity(entry_stat):
                    raise ValueError(f"Directory entry changed identity during cleanup: {name}")
                _delete_directory_contents_fd(child_fd)
                if not _root_name_matches(directory_fd, name, child_identity):
                    raise ValueError(f"Directory entry changed identity during cleanup: {name}")
                os.rmdir(name, dir_fd=directory_fd)
            finally:
                os.close(child_fd)
        else:
            os.unlink(name, dir_fd=directory_fd)


def _preserved_identity_description(parent_fd, parent_path, expected_identity):
    paths = _identity_paths_in_parent(parent_fd, parent_path, expected_identity)
    if paths:
        return ", ".join(paths)
    return "no discoverable pathname in the original parent (the opened expected inode was not a replacement)"


def quarantine_and_delete_owned_output_dir(output_dir):
    """Move a target out of its replaceable pathname before validating/deleting it.

    Ownership markers prevent accidental or wrong-path deletion for cooperating
    SPEAR processes. They are not an authentication mechanism and do not resist
    deliberate same-principal marker forgery, lock bypass, or private-name mutation.
    Failed validation never restores an inode found through a replaceable name;
    expected data stays at the accurately reported discoverable path.
    """
    output_realpath = validate_output_path_safety(output_dir=output_dir)
    parent = os.path.dirname(output_realpath)
    basename = os.path.basename(output_realpath)
    parent_fd = os.open(
        parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0))
    output_fd = None
    quarantine_fd = None
    try:
        output_fd = _open_directory_at(parent_fd, basename)
        expected_identity = _stat_identity(os.fstat(output_fd))
        _read_and_validate_owner_marker_fd(output_fd, output_realpath)
        quarantine_name = f".{basename}.spear-quarantine-{uuid.uuid4().hex}"
        quarantine_path = os.path.join(parent, quarantine_name)
        if not _publish_directory_no_replace(parent_fd, basename, quarantine_name):
            raise ValueError(
                "Refusing to quarantine output because the selected destination appeared; "
                f"the destination and original output were left untouched: {quarantine_path}")
        quarantine_fd = _open_directory_at(parent_fd, quarantine_name)
        if _stat_identity(os.fstat(quarantine_fd)) != expected_identity:
            preserved = _preserved_identity_description(parent_fd, parent, expected_identity)
            raise ValueError(
                "Refusing to delete quarantined output because the moved name does not identify "
                f"the opened expected inode. Expected data remains at {preserved}; the object at "
                f"{quarantine_path} was left untouched.")
        validate_output_dir_for_overwrite(
            output_dir=quarantine_path,
            expected_output_realpath=output_realpath,
            expected_identity=expected_identity)
        if not _root_name_matches(parent_fd, quarantine_name, expected_identity):
            preserved = _preserved_identity_description(parent_fd, parent, expected_identity)
            raise ValueError(
                "Refusing to delete quarantined output because its pathname changed identity after "
                f"validation. Expected data remains at {preserved}; the replacement at "
                f"{quarantine_path} was left untouched.")
        _delete_directory_contents_fd(quarantine_fd)
        if not _root_name_matches(parent_fd, quarantine_name, expected_identity):
            preserved = _preserved_identity_description(parent_fd, parent, expected_identity)
            raise ValueError(
                "Refusing to remove the quarantine name because it no longer identifies the opened "
                f"expected inode. Remaining expected data is at {preserved}; the replacement at "
                f"{quarantine_path} was left untouched.")
        os.rmdir(quarantine_name, dir_fd=parent_fd)
        return quarantine_path
    except Exception as exc:
        if isinstance(exc, ValueError) and str(exc).startswith("Refusing to delete quarantined output because"):
            raise
        preserved = _preserved_identity_description(parent_fd, parent, expected_identity) if output_fd is not None else output_realpath
        raise ValueError(
            f"Refusing to delete output; expected data remains at {preserved}. "
            "Any mismatched replacement was left untouched and was not restored as expected data. "
            f"{exc}") from exc
    finally:
        if quarantine_fd is not None:
            os.close(quarantine_fd)
        if output_fd is not None:
            os.close(output_fd)
        os.close(parent_fd)


def _publish_directory_no_replace(parent_fd, source_name, destination_name):
    if sys.platform.startswith("linux"):
        libc = ctypes.CDLL(None, use_errno=True)
        renameat2 = getattr(libc, "renameat2", None)
        if renameat2 is None:
            raise OSError(errno.ENOTSUP, "atomic no-replace publication is unavailable")
        renameat2.argtypes = [
            ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
        renameat2.restype = ctypes.c_int
        result = renameat2(
            parent_fd, os.fsencode(source_name), parent_fd, os.fsencode(destination_name), 1)
        if result == 0:
            return True
        error_number = ctypes.get_errno()
        if error_number in (errno.EEXIST, errno.ENOTEMPTY):
            return False
        raise OSError(error_number, os.strerror(error_number), destination_name)
    if os.name == "nt":
        try:
            os.rename(source_name, destination_name, src_dir_fd=parent_fd, dst_dir_fd=parent_fd)
        except FileExistsError:
            return False
        return True
    raise OSError(errno.ENOTSUP, "atomic no-replace publication is unavailable")


def _build_and_publish_output_skeleton(output_dir):
    parent = os.path.dirname(output_dir)
    basename = os.path.basename(output_dir)
    parent_fd = os.open(
        parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0))
    staging_fd = None
    try:
        while True:
            staging_name = f".{basename}.spear-stage-{uuid.uuid4().hex}"
            try:
                os.mkdir(staging_name, mode=0o700, dir_fd=parent_fd)
                break
            except FileExistsError:
                continue
        staging_path = os.path.join(parent, staging_name)
        staging_fd = _open_directory_at(parent_fd, staging_name)
        staging_identity = _stat_identity(os.fstat(staging_fd))
        os.mkdir("frames", mode=0o700, dir_fd=staging_fd)
        frames_fd = _open_directory_at(staging_fd, "frames")
        try:
            os.mkdir("rgb", mode=0o700, dir_fd=frames_fd)
        finally:
            os.close(frames_fd)
        _write_output_owner_marker_fd(staging_fd, output_dir)
        if not _root_name_matches(parent_fd, staging_name, staging_identity):
            raise ValueError(
                f"Private staged output changed identity; it was preserved at {staging_path}.")
        if not _publish_directory_no_replace(parent_fd, staging_name, basename):
            raise ValueError(
                f"Refusing to publish output because the final path appeared: {output_dir}. "
                f"The replacement was left untouched; private staged tool output remains at {staging_path}.")
        if not _root_name_matches(parent_fd, basename, staging_identity):
            raise ValueError(
                f"Published output identity could not be verified at {output_dir}; no further files were written.")
        return os.path.join(output_dir, "frames", "rgb")
    finally:
        if staging_fd is not None:
            os.close(staging_fd)
        os.close(parent_fd)


def prepare_output_dirs(output_dir, keep_existing_output):
    output_dir = os.path.abspath(output_dir)
    validate_output_path_safety(output_dir=output_dir)
    output_existed = os.path.exists(output_dir)
    if os.path.lexists(output_dir) and not os.path.isdir(output_dir):
        raise ValueError(f"Output path exists but is not a directory: {output_dir}")
    if os.path.exists(output_dir) and not keep_existing_output:
        quarantine_and_delete_owned_output_dir(output_dir=output_dir)
        output_existed = False
    if not output_existed:
        return _build_and_publish_output_skeleton(output_dir)
    frames_dir = os.path.join(output_dir, "frames", "rgb")
    os.makedirs(frames_dir, exist_ok=True)
    # Never convert an arbitrary existing directory into a deletable, tool-owned
    # directory merely because --keep-existing-output was used.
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
        capture_synchronization=None,
        observed_pose_evidence=None,
        raw_frame_evidence=None,
        planar_calibration_target=None):
    dataset_config = dataset_config or make_default_dataset_config()
    dataset_outputs = dataset_outputs or {}
    production_raw = getattr(args, "rgb_format", "preview_only_final_tone_png") == "bayer_rggb16le"
    output_channels = (["raw_bayer"] if production_raw else ["rgb"]) + get_structured_output_channels(
        dataset_config=dataset_config)
    structured_output_channels = get_structured_output_channels(dataset_config=dataset_config)
    camera_model = get_render_camera_model(args=args, recorded_path=recorded_path)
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
            "camera": path_recording.to_plain_dict(camera_model),
            "fps": float(fps),
            "frame_count": int(frame_count),
            "output_channels": output_channels,
            "rgb_capture_source": rgb_capture_source,
            "disable_auto_exposure": bool(args.disable_auto_exposure),
            "disable_flashlight": bool(args.disable_flashlight),
            "disable_scene_lights": bool(args.disable_scene_lights),
            "scene_light_intensity_scale": float(args.scene_light_intensity_scale),
            "startup_warmup_seconds": float(get_replay_startup_warmup_seconds(args=args)),
            "raw_main_view_streaming_warmup": {
                "frames_per_sample": int(getattr(args, "raw_main_view_warmup_frames", 0)),
                "enabled": bool(getattr(args, "raw_main_view_warmup_frames", 0)),
                "note": "Main viewport follows recorded pose for texture residency; RAW component history/exposure settings are unchanged. Extra engine steps can advance animated scene content.",
            },
            "live_lighting_mode": args.live_lighting_mode,
            "flashlight_profile": flashlight_profiles.get_resolved_flashlight_settings(args),
            "camera_light_coverage": flashlight_profiles.get_camera_light_coverage(
                camera_model=camera_model,
                args=args),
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
        "collection_provenance": {
            "sequence_run_id": getattr(args, "sequence_run_id", None),
            "condition_id": getattr(args, "condition_id", None),
            "ambient_state": getattr(args, "ambient_state", None),
            "source_state": getattr(args, "source_state", None),
            "source_k": getattr(args, "source_k", None),
            "calibrated_reference_intensity": getattr(args, "calibrated_reference_intensity", None),
            "exposure_contract_intent": getattr(args, "exposure_contract_intent", None),
            "camera_intent": {
                "requested_hfov_degrees": camera_model["requested_hfov_degrees"],
                "requested_vfov_degrees": camera_model["requested_vfov_degrees"],
                "effective_aspect_contract": (
                    getattr(args, "effective_aspect_contract", None)
                    or camera_model["conversion_method"]),
            },
            "cone_intent": {
                "unreal_inner_half_angle_degrees": float(args.inner_cone_angle),
                "unreal_outer_half_angle_degrees": float(args.outer_cone_angle),
                "inner_full_cone_fov_degrees": float(args.inner_cone_angle) * 2.0,
                "outer_full_cone_fov_degrees": float(args.outer_cone_angle) * 2.0,
                "inner_cone_role": "fully-bright-core-boundary",
                "outer_cone_role": "outer-support-cutoff",
            },
            "format_truth": getattr(args, "format_truth", None),
            "plan_digest": getattr(args, "plan_digest", None),
            "input_digest": getattr(args, "input_digest", None),
            "attempt_nonce": getattr(args, "attempt_nonce", None),
        },
        "observed_pose_evidence": observed_pose_evidence or {
            "state": "unavailable",
            "source": "runtime_world_transform_readback",
            "pose_hashes": [],
            "poses": [],
        },
    }
    if planar_calibration_target is not None:
        metadata["planar_calibration_target"] = path_recording.to_plain_dict(
            planar_calibration_target)
    if production_raw:
        metadata["production_raw"] = {
            "backend_requested": True,
            "backend_runtime_verified": len(raw_frame_evidence or []) == int(frame_count),
            "policy": orbit_collection.make_synthetic_bayer_policy(
                args.synthetic_bayer_fixed_global_gain, args.raw_preview),
            "frame_evidence": path_recording.to_plain_dict(raw_frame_evidence or []),
            "provenance_limitation": (
                "Renderer-derived synthetic Bayer; not native camera RAW and not an official CLID preprocessing format."),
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
            "requested": args.rgb_format != "bayer_rggb16le",
            "volume_count": (
                0 if args.rgb_format == "bayer_rggb16le" else int(len(post_process_volumes))),
        },
        "flashlight_ray_traced_shadow_state": light_ray_traced_shadow_state,
    })


def set_replay_viewport_pose(pawn, player_controller, viewport_desc):
    pawn.K2_SetActorLocation(NewLocation=viewport_desc["camera_location"])
    player_controller.SetControlRotation(NewRotation=viewport_desc["camera_rotation"])


def set_replay_camera_fov(player_controller, fov_degrees, camera_model=None, game=None):
    is_spear_proxy = isinstance(player_controller, orbit_collection.spear.UnrealObject)
    state = {
        "requested": float(fov_degrees),
        "applied": False,
        "command_dispatched": False,
        "aspect_ratio_applied": False,
        "readback": {
            "state": "not-performed",
            "runtime_readback_performed": False,
        },
        "optional_property_writes": (
            "not-performed-for-spear-proxy" if is_spear_proxy else "attempted-for-python-object"),
    }
    if camera_model is not None:
        state.update({
            "requested_hfov_degrees": camera_model["requested_hfov_degrees"],
            "requested_vfov_degrees": camera_model["requested_vfov_degrees"],
            "effective_hfov_degrees": camera_model["effective_hfov_degrees"],
            "effective_vfov_degrees": camera_model["effective_vfov_degrees"],
            "aspect_ratio": camera_model["effective_aspect_ratio"],
            "conversion_method": camera_model["conversion_method"],
            "tolerance": camera_model["tolerance"],
        })
        if not is_spear_proxy:
            for property_name in (
                    "PlayerCameraManager.ViewTarget.POV.aspectRatio",
                    "PlayerCameraManager.ViewTarget.POV.AspectRatio"):
                try:
                    player_controller.set_property_value(
                        property_name,
                        float(camera_model["effective_aspect_ratio"]))
                    state["aspect_ratio_applied"] = True
                except Exception:
                    pass
        state["constrained_aspect_applied"] = False
        if not is_spear_proxy:
            for property_name in (
                    "PlayerCameraManager.ViewTarget.POV.bConstrainAspectRatio",
                    "PlayerCameraManager.ViewTarget.POV.constrainAspectRatio"):
                try:
                    player_controller.set_property_value(property_name, True)
                    state["constrained_aspect_applied"] = True
                except Exception:
                    pass
    if not is_spear_proxy:
        for property_name in (
                "PlayerCameraManager.ViewTarget.POV.fOV",
                "PlayerCameraManager.ViewTarget.POV.firstPersonFOV"):
            try:
                player_controller.set_property_value(property_name, float(fov_degrees))
                state["command_dispatched"] = True
            except Exception:
                pass
    player_camera_manager = orbit_collection.materialize_player_camera_manager(player_controller)
    if player_camera_manager is not None:
        if camera_model is not None and isinstance(player_camera_manager, spear.UnrealObject):
            # UE5.5 APlayerCameraManager::UpdateViewTarget resets POV.AspectRatio
            # from this reflected property each frame. Writing POV alone cannot
            # persist the requested optics on the default spectator pawn.
            player_camera_manager.set_property_value(
                "DefaultAspectRatio", float(camera_model["effective_aspect_ratio"]))
            state["aspect_ratio_applied"] = True
        state["command_dispatched"] = (
            state["command_dispatched"]
            or flashlight_live.try_call_method(
                player_camera_manager,
                "SetFOV",
                NewFOV=float(fov_degrees)))
    state["command_dispatched"] = (
        state["command_dispatched"]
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
    if not state["command_dispatched"] and game is not None:
        state["command_dispatched"] = flashlight_live.try_execute_console_command(
            game=game,
            player_controller=player_controller,
            command=f"fov {float(fov_degrees)}")
    return state


def verify_replay_viewport_fov(game, viewport_desc, tolerance_degrees=0.1):
    actual = game.rendering_service.get_current_viewport_desc(only_get_pose=False)
    expected_hfov = float(viewport_desc["fov_x_degrees"])
    actual_hfov = float(actual["fov_x_degrees"])
    delta = actual_hfov - expected_hfov
    state = {
        "state": "verified",
        "runtime_readback_performed": True,
        "source": "GameRenderingService.get_current_viewport_desc",
        "expected_hfov_degrees": expected_hfov,
        "actual_hfov_degrees": actual_hfov,
        "delta_hfov_degrees": delta,
        "tolerance_degrees": float(tolerance_degrees),
        "actual_width": int(actual["viewport_size_x"]),
        "actual_height": int(actual["viewport_size_y"]),
        "verdict": "pass" if abs(delta) <= tolerance_degrees else "fail",
    }
    state["dimensions_verdict"] = (
        "pass" if state["actual_width"] == int(viewport_desc["viewport_size_x"])
        and state["actual_height"] == int(viewport_desc["viewport_size_y"])
        else "fail")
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


def make_viewport_screenshot_request_file(frame_file, request_id=None):
    frame_file = os.path.abspath(os.path.normpath(frame_file))
    frame_dir, frame_name = os.path.split(frame_file)
    request_prefix = ".spear_viewport_capture_"
    if request_id is not None:
        request_id = str(request_id)
        if not re.fullmatch(r"[A-Za-z0-9_-]+", request_id):
            raise ValueError("Viewport screenshot request ID contains unsafe characters.")
        request_prefix += f"{request_id}_"
    return os.path.join(frame_dir, f"{request_prefix}{frame_name}")


def make_high_res_screenshot_duplicate_file(frame_file, suffix_index=0):
    root, ext = os.path.splitext(os.path.abspath(os.path.normpath(frame_file)))
    return f"{root}{int(suffix_index):0{HIGH_RES_SCREENSHOT_SUFFIX_DIGITS}d}{ext}"


def find_high_res_screenshot_duplicate_files(frame_file):
    frame_file = os.path.abspath(os.path.normpath(frame_file))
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
        "rejected_stale_files": [],
        "rejected_non_regular_files": [],
    }


def merge_viewport_screenshot_cleanup_state(target, source):
    target["promoted_duplicate_files"].extend(source.get("promoted_duplicate_files", []))
    target["removed_duplicate_files"].extend(source.get("removed_duplicate_files", []))
    target["rejected_stale_files"].extend(source.get("rejected_stale_files", []))
    target["rejected_non_regular_files"].extend(source.get("rejected_non_regular_files", []))
    return target


def remove_high_res_screenshot_duplicates(frame_file):
    cleanup_state = make_viewport_screenshot_cleanup_state()
    for duplicate_file in find_high_res_screenshot_duplicate_files(frame_file=frame_file):
        try:
            entry_stat = os.lstat(duplicate_file)
        except FileNotFoundError:
            continue
        if not stat.S_ISREG(entry_stat.st_mode):
            cleanup_state["rejected_non_regular_files"].append(duplicate_file)
        if not stat.S_ISDIR(entry_stat.st_mode):
            os.unlink(duplicate_file)
            cleanup_state["removed_duplicate_files"].append(duplicate_file)
    return cleanup_state


def _inspect_screenshot_entry(frame_file, not_before_time_ns=None):
    try:
        file_stat = os.lstat(frame_file)
    except FileNotFoundError:
        return {"exists": False, "valid": False, "stale": False, "regular": False}
    regular = stat.S_ISREG(file_stat.st_mode)
    fresh = not_before_time_ns is None or file_stat.st_mtime_ns >= int(not_before_time_ns)
    return {
        "exists": True,
        "valid": regular and file_stat.st_size > 0 and fresh,
        "stale": regular and not fresh,
        "regular": regular,
        "directory": stat.S_ISDIR(file_stat.st_mode),
    }


def _reject_or_remove_screenshot_entry(frame_file, cleanup_state):
    """Inspect a lexical owned-directory entry before unlinking; never follow links."""
    entry = _inspect_screenshot_entry(frame_file=frame_file)
    if not entry["exists"]:
        return True
    if not entry["regular"]:
        cleanup_state["rejected_non_regular_files"].append(frame_file)
    if entry.get("directory"):
        return False
    os.unlink(frame_file)
    return True


def normalize_high_res_screenshot_output(frame_file, not_before_time_ns=None):
    frame_file = os.path.abspath(os.path.normpath(frame_file))
    cleanup_state = make_viewport_screenshot_cleanup_state()
    entry = _inspect_screenshot_entry(
        frame_file=frame_file,
        not_before_time_ns=not_before_time_ns)
    saved = entry["valid"]
    if entry["stale"]:
        cleanup_state["rejected_stale_files"].append(frame_file)
        os.unlink(frame_file)
    elif entry["exists"] and not entry["regular"]:
        _reject_or_remove_screenshot_entry(frame_file, cleanup_state)
    duplicate_files = find_high_res_screenshot_duplicate_files(frame_file=frame_file)
    if not saved:
        for duplicate_file in duplicate_files:
            duplicate_entry = _inspect_screenshot_entry(
                frame_file=duplicate_file,
                not_before_time_ns=not_before_time_ns)
            if duplicate_entry["stale"]:
                cleanup_state["rejected_stale_files"].append(duplicate_file)
                os.unlink(duplicate_file)
                continue
            if duplicate_entry["exists"] and not duplicate_entry["regular"]:
                _reject_or_remove_screenshot_entry(duplicate_file, cleanup_state)
                continue
            if duplicate_entry["valid"]:
                os.replace(duplicate_file, frame_file)
                cleanup_state["promoted_duplicate_files"].append(duplicate_file)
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


def finalize_viewport_screenshot_output(request_file, frame_file, not_before_time_ns=None):
    request_file = os.path.abspath(os.path.normpath(request_file))
    frame_file = os.path.abspath(os.path.normpath(frame_file))
    request_state = normalize_high_res_screenshot_output(
        frame_file=request_file,
        not_before_time_ns=not_before_time_ns)
    cleanup_state = request_state["cleanup"]
    if not request_state["saved"]:
        return {
            "saved": False,
            "cleanup": cleanup_state,
        }
    if not _reject_or_remove_screenshot_entry(frame_file, cleanup_state):
        return {"saved": False, "cleanup": cleanup_state}
    os.replace(request_file, frame_file)
    merge_viewport_screenshot_cleanup_state(
        cleanup_state,
        remove_high_res_screenshot_duplicates(frame_file=request_file))
    merge_viewport_screenshot_cleanup_state(
        cleanup_state,
        remove_high_res_screenshot_duplicates(frame_file=frame_file))
    return {
        "saved": _inspect_screenshot_entry(frame_file=frame_file)["valid"],
        "cleanup": cleanup_state,
    }


def summarize_viewport_screenshot_cleanup(cleanup_state):
    return {
        "promoted_duplicate_count": len(cleanup_state.get("promoted_duplicate_files", [])),
        "removed_duplicate_count": len(cleanup_state.get("removed_duplicate_files", [])),
        "rejected_stale_count": len(cleanup_state.get("rejected_stale_files", [])),
        "rejected_non_regular_count": len(cleanup_state.get("rejected_non_regular_files", [])),
        "promoted_duplicate_files": cleanup_state.get("promoted_duplicate_files", []),
        "removed_duplicate_files": cleanup_state.get("removed_duplicate_files", []),
        "rejected_stale_files": cleanup_state.get("rejected_stale_files", []),
        "rejected_non_regular_files": cleanup_state.get("rejected_non_regular_files", []),
    }


def make_viewport_screenshot_commands(frame_file, width, height, request_file=None):
    if request_file is None:
        request_file = make_viewport_screenshot_request_file(frame_file=frame_file)
    screenshot_file = os.path.abspath(os.path.normpath(request_file)).replace("\\", "/")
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
        structured_capture_context=None,
        replay_pose_context=None):
    boundary_state = {
        "console_command_applied": None,
        "structured_component_data": None,
    }
    pose_context = replay_pose_context or structured_capture_context
    with instance.begin_frame():
        if pose_context is not None:
            set_replay_viewport_pose(
                pawn=pose_context["pawn"],
                player_controller=player_controller,
                viewport_desc=pose_context["viewport_desc"])
            update_replay_flashlight_pose(
                flashlight=pose_context["flashlight"],
                spot_light_component=pose_context["spot_light_component"],
                viewport_desc=pose_context["viewport_desc"],
                command=pose_context["command"])
        if structured_capture_context is not None:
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
        timeout_seconds=VIEWPORT_SCREENSHOT_TIMEOUT_SECONDS,
        poll_interval_seconds=VIEWPORT_SCREENSHOT_POLL_INTERVAL_SECONDS,
        max_wait_frames=VIEWPORT_SCREENSHOT_MAX_WAIT_FRAMES,
        boundary_callback=None,
        latest_boundary_state=None,
        not_before_time_ns=None,
        monotonic_fn=time.monotonic,
        sleep_fn=time.sleep):
    timeout_seconds = float(timeout_seconds)
    poll_interval_seconds = float(poll_interval_seconds)
    max_wait_frames = int(max_wait_frames)
    if timeout_seconds <= 0.0 or poll_interval_seconds < 0.0 or max_wait_frames < 0:
        raise ValueError("Viewport screenshot wait policy is invalid.")
    cleanup_state = make_viewport_screenshot_cleanup_state()
    started_at = monotonic_fn()
    poll_attempts = 0
    wait_frames = 0
    timeout_reason = None
    while True:
        poll_attempts += 1
        output_state = normalize_high_res_screenshot_output(
            frame_file=frame_file,
            not_before_time_ns=not_before_time_ns)
        merge_viewport_screenshot_cleanup_state(cleanup_state, output_state["cleanup"])
        if output_state["saved"]:
            return {
                "saved": True,
                "wait_frames": wait_frames,
                "poll_attempts": poll_attempts,
                "wait_duration_seconds": max(monotonic_fn() - started_at, 0.0),
                "timeout_seconds": timeout_seconds,
                "poll_interval_seconds": poll_interval_seconds,
                "max_wait_frames": max_wait_frames,
                "timeout_reason": None,
                "cleanup": cleanup_state,
                "boundary_state": latest_boundary_state,
            }
        elapsed = max(monotonic_fn() - started_at, 0.0)
        if elapsed >= timeout_seconds:
            timeout_reason = "elapsed-time-limit"
            break
        if wait_frames >= max_wait_frames:
            timeout_reason = "engine-frame-limit"
            break
        if boundary_callback is None:
            with instance.begin_frame():
                pass
            with instance.end_frame(single_step=True):
                pass
        else:
            latest_boundary_state = boundary_callback()
        wait_frames += 1
        if poll_interval_seconds > 0.0:
            sleep_fn(min(poll_interval_seconds, max(timeout_seconds - elapsed, 0.0)))
    return {
        "saved": False,
        "wait_frames": wait_frames,
        "poll_attempts": poll_attempts,
        "wait_duration_seconds": max(monotonic_fn() - started_at, 0.0),
        "timeout_seconds": timeout_seconds,
        "poll_interval_seconds": poll_interval_seconds,
        "max_wait_frames": max_wait_frames,
        "timeout_reason": timeout_reason,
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
        structured_capture_context=None,
        replay_pose_context=None,
        timeout_seconds=VIEWPORT_SCREENSHOT_TIMEOUT_SECONDS,
        poll_interval_seconds=VIEWPORT_SCREENSHOT_POLL_INTERVAL_SECONDS):
    request_id = uuid.uuid4().hex
    request_file = make_viewport_screenshot_request_file(
        frame_file=frame_file,
        request_id=request_id)
    cleanup_state = make_viewport_screenshot_cleanup_state()
    _reject_or_remove_screenshot_entry(frame_file, cleanup_state)
    _reject_or_remove_screenshot_entry(request_file, cleanup_state)
    merge_viewport_screenshot_cleanup_state(
        cleanup_state,
        remove_high_res_screenshot_duplicates(frame_file=frame_file))
    merge_viewport_screenshot_cleanup_state(
        cleanup_state,
        remove_high_res_screenshot_duplicates(frame_file=request_file))
    attempts = []
    for command in make_viewport_screenshot_commands(
            frame_file=frame_file,
            width=width,
            height=height,
            request_file=request_file):
        request_started_time_ns = time.time_ns()
        freshness_cutoff_time_ns = request_started_time_ns - int(
            VIEWPORT_SCREENSHOT_FRESHNESS_SLACK_SECONDS * 1_000_000_000)
        command_boundary_state = capture_viewport_boundary(
            instance=instance,
            game=game,
            player_controller=player_controller,
            console_command=command,
            structured_capture_context=structured_capture_context,
            replay_pose_context=replay_pose_context)
        wait_state = wait_for_viewport_screenshot(
            instance=instance,
            frame_file=request_file,
            boundary_callback=(
                lambda: capture_viewport_boundary(
                    instance=instance,
                    game=game,
                    player_controller=player_controller,
                    structured_capture_context=structured_capture_context,
                    replay_pose_context=replay_pose_context)
                if replay_pose_context is not None or structured_capture_context is not None
                else None),
            latest_boundary_state=command_boundary_state,
            timeout_seconds=timeout_seconds,
            poll_interval_seconds=poll_interval_seconds,
            not_before_time_ns=freshness_cutoff_time_ns)
        merge_viewport_screenshot_cleanup_state(cleanup_state, wait_state["cleanup"])
        output_state = finalize_viewport_screenshot_output(
            request_file=request_file,
            frame_file=frame_file,
            not_before_time_ns=freshness_cutoff_time_ns)
        merge_viewport_screenshot_cleanup_state(cleanup_state, output_state["cleanup"])
        attempts.append({
            "method": VIEWPORT_RGB_CAPTURE_METHOD_HIGH_RES_SHOT,
            "command": command,
            "request_file": os.path.abspath(os.path.normpath(request_file)),
            "request_id": request_id,
            "output_file": os.path.abspath(os.path.normpath(frame_file)),
            "applied": command_boundary_state["console_command_applied"],
            "saved": output_state["saved"],
            "wait_frames": wait_state["wait_frames"],
            "poll_attempts": wait_state["poll_attempts"],
            "wait_duration_seconds": wait_state["wait_duration_seconds"],
            "timeout_seconds": wait_state["timeout_seconds"],
            "poll_interval_seconds": wait_state["poll_interval_seconds"],
            "max_wait_frames": wait_state["max_wait_frames"],
            "timeout_reason": wait_state["timeout_reason"],
            "request_started_time_ns": request_started_time_ns,
            "freshness_cutoff_time_ns": freshness_cutoff_time_ns,
            "freshness_slack_seconds": VIEWPORT_SCREENSHOT_FRESHNESS_SLACK_SECONDS,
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
        structured_capture_context=None,
        timeout_seconds=VIEWPORT_SCREENSHOT_TIMEOUT_SECONDS,
        poll_interval_seconds=VIEWPORT_SCREENSHOT_POLL_INTERVAL_SECONDS):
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
    with instance.begin_frame():
        fov_readback = verify_replay_viewport_fov(game=game, viewport_desc=viewport_desc)
    with instance.end_frame(single_step=False):
        pass
    if fov_readback["verdict"] != "pass" or fov_readback["dimensions_verdict"] != "pass":
        raise RuntimeError(
            "Refusing HighResShot because live viewport optics do not match the requested calibration: "
            f"{fov_readback}")
    screenshot_state = request_viewport_screenshot(
        instance=instance,
        game=game,
        player_controller=player_controller,
        frame_file=frame_file,
        width=width,
        height=height,
        structured_capture_context=structured_capture_context,
        replay_pose_context={
            "pawn": pawn,
            "viewport_desc": viewport_desc,
            "flashlight": flashlight,
            "spot_light_component": spot_light_component,
            "command": command,
        },
        timeout_seconds=timeout_seconds,
        poll_interval_seconds=poll_interval_seconds)
    if not screenshot_state["saved"]:
        raise RuntimeError(
            "Unable to save live viewport RGB frame. Screenshot attempts: "
            f"{screenshot_state['attempts']}")
    screenshot_state["fov_readback"] = fov_readback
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
        disable_render_history,
        runtime_evidence_callback=None):
    group_data = {}
    camera_components = []
    component_descs = []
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
            component_descs.extend(group["component_descs"])
            for component_desc in group["component_descs"]:
                if component_desc.get("production_raw") and not orbit_collection.try_call_method(
                        component_desc["component"], "ConfigureCLIDRawLinearCapture"):
                    raise RuntimeError("Unable to re-arm CLID raw camera-cut state.")
        update_replay_flashlight_pose(
            flashlight=flashlight,
            spot_light_component=spot_light_component,
            viewport_desc=viewport_desc,
            command=command)
        orbit_collection.capture_scene(
            camera_components=camera_components,
            component_descs=component_descs,
            disable_render_history=disable_render_history)
        if runtime_evidence_callback is not None:
            group_data["_runtime_readback"] = runtime_evidence_callback()
    with instance.end_frame(single_step=True):
        for group in capture_groups:
            group_data[group["name"]] = read_capture_component_data(
                component_descs=group["component_descs"])
            for component_desc in group["component_descs"]:
                if component_desc.get("production_raw"):
                    group_data["_raw_capture_runtime_evidence"] = (
                        orbit_collection.collect_clid_raw_runtime_evidence(
                            component_desc["component"]))
        group_data["_component_capture_identities"] = [
            {
                name: orbit_collection.read_runtime_method(component, (method,))
                for name, method in (
                    ("engine_frame_identity", "GetRuntimeEngineFrameIdentity"),
                    ("capture_serial", "GetRuntimeCaptureSerial"),
                    ("capture_transaction_identity", "GetRuntimeCaptureTransactionIdentity"),
                )
            }
            for component in camera_components
        ]
    return group_data


def cleanup_replay_resources(
        instance,
        game,
        camera_components,
        camera_sensor,
        structured_camera_components,
        structured_camera_sensor,
        flashlight,
        planar_target_actor=None):
    cleanup_errors = []

    def run_cleanup(label, cleanup_fn):
        try:
            cleanup_fn()
        except Exception as exc:
            cleanup_errors.append({
                "operation": label,
                "error": repr(exc),
            })

    # Do not ping from request_begin_next_frame. Beginning the pending frame is the
    # legal state transition and cleanup is attempted whenever resources exist.
    try:
        with instance.begin_frame():
            pass
        with instance.end_frame(single_step=False):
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
                if planar_target_actor is not None:
                    run_cleanup(
                        "planar_target_actor.destroy_actor",
                        lambda: game.unreal_service.destroy_actor(actor=planar_target_actor))
    except Exception as exc:
        cleanup_errors.append({
            "operation": "frame-safe-resource-cleanup",
            "error": repr(exc),
        })
    run_cleanup("instance.close", instance.close)
    return cleanup_errors


def _run_render_locked(args):
    dataset_config = load_dataset_config(dataset_config_file=args.dataset_config)
    if args.input_digest is not None:
        digest_before = hashlib.sha256()
        with open(args.path_file, "rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest_before.update(chunk)
        if digest_before.hexdigest() != args.input_digest:
            raise RuntimeError("Recorded path input digest mismatched before replay.")
    recorded_path = path_recording.read_recorded_path(path_file=args.path_file)
    if args.input_digest is not None:
        digest_after = hashlib.sha256()
        with open(args.path_file, "rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest_after.update(chunk)
        if digest_after.hexdigest() != args.input_digest:
            raise RuntimeError("Recorded path mutated while it was being read.")
    samples = list(recorded_path["samples"])
    if args.max_frames is not None:
        samples = samples[:args.max_frames]
    if not samples:
        raise RuntimeError("Recorded path has no samples to render.")

    camera_model = get_render_camera_model(args=args, recorded_path=recorded_path)
    width = camera_model["width"]
    height = camera_model["height"]
    fov_degrees = camera_model["unreal_fov_degrees"]
    fps = get_render_fps(args=args, recorded_path=recorded_path)
    rgb_capture_source = get_rgb_capture_source(args=args)
    production_raw = args.rgb_format == "bayer_rggb16le"
    raw_main_view_warmup_frames = int(getattr(args, "raw_main_view_warmup_frames", 0))
    if production_raw and (width % 2 or height % 2):
        raise RuntimeError("Production Bayer capture requires even width and height.")
    frame_count = len(samples)
    startup_warmup_frames = get_replay_startup_warmup_frame_count(args=args, fps=fps)
    map_path = get_recorded_map_path(args=args, recorded_path=recorded_path)
    frames_dir = prepare_output_dirs(output_dir=args.output_dir, keep_existing_output=args.keep_existing_output)
    raw_frames_dir = os.path.join(args.output_dir, "frames", "raw_bayer")
    if production_raw:
        os.makedirs(raw_frames_dir, exist_ok=True)
    prepare_dataset_output_dirs(output_dir=args.output_dir, dataset_config=dataset_config)
    video_file = os.path.join(args.output_dir, "rgb.mp4")
    structured_channels = get_structured_output_channels(dataset_config=dataset_config)
    structured_capture_component_descs = get_structured_capture_source_descs(
        channel_names=structured_channels)
    structured_enabled = bool(
        dataset_config.get("structured_channels", {}).get("enabled")
        and structured_capture_component_descs)
    orchestration_setup = make_replay_orchestration_setup(
        frame_count=frame_count,
        startup_warmup_frames=startup_warmup_frames,
        settle_frames=args.settle_frames,
        rgb_capture_source=rgb_capture_source,
        structured_enabled=structured_enabled,
        raw_main_view_warmup_frames=raw_main_view_warmup_frames)
    capture_synchronization = orchestration_setup["capture_synchronization"]
    max_num_frames = orchestration_setup["max_num_frames"]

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
    planar_target_actor = None
    planar_target_metadata = None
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
            "rejected_stale_count": 0,
        },
        "screenshot_commands": [],
    }
    dataset_outputs = {}
    structured_observed_arrays = {}
    raw_frame_evidence = []
    runtime_optics_readback = None
    runtime_pose_readbacks = []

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
                camera_model=camera_model,
                post_process_volumes=post_process_volumes)
            scene_light_state = {
                "isolation_requested": bool(args.disable_scene_lights),
                "discovered_components": 0,
                "verified_isolated_components": 0,
                "components": [],
                "all_discovered_components_verified_isolated": not args.disable_scene_lights,
                "scaled_components": 0,
                "skipped_components": 0,
                "scale": args.scene_light_intensity_scale,
            }
            if args.disable_scene_lights:
                scene_light_state.update(flashlight_live.disable_scene_lights(game=game))
            elif args.scene_light_intensity_scale != 1.0:
                scaled_components, skipped_components = flashlight_live.scale_scene_light_intensities(
                    game=game,
                    intensity_scale=args.scene_light_intensity_scale)
                scene_light_state["scaled_components"] = scaled_components
                scene_light_state["skipped_components"] = skipped_components

            if args.planar_calibration_target:
                planar_target_actor, planar_target_metadata = (
                    orbit_collection.spawn_planar_calibration_target(
                        game=game,
                        camera_location=initial_viewport_desc["camera_location"],
                        camera_rotation=initial_viewport_desc["camera_rotation"],
                        args=args))

            if rgb_capture_source == RGB_CAPTURE_SOURCE_SCENE_CAPTURE:
                if production_raw and raw_main_view_warmup_frames:
                    set_replay_camera_fov(
                        player_controller=player_controller, fov_degrees=fov_degrees,
                        camera_model=camera_model, game=game)
                    set_replay_viewport_pose(
                        pawn=pawn, player_controller=player_controller,
                        viewport_desc=initial_viewport_desc)
                camera_sensor, component_descs, camera_components = orbit_collection.setup_camera_sensor(
                    game=game,
                    width=width,
                    height=height,
                    initial_viewport_desc=initial_viewport_desc,
                    disable_render_history=args.disable_render_history,
                    scene_off_lighting_isolation=False,
                    apply_post_process_volumes=not production_raw,
                    production_raw=production_raw)
            else:
                component_descs = []
                viewport_capture_diagnostics["fov_state"] = set_replay_camera_fov(
                    player_controller=player_controller,
                    fov_degrees=fov_degrees,
                    camera_model=camera_model,
                    game=game)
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
                        apply_post_process_volumes=not production_raw,
                        component_descs_override=structured_capture_component_descs,
                        production_raw=production_raw,
                        stable_name="Debug/RecordedPathStructuredCameraSensor"))

            command = orbit_collection.LightCommand(
                enabled=not args.disable_flashlight,
                intensity=float(args.intensity),
                yaw_offset_degrees=0.0,
                pitch_offset_degrees=0.0)
            light_ray_traced_shadow_state = None
            if production_raw or not args.disable_flashlight:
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
                apply_post_process_volumes=not production_raw)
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
                apply_post_process_volumes=not production_raw)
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
                apply_post_process_volumes=not production_raw)

        for frame_index, sample in enumerate(samples):
            viewport_desc = make_viewport_desc_from_sample(
                sample=sample,
                width=width,
                height=height,
                camera_model=camera_model,
                post_process_volumes=post_process_volumes)
            frame_file = os.path.join(frames_dir, f"frame_{frame_index:04d}.png")
            raw_frame_file = os.path.join(raw_frames_dir, f"frame_{frame_index:04d}.bayer16le")
            raw_pack = None
            raw_runtime_evidence = None
            synchronized_component_frame_ids = None
            structured_component_data = None
            if production_raw and raw_main_view_warmup_frames:
                run_live_viewport_warmup(
                    instance=instance, pawn=pawn, player_controller=player_controller,
                    viewport_desc=viewport_desc, flashlight=flashlight,
                    spot_light_component=spot_light_component, command=command,
                    frame_count=raw_main_view_warmup_frames)
            if rgb_capture_source == RGB_CAPTURE_SOURCE_SCENE_CAPTURE:
                rgb_component_desc = orbit_collection.get_rgb_capture_component_desc(
                    component_descs=component_descs)
                runtime_evidence_callback = None
                if production_raw:
                    def runtime_evidence_callback():
                        runtime_api = game.get_unreal_object(uclass="USpFuncUtils")
                        readback = orbit_collection.collect_runtime_optics_readback(
                            capture_path="scene-capture", camera_model=camera_model,
                            width=width, height=height,
                            spotlight_component=spot_light_component, light_actor=flashlight,
                            requested_camera_transform={
                                "location": viewport_desc["camera_location"],
                                "rotation": viewport_desc["camera_rotation"]},
                            requested_light_transform={
                                "location": viewport_desc["camera_location"],
                                "rotation": orbit_collection.build_light_rotation(
                                    camera_rotation=viewport_desc["camera_rotation"], command=command)},
                            scene_capture_component=rgb_component_desc["component"],
                            scene_camera_actor=camera_sensor,
                            runtime_readback_api=runtime_api,
                            requested_outer_half_angle_degrees=args.outer_cone_angle,
                            requested_inner_half_angle_degrees=args.inner_cone_angle)
                        readback["light"]["intensity"] = orbit_collection.read_runtime_method(
                            runtime_api, ("GetSpotLightIntensity",),
                            SpotLightComponent=spot_light_component)
                        return readback
                capture_groups = [{
                    "name": "rgb",
                    "camera_sensor": camera_sensor,
                    "camera_components": camera_components,
                    "component_descs": component_descs,
                    "apply_post_process_volumes": not production_raw,
                }]
                if structured_enabled:
                    capture_groups.append({
                        "name": "structured",
                        "camera_sensor": structured_camera_sensor,
                        "camera_components": structured_camera_components,
                        "component_descs": structured_component_descs,
                        "apply_post_process_volumes": not production_raw,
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
                    disable_render_history=args.disable_render_history,
                    runtime_evidence_callback=runtime_evidence_callback)
                component_data = component_data_by_group["rgb"]
                structured_component_data = component_data_by_group.get("structured")
                if production_raw:
                    raw_pack = orbit_collection.pack_scene_linear_rgb_to_rggb16le(
                        component_data["rgb"], args.synthetic_bayer_fixed_global_gain)
                    with open(raw_frame_file, "wb") as stream:
                        stream.write(raw_pack["payload"])
                    raw_runtime_evidence = component_data_by_group.get(
                        "_raw_capture_runtime_evidence")
                    if raw_runtime_evidence is None:
                        raise RuntimeError("Raw capture produced no typed runtime evidence.")
                    synchronized_component_identities = component_data_by_group.get(
                        "_component_capture_identities")
                    if not synchronized_component_identities:
                        raise RuntimeError("Raw capture produced no completed-buffer identities.")
                    spear.log(
                        "Raw/aux completed capture identities: ",
                        synchronized_component_identities)
                    for identity in synchronized_component_identities:
                        if any(readback.get("state") != "verified" for readback in identity.values()):
                            raise RuntimeError("Raw capture identity is missing or unverifiable.")
                    engine_frames = {
                        item["engine_frame_identity"]["actual"]
                        for item in synchronized_component_identities}
                    transactions = {
                        item["capture_transaction_identity"]["actual"]
                        for item in synchronized_component_identities}
                    serials = [
                        item["capture_serial"]["actual"]
                        for item in synchronized_component_identities]
                    if (len(engine_frames) != 1 or len(transactions) != 1
                            or any(isinstance(value, bool) or not isinstance(value, int) or value < 0
                                   for value in serials)):
                        raise RuntimeError(
                            "Raw and auxiliary completed buffers do not share one capture "
                            f"transaction: engine_frames={sorted(engine_frames)!r}, "
                            f"transactions={sorted(transactions)!r}, serials={serials!r}.")
                    orbit_collection.validate_clid_raw_runtime_evidence(
                        raw_runtime_evidence, width=width, height=height)
                    if args.raw_preview:
                        preview = (raw_pack["samples"] >> 8).astype(np.uint8)
                        orbit_collection.import_cv2().imwrite(frame_file, preview)
                else:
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
                    structured_capture_context=structured_capture_context,
                    timeout_seconds=args.viewport_screenshot_timeout_seconds,
                    poll_interval_seconds=args.viewport_screenshot_poll_interval_seconds)
                structured_component_data = screenshot_state.get("structured_component_data")
                viewport_capture_diagnostics["screenshot_commands"].append({
                    "frame_index": frame_index,
                    "method": screenshot_state["method"],
                    "command": screenshot_state["command"],
                    "cleanup": screenshot_state["cleanup"],
                    "attempts": screenshot_state["attempts"],
                })
                if screenshot_state.get("fov_readback") is not None:
                    viewport_capture_diagnostics["fov_state"]["readback"] = screenshot_state["fov_readback"]
                    viewport_capture_diagnostics["fov_state"]["applied"] = (
                        screenshot_state["fov_readback"]["verdict"] == "pass"
                        and screenshot_state["fov_readback"]["dimensions_verdict"] == "pass")
                viewport_capture_diagnostics["cleanup"]["promoted_duplicate_count"] += (
                    screenshot_state["cleanup"]["promoted_duplicate_count"])
                viewport_capture_diagnostics["cleanup"]["removed_duplicate_count"] += (
                    screenshot_state["cleanup"]["removed_duplicate_count"])
                viewport_capture_diagnostics["cleanup"]["rejected_stale_count"] += (
                    screenshot_state["cleanup"]["rejected_stale_count"])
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
            scene_capture_component = None
            if rgb_capture_source == RGB_CAPTURE_SOURCE_SCENE_CAPTURE:
                scene_capture_component = orbit_collection.get_rgb_capture_component_desc(
                    component_descs=component_descs)["component"]
            runtime_optics_readback = (
                component_data_by_group["_runtime_readback"] if production_raw else
                orbit_collection.collect_runtime_optics_readback_in_frame(
                instance=instance,
                game=game,
                capture_path=rgb_capture_source,
                camera_model=camera_model,
                width=width,
                height=height,
                spotlight_component=spot_light_component,
                light_actor=flashlight,
                requested_camera_transform={
                    "location": viewport_desc["camera_location"],
                    "rotation": viewport_desc["camera_rotation"],
                },
                requested_light_transform={
                    "location": viewport_desc["camera_location"],
                    "rotation": orbit_collection.build_light_rotation(
                        camera_rotation=viewport_desc["camera_rotation"], command=command),
                },
                viewport_player_controller=(
                    player_controller if rgb_capture_source == RGB_CAPTURE_SOURCE_VIEWPORT else None),
                scene_capture_component=scene_capture_component,
                scene_camera_actor=(
                    camera_sensor if rgb_capture_source == RGB_CAPTURE_SOURCE_SCENE_CAPTURE else None),
                requested_outer_half_angle_degrees=args.outer_cone_angle,
                requested_inner_half_angle_degrees=args.inner_cone_angle))
            runtime_pose_readbacks.append(runtime_optics_readback)
            if production_raw:
                runtime_optics_readback["capture_transaction_identity"] = next(iter(transactions))
                frame_evidence = {
                    "contract_version": "spear.synthetic_bayer_frame.v1",
                    "frame_index": frame_index,
                    "provenance": orbit_collection.SYNTHETIC_BAYER_PROVENANCE,
                    "policy": orbit_collection.make_synthetic_bayer_policy(
                        args.synthetic_bayer_fixed_global_gain, args.raw_preview),
                    "raw_artifact": {
                        "path": f"frames/raw_bayer/frame_{frame_index:04d}.bayer16le",
                        "sha256": raw_pack["sha256"],
                        "size_bytes": raw_pack["payload_size_bytes"],
                        "width": raw_pack["width"], "height": raw_pack["height"],
                        "sample_count": raw_pack["sample_count"],
                        "negative_input_count": raw_pack["negative_input_count"],
                        "saturation_count": raw_pack["saturation_count"],
                    },
                    "capture_runtime_evidence": raw_runtime_evidence,
                    "synchronized_component_capture_identities": synchronized_component_identities,
                    "pose_light_runtime_readback": runtime_optics_readback,
                    "light_command": orbit_collection.light_command_to_metadata(command),
                }
                sidecar_file = os.path.join(
                    raw_frames_dir, f"frame_{frame_index:04d}.bayer16le.json")
                with open(sidecar_file, "w", encoding="utf-8") as stream:
                    json.dump(frame_evidence, stream, indent=2, sort_keys=True)
                    stream.write("\n")
                raw_frame_evidence.append(frame_evidence)
            if frame_index % max(int(round(fps)), 1) == 0:
                spear.log(
                    f"Rendered recorded-path frame {frame_index + 1}/{frame_count}: "
                    f"{raw_frame_file if production_raw else frame_file}")

        wrote_video = (not production_raw or args.raw_preview) and orbit_collection.write_video(
            frames_dir=frames_dir, video_file=video_file, frame_count=frame_count, fps=fps)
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
            capture_synchronization=capture_synchronization,
            observed_pose_evidence=make_observed_pose_evidence(runtime_pose_readbacks),
            raw_frame_evidence=raw_frame_evidence)
        if planar_target_metadata is not None:
            orbit_collection.update_setting_metadata(
                metadata_file=metadata_file,
                updates={"planar_calibration_target": planar_target_metadata})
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
                "runtime_optics_readback": orbit_collection.to_json_metadata_value(
                    runtime_optics_readback),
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
            flashlight=flashlight,
            planar_target_actor=planar_target_actor)
        for cleanup_error in cleanup_errors:
            spear.log("Recorded-path cleanup warning: ", cleanup_error)


def run_render(args):
    """Render while holding the cooperative output lock through cleanup."""
    with OutputLock(output_dir=args.output_dir):
        return _run_render_locked(args=args)


if __name__ == "__main__":
    run_render(args=parse_args())
    spear.log("Done.")
