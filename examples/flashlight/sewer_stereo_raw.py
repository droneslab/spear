"""Pure calibration, export, and audit helpers for the static sewer stereo set.

The pixels produced here are synthetic RGGB derived from renderer scene-linear
RGB.  They are not native FLIR RAW and do not model sensor noise or sensitivity.
"""
from __future__ import annotations

import hashlib
import html
import io
import json
import math
import matched_beacon
import beacon_power_response
from pathlib import Path

import cv2
import numpy as np
from spear.utils import math_utils
import sewer_capture_quality as quality

VERSION = "spear.sewer_static_stereo_raw.v2"
WIDTH, HEIGHT = 1920, 1200
LEFT_SERIAL, RIGHT_SERIAL = "25366346", "25366344"
EXPOSURES_US = (1000, 2000, 4000, 8000, 16000)
LIGHT_LEVELS = tuple(range(0, 101, 10))
GAIN_DB = 12.0
REFERENCE_EXPOSURE_US = 4000
CODES_PER_LINEAR_AT_REFERENCE = 4096.0
CV_FROM_UE = np.array([[0., 1., 0.], [0., 0., -1.], [1., 0., 0.]])


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_calibration(rig_dir):
    root = Path(rig_dir).resolve()
    rig_path = root / "calibration/rig.json"
    rig = json.loads(rig_path.read_text())
    if rig.get("root_camera") != "flir_left" or rig.get("transform_convention") != (
            "X_secondary = R_root_to_secondary * X_root + T_root_to_secondary; translations are meters"):
        raise ValueError("Unsupported calibration root or transform convention")
    cameras = rig["cameras"]
    for eye, serial in (("flir_left", LEFT_SERIAL), ("flir_right", RIGHT_SERIAL)):
        if cameras[eye]["identity"]["serial"] != serial or cameras[eye]["image_size"] != [WIDTH, HEIGHT]:
            raise ValueError(f"Unexpected {eye} identity or native resolution")
    calibration = {
        "source": str(rig_path), "source_sha256": sha256_file(rig_path),
        "root_camera": "flir_left", "transform_convention": rig["transform_convention"],
        "stereo_rms_px": rig["stereo_rms_px"]["flir_left_to_flir_right"], "cameras": {}}
    for eye in ("flir_left", "flir_right"):
        item = cameras[eye]
        calibration["cameras"][eye] = {
            "serial": item["identity"]["serial"], "image_size": item["image_size"],
            "K": item["K"], "D": item["D"], "rms_px": item["rms_px"],
            "fit_variant": item["fit_variant"]}
    secondary = rig["root_transforms"]["flir_right"]
    calibration["R_left_to_right"] = secondary["R"]
    calibration["T_left_to_right_m"] = secondary["T_m"]
    return calibration


def _ue_rotator_matrix(rotation):
    # FRotator uses the opposite handed sign for roll and pitch.  Keep this
    # delegated to SPEAR's established conversion instead of duplicating it.
    return np.asarray(math_utils.to_numpy_matrix_from_spear_rotator(rotation))


def _matrix_to_ue_rotator(matrix):
    value = math_utils.to_spear_rotator_from_numpy_matrix(np.asarray(matrix))
    return {key.lower(): float(item) for key, item in value.items()}


def stereo_eye_poses(left_pose, calibration):
    """Return eye poses and midpoint light pose in Unreal coordinates (cm)."""
    left_world_r = _ue_rotator_matrix(left_pose["rotation"])
    left_world_c = np.array([left_pose["location"][k] for k in "xyz"], dtype=float)
    r_cv = np.asarray(calibration["R_left_to_right"], dtype=float)
    t_cv_m = np.asarray(calibration["T_left_to_right_m"], dtype=float)
    right_center_left_cv_m = -r_cv.T @ t_cv_m
    right_center_left_ue_cm = CV_FROM_UE.T @ right_center_left_cv_m * 100.0
    right_relative_r_ue = CV_FROM_UE.T @ r_cv.T @ CV_FROM_UE
    right_world_c = left_world_c + left_world_r @ right_center_left_ue_cm
    right_world_r = left_world_r @ right_relative_r_ue
    left = {"location": dict(left_pose["location"]), "rotation": dict(left_pose["rotation"])}
    right = {"location": dict(zip("xyz", map(float, right_world_c))),
             "rotation": _matrix_to_ue_rotator(right_world_r)}
    midpoint = (left_world_c + right_world_c) * 0.5
    light = {"location": dict(zip("xyz", map(float, midpoint))),
             "rotation": dict(left_pose["rotation"])}
    return {"left": left, "right": right, "light": light,
            "baseline_m": float(np.linalg.norm(right_center_left_cv_m)),
            "right_center_in_left_cv_m": right_center_left_cv_m.tolist(),
            "right_rotation_in_left_cv": r_cv.T.tolist()}


def lens_warp(calibration_eye, overscan=1.12, render_scale=1):
    """Build destination-distorted -> overscanned pinhole source maps."""
    if not math.isfinite(overscan) or overscan <= 1.0:
        raise ValueError("overscan must be finite and greater than one")
    if type(render_scale) is not int or render_scale not in (1,2):
        raise ValueError('render_scale must be 1 or 2')
    k = np.asarray(calibration_eye["K"], dtype=np.float64)
    d = np.asarray(calibration_eye["D"], dtype=np.float64)
    render_width = int(math.ceil(WIDTH * overscan / 2.0) * 2)
    render_height = int(math.ceil(HEIGHT * overscan / 2.0) * 2)
    pad_x, pad_y = (render_width - WIDTH) / 2.0, (render_height - HEIGHT) / 2.0
    render_k = k.copy()
    render_k[0, 2] += pad_x
    render_k[1, 2] += pad_y
    grid_x, grid_y = np.meshgrid(np.arange(WIDTH, dtype=np.float32),
                                 np.arange(HEIGHT, dtype=np.float32))
    distorted = np.stack((grid_x, grid_y), axis=-1).reshape(-1, 1, 2)
    ideal = cv2.undistortPoints(distorted, k, d).reshape(HEIGHT, WIDTH, 2)
    map_x = (ideal[..., 0] * render_k[0, 0] + render_k[0, 2]).astype(np.float32)
    map_y = (ideal[..., 1] * render_k[1, 1] + render_k[1, 2]).astype(np.float32)
    if map_x.min() < 0 or map_y.min() < 0 or map_x.max() > render_width - 1 or map_y.max() > render_height - 1:
        raise ValueError("Configured overscan does not contain the calibrated lens warp")
    if render_scale==2:
        render_k[:2,:]*=2
        render_k[:2,2]+=.5  # area-resampling pixel-center convention
    return {"width": render_width*render_scale, "height": render_height*render_scale, "K": render_k,
            "render_scale":render_scale,"base_width":render_width,"base_height":render_height,
            "map_x": map_x, "map_y": map_y, "overscan": float(overscan),
            "map_sha256": hashlib.sha256(map_x.tobytes() + map_y.tobytes()).hexdigest(),
            "bounds": [float(map_x.min()), float(map_y.min()), float(map_x.max()), float(map_y.max())]}


