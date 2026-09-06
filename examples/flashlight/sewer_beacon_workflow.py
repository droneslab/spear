#!/usr/bin/env python3
"""Plan, inspect, and validate the mono Sewer 60-degree beacon workflow.

This module deliberately sits above ``render_recorded_path``.  The renderer's
accepted scene-linear synthetic Bayer backend remains the only production RAW
writer; this code adds the fixed 1920x1280/k=1 contract and calibration gates.
It never treats a display preview as RAW acceptance evidence.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import html
import json
import math
import os
from pathlib import Path
import subprocess
import sys

import numpy as np

import camera_calibration


SCHEMA_VERSION = "1.0.0"
DOCUMENT_TYPE = "sewer_beacon_workflow"
WIDTH = 1920
HEIGHT = 1280
HFOV_DEGREES = 63.0
OUTER_HALF_ANGLE_DEGREES = 30.0
APPROVED_INNER_HALF_ANGLE_DEGREES = 26.0
INNER_SWEEP_DEGREES = (29.0, 28.0, 27.0, 26.0)
CALIBRATION_ATTENUATION_RADIUS_CM = 825.0
CALIBRATION_TARGET_WIDTH_CM = 1400.0
CALIBRATION_TARGET_HEIGHT_CM = 1000.0
CALIBRATION_TARGET_MESH = "/Engine/BasicShapes/Cube.Cube"
CALIBRATION_TARGET_MATERIAL = "/Engine/BasicShapes/BasicShapeMaterial.BasicShapeMaterial"
DEFAULT_CONFIG = Path(__file__).with_name("sewer_beacon_workflow.json")
RAW_FORMAT_TRUTH = "renderer_scene_color_hdr_then_rggb_sample"
DISPLAY_ACCEPTANCE_DOMAIN = "simulated_auto_exposed_tone_mapped_bgr8_display_only"
LOCAL_TRANSITION_CONTRACT = "spear.local_cone_transition.v2"
MATRIX_CONTRACT = "spear.sewer_planar_matrix.v3"
PLANAR_METRICS_CONTRACT = "spear.planar_beacon_metrics.v2"
PLANAR_MEASUREMENT_DOMAIN = (
    "quantized_synthetic_rggb16le_code_delta_divided_by_fixed_gain")
FOOTPRINT_VISIBILITY_CONTRACT = "spear.planar_footprint_visibility.v2"


class WorkflowValidationError(ValueError):
    pass


def _number(value, label, *, minimum=None, maximum=None):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise WorkflowValidationError(f"{label} must be a number")
    value = float(value)
    if not math.isfinite(value):
        raise WorkflowValidationError(f"{label} must be finite")
    if minimum is not None and value < minimum:
        raise WorkflowValidationError(f"{label} must be >= {minimum}")
    if maximum is not None and value > maximum:
        raise WorkflowValidationError(f"{label} must be <= {maximum}")
    return value


def _object(value, label):
    if not isinstance(value, dict):
        raise WorkflowValidationError(f"{label} must be an object")
    return value


def load_config(path=DEFAULT_CONFIG):
    with open(path, "r", encoding="utf-8") as stream:
        return validate_config(json.load(stream))


def validate_config(document):
    """Return a normalized copy after enforcing non-negotiable capture truth."""
    config = copy.deepcopy(_object(document, "workflow"))
    if config.get("schema_version") != SCHEMA_VERSION:
        raise WorkflowValidationError("schema_version must be 1.0.0")
    if config.get("document_type") != DOCUMENT_TYPE:
        raise WorkflowValidationError(f"document_type must be {DOCUMENT_TYPE}")

    camera = _object(config.get("camera"), "camera")
    expected_camera = {
        "mode": "mono", "width": WIDTH, "height": HEIGHT,
        "pixel_aspect_ratio": 1.0, "preserve_hfov_degrees": HFOV_DEGREES,
        "projection": "unreal_symmetric_perspective_constrained_aspect",
    }
    for key, expected in expected_camera.items():
        if camera.get(key) != expected:
            raise WorkflowValidationError(f"camera.{key} must be {expected!r}")
    model = camera_calibration.resolve_square_pixel_horizontal_fov_model(
        width=WIDTH, height=HEIGHT, horizontal_fov_degrees=HFOV_DEGREES)
    declared_vfov = _number(
        camera.get("effective_vfov_degrees"), "camera.effective_vfov_degrees")
    if not math.isclose(
            declared_vfov, model["effective_vfov_degrees"], abs_tol=1.0e-9):
        raise WorkflowValidationError(
            "camera.effective_vfov_degrees must truthfully derive from 63-degree "
            "HFOV and the 3:2 square-pixel raster")
    camera["resolved_model"] = model

    beacon = _object(config.get("beacon"), "beacon")
    if beacon.get("profile") != "clid_collection_60_full":
        raise WorkflowValidationError(
            "beacon.profile must be the approved clid_collection_60_full production profile")
    if _number(beacon.get("outer_half_angle_degrees"), "beacon.outer_half_angle_degrees") != 30.0:
        raise WorkflowValidationError("beacon outer support must remain exactly 30 degrees half-angle")
    if _number(beacon.get("outer_full_angle_degrees"), "beacon.outer_full_angle_degrees") != 60.0:
        raise WorkflowValidationError("beacon outer support must remain exactly 60 degrees full-angle")
    if _number(beacon.get("baseline_inner_half_angle_degrees"), "beacon.baseline_inner_half_angle_degrees") != 29.0:
        raise WorkflowValidationError("beacon baseline inner half-angle must be 29 degrees")
    sweep = beacon.get("inner_half_angle_sweep_degrees")
    if not isinstance(sweep, list) or tuple(float(item) for item in sweep) != INNER_SWEEP_DEGREES:
        raise WorkflowValidationError("beacon inner sweep must be exactly [29, 28, 27, 26]")
    if any(not 0.0 <= float(item) < 30.0 for item in sweep):
        raise WorkflowValidationError("all inner sweep values must remain inside 30-degree support")
    if _number(
            beacon.get("selected_inner_half_angle_degrees"),
            "beacon.selected_inner_half_angle_degrees") != APPROVED_INNER_HALF_ANGLE_DEGREES:
        raise WorkflowValidationError(
            "beacon selected inner half-angle must be the approved 26 degrees")
    approved = _object(beacon.get("approved_selection"), "beacon.approved_selection")
    approved_expected = {
        "contract_version": MATRIX_CONTRACT,
        "verdict": "pass",
        "selected_inner_half_angle_degrees": APPROVED_INNER_HALF_ANGLE_DEGREES,
        "mean_local_transition_width_10_90_degrees": 2.561945533956589,
        "distance_width_spread_degrees": 0.0064294508902946745,
    }
    for key, expected in approved_expected.items():
        if approved.get(key) != expected:
            raise WorkflowValidationError(
                f"beacon.approved_selection.{key} must be {expected!r}")
    light_function = _object(beacon.get("radial_light_function"), "beacon.radial_light_function")
    if light_function.get("outer_support_half_angle_degrees") != 30.0:
        raise WorkflowValidationError("radial light function may not change outer support")
    if _number(beacon.get("reference_intensity"), "beacon.reference_intensity") != 1500.0:
        raise WorkflowValidationError("beacon production reference intensity must be 1500")

    calibration = _object(config.get("calibration"), "calibration")
    if calibration.get("profile") != "clid_planar_calibration_60_full":
        raise WorkflowValidationError("calibration.profile must use the low-intensity planar profile")
    calibration_intensity = _number(
        calibration.get("reference_intensity"), "calibration.reference_intensity", minimum=0.0)
    if calibration_intensity > 250.0:
        raise WorkflowValidationError("calibration intensity must be no greater than 250")
    distances = calibration.get("distances_cm")
    if (not isinstance(distances, list) or len(distances) < 2
            or any(_number(item, "calibration distance", minimum=1.0) <= 0 for item in distances)):
        raise WorkflowValidationError("calibration requires at least two positive known distances")
    for required_true in ("paired_beacon_off_on", "fixed_exposure", "scene_lights_disabled",
                          "indirect_lighting_disabled", "clipped_samples_masked"):
        if calibration.get(required_true) is not True:
            raise WorkflowValidationError(f"calibration.{required_true} must be true")
    if calibration.get("measurement_domain") != "quantized_synthetic_rggb16le_code_delta":
        raise WorkflowValidationError("calibration measurement domain must identify quantized synthetic Bayer codes")
    attenuation = _number(
        calibration.get("attenuation_radius_cm"),
        "calibration.attenuation_radius_cm", minimum=1.0)
    required_attenuation = max(float(item) for item in distances) / math.cos(
        math.radians(OUTER_HALF_ANGLE_DEGREES))
    if attenuation < required_attenuation:
        raise WorkflowValidationError(
            "calibration attenuation must cover the center and 30-degree footprint edge")
    maximum_slant_fraction = _number(
        calibration.get("maximum_slant_range_fraction"),
        "calibration.maximum_slant_range_fraction", minimum=0.0, maximum=1.0)
    if required_attenuation / attenuation > maximum_slant_fraction:
        raise WorkflowValidationError(
            "calibration attenuation margin is too small for an effectively flat footprint")
    quality = _object(calibration.get("selection_quality"), "calibration.selection_quality")
    for key in ("maximum_saturation_ratio", "maximum_monotonic_upstep",
                "maximum_azimuthal_normalized_variance", "maximum_centroid_offset_fraction",
                "maximum_distance_width_spread_degrees"):
        _number(quality.get(key), f"calibration.selection_quality.{key}", minimum=0.0)
    for key in ("minimum_valid_bin_fraction",
                "minimum_radial_bin_valid_sample_fraction",
                "minimum_observable_sector_valid_sample_fraction"):
        _number(quality.get(key), f"calibration.selection_quality.{key}",
                minimum=0.0, maximum=1.0)
    for key in ("minimum_radial_bin_valid_sample_count",
                "minimum_observable_sector_valid_sample_count"):
        value = quality.get(key)
        if type(value) is not int or value < 1:
            raise WorkflowValidationError(
                f"calibration.selection_quality.{key} must be a positive integer")
    required_metrics = {
        "saturation", "centroid", "azimuthal_variance", "local_angular_crossings",
        "local_transition_width_10_90", "valid_bin_sector_coverage", "monotonicity",
        "distance_agreement", "bayer_channel_profiles", "artifact_sha256",
    }
    if not required_metrics.issubset(set(calibration.get("required_metrics", []))):
        raise WorkflowValidationError("calibration.required_metrics is incomplete")

    sequence = _object(config.get("sequence"), "sequence")
    if sequence.get("map_path") != "/Game/ASewerage/Maps/Sewerage":
        raise WorkflowValidationError("sequence.map_path must identify Sewerage")
    if sequence.get("frame_count") != 595:
        raise WorkflowValidationError("sequence.frame_count must be 595")
    if _number(sequence.get("nominal_cadence_hz"), "sequence.nominal_cadence_hz") != 10.0:
        raise WorkflowValidationError("sequence nominal cadence must be 10 Hz")
    if _number(sequence.get("source_k"), "sequence.source_k") != 1.0:
        raise WorkflowValidationError("sequence source_k must be realized k=1.0")
    if not isinstance(sequence.get("optional_k0_diagnostic_replay"), bool):
        raise WorkflowValidationError("sequence.optional_k0_diagnostic_replay must be boolean")

    raw = _object(config.get("production_raw"), "production_raw")
    raw_expected = {
        "format_truth": RAW_FORMAT_TRUTH, "encoding": "synthetic_rggb16le",
        "byte_order": "little_endian", "cfa_pattern": "RGGB",
        "cfa_origin": "top_left_R", "fixed_exposure": True,
        "per_frame_sidecars": True, "per_frame_sha256": True,
        "fail_closed": True,
    }
    for key, expected in raw_expected.items():
        if raw.get(key) != expected:
            raise WorkflowValidationError(f"production_raw.{key} must be {expected!r}")
    if config.get("display_preview", {}).get("acceptance_domain") != DISPLAY_ACCEPTANCE_DOMAIN:
        raise WorkflowValidationError("display preview must be explicitly display-only")
    stereo = _object(config.get("future_stereo_extension"), "future_stereo_extension")
    if stereo.get("implemented") is not False or not stereo.get("extension_seam"):
        raise WorkflowValidationError("future stereo seam must be declared but unimplemented")
    return config


def _path_contract(path_file, expected_count):
    path_file = Path(path_file).resolve()
    if not path_file.is_file():
        raise WorkflowValidationError(f"recorded path does not exist: {path_file}")
    sys.path.insert(0, str(Path(__file__).parent))
    import path_recording
    document = path_recording.read_recorded_path(path_file=os.fspath(path_file))
    if len(document["samples"]) != expected_count:
        raise WorkflowValidationError(
            f"recorded path must contain exactly {expected_count} poses")
    return {"realpath": os.fspath(path_file), "sha256": _sha256(path_file),
            "sample_count": expected_count}


def _script_command(config, *, path_contract, output_dir, source_k, max_frames=595):
    sequence = config["sequence"]
    beacon = config["beacon"]
    raw = config["production_raw"]
    return [
        sys.executable, str(Path(__file__).parents[2] / "editor" / "run_sewer_beacon_capture.py"),
        "--spear-config", str(Path(__file__).parents[2] / "editor" / "sewer_source_editor_config.yaml"),
        "--path-file", path_contract["realpath"], "--input-digest", path_contract["sha256"],
        "--map-path", sequence["map_path"],
        "--output-dir", os.fspath(output_dir), "--width", str(WIDTH), "--height", str(HEIGHT),
        "--camera-hfov", str(HFOV_DEGREES), "--square-pixel-preserve-hfov",
        "--effective-aspect-contract", "square_pixels_preserve_hfov_derive_vfov",
        "--fps", str(sequence["nominal_cadence_hz"]), "--max-frames", str(max_frames),
        "--flashlight-profile", beacon["profile"],
        "--inner-cone-angle", str(beacon["selected_inner_half_angle_degrees"]),
        "--outer-cone-angle", str(OUTER_HALF_ANGLE_DEGREES),
        "--source-k", str(source_k), "--calibrated-reference-intensity", str(beacon["reference_intensity"]),
        "--rgb-format", "bayer_rggb16le", "--rgb-capture-source", "scene-capture",
        "--format-truth", raw["format_truth"], "--synthetic-bayer-fixed-global-gain",
        str(raw["fixed_global_gain"]), "--disable-auto-exposure", "--disable-render-history",
        "--enable-flashlight" if source_k > 0 else "--disable-flashlight",
    ]


def build_capture_commands(config, path_file, output_dir, include_k0=False):
    """Build source-editor commands without launching Unreal."""
    config = validate_config(config)
    path_contract = _path_contract(path_file, 595)
    commands = {"k1_production": _script_command(
        config, path_contract=path_contract, output_dir=Path(output_dir) / "k1",
        source_k=1.0)}
    if include_k0:
        commands["k0_diagnostic"] = _script_command(
            config, path_contract=path_contract, output_dir=Path(output_dir) / "k0_diagnostic",
            source_k=0.0)
    return commands


def build_calibration_commands(config, path_file, output_dir):
    """Build the complete distance/inner-angle/off-on calibration matrix."""
    config = validate_config(config)
    path_contract = _path_contract(path_file, 1)
    commands = {}
    runner = Path(__file__).parents[2] / "editor" / "run_sewer_beacon_calibration.py"
    spear_config = Path(__file__).parents[2] / "editor" / "sewer_source_editor_config.yaml"
    output_dir = Path(output_dir).resolve()
    pairs = {}
    for distance in config["calibration"]["distances_cm"]:
        for inner in config["beacon"]["inner_half_angle_sweep_degrees"]:
            for state, source_k in (("off", 0.0), ("on", 1.0)):
                identity = f"d{int(distance)}_inner{int(inner)}_{state}"
                pair_identity = f"d{int(distance)}_inner{int(inner)}"
                capture_identity = f"{pair_identity}_{state}"
                intensity = config["calibration"]["reference_intensity"] * source_k
                capture_output = output_dir / identity
                commands[identity] = [
                    sys.executable, os.fspath(runner), "--spear-config", os.fspath(spear_config),
                    "--path-file", path_contract["realpath"], "--input-digest", path_contract["sha256"],
                    "--map-path", config["sequence"]["map_path"],
                    "--output-dir", os.fspath(capture_output),
                    "--width", str(WIDTH), "--height", str(HEIGHT), "--camera-hfov", str(HFOV_DEGREES),
                    "--square-pixel-preserve-hfov", "--effective-aspect-contract",
                    "square_pixels_preserve_hfov_derive_vfov",
                    "--max-frames", "1", "--fps", "10.0",
                    "--flashlight-profile", config["calibration"]["profile"],
                    "--attenuation-radius", str(config["calibration"]["attenuation_radius_cm"]),
                    "--inner-cone-angle", str(inner), "--outer-cone-angle", "30.0",
                    "--intensity", str(intensity), "--indirect-lighting-intensity", "0.0",
                    "--source-k", str(source_k), "--calibrated-reference-intensity",
                    str(config["calibration"]["reference_intensity"]),
                    "--sequence-run-id", pair_identity, "--condition-id", capture_identity,
                    "--source-state", state, "--exposure-contract-intent", "fixed_manual",
                    "--attempt-nonce", capture_identity,
                    "--rgb-format", "bayer_rggb16le", "--rgb-capture-source", "scene-capture",
                    "--format-truth", RAW_FORMAT_TRUTH, "--synthetic-bayer-fixed-global-gain",
                    str(config["production_raw"]["fixed_global_gain"]),
                    "--disable-auto-exposure", "--disable-render-history", "--disable-scene-lights",
                    "--enable-flashlight" if source_k > 0 else "--disable-flashlight",
                    "--planar-calibration-target",
                    "--planar-target-distance-cm", str(distance),
                    "--planar-target-width-cm", str(CALIBRATION_TARGET_WIDTH_CM),
                    "--planar-target-height-cm", str(CALIBRATION_TARGET_HEIGHT_CM),
                    "--planar-target-thickness-cm", "1.0",
                ]
                pair = pairs.setdefault(pair_identity, {
                    "distance_cm": float(distance), "inner_half_angle_degrees": float(inner),
                    "outer_half_angle_degrees": OUTER_HALF_ANGLE_DEGREES,
                    "attenuation_radius_cm": float(config["calibration"]["attenuation_radius_cm"]),
                    "target_width_cm": CALIBRATION_TARGET_WIDTH_CM,
                    "target_height_cm": CALIBRATION_TARGET_HEIGHT_CM,
                    "target_thickness_cm": 1.0,
                    "target_mesh": CALIBRATION_TARGET_MESH,
                    "target_material": CALIBRATION_TARGET_MATERIAL,
                    "captures": {}})
                pair["captures"][state] = {
                    "capture_identity": capture_identity,
                    "output_dir": os.fspath(capture_output), "source_k": source_k,
                    "raw_relative_path": "frames/raw_bayer/frame_0000.bayer16le"}
    manifest = {
        "contract_version": "spear.sewer_planar_pair_manifest.v1",
        "path": path_contract, "map_path": config["sequence"]["map_path"],
        "width": WIDTH, "height": HEIGHT, "hfov_degrees": HFOV_DEGREES,
        "fps": 10.0, "fixed_global_gain": config["production_raw"]["fixed_global_gain"],
        "calibration_profile": config["calibration"]["profile"],
        "calibrated_reference_intensity": config["calibration"]["reference_intensity"],
        "format_truth": RAW_FORMAT_TRUTH, "pairs": pairs}
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = output_dir / "calibration_pair_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return commands


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_bayer16le(path, width=WIDTH, height=HEIGHT):
    expected = int(width) * int(height)
    data = np.fromfile(path, dtype="<u2")
    if data.size != expected:
        raise WorkflowValidationError(
            f"{path} contains {data.size} samples; expected {expected}")
    return data.reshape((int(height), int(width)))


def _read_json(path, label):
    try:
        with open(path, "r", encoding="utf-8") as stream:
            value = json.load(stream)
    except (OSError, json.JSONDecodeError) as exc:
        raise WorkflowValidationError(f"could not read {label}: {path}") from exc
    if not isinstance(value, dict):
        raise WorkflowValidationError(f"{label} must be a JSON object")
    return value


def _axes_close(actual, expected, names, *, tolerance=1.0e-4):
    if not isinstance(actual, dict) or not isinstance(expected, dict):
        return False
    actual_by_lower = {str(key).lower(): value for key, value in actual.items()}
    expected_by_lower = {str(key).lower(): value for key, value in expected.items()}
    try:
        return all(math.isclose(
            float(actual_by_lower[name.lower()]), float(expected_by_lower[name.lower()]),
            abs_tol=tolerance) for name in names)
    except (KeyError, TypeError, ValueError):
        return False


def _expected_target_transform(camera_pose, pair):
    camera = _object(camera_pose, "digest-bound canonical camera pose")
    location = _object(camera.get("camera_location"), "canonical camera location")
    rotation = _object(camera.get("camera_rotation"), "canonical camera rotation")
    pitch = math.radians(_number(rotation.get("Pitch"), "camera Pitch"))
    yaw = math.radians(_number(rotation.get("Yaw"), "camera Yaw"))
    forward = (
        math.cos(pitch) * math.cos(yaw),
        math.cos(pitch) * math.sin(yaw),
        math.sin(pitch),
    )
    center_distance = (
        _number(pair.get("distance_cm"), "pair distance_cm")
        + _number(pair.get("target_thickness_cm"), "pair target_thickness_cm") * 0.5)
    return {
        "location": {
            axis: _number(location.get(axis), f"camera location {axis}")
            + forward[index] * center_distance
            for index, axis in enumerate(("X", "Y", "Z"))
        },
        "rotation": {
            axis: _number(rotation.get(axis), f"camera rotation {axis}")
            for axis in ("Pitch", "Yaw", "Roll")
        },
    }


def _target_realization_matches(target, pair, canonical_camera_pose):
    realization = target.get("runtime_realization", {})
    transform = realization.get("actor_world_transform", {})
    location = transform.get("location", {})
    rotation = transform.get("rotation", {})
    scale = realization.get("actor_scale", {})
    expected_scale = {
        "X": pair["target_thickness_cm"] / 100.0,
        "Y": pair["target_width_cm"] / 100.0,
        "Z": pair["target_height_cm"] / 100.0,
    }
    expected_transform = _expected_target_transform(canonical_camera_pose, pair)
    visibility = target.get("footprint_visibility_evidence", {})
    surface = target.get("surface_uniformity_evidence", {})
    return bool(
        realization.get("verified") is True
        and realization.get("mesh", {}).get("state") == "verified"
        and realization.get("mesh", {}).get("actual") == pair["target_mesh"]
        and realization.get("material", {}).get("state") == "verified"
        and realization.get("material", {}).get("actual") == pair["target_material"]
        and transform.get("state") == "verified"
        and location.get("state") == "verified"
        and rotation.get("state") == "verified"
        and _axes_close(target.get("target_actor_center_location"), expected_transform["location"], ("X", "Y", "Z"))
        and _axes_close(target.get("target_rotation"), expected_transform["rotation"], ("Pitch", "Yaw", "Roll"))
        and _axes_close(location.get("actual"), expected_transform["location"], ("X", "Y", "Z"))
        and _axes_close(rotation.get("actual"), expected_transform["rotation"], ("Pitch", "Yaw", "Roll"))
        and scale.get("state") == "verified"
        and _axes_close(scale.get("actual"), expected_scale, ("X", "Y", "Z"))
        and surface.get("verified") is True
        and _footprint_visibility_matches(
            visibility, canonical_camera_pose, pair["distance_cm"],
            OUTER_HALF_ANGLE_DEGREES))


def _footprint_visibility_matches(visibility, camera_pose, distance_cm, half_angle_degrees):
    """Verify every stored trace rather than trusting aggregate clear counters."""
    if (not isinstance(visibility, dict)
            or visibility.get("contract_version") != FOOTPRINT_VISIBILITY_CONTRACT
            or visibility.get("verified") is not True
            or visibility.get("trace_count") != 37
            or visibility.get("clear_trace_count") != 37
            or visibility.get("center_and_perimeter_sectors") != 36
            or visibility.get("outer_half_angle_degrees") != half_angle_degrees
            or visibility.get("distance_cm") != distance_cm):
        return False
    traces = visibility.get("traces")
    if not isinstance(traces, list) or len(traces) != 37:
        return False
    location = camera_pose.get("camera_location", {})
    rotation = camera_pose.get("camera_rotation", {})
    try:
        start = np.array([float(location[axis]) for axis in ("X", "Y", "Z")])
        pitch = math.radians(float(rotation["Pitch"]))
        yaw = math.radians(float(rotation["Yaw"]))
    except (KeyError, TypeError, ValueError):
        return False
    forward = np.array([
        math.cos(pitch) * math.cos(yaw), math.cos(pitch) * math.sin(yaw),
        math.sin(pitch)])
    reference_up = np.array([0.0, 0.0, 1.0])
    if abs(float(np.dot(forward, reference_up))) > 0.99:
        reference_up = np.array([0.0, 1.0, 0.0])
    right = np.cross(reference_up, forward)
    right /= np.linalg.norm(right)
    up = np.cross(forward, right)
    center = start + forward * float(distance_cm)
    radius = float(distance_cm) * math.tan(math.radians(half_angle_degrees))
    expected_ends = [center]
    expected_ends.extend(
        center + radius * (
            math.cos(2.0 * math.pi * index / 36) * right
            + math.sin(2.0 * math.pi * index / 36) * up)
        for index in range(36))
    for index, (trace, expected_end) in enumerate(zip(traces, expected_ends)):
        if (not isinstance(trace, dict)
                or trace.get("trace_index") != index
                or trace.get("role") != ("center" if index == 0 else "perimeter")
                or trace.get("sector_index") != (None if index == 0 else index - 1)
                or trace.get("clear") is not True
                or trace.get("hit_result") is not None
                or not _axes_close(trace.get("start"), dict(zip(("X", "Y", "Z"), start)),
                                   ("X", "Y", "Z"))
                or not _axes_close(trace.get("end"), dict(zip(("X", "Y", "Z"), expected_end)),
                                   ("X", "Y", "Z"))):
            return False
    return True


def _scene_light_isolation_verified(scene_lights):
    discovered = scene_lights.get("discovered_components")
    components = scene_lights.get("components")
    return bool(
        scene_lights.get("isolation_requested") is True
        and type(discovered) is int and discovered >= 0
        and scene_lights.get("all_discovered_components_verified_isolated") is True
        and scene_lights.get("verified_isolated_components") == discovered
        and isinstance(components, list) and len(components) == discovered
        and all(component.get("verified_isolated") is True for component in components))


def validate_calibration_pair(manifest_path, pair_id, *, off_path, on_path):
    """Bind a planar off/on pair to its manifest, sidecars, and runtime evidence."""
    manifest = _read_json(manifest_path, "calibration manifest")
    if manifest.get("contract_version") != "spear.sewer_planar_pair_manifest.v1":
        raise WorkflowValidationError("unsupported calibration manifest")
    pair = manifest.get("pairs", {}).get(pair_id)
    if not isinstance(pair, dict) or set(pair.get("captures", {})) != {"off", "on"}:
        raise WorkflowValidationError("calibration pair is absent or incomplete")

    sys.path.insert(0, str(Path(__file__).parent))
    import inspect_clid_capture
    import clid_collection

    loaded = {}
    for state, supplied_path in (("off", off_path), ("on", on_path)):
        expected = pair["captures"][state]
        root = Path(expected["output_dir"]).resolve()
        raw_path = (root / expected["raw_relative_path"]).resolve()
        if Path(supplied_path).resolve() != raw_path:
            raise WorkflowValidationError(f"{state} artifact is not the manifest-bound capture")
        expected_provenance = {
            "sequence_run_id": pair_id,
            "condition_id": expected["capture_identity"],
            "source_state": state,
            "source_k": expected["source_k"],
            "calibrated_reference_intensity": manifest["calibrated_reference_intensity"],
            "exposure_contract_intent": "fixed_manual",
            "input_digest": manifest["path"]["sha256"],
            "attempt_nonce": expected["capture_identity"],
        }
        try:
            metadata = inspect_clid_capture.validate_standalone_capture(
                root, expected_provenance=expected_provenance)
        except (ValueError, KeyError) as exc:
            raise WorkflowValidationError(
                f"{state} capture failed standalone evidence validation: {exc}") from exc
        evidence = metadata["production_raw"]["frame_evidence"]
        if len(evidence) != 1:
            raise WorkflowValidationError(f"{state} calibration must contain exactly one frame")
        frame = evidence[0]
        sidecar = _read_json(
            raw_path.with_name(raw_path.name + ".json"), f"{state} frame sidecar")
        if sidecar != frame:
            raise WorkflowValidationError(f"{state} sidecar differs from embedded frame evidence")
        if _sha256(raw_path) != frame.get("raw_artifact", {}).get("sha256"):
            raise WorkflowValidationError(f"{state} raw artifact hash mismatched")

        expected_intensity = (float(expected["source_k"])
                              * float(manifest["calibrated_reference_intensity"]))
        command = frame.get("light_command", {})
        intensity_readback = frame.get("pose_light_runtime_readback", {}).get(
            "light", {}).get("intensity", {})
        cone_readback = frame.get("pose_light_runtime_readback", {}).get(
            "spotlight_cone", {})
        if (command.get("enabled") is not (expected["source_k"] > 0.0)
                or not math.isclose(float(command.get("intensity", math.nan)), expected_intensity)
                or intensity_readback.get("state") != "verified"
                or not math.isclose(float(intensity_readback.get("actual", math.nan)), expected_intensity)):
            raise WorkflowValidationError(
                f"{state} commanded/realized intensity is not source_k times manifest reference intensity")
        if (cone_readback.get("inner_verdict") != "pass"
                or not math.isclose(
                    float(cone_readback.get("actual_inner_half_angle_degrees", math.nan)),
                    float(pair["inner_half_angle_degrees"]), abs_tol=0.1)):
            raise WorkflowValidationError(
                f"{state} actual inner cone readback mismatched its manifest candidate")

        render = metadata.get("render", {})
        profile = render.get("flashlight_profile", {})
        target = metadata.get("planar_calibration_target", {})
        scene_lights = metadata.get("scene_light_state", {})
        provenance = metadata.get("collection_provenance", {})
        policy = metadata.get("production_raw", {}).get("policy", {})
        path_file = metadata.get("path_file")
        try:
            if (not isinstance(path_file, str)
                    or _sha256(path_file) != manifest["path"]["sha256"]):
                raise WorkflowValidationError(
                    f"{state} canonical camera path is not manifest digest-bound")
            recorded_path = clid_collection.read_recorded_path(path_file)
            first_sample = recorded_path["samples"][0]
            canonical_camera_pose = clid_collection.canonical_pose(
                first_sample.get("camera") or first_sample.get("viewport_desc")
                or first_sample.get("camera_desc") or first_sample,
                "digest-bound calibration camera pose")
        except (OSError, ValueError, KeyError) as exc:
            raise WorkflowValidationError(
                f"{state} digest-bound canonical camera pose is invalid: {exc}") from exc
        if (metadata.get("map_path") != manifest["map_path"]
                or (render.get("width"), render.get("height"), render.get("frame_count"))
                != (manifest["width"], manifest["height"], 1)
                or render.get("fps") != manifest["fps"]
                or render.get("rgb_capture_source") != "scene-capture"
                or not render.get("disable_auto_exposure")
                or not render.get("disable_scene_lights")
                or not _scene_light_isolation_verified(scene_lights)
                or profile.get("attenuation_radius") != pair["attenuation_radius_cm"]
                or profile.get("inner_cone_angle") != pair["inner_half_angle_degrees"]
                or profile.get("outer_cone_angle") != pair["outer_half_angle_degrees"]
                or provenance.get("format_truth") != manifest["format_truth"]
                or policy.get("fixed_global_gain") != manifest["fixed_global_gain"]
                or target.get("camera_to_plane_distance_cm") != pair["distance_cm"]
                or target.get("width_cm") != pair["target_width_cm"]
                or target.get("height_cm") != pair["target_height_cm"]
                or target.get("thickness_cm") != pair["target_thickness_cm"]
                or target.get("mesh") != pair["target_mesh"]
                or target.get("material") != pair["target_material"]
                or not _target_realization_matches(target, pair, canonical_camera_pose)):
            raise WorkflowValidationError(f"{state} calibration contract mismatched its manifest")
        loaded[state] = {"metadata": metadata, "frame": frame, "raw_path": raw_path}

    off_meta, on_meta = loaded["off"]["metadata"], loaded["on"]["metadata"]
    if (off_meta.get("observed_pose_evidence", {}).get("pose_hashes")
            != on_meta.get("observed_pose_evidence", {}).get("pose_hashes")
            or off_meta.get("observed_pose_evidence", {}).get("poses")
            != on_meta.get("observed_pose_evidence", {}).get("poses")):
        raise WorkflowValidationError("calibration pair camera pose digest/readback mismatched")
    off_runtime = loaded["off"]["frame"]["capture_runtime_evidence"]["readbacks"]
    on_runtime = loaded["on"]["frame"]["capture_runtime_evidence"]["readbacks"]
    for field in ("capture_pre_exposure", "capture_exposure_scale"):
        if off_runtime[field].get("actual") != on_runtime[field].get("actual"):
            raise WorkflowValidationError(f"calibration pair {field} readback mismatched")
    for key in ("camera", "light", "spotlight_cone"):
        off_value = loaded["off"]["frame"]["pose_light_runtime_readback"].get(key)
        on_value = loaded["on"]["frame"]["pose_light_runtime_readback"].get(key)
        if off_value != on_value and key != "light":
            raise WorkflowValidationError(f"calibration pair {key} readback mismatched")
    if (loaded["off"]["frame"]["pose_light_runtime_readback"]["light"].get(
            "actual_world_transform")
            != loaded["on"]["frame"]["pose_light_runtime_readback"]["light"].get(
                "actual_world_transform")):
        raise WorkflowValidationError("calibration pair light transform readback mismatched")
    return {
        "manifest_sha256": _sha256(manifest_path), "pair_id": pair_id,
        "path_sha256": manifest["path"]["sha256"],
        "width": manifest["width"], "height": manifest["height"],
        "fixed_global_gain": manifest["fixed_global_gain"],
        "calibration_profile": manifest.get("calibration_profile"),
        "calibrated_reference_intensity": manifest["calibrated_reference_intensity"],
        "distance_cm": pair["distance_cm"],
        "inner_half_angle_degrees": pair["inner_half_angle_degrees"],
        "outer_half_angle_degrees": pair["outer_half_angle_degrees"],
        "attenuation_radius_cm": pair["attenuation_radius_cm"],
        "pose_hashes": off_meta["observed_pose_evidence"]["pose_hashes"],
        "off_capture_identity": pair["captures"]["off"]["capture_identity"],
        "on_capture_identity": pair["captures"]["on"]["capture_identity"],
    }


def _crossing(radius, profile, fraction):
    finite = np.isfinite(profile)
    if not finite.any():
        return None
    peak = float(np.nanmax(profile))
    if peak <= 0:
        return None
    target = peak * fraction
    peak_index = int(np.nanargmax(profile))
    for index in range(peak_index + 1, len(profile)):
        left, right = profile[index - 1], profile[index]
        if np.isfinite(left) and np.isfinite(right) and left >= target > right:
            if left == right:
                return float(radius[index])
            alpha = (target - left) / (right - left)
            return float(radius[index - 1] + alpha * (radius[index] - radius[index - 1]))
    return None


def _declining_absolute_crossing(radius, profile, level):
    for index in range(1, len(profile)):
        left, right = profile[index - 1], profile[index]
        if np.isfinite(left) and np.isfinite(right) and left >= level >= right and left != right:
            alpha = (level - left) / (right - left)
            return float(radius[index - 1] + alpha * (radius[index] - radius[index - 1]))
    return None


def analyze_local_transition(radius, profile, counts, *, inner_angle, outer_angle=30.0,
                             maximum_monotonic_upstep=0.03):
    """Normalize and measure only the declared Unreal cone transition.

    The plateau is the last degree immediately inside ``inner_angle``.  Global
    maxima are deliberately ignored so distance attenuation cannot move the
    normalization anchor into the transition or off axis.
    """
    radius = np.asarray(radius, dtype=np.float64)
    profile = np.asarray(profile, dtype=np.float64)
    counts = np.asarray(counts, dtype=np.int64)
    plateau_mask = ((radius >= inner_angle - 1.0) & (radius < inner_angle)
                    & np.isfinite(profile) & (counts > 0))
    transition_mask = ((radius >= inner_angle) & (radius <= outer_angle)
                       & np.isfinite(profile) & (counts > 0))
    total_bins = int(((radius >= inner_angle) & (radius <= outer_angle)).sum())
    valid_bins = int(transition_mask.sum())
    plateau = float(np.median(profile[plateau_mask])) if plateau_mask.any() else math.nan
    result = {
        "contract_version": LOCAL_TRANSITION_CONTRACT,
        "inner_half_angle_degrees": float(inner_angle),
        "outer_half_angle_degrees": float(outer_angle),
        "plateau_mean_delta": None if not math.isfinite(plateau) else plateau,
        "valid_bin_count": valid_bins, "total_bin_count": total_bins,
        "valid_bin_fraction": 0.0 if total_bins == 0 else valid_bins / total_bins,
        "normalized_crossings_degrees": {"90": None, "50": None, "10": None},
        "width_10_90_degrees": None, "maximum_monotonic_upstep": None,
        "monotonic": False,
    }
    if not math.isfinite(plateau) or plateau <= 0 or valid_bins < 2:
        return result
    local_radius = radius[transition_mask]
    normalized = profile[transition_mask] / plateau
    pre_inner_indices = np.flatnonzero(
        (radius < inner_angle) & np.isfinite(profile) & (counts > 0))
    crossing_radius = local_radius
    crossing_profile = normalized
    if pre_inner_indices.size:
        adjacent_index = int(pre_inner_indices[-1])
        crossing_radius = np.concatenate((radius[adjacent_index:adjacent_index + 1],
                                          local_radius))
        crossing_profile = np.concatenate((
            profile[adjacent_index:adjacent_index + 1] / plateau, normalized))
    crossings = {str(percent): _declining_absolute_crossing(
        crossing_radius, crossing_profile, percent / 100.0)
                 for percent in (90, 50, 10)}
    # Coverage and monotonicity remain properties of the declared transition;
    # the adjacent pre-inner sample is used only to bracket a boundary crossing.
    upstep = float(max(np.max(np.diff(normalized)), 0.0))
    result["normalized_crossings_degrees"] = crossings
    result["maximum_monotonic_upstep"] = upstep
    result["monotonic"] = bool(upstep <= maximum_monotonic_upstep)
    if crossings["90"] is not None and crossings["10"] is not None:
        result["width_10_90_degrees"] = crossings["10"] - crossings["90"]
    return result


def projection_region_indices(*, width, height, hfov_degrees, bins=360, sectors=36):
    """Return angular radius/bin/sector indices for square-pixel pixel centers."""
    width, height = int(width), int(height)
    rows, columns = np.indices((height, width), dtype=np.float32)
    cx, cy = (width - 1.0) * 0.5, (height - 1.0) * 0.5
    x = ((columns - cx) / (width * 0.5)) * math.tan(math.radians(hfov_degrees * 0.5))
    vfov = camera_calibration.vertical_fov_from_horizontal(hfov_degrees, width / height)
    y = ((rows - cy) / (height * 0.5)) * math.tan(math.radians(vfov * 0.5))
    radius = np.degrees(np.arctan(np.hypot(x, y)))
    azimuth = (np.arctan2(y, x) + math.pi) / (2.0 * math.pi)
    radial_edges = np.linspace(0.0, 36.0, int(bins) + 1)
    radial_index = np.clip(np.digitize(radius.ravel(), radial_edges) - 1, 0, bins - 1)
    sector_index = np.clip((azimuth.ravel() * sectors).astype(np.int32), 0, sectors - 1)
    return radius, radial_edges, radial_index, sector_index


def expected_observable_sector_counts(*, width, height, hfov_degrees,
                                      inner_angle, outer_angle=30.0, sectors=36):
    """Derive sector capacity from the actual raster/FOV, including cropped annuli."""
    radius, _, _, sector_index = projection_region_indices(
        width=width, height=height, hfov_degrees=hfov_degrees, sectors=sectors)
    region = ((radius.ravel() >= inner_angle) & (radius.ravel() <= outer_angle))
    return np.bincount(sector_index[region], minlength=sectors)


def measure_planar_pair(
        off_path, on_path, *, fixed_global_gain=4096.0, bins=360,
        width=WIDTH, height=HEIGHT, manifest_path, pair_id):
    """Measure a Bayer-aware angular transfer from a registered planar pair.

    The signed delta is computed from quantized synthetic RGGB16 code values.
    A zero off code is a valid physical dark reference when its paired on code
    is positive. Saturated samples and zero on codes (which cannot demonstrate
    measurable response) are masked. It is not represented as a source-domain
    PF_FloatRGBA/FP16 difference.
    """
    width = int(width)
    height = int(height)
    pair_evidence = validate_calibration_pair(
        manifest_path, pair_id, off_path=off_path, on_path=on_path)
    if (width, height) != (pair_evidence["width"], pair_evidence["height"]):
        raise WorkflowValidationError("metric dimensions differ from the pair manifest")
    off = read_bayer16le(off_path, width=width, height=height)
    on = read_bayer16le(on_path, width=width, height=height)
    gain = _number(fixed_global_gain, "fixed_global_gain", minimum=1.0e-12)
    if gain != pair_evidence["fixed_global_gain"]:
        raise WorkflowValidationError("metric gain differs from the pair manifest")
    valid = (off < 65535) & (on > 0) & (on < 65535)
    if not valid.any():
        raise WorkflowValidationError("calibration pair has no unclipped samples")
    delta = (on.astype(np.float32) - off.astype(np.float32)) / gain
    signal = np.where(valid, np.maximum(delta, 0.0), np.nan)
    rows, columns = np.indices(signal.shape, dtype=np.float32)
    angular_radius, radial_edges, radial_index, az_index = projection_region_indices(
        width=width, height=height, hfov_degrees=HFOV_DEGREES, bins=bins)
    valid_flat = valid.ravel()
    sums = np.bincount(radial_index[valid_flat], weights=signal.ravel()[valid_flat], minlength=bins)
    counts = np.bincount(radial_index[valid_flat], minlength=bins)
    observable_counts = np.bincount(radial_index, minlength=bins)
    profile = np.divide(sums, counts, out=np.full(bins, np.nan), where=counts > 0)
    radius = (radial_edges[:-1] + radial_edges[1:]) * 0.5
    crossings = {str(percent): _crossing(radius, profile, percent / 100.0)
                 for percent in (90, 50, 10)}
    width_10_90 = None
    if crossings["90"] is not None and crossings["10"] is not None:
        width_10_90 = crossings["10"] - crossings["90"]

    safe_signal = np.nan_to_num(signal, nan=0.0)
    total = float(safe_signal.sum())
    centroid = {
        "x_pixels": None if total <= 0 else float((safe_signal * columns).sum() / total),
        "y_pixels": None if total <= 0 else float((safe_signal * rows).sum() / total),
    }
    annulus = (valid_flat & (angular_radius.ravel() >= 5.0)
               & (angular_radius.ravel() <= 29.0))
    az_sums = np.bincount(az_index[annulus], weights=signal.ravel()[annulus], minlength=36)
    az_counts = np.bincount(az_index[annulus], minlength=36)
    az_means = np.divide(az_sums, az_counts, out=np.zeros(36), where=az_counts > 0)
    azimuthal_variance = float(np.var(az_means) / max(float(np.mean(az_means)) ** 2, 1.0e-20))
    inner_angle = float(pair_evidence["inner_half_angle_degrees"])
    transition_geometry = ((angular_radius.ravel() >= inner_angle)
                           & (angular_radius.ravel() <= OUTER_HALF_ANGLE_DEGREES))
    transition_annulus = valid_flat & transition_geometry
    transition_sector_counts = np.bincount(
        az_index[transition_annulus], minlength=36)
    expected_sector_counts = np.bincount(
        az_index[transition_geometry], minlength=36)
    local_transition = analyze_local_transition(
        radius, profile, counts, inner_angle=inner_angle)
    local_transition["valid_sector_count"] = int((transition_sector_counts > 0).sum())
    local_transition["sector_sample_counts"] = transition_sector_counts.tolist()
    local_transition["expected_sector_sample_counts"] = expected_sector_counts.tolist()
    local_transition["expected_observable_sector_ids"] = np.flatnonzero(
        expected_sector_counts > 0).tolist()
    sector_fractions = np.divide(
        transition_sector_counts, expected_sector_counts,
        out=np.zeros(36, dtype=np.float64), where=expected_sector_counts > 0)
    observable_ids = expected_sector_counts > 0
    local_transition["minimum_observable_sector_valid_sample_fraction"] = (
        float(sector_fractions[observable_ids].min()) if observable_ids.any() else 0.0)
    local_transition["minimum_observable_sector_valid_sample_count"] = (
        int(transition_sector_counts[observable_ids].min()) if observable_ids.any() else 0)
    transition_bins = ((radius >= inner_angle) & (radius <= OUTER_HALF_ANGLE_DEGREES))
    radial_fractions = np.divide(
        counts, observable_counts, out=np.zeros(bins, dtype=np.float64),
        where=observable_counts > 0)
    local_transition["minimum_radial_bin_valid_sample_fraction"] = (
        float(radial_fractions[transition_bins].min()) if transition_bins.any() else 0.0)
    local_transition["minimum_radial_bin_valid_sample_count"] = (
        int(counts[transition_bins].min()) if transition_bins.any() else 0)

    channels = {}
    for name, row, column in (("R", 0, 0), ("G_on_R_row", 0, 1),
                              ("G_on_B_row", 1, 0), ("B", 1, 1)):
        mask = valid & (rows.astype(np.int32) % 2 == row) & (columns.astype(np.int32) % 2 == column)
        channel_sums = np.bincount(
            radial_index[mask.ravel()], weights=signal[mask], minlength=bins)
        channel_counts = np.bincount(radial_index[mask.ravel()], minlength=bins)
        values = np.divide(
            channel_sums, channel_counts, out=np.full(bins, np.nan),
            where=channel_counts > 0)
        channels[name] = [None if not np.isfinite(value) else float(value) for value in values]
    return {
        "contract_version": PLANAR_METRICS_CONTRACT,
        "measurement_domain": PLANAR_MEASUREMENT_DOMAIN,
        "width": width, "height": height, "hfov_degrees": HFOV_DEGREES,
        "effective_vfov_degrees": camera_calibration.vertical_fov_from_horizontal(
            HFOV_DEGREES, width / height),
        "off_sha256": _sha256(off_path), "on_sha256": _sha256(on_path),
        "delta_dtype": "float32", "negative_delta_count": int(((delta < 0) & valid).sum()),
        "masked_clipped_sample_count": int((~valid).sum()),
        "zero_off_positive_on_sample_count": int(((off == 0) & (on > 0) & (on < 65535)).sum()),
        "off_black_level_count": int((off == 0).sum()),
        "on_black_level_count": int((on == 0).sum()),
        "off_saturation_count": int((off == 65535).sum()),
        "on_saturation_count": int((on == 65535).sum()),
        "centroid": centroid, "azimuthal_normalized_variance": azimuthal_variance,
        "angular_crossings_degrees": crossings,
        "transition_width_10_90_degrees": width_10_90,
        "radial_valid_sample_counts": counts.tolist(),
        "radial_observable_sample_counts": observable_counts.tolist(),
        "local_transition": local_transition,
        "radial_angle_degrees": radius.tolist(),
        "radial_mean_delta": [None if not np.isfinite(value) else float(value) for value in profile],
        "bayer_channel_radial_profiles": channels,
        "pair_evidence": pair_evidence,
    }


def select_calibration_profile(metrics_reports, config, *, manifest_path=None):
    """Select among complete candidates after validating sweep integrity."""
    config = validate_config(config)
    quality = config["calibration"]["selection_quality"]
    manifest = (_read_json(manifest_path, "calibration manifest")
                if manifest_path is not None else None)
    expected_manifest_sha = _sha256(manifest_path) if manifest_path is not None else None
    if (manifest is not None
            and (not isinstance(manifest, dict)
                 or manifest.get("contract_version") != "spear.sewer_planar_pair_manifest.v1"
                 or not isinstance(manifest.get("pairs"), dict))):
        raise WorkflowValidationError(
            "calibration sweep integrity rejected: unsupported calibration manifest")
    expected_pairs = {
        f"d{int(distance)}_inner{int(inner)}"
        for distance in config["calibration"]["distances_cm"]
        for inner in config["beacon"]["inner_half_angle_sweep_degrees"]}
    loaded = []
    for value in metrics_reports:
        report = _read_json(value, "metrics report") if isinstance(value, (str, os.PathLike)) else value
        if not isinstance(report, dict):
            raise WorkflowValidationError("metrics report must be an object")
        loaded.append(report)
    by_pair = {
        (report.get("pair_evidence", {}).get("pair_id")
         if isinstance(report.get("pair_evidence"), dict) else None): report
        for report in loaded}
    if len(by_pair) != len(loaded) or set(by_pair) != expected_pairs:
        raise WorkflowValidationError("selection requires exactly one report for every configured pair")

    integrity_failures = []
    assessed = []
    common_manifest_sha = None
    for pair_id in sorted(expected_pairs):
        report = by_pair[pair_id]
        evidence = report.get("pair_evidence", {})
        local = report.get("local_transition", {})
        pair_failures = []
        if report.get("contract_version") != PLANAR_METRICS_CONTRACT:
            integrity_failures.append(f"{pair_id}: planar metrics contract mismatched")
        if report.get("measurement_domain") != PLANAR_MEASUREMENT_DOMAIN:
            integrity_failures.append(f"{pair_id}: measurement domain mismatched")
        if not isinstance(evidence, dict):
            integrity_failures.append(f"{pair_id}: pair evidence must be an object")
            evidence = {}
        if not isinstance(local, dict):
            integrity_failures.append(f"{pair_id}: local transition must be an object")
            local = {}

        def finite_number(value, field, *, minimum=None, maximum=None, optional=False):
            if optional and value is None:
                return None
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                integrity_failures.append(f"{pair_id}: {field} must be a number")
                return None
            result = float(value)
            if (not math.isfinite(result)
                    or minimum is not None and result < minimum
                    or maximum is not None and result > maximum):
                integrity_failures.append(f"{pair_id}: {field} is non-finite or out of range")
                return None
            return result

        def integer(value, field, *, minimum=0, maximum=None):
            if (type(value) is not int or value < minimum
                    or maximum is not None and value > maximum):
                integrity_failures.append(f"{pair_id}: {field} is not a valid integer")
                return None
            return value

        report_width = integer(report.get("width"), "width", minimum=1)
        report_height = integer(report.get("height"), "height", minimum=1)
        report_hfov = finite_number(
            report.get("hfov_degrees"), "hfov_degrees", minimum=0.0, maximum=180.0)
        distance = finite_number(evidence.get("distance_cm"), "distance_cm", minimum=0.0)
        inner_angle = finite_number(
            evidence.get("inner_half_angle_degrees"), "inner_half_angle_degrees",
            minimum=0.0, maximum=OUTER_HALF_ANGLE_DEGREES)
        outer_angle = finite_number(
            evidence.get("outer_half_angle_degrees"), "outer_half_angle_degrees",
            minimum=0.0, maximum=90.0)
        intensity = finite_number(
            evidence.get("calibrated_reference_intensity"),
            "calibrated_reference_intensity", minimum=0.0)
        attenuation = finite_number(
            evidence.get("attenuation_radius_cm"), "attenuation_radius_cm", minimum=0.0)
        if attenuation == 0.0:
            integrity_failures.append(f"{pair_id}: attenuation_radius_cm must be positive")
        pixels = ((report_width * report_height)
                  if report_width is not None and report_height is not None else 0)
        off_saturation = integer(
            report.get("off_saturation_count"), "off_saturation_count", maximum=pixels)
        on_saturation = integer(
            report.get("on_saturation_count"), "on_saturation_count", maximum=pixels)
        valid_bin_fraction = finite_number(
            local.get("valid_bin_fraction"), "local_transition.valid_bin_fraction",
            minimum=0.0, maximum=1.0)
        minimum_sector_fraction = finite_number(
            local.get("minimum_observable_sector_valid_sample_fraction"),
            "local_transition.minimum_observable_sector_valid_sample_fraction",
            minimum=0.0, maximum=1.0)
        minimum_sector_count = integer(
            local.get("minimum_observable_sector_valid_sample_count"),
            "local_transition.minimum_observable_sector_valid_sample_count",
            maximum=pixels)
        minimum_radial_fraction = finite_number(
            local.get("minimum_radial_bin_valid_sample_fraction"),
            "local_transition.minimum_radial_bin_valid_sample_fraction",
            minimum=0.0, maximum=1.0)
        minimum_radial_count = integer(
            local.get("minimum_radial_bin_valid_sample_count"),
            "local_transition.minimum_radial_bin_valid_sample_count", maximum=pixels)
        maximum_upstep = finite_number(
            local.get("maximum_monotonic_upstep"),
            "local_transition.maximum_monotonic_upstep", minimum=0.0)
        local_width = finite_number(
            local.get("width_10_90_degrees"),
            "local_transition.width_10_90_degrees", minimum=0.0,
            maximum=(OUTER_HALF_ANGLE_DEGREES - inner_angle
                     if inner_angle is not None else OUTER_HALF_ANGLE_DEGREES),
            optional=True)
        if local_width is not None and local_width <= 0.0:
            integrity_failures.append(
                f"{pair_id}: local_transition.width_10_90_degrees must be positive")
        azimuthal_variance = finite_number(
            report.get("azimuthal_normalized_variance"),
            "azimuthal_normalized_variance", minimum=0.0)

        for state in ("off", "on"):
            digest = report.get(f"{state}_sha256")
            if (not isinstance(digest, str) or len(digest) != 64
                    or any(character not in "0123456789abcdef" for character in digest)):
                integrity_failures.append(f"{pair_id}: {state}_sha256 is not a lowercase SHA-256")
                continue
            if manifest is not None:
                manifest_pair = manifest["pairs"].get(pair_id)
                captures = (manifest_pair.get("captures")
                            if isinstance(manifest_pair, dict) else None)
                capture = captures.get(state) if isinstance(captures, dict) else None
                if not isinstance(capture, dict):
                    integrity_failures.append(
                        f"{pair_id}: {state} manifest-bound RAW artifact is missing")
                    continue
                output_dir = capture.get("output_dir")
                relative_path = capture.get("raw_relative_path")
                if not isinstance(output_dir, str) or not isinstance(relative_path, str):
                    integrity_failures.append(
                        f"{pair_id}: {state} manifest-bound RAW path is malformed")
                    continue
                raw_path = Path(output_dir).resolve() / relative_path
                try:
                    raw_digest = _sha256(raw_path) if raw_path.is_file() else None
                except OSError:
                    raw_digest = None
                if raw_digest != digest:
                    integrity_failures.append(
                        f"{pair_id}: {state} report hash differs from manifest-bound RAW artifact")

        manifest_sha = evidence.get("manifest_sha256")
        if common_manifest_sha is None:
            common_manifest_sha = manifest_sha
        if (not isinstance(manifest_sha, str) or len(manifest_sha) != 64
                or any(character not in "0123456789abcdef" for character in manifest_sha)
                or manifest_sha != common_manifest_sha
                or expected_manifest_sha is not None and manifest_sha != expected_manifest_sha):
            integrity_failures.append(f"{pair_id}: incompatible manifest/seed provenance")
        if evidence.get("calibration_profile") != config["calibration"]["profile"]:
            integrity_failures.append(f"{pair_id}: wrong calibration profile")
        if intensity != config["calibration"]["reference_intensity"]:
            integrity_failures.append(f"{pair_id}: wrong calibration intensity")
        expected_distance = next(distance for distance in config["calibration"]["distances_cm"]
                                 if pair_id.startswith(f"d{int(distance)}_"))
        expected_inner = next(inner for inner in config["beacon"]["inner_half_angle_sweep_degrees"]
                              if pair_id.endswith(f"_inner{int(inner)}"))
        if (distance != expected_distance
                or inner_angle != expected_inner
                or outer_angle != OUTER_HALF_ANGLE_DEGREES):
            integrity_failures.append(f"{pair_id}: configured pair geometry mismatched")
        slant = ((distance / math.cos(math.radians(30.0)))
                 if distance is not None else math.inf)
        if (attenuation is None or attenuation <= 0
                or slant / attenuation > config["calibration"]["maximum_slant_range_fraction"]):
            pair_failures.append("attenuation-contaminated footprint")
        saturation_ratio = (math.inf if pixels <= 0 or off_saturation is None or on_saturation is None
                            else max(off_saturation, on_saturation) / pixels)
        if saturation_ratio > quality["maximum_saturation_ratio"]:
            pair_failures.append("saturation exceeds threshold")
        if local.get("contract_version") != LOCAL_TRANSITION_CONTRACT:
            integrity_failures.append(f"{pair_id}: local transition contract mismatched")
        if ((report_width, report_height) != (WIDTH, HEIGHT)
                or report_hfov != HFOV_DEGREES):
            integrity_failures.append(
                f"{pair_id}: metric projection differs from fixed camera contract")
        if valid_bin_fraction is None or valid_bin_fraction < quality["minimum_valid_bin_fraction"]:
            pair_failures.append("missing radial bins")
        expected_sector_counts = expected_observable_sector_counts(
            width=WIDTH, height=HEIGHT, hfov_degrees=HFOV_DEGREES,
            inner_angle=inner_angle if inner_angle is not None else 0.0)
        expected_sector_ids = np.flatnonzero(expected_sector_counts > 0).tolist()
        reported_sector_ids = local.get("expected_observable_sector_ids")
        reported_expected_counts = local.get("expected_sector_sample_counts")
        if (not isinstance(reported_sector_ids, list)
                or any(type(value) is not int for value in reported_sector_ids)
                or not isinstance(reported_expected_counts, list)
                or any(type(value) is not int or value < 0
                       for value in reported_expected_counts)
                or reported_sector_ids != expected_sector_ids
                or reported_expected_counts != expected_sector_counts.tolist()):
            integrity_failures.append(
                f"{pair_id}: observable azimuth sector geometry mismatched")
        sector_counts = local.get("sector_sample_counts")
        if (not isinstance(sector_counts, list) or len(sector_counts) != 36
                or any(type(value) is not int or value < 0 or value > pixels
                       for value in sector_counts)):
            integrity_failures.append(
                f"{pair_id}: observable azimuth sector counts invalid")
        else:
            sector_counts_array = np.asarray(sector_counts, dtype=np.int64)
            observable = expected_sector_counts > 0
            sector_fractions = sector_counts_array[observable] / expected_sector_counts[observable]
            if (np.any(sector_counts_array > expected_sector_counts)
                    or minimum_sector_fraction is None
                    or not math.isclose(
                        float(sector_fractions.min()), minimum_sector_fraction)
                    or minimum_sector_count is None
                    or int(sector_counts_array[observable].min()) != minimum_sector_count):
                integrity_failures.append(
                    f"{pair_id}: observable azimuth sector coverage evidence inconsistent")
        if (minimum_sector_fraction is None
                or minimum_sector_fraction
                < quality["minimum_observable_sector_valid_sample_fraction"]
                or minimum_sector_count is None
                or minimum_sector_count
                < quality["minimum_observable_sector_valid_sample_count"]):
            pair_failures.append("observable azimuth sectors inadequately sampled")
        if (minimum_radial_fraction is None
                or minimum_radial_fraction
                < quality["minimum_radial_bin_valid_sample_fraction"]
                or minimum_radial_count is None
                or minimum_radial_count
                < quality["minimum_radial_bin_valid_sample_count"]):
            pair_failures.append("radial bins inadequately sampled")
        if type(local.get("monotonic")) is not bool:
            integrity_failures.append(
                f"{pair_id}: local_transition.monotonic must be boolean")
        if (local.get("monotonic") is not True or maximum_upstep is None
                or maximum_upstep > quality["maximum_monotonic_upstep"]):
            pair_failures.append("nonmonotonic transition")
        if local.get("width_10_90_degrees") is None:
            pair_failures.append("local 10-90 crossings incomplete")
        if (azimuthal_variance is None or azimuthal_variance >
                quality["maximum_azimuthal_normalized_variance"]):
            pair_failures.append("azimuthal variance exceeds threshold")
        centroid = report.get("centroid", {})
        if not isinstance(centroid, dict):
            integrity_failures.append(f"{pair_id}: centroid must be an object")
            centroid = {}
        centroid_x = finite_number(
            centroid.get("x_pixels"), "centroid.x_pixels", minimum=0.0,
            maximum=max(report_width - 1, 0) if report_width is not None else 0.0,
            optional=True)
        centroid_y = finite_number(
            centroid.get("y_pixels"), "centroid.y_pixels", minimum=0.0,
            maximum=max(report_height - 1, 0) if report_height is not None else 0.0,
            optional=True)
        if centroid_x is None or centroid_y is None or pixels <= 0:
            pair_failures.append("centroid unavailable")
            centroid_offset = math.inf
        else:
            centroid_offset = math.hypot(
                centroid_x - (report_width - 1) * 0.5,
                centroid_y - (report_height - 1) * 0.5)
            if centroid_offset / min(report_width, report_height) > quality[
                    "maximum_centroid_offset_fraction"]:
                pair_failures.append("centroid offset exceeds threshold")
        assessed.append({
            "pair_id": pair_id, "distance_cm": evidence.get("distance_cm"),
            "inner_half_angle_degrees": evidence.get("inner_half_angle_degrees"),
            "local_width_10_90_degrees": local_width,
            "saturation_ratio": saturation_ratio, "centroid_offset_pixels": centroid_offset,
            "quality_eligible": not pair_failures, "failures": pair_failures})
    if integrity_failures:
        raise WorkflowValidationError(
            "calibration sweep integrity rejected: " + "; ".join(integrity_failures))

    per_candidate = {}
    eligible_candidates = []
    for inner in config["beacon"]["inner_half_angle_sweep_degrees"]:
        rows = [row for row in assessed if row["inner_half_angle_degrees"] == inner]
        candidate_failures = [f"{row['pair_id']}: {failure}"
                              for row in rows for failure in row["failures"]]
        widths = ([float(row["local_width_10_90_degrees"]) for row in rows]
                  if not candidate_failures else [])
        spread = max(widths) - min(widths) if widths else None
        if (spread is not None
                and spread > quality["maximum_distance_width_spread_degrees"]):
            candidate_failures.append(f"inner {inner:g}: distance disagreement")
        eligible = not candidate_failures
        per_candidate[str(int(inner))] = {
            "eligible": eligible,
            "failures": candidate_failures,
            "mean_local_width_10_90_degrees": (
                float(np.mean(widths)) if eligible else None),
            "distance_width_spread_degrees": spread}
        for row in rows:
            row["candidate_eligible"] = eligible
        if eligible:
            eligible_candidates.append(inner)
    if not eligible_candidates:
        failures = [failure for candidate in per_candidate.values()
                    for failure in candidate["failures"]]
        raise WorkflowValidationError(
            "calibration selection rejected: no eligible candidate; " + "; ".join(failures))
    selected = max(eligible_candidates,
                   key=lambda value: per_candidate[str(int(value))]["mean_local_width_10_90_degrees"])
    return {
        "contract_version": MATRIX_CONTRACT, "verdict": "pass",
        "selected_inner_half_angle_degrees": selected,
        "outer_half_angle_degrees": OUTER_HALF_ANGLE_DEGREES,
        "manifest_sha256": common_manifest_sha, "per_pair": assessed,
        "per_inner_angle": per_candidate,
        "selection_rationale": "widest distance-consistent local plateau-normalized [inner,30] 10-90 transition",
    }


def validate_capture(root, config):
    """Fail closed on a complete k=1 production capture and its evidence."""
    config = validate_config(config)
    root = Path(root).resolve()
    sys.path.insert(0, str(Path(__file__).parent))
    import inspect_clid_capture
    metadata_path = root / "metadata.json"
    with metadata_path.open("r", encoding="utf-8") as stream:
        metadata = json.load(stream)
    render = metadata.get("render", {})
    provenance = metadata.get("collection_provenance", {})
    inspect_clid_capture.validate_standalone_capture(root, expected_provenance={
        "source_k": 1.0,
        "calibrated_reference_intensity": config["beacon"]["reference_intensity"],
        "input_digest": provenance.get("input_digest"),
    })
    if (render.get("width"), render.get("height"), render.get("frame_count")) != (WIDTH, HEIGHT, 595):
        raise WorkflowValidationError("capture must contain exactly 595 1920x1280 frames")
    if metadata.get("map_path") != config["sequence"]["map_path"] or render.get("fps") != 10.0:
        raise WorkflowValidationError("capture must use the Sewerage map at nominal 10 Hz")
    camera = render.get("camera", {})
    expected_vfov = config["camera"]["effective_vfov_degrees"]
    if (camera.get("conversion_method") != "square-pixel-preserve-horizontal-fov-derive-vertical"
            or not math.isclose(camera.get("effective_vfov_degrees", -1), expected_vfov, abs_tol=1e-9)):
        raise WorkflowValidationError("capture camera metadata does not truthfully declare effective VFOV")
    if (camera.get("effective_hfov_degrees") != HFOV_DEGREES
            or provenance.get("source_k") != 1.0
            or provenance.get("format_truth") != RAW_FORMAT_TRUTH):
        raise WorkflowValidationError("capture must declare production RAW at realized source_k=1.0")
    path_file = Path(metadata.get("path_file", ""))
    if (not path_file.is_file() or provenance.get("input_digest") != _sha256(path_file)):
        raise WorkflowValidationError("capture path input digest is missing or no longer matches")
    sys.path.insert(0, str(Path(__file__).parent))
    import path_recording
    if len(path_recording.read_recorded_path(os.fspath(path_file))["samples"]) != 595:
        raise WorkflowValidationError("capture input must contain exactly 595 poses")
    profile = render.get("flashlight_profile", {})
    policy = metadata.get("production_raw", {}).get("policy", {})
    if (profile.get("inner_cone_angle") != APPROVED_INNER_HALF_ANGLE_DEGREES
            or profile.get("outer_cone_angle") != OUTER_HALF_ANGLE_DEGREES
            or profile.get("attenuation_radius") != 650.0
            or render.get("rgb_capture_source") != "scene-capture"
            or not render.get("disable_auto_exposure")
            or policy.get("fixed_global_gain") != config["production_raw"]["fixed_global_gain"]):
        raise WorkflowValidationError("capture renderer invariants mismatched")
    frames = metadata.get("production_raw", {}).get("frame_evidence", [])
    for index, frame in enumerate(frames):
        cone = frame.get("pose_light_runtime_readback", {}).get("spotlight_cone", {})
        if cone.get("actual_inner_half_angle_degrees") != APPROVED_INNER_HALF_ANGLE_DEGREES:
            raise WorkflowValidationError(f"frame {index} did not read back approved 26-degree inner cone")
        if cone.get("actual_outer_half_angle_degrees") != OUTER_HALF_ANGLE_DEGREES:
            raise WorkflowValidationError(f"frame {index} did not read back 30-degree outer support")
        if not frame.get("synchronized_component_capture_identities"):
            raise WorkflowValidationError(f"frame {index} lacks transaction identity evidence")
    return {
        "verdict": "pass", "acceptance_domain": "production_raw_runtime_integrity",
        "frame_count": len(frames), "metadata_sha256": _sha256(metadata_path),
        "limitations": [
            "Static tests do not establish visual or real-RHI acceptance.",
            "Nominal 10 Hz metadata is not proof of wall-clock throughput."],
    }


def write_dashboard(output_dir, *, metrics_reports=(), reference_images=(), preview_images=(), verdict=None):
    """Write a browser-friendly dashboard; previews remain display-only evidence."""
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    cards = []
    for label, images, domain in (
            ("Real 113through references", reference_images, "auto-exposed BGR8 reference"),
            ("Simulated display previews", preview_images, "SIMULATED AE/TONE MAPPING — DISPLAY ONLY")):
        figures = "".join(
            f'<figure><img src="{html.escape(os.fspath(path))}" loading="lazy"><figcaption>{html.escape(os.path.basename(os.fspath(path)))}</figcaption></figure>'
            for path in images)
        cards.append(f"<section><h2>{label}</h2><p>{domain}</p><div class=grid>{figures}</div></section>")
    reports = []
    plots = []
    for report_path in metrics_reports:
        with open(report_path, "r", encoding="utf-8") as stream:
            report = json.load(stream)
        reports.append({
            "path": os.fspath(report_path),
            "crossings": report.get("angular_crossings_degrees"),
            "transition_width_10_90_degrees": report.get("transition_width_10_90_degrees"),
            "centroid": report.get("centroid"),
            "azimuthal_normalized_variance": report.get("azimuthal_normalized_variance"),
            "saturation": {"off": report.get("off_saturation_count"), "on": report.get("on_saturation_count")},
        })
        radii = report.get("radial_angle_degrees", [])
        values = report.get("radial_mean_delta", [])
        finite = [(float(x), float(y)) for x, y in zip(radii, values) if y is not None]
        if finite:
            maximum = max(y for _, y in finite) or 1.0
            points = " ".join(
                f"{20 + 760 * min(max(x / 36.0, 0.0), 1.0):.2f},{220 - 190 * max(y, 0.0) / maximum:.2f}"
                for x, y in finite)
            plots.append(
                f'<figure><svg viewBox="0 0 800 240" role="img" aria-label="radial response">'
                f'<path d="M20 220H780M20 20V220" stroke="#888" fill="none"/>'
                f'<polyline points="{points}" stroke="#5cf" fill="none" stroke-width="2"/>'
                f'</svg><figcaption>{html.escape(os.fspath(report_path))}: angular radial response</figcaption></figure>')
    report_json = {"display_preview_can_approve_raw": False, "raw_verdict": verdict, "radial_reports": reports}
    with (output / "dashboard.json").open("w", encoding="utf-8") as stream:
        json.dump(report_json, stream, indent=2, sort_keys=True)
        stream.write("\n")
    document = f"""<!doctype html><meta charset=utf-8><title>Sewer beacon inspection</title>
