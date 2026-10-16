#
# Copyright (c) 2025 The SPEAR Development Team. Licensed under the MIT License <http://opensource.org/licenses/MIT>.
# Copyright (c) 2022 Intel. Licensed under the MIT License <http://opensource.org/licenses/MIT>.
#

import argparse
import json
import math
import os
import select
import sys
import time

import spear
import yacs.config

FLASHLIGHT_DIR = os.path.dirname(__file__)
if FLASHLIGHT_DIR not in sys.path:
    sys.path.insert(0, FLASHLIGHT_DIR)

import flashlight_profiles
import camera_calibration
import path_recording
import matched_beacon
import beacon_power_response


INPUT_POLL_PERIOD_SECONDS = 1.0 / 60.0
LEGACY_SP_CORE_INI_CONFIG_VALUE_KEYS = (
    "EDITOR_INI_CONFIG_VALUES",
    "ENGINE_INI_CONFIG_VALUES",
    "GAME_INI_CONFIG_VALUES",
    "GAME_USER_SETTINGS_INI_CONFIG_VALUES",
    "INPUT_INI_CONFIG_VALUES",
)
AUTO_EXPOSURE_DISABLED_ENGINE_INI = """[/Script/Engine.RendererSettings]
r.DefaultFeature.AutoExposure=False
r.EyeAdaptationQuality=0
r.DefaultFeature.LocalExposure.HighlightContrastScale=0
r.DefaultFeature.LocalExposure.ShadowContrastScale=0
"""
LOCAL_EXPOSURE_DISABLED_ENGINE_INI = """[/Script/Engine.RendererSettings]
r.DefaultFeature.LocalExposure.HighlightContrastScale=0
r.DefaultFeature.LocalExposure.ShadowContrastScale=0
"""
REALISTIC_LIVE_RENDERER_ENGINE_INI = """[/Script/Engine.RendererSettings]
r.DynamicGlobalIlluminationMethod=1
r.ReflectionMethod=1
r.Lumen.DiffuseIndirect.Allow=1
r.Lumen.Reflections.Allow=1
"""
HARDWARE_RAY_TRACING_CVARS = (
    ("r.RayTracing.Enable", 1),
    ("r.Lumen.HardwareRayTracing", 1),
    ("r.Lumen.Reflections.HardwareRayTracing", 1),
    ("r.Lumen.ScreenProbeGather.HardwareRayTracing", 1),
    ("r.Lumen.ScreenProbeGather.ShortRangeAO.HardwareRayTracing", 1),
)
DEFAULT_INNER_CONE_ANGLE = 2.0
DEFAULT_OUTER_CONE_ANGLE = 60.0
DEFAULT_SOURCE_RADIUS = 12.0
DEFAULT_SOFT_SOURCE_RADIUS = 80.0
DEFAULT_REALISTIC_LIVE_WARMUP_SECONDS = 3.0
DEFAULT_INTENSITY_TRIGGER_DEADZONE = 0.05
DEFAULT_INTENSITY_MAX_SCALE = 10.0
DEFAULT_INTENSITY_MAX_RATE_SECONDS = 5.0
DEFAULT_INTENSITY_MIN_RATE = 1000.0

MAPS = {
    "apartment_0000": "/Game/SPEAR/Scenes/apartment_0000/Maps/apartment_0000",
    "advanced_lighting": "/Game/StarterContent/Maps/Advanced_Lighting",
    "cafeteria_500sqft_v2": "/Game/SPEAR/Scenes/cafeteria_500sqft_v2/Maps/cafeteria_500sqft_v2",
    "minimal_default": "/Game/StarterContent/Maps/Minimal_Default",
    "starter_map": "/Game/StarterContent/Maps/StarterMap",
    "third_person": "/Game/ThirdPerson/Maps/ThirdPersonMap",
    "vehicle": "/Game/VehicleTemplate/Maps/VehicleExampleMap",
    "vehicle_offroad": "/Game/VehicleTemplate/Maps/VehicleOffroadExampleMap",
}

parser = argparse.ArgumentParser()
launch_backend_group = parser.add_mutually_exclusive_group()
launch_backend_group.add_argument(
    "--editor", dest="launch_backend", action="store_const", const="editor", default="game")
launch_backend_group.add_argument(
    "--game", dest="launch_backend", action="store_const", const="game")
parser.add_argument("--editor-executable", default=None)
parser.add_argument("--editor-uproject", default=None)
parser.add_argument("--editor-launch-mode", choices=["editor", "game"], default=None)
parser.add_argument("--map", choices=sorted(MAPS.keys()), default=None)
parser.add_argument("--map-path", default=None)
parser.add_argument("--resx", type=int, default=None)
parser.add_argument("--resy", type=int, default=None)
parser.add_argument("--camera-hfov", type=float, default=None)
parser.add_argument("--camera-vfov", type=float, default=None)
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
parser.add_argument("--movement-speed", type=float, default=1200.0)
parser.add_argument("--disable-scene-lights", action="store_true")
parser.add_argument("--scene-light-intensity-scale", type=float, default=1.0)
parser.add_argument("--live-lighting-mode", choices=["default", "realistic"], default="default")
parser.add_argument("--disable-hardware-ray-tracing", action="store_true")
flashlight_spawn_group = parser.add_mutually_exclusive_group()
flashlight_spawn_group.add_argument("--enable-flashlight", dest="disable_flashlight", action="store_false", default=False)
flashlight_spawn_group.add_argument("--disable-flashlight", dest="disable_flashlight", action="store_true")
parser.add_argument("--startup-warmup-seconds", type=float, default=None)
auto_exposure_group = parser.add_mutually_exclusive_group()
auto_exposure_group.add_argument("--disable-auto-exposure", dest="disable_auto_exposure", action="store_true", default=True)
auto_exposure_group.add_argument("--enable-auto-exposure", dest="disable_auto_exposure", action="store_false")
parser.add_argument("--capture-poses", action="store_true")
parser.add_argument("--capture-key", default="Gamepad_FaceButton_Top")
parser.add_argument("--toggle-key", default="Gamepad_FaceButton_Right")
parser.add_argument("--aim-yaw-min-degrees", type=float, default=-30.0)
parser.add_argument("--aim-yaw-max-degrees", type=float, default=30.0)
parser.add_argument("--aim-pitch-min-degrees", type=float, default=-30.0)
parser.add_argument("--aim-pitch-max-degrees", type=float, default=30.0)
parser.add_argument("--aim-rate-degrees-per-second", type=float, default=90.0)
parser.add_argument("--aim-left-key", default="Gamepad_DPad_Left")
parser.add_argument("--aim-right-key", default="Gamepad_DPad_Right")
parser.add_argument("--aim-up-key", default="Gamepad_DPad_Up")
parser.add_argument("--aim-down-key", default="Gamepad_DPad_Down")
parser.add_argument("--intensity-down-key", default="Gamepad_LeftTriggerAxis")
parser.add_argument("--intensity-up-key", default="Gamepad_RightTriggerAxis")
parser.add_argument("--intensity-adjust-rate", type=float, default=None)
parser.add_argument("--intensity-min", type=float, default=0.0)
parser.add_argument("--intensity-max", type=float, default=None)
parser.add_argument("--intensity-trigger-deadzone", type=float, default=DEFAULT_INTENSITY_TRIGGER_DEADZONE)
parser.add_argument("--intensity-log-period-seconds", type=float, default=0.25)
parser.add_argument("--pose-output-file", default=os.path.realpath(os.path.join(os.path.dirname(__file__), "camera_poses.jsonl")))
parser.add_argument("--record-path", action="store_true")
parser.add_argument('--static-sweep-dir', help='Controller capture key runs a complete static stereo sweep here')
parser.add_argument('--static-rig-dir', default='/home/yashturkar/Downloads/camera-rig_20260816_145419')
parser.add_argument('--matched-beacon', action='store_true', help='Apply fitted IES to live flashlight and stereo captures (runtime verified)')
parser.add_argument('--beacon-power-curve', help='Power JSON for live flashlight and stereo captures; default remains linear')
parser.add_argument('--matched-beacon-asset', help='Explicit supported IES asset for --matched-beacon')
parser.add_argument('--static-validation-mode', choices=('capture', 'strict'), default='capture',
                    help='Bounded capture (default) saves RAW without certifying lighting; strict runs expensive convergence/reverse checks')