def unreal_projection_matrix(k, width, height, near_cm=10.0):
    """UE row-vector, reversed-Z, infinite-far off-axis projection matrix.

    OpenCV ``cx,cy`` are continuous pixel-center coordinates (integer values
    identify pixel centers). UE maps NDC to continuous raster coordinates as
    ``x=W*(ndc_x/2+.5), y=H*(.5-ndc_y/2)``. Thus the optical axis must have
    NDC ``(2*cx/W-1, 1-2*cy/H)``. No half-pixel term is introduced.
    """
    k = np.asarray(k, dtype=float)
    fx, fy, cx, cy = k[0, 0], k[1, 1], k[0, 2], k[1, 2]
    return np.array([[2 * fx / width, 0, 0, 0], [0, 2 * fy / height, 0, 0],
                     [2 * cx / width - 1, 1 - 2 * cy / height, 0, 1],
                     [0, 0, near_cm, 0]], dtype=np.float64)


def rhi_projection_candidates(matrix):
    """Possible UE AdjustProjectionMatrixForRHI results for desktop RHIs."""
    source = np.asarray(matrix, dtype=float)
    candidates = []
    for sign_y in (-1.0, 1.0):
        for min_clip_z in (-1.0, 0.0):
            scale = np.diag((1.0, sign_y, 1.0 - min_clip_z, 1.0))
            translate = np.eye(4)
            translate[3, 2] = min_clip_z
            candidates.append(source @ scale @ translate)
    return candidates


def ue_ndc_to_pixel(ndc_x, ndc_y, width, height):
    """UE viewport mapping used for independent projection acceptance tests."""
    return width * (float(ndc_x) * .5 + .5), height * (.5 - float(ndc_y) * .5)


def warp_linear_rgb(rendered_rgba, warp):
    image = np.asarray(rendered_rgba)
    if image.shape[:2] != (warp["height"], warp["width"]) or image.ndim != 3 or image.shape[2] < 3:
        raise ValueError("Overscan render has unexpected shape")
    rgb = np.asarray(image[..., :3], dtype=np.float32)
    if warp.get('render_scale',1)>1:
        rgb=cv2.resize(rgb,(warp['base_width'],warp['base_height']),interpolation=cv2.INTER_AREA)
    return cv2.remap(rgb, warp["map_x"], warp["map_y"], cv2.INTER_LINEAR,
                     borderMode=cv2.BORDER_CONSTANT, borderValue=0)


def rggb_from_linear(linear_rgb, exposure_us):
    image = np.asarray(linear_rgb, dtype=np.float64)
    if image.shape != (HEIGHT, WIDTH, 3) or not np.isfinite(image).all():
        raise ValueError("Expected finite native-resolution scene-linear RGB")
    scale = CODES_PER_LINEAR_AT_REFERENCE * float(exposure_us) / REFERENCE_EXPOSURE_US
    mosaic = np.empty((HEIGHT, WIDTH), dtype=np.float64)
    mosaic[0::2, 0::2] = image[0::2, 0::2, 0]
    mosaic[0::2, 1::2] = image[0::2, 1::2, 1]
    mosaic[1::2, 0::2] = image[1::2, 0::2, 1]
    mosaic[1::2, 1::2] = image[1::2, 1::2, 2]
    return np.clip(np.floor(np.maximum(mosaic, 0) * scale + 0.5), 0, 65535).astype(np.uint16)


def canonical_stem(dataset_name, power_percent, exposure_us, eye):
    return (f"{dataset_name}_P{power_percent / 100:.2f}_E{exposure_us:06d}_"
            f"G{GAIN_DB:05.2f}_R001_{eye}")


