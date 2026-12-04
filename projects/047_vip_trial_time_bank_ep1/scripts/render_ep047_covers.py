#!/usr/bin/env python3
"""Render Ep047 (时间银行纪事 第1集 · 95s免费试播) dual-aspect (16:9 + 4:3) vivid_scene high-CTR covers."""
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


def resolve_anchor(proj: Path, explicit: str | None) -> Path:
    if explicit:
        p = Path(explicit)
        if not p.exists():
            raise FileNotFoundError(f"Cover anchor not found: {p}")
        return p
    for cand in (
        proj / "assets/clean_anchors/cover_anchor_clean.png",
        proj / "assets/keyframes/cover_anchor.png",
    ):
        if cand.exists():
            return cand
    raise FileNotFoundError(f"No cover anchor found in {proj / 'assets'}.")


def center_crop_16x9_to_1080p(bgr: np.ndarray) -> np.ndarray:
    h, w = bgr.shape[:2]
    target_ratio = 16.0 / 9.0
    cur_ratio = w / float(h)
    if abs(cur_ratio - target_ratio) > 0.002:
        if cur_ratio > target_ratio:
            new_w = max(1, int(round(h * target_ratio)))
            x0 = (w - new_w) // 2
            bgr = bgr[:, x0 : x0 + new_w]
        else:
            new_h = max(1, int(round(w / target_ratio)))
            y0 = (h - new_h) // 2
            bgr = bgr[y0 : y0 + new_h, :]
    interp = cv2.INTER_AREA if bgr.shape[1] >= 1920 else cv2.INTER_CUBIC
    return cv2.resize(bgr, (1920, 1080), interpolation=interp)


def main() -> None:
    parser = argparse.ArgumentParser(description="Render Ep047 16:9 and 4:3 vivid_scene covers.")
    parser.add_argument("--anchor", default=None, help="Override path to cover_anchor.png.")
    parser.add_argument(
        "--skip-watermark-crop",
        action="store_true",
        help="Skip corner badge inpaint when anchor is already watermark-free (e.g. glm-image --normalize-1080p).",
    )
    args = parser.parse_args()

    designer = CoverDesigner()
    proj = REPO_ROOT / "projects/047_vip_trial_time_bank_ep1"
    anchor_path = resolve_anchor(proj, args.anchor)
    out_16x9 = proj / "delivery/Ep047_时间银行第1集_cover.jpg"
    out_4x3 = proj / "delivery/Ep047_时间银行第1集_cover_4x3.jpg"

    raw_bgr = cv2.imread(str(anchor_path))
    if raw_bgr is None:
        raise RuntimeError(f"Failed to read anchor image: {anchor_path}")
    raw_1080 = center_crop_16x9_to_1080p(raw_bgr)

    if args.skip_watermark_crop or anchor_path.name.endswith("_clean.png"):
        clean_rgb = cv2.cvtColor(raw_1080, cv2.COLOR_BGR2RGB)
    else:
        # Clean Zhipu glm-image bottom-right AI badge (y=984..1080, x=1716..1920)
        br_mask = np.zeros((1080, 1920), dtype=np.uint8)
        br_mask[984:1080, 1716:1920] = 255
        clean_br = cv2.inpaint(raw_1080, br_mask, 5, cv2.INPAINT_TELEA)
        clean_rgb = cv2.cvtColor(clean_br, cv2.COLOR_BGR2RGB)

    # Shift characters +190px right so left 4:3-safe headline column (x=254..644) has ZERO face overlap,
    # while both Master Sheng (x=650..1000) and Gu Chen (x=1200..1660) remain cleanly inside the 4:3 crop (240..1680).
    shift_px = 190
    shifted = np.empty_like(clean_rgb)
    shifted[:, shift_px:] = clean_rgb[:, : 1920 - shift_px]
    # Seamless mirrored sunlit marble-hall fill on the newly exposed far-left strip (x=0..190)
    left_fill = np.fliplr(clean_rgb[:, :shift_px])
    shifted[:, :shift_px] = left_fill
    # Soft 24px feather across the mirror seam at x=shift_px
    seam_w = 24
    for dx in range(-seam_w // 2, seam_w // 2):
        col = shift_px + dx
        if 1 <= col < 1919:
            alpha = (dx + seam_w // 2) / float(seam_w)
            shifted[:, col] = (
                (1.0 - alpha) * shifted[:, max(0, shift_px - seam_w // 2 - 1)].astype(np.float32)
                + alpha * shifted[:, min(1919, shift_px + seam_w // 2)].astype(np.float32)
            ).astype(np.uint8)
    base = Image.fromarray(shifted).convert("RGBA")

    # Gentle left-side royal sapphire scrim preserving sunlit ivory-gold marble look (dark_ratio < 15%)
    scrim = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    s_draw = ImageDraw.Draw(scrim)
    for x in range(690):
        alpha = int(round(82.0 * (1.0 - x / 690.0)))
        s_draw.line([(x, 0), (x, 1080)], fill=(18, 36, 74, alpha))
    base.alpha_composite(scrim)

    text_x = 254
    max_text_w = 392  # x=254..646, strictly inside 4:3 safe margin (240..1680) and completely clear of both faces

    designer._draw_capsule_badge(
        base,
        text_x,
        106,
        "深度长番 · 免费试播",
        bg_color=(217, 119, 6, 250),
        border_color=(254, 240, 138, 255),
    )

    hook_lines = ["时间变存款？", "只剩3分钟!", "复利买断首富"]
    colors = [designer.COLOR_GOLD, designer.COLOR_CYAN, designer.COLOR_WHITE]
    start_sizes = [108, 112, 102]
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

    designer._draw_bottom_tags(base, text_x, 860, ["95秒原创剧情", "全片免费公播"])

    final_16x9 = base.convert("RGB").filter(ImageFilter.UnsharpMask(radius=1.4, percent=140, threshold=1))
    out_16x9.parent.mkdir(parents=True, exist_ok=True)
    final_16x9.save(out_16x9, format="JPEG", quality=95, subsampling=0)

    final_4x3 = final_16x9.crop((240, 0, 1680, 1080))
    final_4x3.save(out_4x3, format="JPEG", quality=95, subsampling=0)

    print(f"16x9: {final_16x9.size}, dark_ratio(<45)={dark_ratio(final_16x9):.4f} -> {out_16x9}")
    print(f"4x3 : {final_4x3.size}, dark_ratio(<45)={dark_ratio(final_4x3):.4f} -> {out_4x3}")


if __name__ == "__main__":
    main()
