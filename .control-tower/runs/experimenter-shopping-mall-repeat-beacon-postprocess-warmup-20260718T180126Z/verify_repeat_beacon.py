#!/usr/bin/env python3
import json
import math
import os
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

RUN_DIR = Path("/home/yashturkar/Workspace/spear/.control-tower/runs/experimenter-shopping-mall-repeat-beacon-postprocess-warmup-20260718T180126Z")
OUTPUT_DIR = Path("/tmp/shopping_mall_replay_beacon_postprocess_warmup_check")
FRAME = OUTPUT_DIR / "frames" / "rgb" / "frame_0271.png"
BASELINES = [
    Path("/tmp/shopping_mall_replay_beacon/frames/rgb/frame_0271.png"),
    Path("/tmp/shopping_mall_replay_beacon_fix_check/frames/rgb/frame_0271.png"),
]


def get_path(data, dotted):
    cur = data
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return False, None
        cur = cur[part]
    return True, cur


def luma_image(path):
    image = Image.open(path).convert("RGB")
    return image.convert("L"), image


def compare_luma(candidate_path, baseline_path):
    cand_luma, cand_rgb = luma_image(candidate_path)
    base_luma, base_rgb = luma_image(baseline_path)
    if cand_luma.size != base_luma.size:
        raise ValueError(f"size mismatch: {candidate_path} {cand_luma.size} vs {baseline_path} {base_luma.size}")
    diff = ImageChops.difference(cand_luma, base_luma)
    hist = diff.histogram()
    pixels = diff.size[0] * diff.size[1]
    total = sum(value * count for value, count in enumerate(hist))
    above_20 = sum(count for value, count in enumerate(hist) if value > 20)
    return {
        "baseline": str(baseline_path),
        "candidate": str(candidate_path),
        "width": diff.size[0],
        "height": diff.size[1],
        "mean_abs_luma": total / pixels,
        "fraction_pixels_abs_luma_gt_20": above_20 / pixels,
    }, cand_rgb, base_rgb, diff


def make_sheet(rows):
    thumbs = []
    labels = []
    candidate = Image.open(FRAME).convert("RGB")
    thumbs.append(candidate.copy())
    labels.append("candidate")
    for baseline in BASELINES:
        if baseline.exists():
            thumbs.append(Image.open(baseline).convert("RGB"))
            labels.append(baseline.parent.parent.parent.name)
            diff = ImageChops.difference(candidate.convert("L"), thumbs[-1].convert("L")).convert("RGB")
            thumbs.append(diff)
            labels.append("abs luma diff")
    if not thumbs:
        return None
    max_w = 360
    margin = 18
    label_h = 28
    scaled = []
    for image in thumbs:
        scale = min(max_w / image.width, 1.0)
        size = (max(1, int(image.width * scale)), max(1, int(image.height * scale)))
        scaled.append(image.resize(size))
    sheet_w = sum(image.width for image in scaled) + margin * (len(scaled) + 1)
    sheet_h = max(image.height for image in scaled) + label_h + margin * 2
    sheet = Image.new("RGB", (sheet_w, sheet_h), "white")
    draw = ImageDraw.Draw(sheet)
    x = margin
    for label, image in zip(labels, scaled):
        draw.text((x, margin), label, fill=(0, 0, 0))
        sheet.paste(image, (x, margin + label_h))
        x += image.width + margin
    path = RUN_DIR / "frame_0271_comparison_sheet.png"
    sheet.save(path)
    return path


def main():
    metadata_path = OUTPUT_DIR / "metadata.json"
    result = {
        "output_dir": str(OUTPUT_DIR),
        "metadata_path": str(metadata_path),
        "frame_0271": str(FRAME),
        "metadata_checks": {},
        "frame_counts": {},
        "comparisons": [],
        "missing_baselines": [],
        "errors": [],
    }

    if metadata_path.exists():
        metadata = json.loads(metadata_path.read_text())
        checks = {
            "render.startup_warmup_seconds": 3.0,
            "replay_startup_warmup.seconds": 3.0,
            "replay_startup_warmup.frames": 90,
            "post_process_volume_inheritance.requested": True,
            "post_process_volume_inheritance.volume_count": "present",
            "flashlight_ray_traced_shadow_state": "present_json_safe",
        }
        for key, expected in checks.items():
            present, value = get_path(metadata, key)
            ok = False
            if expected == "present":
                ok = present
            elif expected == "present_json_safe":
                ok = present
                if ok:
                    json.dumps(value)
            else:
                ok = present and value == expected
            result["metadata_checks"][key] = {
                "present": present,
                "value": value if present else None,
                "expected": expected,
                "ok": ok,
            }
    else:
        result["errors"].append(f"missing metadata: {metadata_path}")

    rgb_dir = OUTPUT_DIR / "frames" / "rgb"
    result["frame_counts"]["rgb"] = len(list(rgb_dir.glob("frame_*.png"))) if rgb_dir.exists() else 0
    result["frame_counts"]["all_png_under_frames"] = len(list((OUTPUT_DIR / "frames").glob("**/*.png"))) if (OUTPUT_DIR / "frames").exists() else 0

    if FRAME.exists():
        for baseline in BASELINES:
            if baseline.exists():
                stats, _cand_rgb, _base_rgb, _diff = compare_luma(FRAME, baseline)
                result["comparisons"].append(stats)
            else:
                result["missing_baselines"].append(str(baseline))
        sheet_path = make_sheet(result["comparisons"])
        if sheet_path:
            result["comparison_sheet"] = str(sheet_path)
    else:
        result["errors"].append(f"missing comparison frame: {FRAME}")

    result["metadata_pass"] = bool(result["metadata_checks"]) and all(check["ok"] for check in result["metadata_checks"].values())
    result["frames_pass"] = result["frame_counts"]["rgb"] >= 300 and FRAME.exists()
    result["visual_change_pass"] = bool(result["comparisons"]) and all(
        row["mean_abs_luma"] >= 5.0 and row["fraction_pixels_abs_luma_gt_20"] >= 0.05
        for row in result["comparisons"]
    )
    result["overall_pass"] = result["metadata_pass"] and result["frames_pass"] and result["visual_change_pass"] and not result["errors"]

    out_path = RUN_DIR / "verification.json"
    out_path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["overall_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
