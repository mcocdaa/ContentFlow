#!/usr/bin/env python3
"""Render Ep049 (云端记忆典当行 第1集 · 95s免费试播) dual-aspect (16:9 + 4:3) vivid_scene high-CTR covers."""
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
    parser = argparse.ArgumentParser(description="Render Ep049 16:9 and 4:3 vivid_scene covers.")
    parser.add_argument("--anchor", default=None, help="Override path to cover_anchor.png.")
    parser.add_argument(
        "--skip-watermark-crop",
        action="store_true",
        help="Skip corner badge inpaint when anchor is already watermark-free (e.g. glm-image --normalize-1080p --clean-badge).",
    )
    args = parser.parse_args()

    designer = CoverDesigner()
    proj = REPO_ROOT / "projects/049_vip_trial_memory_pawnshop_ep1"
    anchor_path = resolve_anchor(proj, args.anchor)
    out_16x9 = proj / "delivery/Ep049_记忆典当行第1集_cover.jpg"
    out_4x3 = proj / "delivery/Ep049_记忆典当行第1集_cover_4x3.jpg"

    raw_bgr = cv2.imread(str(anchor_path))
    if raw_bgr is None:
        raise RuntimeError(f"Failed to read anchor image: {anchor_path}")
    raw_1080 = center_crop_16x9_to_1080p(raw_bgr)

    if args.skip_watermark_crop or anchor_path.name.endswith("_clean.png"):
        clean_rgb = cv2.cvtColor(raw_1080, cv2.COLOR_BGR2RGB)
        base = Image.fromarray(clean_rgb).convert("RGBA")
    else:
        # Clean Zhipu glm-image bottom-right AI badge (y=984..1080, x=1716..1920) without cropping framing
        br_mask = np.zeros((1080, 1920), dtype=np.uint8)
        br_mask[984:1080, 1716:1920] = 255
        clean_br = cv2.inpaint(raw_1080, br_mask, 5, cv2.INPAINT_TELEA)
        base = Image.fromarray(cv2.cvtColor(clean_br, cv2.COLOR_BGR2RGB)).convert("RGBA")

    # Gentle left-side warm amber-teal scrim preserving ultra-bright sunlit glass-and-wood look (dark_ratio < 15%)
    scrim = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    s_draw = ImageDraw.Draw(scrim)
    for x in range(740):
        alpha = int(round(86.0 * (1.0 - x / 740.0)))
        s_draw.line([(x, 0), (x, 1080)], fill=(48, 30, 14, alpha))
    base.alpha_composite(scrim)

    text_x = 254
    max_text_w = 432  # x=254..686, strictly inside 4:3 safe margin (240..1680) and clear of right characters

    designer._draw_capsule_badge(
        base,
        text_x,
        106,
        "深度长番 · 免费试播",
        bg_color=(180, 83, 9, 250),
        border_color=(254, 240, 138, 255),
    )

    hook_lines = ["1秒记忆换1亿？", "首富忘了密码!", "00号竟是她签的"]
    colors = [designer.COLOR_GOLD, designer.COLOR_CYAN, designer.COLOR_WHITE]
    start_sizes = [100, 104, 98]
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
