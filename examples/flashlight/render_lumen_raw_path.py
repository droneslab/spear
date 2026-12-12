"""Opt-in Lumen scene-linear replay, deliberately NOT the strict CLID backend.

Writes unmodified Float16 RGBA arrays plus fixed-gain synthetic RGGB16. Lumen
retains lighting history; neither file is native sensor RAW. No auto-exposure,
tone curve, white balance or gamma is applied to capture pixels. The main view
can use photographic exposure independently. Mono now; stereo is future work.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path

import numpy as np
import spear
import render_recorded_path as replay

orbit = replay.orbit_collection
VERSION = "spear.lumen_scene_linear_replay.v1"
METHODS = dict(orbit.CLID_RAW_RUNTIME_METHODS, **{
    "lumen_configuration_valid": "GetRuntimeLumenRawConfigurationValid",
    "lumen_view_observed": "GetRuntimeLumenRawViewObserved",
})


def collect_evidence(component):
    return {"contract_version": VERSION, "readbacks": {
        name: orbit.read_runtime_method(component, (method,))
        for name, method in METHODS.items()}}


def validate_evidence(evidence, width, height, fov):
    """Validate completed pixel readbacks with their original strict contract."""
    return _validate_evidence(evidence, width, height, fov, True)


def validate_render_only_evidence(evidence, width, height, fov, pixel_state):
    """Validate completed warmup renders with explicitly absent CPU pixels."""
    if pixel_state.get('state') != 'verified' or pixel_state.get('method') != 'GetRuntimeCompletedCaptureHasPixels' or pixel_state.get('actual') is not False:
        raise ValueError('Render-only completion lacks verified absence of pixels')
    return _validate_evidence(evidence, width, height, fov, False)


def _validate_evidence(evidence, width, height, fov, require_pixels):
    if evidence.get("contract_version") != VERSION:
        raise ValueError("Not Lumen scene-linear evidence")
    reads = evidence.get("readbacks", {})
    if set(reads) != set(METHODS):
        raise ValueError("Incomplete Lumen scene-linear runtime readbacks")
    values = {}
    for name, method in METHODS.items():
        item = reads[name]
        if item.get("state") != "verified" or item.get("method") != method:
            raise ValueError(f"Unverified runtime getter: {name}")
        values[name] = item["actual"]
    expected = {key: value for key, value in
                orbit.PRODUCTION_RAW_GENERATED_COMPONENT_CONTRACT.items()
                if key != "long_name"}
    expected.update(width=width, height=height, fov_angle=fov,
                    configuration_valid=False,  # strict getter MUST reject
                    lumen_configuration_valid=True, lumen_view_observed=True,
                    always_persist_rendering_state=True,
                    post_process_blend_weight=1.0, temporal_state_disabled=False,
                    post_process_configuration_intent_valid=False,
                    pre_exposure_disabled=True, manual_exposure_configured=True,
                    camera_cut_applied=False,
                    capture_pre_exposure=1.0, capture_exposure_scale=1.0)
    for name, value in expected.items():
        if values[name] != value or (isinstance(value, bool) and type(values[name]) is not bool):
            raise ValueError(f"Lumen RAW {name}: expected {value!r}, got {values[name]!r}")
    buffer_limits = (("row_pitch_bytes", width * 8), ("mapped_buffer_height", height))
    if not require_pixels:
        for name, _ in buffer_limits:
            if type(values[name]) is not int or values[name] != 0:
                raise ValueError('Render-only completion unexpectedly contains buffer dimensions')
        buffer_limits = ()
    for name, minimum in buffer_limits + (("engine_frame_identity", 0), ("capture_serial", 0),
                                           ("capture_transaction_identity", 0)):
        value = values[name]
        if type(value) is not int or value < minimum:
            raise ValueError(f"Invalid completed-buffer {name}: {value!r}")
    if values["orientation"] != "unverified_requires_packaged_asymmetric_chart":
        # Retain the honest backend declaration. Visual route comparison is
        # separate evidence; this is not packaged asymmetric-chart acceptance.
        raise ValueError(f"Unsupported orientation: {values['orientation']}")
    return values


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--path-file", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--user-config", action="append", required=True)
    parser.add_argument("--max-frames", type=int)
    parser.add_argument("--fps", type=float, default=30.)
    parser.add_argument("--width", type=int, default=1920)
    parser.add_argument("--height", type=int, default=1280)
    parser.add_argument("--camera-hfov", type=float, default=63.)
    parser.add_argument("--intensity", type=float, default=300.)
    parser.add_argument("--scene-light-intensity-scale", type=float, default=.1)
    parser.add_argument("--fixed-gain", type=float, default=4096.)
    parser.add_argument("--main-view-warmup-frames", type=int, default=1)
    parser.add_argument("--lumen-settle-captures", type=int, default=3)
    parser.add_argument("--startup-frames", type=int, default=90)
    parser.add_argument("--sewer-decal-fallback", action="store_true")
    args = parser.parse_args(argv)
    for name in ("width", "height", "fps", "fixed_gain", "camera_hfov"):
        value = getattr(args, name)
        if not math.isfinite(value) or value <= 0:
            parser.error(f"{name} must be finite and positive")
    if args.width % 2 or args.height % 2:
        parser.error("Bayer dimensions must be even")
    if args.max_frames is not None and args.max_frames <= 0:
        parser.error("max-frames must be positive")
    if args.main_view_warmup_frames < 1 or args.lumen_settle_captures < 1 or args.startup_frames < 2:
        parser.error("Warmup counts must be positive; startup needs at least two frames")
    return args


def json_write(path, value):
    path.write_text(json.dumps(orbit.to_json_metadata_value(value), indent=2, sort_keys=True) + "\n")


def apply_sewer_decal_fallback(game):
    """Exact two translucent crack meshes; runtime only, never saves assets."""
    targets = {game.unreal_service.load_object(uclass="UStaticMesh",
        name=f"/Game/ASewerage/Meshes/{name}.{name}", as_handle=True): name
        for name in ("SM_Pillar04", "SM_CornerCrack03")}
    changed = []
    for actor in game.unreal_service.find_actors_by_class(uclass="AStaticMeshActor"):
        for component in game.unreal_service.get_components_by_class(actor=actor, uclass="UStaticMeshComponent"):
            mesh = component.get_property_value("StaticMesh", as_handle=True)
            if mesh in targets:
                component.SetForceDisableNanite(bInForceDisableNanite=True)
                changed.append(targets[mesh])
    return changed


def run(args):
    output = Path(args.output_dir).resolve()
    if output.exists():
        raise ValueError("Use a fresh output directory; existing data will not be overwritten")
    source = Path(args.path_file).read_bytes()
    document = json.loads(source)
    replay.path_recording.validate_recorded_path(document)
    samples = document["samples"][:args.max_frames]
    if not samples:
        raise ValueError("Empty path")
    # Reuse launch/optical/physical-light controls, not the strict RAW executor.
    common = ["--path-file", args.path_file, "--output-dir", str(output),
              "--width", str(args.width), "--height", str(args.height),
              "--fps", str(args.fps), "--camera-hfov", str(args.camera_hfov),
              "--square-pixel-preserve-hfov", "--rgb-capture-source", "viewport",
              "--enable-render-history", "--enable-auto-exposure",
              "--live-lighting-mode", "realistic", "--enable-flashlight",
              "--flashlight-profile", "beacon_physical_60",
              "--intensity", str(args.intensity), "--scene-light-intensity-scale",
              str(args.scene_light_intensity_scale)]
    for config_file in args.user_config:
        common.extend(["--user-config", config_file])
    controls = replay.parse_args(common)
    camera = replay.get_render_camera_model(controls, document)
    width, height = camera["width"], camera["height"]
    max_frames = 1000 + 4 * (2 * args.startup_frames + len(samples) * (
        args.main_view_warmup_frames + args.lumen_settle_captures))
    config = replay.build_config(controls, document, width, height, max_frames)
    output.mkdir(parents=True)
    for folder in ("frames/raw_bayer", "frames/linear_rgba"):
        (output / folder).mkdir(parents=True)
    (output / "source_path.json").write_bytes(source)
    metadata = {"contract_version": VERSION, "status": "in_progress",
        "source_path_sha256": hashlib.sha256(source).hexdigest(),
        "frame_count_requested": len(samples), "fps": args.fps,
        "camera_model": camera, "arguments": vars(args),
        "limitations": ["Renderer scene-linear RGB and synthetic Bayer, not native sensor RAW",
            "Persistent Lumen lighting state; NOT history-free CLID acceptance",
            "Same recorded poses, not same engine times as the earlier viewport movie",
            "Extra warmup/capture ticks advance animated scene time",
            "Backend orientation remains unverified by a packaged asymmetric chart",
            "Mono now; add stereo later"], "frames": []}
    json_write(output / "metadata.json", metadata)
    spear.configure_system(config=config)
    instance = spear.Instance(config=config)
    game = instance.get_game()
    sensor, components, flashlight = None, [], None
    try:
        with instance.begin_frame():
            pc = replay.flashlight_live.get_player_controller(game=game)
            pawn = pc.K2_GetPawn()
            metadata["main_view_render_controls"] = replay.flashlight_live.apply_live_runtime_render_config(
                game=game, player_controller=pc, args=controls)
            live = game.rendering_service.get_current_viewport_desc(only_get_pose=False)
            volumes = list(live.get("post_process_volumes", []))
            desc = replay.make_viewport_desc_from_sample(samples[0], width, height,
                camera_model=camera, post_process_volumes=volumes)
            replay.set_replay_camera_fov(pc, camera["unreal_fov_degrees"], camera, game)
            replay.set_replay_viewport_pose(pawn, pc, desc)
            metadata["scene_light_scaling"] = replay.flashlight_live.scale_scene_light_intensities(
                game=game, intensity_scale=args.scene_light_intensity_scale)
            print("Map lights scaled; configuring capture and runtime decal fallback", flush=True)
            if args.sewer_decal_fallback:
                metadata["runtime_decal_fallback"] = apply_sewer_decal_fallback(game)
            sensor, descs, components = orbit.setup_camera_sensor(game, width, height,
                desc, production_raw=True, component_descs_override=[
                    orbit.PRODUCTION_RAW_CAPTURE_COMPONENT_DESCS[0]])
            component = components[0]
            component.ConfigureLumenRawLinearCapture()
            print("Lumen linear component initialized", flush=True)
            if orbit.read_runtime_method(component, ("GetRuntimeLumenRawConfigurationValid",)).get("actual") is not True:
                raise ValueError("Lumen linear configuration unavailable or invalid")
            command = orbit.LightCommand(enabled=True, intensity=args.intensity,
                yaw_offset_degrees=0., pitch_offset_degrees=0.)
            flashlight, spot = orbit.spawn_flashlight(game=game,
                location=desc["camera_location"], rotation=desc["camera_rotation"],
                args=controls, command=command, stable_name="Debug/LumenRawBeacon")
            metadata["beacon_runtime_photometry"] = {name: spot.get_property_value(name, as_value=True)
                for name in ("IntensityUnits", "Intensity", "VolumetricScatteringIntensity",
                             "InnerConeAngle", "OuterConeAngle")}
        with instance.end_frame(single_step=True):
            pass

        def warmup(desc, count):
            replay.run_live_viewport_warmup(instance, pawn, pc, desc, flashlight, spot, command, count)

        def capture(desc, evidence_requested=True):
            with instance.begin_frame():
                replay.align_structured_scene_capture(game, sensor, components, descs,
                    desc, width, height, apply_post_process_volumes=False)
                component.ConfigureLumenRawLinearCapture()
                replay.update_replay_flashlight_pose(flashlight, spot, desc, command)
                orbit.capture_scene(components, disable_render_history=False, component_descs=descs)
                optics = None
                if evidence_requested:
                    api = game.get_unreal_object(uclass="USpFuncUtils")
                    optics = orbit.collect_runtime_optics_readback(capture_path="scene-capture",
                    camera_model=camera, width=width, height=height, spotlight_component=spot,
                    light_actor=flashlight, requested_camera_transform={
                        "location": desc["camera_location"], "rotation": desc["camera_rotation"]},
                    requested_light_transform={"location": desc["camera_location"],
                        "rotation": desc["camera_rotation"]}, scene_capture_component=component,
                    scene_camera_actor=sensor, runtime_readback_api=api,
                    requested_outer_half_angle_degrees=30., requested_inner_half_angle_degrees=26.)
            with instance.end_frame(single_step=True):
                data = replay.read_capture_component_data(descs)["rgb"]
                data = data.copy() if evidence_requested else None
                evidence = collect_evidence(component) if evidence_requested else None
            return data, evidence, optics

        warmup(desc, args.startup_frames)
        print("Main-view texture warmup complete; warming Lumen capture state", flush=True)
        for _ in range(args.startup_frames):
            capture(desc, evidence_requested=False)
        print("Lumen capture warmup complete", flush=True)
        for index, sample in enumerate(samples):
            desc = replay.make_viewport_desc_from_sample(sample, width, height,
                camera_model=camera, post_process_volumes=volumes)
            warmup(desc, args.main_view_warmup_frames)
            for settle_index in range(args.lumen_settle_captures):
                rgba, evidence, optics = capture(desc,
                    evidence_requested=settle_index == args.lumen_settle_captures - 1)
            metadata["last_runtime_evidence"] = evidence
            validate_evidence(evidence, width, height, camera["unreal_fov_degrees"])
            packed = orbit.pack_scene_linear_rgb_to_rggb16le(rgba, args.fixed_gain)
            raw_path = output / f"frames/raw_bayer/frame_{index:04d}.bayer16le"
            raw_path.write_bytes(packed["payload"])
            float_path = output / f"frames/linear_rgba/frame_{index:04d}.npy"
            np.save(float_path, np.asarray(rgba, dtype="<f2"), allow_pickle=False)
            frame = {"index": index, "sample": sample, "capture_runtime_evidence": evidence,
                "optics": optics, "bayer": {"path": str(raw_path.relative_to(output)),
                    "sha256": packed["sha256"], "size_bytes": packed["payload_size_bytes"],
                    "saturation_count": packed["saturation_count"],
                    "negative_input_count": packed["negative_input_count"]},
                "linear_rgba": {"path": str(float_path.relative_to(output)),
                    "sha256": hashlib.sha256(float_path.read_bytes()).hexdigest()},
                "bayer_policy": orbit.make_synthetic_bayer_policy(args.fixed_gain)}
            json_write(raw_path.with_suffix(raw_path.suffix + ".json"), frame)
            metadata["frames"].append(frame)
            if index % 30 == 0 or index == len(samples) - 1:
                json_write(output / "metadata.json", metadata)
                print(f"Lumen RAW frame {index + 1}/{len(samples)} verified", flush=True)
        metadata["status"] = "complete"
        json_write(output / "metadata.json", metadata)
    except BaseException as exc:
        metadata["status"] = "failed"
        metadata["error"] = repr(exc)
        json_write(output / "metadata.json", metadata)
        raise
    finally:
        errors = replay.cleanup_replay_resources(instance, game, components, sensor, [], None, flashlight)
        if errors:
            json_write(output / "cleanup_errors.json", errors)


if __name__ == "__main__":
    run(parse_args())
