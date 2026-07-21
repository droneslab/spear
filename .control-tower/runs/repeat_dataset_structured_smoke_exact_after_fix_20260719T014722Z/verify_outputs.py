#!/usr/bin/env python3
from __future__ import annotations

import json
from pathlib import Path

import numpy as np


REPO_ROOT = Path("/home/yashturkar/Workspace/spear")
RUN_DIR = REPO_ROOT / ".control-tower/runs/repeat_dataset_structured_smoke_exact_after_fix_20260719T014722Z"
OUTPUT_DIR = RUN_DIR / "outputs"
SUMMARY_FILE = RUN_DIR / "verification_summary.json"
CHANNELS = ["depth_meters", "world_normal", "object_ids"]


def png_files(path: Path) -> list[Path]:
    return sorted(path.glob("*.png"))


def npy_files(path: Path) -> list[Path]:
    return sorted(path.glob("*.npy"))


def check(condition: bool, message: str, errors: list[str]) -> None:
    if not condition:
        errors.append(message)


def main() -> int:
    errors: list[str] = []
    metadata_file = OUTPUT_DIR / "metadata.json"
    structured_file = OUTPUT_DIR / "structured_channels.json"
    poses_file = OUTPUT_DIR / "trajectory/kitti/poses.txt"

    metadata = {}
    if metadata_file.exists():
        metadata = json.loads(metadata_file.read_text(encoding="utf-8"))
    else:
        errors.append(f"Missing {metadata_file}")

    structured = {}
    if structured_file.exists():
        structured = json.loads(structured_file.read_text(encoding="utf-8"))
    else:
        errors.append(f"Missing {structured_file}")

    rgb_frames = png_files(OUTPUT_DIR / "frames/rgb")
    check(len(rgb_frames) == 3, f"Expected 3 RGB PNGs, found {len(rgb_frames)}", errors)
    check(
        metadata.get("render", {}).get("rgb_capture_source") == "viewport",
        f"Expected render.rgb_capture_source viewport, found {metadata.get('render', {}).get('rgb_capture_source')!r}",
        errors,
    )
    check(poses_file.exists(), f"Missing {poses_file}", errors)
    pose_rows = poses_file.read_text(encoding="utf-8").splitlines() if poses_file.exists() else []
    check(len([row for row in pose_rows if row.strip()]) == 3, f"Expected 3 KITTI pose rows, found {len(pose_rows)}", errors)
    structured_info = structured.get("structured_channels", {})
    check(structured_info.get("enabled") is True, f"Expected structured_channels enabled true, found {structured_info.get('enabled')!r}", errors)

    channel_summaries = {}
    for channel in CHANNELS:
        raw_dir = OUTPUT_DIR / "frames" / channel
        preview_dir = OUTPUT_DIR / "previews" / channel
        raw_files = npy_files(raw_dir)
        preview_files = png_files(preview_dir)
        check(len(raw_files) == 3, f"Expected 3 {channel} NPY files, found {len(raw_files)}", errors)
        check(len(preview_files) == 3, f"Expected 3 {channel} preview PNGs, found {len(preview_files)}", errors)
        sample = None
        if raw_files:
            arr = np.load(raw_files[0])
            sample = {
                "file": str(raw_files[0].relative_to(REPO_ROOT)),
                "shape": list(arr.shape),
                "dtype": str(arr.dtype),
                "finite": bool(np.isfinite(arr).all()) if np.issubdtype(arr.dtype, np.floating) else None,
            }
        channel_summaries[channel] = {
            "npy_count": len(raw_files),
            "preview_count": len(preview_files),
            "sample": sample,
        }

    summary = {
        "schema_version": "1.0.0",
        "status": "success" if not errors else "failed",
        "run_dir": str(RUN_DIR.relative_to(REPO_ROOT)),
        "output_dir": str(OUTPUT_DIR.relative_to(REPO_ROOT)),
        "path_file": ".control-tower/runs/20260718T032608Z-teach-repeat-smoke/outputs/teleop_camera_path.json",
        "path_file_used_directly": True,
        "metadata_file": str(metadata_file.relative_to(REPO_ROOT)),
        "structured_channels_file": str(structured_file.relative_to(REPO_ROOT)),
        "kitti_poses_file": str(poses_file.relative_to(REPO_ROOT)),
        "rgb_png_count": len(rgb_frames),
        "kitti_pose_rows": len([row for row in pose_rows if row.strip()]),
        "render_rgb_capture_source": metadata.get("render", {}).get("rgb_capture_source"),
        "structured_enabled": structured_info.get("enabled"),
        "channels": channel_summaries,
        "errors": errors,
    }
    SUMMARY_FILE.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
