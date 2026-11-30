"""Compose the Ep028 thumbnail from the unlettered store and courtroom stills."""

import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from core.cover_designer import SAFE_ZONE_X_MAX, SAFE_ZONE_X_MIN, TARGET_HEIGHT, TARGET_WIDTH

PROJECT = Path(__file__).resolve().parents[1]
FONT = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
PAPER = "#FFF4DA"
INK = "#242940"
RED = "#B82D35"
PHOTO_HEIGHT = 824


def photo_panel(name: str, source_height: float, top: float, eye_x: float, output_eye_x: int) -> Image.Image:
    """Choose a crop by its height and eye position. Both axes use the same scale."""
    size = (TARGET_WIDTH // 2, PHOTO_HEIGHT)
    with Image.open(PROJECT / "output" / "stills" / name) as frame:
        if frame.size != (1920, 1080):
            raise ValueError(f"{name}: expected a full 1920×1080 frame, got {frame.size}")
        units_per_pixel = frame.height * source_height / PHOTO_HEIGHT
        left = frame.width * eye_x - output_eye_x * units_per_pixel
        upper = frame.height * top
        source_box = (left, upper, left + size[0] * units_per_pixel, upper + size[1] * units_per_pixel)
        return frame.convert("RGB").resize(size, Image.Resampling.LANCZOS, box=source_box)


def render() -> None:
    stills = PROJECT / "output/stills"
    stills.mkdir(parents=True, exist_ok=True)
    anchors = (
        ("018_*/output/raw_acts/act4_haku_glasses_cfo_takeover.mp4", "0.60", "store.png"),
        ("019_*/output/raw_acts/act6_judge_verdict_boss_guilty.mp4", "2.00", "court.png"),
    )
    for pattern, seconds, name in anchors:
        (source,) = PROJECT.parent.glob(pattern)
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-nostdin",
                "-y",
                "-ss",
                seconds,
                "-i",
                str(source),
                "-frames:v",
                "1",
                "-threads",
                "1",
                "-update",
                "1",
                str(stills / name),
            ],
            check=True,
        )
    cover = Image.new("RGB", (TARGET_WIDTH, TARGET_HEIGHT), PAPER)
    cover.paste(photo_panel("store.png", 1.0, 0.0, 0.49, 540), (0, 0))
    cover.paste(photo_panel("court.png", 0.45, 0.055, 0.49, 484), (TARGET_WIDTH // 2, 0))
    draw = ImageDraw.Draw(cover)
    draw.rectangle((956, 0, 963, PHOTO_HEIGHT), fill=PAPER)
    draw.rectangle((0, PHOTO_HEIGHT - 8, TARGET_WIDTH, PHOTO_HEIGHT - 1), fill=RED)

    scene_font = ImageFont.truetype(FONT, size=55, index=2)
    for x, label in ((369, "便利店"), (1536, "法庭")):
        width = round(draw.textlength(label, font=scene_font)) + 44
        draw.rounded_rectangle((x - width // 2, 711, x + width // 2, 793), radius=12, fill=PAPER)
        draw.text((x, 752), label, fill=INK, font=scene_font, anchor="mm")

    title_font = ImageFont.truetype(FONT, size=171, index=2)
    title = "同一个人"
    mark = "？"
    title_length = draw.textlength(title, font=title_font)
    # Center the visible glyphs, including the full-width question mark's side bearings.
    bounds = draw.textbbox((0, 0), title + mark, font=title_font, anchor="ls")
    left = (TARGET_WIDTH - bounds[0] - bounds[2]) / 2
    baseline = (PHOTO_HEIGHT + TARGET_HEIGHT - bounds[1] - bounds[3]) / 2
    draw.text((left, baseline), title, fill=INK, font=title_font, anchor="ls")
    draw.text((left + title_length, baseline), mark, fill=RED, font=title_font, anchor="ls")

    delivery = PROJECT / "delivery"
    delivery.mkdir(parents=True, exist_ok=True)
    cover.save(delivery / "Ep028_同一个人_cover.jpg", quality=95, subsampling=0)
    crop = cover.crop((SAFE_ZONE_X_MIN, 0, SAFE_ZONE_X_MAX, TARGET_HEIGHT))
    crop.save(delivery / "Ep028_同一个人_cover_4x3.jpg", quality=95, subsampling=0)


if __name__ == "__main__":
    render()