def export_parent(root, dataset_name, location, power_percent, eye, linear_rgb, provenance,
                  renderer_rgba=None, warp=None):
    root = Path(root)
    parent_dir = root / "parents_fp16" / location / f"P{power_percent / 100:.2f}"
    original_dir = root / "renderer_originals_fp16" / location / f"P{power_percent / 100:.2f}"
    parent_dir.mkdir(parents=True, exist_ok=True)
    original_dir.mkdir(parents=True, exist_ok=True)
    parent_path = parent_dir / f"{dataset_name}_{location}_P{power_percent / 100:.2f}_{eye}_linear_rgb.npy"
    # The saved FP16 array is the authoritative shared parent. Quantization of
    # every exposure starts from these exact persisted values.
    parent_linear = np.asarray(linear_rgb, dtype="<f2")
    np.save(parent_path, parent_linear, allow_pickle=False)
    parent_hash = sha256_file(parent_path)
    if renderer_rgba is None:
        # Unit-level callers may supply an already-native identity derivation.
        renderer_rgba = np.concatenate(
            (parent_linear, np.ones(parent_linear.shape[:2] + (1,), dtype="<f2")), axis=2)
    original = np.asarray(renderer_rgba, dtype="<f2")
    if original.ndim != 3 or original.shape[2] != 4:
        raise ValueError("Renderer original must be overscanned RGBA Float16")
    original_path = original_dir / f"{dataset_name}_{location}_P{power_percent / 100:.2f}_{eye}_rgba.npy"
    np.save(original_path, original, allow_pickle=False)
    original_hash = sha256_file(original_path)
    outputs = []
    for exposure_us in EXPOSURES_US:
        folder = root / location / f"P{power_percent / 100:.2f}"
        folder.mkdir(parents=True, exist_ok=True)
        stem = canonical_stem(f"{dataset_name}_{location}", power_percent, exposure_us, eye)
        raw_path = folder / f"{stem}.npy"
        raw = rggb_from_linear(parent_linear, exposure_us)
        np.save(raw_path, raw, allow_pickle=False)
        metadata = {
            "schema_version": "1.0.0",
            "synthetic_provenance": {"synthetic": True,
                "reference_serial": LEFT_SERIAL if eye == "left" else RIGHT_SERIAL,
                "statement": "renderer-derived synthetic RGGB; not hardware acquisition"},
            "camera": {"role": eye, "reference_serial": LEFT_SERIAL if eye == "left" else RIGHT_SERIAL,
                       "gain_db": GAIN_DB, "cfa": "RGGB"},
            "capture": {"location": location, "exposure_us": exposure_us, "repeat": 1,
                        "transaction_identity": provenance["transaction_identity"]},
            "light": {"power_percent": power_percent, "intensity_cd": beacon_power_response.intensity(power_percent,provenance.get('power_response')),
                      "power_response": provenance.get('power_response'),
                      "inner_half_angle_degrees": provenance.get('actual_inner_half_angle_degrees',26.0),
                      "outer_half_angle_degrees": provenance.get('actual_outer_half_angle_degrees',30.0),
                      "matched_beacon": provenance.get('matched_beacon')},
            "raw": {"format": "RGGB", "dtype": "uint16", "shape": [HEIGHT, WIDTH],
                    "sha256": sha256_file(raw_path), "clipped_count": int(np.count_nonzero(raw == 65535))},
            "parent": {"path": str(parent_path.relative_to(root)), "sha256": parent_hash,
                       "shared_by_five_exposures": True, "dtype": "float16", "domain": "distorted scene-linear RGB"},
            "renderer_original": {"path": str(original_path.relative_to(root)), "sha256": original_hash,
                                  "dtype": "float16", "channels": "RGBA", "untouched": True},
            "derivation": {"chain": ["renderer_original_rgba", "calibrated_lens_warp",
                                      "distorted_linear_rgb", "RGGB_sampling", "exposure_scaling"],
                           "lens_map_sha256": None if warp is None else warp["map_sha256"]},
            "conversion": {"codes_per_scene_linear_unit_at_4000us": CODES_PER_LINEAR_AT_REFERENCE,
                           "formula": "round_clip(max(linear,0)*4096*exposure_us/4000)",
                           "normalization": None, "noise_model": None},
            "capture_provenance": provenance}
        meta_path = folder / f"{stem}_metadata.json"
        integration = provenance.get('sample_integration')
        if integration is not None:
            metadata['renderer_original']['role'] = 'last native constituent, not the integrated mean'
            metadata['derivation']['sample_integration'] = integration
            metadata['derivation']['chain'] = ['native_renderer_constituents',
                'calibrated_lens_warp_each', 'per_sample_FP16', 'FP64_arithmetic_mean_to_FP16',
                'RGGB_sampling', 'exposure_scaling']
        meta_path.write_text(json.dumps(metadata, indent=2, sort_keys=True) + "\n")
        outputs.append({"raw": str(raw_path.relative_to(root)), "metadata": str(meta_path.relative_to(root)),
                        "metadata_sha256": sha256_file(meta_path)})
    return {"parent": str(parent_path.relative_to(root)), "parent_sha256": parent_hash,
            "renderer_original": str(original_path.relative_to(root)),
            "renderer_original_sha256": original_hash,
            "capture_provenance": provenance, "outputs": outputs}


