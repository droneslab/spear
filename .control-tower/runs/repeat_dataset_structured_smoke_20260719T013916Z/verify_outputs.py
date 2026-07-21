#!/usr/bin/env python3
from __future__ import annotations

import glob
import json
import os
from pathlib import Path
import sys

import numpy as np


RUN_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = RUN_DIR / "outputs"
STATUS_FILE = RUN_DIR / "exit_status_normalized.txt"
INITIAL_STATUS_FILE = RUN_DIR / "exit_status.txt"
SUMMARY_FILE = RUN_DIR / "verification_summary.json"
COMMAND = (
    "tools/spear-run repeat "
    ".control-tower/runs/repeat_dataset_structured_smoke_20260719T013916Z/teleop_camera_path_kitti_case_normalized.json "
    "--beacon --output-dir "
    ".control-tower/runs/repeat_dataset_structured_smoke_20260719T013916Z/outputs "
    "-- --dataset-config "
    ".control-tower/runs/repeat_dataset_structured_smoke_20260719T013916Z/dataset_config.json "
    "--max-frames 3 --rgb-capture-source viewport"
)
CHANNELS = ["depth_meters", "world_normal", "object_ids"]


def read_exit_status() -> int | None:
    if not STATUS_FILE.exists():
        return None
    for line in STATUS_FILE.read_text(encoding="utf-8").splitlines():
        if line.startswith("exit_status="):
            return int(line.split("=", 1)[1])
    return None


def count_rows(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())


def load_json(path: Path):
    if not path.exists():
        return None
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def inspect_arrays(channel: str):
    files = sorted((OUTPUT_DIR / "frames" / channel).glob("*.npy"))
    if not files:
        return {
            "count": 0,
            "sample_file": None,
            "sample_shape": None,
            "sample_dtype": None,
            "sample_min": None,
            "sample_max": None,
        }
    data = np.load(files[0])
    finite = data[np.isfinite(data)] if np.issubdtype(data.dtype, np.floating) else data
    return {
        "count": len(files),
        "sample_file": str(files[0]),
        "sample_shape": list(data.shape),
        "sample_dtype": str(data.dtype),
        "sample_min": float(np.min(finite)) if finite.size else None,
        "sample_max": float(np.max(finite)) if finite.size else None,
    }


def main() -> int:
    metadata_path = OUTPUT_DIR / "metadata.json"
    structured_path = OUTPUT_DIR / "structured_channels.json"
    kitti_path = OUTPUT_DIR / "trajectory" / "kitti" / "poses.txt"
    metadata = load_json(metadata_path)
    structured = load_json(structured_path)

    rgb_files = sorted((OUTPUT_DIR / "frames" / "rgb").glob("*.png"))
    channel_counts = {}
    preview_counts = {}
    array_inspection = {}
    for channel in CHANNELS:
        array_inspection[channel] = inspect_arrays(channel)
        channel_counts[channel] = array_inspection[channel]["count"]
        preview_counts[channel] = len(sorted((OUTPUT_DIR / "previews" / channel).glob("*.png")))

    checks = {
        "metadata_json_exists": metadata_path.exists(),
        "metadata_render_rgb_capture_source_is_viewport": (
            metadata is not None
            and metadata.get("render", {}).get("rgb_capture_source") == "viewport"
        ),
        "rgb_png_count_is_3": len(rgb_files) == 3,
        "kitti_poses_txt_exists": kitti_path.exists(),
        "kitti_poses_row_count_is_3": count_rows(kitti_path) == 3,
        "structured_channels_json_exists": structured_path.exists(),
        "structured_channels_enabled": (
            structured is not None
            and structured.get("structured_channels", {}).get("enabled") is True
        ),
    }
    for channel in CHANNELS:
        checks[f"{channel}_npy_count_is_3"] = channel_counts[channel] == 3
        checks[f"{channel}_preview_png_count_is_3"] = preview_counts[channel] == 3

    failures = [name for name, passed in checks.items() if not passed]
    summary = {
        "schema_version": "1.0.0",
        "command": COMMAND,
        "exit_status": read_exit_status(),
        "attempts": [
            {
                "label": "initial_existing_path",
                "command": (
                    "tools/spear-run repeat "
                    ".control-tower/runs/20260718T032608Z-teach-repeat-smoke/outputs/teleop_camera_path.json "
                    "--beacon --output-dir "
                    ".control-tower/runs/repeat_dataset_structured_smoke_20260719T013916Z/outputs "
                    "-- --dataset-config "
                    ".control-tower/runs/repeat_dataset_structured_smoke_20260719T013916Z/dataset_config.json "
                    "--max-frames 3 --rgb-capture-source viewport"
                ),
                "exit_status_file": str(INITIAL_STATUS_FILE),
                "log": str(RUN_DIR / "logs" / "repeat.log"),
                "output_dir": str(RUN_DIR / "outputs_initial_failed"),
                "result": "failed before metadata due lowercase camera_rotation keys in the recorded path",
            },
            {
                "label": "normalized_path_rerun",
                "command": COMMAND,
                "exit_status_file": str(STATUS_FILE),
                "log": str(RUN_DIR / "logs" / "repeat_normalized.log"),
                "output_dir": str(OUTPUT_DIR),
                "result": "verification target",
            },
        ],
        "output_dir": str(OUTPUT_DIR),
        "paths": {
            "metadata": str(metadata_path),
            "structured_channels": str(structured_path),
            "kitti_poses": str(kitti_path),
            "repeat_log": str(RUN_DIR / "logs" / "repeat_normalized.log"),
        },
        "counts": {
            "rgb_png": len(rgb_files),
            "kitti_pose_rows": count_rows(kitti_path),
            "structured_npy": channel_counts,
            "structured_preview_png": preview_counts,
        },
        "metadata_checks": {
            "render_rgb_capture_source": (
                metadata.get("render", {}).get("rgb_capture_source")
                if metadata is not None
                else None
            ),
            "render_frame_count": (
                metadata.get("render", {}).get("frame_count")
                if metadata is not None
                else None
            ),
            "map_path": metadata.get("map_path") if metadata is not None else None,
            "structured_channels": (
                metadata.get("dataset", {}).get("structured_channels")
                if metadata is not None
                else None
            ),
        },
        "array_inspection": array_inspection,
        "checks": checks,
        "failures": failures,
        "valid": not failures and read_exit_status() == 0,
    }
    SUMMARY_FILE.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0 if summary["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
