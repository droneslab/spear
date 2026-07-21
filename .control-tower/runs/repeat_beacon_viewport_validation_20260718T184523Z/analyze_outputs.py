#!/usr/bin/env python3
import json
from pathlib import Path

from PIL import Image, ImageDraw


RUN_DIR = Path("/home/yashturkar/Workspace/spear/.control-tower/runs/repeat_beacon_viewport_validation_20260718T184523Z")
NEW_DIR = Path("/tmp/shopping_mall_replay_beacon_x2_viewport")
BASELINE_DIR = Path("/tmp/shopping_mall_replay_beacon_x2")
KEY_FRAMES = [0, 25, 50, 75, 100, 150, 200, 271, 350, 432]


def frame_path(root: Path, idx: int) -> Path:
    return root / "frames" / "rgb" / f"frame_{idx:04d}.png"


def load_metadata(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def image_stats(path: Path) -> dict:
    img = Image.open(path).convert("RGB")
    pixels = list(img.getdata())
    total = len(pixels)
    luma_sum = 0.0
    nonblack = 0
    bright = 0
    for r, g, b in pixels:
        y = 0.2126 * r + 0.7152 * g + 0.0722 * b
        luma_sum += y
        if y > 5:
            nonblack += 1
        if y > 220:
            bright += 1
    return {
        "path": str(path),
        "width": img.width,
        "height": img.height,
        "mean_luma": round(luma_sum / total, 4),
        "nonblack_fraction": round(nonblack / total, 6),
        "bright_fraction": round(bright / total, 6),
    }


def make_sheet(paths, labels, out_path: Path, cols: int = 5, thumb_width: int = 360) -> None:
    thumbs = []
    label_h = 24
    margin = 10
    for path in paths:
        img = Image.open(path).convert("RGB")
        ratio = thumb_width / img.width
        thumb = img.resize((thumb_width, int(img.height * ratio)), Image.Resampling.LANCZOS)
        thumbs.append(thumb)
    cell_w = thumb_width
    cell_h = max(t.height for t in thumbs) + label_h
    rows = (len(thumbs) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cell_w + (cols + 1) * margin, rows * cell_h + (rows + 1) * margin), (24, 24, 24))
    draw = ImageDraw.Draw(sheet)
    for i, (thumb, label) in enumerate(zip(thumbs, labels)):
        row = i // cols
        col = i % cols
        x = margin + col * (cell_w + margin)
        y = margin + row * (cell_h + margin)
        draw.text((x, y), label, fill=(235, 235, 235))
        sheet.paste(thumb, (x, y + label_h))
    sheet.save(out_path, quality=92)


def main() -> None:
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    metadata = load_metadata(NEW_DIR / "metadata.json")
    commands = metadata.get("viewport_rgb_capture", {}).get("screenshot_commands", [])

    attempted = len(commands)
    frame_status = []
    shot_saved = 0
    highres_saved = 0
    fallback_used = 0
    shot_waits = []
    highres_waits = []
    for command in commands:
        attempts = command.get("attempts", [])
        shot = next((a for a in attempts if str(a.get("command", "")).startswith("Shot ")), None)
        highres = next((a for a in attempts if str(a.get("command", "")).startswith("HighResShot ")), None)
        if shot:
            shot_waits.append(shot.get("wait_frames"))
            if shot.get("saved"):
                shot_saved += 1
        if highres:
            highres_waits.append(highres.get("wait_frames"))
            if highres.get("saved"):
                highres_saved += 1
        if shot and highres and not shot.get("saved") and highres.get("saved"):
            fallback_used += 1

    present_key_frames = [i for i in KEY_FRAMES if frame_path(NEW_DIR, i).exists()]
    for i in present_key_frames:
        new_stat = image_stats(frame_path(NEW_DIR, i))
        base_stat = image_stats(frame_path(BASELINE_DIR, i)) if frame_path(BASELINE_DIR, i).exists() else None
        frame_status.append({"frame": i, "new": new_stat, "baseline": base_stat})

    new_paths = [frame_path(NEW_DIR, i) for i in present_key_frames]
    new_labels = [f"viewport frame {i:04d}" for i in present_key_frames]
    make_sheet(new_paths, new_labels, RUN_DIR / "contact_sheet_viewport_keyframes.jpg")

    compare_paths = []
    compare_labels = []
    for i in present_key_frames:
        if frame_path(BASELINE_DIR, i).exists():
            compare_paths.append(frame_path(BASELINE_DIR, i))
            compare_labels.append(f"baseline {i:04d}")
        compare_paths.append(frame_path(NEW_DIR, i))
        compare_labels.append(f"viewport {i:04d}")
    make_sheet(compare_paths, compare_labels, RUN_DIR / "contact_sheet_baseline_vs_viewport_keyframes.jpg", cols=4)

    summary = {
        "metadata_checks": {
            "render_rgb_capture_source": metadata.get("render", {}).get("rgb_capture_source"),
            "viewport_fov_applied": metadata.get("viewport_rgb_capture", {}).get("fov_state", {}).get("applied"),
            "viewport_fov_requested": metadata.get("viewport_rgb_capture", {}).get("fov_state", {}).get("requested"),
            "render_frame_count": metadata.get("render", {}).get("frame_count"),
            "width": metadata.get("render", {}).get("width"),
            "height": metadata.get("render", {}).get("height"),
            "fps": metadata.get("render", {}).get("fps"),
            "outer_cone_angle": metadata.get("render", {}).get("flashlight_profile", {}).get("outer_cone_angle"),
            "inner_cone_angle": metadata.get("render", {}).get("flashlight_profile", {}).get("inner_cone_angle"),
        },
        "screenshot_summary": {
            "commands": attempted,
            "shot_saved": shot_saved,
            "highres_saved": highres_saved,
            "fallback_used_after_shot_no_save": fallback_used,
            "unique_shot_wait_frames": sorted(set(shot_waits)),
            "unique_highres_wait_frames": sorted(set(highres_waits)),
        },
        "present_key_frames": present_key_frames,
        "frame_stats": frame_status,
        "artifacts": {
            "viewport_contact_sheet": str(RUN_DIR / "contact_sheet_viewport_keyframes.jpg"),
            "comparison_contact_sheet": str(RUN_DIR / "contact_sheet_baseline_vs_viewport_keyframes.jpg"),
        },
    }
    (RUN_DIR / "analysis_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