parser.add_argument('--static-samples', type=int, choices=range(1, 513), default=1,
                    metavar='1..512', help='Experimental static-only native sample mean; retains all inputs, not hardware exposure integration')
parser.add_argument('--static-offline-quality', action='store_true',
                    help='Experimental denser Lumen/temporal AO during static sweeps only; restores live settings afterward')
parser.add_argument('--sewer-decal-fallback', action='store_true',
                    help='Use runtime non-Nanite fallback for the two sewer crack meshes; no asset saves')
parser.add_argument("--path-output-file", default=os.path.realpath(os.path.join(os.path.dirname(__file__), "teleop_camera_path.json")))
parser.add_argument("--path-sample-period-seconds", type=float, default=1.0 / 30.0)
parser.add_argument("--idle-period-seconds", type=float, default=0.5)


def parse_args(argv=None):
    raw_argv = sys.argv[1:] if argv is None else list(argv)
    args = parser.parse_args(argv)
    if args.matched_beacon:
        explicit = {flag.split('=', 1)[0] for flag in raw_argv}
        if '--flashlight-profile' not in explicit:
            args.flashlight_profile = 'beacon_physical_60'
        if '--live-lighting-mode' not in explicit:
            args.live_lighting_mode = 'realistic'
        if '--intensity' not in explicit:
            args.intensity = 3400.0
        if '--intensity-max' not in explicit:
            args.intensity_max = 3400.0
        if '--intensity-adjust-rate' not in explicit:
            args.intensity_adjust_rate = 680.0
    if args.sewer_decal_fallback and get_resolved_map_path(args) != '/Game/ASewerage/Maps/Sewerage':
        parser.error('The sewer decal fallback requires the Sewerage map')
    if args.static_sweep_dir:
        if args.record_path:
            parser.error('Static sweeps and continuous path recording are separate workflows')
        resolved = os.path.realpath(args.static_sweep_dir)
        if resolved == '/mnt/share/nas' or resolved.startswith('/mnt/share/nas/'):
            parser.error('NAS is read-only; static sweeps require local output')
        if args.launch_backend != 'editor':
            parser.error('Static sweeps require the patched source editor')
        args.capture_poses = True
    for enabled, filename in ((args.record_path, args.path_output_file),
                              (args.capture_poses, args.pose_output_file)):
        if enabled:
            resolved = os.path.realpath(filename)
            if resolved == '/mnt/share/nas' or resolved.startswith('/mnt/share/nas/'):
                parser.error('NAS is read-only; record paths and poses to local storage')
    try:
        flashlight_profiles.apply_profile_to_args(args=args, argv=raw_argv)
    except ValueError as exc:
        parser.error(str(exc))
    if args.matched_beacon:
        # Profile defaults must not override the matched command range above.
        if '--intensity' not in explicit:
            args.intensity = 3400.0
        if args.flashlight_profile != 'beacon_physical_60':
            parser.error('--matched-beacon requires --flashlight-profile beacon_physical_60')
        if args.intensity > 3400 or args.intensity_max > 3400:
            parser.error('Matched beacon intensity commands must be within 0..3400 (0..100%)')
        args.inner_cone_angle, args.outer_cone_angle = matched_beacon.INNER, matched_beacon.OUTER
        if args.intensity_units != 'Candelas' or not args.use_inverse_squared_falloff:
            parser.error('Matched beacon requires candela units and inverse-square falloff')
    try:
        args.live_power_response = (beacon_power_response.load(args.beacon_power_curve)
                                    if args.beacon_power_curve else None)
        if args.matched_beacon:
            matched_beacon.asset_file(args.matched_beacon_asset or matched_beacon.ASSET)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    if args.static_sweep_dir and args.flashlight_profile != 'beacon_physical_60':
        parser.error('Static sweeps require the physical beacon profile')

    editor_options = {
        "--editor-executable": args.editor_executable,
        "--editor-uproject": args.editor_uproject,
        "--editor-launch-mode": args.editor_launch_mode,
    }
    if args.launch_backend != "editor" and any(value is not None for value in editor_options.values()):
        parser.error(
            f"{', '.join(flag for flag, value in editor_options.items() if value is not None)} "
            "requires --editor")

    if args.aim_yaw_min_degrees > args.aim_yaw_max_degrees:
        parser.error("--aim-yaw-min-degrees must be less than or equal to --aim-yaw-max-degrees")
    if args.aim_pitch_min_degrees > args.aim_pitch_max_degrees:
        parser.error("--aim-pitch-min-degrees must be less than or equal to --aim-pitch-max-degrees")
    if args.aim_rate_degrees_per_second < 0.0:
        parser.error("--aim-rate-degrees-per-second must be non-negative")
    for field_name, flag_name in (
            ("resx", "--resx"),
            ("resy", "--resy")):
        value = getattr(args, field_name)
        if value is not None and value <= 0:
            parser.error(f"{flag_name} must be a positive integer")
    for field_name, flag_name in (
            ("camera_hfov", "--camera-hfov"),
            ("camera_vfov", "--camera-vfov")):
        value = getattr(args, field_name)
        if value is not None and (not math.isfinite(value) or not 0.0 < value < 180.0):
            parser.error(f"{flag_name} must be finite and in (0, 180)")
    if args.camera_hfov is not None and args.camera_vfov is not None and args.resx is not None and args.resy is not None:
        try:
            camera_calibration.resolve_camera_model(
                width=args.resx,
                height=args.resy,
                camera_hfov=args.camera_hfov,
                camera_vfov=args.camera_vfov,
                width_constrained=True,
                height_constrained=True)
        except ValueError as exc:
            parser.error(str(exc))
    if not math.isfinite(args.intensity) or args.intensity < 0.0:
        parser.error("--intensity must be a finite non-negative value")
    if args.intensity_adjust_rate is None:
        args.intensity_adjust_rate = max(args.intensity, DEFAULT_INTENSITY_MIN_RATE)
    if not math.isfinite(args.intensity_adjust_rate) or args.intensity_adjust_rate < 0.0:
        parser.error("--intensity-adjust-rate must be a finite non-negative value")
    if not math.isfinite(args.intensity_min) or args.intensity_min < 0.0:
        parser.error("--intensity-min must be a finite non-negative value")
    if args.intensity_max is None:
        args.intensity_max = max(
            args.intensity * DEFAULT_INTENSITY_MAX_SCALE,
            args.intensity + args.intensity_adjust_rate * DEFAULT_INTENSITY_MAX_RATE_SECONDS,
            args.intensity_min)
    if not math.isfinite(args.intensity_max) or args.intensity_max < 0.0:
        parser.error("--intensity-max must be a finite non-negative value")
    if args.intensity_min > args.intensity_max:
        parser.error("--intensity-min must be less than or equal to --intensity-max")
    if args.intensity < args.intensity_min or args.intensity > args.intensity_max:
        parser.error("--intensity must be between --intensity-min and --intensity-max")
    if not math.isfinite(args.intensity_trigger_deadzone) or not 0.0 <= args.intensity_trigger_deadzone < 1.0:
        parser.error("--intensity-trigger-deadzone must be finite and in [0, 1)")
    if not math.isfinite(args.intensity_log_period_seconds) or args.intensity_log_period_seconds < 0.0:
        parser.error("--intensity-log-period-seconds must be a finite non-negative value")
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
    if args.startup_warmup_seconds is None:
        args.startup_warmup_seconds = DEFAULT_REALISTIC_LIVE_WARMUP_SECONDS if args.live_lighting_mode == "realistic" else 0.0
    if not math.isfinite(args.startup_warmup_seconds) or args.startup_warmup_seconds < 0.0:
        parser.error("--startup-warmup-seconds must be a finite non-negative value")
    if not math.isfinite(args.path_sample_period_seconds) or args.path_sample_period_seconds <= 0.0:
        parser.error("--path-sample-period-seconds must be a finite positive value")

    return args


def get_viewport_pose(game):
    return game.rendering_service.get_current_viewport_desc(only_get_pose=True)


