#!/usr/bin/env python3
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

RUN_DIR = Path("/home/yashturkar/Workspace/spear/.control-tower/runs/revalidate_shopping_mall_beacon_viewport_clean_20260718T190745Z")
KEYFRAMES = [0, 50, 150, 230, 271, 432]
ROWS = [
    ("prior_x2", Path("/tmp/shopping_mall_replay_beacon_x2/frames/rgb")),
    ("prior_viewport", Path("/tmp/shopping_mall_replay_beacon_x2_viewport/frames/rgb")),
    ("clean_viewport", Path("/tmp/shopping_mall_replay_beacon_x2_viewport_clean/frames/rgb")),
]
SINGLE = Path("/tmp/shopping_mall_replay_beacon_x2_viewport_clean/frames/rgb")

try:
    FONT = ImageFont.truetype("DejaVuSans.ttf", 18)
    SMALL_FONT = ImageFont.truetype("DejaVuSans.ttf", 15)
except Exception:
    FONT = ImageFont.load_default()
    SMALL_FONT = ImageFont.load_default()


def fit_image(path: Path, box: tuple[int, int]) -> Image.Image:
    image = Image.open(path).convert("RGB")
    image.thumbnail(box, Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", box, (18, 18, 18))
    x = (box[0] - image.width) // 2
    y = (box[1] - image.height) // 2
    canvas.paste(image, (x, y))
    return canvas


def label(draw: ImageDraw.ImageDraw, xy: tuple[int, int], text: str, font=FONT) -> None:
    draw.rectangle([xy[0] - 4, xy[1] - 2, xy[0] + 260, xy[1] + 24], fill=(0, 0, 0))
    draw.text(xy, text, fill=(255, 255, 255), font=font)


def make_clean_sheet() -> None:
    cell = (320, 238)
    header = 32
    cols = len(KEYFRAMES)
    sheet = Image.new("RGB", (cols * cell[0], cell[1] + header), (30, 30, 30))
    draw = ImageDraw.Draw(sheet)
    for col, frame in enumerate(KEYFRAMES):
        name = f"frame_{frame:04d}.png"
        tile = fit_image(SINGLE / name, cell)
        x = col * cell[0]
        sheet.paste(tile, (x, header))
        label(draw, (x + 8, 6), name, SMALL_FONT)
    sheet.save(RUN_DIR / "clean_keyframes_contact_sheet.png")


def make_comparison_sheet() -> None:
    cell = (260, 193)
    label_w = 155
    header = 32
    rows = len(ROWS)
    cols = len(KEYFRAMES)
    sheet = Image.new("RGB", (label_w + cols * cell[0], header + rows * cell[1]), (30, 30, 30))
    draw = ImageDraw.Draw(sheet)
    for col, frame in enumerate(KEYFRAMES):
        label(draw, (label_w + col * cell[0] + 8, 6), f"{frame:04d}", SMALL_FONT)
    for row, (row_name, directory) in enumerate(ROWS):
        y = header + row * cell[1]
        label(draw, (8, y + 8), row_name, SMALL_FONT)
        for col, frame in enumerate(KEYFRAMES):
            path = directory / f"frame_{frame:04d}.png"
            x = label_w + col * cell[0]
            if path.exists():
                sheet.paste(fit_image(path, cell), (x, y))
            else:
                draw.rectangle([x, y, x + cell[0] - 1, y + cell[1] - 1], outline=(180, 60, 60), width=2)
                draw.text((x + 16, y + 16), "missing", fill=(255, 160, 160), font=FONT)
    sheet.save(RUN_DIR / "comparison_keyframes_contact_sheet.png")


if __name__ == "__main__":
    make_clean_sheet()
    make_comparison_sheet()