def audit_parent_record(root, record, warp=None):
    """Independently hash/recompute one parent and its five exposure children."""
    root = Path(root).resolve()
    parent_path = root / record["parent"]
    if sha256_file(parent_path) != record["parent_sha256"]:
        raise ValueError("Parent hash mismatch")
    original_path = root / record["renderer_original"]
    if sha256_file(original_path) != record["renderer_original_sha256"]:
        raise ValueError("Renderer original hash mismatch")
    original = np.load(original_path, allow_pickle=False)
    if original.dtype != np.dtype("<f2") or original.ndim != 3 or original.shape[2] != 4:
        raise ValueError("Invalid renderer original array")
    linear = np.load(parent_path, allow_pickle=False)
    if linear.shape != (HEIGHT, WIDTH, 3) or linear.dtype != np.dtype("<f2"):
        raise ValueError("Invalid parent array")
    clipped = 0
    if len(record["outputs"]) != len(EXPOSURES_US):
        raise ValueError("Parent must have exactly five ideal exposures")
    observed_exposures = []
    for output in record["outputs"]:
        if sha256_file(root / output["metadata"]) != output["metadata_sha256"]:
            raise ValueError("Metadata hash mismatch")
        metadata = json.loads((root / output["metadata"]).read_text())
        observed_exposures.append(metadata["capture"]["exposure_us"])
        if (metadata["parent"]["path"] != record["parent"] or
                metadata["parent"]["sha256"] != record["parent_sha256"]):
            raise ValueError("Child metadata does not identify its shared parent")
        if (metadata["renderer_original"]["path"] != record["renderer_original"] or
                metadata["renderer_original"]["sha256"] != record["renderer_original_sha256"]):
            raise ValueError("Child metadata does not identify its renderer original")
        provenance = record["capture_provenance"]
        if metadata['light'].get('matched_beacon') != provenance.get('matched_beacon'):
            raise ValueError('Child matched beam evidence differs from parent')
        if provenance.get('matched_beacon') is not None:
            matched_beacon.require_cones(provenance)
            for key in ('inner_half_angle_degrees','outer_half_angle_degrees'):
                if metadata['light'][key] != provenance['actual_'+key]:
                    raise ValueError('Child beam support differs from runtime')
        if metadata.get('derivation',{}).get('sample_integration') != provenance.get('sample_integration'):
            raise ValueError('Child integration provenance mismatch')
        if provenance.get('sample_integration') is not None and metadata['renderer_original'].get('role') != 'last native constituent, not the integrated mean':
            raise ValueError('Integrated parent mislabels representative original')
        expected_stem = canonical_stem(provenance["dataset_name"],
            provenance["power_percent"], metadata["capture"]["exposure_us"], provenance["eye"])
        if Path(output["raw"]).stem != expected_stem:
            raise ValueError("RAW filename does not follow declared P/E/G/R/eye naming")
        raw_path = root / output["raw"]
        if sha256_file(raw_path) != metadata["raw"]["sha256"]:
            raise ValueError("RAW hash mismatch")
        if (metadata["camera"] != {"role": provenance["eye"],
                "reference_serial": LEFT_SERIAL if provenance["eye"] == "left" else RIGHT_SERIAL,
                "gain_db": GAIN_DB, "cfa": "RGGB"}):
            raise ValueError("Camera metadata mismatch")
        expected_serial = LEFT_SERIAL if provenance["eye"] == "left" else RIGHT_SERIAL
        if (metadata.get("synthetic_provenance", {}).get("synthetic") is not True or
                metadata["synthetic_provenance"].get("reference_serial") != expected_serial):
            raise ValueError("Synthetic provenance/reference serial mismatch")
        if (metadata["capture"]["location"] != provenance["location"] or
                metadata["capture"]["transaction_identity"] != provenance["transaction_identity"] or
                metadata["light"]["power_percent"] != provenance["power_percent"] or
                metadata['light'].get('power_response') != provenance.get('power_response') or
                not math.isclose(metadata["light"]["intensity_cd"], beacon_power_response.intensity(provenance["power_percent"],provenance.get('power_response')))):
            raise ValueError("Capture/light metadata mismatch")
        expected_raw = rggb_from_linear(linear, metadata["capture"]["exposure_us"])
        actual = np.load(raw_path, allow_pickle=False)
        if actual.dtype != np.uint16 or actual.shape != (HEIGHT, WIDTH):
            raise ValueError("RAW dtype or shape mismatch")
        if (metadata["raw"].get("format") != "RGGB" or
                metadata["raw"].get("dtype") != "uint16" or
                metadata["raw"].get("shape") != [HEIGHT, WIDTH] or
                metadata["raw"].get("clipped_count") != int(np.count_nonzero(actual == 65535))):
            raise ValueError("RAW metadata mismatch")
        if not np.array_equal(actual, expected_raw):
            raise ValueError("RAW does not recompute from declared parent")
        clipped += int(np.count_nonzero(actual == 65535))
    if tuple(observed_exposures) != EXPOSURES_US:
        raise ValueError("Exposure ladder is incomplete, duplicated, or reordered")
    integration = record['capture_provenance'].get('sample_integration')
    if integration is not None and warp is None:
        raise ValueError('Integrated parent requires its calibrated warp')
    if warp is not None:
        if integration is not None:
            from integrated_stereo_capture import audit_block
            derived = audit_block(root,integration,record['capture_provenance']['eye'],warp,
                                  record['capture_provenance'],record['renderer_original_sha256'])
        else:
            derived = warp_linear_rgb(original, warp).astype("<f2")
        if not np.array_equal(derived, linear):
            raise ValueError("Distorted parent does not derive from renderer original")
    return {"raw_checked": len(record["outputs"]), "clipped": clipped}


def validate_parent_key_matrix(records, location_ids, powers=LIGHT_LEVELS):
    """Reject duplicate, missing, or extra location/power/eye parents."""
    expected = {(location, power, eye) for location in location_ids
                for power in powers for eye in ("left", "right")}
    observed = [(item["capture_provenance"]["location"],
                 item["capture_provenance"]["power_percent"],
                 item["capture_provenance"]["eye"]) for item in records]
    if len(observed) != len(set(observed)) or set(observed) != expected:
        raise ValueError("Parent matrix contains duplicate, missing, or extra location/power/eye keys")
    return expected


def _audit_gate_artifacts(root, groups, warps=None):
    for eyes in groups.values():
        for eye, files in eyes.items():
            for prefix in ("renderer_original", "warped"):
                if sha256_file(root / files[prefix]) != files[f"{prefix}_sha256"]:
                    raise ValueError("Gate evidence hash mismatch")
            if files.get('sample_integration') is not None:
                if warps is None:
                    raise ValueError('Integrated gate requires calibrated warps')
                from integrated_stereo_capture import audit_block
                derived = audit_block(root, files['sample_integration'], eye, warps[eye],
                    files['runtime_record'], files['renderer_original_sha256'])
                if not np.array_equal(derived, np.load(root / files['warped'], allow_pickle=False)):
                    raise ValueError('Gate pixels do not derive from native constituents')