def get_camera_fov_state(game, player_controller, target_hfov=None, target_vfov=None):
    viewport_desc = game.rendering_service.get_current_viewport_desc(only_get_pose=False)
    viewport_aspect_ratio = viewport_desc["viewport_size_x"] / viewport_desc["viewport_size_y"]
    camera_aspect_ratio = viewport_desc["aspect_ratio"]
    state = {
        "requested_hfov": target_hfov,
        "requested_vfov": target_vfov,
        "viewport_size_x": viewport_desc["viewport_size_x"],
        "viewport_size_y": viewport_desc["viewport_size_y"],
        "viewport_aspect_ratio": viewport_aspect_ratio,
        "camera_aspect_ratio": camera_aspect_ratio,
        "fov_degrees": viewport_desc["fov_degrees"],
        "hfov": viewport_desc["fov_x_degrees"],
        "vfov": viewport_desc["fov_y_degrees"],
        "applied": False,
    }
    if target_hfov is None and target_vfov is None:
        return state

    if target_hfov is None:
        target_hfov = math.degrees(2.0 * math.atan(math.tan(math.radians(target_vfov * 0.5)) * viewport_aspect_ratio))
    if target_vfov is None:
        target_vfov = math.degrees(2.0 * math.atan(math.tan(math.radians(target_hfov * 0.5)) / viewport_aspect_ratio))

    internal_fov_degrees = math.degrees(
        2.0 * math.atan(
            math.tan(math.radians(target_hfov * 0.5))
            * camera_aspect_ratio
            / viewport_aspect_ratio))
    set_fov_applied = False
    if not isinstance(player_controller, spear.UnrealObject):
        for property_name in (
                "PlayerCameraManager.ViewTarget.POV.fOV",
                "PlayerCameraManager.ViewTarget.POV.firstPersonFOV"):
            try:
                player_controller.set_property_value(property_name, internal_fov_degrees)
                set_fov_applied = True
            except Exception:
                pass
    if not set_fov_applied:
        player_camera_manager = materialize_player_camera_manager(player_controller)
        set_fov_applied = try_call_method(
            player_camera_manager,
            "SetFOV",
            NewFOV=internal_fov_degrees)
    if not set_fov_applied:
        set_fov_applied = (
            try_call_method(
                player_controller,
                "ConsoleCommand",
                Command=f"fov {internal_fov_degrees}",
                bWriteToLog=True)
            or try_call_method(
                player_controller,
                "ConsoleCommand",
                Cmd=f"fov {internal_fov_degrees}",
                bWriteToLog=True))
    effective_hfov = math.degrees(
        2.0 * math.atan(
            math.tan(math.radians(internal_fov_degrees * 0.5))
            * viewport_aspect_ratio
            / camera_aspect_ratio))
    effective_vfov = math.degrees(
        2.0 * math.atan(math.tan(math.radians(effective_hfov * 0.5)) / viewport_aspect_ratio))
    requested_state = {
        "requested_hfov": target_hfov,
        "requested_vfov": target_vfov,
        "internal_fov_degrees": internal_fov_degrees,
        "applied": set_fov_applied,
    }
    if set_fov_applied:
        requested_state.update({
            "fov_degrees": internal_fov_degrees,
            "hfov": effective_hfov,
            "vfov": effective_vfov,
        })
    state.update(requested_state)
    return state


def set_light_pose(light, viewport_desc):
    return light.K2_SetActorLocationAndRotation(
        NewLocation=viewport_desc["camera_location"],
        NewRotation=viewport_desc["camera_rotation"],
        bSweep=False,
        bTeleport=True)


def get_aimed_light_rotation(camera_rotation, yaw_offset_degrees, pitch_offset_degrees):
    light_rotation = to_plain_dict(camera_rotation)
    rotator_key_by_lower_name = {key.lower(): key for key in light_rotation.keys()}
    yaw_key = rotator_key_by_lower_name["yaw"]
    pitch_key = rotator_key_by_lower_name["pitch"]
    light_rotation[yaw_key] += yaw_offset_degrees
    light_rotation[pitch_key] += pitch_offset_degrees
    return light_rotation


def set_light_aim(light, viewport_desc, yaw_offset_degrees, pitch_offset_degrees):
    return light.K2_SetActorRotation(
        NewRotation=get_aimed_light_rotation(
            camera_rotation=viewport_desc["camera_rotation"],
            yaw_offset_degrees=yaw_offset_degrees,
            pitch_offset_degrees=pitch_offset_degrees))


def to_plain_dict(value):
    return json.loads(json.dumps(value))


def save_viewport_pose(name, viewport_desc, output_file):
    pose_desc = {
        "name": name,
        "time": time.time(),
        "camera_location": to_plain_dict(viewport_desc["camera_location"]),
        "camera_rotation": to_plain_dict(viewport_desc["camera_rotation"]),
    }

    os.makedirs(os.path.dirname(output_file), exist_ok=True)
    with open(output_file, "a", encoding="utf-8") as f:
        f.write(json.dumps(pose_desc, sort_keys=True) + "\n")

    return pose_desc


def get_input_key_arg(key_name):
    return {"KeyName": key_name}


def is_input_key_down(player_controller, key_name):
    return player_controller.IsInputKeyDown(Key=get_input_key_arg(key_name=key_name))


def get_input_axis_value(player_controller, key_name):
    get_input_analog_key_state = getattr(player_controller, "GetInputAnalogKeyState", None)
    if get_input_analog_key_state is None:
        return 0.0

    key_arg = get_input_key_arg(key_name=key_name)
    for call_args, call_kwargs in (
            ((), {"Key": key_arg}),
            ((key_arg,), {})):
        try:
            value = get_input_analog_key_state(*call_args, **call_kwargs)
        except TypeError:
            continue
        except Exception:
            return 0.0
        if hasattr(value, "get"):
            value = value.get()
        try:
            value = float(value)
        except (TypeError, ValueError):
            return 0.0
        if not math.isfinite(value):
            return 0.0
        return value
    return 0.0


def clamp(value, min_value, max_value):
    return min(max(value, min_value), max_value)


def normalize_trigger_axis(value, deadzone):
    value = clamp(value=value, min_value=0.0, max_value=1.0)
    if value <= deadzone:
        return 0.0
    return (value - deadzone) / (1.0 - deadzone)


def compute_live_flashlight_intensity(
        current_intensity,
        decrease_axis,
        increase_axis,
        delta_seconds,
        intensity_adjust_rate,
        intensity_min,
        intensity_max,
        trigger_deadzone):
    decrease = normalize_trigger_axis(value=decrease_axis, deadzone=trigger_deadzone)
    increase = normalize_trigger_axis(value=increase_axis, deadzone=trigger_deadzone)
    delta = (increase - decrease) * intensity_adjust_rate * max(delta_seconds, 0.0)
    intensity = clamp(
        value=current_intensity + delta,
        min_value=intensity_min,
        max_value=intensity_max)
    return {
        "previous_intensity": current_intensity,
        "intensity": intensity,
        "decrease": decrease,
        "increase": increase,
        "delta": intensity - current_intensity,
        "changed": not math.isclose(intensity, current_intensity, rel_tol=0.0, abs_tol=1.0e-9),
        "at_min": intensity <= intensity_min,
        "at_max": intensity >= intensity_max,
    }


def update_live_flashlight_intensity_from_triggers(
        player_controller,
        spot_light_component,
        current_intensity,
        delta_seconds,
        args):
    decrease_axis = get_input_axis_value(
        player_controller=player_controller,
        key_name=args.intensity_down_key)
    increase_axis = get_input_axis_value(
        player_controller=player_controller,
        key_name=args.intensity_up_key)
    state = compute_live_flashlight_intensity(
        current_intensity=current_intensity,
        decrease_axis=decrease_axis,
        increase_axis=increase_axis,
        delta_seconds=delta_seconds,
        intensity_adjust_rate=args.intensity_adjust_rate,
        intensity_min=args.intensity_min,
        intensity_max=args.intensity_max,
        trigger_deadzone=args.intensity_trigger_deadzone)
    state["decrease_axis"] = decrease_axis
    state["increase_axis"] = increase_axis
    if state["changed"]:
        spot_light_component.SetIntensity(NewIntensity=live_beacon_intensity(args, state['intensity']))
    return state


def live_beacon_intensity(args, command):
    """Keep controller state in linear-equivalent cd, map output only once."""
    if getattr(args, 'matched_beacon', False):
        return beacon_power_response.intensity(command / 34.0,
                                                getattr(args, 'live_power_response', None))
    return command


