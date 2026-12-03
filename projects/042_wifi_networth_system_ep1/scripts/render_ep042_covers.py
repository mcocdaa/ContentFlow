#!/usr/bin/env python3
"""Render Ep042 (全球网速=身价 第1集) dual-aspect (16:9 + 4:3) vivid_scene high-CTR covers."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

REPO_ROOT = Path("/home/mcocdaa/AI_CODE/ContentFlow")
sys.path.insert(0, str(REPO_ROOT))

from core.cover_designer import CoverDesigner  # noqa: E402


def dark_ratio(img: Image.Image) -> float:
    luma = np.asarray(img.convert("L"), dtype=np.uint8)
    return float(np.mean(luma < 45))


def main() -> None:
    proj = REPO_ROOT / "projects/042_wifi_networth_system_ep1"
    parser = argparse.ArgumentParser(description="Render Ep042 16:9 and 4:3 vivid_scene covers.")
    parser.add_argument(
        "--anchor",
        type=Path,
        default=proj / "assets/keyframes/cover_anchor.png",
        help="Path to clean 16:9 cover anchor image.",
    )
    parser.add_argument(
        "--skip-watermark-crop",
        action="store_true",
        help="Skip top-left AI badge inpaint and bottom-right 6.7%% clean-crop if anchor is already watermark-free.",
    )
    args = parser.parse_args()

    designer = CoverDesigner()
    anchor_path = args.anchor
    out_16x9 = proj / "delivery/Ep042_网速身价第1集_cover.jpg"
    out_4x3 = proj / "delivery/Ep042_网速身价第1集_cover_4x3.jpg"

    raw_bgr = cv2.imread(str(anchor_path))
    if raw_bgr is None:
        raise FileNotFoundError(f"Unable to read cover anchor image: {anchor_path}")
    raw_1080 = cv2.resize(raw_bgr, (1920, 1080), interpolation=cv2.INTER_AREA)

    if args.skip_watermark_crop:
        cropped = raw_1080
    else:
        # Inpaint only tiny top-left AI badge on bright sky; clean-crop bottom-right 6.7% to remove corner watermark.
        tl_mask = np.zeros((1080, 1920), dtype=np.uint8)
        tl_mask[10:80, 10:176] = 255
        clean_tl = cv2.inpaint(raw_1080, tl_mask, 5, cv2.INPAINT_TELEA)
        cropped = clean_tl[0:1008, 0:1792]  # exact 16:9, removes bottom-right badge cleanly

    base = Image.fromarray(cv2.cvtColor(cropped, cv2.COLOR_BGR2RGB)).resize(
        (1920, 1080), Image.Resampling.LANCZOS
    ).convert("RGBA")

    # Gentle left-side warm navy-cyan gradient scrim preserving bright daytime look (dark_ratio << 15%)
    scrim = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    s_draw = ImageDraw.Draw(scrim)
    for x in range(740):
        alpha = int(round(94.0 * (1.0 - x / 740.0)))
        s_draw.line([(x, 0), (x, 1080)], fill=(12, 30, 48, alpha))
    base.alpha_composite(scrim)

    text_x = 254
    max_text_w = 432  # x=254..686, strictly inside 4:3 safe margin (240..1680) and clear of right characters

    designer._draw_capsule_badge(
        base,
        text_x,
        106,
        "脑洞新番 · 第1集",
        bg_color=(234, 88, 12, 250),
        border_color=(255, 224, 60, 255),
    )

    hook_lines = ["网速变身价？", "只剩1KB卡死!", "飞行模式反杀"]
    colors = [designer.COLOR_GOLD, designer.COLOR_CYAN, designer.COLOR_WHITE]
    start_sizes = [108, 108, 96]
    cur_y = 234
    draw = ImageDraw.Draw(base)
    for idx, line in enumerate(hook_lines):
        font = designer._fit_font_to_width(
            draw,
            line,
            max_width=max_text_w,
            start_size=start_sizes[idx],
            min_size=48,
        )
        bbox = designer._draw_stroked_text(
            base,
            (text_x, cur_y),
            line,
            font=font,
            fill=colors[idx],
            stroke_width=10,
            shadow_offset=(5, 7),
        )
        line_h = bbox[3] - bbox[1]
        cur_y += max(line_h + 40, 150)

    designer._draw_bottom_tags(base, text_x, 860, ["100%原创番剧", "评论报你网速"])

    final_16x9 = base.convert("RGB").filter(ImageFilter.UnsharpMask(radius=1.4, percent=140, threshold=1))
    out_16x9.parent.mkdir(parents=True, exist_ok=True)
    final_16x9.save(out_16x9, format="JPEG", quality=95, subsampling=0)

    final_4x3 = final_16x9.crop((240, 0, 1680, 1080))
    final_4x3.save(out_4x3, format="JPEG", quality=95, subsampling=0)

    print(f"16x9: {final_16x9.size}, dark_ratio(<45)={dark_ratio(final_16x9):.4f} -> {out_16x9}")
    print(f"4x3 : {final_4x3.size}, dark_ratio(<45)={dark_ratio(final_4x3):.4f} -> {out_4x3}")


if __name__ == "__main__":
    main()
