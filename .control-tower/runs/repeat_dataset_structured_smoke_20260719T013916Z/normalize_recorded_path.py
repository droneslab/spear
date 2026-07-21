#!/usr/bin/env python3
from __future__ import annotations

import json
from pathlib import Path


RUN_DIR = Path(__file__).resolve().parent
SOURCE_PATH = RUN_DIR.parents[1] / "runs" / "20260718T032608Z-teach-repeat-smoke" / "outputs" / "teleop_camera_path.json"
OUTPUT_PATH = RUN_DIR / "teleop_camera_path_kitti_case_normalized.json"


def normalize_vector(value):
    return {
        "X": value.get("X", value.get("x")),
        "Y": value.get("Y", value.get("y")),
        "Z": value.get("Z", value.get("z")),
    }


def normalize_rotator(value):
    return {
        "Pitch": value.get("Pitch", value.get("pitch")),
        "Yaw": value.get("Yaw", value.get("yaw")),
        "Roll": value.get("Roll", value.get("roll")),
    }


def main() -> int:
    with SOURCE_PATH.open("r", encoding="utf-8") as f:
        document = json.load(f)
    for sample in document["samples"]:
        camera = sample["camera"]
        camera["camera_location"] = normalize_vector(camera["camera_location"])
        camera["camera_rotation"] = normalize_rotator(camera["camera_rotation"])
    with OUTPUT_PATH.open("w", encoding="utf-8") as f:
        json.dump(document, f, indent=2, sort_keys=True)
        f.write("\n")
    print(OUTPUT_PATH)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