def audit_dataset(root):
    root = Path(root).resolve()
    manifest = json.loads((root / "manifest.json").read_text())
    if manifest.get("contract_version") != VERSION or manifest.get("status") != "complete":
        raise ValueError("Dataset is not a complete v2 capture; legacy data lacks per-state convergence/repeat acceptance")
    quality.require_frozen(manifest)
    policy = manifest['resolved_capture_policy']
    if policy.get('quality_version') != 2 or not policy.get('render_dependencies_sha256'):
        raise ValueError('Missing renderer dependency/quality binding')
    if sha256_file(root / "calibration/rig.json") != manifest["calibration"]["source_sha256"]:
        raise ValueError("Packaged calibration hash mismatch")
    if sha256_file(root / "pose_manifest.json") != manifest["pose_manifest_sha256"]:
        raise ValueError("Pose manifest hash mismatch")
    packaged_calibration = load_calibration(root)
    for eye in ("left", "right"):
        warp = lens_warp(packaged_calibration["cameras"][f"flir_{eye}"],
                         manifest["warps"][eye]["overscan"])
        declared = manifest["warps"][eye]
        if warp["map_sha256"] != declared["map_sha256"] or warp["bounds"] != declared["bounds"]:
            raise ValueError("Lens map evidence does not recompute from packaged calibration")
        projection = unreal_projection_matrix(warp["K"], warp["width"], warp["height"])
        if not np.array_equal(projection, np.asarray(declared["projection_matrix"])):
            raise ValueError("Off-axis projection does not recompute from calibrated intrinsics")
    location_ids = [item["id"] for item in manifest["locations"]]
    if len(location_ids) != 5 or len(set(location_ids)) != 5:
        raise ValueError("Full dataset requires exactly five unique locations")
    if tuple(manifest["light_levels_percent"]) != LIGHT_LEVELS:
        raise ValueError("Full dataset requires the exact 0..100 power ladder")
    binding = manifest.get("accepted_preflight")
    resolved_policy_sha = hashlib.sha256(json.dumps(
        manifest["resolved_capture_policy"], sort_keys=True,
        separators=(",", ":")).encode()).hexdigest()
    if resolved_policy_sha != manifest.get("resolved_capture_policy_sha256"):
        raise ValueError("Resolved capture policy hash mismatch")
    if not binding or binding.get("binding_sha256") != preflight_binding_sha256(
            binding["calibration_sha256"], binding["pose_manifest_sha256"],
            binding["config_sha256"], binding["capture_binary_sha256"],
            binding["resolved_capture_policy_sha256"]):
        raise ValueError("Full dataset lacks a valid independently produced preflight binding")
    if (binding["calibration_sha256"] != manifest["calibration"]["source_sha256"] or
            binding["pose_manifest_sha256"] != manifest["pose_manifest_sha256"] or
            binding["config_sha256"] != manifest["config_sha256"] or
            binding["capture_binary_sha256"] != manifest["capture_binary_sha256"] or
            binding["resolved_capture_policy_sha256"] != manifest["resolved_capture_policy_sha256"]):
        raise ValueError("Preflight binding does not match full capture inputs")
    artifact = manifest.get("accepted_preflight_artifact")
    if not artifact or sha256_file(root / artifact["path"]) != artifact["sha256"]:
        raise ValueError("Packaged preflight artifact hash mismatch")
    packaged_preflight = json.loads((root / artifact["path"]).read_text())
    if (packaged_preflight.get("preflight_binding") != binding or
            set(packaged_preflight.get("asymmetric_chart", {}).get("artifacts", {})) != {"left", "right"} or
            packaged_preflight.get("status") != "preflight_complete"):
        raise ValueError("Packaged preflight evidence does not support full capture")
    for files in packaged_preflight["asymmetric_chart"].get("artifacts", {}).values():
        for filename, expected_sha in files.items():
            if sha256_file(root / "accepted_preflight_chart_evidence" / filename) != expected_sha:
                raise ValueError("Packaged chart pixel evidence hash mismatch")
    # Recompute acceptance from packaged pixels and calibration. Do not trust
    # the editable preflight manifest's verdict or reported measurements.
    import sewer_stereo_chart as chart
    chart_originals, chart_warps = {}, {}
    for eye, files in packaged_preflight["asymmetric_chart"]["artifacts"].items():
        names = [name for name in files if "renderer_rgba_fp16" in name]
        if len(names) != 1:
            raise ValueError("Packaged chart renderer evidence is incomplete")
        chart_originals[eye] = np.load(
            root / "accepted_preflight_chart_evidence" / names[0], allow_pickle=False)
        chart_warps[eye] = lens_warp(packaged_calibration["cameras"][f"flir_{eye}"],
                                     manifest["warps"][eye]["overscan"])
    if chart.assess(chart_originals, packaged_calibration, chart_warps).get("verified") is not True:
        raise ValueError("Packaged chart pixels did not independently verify")
    expected_keys = validate_parent_key_matrix(manifest["parents"], location_ids)
    expected = len(expected_keys)
    if len(manifest["parents"]) != expected:
        raise ValueError("Expected 110 FP16 stereo parents")
    checked_raw, clipped = 0, 0
    transactions = {}
    for record in manifest["parents"]:
        provenance = record["capture_provenance"]
        result = audit_parent_record(
            root, record, lens_warp(packaged_calibration["cameras"][f"flir_{provenance['eye']}"],
                                    manifest["warps"][provenance["eye"]]["overscan"]))
        key = (provenance["location"], provenance["power_percent"])
        transactions.setdefault(key, []).append(provenance["transaction_identity"])
        checked_raw += result["raw_checked"]
        clipped += result["clipped"]
    if checked_raw != expected * len(EXPOSURES_US):
        raise ValueError("Expected 550 RAW images")
    for key, ids in transactions.items():
        if len(ids) != 2 or len(set(ids)) != 1:
            raise ValueError(f"Stereo transaction mismatch: {key}")
    geometry = manifest["geometry_evidence"]
    if len(geometry["records"]) != len(manifest["locations"]) * len(LIGHT_LEVELS):
        raise ValueError("Geometry/runtime evidence count does not match 55 stereo captures")
    if (not geometry["projection_applied_verified"] or
            not geometry.get("asymmetric_chart_verified") or
            not geometry["calibrated_transforms_applied_verified"]):
        raise ValueError("Geometry was not truthfully verified at runtime")
    if not manifest["freeze_evidence"]["verified"] or not manifest["residual_lighting_evidence"]["pass"]:
        raise ValueError("Freeze or residual-lighting gate failed")
    pixel_stability = manifest["freeze_evidence"]["pixel_stability"]
    _audit_gate_artifacts(root, pixel_stability["artifacts"])
    for eye, measurement in pixel_stability["measurements"].items():
        a = np.load(root / pixel_stability["artifacts"]["a"][eye]["warped"],
                    allow_pickle=False).astype(np.float32)
        b = np.load(root / pixel_stability["artifacts"]["b"][eye]["warped"],
                    allow_pickle=False).astype(np.float32)
        absolute = float(np.mean(np.abs(b - a)))
        relative = absolute / max(float(np.mean(np.abs(a))), 1.e-6)
        delta = np.abs(b - a)
        p99_signal = max(float(np.percentile(np.abs(a), 99)), 1.e-6)
        p99 = float(np.percentile(delta, 99)) / p99_signal
        changed_fraction = float(np.mean(delta > .01 * p99_signal))
        if not quality.stable(quality.metrics(a, b), policy):
            raise ValueError('Pixel-stability thresholds failed independently')
        if (not math.isclose(absolute, measurement["absolute_mean_change"], abs_tol=1.e-12) or
                not math.isclose(relative, measurement["relative_mean_change"], abs_tol=1.e-12) or
                not math.isclose(p99, measurement["p99_delta_over_p99_signal"], abs_tol=1.e-12) or
                not math.isclose(changed_fraction,
                    measurement["changed_fraction_above_1_percent_p99_signal"], abs_tol=1.e-12) or
                measurement["pass"] is not True):
            raise ValueError("Pixel-stability evidence does not recompute")
    for residual in manifest["residual_lighting_evidence"]["records"]:
        _audit_gate_artifacts(root, residual["artifacts"])
        last_key = sorted((key for key in residual["artifacts"] if key.startswith("off_transition_")),
                          key=lambda key: int(key.rsplit("_", 1)[1]))[-1]
        for eye in ("left", "right"):
            reference = np.load(root / residual["artifacts"]["off_reference"][eye]["warped"],
                                allow_pickle=False).astype(np.float32)
            settled = np.load(root / residual["artifacts"][last_key][eye]["warped"],
                              allow_pickle=False).astype(np.float32)
            beacon_on = np.load(root / residual["artifacts"]["beacon_on"][eye]["warped"],
                                allow_pickle=False).astype(np.float32)
            absolute = float(np.mean(np.abs(settled - reference)))
            relative = absolute / max(float(np.mean(np.abs(beacon_on - reference))), 1.e-6)
            dark_relative = absolute / max(float(np.mean(np.abs(reference))), 1.e-6)
            if (absolute > policy['residual_absolute_threshold'] or
                    relative > policy['residual_threshold'] or
                    dark_relative > policy['dark_relative_threshold']):
                raise ValueError('Independent dark/reference lighting threshold failed')
            if (not math.isclose(absolute, residual["absolute_mean_error_by_eye"][eye], abs_tol=1.e-12) or
                    not math.isclose(relative,
                        residual["residual_fraction_of_beacon_signal_by_eye"][eye], abs_tol=1.e-12)):
                raise ValueError("Residual-lighting evidence does not recompute")
        if (max(residual["absolute_mean_error_by_eye"].values()) > residual["absolute_threshold"] or
                max(residual["residual_fraction_of_beacon_signal_by_eye"].values()) > residual["relative_threshold"] or
                residual["pass"] is not True):
            raise ValueError("Residual-lighting thresholds failed")
    for record in geometry["records"]:
        quality.require_light(record['actual_light_properties'])
        expected_cd = beacon_power_response.intensity(record["power_percent"],record.get('power_response'))
        if not math.isclose(float(record["actual_intensity_cd"]), expected_cd, abs_tol=1.e-3):
            raise ValueError("Runtime light intensity mismatch")
        matched_beacon.require_cones(record)
        if "candela" not in str(record["actual_intensity_units"]).lower():
            raise ValueError("Runtime light intensity units are not candelas")
        ids = record["engine_frame_identities"]
        if ids["left"] != ids["right"]:
            raise ValueError("Stereo eyes differ in engine frame identity")
        for eye in ("left", "right"):
            effective = record["effective_projection"][eye]
            declared = manifest["warps"][eye]
            k = np.asarray(declared["K"], dtype=float)
            expected_matrix = unreal_projection_matrix(
                k, declared["width"], declared["height"])
            if (not np.array_equal(np.asarray(effective["requested_K"]), k) or
                    not any(np.allclose(np.asarray(effective["matrix"]), candidate,
                                        atol=2.e-5, rtol=0)
                            for candidate in rhi_projection_candidates(expected_matrix)) or
                    effective["readback_size"] != [declared["width"], declared["height"]] or
                    record["projection_runtime"][eye].get("actual") is not True):
                raise ValueError("Effective renderer projection evidence mismatch")
    audit_quality_evidence(root, manifest)
    return {"verdict": "pass", "parents_checked": expected, "raw_images_checked": checked_raw,
            "stereo_pairs_checked": checked_raw // 2, "clipped_samples": clipped,
            "manifest_sha256": sha256_file(root / "manifest.json"),
            "calibration_sha256": manifest["calibration"]["source_sha256"],
            "checks": ["hashes", "parent recompute", "geometry/projection", "stereo synchronization",
                       "intensity", "exposure ratios", "clipping", "freeze", "residual lighting"]}