def apply_live_matched_beacon(game, spot, args):
    if not args.matched_beacon:
        return None
    profile = matched_beacon.apply(game, spot, args.matched_beacon_asset or matched_beacon.ASSET)
    spot.SetIntensity(NewIntensity=live_beacon_intensity(args, args.intensity))
    record = matched_beacon.readback(spot, *profile)
    record['actual_inner_half_angle_degrees'] = spot.get_property_value('InnerConeAngle', as_value=True)
    record['actual_outer_half_angle_degrees'] = spot.get_property_value('OuterConeAngle', as_value=True)
    matched_beacon.require_cones(dict(record, matched_beacon=record.copy()))
    record['command_percent'] = args.intensity / 34.0
    record['output_candela'] = live_beacon_intensity(args, args.intensity)
    record['power_response'] = args.live_power_response
    return record


def was_input_key_pressed_since_last_poll(player_controller, key_name, previous_key_down_by_name):
    is_key_down = is_input_key_down(player_controller=player_controller, key_name=key_name)
    was_key_down = previous_key_down_by_name.get(key_name, False)
    previous_key_down_by_name[key_name] = is_key_down
    return is_key_down and not was_key_down


def get_player_controller(game):
    gameplay_statics = game.get_unreal_object(uclass="UGameplayStatics")
    return gameplay_statics.GetPlayerController(PlayerIndex=0)


def set_camera_movement_speed(game, movement_speed):
    player_controller = get_player_controller(game=game)
    pawn = player_controller.K2_GetPawn()
    movement_component = game.unreal_service.get_component_by_class(actor=pawn, uclass="USpectatorPawnMovement")
    movement_component.MaxSpeed = movement_speed
    movement_component.Acceleration = movement_speed
    movement_component.Deceleration = movement_speed
    return pawn


def attach_light_to_pawn(light, pawn):
    attached = light.K2_AttachToActor(
        ParentActor=pawn,
        SocketName="",
        LocationRule="KeepWorld",
        RotationRule="KeepWorld",
        ScaleRule="KeepWorld",
        bWeldSimulatedBodies=False)
    assert attached


def materialize_player_camera_manager(player_controller):
    """Get the nested manager through SPEAR's typed property API, never proxy getattr."""
    if player_controller is None:
        return None
    try:
        get_property_value = object.__getattribute__(player_controller, "get_property_value")
    except (AttributeError, TypeError):
        return None
    try:
        return get_property_value(
            property_name="PlayerCameraManager",
            as_unreal_object="APlayerCameraManager")
    except Exception:
        return None


def _get_spear_unreal_function_names(obj):
    """Return reflected function names for a SPEAR UnrealObject without invoking __getattr__."""
    if not isinstance(obj, spear.UnrealObject):
        return None
    try:
        derived_state = object.__getattribute__(obj, "derived_state")
    except (AttributeError, TypeError):
        return set()
    if not isinstance(derived_state, dict):
        return set()
    unqualified = derived_state.get("unqualified_function_descs")
    qualified = derived_state.get("qualified_function_descs")
    if not isinstance(unqualified, dict) or not isinstance(qualified, dict):
        return set()
    return set(unqualified) | set(qualified)


def try_call_method(obj, method_name, **kwargs):
    if obj is None:
        return False

    # UnrealObject.__getattr__ constructs a property proxy for unknown names. In a
    # packaged build that construction can ask Unreal to resolve a nonexistent
    # property and abort the process, so consult the already-loaded function table
    # and use the explicit call API instead of probing attributes.
    unreal_function_names = _get_spear_unreal_function_names(obj)
    if unreal_function_names is not None:
        if method_name not in unreal_function_names:
            return False
        if not flashlight_profiles.has_proven_ue55_reflected_signature(method_name, kwargs):
            return False
        try:
            call = object.__getattribute__(obj, "call")
            call(function_name=method_name, args=kwargs)
            return True
        except Exception:
            return False

    def try_reflected_call():
        call = getattr(obj, "call", None)
        if call is None:
            return False
        for call_kwargs in (
                {"function_name": method_name, "args": kwargs},
                {"args": kwargs}):
            try:
                if "function_name" in call_kwargs:
                    call(**call_kwargs)
                else:
                    call(method_name, **call_kwargs)
                return True
            except Exception:
                pass
        return False

    method = getattr(obj, method_name, None)
    if method is None:
        return try_reflected_call()
    if not callable(method):
        return try_reflected_call()
    try:
        method(**kwargs)
    except TypeError:
        try:
            method(*kwargs.values())
        except Exception:
            return try_reflected_call()
    except Exception:
        return try_reflected_call()
    return True


def try_set_float_property(obj, property_names, value):
    if isinstance(obj, spear.UnrealObject):
        return False

    for property_name in property_names:
        set_editor_property = getattr(obj, "set_editor_property", None)
        if set_editor_property is not None:
            try:
                set_editor_property(property_name, value)
                get_editor_property = getattr(obj, "get_editor_property", None)
                if get_editor_property is None or get_editor_property(property_name) == value:
                    return True
            except Exception:
                pass

        if hasattr(obj, property_name):
            try:
                setattr(obj, property_name, value)
                if getattr(obj, property_name) == value:
                    return True
            except Exception:
                pass

    return False


def try_call_source_radius_method(spot_light_component, method_name, value):
    return try_call_method(spot_light_component, method_name, bNewValue=value)


def apply_spot_light_shape_controls(spot_light_component, args):
    state = {
        "source_radius_set": False,
        "soft_source_radius_set": False,
    }
    state["source_radius_set"] = (
        try_call_source_radius_method(spot_light_component, "SetSourceRadius", args.source_radius)
        or try_set_float_property(
            obj=spot_light_component,
            property_names=("SourceRadius", "source_radius"),
            value=args.source_radius))
    state["soft_source_radius_set"] = (
        try_call_source_radius_method(spot_light_component, "SetSoftSourceRadius", args.soft_source_radius)
        or try_set_float_property(
            obj=spot_light_component,
            property_names=("SoftSourceRadius", "soft_source_radius"),
            value=args.soft_source_radius))
    return state


def disable_scene_lights(game):
    evidence = {
        "discovered_components": 0,
        "verified_isolated_components": 0,
        "components": [],
    }
    actors = game.unreal_service.find_actors()

    for actor in actors:
        light_components = game.unreal_service.get_components_by_class(
            actor=actor,
            uclass="ULightComponentBase",
            include_from_child_actors=True)

        for light_component in light_components:
            evidence["discovered_components"] += 1
            requested = try_call_method(
                light_component, "SetVisibility",
                bNewVisibility=False, bPropagateToChildren=True)
            readback = {"state": "unverified", "method": None, "actual": None}
            for method_name in ("IsVisible", "GetVisibleFlag"):
                try:
                    method = getattr(light_component, method_name)
                    actual = method()
                except Exception:
                    try:
                        actual = light_component.call(
                            function_name=method_name, args={}, as_value=True)
                    except Exception:
                        continue
                readback = {
                    "state": "verified", "method": method_name,
                    "actual": bool(actual.get() if hasattr(actual, "get") else actual)}
                break
            if readback["state"] != "verified":
                for property_name in ("bVisible", "Visible", "visible"):
                    try:
                        actual = getattr(light_component, property_name)
                        actual = actual.get() if hasattr(actual, "get") else actual
                    except Exception:
                        continue
                    readback = {
                        "state": "verified", "property": property_name,
                        "actual": bool(actual)}
                    break
            isolated = bool(
                requested and readback.get("state") == "verified"
                and readback.get("actual") is False)
            evidence["components"].append({
                "index": evidence["discovered_components"] - 1,
                "visibility_disable_dispatched": bool(requested),
                "visibility_readback": readback,
                "verified_isolated": isolated,
            })
            if isolated:
                evidence["verified_isolated_components"] += 1

    evidence["all_discovered_components_verified_isolated"] = (
        evidence["verified_isolated_components"] == evidence["discovered_components"])
    return evidence


def try_scale_light_component_intensity(light_component, intensity_scale):
    try:
        intensity = light_component.Intensity
        if hasattr(intensity, "get"):
            intensity = intensity.get()
        intensity = float(intensity)
    except Exception:
        return False

    if not math.isfinite(intensity):
        return False

    try:
        light_component.SetIntensity(NewIntensity=intensity * intensity_scale)
    except Exception:
        return False

    return True


