"""Capture the calibrated five-location sewer stereo scene-linear RAW dataset.

This is intentionally separate from both mono Lumen replay and strict CLID.
Run only in a source-editor real-RHI environment. Output directories must be new.
"""
import argparse
import ast
import hashlib
import inspect
import json
import math
import shutil
from pathlib import Path

import numpy as np
import spear

import render_lumen_raw_path as lumen
import render_recorded_path as replay
import sewer_stereo_raw as stereo
import sewer_stereo_chart as chart
import sewer_capture_quality as quality
import stereo_capture_session as capture_session
from stereo_capture_session import _desc, _configure_projection, _capture_evidence

orbit = replay.orbit_collection
DEFAULT_RIG = "/home/yashturkar/Downloads/camera-rig_20260816_145419"
DEFAULT_POSES = str(Path(__file__).with_name("sewer_static_pose_manifest.json"))


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=("chart-preflight", "preflight", "full"), required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--user-config", action="append", required=True)
    parser.add_argument("--rig-dir", default=DEFAULT_RIG)
    parser.add_argument("--pose-manifest", default=DEFAULT_POSES)
    parser.add_argument("--dataset-name", default="sewer-static-stereo")
    parser.add_argument("--overscan", type=float, default=1.12)
    parser.add_argument("--startup-frames", type=int, default=90)
    parser.add_argument("--lumen-settle-captures", type=int, default=6)
    parser.add_argument("--max-settle-captures", type=int, default=120)
    parser.add_argument("--main-view-warmup-frames", type=int, default=30)
    sampling = parser.add_mutually_exclusive_group()
    sampling.add_argument('--offline-lumen-quality', action='store_true',
                        help='Experimental denser Lumen sampling; still subject to all acceptance gates')
    sampling.add_argument('--dense-lumen-quality', action='store_true',
                        help='Diagnostic 4-pixel screen-probe spacing; no acceptance threshold changes')
    sampling.add_argument('--temporal-ao-quality', action='store_true',
                        help='Diagnostic static AO integration before temporal filtering; not a sequence preset')
    sampling.add_argument('--bilinear-probe-quality', action='store_true',
                        help='Diagnostic four-probe interpolation with temporal AO; no fixed jitter')
    parser.add_argument('--diagnostic-location', help='Single-location diagnostic, --stage preflight only; cannot authorize full capture')
    parser.add_argument('--diagnostic-native-frames',type=int,default=0,
                        help='Save a bounded native dark-state series instead of attempting preflight acceptance')
    parser.add_argument('--diagnostic-interactive-sweep', action='store_true',
                        help='Exercise the real button-handler at one authored pose, including restore; not a physical controller test')
    parser.add_argument('--static-samples', type=int, choices=range(1, 513), default=1, metavar='1..512')
    parser.add_argument('--diagnostic-disable-volumetric-fog',action='store_true',
                        help='Native-series component isolation ONLY; not a production lighting mode')
    parser.add_argument("--dark-relative-threshold", type=float, default=.05)
    parser.add_argument("--repeat-relative-threshold", type=float, default=.03)
    parser.add_argument("--residual-threshold", type=float, default=.015,
                        help="Maximum residual as a fraction of beacon-induced signal")
    parser.add_argument("--residual-absolute-threshold", type=float, default=.05)
    parser.add_argument("--pixel-stability-relative-threshold", type=float, default=3.e-3)
    parser.add_argument("--pixel-stability-absolute-threshold", type=float, default=5.e-3)
    parser.add_argument("--pixel-stability-p99-threshold", type=float, default=2.e-3,
                        help="Maximum p99 delta divided by p99 frame signal")
    parser.add_argument("--pixel-stability-changed-fraction-threshold", type=float, default=5.e-3,
                        help="Maximum fraction changing by more than 1 percent of p99 signal")
    parser.add_argument("--capture-binary", required=True,
                        help="Exact built editor executable used for this real-RHI run")
    parser.add_argument("--preflight-artifact",
                        help="Required chart-preflight manifest accepted before --stage full")
    parser.add_argument("--sewer-decal-fallback", action="store_true")
    parser.add_argument('--matched-beacon', action='store_true')
    parser.add_argument('--beacon-power-curve', help='Explicit monotonic power mapping JSON')
    parser.add_argument('--matched-beacon-asset', help='Explicit supported IES asset')
    args = parser.parse_args(argv)
    if args.startup_frames < 2 or args.lumen_settle_captures < 2:
        parser.error("startup-frames and lumen-settle-captures must be at least two")
    if args.max_settle_captures < max(3, args.lumen_settle_captures) or args.main_view_warmup_frames < 2:
        parser.error("Require max-settle-captures >= minimum and main-view-warmup-frames >= 2")
    for name in ("residual_threshold", "residual_absolute_threshold",
                 "dark_relative_threshold", "repeat_relative_threshold",
                 "pixel_stability_relative_threshold", "pixel_stability_absolute_threshold",
                 "pixel_stability_p99_threshold", "pixel_stability_changed_fraction_threshold"):
        if not math.isfinite(getattr(args, name)) or getattr(args, name) <= 0:
            parser.error(f"{name.replace('_', '-')} must be finite and positive")
    if args.stage == "full" and not args.preflight_artifact:
        parser.error("--stage full requires --preflight-artifact")
    if args.diagnostic_location and args.stage != 'preflight':
        parser.error('--diagnostic-location requires --stage preflight')
    if args.diagnostic_native_frames and (not args.diagnostic_location or args.stage != 'preflight'
            or not 3 <= args.diagnostic_native_frames <= 1536):
        # Up to three independent blocks at the static sampler's 512-frame cap.
        parser.error('Native diagnostic requires one preflight location and 3..1536 frames')
    if args.diagnostic_disable_volumetric_fog and not args.diagnostic_native_frames:
        parser.error('Fog isolation requires a native sampling diagnostic')
    if args.diagnostic_interactive_sweep and (not args.diagnostic_location or args.stage != 'preflight'
            or args.diagnostic_native_frames or args.diagnostic_disable_volumetric_fog
            or args.offline_lumen_quality or args.dense_lumen_quality or args.bilinear_probe_quality):
        parser.error('Interactive qualification requires one preflight location; only temporal-AO quality is supported')
    return args