def audit_quality_evidence(root, manifest):
    """Recompute every state and reverse sweep from durable pixels, not pass flags."""
    root = Path(root)
    policy = manifest['resolved_capture_policy']
    warps = None
    if policy.get('native_samples_per_capture', 1) > 1:
        calibration = load_calibration(root)
        warps = {eye: lens_warp(calibration['cameras']['flir_'+eye], manifest['overscan'])
                 for eye in ('left', 'right')}
    expected = {(loc['id'], power) for loc in manifest['locations']
                for power in manifest['light_levels_percent']}
    for name, value in policy.get('offline_lumen_cvars', {}).items():
        read = manifest.get('offline_lumen_quality_readback', {}).get(name, {})
        if not read.get('readback_ok') or read.get('value') != value:
            raise ValueError('Offline Lumen sampling settings did not verify')
    states = manifest['convergence_evidence']
    world_times = [float(r['world_times'][e]['actual']) for r in manifest['geometry_evidence']['records']
                   for e in ('left', 'right')]
    if not world_times or not all(math.isfinite(t) for t in world_times):
        raise ValueError('Missing frozen export time')
    keys = [(r['location'], r['power_percent'], r['sweep']) for r in states]
    if len(keys) != len(set(keys)) or set(keys) != {(*k, s) for k in expected for s in ('ascending', 'descending')}:
        raise ValueError('Incomplete per-state convergence evidence')
    state_last = {}
    for record in states:
        groups = record['artifacts']
        runtime = record['runtime_records']
        if len(runtime) != 3:
            raise ValueError('Missing convergence runtime records')
        for frame in runtime:
            quality.require_light(frame['actual_light_properties'])
            if frame['location'] != record['location'] or frame['power_percent'] != record['power_percent']:
                raise ValueError('Convergence runtime state mismatch')
            for eye in ('left', 'right'):
                read = frame['world_times'][eye]
                if read.get('state') != 'verified' or not math.isfinite(float(read['actual'])) or abs(float(read['actual']) - world_times[0]) > 1.e-6:
                    raise ValueError('World time advanced during convergence/repeat')
        if set(groups) != {'0', '1', '2'} or not max(3, policy['lumen_settle_captures']) <= record['captures'] <= policy['max_settle_captures']:
            raise ValueError('Invalid convergence window')
        for i, frame in enumerate(runtime):
            for eye in ('left', 'right'):
                files = groups[str(i)][eye]
                integration = frame.get('sample_integration')
                if (integration != files.get('sample_integration') or
                        (integration or {}).get('sample_count', 1) != policy.get('native_samples_per_capture', 1) or
                        (integration is not None and files.get('runtime_record') != frame)):
                    raise ValueError('Gate integration does not join runtime/policy')
        _audit_gate_artifacts(root, groups, warps)
        if warps is not None:
            from integrated_stereo_capture import require_disjoint_blocks
            require_disjoint_blocks(root, [frame['sample_integration'] for frame in runtime])
        for eye in ('left', 'right'):
            frames = [np.load(root / groups[str(i)][eye]['warped'], allow_pickle=False) for i in range(3)]
            if not all(quality.stable(quality.metrics(frames[a], frames[b]), policy)
                       for a, b in ((0, 1), (1, 2), (0, 2))):
                raise ValueError('Per-state pixels did not converge')
            state_last[(record['location'], record['power_percent'], record['sweep'], eye)] = groups['2'][eye]
    parents = {(p['capture_provenance']['location'], p['capture_provenance']['power_percent'],
                p['capture_provenance']['eye']): p for p in manifest['parents']}
    residuals = {r['location']: r for r in manifest['residual_lighting_evidence']['records']}
    if set(residuals) != {loc for loc, _ in expected} or len(residuals) != len(manifest['residual_lighting_evidence']['records']):
        raise ValueError('Incomplete dark-reference matrix')
    for residual in residuals.values():
        # The off-reference is not part of the ascending/descending matrix.
        # Verify its durable pixels too, before using them as a baseline.
        _audit_gate_artifacts(root, residual['artifacts'], warps)
    repeats = manifest['repeat_evidence']
    if len(repeats) != len(expected) or {(r['location'], r['power_percent']) for r in repeats} != expected:
        raise ValueError('Incomplete reverse sweep')
    for record in repeats:
        loc, power = record['location'], record['power_percent']
        _audit_gate_artifacts(root, {'repeat': record['artifacts']}, warps)
        for eye in ('left', 'right'):
            parent = parents[(loc, power, eye)]
            a = np.load(root / parent['parent'], allow_pickle=False)
            b = np.load(root / record['artifacts'][eye]['warped'], allow_pickle=False)
            for sweep, sha in [('ascending', parent['parent_sha256']),
                               ('descending', record['artifacts'][eye]['warped_sha256'])]:
                if sha != state_last[(loc, power, sweep, eye)]['warped_sha256']:
                    raise ValueError('Export/repeat pixels do not join converged state')
            m = quality.metrics(a, b)
            if m['relative_mean_change'] > policy['repeat_relative_threshold'] or m['absolute_mean_change'] > policy['residual_absolute_threshold']:
                raise ValueError('Reverse sweep changed pixels')
            if power == 0:
                dark = np.load(root / residuals[loc]['artifacts']['off_reference'][eye]['warped'], allow_pickle=False)
                for frame in (a, b):
                    if quality.metrics(dark, frame)['relative_mean_change'] > policy['dark_relative_threshold']:
                        raise ValueError('Exported dark reference drift')
    warmups = manifest['texture_warmup_evidence']
    if {r['location'] for r in warmups if r['frames'] >= policy['main_view_warmup_frames']} != {loc for loc, _ in expected}:
        raise ValueError('Missing per-location main-view warmup')


