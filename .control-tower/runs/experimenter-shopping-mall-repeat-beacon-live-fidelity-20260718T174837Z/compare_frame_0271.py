#!/usr/bin/env python3
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps

RUN_DIR = Path("/home/yashturkar/Workspace/spear/.control-tower/runs/experimenter-shopping-mall-repeat-beacon-live-fidelity-20260718T174837Z")
IMAGES = {
    "prior_bad": Path("/tmp/shopping_mall_replay_beacon/frames/rgb/frame_0271.png"),
    "prior_fix_check": Path("/tmp/shopping_mall_replay_beacon_fix_check/frames/rgb/frame_0271.png"),
    "new_postprocess_warmup": Path("/tmp/shopping_mall_replay_beacon_postprocess_warmup_check/frames/rgb/frame_0271.png"),
}

def luma(arr):
    rgb = arr.astype(np.float32)
    return 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]

def stats(path):
    arr = np.asarray(Image.open(path).convert("RGB"))
    lum = luma(arr)
    return {
        "path": str(path),
        "shape": list(arr.shape),
        "rgb_mean": [float(x) for x in arr.mean(axis=(0, 1))],
        "luma_mean": float(lum.mean()),
        "luma_median": float(np.median(lum)),
        "luma_std": float(lum.std()),
        "luma_p01": float(np.percentile(lum, 1)),
        "luma_p05": float(np.percentile(lum, 5)),
        "luma_p95": float(np.percentile(lum, 95)),
        "luma_p99": float(np.percentile(lum, 99)),
        "dark_fraction_luma_lt_20": float((lum < 20).mean()),
        "bright_fraction_luma_gt_200": float((lum > 200).mean()),
    }

def diff_stats(a_path, b_path):
    a = np.asarray(Image.open(a_path).convert("RGB")).astype(np.float32)
    b = np.asarray(Image.open(b_path).convert("RGB")).astype(np.float32)
    dl = np.abs(luma(a) - luma(b))
    drgb = np.abs(a - b)
    return {
        "a": str(a_path),
        "b": str(b_path),
        "mean_abs_rgb": float(drgb.mean()),
        "mean_abs_luma": float(dl.mean()),
        "median_abs_luma": float(np.median(dl)),
        "p95_abs_luma": float(np.percentile(dl, 95)),
        "p99_abs_luma": float(np.percentile(dl, 99)),
        "max_abs_luma": float(dl.max()),
        "fraction_pixels_abs_luma_gt_5": float((dl > 5).mean()),
        "fraction_pixels_abs_luma_gt_20": float((dl > 20).mean()),
        "fraction_pixels_abs_luma_gt_50": float((dl > 50).mean()),
    }

def labeled_thumb(path, label, width=520):
    im = Image.open(path).convert("RGB")
    ratio = width / im.width
    thumb = im.resize((width, int(im.height * ratio)), Image.Resampling.LANCZOS)
    strip = Image.new("RGB", (thumb.width, 34), (20, 20, 20))
    draw = ImageDraw.Draw(strip)
    draw.text((10, 9), label, fill=(245, 245, 245))
    return Image.new("RGB", (thumb.width, thumb.height + strip.height), (0, 0, 0))._new(
        Image.new("RGB", (thumb.width, thumb.height + strip.height), (0, 0, 0)).im
    )

def add_label(im, label):
    strip = Image.new("RGB", (im.width, 34), (20, 20, 20))
    draw = ImageDraw.Draw(strip)
    draw.text((10, 9), label, fill=(245, 245, 245))
    out = Image.new("RGB", (im.width, im.height + strip.height), (0, 0, 0))
    out.paste(strip, (0, 0))
    out.paste(im, (0, strip.height))
    return out

def make_sheet():
    width = 520
    panels = []
    for label, path in IMAGES.items():
        im = Image.open(path).convert("RGB")
        ratio = width / im.width
        thumb = im.resize((width, int(im.height * ratio)), Image.Resampling.LANCZOS)
        panels.append(add_label(thumb, label))

    new = Image.open(IMAGES["new_postprocess_warmup"]).convert("RGB")
    for label in ("prior_bad", "prior_fix_check"):
        old = Image.open(IMAGES[label]).convert("RGB")
        diff = ImageChops.difference(new, old)
        diff = ImageOps.autocontrast(diff)
        ratio = width / diff.width
        panels.append(add_label(diff.resize((width, int(diff.height * ratio)), Image.Resampling.LANCZOS), f"autocontrast abs diff: new vs {label}"))

    gap = 16
    rows = [panels[:3], panels[3:]]
    row_widths = [sum(p.width for p in row) + gap * (len(row) - 1) for row in rows]
    row_heights = [max(p.height for p in row) for row in rows]
    sheet = Image.new("RGB", (max(row_widths), sum(row_heights) + gap), (45, 45, 45))
    y = 0
    for row, row_h in zip(rows, row_heights):
        x = 0
        for p in row:
            sheet.paste(p, (x, y))
            x += p.width + gap
        y += row_h + gap
    sheet.save(RUN_DIR / "frame_0271_comparison_sheet.png")

summary = {
    "images": {name: stats(path) for name, path in IMAGES.items()},
    "diffs_to_new": {
        "prior_bad_to_new": diff_stats(IMAGES["prior_bad"], IMAGES["new_postprocess_warmup"]),
        "prior_fix_check_to_new": diff_stats(IMAGES["prior_fix_check"], IMAGES["new_postprocess_warmup"]),
    },
}
(RUN_DIR / "frame_0271_stats.json").write_text(json.dumps(summary, indent=2) + "\n")
make_sheet()