def _resolved_capture_policy(args):
    source_paths = [Path(__file__), Path(stereo.__file__), Path(chart.__file__),
        Path(quality.__file__), Path(capture_session.__file__), Path(lumen.__file__), Path(replay.__file__),
        Path(orbit.__file__), Path(replay.flashlight_live.__file__),
        Path(__file__).with_name('flashlight_profiles.py'),
        Path(__file__).with_name('flashlight_profiles.json'),
        Path(__file__).with_name('camera_calibration.py'),
        Path(__file__).with_name('verified_array_io.py'),Path(__file__).with_name('matched_beacon.py'),
        Path(__file__).with_name('beacon_power_response.py')]
    if getattr(args,'beacon_power_curve',None):source_paths.append(Path(args.beacon_power_curve))
    if args.diagnostic_native_frames:
        source_paths.append(Path(__file__).with_name('static_sampling_diagnostics.py'))
    if args.diagnostic_interactive_sweep:
        source_paths += [Path(__file__).with_name(name) for name in (
            'interactive_static_sweep.py', 'integrated_stereo_capture.py', 'static_render_settings.py')]
    repo = Path(__file__).resolve().parents[2]
    source_paths += sorted((repo / 'python/spear').rglob('*.py'))
    source_paths += sorted((repo / 'python/spear/config').rglob('*.yaml'))
    def capture_hash(path):
        if path == Path(stereo.__file__):
            tree = ast.parse(path.read_text())
            tree.body = [node for node in tree.body if not isinstance(node, ast.FunctionDef)
                         or node.name not in ('write_browser', '_preview_png')]
            return hashlib.sha256(ast.dump(tree).encode()).hexdigest()
        return stereo.sha256_file(path)
    offline_cvars = dict(quality.BILINEAR_PROBE_CVARS if args.bilinear_probe_quality else
                         quality.TEMPORAL_AO_CVARS if args.temporal_ao_quality else
                         quality.DENSE_OFFLINE_CVARS if args.dense_lumen_quality else
                         quality.OFFLINE_CVARS if args.offline_lumen_quality else {})
    if args.diagnostic_disable_volumetric_fog:
        offline_cvars['r.VolumetricFog'] = 0
    return {
        "quality_version": 2,
        "matched_beacon": getattr(args,'matched_beacon',False),
        "matched_beacon_asset": getattr(args,'matched_beacon_asset',None),
        "beacon_power_response": stereo.beacon_power_response.load(args.beacon_power_curve)
            if getattr(args,'beacon_power_curve',None) else None,
        "offline_lumen_cvars": offline_cvars,
        "diagnostic_location": args.diagnostic_location,
        "diagnostic_native_frames": args.diagnostic_native_frames,
        "diagnostic_interactive_sweep": args.diagnostic_interactive_sweep,
        "static_samples": args.static_samples,
        "diagnostic_disable_volumetric_fog": args.diagnostic_disable_volumetric_fog,
        "physical_light_properties": quality.LIGHT_PROPERTIES,
        "map_path": "/Game/ASewerage/Maps/Sewerage",
        "overscan": args.overscan, "startup_frames": args.startup_frames,
        "max_settle_captures": args.max_settle_captures,
        "main_view_warmup_frames": args.main_view_warmup_frames,
        "dark_relative_threshold": args.dark_relative_threshold,
        "repeat_relative_threshold": args.repeat_relative_threshold,
        "lumen_settle_captures": args.lumen_settle_captures,
        "residual_threshold": args.residual_threshold,
        "residual_absolute_threshold": args.residual_absolute_threshold,
        "pixel_stability_relative_threshold": args.pixel_stability_relative_threshold,
        "pixel_stability_absolute_threshold": args.pixel_stability_absolute_threshold,
        "pixel_stability_p99_threshold": args.pixel_stability_p99_threshold,
        "pixel_stability_changed_fraction_threshold": args.pixel_stability_changed_fraction_threshold,
        "sewer_decal_fallback": args.sewer_decal_fallback,
        "chart_tolerance_px": 1.5, "chart_disparity_tolerance_px": 2.0,
        "implementation_sha256": {
            str(path.resolve().relative_to(repo) if path.resolve().is_relative_to(repo)
                else path.resolve()): capture_hash(path) for path in source_paths}}