def preflight_binding_sha256(calibration_sha256, pose_manifest_sha256, config_sha256,
                             capture_binary_sha256, resolved_capture_sha256):
    payload = "\n".join((calibration_sha256, pose_manifest_sha256, config_sha256,
                         capture_binary_sha256, resolved_capture_sha256)).encode("ascii")
    return hashlib.sha256(payload).hexdigest()


def _preview_png(raw, clipping_mask=False):
    if clipping_mask:
        display = np.zeros((*raw.shape, 4), dtype=np.uint8)
        display[np.asarray(raw) == 65535] = (255, 0, 255, 255)
        ok, png = cv2.imencode('.png', display)
        if not ok:
            raise RuntimeError('Clipping mask encoding failed')
        return png.tobytes()
    # OpenCV Bayer demosaic supports uint8/uint16, not float32.
    rgb16 = cv2.cvtColor(np.asarray(raw, dtype=np.uint16), cv2.COLOR_BayerRGGB2RGB)
    image = rgb16.astype(np.float32) / 65535.0
    # Fixed, labeled display curve; this never changes RAW or normalizes a frame.
    display = np.clip(np.power(np.clip(image, 0, 1), 1 / 2.2) * 255, 0, 255).astype(np.uint8)
    ok, png = cv2.imencode(".png", cv2.cvtColor(display, cv2.COLOR_RGB2BGR))
    if not ok:
        raise RuntimeError("Preview encoding failed")
    return png.tobytes()


