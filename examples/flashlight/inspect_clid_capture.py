#!/usr/bin/env python3
"""Validate and visualize CLID capture evidence without launching Unreal.

Examples:
  python examples/flashlight/inspect_clid_capture.py COLLECTION_ROOT
  python examples/flashlight/inspect_clid_capture.py --standalone \
    /mnt/share/local/eph/infinigen-worlds/_spear_ue_builds/20260904T165815Z-shared-transaction-attempt4/raw-capture-attempt4 \
    --output /tmp/inspect-attempt4
  python examples/flashlight/inspect_clid_capture.py COLLECTION_ROOT --scene-color-fp16 frame.npy

The command writes an HTML dashboard plus portable PGM/PPM previews and exits
nonzero when required production evidence is missing or inconsistent.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
from pathlib import Path
import re
import stat
import sys

import numpy as np

import clid_collection


STANDALONE_OWNER_MARKER = ".spear-recorded-path-output.json"
STANDALONE_OWNER_ID = "spear.render-recorded-path.v1"
STANDALONE_PROVENANCE_FIELDS = {
    "sequence_run_id", "condition_id", "ambient_state", "source_state", "source_k",
    "calibrated_reference_intensity", "exposure_contract_intent", "camera_intent",
    "cone_intent", "format_truth", "plan_digest", "input_digest", "attempt_nonce",
}
STANDALONE_NULL_COLLECTION_FIELDS = STANDALONE_PROVENANCE_FIELDS - {
    "camera_intent", "cone_intent", "format_truth"}
STANDALONE_FORBIDDEN_ACCEPTANCE_FIELDS = {
    "external_packaged_acceptance", "packaged_acceptance", "collection_acceptance",
    "collection_state", "production_raw_backend_accepted",
}


def read_json(path):
    with open(path, "r", encoding="utf-8") as stream:
        return json.load(stream)


def actual(readbacks, name):
    value = readbacks.get(name, {})
    return value.get("actual") if value.get("state") == "verified" else None


def identity_transactions(identities):
    transactions = []
    for identity in identities if isinstance(identities, list) else []:
        value = identity.get("capture_transaction_identity", {})
        if value.get("state") == "verified":
            transactions.append(value.get("actual"))
    return transactions


def scale_u8(values):
    finite = np.asarray(values, dtype=np.float32)
    good = finite[np.isfinite(finite)]
    if not good.size:
        return np.zeros(finite.shape, dtype=np.uint8)
    lo, hi = np.percentile(good, (1.0, 99.0))
    if hi <= lo:
        hi = lo + 1.0
    return np.clip((finite - lo) * (255.0 / (hi - lo)), 0, 255).astype(np.uint8)


def write_pgm(path, image):
    height, width = image.shape
    with open(path, "wb") as stream:
        stream.write(f"P5\n{width} {height}\n255\n".encode("ascii"))
        stream.write(np.ascontiguousarray(image).tobytes())


def write_ppm(path, image):
    height, width, _ = image.shape
    with open(path, "wb") as stream:
        stream.write(f"P6\n{width} {height}\n255\n".encode("ascii"))
        stream.write(np.ascontiguousarray(image).tobytes())


def demosaic_rggb(mosaic):
    """Return a small dependency-free bilinear RGB rendering of an RGGB mosaic."""
    source = np.asarray(mosaic, dtype=np.float32)
    height, width = source.shape
    masks = np.zeros((height, width, 3), dtype=np.float32)
    masks[0::2, 0::2, 0] = 1.0
    masks[0::2, 1::2, 1] = 1.0
    masks[1::2, 0::2, 1] = 1.0
    masks[1::2, 1::2, 2] = 1.0
    rgb = np.zeros_like(masks)
    padded = np.pad(source, 1, mode="edge")
    for channel in range(3):
        mask = masks[..., channel]
        padded_mask = np.pad(mask, 1, mode="edge")
        total = np.zeros_like(source)
        count = np.zeros_like(source)
        for row_offset in range(3):
            for column_offset in range(3):
                neighbor_mask = padded_mask[
                    row_offset:row_offset + height,
                    column_offset:column_offset + width]
                total += padded[
                    row_offset:row_offset + height,
                    column_offset:column_offset + width] * neighbor_mask
                count += neighbor_mask
        rgb[..., channel] = np.divide(
            total, count, out=np.zeros_like(total), where=count > 0)
        rgb[..., channel][mask.astype(bool)] = source[mask.astype(bool)]
    return rgb


def validate_no_follow_path(path, label, leaf_directory=False):
    """Return an absolute lexical path after rejecting existing symlinks.

    Inspect the caller's path components before normalizing ``..`` so a
    symlink cannot be hidden by resolution.  Missing suffix components are
    allowed because inspection output directories and artifacts are created
    only after this check.
    """
    raw = os.fspath(path)
    lexical = raw if os.path.isabs(raw) else os.path.join(os.getcwd(), raw)
    drive, tail = os.path.splitdrive(lexical)
    current = drive + os.sep
    parts = Path(tail).parts
    meaningful = [part for part in parts if part not in {os.sep, "."}]
    for index, part in enumerate(meaningful):
        if part == "..":
            current = os.path.dirname(current.rstrip(os.sep)) or os.sep
            continue
        current = os.path.join(current, part)
        try:
            info = os.lstat(current)
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode):
            raise ValueError(f"{label} contains a symlink component: {current}")
        if index < len(meaningful) - 1 and not stat.S_ISDIR(info.st_mode):
            raise ValueError(f"{label} parent is not a directory: {current}")
    absolute = Path(os.path.abspath(raw))
    if leaf_directory and os.path.lexists(absolute) and not absolute.is_dir():
        raise ValueError(f"{label} must be a directory: {absolute}")
    return absolute


def preview_path(preview_dir, environment_id, condition_id, suffix):
    identifier_pattern = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
    if any(
            not isinstance(value, str) or value in {".", ".."}
            or not identifier_pattern.fullmatch(value)
            for value in (environment_id, condition_id)):
        raise ValueError("inspection preview identifiers must be path-safe")
    identity = f"{environment_id}_{condition_id}"
    slug = re.sub(r"[^A-Za-z0-9_.-]+", "_", identity).strip("._") or "condition"
    digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:12]
    candidate = validate_no_follow_path(
        preview_dir / f"{slug}_{digest}_{suffix}", "inspection preview")
    if preview_dir != candidate.parent:
        raise ValueError("generated preview path escapes the inspection output directory")
    return candidate


def output_artifact_path(output_dir, filename):
    candidate = validate_no_follow_path(
        output_dir / filename, "inspection artifact")
    if output_dir != candidate.parent:
        raise ValueError("inspection artifact path escapes the output directory")
    return candidate


def _regular_json(root, relative, label):
    path = validate_no_follow_path(root / relative, label)
    if path.parent != (root / relative).parent or not path.is_file():
        raise ValueError(f"{label} must be a regular file inside the capture root")
    return read_json(path)


def validate_standalone_capture(root, *, expected_provenance=None):
    """Validate a render-recorded-path raw output without a collection manifest.

    This is deliberately separate from collection auditing: a standalone render
    must carry its own render ownership marker and may not claim collection or
    packaged-acceptance status.
    """
    owner = _regular_json(root, STANDALONE_OWNER_MARKER, "standalone ownership marker")
    if (not isinstance(owner, dict) or owner.get("owner") != STANDALONE_OWNER_ID
            or owner.get("output_realpath") != str(root)
            or not isinstance(owner.get("threat_model"), str)
            or not owner["threat_model"].strip()):
        raise clid_collection.ValidationError(
            "standalone capture ownership marker does not match the input directory")
    metadata = _regular_json(root, "metadata.json", "standalone metadata")
    if not isinstance(metadata, dict) or metadata.get("schema_version") != "1.0.0":
        raise clid_collection.ValidationError("standalone metadata identity is unsupported")
    render = metadata.get("render")
    production = metadata.get("production_raw")
    if not isinstance(render, dict) or not isinstance(production, dict):
        raise clid_collection.ValidationError("standalone raw render metadata is incomplete")
    frame_count = render.get("frame_count")
    if isinstance(frame_count, bool) or not isinstance(frame_count, int) or frame_count < 1:
        raise clid_collection.ValidationError("standalone render frame_count must be positive")
    if not isinstance(render.get("fps"), (int, float)) or render["fps"] <= 0:
        raise clid_collection.ValidationError("standalone render fps must be positive")
    policy = clid_collection.validate_synthetic_bayer_policy(production.get("policy"))
    provenance = metadata.get("collection_provenance")
    if expected_provenance is not None:
        if (not isinstance(expected_provenance, dict)
                or not set(expected_provenance).issubset(STANDALONE_NULL_COLLECTION_FIELDS)):
            raise ValueError("expected standalone provenance contains unsupported fields")
        expected_non_null = set(expected_provenance)
    else:
        expected_non_null = set()
    if (not isinstance(provenance, dict)
            or set(provenance) != STANDALONE_PROVENANCE_FIELDS
            or provenance.get("format_truth") != clid_collection.PRODUCTION_FORMAT_TRUTH
            or any(provenance[field] != expected_provenance[field]
                   for field in expected_non_null)
            or any(provenance[field] is not None
                   for field in STANDALONE_NULL_COLLECTION_FIELDS - expected_non_null)
            or any(metadata.get(field) is not None
                   for field in STANDALONE_FORBIDDEN_ACCEPTANCE_FIELDS)):
        raise clid_collection.ValidationError("standalone artifact provenance is missing")

    frames = production.get("frame_evidence")
    if not isinstance(frames, list) or len(frames) != frame_count:
        raise clid_collection.ValidationError("standalone frame evidence count is incomplete")
    raw_dir = validate_no_follow_path(
        root / "frames" / "raw_bayer", "standalone raw artifact directory",
        leaf_directory=True)
    if not raw_dir.is_dir():
        raise clid_collection.ValidationError("standalone raw artifact directory is missing")
    expected_names = {
        name
        for index in range(frame_count)
        for name in (f"frame_{index:04d}.bayer16le", f"frame_{index:04d}.bayer16le.json")
    }
    actual_names = {path.name for path in raw_dir.iterdir()}
    if actual_names != expected_names or any(not path.is_file() or path.is_symlink()
                                             for path in raw_dir.iterdir()):
        raise clid_collection.ValidationError(
            "standalone raw artifact set is incomplete or contains undeclared files")

    # The shared validator contains the canonical 36-getter, geometry,
    # byte/hash, sidecar, exposure, synchronization, and pose/light gates.
    for index, frame in enumerate(frames):
        artifact = frame.get("raw_artifact", {})
        if (artifact.get("width") != render.get("width")
                or artifact.get("height") != render.get("height")):
            raise clid_collection.ValidationError(
                f"standalone frame {index} geometry differs from render metadata")
        command = frame.get("light_command")
        light = frame.get("pose_light_runtime_readback", {}).get("light", {}).get("intensity", {})
        if not isinstance(command, dict) or not isinstance(command.get("enabled"), bool):
            raise clid_collection.ValidationError(
                f"standalone frame {index} light command is incomplete")
        configured_intensity = command.get("intensity")
        if (isinstance(configured_intensity, bool)
                or not isinstance(configured_intensity, (int, float))
                or not np.isfinite(configured_intensity) or configured_intensity < 0):
            raise clid_collection.ValidationError(
                f"standalone frame {index} configured light intensity is invalid")
        actual_intensity = light.get("actual") if light.get("state") == "verified" else None
        expected_intensity = float(configured_intensity) if command["enabled"] else 0.0
        if (not isinstance(actual_intensity, (int, float))
                or not np.isclose(actual_intensity, expected_intensity)):
            raise clid_collection.ValidationError(
                f"standalone frame {index} realized light state mismatched")
    clid_collection.validate_production_raw_outputs(
        metadata, str(root), policy, frame_count, {}, standalone=True)

    pose_evidence = metadata.get("observed_pose_evidence")
    if (not isinstance(pose_evidence, dict)
            or set(pose_evidence) != {"state", "source", "poses", "pose_hashes"}
            or pose_evidence.get("state") != "verified"
            or pose_evidence.get("source") != "runtime_world_transform_readback"
            or len(pose_evidence.get("poses", [])) != frame_count
            or len(pose_evidence.get("pose_hashes", [])) != frame_count):
        raise clid_collection.ValidationError("standalone observed pose evidence is incomplete")
    for index, (pose, digest) in enumerate(zip(
            pose_evidence["poses"], pose_evidence["pose_hashes"])):
        canonical_pose = clid_collection.canonical_pose(
            pose, f"observed_pose_evidence.poses[{index}]")
        if pose != canonical_pose or clid_collection.pose_hash(pose) != digest:
            raise clid_collection.ValidationError(
                f"standalone observed pose hash {index} mismatched")
        frame_transform = frames[index]["pose_light_runtime_readback"]["camera"][
            "actual_world_transform"]
        runtime_pose = clid_collection.validate_runtime_world_transform(
            frame_transform,
            f"production_raw.frame_evidence[{index}].camera.actual_world_transform")
        if canonical_pose != runtime_pose:
            raise clid_collection.ValidationError(
                f"standalone observed pose {index} differs from its runtime camera transform")
    input_digest = provenance.get("input_digest")
    if input_digest is not None:
        path_value = metadata.get("path_file")
        if not isinstance(path_value, str) or not path_value:
            raise clid_collection.ValidationError(
                "digest-bound standalone capture has no recorded path")
        path_file = validate_no_follow_path(path_value, "standalone recorded path")
        if (not path_file.is_file() or path_file.is_symlink()
                or clid_collection.sha256_file(path_file) != input_digest):
            raise clid_collection.ValidationError(
                "standalone recorded path does not match input_digest")
        try:
            recorded = clid_collection.read_recorded_path(path_file)
            canonical_hashes = clid_collection.pose_hashes_for_path(recorded)
        except (OSError, ValueError, KeyError) as exc:
            raise clid_collection.ValidationError(
                f"standalone recorded path is invalid: {exc}") from exc
        if canonical_hashes != pose_evidence["pose_hashes"]:
            raise clid_collection.ValidationError(
                "standalone observed poses differ from the digest-bound recorded path")
    return metadata


def inspect_condition(root, environment, condition, preview_dir, orientation_observed):
    condition_dir = Path(clid_collection.resolve_output(
        str(root), condition["output_path"], "condition.output_path"))
    metadata = read_json(condition_dir / "metadata.json")
    production = metadata.get("production_raw", {})
    frames = production.get("frame_evidence", [])
    result = {
        "environment": environment["environment_id"],
        "condition": condition["condition_id"],
        "frame_count": len(frames),
        "checks": [],
    }
    exposure_pairs = []
    for frame in frames:
        artifact = frame["raw_artifact"]
        readbacks = frame["capture_runtime_evidence"]["readbacks"]
        width, height = int(artifact["width"]), int(artifact["height"])
        raw_path = condition_dir / artifact["path"]
        payload = np.fromfile(raw_path, dtype="<u2")
        size_ok = payload.size == width * height
        mapped_height = actual(readbacks, "mapped_buffer_height")
        orientation = actual(readbacks, "orientation")
        pre = actual(readbacks, "capture_pre_exposure")
        scale = actual(readbacks, "capture_exposure_scale")
        exposure_ok = isinstance(pre, (int, float)) and isinstance(scale, (int, float)) and np.isclose(scale, 1.0 / pre)
        synchronized = frame.get("synchronized_component_capture_identities", {})
        transaction = actual(readbacks, "capture_transaction_identity")
        staging_transactions = identity_transactions(synchronized)
        staging_ok = bool(staging_transactions) and transaction is not None and all(
            value == transaction for value in staging_transactions)
        result["checks"].append({
            "frame": frame["frame_index"], "raw_size": size_ok,
            "mapped_height": mapped_height, "mapped_height_ok": isinstance(mapped_height, int) and mapped_height >= height,
            "orientation": orientation,
            "orientation_observed": bool(orientation_observed),
            "pre_exposure": pre, "exposure_scale": scale, "exposure_join_ok": bool(exposure_ok),
            "capture_transaction": transaction, "staged_component_transactions": staging_transactions,
            "shared_target_staging_join_ok": staging_ok,
        })
        exposure_pairs.append((pre, scale))
        if frame["frame_index"] == 0 and size_ok:
            mosaic = payload.reshape(height, width)
            gray = scale_u8(mosaic)
            write_pgm(preview_path(
                preview_dir, environment["environment_id"], condition["condition_id"],
                "bayer.pgm"), gray)
            mapped = np.zeros((height, width, 3), dtype=np.uint8)
            mapped[0::2, 0::2, 0] = gray[0::2, 0::2]
            mapped[0::2, 1::2, 1] = gray[0::2, 1::2]
            mapped[1::2, 0::2, 1] = gray[1::2, 0::2]
            mapped[1::2, 1::2, 2] = gray[1::2, 1::2]
            write_ppm(preview_path(
                preview_dir, environment["environment_id"], condition["condition_id"],
                "rggb_map.ppm"), mapped)
            write_ppm(preview_path(
                preview_dir, environment["environment_id"], condition["condition_id"],
                "rggb_demosaic.ppm"), scale_u8(demosaic_rggb(mosaic)))
    fps = metadata.get("render", {}).get("fps")
    result["trajectory_10hz"] = bool(
        isinstance(fps, (int, float)) and np.isclose(fps, 10.0))
    result["exposure_constant"] = bool(exposure_pairs) and len(set(exposure_pairs)) == 1
    return result


def inspect_standalone(root, metadata, preview_dir):
    frames = metadata["production_raw"]["frame_evidence"]
    results = []
    for frame in frames:
        artifact = frame["raw_artifact"]
        raw_path = Path(clid_collection.resolve_output(
            str(root), artifact["path"], "standalone raw artifact"))
        mosaic = np.fromfile(raw_path, dtype="<u2").reshape(
            int(artifact["height"]), int(artifact["width"]))
        stem = f"frame_{frame['frame_index']:04d}"
        gray = scale_u8(mosaic)
        write_pgm(preview_path(preview_dir, "standalone", stem, "bayer.pgm"), gray)
        packed = np.zeros((*gray.shape, 3), dtype=np.uint8)
        packed[0::2, 0::2, 0] = gray[0::2, 0::2]
        packed[0::2, 1::2, 1] = gray[0::2, 1::2]
        packed[1::2, 0::2, 1] = gray[1::2, 0::2]
        packed[1::2, 1::2, 2] = gray[1::2, 1::2]
        write_ppm(preview_path(preview_dir, "standalone", stem, "rggb_map.ppm"), packed)
        write_ppm(preview_path(
            preview_dir, "standalone", stem, "rggb_demosaic.ppm"),
            scale_u8(demosaic_rggb(mosaic)))
        readbacks = frame["capture_runtime_evidence"]["readbacks"]
        results.append({
            "frame": frame["frame_index"],
            "raw_artifact": artifact["path"],
            "sha256": artifact["sha256"],
            "width": artifact["width"],
            "height": artifact["height"],
            "byte_order": frame["policy"]["byte_order"],
            "cfa_pattern": frame["policy"]["cfa_pattern"],
            "engine_frame_identity": actual(readbacks, "engine_frame_identity"),
            "capture_serial": actual(readbacks, "capture_serial"),
            "capture_transaction_identity": actual(
                readbacks, "capture_transaction_identity"),
            "runtime_readback_count": len(readbacks),
            "runtime_evidence_verified": True,
            "sidecar_equal": True,
        })
    return results


def run(root, output, scene_color_fp16=None, plan=None, standalone=False):
    root_label = "standalone capture root" if standalone else "collection root"
    root = validate_no_follow_path(root, root_label, leaf_directory=True)
    if standalone:
        if plan is not None:
            raise ValueError("--plan is valid only in collection mode")
        metadata = validate_standalone_capture(root)
        prepared_scene = validate_scene_color_input(scene_color_fp16)
        output = validate_no_follow_path(
            output or root.parent / f"{root.name}_inspection",
            "inspection output", leaf_directory=True)
        if os.path.commonpath([str(root), str(output)]) == str(root):
            raise ValueError("standalone inspection output must be outside the capture root")
        # Resolve every generated name before creating the directory, keeping a
        # validation failure from leaving a partial dashboard.
        for frame in metadata["production_raw"]["frame_evidence"]:
            stem = f"frame_{frame['frame_index']:04d}"
            for suffix in ("bayer.pgm", "rggb_map.ppm", "rggb_demosaic.ppm"):
                preview_path(output, "standalone", stem, suffix)
        output_artifact_path(output, "report.json")
        output_artifact_path(output, "index.html")
        output.mkdir(parents=True, exist_ok=True)
        output = validate_no_follow_path(output, "inspection output", leaf_directory=True)
        results = inspect_standalone(root, metadata, output)
        scene_report = render_scene_color_preview(
            output, scene_color_fp16, prepared=prepared_scene)
        report = {
            "verdict": "pass", "mode": "standalone",
            "capture_root": str(root), "manifest": None,
            "render_owner_verified": True,
            "artifact_provenance": clid_collection.PRODUCTION_FORMAT_TRUTH,
            "production_raw_backend_verified": True,
            "scene_color_fp16": scene_report, "frames": results,
        }
        write_report(output, report)
        return report

    root = Path(clid_collection.validate_collection_root(root))
    audit = clid_collection.audit_existing_collection(root, plan_file=plan)
    manifest = audit["manifest"]
    output = validate_no_follow_path(
        output or root / "clid_inspection", "inspection output",
        leaf_directory=True)
    for environment in manifest["environments"]:
        for condition in environment["conditions"]:
            preview_path(
                output, environment["environment_id"], condition["condition_id"],
                "bayer.pgm")
    output.mkdir(parents=True, exist_ok=True)
    output = validate_no_follow_path(
        output, "inspection output", leaf_directory=True)
    output_artifact_path(output, "report.json")
    output_artifact_path(output, "index.html")
    results = []
    for environment in manifest.get("environments", []):
        for condition in environment.get("conditions", []):
            results.append(inspect_condition(
                root, environment, condition, output, audit["orientation_observed"]))
    scene_report = render_scene_color_preview(output, scene_color_fp16)
    passed = bool(results) and audit["canonical_evidence_verified"]
    passed = passed and audit["external_acceptance_verified"]
    passed = passed and all(
        item["trajectory_10hz"] and item["exposure_constant"] and item["checks"] and
        all(check["raw_size"] and check["mapped_height_ok"] and check["orientation_observed"]
            and check["exposure_join_ok"] and check["shared_target_staging_join_ok"]
            for check in item["checks"])
        for item in results)
    report = {"verdict": "pass" if passed else "fail", "manifest": str(root / "sequence_runs.json"),
              "canonical_evidence_verified": audit["canonical_evidence_verified"],
              "external_acceptance_verified": audit["external_acceptance_verified"],
              "orientation_observed": audit["orientation_observed"],
              "acceptance_verifier_identity": audit["acceptance_verifier_identity"],
              "production_raw_backend_verified": manifest.get("production_raw_backend_verified"),
              "scene_color_fp16": scene_report, "conditions": results}
    write_report(output, report)
    return report


def validate_scene_color_input(scene_color_fp16):
    if not scene_color_fp16:
        return None
    source = validate_no_follow_path(scene_color_fp16, "FP16 scene-color input")
    if not source.is_file():
        raise ValueError("--scene-color-fp16 must be a regular .npy file")
    array = np.load(source, allow_pickle=False)
    if array.ndim != 3 or array.shape[-1] not in (3, 4) or array.dtype != np.float16:
        raise ValueError("--scene-color-fp16 must be an HxWx3/4 float16 .npy array")
    return source, array


def render_scene_color_preview(output, scene_color_fp16, prepared=None):
    loaded = prepared if prepared is not None else validate_scene_color_input(scene_color_fp16)
    if loaded is None:
        return None
    source, array = loaded
    preview = scale_u8(array[..., :3])
    write_ppm(preview_path(output, "scene", "color", "fp16.ppm"), preview)
    return {"path": str(source), "dtype": str(array.dtype), "shape": list(array.shape)}


def write_report(output, report):
    with open(output_artifact_path(output, "report.json"), "w", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, sort_keys=True)
        stream.write("\n")
    escaped = html.escape(json.dumps(report, indent=2, sort_keys=True))
    links = "".join(f'<li><a href="{html.escape(path.name)}">{html.escape(path.name)}</a></li>' for path in sorted(output.glob("*.pgm")) + sorted(output.glob("*.ppm")))
    output_artifact_path(output, "index.html").write_text(
        f"<!doctype html><meta charset=utf-8><title>CLID inspection</title>"
        f"<h1>CLID inspection: {report['verdict']}</h1><ul>{links}</ul><pre>{escaped}</pre>\n",
        encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "input_root",
        help="collection root, or render output containing metadata.json with --standalone")
    parser.add_argument(
        "--standalone", action="store_true",
        help="validate a render-owned metadata.json + frames/raw_bayer output; do not run collection validation")
    parser.add_argument(
        "--output",
        help="dashboard directory (collection default: INPUT/clid_inspection; standalone default: sibling INPUT_inspection)")
    parser.add_argument(
        "--plan", help="canonical collection plan (default: MANIFEST plan_path beside COLLECTION_ROOT)")
    parser.add_argument("--scene-color-fp16", help="optional HxWx3/4 float16 .npy renderer scene-color dump")
    args = parser.parse_args(argv)
    try:
        report = run(
            args.input_root, args.output, args.scene_color_fp16, args.plan,
            standalone=args.standalone)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"CLID inspection failed: {exc}", file=sys.stderr)
        return 2
    default_output = (Path(args.input_root).parent / f"{Path(args.input_root).name}_inspection"
                      if args.standalone else Path(args.input_root) / "clid_inspection")
    print(f"{report['verdict']}: {Path(args.output or default_output) / 'index.html'}")
    return 0 if report["verdict"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