def _render_dependencies(args, config=None):
    """Bind real renderer libraries, plugin binaries, shaders, and source assets."""
    # configure_system normalizes some *_STRING fields into dictionaries.
    # An active instance's resolved dump cannot be remerged into raw defaults.
    if config is None:
        config = spear.get_config(user_config_files=args.user_config)
    executable = Path(config.SPEAR.INSTANCE.EDITOR_EXECUTABLE).resolve()
    if config.SPEAR.LAUNCH_MODE != 'editor' or Path(args.capture_binary).resolve() != executable:
        raise ValueError('--capture-binary must be the configured source UnrealEditor executable, not a plugin')
    engine = executable.parents[2]
    repo = Path(__file__).resolve().parents[2]
    paths = [executable] + [executable.parent / f'libUnrealEditor-{name}.so'
                          for name in ('Engine', 'Renderer', 'RenderCore', 'RHI', 'VulkanRHI')]
    plugins = repo / 'cpp/unreal_plugins'
    paths += sorted((repo / 'cpp/unreal_projects/SpearSim/Binaries/Linux').glob('*.so'))
    if not any('SpUnrealTypes' in p.name for p in paths):
        raise ValueError('Built SpUnrealTypes plugin not found')
    for directory in (engine / 'Shaders', plugins,
                      repo / 'cpp/unreal_projects/SpearSim/Content',
                      repo / 'cpp/unreal_projects/SpearSim/Config',
                      repo / 'editor/ue5.5.4-patches'):
        if not directory.is_dir():
            raise ValueError(f'Missing renderer dependency directory: {directory}')
        paths += sorted(p for p in directory.rglob('*') if p.is_file() and
                        (p.suffix in ('.uasset', '.umap', '.ini', '.ush', '.usf', '.patch', '.uplugin')))
    return {str(p.resolve()): stereo.sha256_file(p) for p in sorted(set(paths))}


def _canonical_sha256(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True,
        separators=(",", ":")).encode()).hexdigest()


def _write(path, value):
    path.write_text(json.dumps(orbit.to_json_metadata_value(value), indent=2, sort_keys=True) + "\n")




def _input_hash(paths):
    digest = hashlib.sha256()
    for path in paths:
        digest.update(Path(path).resolve().read_bytes())
    return digest.hexdigest()


