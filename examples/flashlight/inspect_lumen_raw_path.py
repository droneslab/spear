"""Read-only integrity/pose audit for the separate Lumen scene-linear replay."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import render_lumen_raw_path as lumen


def validate_capture(root, reference_path=None):
    root = Path(root).resolve()
    metadata_bytes = (root / "metadata.json").read_bytes()
    metadata = json.loads(metadata_bytes)
    if metadata.get("contract_version") != lumen.VERSION or metadata.get("status") != "complete":
        raise ValueError("Capture is not a completed Lumen scene-linear replay")
    source = (root / "source_path.json").read_bytes()
    if hashlib.sha256(source).hexdigest() != metadata["source_path_sha256"]:
        raise ValueError("Source path hash mismatch")
    if reference_path is not None and Path(reference_path).read_bytes() != source:
        raise ValueError("Capture source path differs from reference movie path")
    samples = json.loads(source)["samples"]
    count = metadata["frame_count_requested"]
    frames = metadata["frames"]
    if len(frames) != count or count > len(samples):
        raise ValueError("Incomplete frame evidence")
    width, height = (metadata["camera_model"][key] for key in ("width", "height"))
    expected_names = [f"frame_{i:04d}.bayer16le" for i in range(count)]
    if [p.name for p in sorted((root / "frames/raw_bayer").glob("*.bayer16le"))] != expected_names:
        raise ValueError("Unexpected or missing Bayer frames")
    if [p.name for p in sorted((root / "frames/linear_rgba").glob("*.npy"))] != [
            f"frame_{i:04d}.npy" for i in range(count)]:
        raise ValueError("Unexpected or missing floating-point frames")
    previous_ids = (-1, -1, -1)
    stats = []
    for index, frame in enumerate(frames):
        if frame["index"] != index or frame["sample"] != samples[index]:
            raise ValueError(f"Frame {index} is not the corresponding source pose/time")
        values = lumen.validate_evidence(frame["capture_runtime_evidence"], width, height,
            metadata["camera_model"]["unreal_fov_degrees"])
        ids = tuple(values[k] for k in ("engine_frame_identity", "capture_serial", "capture_transaction_identity"))
        if not all(current > previous for current, previous in zip(ids, previous_ids)):
            raise ValueError(f"Repeated/reordered completed-buffer identity at {index}")
        previous_ids = ids
        optics = frame["optics"]
        for key in ("requested_to_actual_camera_transform_delta", "requested_to_actual_light_transform_delta",
                    "camera_to_light_transform_delta"):
            if any(optics[key][field] != "pass" for field in ("translation_verdict", "rotation_verdict")):
                raise ValueError(f"Pose/light alignment failed: {index}, {key}")
        expected_transform = {"location": samples[index]["camera"]["camera_location"],
                              "rotation": samples[index]["camera"]["camera_rotation"]}
        if optics["camera"]["requested_transform"] != expected_transform:
            raise ValueError("Runtime pose evidence was joined to a different source pose")
        cone = optics["spotlight_cone"]
        if cone["verdict"] != "pass" or cone["actual_outer_full_angle_degrees"] != 60.:
            raise ValueError("Beacon full cone is not verified 60 degrees")
        expected_raw = f"frames/raw_bayer/frame_{index:04d}.bayer16le"
        expected_float = f"frames/linear_rgba/frame_{index:04d}.npy"
        if frame["bayer"]["path"] != expected_raw or frame["linear_rgba"]["path"] != expected_float:
            raise ValueError("Noncanonical artifact path")
        raw_bytes = (root / expected_raw).read_bytes()
        float_bytes = (root / expected_float).read_bytes()
        for artifact, payload in ((frame["bayer"], raw_bytes), (frame["linear_rgba"], float_bytes)):
            if hashlib.sha256(payload).hexdigest() != artifact["sha256"]:
                raise ValueError(f"Artifact hash mismatch: {index}")
        if json.loads((root / (expected_raw + ".json")).read_text()) != frame:
            raise ValueError(f"Sidecar/metadata mismatch: {index}")
        rgba = np.load(root / expected_float, allow_pickle=False)
        if rgba.shape != (height, width, 4) or rgba.dtype != np.dtype("<f2") or not np.isfinite(rgba).all():
            raise ValueError("Invalid Float16 RGBA dimensions/type/pixels")
        policy = lumen.orbit.make_synthetic_bayer_policy(metadata["arguments"]["fixed_gain"])
        if frame["bayer_policy"] != policy:
            raise ValueError("Bayer policy differs from fixed capture gain")
        packed = lumen.orbit.pack_scene_linear_rgb_to_rggb16le(rgba, policy["fixed_global_gain"])
        if packed["payload"] != raw_bytes:
            raise ValueError(f"Bayer is not the exact fixed-gain mosaic of floating-point RAW: {index}")
        if (frame["bayer"]["size_bytes"] != len(raw_bytes)
                or frame["bayer"]["saturation_count"] != packed["saturation_count"]
                or frame["bayer"]["negative_input_count"] != packed["negative_input_count"]):
            raise ValueError("Bayer size/clipping evidence is inconsistent")
        stats.append({"index": index, "clipped_fraction": packed["saturation_count"] / (width * height),
            "mean_code": float(packed["samples"].mean()),
            "max_linear_rgb": float(rgba[:, :, :3].max()), "completed_buffer_ids": ids})
    return {"verdict": "pass", "domain": "Lumen scene-linear integrity and recorded-pose replay; not strict CLID",
        "frame_count": count, "width": width, "height": height, "fps": metadata["fps"],
        "metadata_sha256": hashlib.sha256(metadata_bytes).hexdigest(),
        "source_path_sha256": metadata["source_path_sha256"],
        "all_source_poses_replayed": count == len(samples),
        "maximum_bayer_clipped_fraction": max(s["clipped_fraction"] for s in stats),
        "limitations": metadata["limitations"], "frames": stats}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root")
    parser.add_argument("--reference-path")
    args = parser.parse_args()
    print(json.dumps(validate_capture(args.root, args.reference_path), indent=2))