def scale_scene_light_intensities(game, intensity_scale):
    scaled_components = 0
    skipped_components = 0
    actors = game.unreal_service.find_actors()

    for actor in actors:
        light_components = game.unreal_service.get_components_by_class(
            actor=actor,
            uclass="ULightComponentBase",
            include_from_child_actors=True)

        for light_component in light_components:
            if try_scale_light_component_intensity(
                    light_component=light_component,
                    intensity_scale=intensity_scale):
                scaled_components += 1
            else:
                skipped_components += 1

    return scaled_components, skipped_components


def ensure_legacy_sp_core_ini_config_values(config):
    was_new_allowed = config.SP_CORE.is_new_allowed()
    config.SP_CORE.set_new_allowed(True)
    for key in LEGACY_SP_CORE_INI_CONFIG_VALUE_KEYS:
        if key not in config.SP_CORE:
            config.SP_CORE[key] = yacs.config.CfgNode(new_allowed=True)
    config.SP_CORE.set_new_allowed(was_new_allowed)


def append_engine_ini_config(config, engine_ini_config):
    config.SP_CORE.OVERRIDE_CONFIG_ENGINE_INI = True
    existing_engine_ini_config = config.SP_CORE.CONFIG_ENGINE_INI_STRING or ""
    if existing_engine_ini_config and not existing_engine_ini_config.endswith("\n"):
        existing_engine_ini_config += "\n"
    config.SP_CORE.CONFIG_ENGINE_INI_STRING = existing_engine_ini_config + engine_ini_config


def is_realistic_live_mode(args):
    return args.live_lighting_mode == "realistic"


def should_request_hardware_ray_tracing(args):
    return bool(is_realistic_live_mode(args=args) and not args.disable_hardware_ray_tracing)


def should_suppress_local_exposure(args):
    return bool(args.disable_auto_exposure or is_realistic_live_mode(args=args))


def apply_auto_exposure_config(config, args):
    if args.disable_auto_exposure:
        append_engine_ini_config(
            config=config,
            engine_ini_config=AUTO_EXPOSURE_DISABLED_ENGINE_INI)
    elif should_suppress_local_exposure(args=args):
        append_engine_ini_config(
            config=config,
            engine_ini_config=LOCAL_EXPOSURE_DISABLED_ENGINE_INI)


def apply_realistic_live_renderer_config(config, args):
    if is_realistic_live_mode(args=args):
        append_engine_ini_config(
            config=config,
            engine_ini_config=REALISTIC_LIVE_RENDERER_ENGINE_INI)
    if should_request_hardware_ray_tracing(args=args):
        append_engine_ini_config(
            config=config,
            engine_ini_config=get_hardware_ray_tracing_engine_ini())


def get_hardware_ray_tracing_engine_ini():
    lines = ["[/Script/Engine.RendererSettings]"]
    lines.extend(
        f"{cvar_name}={value}"
        for cvar_name, value in HARDWARE_RAY_TRACING_CVARS)
    return "\n".join(lines) + "\n"


def get_hardware_ray_tracing_requested_state(args):
    requested = should_request_hardware_ray_tracing(args=args)
    return {
        "requested": requested,
        "disabled_by_cli": bool(args.disable_hardware_ray_tracing),
        "requires_realistic_live_mode": True,
        "cvars": [
            {
                "name": cvar_name,
                "value": value,
                "requested": requested,
            }
            for cvar_name, value in HARDWARE_RAY_TRACING_CVARS
        ],
    }


def build_config(args, user_config_files=None):
    if user_config_files is None:
        user_config_files = [os.path.realpath(os.path.join(os.path.dirname(__file__), "user_config.yaml"))]
    config = spear.get_config(user_config_files=user_config_files)
    config.defrost()
    if args.launch_backend == "editor":
        if args.editor_executable is None:
            raise ValueError("--editor requires --editor-executable")
        if args.editor_uproject is None:
            raise ValueError("--editor requires --editor-uproject")
        if args.editor_launch_mode is None:
            raise ValueError("--editor requires --editor-launch-mode")
        editor_executable = os.path.realpath(args.editor_executable)
        editor_uproject = os.path.realpath(args.editor_uproject)
        if not os.path.isfile(editor_executable):
            raise ValueError(
                f"Editor executable does not exist or is not a file: {editor_executable}")
        if not os.access(editor_executable, os.X_OK):
            raise ValueError(f"Editor executable is not executable: {editor_executable}")
        if not os.path.isfile(editor_uproject):
            raise ValueError(
                f"Editor uproject does not exist or is not a file: {editor_uproject}")
        if not editor_uproject.endswith(".uproject"):
            raise ValueError(f"Editor uproject must end with .uproject: {editor_uproject}")
        config.SPEAR.LAUNCH_MODE = "editor"
        config.SPEAR.INSTANCE.EDITOR_EXECUTABLE = editor_executable
        config.SPEAR.INSTANCE.EDITOR_UPROJECT = editor_uproject
        config.SPEAR.INSTANCE.EDITOR_LAUNCH_MODE = args.editor_launch_mode
        # Source-editor sessions can synchronously build streamed textures even
        # after capture finishes. The packaged-game 2s RPC default is too short.
        # Keep a finite wait and preserve longer user-configured timeouts; never
        # retry a timed-out game-thread call (it may already have executed).
        config.SPEAR.INSTANCE.CLIENT_INTERNAL_TIMEOUT_SECONDS = max(
            60.0, config.SPEAR.INSTANCE.CLIENT_INTERNAL_TIMEOUT_SECONDS)
    ensure_legacy_sp_core_ini_config_values(config=config)
    apply_auto_exposure_config(config=config, args=args)
    apply_realistic_live_renderer_config(config=config, args=args)
    if args.resx is not None:
        config.SPEAR.INSTANCE.COMMAND_LINE_ARGS.resx = args.resx
    if args.resy is not None:
        config.SPEAR.INSTANCE.COMMAND_LINE_ARGS.resy = args.resy
    config.SP_SERVICES.INITIALIZE_ENGINE_SERVICE.OVERRIDE_BENCHMARKING = True
    config.SP_SERVICES.INITIALIZE_ENGINE_SERVICE.BENCHMARKING = False
    if args.map is not None or args.map_path is not None:
        config.SP_SERVICES.INITIALIZE_ENGINE_SERVICE.OVERRIDE_GAME_DEFAULT_MAP = True
        config.SP_SERVICES.INITIALIZE_ENGINE_SERVICE.GAME_DEFAULT_MAP = args.map_path if args.map_path is not None else MAPS[args.map]
    config.freeze()
    return config


def get_resolved_map_path(args):
    if args.map_path is not None:
        return args.map_path
    if args.map is not None:
        return MAPS[args.map]
    return None


def try_execute_console_command(game, player_controller, command):
    if try_call_method(
            player_controller,
            "ConsoleCommand",
            Command=command,
            bWriteToLog=True):
        return True
    if try_call_method(
            player_controller,
            "ConsoleCommand",
            Cmd=command,
            bWriteToLog=True):
        return True

    try:
        kismet_system_library = game.get_unreal_object(uclass="UKismetSystemLibrary")
    except Exception:
        return False

    for player_arg_name in ("SpecificPlayer", "Player"):
        if try_call_method(
                kismet_system_library,
                "ExecuteConsoleCommand",
                Command=command,
                **{player_arg_name: player_controller}):
            return True
    if try_call_method(
            kismet_system_library,
            "ExecuteConsoleCommand",
            Command=command):
        return True
    return False


def try_read_console_variable_int(game, cvar_name):
    state = {
        "name": cvar_name,
        "available": False,
        "readback_ok": False,
        "value": None,
        "error": None,
    }
    unreal_service = getattr(game, "unreal_service", None)
    find_console_variable_by_name = getattr(unreal_service, "find_console_variable_by_name", None)
    if find_console_variable_by_name is None:
        state["error"] = "unreal_service.find_console_variable_by_name unavailable"
        return state

    try:
        cvar = find_console_variable_by_name(console_variable_name=cvar_name)
    except Exception as exc:
        state["error"] = f"find failed: {exc}"
        return state

    if not cvar:
        state["error"] = "console variable not found"
        return state

    state["available"] = True
    for getter_name in (
            "get_console_variable_value_as_int",
            "get_console_variable_value_as_bool",
            "get_console_variable_value_as_float",
            "get_console_variable_value_as_string"):
        getter = getattr(unreal_service, getter_name, None)
        if getter is None:
            continue
        try:
            value = getter(cvar=cvar)
        except Exception:
            continue
        try:
            state["value"] = int(value)
        except (TypeError, ValueError):
            state["value"] = value
        state["readback_ok"] = True
        state["getter"] = getter_name
        return state

    state["error"] = "no console variable value getter succeeded"
    return state