def run(args):
    if "renderer_rgba" not in inspect.signature(stereo.export_parent).parameters:
        raise RuntimeError(f"Loaded stale sewer_stereo_raw module: {stereo.__file__}")
    output = Path(args.output_dir).resolve()
    if output.exists():
        raise ValueError("Fresh local output required; refusing overwrite")
    if str(output).startswith("/mnt/share/nas/"):
        raise ValueError("NAS is read-only and cannot be an output target")
    calibration = stereo.load_calibration(args.rig_dir)
    pose_bytes = Path(args.pose_manifest).read_bytes()
    pose_manifest = json.loads(pose_bytes)
    locations = pose_manifest["locations"]
    if args.diagnostic_location:
        locations = [p for p in locations if p['id'] == args.diagnostic_location]
        if not locations:
            raise ValueError('Unknown diagnostic location')
    levels = stereo.LIGHT_LEVELS
    if args.stage != "full":
        levels = (100, 0)
    capture_binary_sha = stereo.sha256_file(args.capture_binary)
    config_sha = _input_hash(args.user_config)
    resolved_policy = _resolved_capture_policy(args)
    print('Binding renderer libraries, shaders and source assets...', flush=True)
    resolved_policy['render_dependencies_sha256'] = _render_dependencies(args)
    print(f"Bound {len(resolved_policy['render_dependencies_sha256'])} rendering inputs", flush=True)
    resolved_policy_sha = _canonical_sha256(resolved_policy)
    accepted_preflight = None
    if args.stage == "full":
        preflight = json.loads(Path(args.preflight_artifact).read_text())
        accepted_preflight = preflight.get("preflight_binding")
        expected_binding = stereo.preflight_binding_sha256(
            calibration["source_sha256"], hashlib.sha256(pose_bytes).hexdigest(),
            config_sha, capture_binary_sha, resolved_policy_sha)
        if (preflight.get("status") != "preflight_complete" or
                set(preflight.get("asymmetric_chart", {}).get("artifacts", {})) != {"left", "right"} or
                not accepted_preflight or
                accepted_preflight.get("binding_sha256") != expected_binding):
            raise ValueError("Full capture requires a matching successful asymmetric-chart preflight")
        quality.require_frozen(preflight)
        stereo.audit_quality_evidence(Path(args.preflight_artifact).parent, preflight)
    warps = {eye: stereo.lens_warp(calibration["cameras"][f"flir_{eye}"], args.overscan)
             for eye in ("left", "right")}
    max_width = max(w["width"] for w in warps.values())
    max_height = max(w["height"] for w in warps.values())
    common = ["--path-file", args.pose_manifest, "--output-dir", str(output),
              "--width", str(max_width), "--height", str(max_height), "--fps", "30",
              "--camera-hfov", "63", "--square-pixel-preserve-hfov",
              "--rgb-capture-source", "viewport", "--enable-render-history",
              "--enable-auto-exposure", "--live-lighting-mode", "realistic",
              "--enable-flashlight", "--flashlight-profile", "beacon_physical_60",
              "--intensity", "3400", "--scene-light-intensity-scale", "0.1"]
    for config in args.user_config:
        common += ["--user-config", config]
    controls = replay.parse_args(common)
    controls.matched_beacon=args.matched_beacon
    controls.beacon_power_curve=args.beacon_power_curve
    controls.matched_beacon_asset=args.matched_beacon_asset
    # build_config only needs a valid recorded-path-shaped document.
    synthetic_path = {"schema_version": "1.0.0",
        "map_path": "/Game/ASewerage/Maps/Sewerage",
        "samples": [{"index": i, "camera": {
        "camera_location": p["location"], "camera_rotation": p["rotation"]}}
        for i, p in enumerate(locations)]}
    camera = replay.get_render_camera_model(controls, synthetic_path)
    frames = 2000 + 8 * (args.startup_frames + len(locations) * len(levels) * args.max_settle_captures * 2)
    frames += 8 * args.diagnostic_native_frames
    if args.diagnostic_interactive_sweep:
        frames += 8 * 23 * 8 * args.static_samples
    config = replay.build_config(controls, synthetic_path, max_width, max_height, frames)
    output.mkdir(parents=True)
    (output / "calibration").mkdir()
    (output / "calibration/rig.json").write_bytes((Path(args.rig_dir) / "calibration/rig.json").read_bytes())
    (output / "pose_manifest.json").write_bytes(pose_bytes)
    accepted_preflight_artifact = None
    recomputed_preflight_chart = None
    if args.stage == "full":
        packaged_preflight = output / "accepted_preflight_manifest.json"
        packaged_preflight.write_bytes(Path(args.preflight_artifact).read_bytes())
        accepted_preflight_artifact = {"path": packaged_preflight.name,
            "sha256": stereo.sha256_file(packaged_preflight)}
        accepted_chart_dir = output / "accepted_preflight_chart_evidence"
        accepted_chart_dir.mkdir()
        for eye, files in preflight["asymmetric_chart"].get("artifacts", {}).items():
            for filename, expected_sha in files.items():
                source = Path(args.preflight_artifact).parent / "chart_evidence" / filename
                destination = accepted_chart_dir / filename
                shutil.copy2(source, destination)
                if stereo.sha256_file(destination) != expected_sha:
                    raise ValueError(f"Preflight chart evidence hash mismatch: {eye}/{filename}")
        originals = {}
        for eye, files in preflight["asymmetric_chart"]["artifacts"].items():
            renderer_names = [name for name in files if "renderer_rgba_fp16" in name]
            if len(renderer_names) != 1:
                raise ValueError(f"Preflight lacks one renderer original for {eye}")
            originals[eye] = np.load(accepted_chart_dir / renderer_names[0], allow_pickle=False)
        recomputed_preflight_chart = chart.assess(originals, calibration, warps)
    manifest = {"contract_version": stereo.VERSION, "status": "in_progress", "stage": args.stage,
        "dataset_name": args.dataset_name, "locations": locations, "light_levels_percent": list(levels),
        "light_policy": {"one_physical_light": True, "position": "midpoint of actual camera centers",
                         "axis": "parallel to left optical axis", "full_cone_degrees": 60,
                         "inner_half_angle_degrees": 26, "outer_half_angle_degrees": 30,
                         "candela_at_100_percent": 3400, "step_candela": 340,
                         "photometric_basis": "user-provided 3400 lux at 1 m on axis interpreted as 3400 cd",
                         "ambient_scene_light_scale": .1},
        "exposure_policy": {"exposure_us": list(stereo.EXPOSURES_US), "gain_db": 12,
                            "codes_per_linear_unit_at_4000us": 4096,
                            "auto_exposure": False, "normalization": None, "noise": None},
        "calibration": calibration, "pose_manifest_sha256": hashlib.sha256(pose_bytes).hexdigest(),
        "config_sha256": config_sha, "capture_binary_sha256": capture_binary_sha,
        "resolved_capture_policy": resolved_policy,
        "resolved_capture_policy_sha256": resolved_policy_sha,
        "accepted_preflight": accepted_preflight,
        "accepted_preflight_artifact": accepted_preflight_artifact,
        "recomputed_preflight_chart": recomputed_preflight_chart,
        "warps": {eye: {k: v for k, v in warp.items() if k not in ("map_x", "map_y", "K")} |
                         {"K": warp["K"].tolist(),
                          "projection_matrix": stereo.unreal_projection_matrix(warp["K"], warp["width"], warp["height"]).tolist()}
                  for eye, warp in warps.items()},
        "parents": [], "geometry_evidence": {"projection_applied_verified": False,
            "asymmetric_chart_verified": False,
            "calibrated_transforms_applied_verified": False, "records": []},
        "freeze_evidence": {"verified": False, "world_times": [], "pixel_stability": {}},
        "residual_lighting_evidence": {"pass": False, "records": []},
        "convergence_evidence": [], "repeat_evidence": [], "texture_warmup_evidence": [],
        "limitations": ["Synthetic renderer-derived RGGB, not native FLIR RAW",
                        "Measured geometric calibration; no calibrated FLIR radiometric sensitivity claim",
                        "No invented noise, hardware chunks, Ouster or ZED data",
                        "Semantic location labels require visual acceptance in real-RHI preflight"]}
    _write(output / "manifest.json", manifest)
    spear.configure_system(config=config)
    instance = spear.Instance(config=config)
    game = instance.get_game()
    sensors, components, descs, flashlight = {}, {}, {}, None
    try:
        with instance.begin_frame():
            pc = replay.flashlight_live.get_player_controller(game=game)
            pawn = pc.K2_GetPawn()
            manifest["main_view_render_controls"] = replay.flashlight_live.apply_live_runtime_render_config(
                game=game, player_controller=pc, args=controls)
            manifest['offline_lumen_quality_readback'] = {}
            # The interactive handler must own both applying and restoring its
            # settings. Do not pre-apply them in the qualification harness.
            for name, value in ({} if args.diagnostic_interactive_sweep else resolved_policy['offline_lumen_cvars']).items():
                if not replay.flashlight_live.try_execute_console_command(game=game, player_controller=pc,
                        command=f'{name} {value}'):
                    raise ValueError(f'Failed to set offline Lumen quality: {name}')
                read = replay.flashlight_live.try_read_console_variable_int(game, name)
                if not read.get('readback_ok') or read.get('value') != value:
                    raise ValueError(f'Offline Lumen quality readback failed: {read}')
                manifest['offline_lumen_quality_readback'][name] = read
            live = game.rendering_service.get_current_viewport_desc(only_get_pose=False)
            volumes = list(live.get("post_process_volumes", []))
            manifest["scene_light_scaling"] = replay.flashlight_live.scale_scene_light_intensities(game=game, intensity_scale=.1)
            if args.sewer_decal_fallback:
                manifest["runtime_decal_fallback"] = lumen.apply_sewer_decal_fallback(game)
            rig_pose = stereo.stereo_eye_poses({"location": locations[0]["location"],
                                                "rotation": locations[0]["rotation"]}, calibration)
            for eye in ("left", "right"):
                warp, pose = warps[eye], rig_pose[eye]
                desc = _desc(pose, warp["width"], warp["height"], volumes)
                sensor, component_descs, camera_components = orbit.setup_camera_sensor(
                    game, warp["width"], warp["height"], desc, production_raw=True,
                    component_descs_override=[orbit.PRODUCTION_RAW_CAPTURE_COMPONENT_DESCS[0]],
                    stable_name=f"Debug/SewerStereo{eye.title()}")
                camera_components[0].ConfigureLumenRawLinearCapture()
                _configure_projection(camera_components[0], warp)
                sensors[eye], descs[eye], components[eye] = sensor, component_descs, camera_components[0]
            # Start dark. Persistent Lumen baselines must exist before the
            # first beacon-on frame in this process.
            command = orbit.LightCommand(True, 0., 0., 0.)
            flashlight, spot = orbit.spawn_flashlight(game=game, location=rig_pose["light"]["location"],
                rotation=rig_pose["light"]["rotation"], args=controls, command=command,
                stable_name="Debug/SewerStereoMidpointBeacon")
        with instance.end_frame(single_step=True):
            pass

        session = capture_session.StereoCaptureSession.attach(instance, game, calibration, controls,
            warps, sensors, components, descs, flashlight, spot, volumes)

        def position_and_capture(location, power, save=True, require_paused=True):
            nonlocal command
            linear, record, rendered = session.capture(location, power, require_paused)
            command = session.command
            if save:
                manifest["geometry_evidence"]["records"].append(record)
                manifest["freeze_evidence"]["world_times"].append(record["world_times"])
            return linear, record, rendered

        # Let texture/Lumen state converge before freezing simulation time.
        first = locations[0]
        def warmup(location):
            # Main viewport drives texture streaming. Its temporary light pose
            # is restored to the calibrated midpoint by position_and_capture.
            desc = _desc(location, max_width, max_height, volumes)
            print(f"Texture warmup: {location['id']}", flush=True)
            replay.run_live_viewport_warmup(instance, pawn, pc, desc, flashlight,
                                            spot, command, args.main_view_warmup_frames)
            manifest['texture_warmup_evidence'].append({
                'location': location['id'], 'frames': args.main_view_warmup_frames,
                'method': 'main viewport moved to calibrated left pose'})

        def settled(location, power):
            print(f"Converging {location['id']} at {power}%", flush=True)
            def progress(count, comparisons):
                if count % 10 == 0:
                    measurements = [m for pair in comparisons for m in pair.values()]
                    print(f"  capture {count}/{args.max_settle_captures}: "
                          f"max relative MAE={max(m['relative_mean_change'] for m in measurements):.6f}, "
                          f"max p99 ratio={max(m['p99_delta_over_p99_signal'] for m in measurements):.6f}",flush=True)
            try:
                result = quality.converge(lambda: position_and_capture(location, power, save=False), resolved_policy, progress)
            except quality.ConvergenceError as exc:
                failure_dir = output / 'failed_convergence'
                failure_dir.mkdir(exist_ok=True)
                for i, frame in enumerate(exc.window):
                    for eye in ('left', 'right'):
                        np.save(failure_dir / f'{i}_{eye}_warped.npy', np.asarray(frame[0][eye], dtype='<f2'), allow_pickle=False)
                        np.save(failure_dir / f'{i}_{eye}_renderer.npy', np.asarray(frame[2][eye], dtype='<f2'), allow_pickle=False)
                _write(failure_dir / 'evidence.json', dict(location=location['id'], power_percent=power,
                    comparisons=exc.measurements, runtime_records=[f[1] for f in exc.window]))
                raise
            print(f"Converged after {result[1]['captures']} captures", flush=True)
            return result

        warmup(first)
        if args.diagnostic_interactive_sweep:
            from interactive_static_sweep import StaticSweepController
            handler_args = argparse.Namespace(**vars(controls))
            handler_args.static_sweep_dir = str(output/'interactive')
            handler_args.static_rig_dir = args.rig_dir
            handler_args.static_samples = args.static_samples
            handler_args.static_offline_quality = args.temporal_ao_quality
            handler_args.sewer_decal_fallback = args.sewer_decal_fallback
            handler_args.runtime_decal_fallback_evidence = manifest.get('runtime_decal_fallback', [])
            before = {}
            with instance.begin_frame():
                # Match normal 50% beacon teleoperation. Restoring an already
                # dark light would not exercise the user-facing transition.
                spot.SetIntensity(NewIntensity=1700.)
                spot.SetVisibility(bNewVisibility=True, bPropagateToChildren=True)
                for name in resolved_policy['offline_lumen_cvars']:
                    before[name] = replay.flashlight_live.try_read_console_variable_int(game, name)
                prior_light = dict(intensity=spot.get_property_value('Intensity', as_value=True),
                                   visible=spot.get_property_value('bVisible', as_value=True))
            with instance.end_frame(single_step=True):
                pass
            handler = StaticSweepController(instance, game, handler_args, config, spot)
            result = handler.capture(dict(camera_location=first['location'], camera_rotation=first['rotation']))
            with instance.begin_frame():
                after = {name: replay.flashlight_live.try_read_console_variable_int(game, name) for name in before}
                restored_light = dict(intensity=spot.get_property_value('Intensity', as_value=True),
                                      visible=spot.get_property_value('bVisible', as_value=True))
                paused = components['left'].GetRuntimeCaptureWorldPaused()
            with instance.end_frame(single_step=False):
                pass
            if (any(not r.get('readback_ok') for r in [*before.values(), *after.values()])
                    or before != after or prior_light != restored_light or paused is not False):
                raise ValueError('Interactive static sweep did not restore live state')
            manifest.update(status='diagnostic_interactive_sweep_complete', dataset_accepted=False,
                interactive_sweep=str(result.relative_to(output)), physical_controller_test=False,
                restore_evidence=dict(settings_before=before, settings_after=after,
                    light_before=prior_light, light_after=restored_light, world_paused=paused))
            _write(output/'manifest.json', manifest)
            return output
        for _ in range(args.startup_frames):
            position_and_capture(first, 0, save=False, require_paused=False)
        with instance.begin_frame():
            components["left"].SetCaptureWorldPaused(Paused=True)
        with instance.end_frame(single_step=True):
            paused_read = orbit.read_runtime_method(
                components["right"], ("GetRuntimeCaptureWorldPaused",))
        if paused_read.get("actual") is not True:
            raise ValueError("World pause did not verify")

        if args.diagnostic_native_frames:
            import static_sampling_diagnostics as sampling
            sampling.capture_series(lambda:position_and_capture(first,0,save=False),
                output/'native_samples',args.diagnostic_native_frames,resolved_policy)
            manifest['status'] = 'diagnostic_samples_complete'
            manifest['dataset_accepted'] = False
            _write(output/'manifest.json',manifest)
            return output

        # Establish every location's uncontaminated reference before any
        # beacon-on capture (including chart and stability probes).
        initial_off = {}
        for location in locations:
            warmup(location)
            window, _ = settled(location, 0)
            off_linear, _, off_original = window[-1]
            initial_off[location["id"]] = (off_linear, off_original)

        # Real-renderer geometry acceptance uses transient runtime-only
        # fiducials. It is deliberately distinct from numerical projection
        # tests and from the power-subset scene preflight.
        if args.stage == "chart-preflight":
            chart_location = next(item for item in locations if item["id"] == "larger-chamber")
            with instance.begin_frame():
                chart_actors = chart.spawn_chart(game, {"location": chart_location["location"],
                                                         "rotation": chart_location["rotation"]})
            with instance.end_frame(single_step=True):
                pass
            for _ in range(args.lumen_settle_captures - 1):
                position_and_capture(chart_location, 50, save=False)
            _, _, originals = position_and_capture(chart_location, 50, save=False)
            chart_dir = output / "chart_evidence"
            chart_dir.mkdir()
            chart_artifacts = {}
            for eye in ("left", "right"):
                original_path = chart_dir / f"{eye}_renderer_rgba_fp16.npy"
                warped_path = chart_dir / f"{eye}_warped_rgb_fp16.npy"
                raw_path = chart_dir / f"{eye}_rggb_uint16.npy"
                np.save(original_path, np.asarray(originals[eye], dtype="<f2"), allow_pickle=False)
                warped = stereo.warp_linear_rgb(originals[eye], warps[eye]).astype("<f2")
                np.save(warped_path, warped, allow_pickle=False)
                np.save(raw_path, stereo.rggb_from_linear(
                    warped, stereo.REFERENCE_EXPOSURE_US), allow_pickle=False)
                chart_artifacts[eye] = {
                    path.name: stereo.sha256_file(path)
                    for path in (original_path, warped_path, raw_path)}
            manifest["asymmetric_chart"] = chart.assess(originals, calibration, warps)
            manifest["asymmetric_chart"]["artifacts"] = chart_artifacts
            manifest["geometry_evidence"]["asymmetric_chart_verified"] = True
            with instance.begin_frame():
                for actor in chart_actors:
                    game.unreal_service.destroy_actor(actor=actor, should_modify_level=False)
            with instance.end_frame(single_step=True):
                pass

        evidence_dir = output / "gate_evidence"
        evidence_dir.mkdir()
        def save_gate_pair(label, warped_by_eye, original_by_eye):
            result = {}
            for eye in ("left", "right"):
                original_path = evidence_dir / f"{label}_{eye}_renderer_rgba_fp16.npy"
                warped_path = evidence_dir / f"{label}_{eye}_warped_rgb_fp16.npy"
                np.save(original_path, np.asarray(original_by_eye[eye], dtype="<f2"), allow_pickle=False)
                np.save(warped_path, np.asarray(warped_by_eye[eye], dtype="<f2"), allow_pickle=False)
                result[eye] = {"renderer_original": str(original_path.relative_to(output)),
                    "renderer_original_sha256": stereo.sha256_file(original_path),
                    "warped": str(warped_path.relative_to(output)),
                    "warped_sha256": stereo.sha256_file(warped_path)}
            return result

        def accepted_state(location, power, sweep):
            window, measurement = settled(location, power)
            artifacts = {str(i): save_gate_pair(
                f"{location['id']}_{sweep}_{power}_{i}", frame[0], frame[2])
                for i, frame in enumerate(window)}
            manifest['convergence_evidence'].append(dict(
                location=location['id'], power_percent=power, sweep=sweep,
                artifacts=artifacts, runtime_records=[frame[1] for frame in window], **measurement))
            return window[-1]
        # Fixed-light repeated captures while paused gate material/render-time
        # stability while still allowing render-history convergence.
        stable_window, _ = settled(first, 50)
        stable_a, _, stable_a_original = stable_window[-2]
        stable_b, _, stable_b_original = stable_window[-1]
        stable_artifacts = {
            "a": save_gate_pair("fixed_light_a", stable_a, stable_a_original),
            "b": save_gate_pair("fixed_light_b", stable_b, stable_b_original)}
        stability = {}
        for eye in ("left", "right"):
            # Acceptance must be computed from the exact durable Float16
            # representation that the independent audit will reload.
            stable_a_eye = np.asarray(stable_a[eye], dtype="<f2").astype(np.float32)
            stable_b_eye = np.asarray(stable_b[eye], dtype="<f2").astype(np.float32)
            absolute = float(np.mean(np.abs(stable_b_eye - stable_a_eye)))
            relative = absolute / max(float(np.mean(np.abs(stable_a_eye))), 1.e-6)
            delta = np.abs(stable_b_eye - stable_a_eye)
            p99_signal = max(float(np.percentile(np.abs(stable_a_eye), 99)), 1.e-6)
            p99 = float(np.percentile(delta, 99)) / p99_signal
            changed_fraction = float(np.mean(delta > .01 * p99_signal))
            stability[eye] = {"absolute_mean_change": absolute, "relative_mean_change": relative,
                              "p99_delta_over_p99_signal": p99,
                              "changed_fraction_above_1_percent_p99_signal": changed_fraction,
                              "pass": absolute <= args.pixel_stability_absolute_threshold and
                                      relative <= args.pixel_stability_relative_threshold and
                                      p99 <= args.pixel_stability_p99_threshold and
                                      changed_fraction <= args.pixel_stability_changed_fraction_threshold}
        manifest["freeze_evidence"]["pixel_stability"] = {
            "measurements": stability, "artifacts": stable_artifacts}

        for location in locations:
            warmup(location)
            # Establish a saved off-reference before beacon-on, then measure
            # the full on->off transition against that same reference.
            off_reference, off_reference_original = initial_off[location["id"]]
            gate_artifacts = {"off_reference": save_gate_pair(
                f"{location['id']}_off_reference", off_reference, off_reference_original)}
            on_window, _ = settled(location, 100)
            on_frame, _, on_original = on_window[-1]
            gate_artifacts["beacon_on"] = save_gate_pair(
                f"{location['id']}_beacon_on", on_frame, on_original)
            off_window, _ = settled(location, 0)
            transition = []
            for index, (off_frame, _, off_original) in enumerate(off_window):
                transition.append(off_frame)
                gate_artifacts[f"off_transition_{index}"] = save_gate_pair(
                    f"{location['id']}_off_transition_{index}", off_frame, off_original)
            residual_by_eye = {}
            absolute_by_eye = {}
            dark_by_eye = {}
            for eye in ("left", "right"):
                off_eye = np.asarray(off_reference[eye], dtype="<f2").astype(np.float32)
                settled_eye = np.asarray(transition[-1][eye], dtype="<f2").astype(np.float32)
                on_eye = np.asarray(on_frame[eye], dtype="<f2").astype(np.float32)
                absolute_by_eye[eye] = float(np.mean(np.abs(settled_eye - off_eye)))
                denom = max(float(np.mean(np.abs(on_eye - off_eye))), 1.e-6)
                residual_by_eye[eye] = absolute_by_eye[eye] / denom
                dark_by_eye[eye] = absolute_by_eye[eye] / max(float(np.mean(np.abs(off_eye))), 1.e-6)
            residual_record = {"location": location["id"],
                "sequence": "saved off-reference -> beacon-on -> beacon-off convergence",
                "residual_fraction_of_beacon_signal_by_eye": residual_by_eye,
                "absolute_mean_error_by_eye": absolute_by_eye,
                "dark_relative_error_by_eye": dark_by_eye,
                "relative_threshold": args.residual_threshold,
                "absolute_threshold": args.residual_absolute_threshold,
                "artifacts": gate_artifacts,
                "pass": max(residual_by_eye.values()) <= args.residual_threshold and
                        max(absolute_by_eye.values()) <= args.residual_absolute_threshold and
                        max(dark_by_eye.values()) <= args.dark_relative_threshold}
            manifest["residual_lighting_evidence"]["records"].append(residual_record)
            if not residual_record['pass']:
                raise ValueError(f"Dark reference did not recover at {location['id']}: {dark_by_eye}")
            ascending = {}
            for power in sorted(levels):
                linear, record, rendered = accepted_state(location, power, 'ascending')
                manifest['geometry_evidence']['records'].append(record)
                manifest['freeze_evidence']['world_times'].append(record['world_times'])
                ascending[power] = {}
                for eye in ("left", "right"):
                    provenance = dict(record, eye=eye,
                        dataset_name=f"{args.dataset_name}_{location['id']}",
                        capture_runtime_evidence=record["capture_runtime_evidence"][eye])
                    exported = stereo.export_parent(
                        output, args.dataset_name, location["id"], power, eye, linear[eye], provenance,
                        rendered[eye], warps[eye])
                    exported["capture_provenance"] = provenance
                    manifest["parents"].append(exported)
                    ascending[power][eye] = exported['parent']
                _write(output / "manifest.json", manifest)
            for power in sorted(levels, reverse=True):
                linear, _, rendered = accepted_state(location, power, 'descending')
                errors = {}
                for eye in ('left', 'right'):
                    reference = np.load(output / ascending[power][eye], allow_pickle=False)
                    errors[eye] = quality.metrics(reference, linear[eye])
                    if (errors[eye]['relative_mean_change'] > args.repeat_relative_threshold or
                            errors[eye]['absolute_mean_change'] > args.residual_absolute_threshold):
                        raise ValueError(f"Sweep order changes pixels at {location['id']}/{power}/{eye}: {errors[eye]}")
                    if power == 0:
                        dark = quality.metrics(off_reference[eye], linear[eye])
                        if dark['relative_mean_change'] > args.dark_relative_threshold:
                            raise ValueError(f"Final dark reference drift at {location['id']}/{eye}: {dark}")
                manifest['repeat_evidence'].append(dict(location=location['id'], power_percent=power,
                    measurements=errors, artifacts=save_gate_pair(
                        f"{location['id']}_repeat_{power}", linear, rendered)))
                _write(output / 'manifest.json', manifest)
        times = [float(item[e]["actual"]) for item in manifest["freeze_evidence"]["world_times"] for e in ("left", "right")]
        manifest["freeze_evidence"]["verified"] = (bool(times) and max(times) - min(times) <= 1.e-6 and
            all(item["pass"] for item in manifest["freeze_evidence"]["pixel_stability"]["measurements"].values()))
        manifest["residual_lighting_evidence"]["pass"] = all(
            item["pass"] for item in manifest["residual_lighting_evidence"]["records"])
        manifest["geometry_evidence"]["projection_applied_verified"] = (
            manifest["geometry_evidence"]["asymmetric_chart_verified"] and all(
            rec["projection_runtime"][eye]["actual"] is True and
            len(rec["effective_projection"][eye]["matrix"]) == 4
            for rec in manifest["geometry_evidence"]["records"] for eye in ("left", "right")))
        manifest["geometry_evidence"]["calibrated_transforms_applied_verified"] = all(
            rec["rig_pose"]["baseline_m"] > .16 and
            all(rec["transform_deltas"][eye][axis] == "pass" for eye in ("left", "right")
                for axis in ("translation_verdict", "rotation_verdict")) and
            all(rec["light_transform_delta"][axis] == "pass"
                for axis in ("translation_verdict", "rotation_verdict"))
            for rec in manifest["geometry_evidence"]["records"])
        if not manifest["freeze_evidence"]["verified"] or not manifest["residual_lighting_evidence"]["pass"]:
            raise ValueError("Freeze/residual lighting acceptance gate failed")
        if args.stage == "chart-preflight":
            manifest["preflight_binding"] = {
                "calibration_sha256": calibration["source_sha256"],
                "pose_manifest_sha256": manifest["pose_manifest_sha256"],
                "config_sha256": config_sha, "capture_binary_sha256": capture_binary_sha,
                "resolved_capture_policy_sha256": resolved_policy_sha}
            manifest["preflight_binding"]["binding_sha256"] = stereo.preflight_binding_sha256(
                calibration["source_sha256"], manifest["pose_manifest_sha256"], config_sha,
                capture_binary_sha, resolved_policy_sha)
        if args.stage == "full":
            manifest["asymmetric_chart"] = recomputed_preflight_chart
            manifest["asymmetric_chart"]["artifacts"] = preflight["asymmetric_chart"]["artifacts"]
            manifest["geometry_evidence"]["asymmetric_chart_verified"] = True
            manifest["geometry_evidence"]["projection_applied_verified"] = all(
                rec["projection_runtime"][eye]["actual"] is True and
                len(rec["effective_projection"][eye]["matrix"]) == 4
                for rec in manifest["geometry_evidence"]["records"]
                for eye in ("left", "right"))
        manifest["status"] = "complete" if args.stage == "full" else "preflight_complete"
        quality.require_frozen(manifest)
        stereo.audit_quality_evidence(output, manifest)
        _write(output / "manifest.json", manifest)
        if args.stage == "full":
            _write(output / "audit.json", stereo.audit_dataset(output))
        stereo.write_browser(output)
    except BaseException as exc:
        manifest["status"] = "failed"
        manifest["error"] = repr(exc)
        _write(output / "manifest.json", manifest)
        raise
    finally:
        # Both eyes and the single midpoint light are one lifecycle; close the
        # instance only after every shared-transaction member is released.
        try:
            with instance.begin_frame():
                pass
            with instance.end_frame(single_step=False):
                for component in components.values():
                    try:
                        component.terminate_sp_funcs()
                        component.Terminate()
                    except Exception:
                        pass
                for sensor in sensors.values():
                    try:
                        game.unreal_service.destroy_actor(actor=sensor)
                    except Exception:
                        pass
                if flashlight is not None:
                    try:
                        game.unreal_service.destroy_actor(actor=flashlight)
                    except Exception:
                        pass
        finally:
            instance.close()


if __name__ == "__main__":
    run(parse_args())