<style>body{{font:15px system-ui;margin:2rem;background:#111;color:#eee}}.warning{{background:#5b2b00;padding:1rem}}.grid{{display:flex;flex-wrap:wrap;gap:1rem}}figure{{margin:0}}img{{max-width:440px;max-height:300px}}pre{{background:#222;padding:1rem;overflow:auto}}</style>
<h1>Mono 1920×1280 Sewer beacon inspection</h1>
<p class=warning>Display track is simulated auto exposure/tone mapping and is never RAW approval evidence.</p>
{''.join(cards)}<section><h2>Radial plots</h2>{''.join(plots)}</section><section><h2>Radial metrics and validation verdicts</h2><pre>{html.escape(json.dumps(report_json, indent=2, sort_keys=True))}</pre></section>"""
    (output / "index.html").write_text(document, encoding="utf-8")
    return report_json


def parse_args(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=os.fspath(DEFAULT_CONFIG))
    sub = parser.add_subparsers(dest="command", required=True)
    plan = sub.add_parser("plan")
    plan.add_argument("--path-file", required=True)
    plan.add_argument("--output-dir", required=True)
    plan.add_argument("--include-k0", action="store_true")
    plan.add_argument("--execute", action="store_true")
    calibration = sub.add_parser("plan-calibration")
    calibration.add_argument("--path-file", required=True)
    calibration.add_argument("--output-dir", required=True)
    calibration.add_argument("--execute", action="store_true")
    measure = sub.add_parser("measure-planar")
    measure.add_argument("--off", required=True)
    measure.add_argument("--on", required=True)
    measure.add_argument("--manifest", required=True)
    measure.add_argument("--pair-id", required=True)
    measure.add_argument("--output", required=True)
    select = sub.add_parser("select-calibration")
    select.add_argument("--metrics-dir", required=True)
    select.add_argument("--manifest", required=True)
    select.add_argument("--output", required=True)
    validate = sub.add_parser("validate")
    validate.add_argument("root")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    config = load_config(args.config)
    if args.command in ("plan", "plan-calibration"):
        if args.command == "plan-calibration":
            commands = build_calibration_commands(config, args.path_file, args.output_dir)
        else:
            commands = build_capture_commands(config, args.path_file, args.output_dir, args.include_k0)
        print(json.dumps(commands, indent=2))
        if args.execute:
            for command in commands.values():
                subprocess.run(command, check=True)
    elif args.command == "measure-planar":
        report = measure_planar_pair(
            args.off, args.on,
            fixed_global_gain=config["production_raw"]["fixed_global_gain"],
            manifest_path=args.manifest, pair_id=args.pair_id)
        with open(args.output, "w", encoding="utf-8") as stream:
            json.dump(report, stream, indent=2, sort_keys=True, allow_nan=False)
            stream.write("\n")
    elif args.command == "select-calibration":
        metrics = sorted(Path(args.metrics_dir).glob("d*_inner*.json"))
        summary = select_calibration_profile(
            metrics, config, manifest_path=args.manifest)
        with open(args.output, "w", encoding="utf-8") as stream:
            json.dump(summary, stream, indent=2, sort_keys=True, allow_nan=False)
            stream.write("\n")
    else:
        print(json.dumps(validate_capture(args.root, config), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