def make_hardware_ray_tracing_console_commands():
    return [
        f"{cvar_name} {value}"
        for cvar_name, value in HARDWARE_RAY_TRACING_CVARS
    ]


def read_hardware_ray_tracing_runtime_state(game):
    cvar_states = []
    confirmed = True
    has_readback = False
    for cvar_name, requested_value in HARDWARE_RAY_TRACING_CVARS:
        readback = try_read_console_variable_int(game=game, cvar_name=cvar_name)
        matches_request = readback["readback_ok"] and readback["value"] == requested_value
        if readback["readback_ok"]:
            has_readback = True
        else:
            confirmed = False
        if readback["readback_ok"] and not matches_request:
            confirmed = False
        cvar_states.append({
            "name": cvar_name,
            "requested_value": requested_value,
            "readback": readback,
            "matches_request": matches_request,
        })

    return {
        "confirmed": confirmed if has_readback else None,
        "has_readback": has_readback,
        "cvars": cvar_states,
    }


def is_hardware_ray_tracing_runtime_confirmed(runtime_render_config_state):
    hardware_ray_tracing_state = runtime_render_config_state.get("hardware_ray_tracing", {})
    readback = hardware_ray_tracing_state.get("readback")
    return bool(
        hardware_ray_tracing_state.get("requested") is True
        and isinstance(readback, dict)
        and readback.get("confirmed") is True)


def apply_live_spot_light_ray_traced_shadow_intent(
        spot_light_component,
        args,
        runtime_render_config_state,
        intent_fn=None):
    if intent_fn is None:
        intent_fn = flashlight_profiles.apply_spot_light_ray_traced_shadow_intent

    requested_by_config = should_request_hardware_ray_tracing(args=args)
    runtime_confirmed = is_hardware_ray_tracing_runtime_confirmed(
        runtime_render_config_state=runtime_render_config_state)
    state = {
        "requested_by_config": requested_by_config,
        "cast_shadows": bool(args.cast_shadows),
        "runtime_confirmed": runtime_confirmed,
        "skipped_reason": None,
        "intent": None,
        "applied": False,
    }
    if not requested_by_config:
        state["skipped_reason"] = "hardware ray tracing not requested"
        return state
    if not args.cast_shadows:
        state["skipped_reason"] = "flashlight shadows disabled"
        return state
    if not runtime_confirmed:
        state["skipped_reason"] = "hardware ray tracing runtime readback not confirmed"
        return state

    intent_state = intent_fn(
        spot_light_component=spot_light_component,
        requested=True)
    state["intent"] = intent_state
    state["applied"] = bool(intent_state.get("applied"))
    if not state["applied"]:
        state["skipped_reason"] = "ray-traced shadow API unavailable"
    return state


def apply_physical_beacon_exposure(game, player_controller, args):
    """Unlock authored fixed exposure for the opt-in photographic beacon.

    RAW/manual capture keeps its fixed exposure contract. Changes are runtime
    only; source map post-process assets are never saved by this path.
    """
    if getattr(args, "flashlight_profile", None) != "beacon_physical_60" or args.disable_auto_exposure:
        return {"applied": False}
    values = {
        "AutoExposureMethod": "AEM_Histogram", "AutoExposureMinBrightness": -6.,
        "AutoExposureMaxBrightness": 16., "AutoExposureBias": 0.,
        "AutoExposureLowPercent": 70., "AutoExposureHighPercent": 90.,
        "AutoExposureSpeedUp": 3., "AutoExposureSpeedDown": 1.,
        "BloomIntensity": .15, "BloomDirtMaskIntensity": 0.,
    }
    evidence = []
    for volume in game.unreal_service.find_actors_by_class(uclass="APostProcessVolume"):
        before = volume.get_property_value("Settings", as_value=True)
        for field, value in values.items():
            # FPostProcessSettings declarations audited in UE5.5 Engine/Scene.h.
            volume.set_property_value("Settings.bOverride_" + field, True)
            volume.set_property_value("Settings." + field, value)
        after = volume.get_property_value("Settings", as_value=True)
        keys = {field[0].lower() + field[1:] for field in values}
        evidence.append({"before": {k: v for k, v in before.items() if k in keys},
                         "after": {k: v for k, v in after.items() if k in keys}})
    for command in ("r.EyeAdaptationQuality 2", "r.DefaultFeature.AutoExposure 1",
                    "r.Shadow.Virtual.OnePassProjection.MaxLightsPerPixel 32"):
        if not try_execute_console_command(game, player_controller, command):
            raise RuntimeError(f"Could not configure photographic beacon: {command}")
    return {"applied": True, "requested": values, "volumes": evidence,
            "note": "Runtime display exposure; not a sensor calibration or RAW exposure change."}


def apply_live_runtime_render_config(game, player_controller, args):
    state = {
        "disable_auto_exposure": bool(args.disable_auto_exposure),
        "suppress_local_exposure": should_suppress_local_exposure(args=args),
        "realistic_live_mode": is_realistic_live_mode(args=args),
        "hardware_ray_tracing": {
            "requested": should_request_hardware_ray_tracing(args=args),
            "disabled_by_cli": bool(args.disable_hardware_ray_tracing),
            "commands": [],
            "readback": None,
        },
        "commands": [],
        "applied": 0,
    }
    commands = []
    if args.disable_auto_exposure:
        commands.extend((
            "r.DefaultFeature.AutoExposure 0",
            "r.EyeAdaptationQuality 0",
        ))
    if should_suppress_local_exposure(args=args):
        commands.extend((
            "r.DefaultFeature.LocalExposure.HighlightContrastScale 0",
            "r.DefaultFeature.LocalExposure.ShadowContrastScale 0",
            "ShowFlag.LocalExposure 0",
        ))
    if is_realistic_live_mode(args=args):
        commands.extend((
            "r.DynamicGlobalIlluminationMethod 1",
            "r.ReflectionMethod 1",
            "r.Lumen.DiffuseIndirect.Allow 1",
            "r.Lumen.Reflections.Allow 1",
            "ShowFlag.GlobalIllumination 1",
            "ShowFlag.LumenGlobalIllumination 1",
            "ShowFlag.LumenReflections 1",
            "ShowFlag.Materials 1",
            "ShowFlag.ReflectionEnvironment 1",
            "ShowFlag.ScreenSpaceReflections 1",
            "ShowFlag.Specular 1",
        ))
        if should_request_hardware_ray_tracing(args=args):
            commands.extend(make_hardware_ray_tracing_console_commands())

    for command in commands:
        applied = try_execute_console_command(
            game=game,
            player_controller=player_controller,
            command=command)
        state["commands"].append({
            "command": command,
            "applied": applied,
        })
        if applied:
            state["applied"] += 1

    hardware_commands = set(make_hardware_ray_tracing_console_commands())
    state["hardware_ray_tracing"]["commands"] = [
        command_state
        for command_state in state["commands"]
        if command_state["command"] in hardware_commands
    ]
    if should_request_hardware_ray_tracing(args=args):
        state["hardware_ray_tracing"]["readback"] = read_hardware_ray_tracing_runtime_state(game=game)
    state["physical_beacon_exposure"] = apply_physical_beacon_exposure(game, player_controller, args)
    return state


def is_instance_running(instance):
    is_running = getattr(instance, "is_running", None)
    if is_running is None:
        return True
    try:
        return bool(is_running())
    except Exception:
        return True


def run_live_startup_warmup(
        instance,
        duration_seconds,
        frame_period_seconds=INPUT_POLL_PERIOD_SECONDS,
        sleep_fn=time.sleep,
        monotonic_fn=time.monotonic):
    state = {
        "duration_seconds": float(duration_seconds),
        "frames": 0,
    }
    if duration_seconds <= 0.0:
        return state

    end_time = monotonic_fn() + duration_seconds
    while is_instance_running(instance=instance) and monotonic_fn() < end_time:
        with instance.begin_frame():
            pass
        with instance.end_frame():
            pass
        state["frames"] += 1
        remaining_seconds = end_time - monotonic_fn()
        if remaining_seconds > 0.0:
            sleep_fn(min(frame_period_seconds, remaining_seconds))
    return state