def write_browser(root):
    root = Path(root).resolve()
    manifest = json.loads((root / "manifest.json").read_text())
    power_response = manifest.get('resolved_capture_policy', {}).get('beacon_power_response')
    power_candela = [beacon_power_response.intensity(power, power_response)
                     for power in manifest['light_levels_percent']]
    legacy_note = ('Legacy v1 captures lack explicit nonlinear power-response provenance; '
                   'displayed candela uses the historical 34 cd/% mapping.'
                   if power_response is None else
                   'Candela values use the capture\'s recorded experimental power-response curve.')
    preview_root = root / "previews_v2"
    preview_root.mkdir(exist_ok=True)
    statistics = {}
    for location in manifest["locations"]:
        for power in manifest["light_levels_percent"]:
            for exposure in EXPOSURES_US:
                for eye in ("left", "right"):
                    name = canonical_stem(f"{manifest['dataset_name']}_{location['id']}", power, exposure, eye)
                    rel = f"{location['id']}/P{power / 100:.2f}/{name}.npy"
                    preview_rel = f"previews_v2/{location['id']}_P{power:03d}_E{exposure:06d}_{eye}.png"
                    preview_path = root / preview_rel
                    raw = np.load(root / rel, allow_pickle=False)
                    preview_path.write_bytes(_preview_png(raw))
                    preview_path.with_suffix('.clip.png').write_bytes(_preview_png(raw, clipping_mask=True))
                    statistics[preview_path.stem] = float(np.mean(raw == 65535)) * 100
    options_location = "".join(f'<option value="{item["id"]}">{html.escape(item["label"])}</option>' for item in manifest["locations"])
    page = """<!doctype html><meta charset=utf-8><title>Sewer stereo RAW</title>
<style>
*{box-sizing:border-box}body{margin:0;font:16px system-ui,sans-serif;background:#111;color:#eee}
main{max-width:1200px;margin:auto;padding:24px}.controls{display:grid;grid-template-columns:1fr 2fr 2fr;gap:24px;align-items:end;margin:20px 0 26px}
label{display:grid;gap:8px;font-weight:600}select,input{width:100%}.value{color:#9bd;font-variant-numeric:tabular-nums}
.eyes{display:grid;grid-template-columns:1fr 1fr;gap:16px}.eye{background:#191919;padding:12px;border-radius:8px}.eye img{display:block;width:100%;height:auto;background:#000}.eye a{display:inline-block;margin-top:10px;color:#8cf}
.frame{position:relative}.frame .mask{position:absolute;inset:0;pointer-events:none;display:none}.note{color:#aaa;font-size:13px}@media(max-width:760px){.controls,.eyes{grid-template-columns:1fr}}
</style><main>
<h1>Sewer stereo RAW viewer</h1>
<div class="controls">
<label>Scene<select id="location">""" + options_location + """</select></label>
<label>Exposure <span class="value" id="exposureValue"></span><input id="exposure" type="range" min="0" max="4" step="1" value="2"></label>
<label>Light intensity <span class="value" id="powerValue"></span><input id="power" type="range" min="0" max="10" step="1" value="5"></label>
</div>
<details><summary>Display controls (do not change RAW)</summary>
<label>Display brightness <span id="displayValue">0 stops</span><input id="display" type="range" min="-2" max="4" step="0.5" value="0"></label>
<label><span><input id="clipping" type="checkbox" style="width:auto"> Mark actual saturated RAW samples in magenta</span></label></details>
<div class="eyes"><section class="eye"><h2>Left</h2><div class="frame"><img id="leftImage"><img class="mask" id="leftMask"></div><p id="leftStats"></p><a id="leftFull" target="_blank">Full-resolution 1× preview</a> · <a id="leftRaw" download>Download left RAW</a></section><section class="eye"><h2>Right</h2><div class="frame"><img id="rightImage"><img class="mask" id="rightMask"></div><p id="rightStats"></p><a id="rightFull" target="_blank">Full-resolution 1× preview</a> · <a id="rightRaw" download>Download right RAW</a></section></div>
<p class="note">1920×1200 previews: DN/65535, gamma 1/2.2, default 1× brightness; no per-image normalization. Optional brightness operates on the 8-bit preview, not RAW. Magenta marks original RGGB samples at 65535, not display clipping. Synthetic ideal sensor; absolute hardware radiometry is not certified. The capture manifest records the beam profile.</p>
<p class="note">""" + html.escape(legacy_note) + """</p>
<p class="note" id="acceptance"></p>
</main><script>
const dataset=""" + json.dumps(manifest["dataset_name"]) + ",powers=" + json.dumps(manifest["light_levels_percent"]) + ",powerCandela=" + json.dumps(power_candela) + ",exposures=" + json.dumps(list(EXPOSURES_US)) + ",statistics=" + json.dumps(statistics) + ",contract=" + json.dumps(manifest.get('contract_version', manifest.get('contract', 'legacy'))) + """;
const practicalCapture=""" + json.dumps(manifest.get('validation_mode') == 'capture') + """;
document.getElementById('acceptance').textContent=practicalCapture
 ? 'Practical capture: RAW integrity checked; lighting convergence, reverse sweep and dark recovery NOT certified. Hardware calibration pending.'
 : 'Capture contract: '+contract+' — viewer availability is not an acceptance verdict. Consult the recorded audit scope.';
document.getElementById('power').max=powers.length-1;
document.getElementById('power').value=Math.min(5,powers.length-1);
const pad=(n,w)=>String(n).padStart(w,'0');
function update(){
 const scene=document.getElementById('location').value,power=powers[+document.getElementById('power').value],exposure=exposures[+document.getElementById('exposure').value];
 document.getElementById('powerValue').textContent=`${power}% · ${powerCandela[+document.getElementById('power').value].toFixed(1)} cd`;
 document.getElementById('exposureValue').textContent=`${exposure/1000} ms`;
 for(const eye of ['left','right']){
  const key=`${scene}_P${pad(power,3)}_E${pad(exposure,6)}_${eye}`;
  const url=`previews_v2/${key}.png`;
  document.getElementById(eye+'Image').src=url;
  document.getElementById(eye+'Full').href=url;
  document.getElementById(eye+'Mask').src=`previews_v2/${key}.clip.png`;
  document.getElementById(eye+'Stats').textContent=`RAW saturated samples: ${statistics[key].toFixed(3)}%`;
  const stem=`${dataset}_${scene}_P${(power/100).toFixed(2)}_E${pad(exposure,6)}_G12.00_R001_${eye}.npy`;
  document.getElementById(eye+'Raw').href=`${scene}/P${(power/100).toFixed(2)}/${stem}`;
 }
}
function display(){
 const stops=+document.getElementById('display').value;
 document.getElementById('displayValue').textContent=`${stops} stops (${(2**stops).toFixed(2)}× linear-equivalent)`;
 for(const eye of ['left','right']){
  document.getElementById(eye+'Image').style.filter=`brightness(${2**(stops/2.2)})`;
  document.getElementById(eye+'Mask').style.display=document.getElementById('clipping').checked?'block':'none';
 }
}
for(const id of ['display','clipping'])document.getElementById(id).addEventListener('input',display);display();
for(const id of ['location','power','exposure'])document.getElementById(id).addEventListener('input',update);update();
</script>"""
    (root / "index.html").write_text(page)
    return root / "index.html"