if __name__ == "__main__":
    args = parse_args()
    resolved_map_path = get_resolved_map_path(args=args)
    recorded_path_document = None
    sweep_controller = None
    path_session_start_time = None
    next_path_sample_time = None

    try:
        config = build_config(args=args)
    except ValueError as exc:
        parser.error(str(exc))
    spear.configure_system(config=config)
    instance = spear.Instance(config=config)
    game = instance.get_game()

    light = None
    spot_light_component = None

    try:
        with instance.begin_frame():
            pawn = set_camera_movement_speed(game=game, movement_speed=args.movement_speed)
            player_controller = get_player_controller(game=game)
            camera_fov_state = get_camera_fov_state(
                game=game,
                player_controller=player_controller,
                target_hfov=args.camera_hfov,
                target_vfov=args.camera_vfov)
            runtime_render_config_state = apply_live_runtime_render_config(
                game=game,
                player_controller=player_controller,
                args=args)
            scene_light_state = {
                "disabled_components": 0,
                "scaled_components": 0,
                "skipped_components": 0,
                "scale": args.scene_light_intensity_scale,
            }
            if args.disable_scene_lights:
                disabled_components = disable_scene_lights(game=game)
                scene_light_state["disabled_components"] = disabled_components
                spear.log("Disabled scene light components: ", disabled_components)
            elif args.scene_light_intensity_scale != 1.0:
                scaled_components, skipped_components = scale_scene_light_intensities(
                    game=game,
                    intensity_scale=args.scene_light_intensity_scale)
                scene_light_state["scaled_components"] = scaled_components
                scene_light_state["skipped_components"] = skipped_components
                spear.log(
                    "Scaled scene light components: ",
                    scaled_components,
                    " by ",
                    args.scene_light_intensity_scale)
                if skipped_components > 0:
                    spear.log("Skipped scene light components without scalable intensity: ", skipped_components)

            viewport_desc = get_viewport_pose(game=game)

            args.runtime_decal_fallback_evidence = []
            if args.sewer_decal_fallback:
                from render_lumen_raw_path import apply_sewer_decal_fallback
                args.runtime_decal_fallback_evidence = apply_sewer_decal_fallback(game)
                spear.log('Runtime sewer crack-mesh fallback: ', args.runtime_decal_fallback_evidence)

            light_shape_state = None
            light_inverse_square_state = None
            light_shadow_state = None
            light_ray_traced_shadow_state = None
            live_matched_beacon_state = None
            if not args.disable_flashlight:
                light = game.unreal_service.spawn_actor(
                    uclass="ASpotLight",
                    location=viewport_desc["camera_location"])
                game.unreal_service.set_stable_name_for_actor(actor=light, stable_name="Debug/CameraFlashlight")

                root_component = light.K2_GetRootComponent()
                root_component.SetMobility(NewMobility="Movable")

                spot_light_component = game.unreal_service.get_component_by_class(actor=light, uclass="USpotLightComponent")
                spot_light_component.SetIntensity(NewIntensity=args.intensity)
                spot_light_component.SetAttenuationRadius(NewRadius=args.attenuation_radius)
                spot_light_component.SetIndirectLightingIntensity(NewIntensity=args.indirect_lighting_intensity)
                spot_light_component.SetInnerConeAngle(NewInnerConeAngle=args.inner_cone_angle)
                spot_light_component.SetOuterConeAngle(NewOuterConeAngle=args.outer_cone_angle)
                light_shape_state = apply_spot_light_shape_controls(
                    spot_light_component=spot_light_component,
                    args=args)
                light_inverse_square_state = flashlight_profiles.apply_spot_light_inverse_square_controls(
                    spot_light_component=spot_light_component,
                    args=args)
                light_shadow_state = flashlight_profiles.apply_spot_light_shadow_controls(
                    spot_light_component=spot_light_component,
                    args=args)
                light_ray_traced_shadow_state = apply_live_spot_light_ray_traced_shadow_intent(
                    spot_light_component=spot_light_component,
                    args=args,
                    runtime_render_config_state=runtime_render_config_state)
                live_matched_beacon_state = apply_live_matched_beacon(game, spot_light_component, args)

        with instance.end_frame():
            pass

        if light is not None:
            with instance.begin_frame():
                viewport_desc = get_viewport_pose(game=game)
                set_light_pose(light=light, viewport_desc=viewport_desc)
                attach_light_to_pawn(light=light, pawn=pawn)
            with instance.end_frame():
                pass

        startup_warmup_state = run_live_startup_warmup(
            instance=instance,
            duration_seconds=args.startup_warmup_seconds)
        with instance.begin_frame():
            player_controller = get_player_controller(game=game)
            camera_fov_state = get_camera_fov_state(
                game=game,
                player_controller=player_controller,
                target_hfov=args.camera_hfov,
                target_vfov=args.camera_vfov)
        with instance.end_frame():
            pass

        if args.disable_flashlight:
            spear.log("Camera flashlight disabled. Press Ctrl+C to stop.")
        else:
            spear.log("Spawned camera flashlight. Press Ctrl+C to stop.")
        spear.log("Live lighting mode: ", args.live_lighting_mode)
        if live_matched_beacon_state is not None:
            spear.log('Live matched beacon verified: ', live_matched_beacon_state)
        spear.log("Hardware ray tracing requested config: ", get_hardware_ray_tracing_requested_state(args=args))
        spear.log("Hardware ray tracing runtime command/readback state: ", runtime_render_config_state["hardware_ray_tracing"])
        spear.log("Hardware ray tracing readback caveat: readback must confirm requested CVars; unsupported Vulkan SM5/RHI paths may reject or ignore the request.")
        spear.log("Exposure/local exposure runtime config: ", runtime_render_config_state)
        spear.log("Camera FOV state: ", camera_fov_state)
        spear.log("Scene light state: ", scene_light_state)
        spear.log("Realistic live renderer retains Lumen GI/reflections/material response: ", is_realistic_live_mode(args=args))
        if not args.disable_flashlight:
            spear.log(
                "Flashlight cone angles (Unreal half / derived full degrees): inner ",
                args.inner_cone_angle,
                " / ",
                args.inner_cone_angle * 2.0,
                ", outer ",
                args.outer_cone_angle,
                " / ",
                args.outer_cone_angle * 2.0)
            spear.log("Flashlight source radii: ", args.source_radius, " source, ", args.soft_source_radius, " soft source")
            spear.log("Flashlight source radius controls applied: ", light_shape_state)
            spear.log("Flashlight profile: ", args.flashlight_profile_desc)
            spear.log("Flashlight inverse-square controls applied: ", light_inverse_square_state)
            spear.log("Flashlight shadow controls applied: ", light_shadow_state)
            spear.log("Flashlight ray-traced shadow intent applied: ", light_ray_traced_shadow_state)
        spear.log("Camera movement speed: ", args.movement_speed)
        if not args.disable_flashlight:
            spear.log("Flashlight indirect lighting intensity: ", args.indirect_lighting_intensity)
        spear.log("Startup warmup before live control: ", startup_warmup_state)
        if not args.disable_flashlight:
            spear.log("Live flashlight control begins.")
            spear.log("Flashlight toggle key: ", args.toggle_key)
            spear.log("Flashlight aim D-pad keys: ", args.aim_left_key, args.aim_right_key, args.aim_up_key, args.aim_down_key)
            spear.log(
                "Flashlight intensity triggers: ",
                args.intensity_down_key,
                " decreases, ",
                args.intensity_up_key,
                " increases")
            spear.log(
                "Flashlight intensity control: current ",
                args.intensity,
                ", rate ",
                args.intensity_adjust_rate,
                ", min ",
                args.intensity_min,
                ", max ",
                args.intensity_max,
                ", trigger deadzone ",
                args.intensity_trigger_deadzone)
            spear.log(
                "Flashlight aim yaw range: ",
                args.aim_yaw_min_degrees,
                " to ",
                args.aim_yaw_max_degrees,
                " degrees")
            spear.log(
                "Flashlight aim pitch range: ",
                args.aim_pitch_min_degrees,
                " to ",
                args.aim_pitch_max_degrees,
                " degrees")
            spear.log("Flashlight aim rate: ", args.aim_rate_degrees_per_second, " degrees per second")
        if args.capture_poses:
            spear.log("Pose capture enabled. Press Enter in this terminal or press the capture key on the controller to save the current camera pose.")
            spear.log("Capture key: ", args.capture_key)
            spear.log("Pose output file: ", args.pose_output_file)
        if args.static_sweep_dir:
            from interactive_static_sweep import StaticSweepController
            sweep_controller = StaticSweepController(instance,game,args,config,spot_light_component)
            spear.log('Static stereo sweeps enabled. Press ',args.capture_key,' (Y/Triangle) or Enter; wait for completion before moving again.')
        if args.record_path:
            recorded_path_document = path_recording.make_recorded_path_document(
                args=args,
                map_path=resolved_map_path)
            path_session_start_time = time.monotonic()
            next_path_sample_time = path_session_start_time
            spear.log("Continuous teleop path recording enabled.")
            spear.log("Path sample period seconds: ", args.path_sample_period_seconds)
            spear.log("Path output file: ", args.path_output_file)
            with instance.begin_frame():
                initial_path_sample_desc = game.rendering_service.get_current_viewport_desc(only_get_pose=False)
            with instance.end_frame():
                pass
            recorded_path_document["samples"].append(path_recording.make_pose_sample(
                index=0,
                session_start_monotonic=path_session_start_time,
                viewport_desc=initial_path_sample_desc))
            next_path_sample_time += args.path_sample_period_seconds

        pose_index = 0
        flashlight_visible = True
        flashlight_intensity = args.intensity
        last_intensity_log_time = None
        aim_yaw_offset_degrees = 0.0
        aim_pitch_offset_degrees = 0.0
        previous_poll_time = time.monotonic()
        previous_key_down_by_name = {}
        while instance.is_running():
            time.sleep(min(args.idle_period_seconds, INPUT_POLL_PERIOD_SECONDS))
            poll_time = time.monotonic()
            poll_delta_seconds = poll_time - previous_poll_time
            previous_poll_time = poll_time
            should_capture_pose = False
            should_toggle_flashlight = False
            aim_yaw_direction = 0.0
            aim_pitch_direction = 0.0
            intensity_state = None
            path_sample_desc = None
            if args.capture_poses:
                if sys.stdin in select.select([sys.stdin], [], [], 0.0)[0]:
                    # EOF is readable too; a detached terminal must not trigger
                    # repeated captures. An actual Enter press returns '\n'.
                    should_capture_pose = bool(sys.stdin.readline())

            with instance.begin_frame():
                player_controller = get_player_controller(game=game)
                camera_fov_state = get_camera_fov_state(
                    game=game,
                    player_controller=player_controller,
                    target_hfov=args.camera_hfov,
                    target_vfov=args.camera_vfov)
                if args.record_path and poll_time >= next_path_sample_time:
                    path_sample_desc = game.rendering_service.get_current_viewport_desc(only_get_pose=False)
                if not args.disable_flashlight:
                    should_toggle_flashlight = was_input_key_pressed_since_last_poll(
                        player_controller=player_controller,
                        key_name=args.toggle_key,
                        previous_key_down_by_name=previous_key_down_by_name)
                if args.capture_poses and not should_capture_pose:
                    should_capture_pose = was_input_key_pressed_since_last_poll(
                        player_controller=player_controller,
                        key_name=args.capture_key,
                        previous_key_down_by_name=previous_key_down_by_name)
                if not args.disable_flashlight:
                    if is_input_key_down(player_controller=player_controller, key_name=args.aim_left_key):
                        aim_yaw_direction -= 1.0
                    if is_input_key_down(player_controller=player_controller, key_name=args.aim_right_key):
                        aim_yaw_direction += 1.0
                    if is_input_key_down(player_controller=player_controller, key_name=args.aim_up_key):
                        aim_pitch_direction += 1.0
                    if is_input_key_down(player_controller=player_controller, key_name=args.aim_down_key):
                        aim_pitch_direction -= 1.0
                    intensity_state = update_live_flashlight_intensity_from_triggers(
                        player_controller=player_controller,
                        spot_light_component=spot_light_component,
                        current_intensity=flashlight_intensity,
                        delta_seconds=poll_delta_seconds,
                        args=args)
            with instance.end_frame():
                pass

            if path_sample_desc is not None:
                recorded_path_document["samples"].append(path_recording.make_pose_sample(
                    index=len(recorded_path_document["samples"]),
                    session_start_monotonic=path_session_start_time,
                    viewport_desc=path_sample_desc,
                    monotonic_fn=lambda: poll_time))
                while next_path_sample_time <= poll_time:
                    next_path_sample_time += args.path_sample_period_seconds

            if intensity_state is not None and intensity_state["changed"]:
                flashlight_intensity = intensity_state["intensity"]
                should_log_intensity = (
                    last_intensity_log_time is None
                    or poll_time - last_intensity_log_time >= args.intensity_log_period_seconds
                    or intensity_state["at_min"]
                    or intensity_state["at_max"])
                if should_log_intensity:
                    last_intensity_log_time = poll_time
                    spear.log(
                        "Flashlight intensity: ",
                        flashlight_intensity,
                        " (left trigger ",
                        intensity_state["decrease_axis"],
                        ", right trigger ",
                        intensity_state["increase_axis"],
                        ")")
                    if args.matched_beacon:
                        spear.log('Matched beacon command: ', flashlight_intensity / 34.0,
                                  '%; output: ', live_beacon_intensity(args, flashlight_intensity), ' cd')

            if light is not None and (aim_yaw_direction != 0.0 or aim_pitch_direction != 0.0):
                aim_yaw_offset_degrees = clamp(
                    value=aim_yaw_offset_degrees + aim_yaw_direction * args.aim_rate_degrees_per_second * poll_delta_seconds,
                    min_value=args.aim_yaw_min_degrees,
                    max_value=args.aim_yaw_max_degrees)
                aim_pitch_offset_degrees = clamp(
                    value=aim_pitch_offset_degrees + aim_pitch_direction * args.aim_rate_degrees_per_second * poll_delta_seconds,
                    min_value=args.aim_pitch_min_degrees,
                    max_value=args.aim_pitch_max_degrees)
                with instance.begin_frame():
                    viewport_desc = get_viewport_pose(game=game)
                    set_light_aim(
                        light=light,
                        viewport_desc=viewport_desc,
                        yaw_offset_degrees=aim_yaw_offset_degrees,
                        pitch_offset_degrees=aim_pitch_offset_degrees)
                with instance.end_frame():
                    pass

            if spot_light_component is not None and should_toggle_flashlight:
                flashlight_visible = not flashlight_visible
                with instance.begin_frame():
                    spot_light_component.SetVisibility(bNewVisibility=flashlight_visible, bPropagateToChildren=True)
                with instance.end_frame():
                    pass
                spear.log("Flashlight visible: ", flashlight_visible)

            if should_capture_pose:
                if sweep_controller is not None:
                    with instance.begin_frame():
                        sweep_pose = get_viewport_pose(game=game)
                    with instance.end_frame():
                        pass
                    try:
                        sweep_output = sweep_controller.capture(sweep_pose)
                        spear.log('Static sweep saved: ',str(sweep_output))
                    except Exception as exc:
                        spear.log('Static sweep FAILED; diagnostic data retained: ',repr(exc))
                    previous_poll_time = time.monotonic()
                    continue
                pose_name = "waypoint_" + str(pose_index).zfill(3)
                pose_index += 1
                with instance.begin_frame():
                    viewport_desc = get_viewport_pose(game=game)
                    pose_desc = save_viewport_pose(
                        name=pose_name,
                        viewport_desc=viewport_desc,
                        output_file=args.pose_output_file)
                    if recorded_path_document is not None:
                        recorded_path_document["manual_poses"]["count"] += 1
                with instance.end_frame():
                    pass
                spear.log("Captured pose: ", pose_desc)

    except KeyboardInterrupt:
        spear.log("Stopping live session.")

    finally:
        if recorded_path_document is not None:
            path_recording.finalize_recorded_path_document(document=recorded_path_document)
            path_recording.write_recorded_path_document(
                path_file=args.path_output_file,
                document=recorded_path_document)
            spear.log("Wrote teleop camera path: ", args.path_output_file)
        if light is not None and instance.is_running():
            with instance.begin_frame():
                pass
            with instance.end_frame():
                game.unreal_service.destroy_actor(actor=light)

        instance.close()
        spear.log("Done.")
