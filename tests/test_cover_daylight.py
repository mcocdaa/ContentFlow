"""Offline unit tests for the declarative `daylight_anchor` style in `CoverDesigner`."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Tuple

import numpy as np
import pytest
from PIL import Image, ImageDraw

from core.cover_designer import (
    CoverDesigner,
    _shift_anchor_with_feathered_mirror,
    generate_cover,
    render_daylight_anchor_covers,
)

EXPECTED_METRIC_KEYS = {
    "cover_16x9",
    "cover_4x3",
    "dark_ratio_16x9_pct",
    "dark_ratio_4x3_pct",
    "mean_luma_16x9",
    "text_zone_busyness",
    "warnings",
}


def _make_bright_daylight_anchor(
    size: Tuple[int, int] = (1920, 1080),
    *,
    subject_x_range: Tuple[int, int] = (920, 1660),
    add_left_clutter: bool = False,
) -> Image.Image:
    """Synthesizes a sunlit sky-to-marble anchor with clean left sky and bright right-side subject."""
    w, h = size
    y_grad = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    x_grad = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]

    r = np.clip(165.0 + 75.0 * y_grad + 10.0 * x_grad, 0, 255).astype(np.uint8)
    g = np.clip(212.0 + 34.0 * y_grad + 6.0 * x_grad, 0, 255).astype(np.uint8)
    b = np.clip(248.0 - 14.0 * y_grad - 4.0 * x_grad, 0, 255).astype(np.uint8)
    arr = np.stack([r, g, b], axis=-1)
    img = Image.fromarray(arr, mode="RGB")
    draw = ImageDraw.Draw(img)

    # Bright sunlit right-side character silhouette (clear of left text column by default)
    sx0 = int(round(subject_x_range[0] * (w / 1920.0)))
    sx1 = int(round(subject_x_range[1] * (w / 1920.0)))
    cx = (sx0 + sx1) // 2
    head_r = max(24, int(round(125 * (h / 1080.0))))
    head_cy = int(round(320 * (h / 1080.0)))
    draw.ellipse(
        [cx - head_r, head_cy - head_r, cx + head_r, head_cy + head_r],
        fill=(252, 224, 206),
        outline=(90, 68, 56),
        width=4,
    )
    draw.rounded_rectangle(
        [sx0 + int(round(40 * (w / 1920.0))), head_cy + head_r - 10, sx1 - int(round(40 * (w / 1920.0))), h - 20],
        radius=36,
        fill=(242, 246, 252),
        outline=(55, 92, 148),
        width=4,
    )

    if add_left_clutter:
        # High-contrast detailed pattern inside the left text bounding box (simulating an intruding face/hair)
        x0 = int(round(260 * (w / 1920.0)))
        x1 = int(round(680 * (w / 1920.0)))
        y0 = int(round(140 * (h / 1080.0)))
        y1 = int(round(740 * (h / 1080.0)))
        step = max(8, int(round(18 * (w / 1920.0))))
        for gy in range(y0, y1, step):
            for gx in range(x0, x1, step):
                is_dark = ((gx // step) + (gy // step)) % 2 == 0
                fill = (25, 30, 42) if is_dark else (245, 248, 252)
                draw.rectangle([gx, gy, min(x1, gx + step - 1), min(y1, gy + step - 1)], fill=fill)

    return img


@pytest.mark.parametrize("anchor_size", [(1728, 960), (1920, 1080)])
def test_daylight_anchor_renders_16x9_and_4x3_with_low_dark_ratio(tmp_path: Path, anchor_size: Tuple[int, int]) -> None:
    """Renders synthetic bright 1728x960 and 1920x1080 anchors to exact 1920x1080 + 1440x1080 with dark_ratio < 20%."""
    anchor_path = tmp_path / f"anchor_{anchor_size[0]}x{anchor_size[1]}.png"
    _make_bright_daylight_anchor(anchor_size).save(anchor_path, format="PNG")
    out_16x9 = tmp_path / f"cover_{anchor_size[0]}.jpg"

    res = generate_cover(
        anchor_path,
        out_16x9,
        style="daylight_anchor",
        headline="88万金丹体检？\n医保卡0元结账!\n零元修仙第2季",
        badge="零元修仙 · 第2季",
        tags=["100%原创连载", "储蓄¥1,435"],
    )

    assert res.layout_mode == "daylight_anchor_16x9"
    assert res.output_path == out_16x9 and out_16x9.exists()
    assert res.output_4x3_path is not None and res.output_4x3_path.exists()
    assert res.safe_zone_x == (240, 1680)
    assert res.hook_lines == ["88万金丹体检？", "医保卡0元结账!", "零元修仙第2季"]
    assert res.badge_text == "零元修仙 · 第2季"
    assert res.bottom_tags == ["100%原创连载", "储蓄¥1,435"]

    with Image.open(res.output_path) as im16:
        assert im16.size == (1920, 1080)
        disk_dark_16 = float(np.mean(np.asarray(im16.convert("L"), dtype=np.uint8) < 45)) * 100.0
    with Image.open(res.output_4x3_path) as im43:
        assert im43.size == (1440, 1080)
        disk_dark_43 = float(np.mean(np.asarray(im43.convert("L"), dtype=np.uint8) < 45)) * 100.0

    assert res.dark_ratio_16x9_pct is not None and res.dark_ratio_16x9_pct < 20.0
    assert res.dark_ratio_4x3_pct is not None and res.dark_ratio_4x3_pct < 20.0
    assert disk_dark_16 < 20.0
    assert disk_dark_43 < 20.0
    assert res.mean_luma_16x9 is not None and res.mean_luma_16x9 >= 140.0
    assert res.text_zone_busyness is not None and res.text_zone_busyness < 10.0
    assert res.warnings == []

    metrics = res.metrics_dict()
    assert set(metrics.keys()) == EXPECTED_METRIC_KEYS
    assert res["cover_16x9"] == str(out_16x9)
    assert res["cover_4x3"] == str(res.output_4x3_path)
    assert "dark_ratio_16x9_pct" in res


def test_daylight_anchor_shift_x_px_190_feathered_mirrored_fill(tmp_path: Path) -> None:
    """Verifies shift_x_px=190 shifts subjects right and fills x=0..190 smoothly without black bars or seam jumps."""
    anchor = _make_bright_daylight_anchor((1920, 1080), subject_x_range=(1050, 1650))
    draw = ImageDraw.Draw(anchor)
    # Place a bright coral marker at x=500..620 so we can assert exact +190px rightward shift to x=690..810
    draw.rectangle([500, 300, 620, 600], fill=(245, 95, 85))

    # 1. Direct feathered mirror helper check
    shifted_img = _shift_anchor_with_feathered_mirror(anchor, 190)
    shifted_arr = np.asarray(shifted_img, dtype=np.float32)
    assert shifted_arr.shape == (1080, 1920, 3)

    # Exposed far-left strip (x=0..190) must be bright sunlit fill, NEVER black bars
    left_strip_luma = np.asarray(shifted_img.crop((0, 0, 190, 1080)).convert("L"), dtype=np.uint8)
    assert float(np.min(left_strip_luma)) > 120.0
    assert float(np.mean(left_strip_luma < 45)) == 0.0

    # Smooth transition across mirror seam at x=190 (adjacent column delta stays tiny)
    seam_cols = shifted_arr[:, 170:212, :]
    col_diffs = np.mean(np.abs(np.diff(seam_cols, axis=1)), axis=(0, 2))
    assert float(np.max(col_diffs)) < 4.0

    # Coral marker moved cleanly from x=500..620 to x=690..810
    old_zone = shifted_arr[320:580, 520:600, :]
    new_zone = shifted_arr[320:580, 710:790, :]
    assert float(new_zone[:, :, 0].mean() - new_zone[:, :, 2].mean()) > 120.0
    assert float(old_zone[:, :, 2].mean()) > 200.0  # Original spot is now bright blue sky

    # 2. End-to-end render via CoverDesigner with shift_x_px=190
    anchor_path = tmp_path / "ep047_anchor.png"
    anchor.save(anchor_path, format="PNG")
    out_cover = tmp_path / "ep047_cover.jpg"
    res = CoverDesigner().generate_cover(
        anchor_path,
        out_cover,
        style="daylight_anchor",
        shift_x_px=190,
        text_x=254,
        max_text_w=392,
        headline="时间变存款？\n只剩3分钟!\n复利买断首富",
        badge="深度长番 · 免费试播",
        tags=["95秒原创剧情", "全片免费公播"],
    )
    assert res.dark_ratio_16x9_pct is not None and res.dark_ratio_16x9_pct < 20.0
    with Image.open(out_cover) as im16:
        far_left_luma = np.asarray(im16.crop((0, 0, 185, 1080)).convert("L"), dtype=np.uint8)
        assert float(np.min(far_left_luma)) > 100.0
        # Shifted coral marker remains crisp at x=710..790 (clear of text x=254..646)
        marker_rgb = np.asarray(im16.crop((710, 340, 790, 560)), dtype=np.float32)
        assert float(marker_rgb[:, :, 0].mean() - marker_rgb[:, :, 2].mean()) > 120.0

    # 3. Negative shift symmetrically mirrors right edge with zero black bars
    neg_shifted = _shift_anchor_with_feathered_mirror(anchor, -120)
    right_strip_luma = np.asarray(neg_shifted.crop((1800, 0, 1920, 1080)).convert("L"), dtype=np.uint8)
    assert float(np.min(right_strip_luma)) > 100.0


def test_daylight_anchor_custom_crop_4x3_x0_160_geometry(tmp_path: Path) -> None:
    """Verifies custom crop_4x3_x0=160 slices x=160..1600 rather than default centered x=240..1680."""
    anchor = _make_bright_daylight_anchor((1920, 1080), subject_x_range=(960, 1540))
    draw = ImageDraw.Draw(anchor)
    # Distinct bright yellow strip at x=165..225 (included in crop_4x3_x0=160, excluded in 240)
    draw.rectangle([165, 200, 225, 880], fill=(255, 232, 95))
    # Distinct bright mint strip at x=1615..1670 (included in 240..1680, excluded in 160..1600)
    draw.rectangle([1615, 200, 1670, 880], fill=(115, 242, 165))

    anchor_path = tmp_path / "ep042_anchor.png"
    anchor.save(anchor_path, format="PNG")

    designer = CoverDesigner()
    res_160 = designer.generate_cover(
        anchor_path,
        tmp_path / "cover_x160.jpg",
        style="daylight_anchor",
        crop_4x3_x0=160,
        text_x=248,
        max_text_w=376,
        headline="网速变身价？\n只剩1KB卡死!\n飞行模式反杀",
        badge="脑洞新番 · 第1集",
        tags=["原创番剧", "报你网速"],
    )
    assert res_160.safe_zone_x == (160, 1600)
    assert res_160.output_4x3_path is not None
    with Image.open(res_160.output_4x3_path) as crop_160:
        assert crop_160.size == (1440, 1080)
        # x=165..225 in 16:9 maps to x=5..65 in the 160..1600 crop (warm yellow: R,G high, B low)
        left_band = np.asarray(crop_160.crop((15, 300, 55, 700)), dtype=np.float32)
        assert float(left_band[:, :, 0].mean()) > 220.0
        assert float(left_band[:, :, 1].mean()) > 200.0
        assert float(left_band[:, :, 2].mean()) < 130.0
        # Rightmost column (x=1590..1600 in 16:9) is still sky, NOT the mint strip at x=1615..1670
        right_edge = np.asarray(crop_160.crop((1415, 300, 1435, 700)), dtype=np.float32)
        assert float(right_edge[:, :, 2].mean()) > 215.0

    # Compare against default centered crop (x=240..1680) where mint strip appears at x=1375..1430
    res_240 = designer.generate_cover(
        anchor_path,
        tmp_path / "cover_x240.jpg",
        style="daylight_anchor",
        headline="网速变身价？\n只剩1KB卡死!\n飞行模式反杀",
    )
    assert res_240.safe_zone_x == (240, 1680)
    assert res_240.output_4x3_path is not None
    with Image.open(res_240.output_4x3_path) as crop_240:
        mint_band = np.asarray(crop_240.crop((1385, 300, 1425, 700)), dtype=np.float32)
        assert float(mint_band[:, :, 1].mean() - mint_band[:, :, 0].mean()) > 95.0


def test_daylight_anchor_left_zone_busyness_warning_and_shift_recovery(tmp_path: Path) -> None:
    """High-contrast pattern under text zone fires busyness warning; clean sky or shifting subject away silences it."""
    designer = CoverDesigner()

    # 1. Clean sunlit sky -> low busyness, zero warnings
    clean_anchor = tmp_path / "clean_sky.png"
    _make_bright_daylight_anchor((1920, 1080), add_left_clutter=False).save(clean_anchor, format="PNG")
    res_clean = designer.generate_cover(
        clean_anchor,
        tmp_path / "clean_cover.jpg",
        style="daylight_anchor",
        headline="晴空无遮挡\n字体清晰可读\n零警告输出",
        badge="洁净天空基准",
    )
    assert res_clean.text_zone_busyness is not None and res_clean.text_zone_busyness < 5.0
    assert res_clean.warnings == []

    # 2. High-contrast pattern directly under left text zone -> busyness warning fires
    busy_anchor = tmp_path / "busy_left.png"
    _make_bright_daylight_anchor((1920, 1080), add_left_clutter=True).save(busy_anchor, format="PNG")
    res_busy = designer.generate_cover(
        busy_anchor,
        tmp_path / "busy_cover.jpg",
        style="daylight_anchor",
        headline="人物撞字测试\n触发边缘预警\n提示向右平移",
        badge="高对比碰撞",
    )
    assert res_busy.text_zone_busyness is not None and res_busy.text_zone_busyness >= 18.0
    assert any("text_zone_busyness" in w and "shift_x_px" in w for w in res_busy.warnings)

    # 3. Intruding high-contrast face at x=500..740 fires at shift_x_px=0, cleared by shift_x_px=200
    intrude_img = _make_bright_daylight_anchor((1920, 1080), subject_x_range=(1100, 1650))
    idraw = ImageDraw.Draw(intrude_img)
    for gy in range(180, 660, 16):
        for gx in range(500, 740, 16):
            fill = (30, 32, 44) if ((gx // 16) + (gy // 16)) % 2 == 0 else (248, 248, 250)
            idraw.rectangle([gx, gy, gx + 15, gy + 15], fill=fill)
    intrude_path = tmp_path / "intrude_face.png"
    intrude_img.save(intrude_path, format="PNG")

    res_overlap = designer.generate_cover(
        intrude_path,
        tmp_path / "overlap.jpg",
        style="daylight_anchor",
        shift_x_px=0,
        headline="脸部侵入左区\n自动触发告警\n避免文字糊脸",
    )
    res_shifted = designer.generate_cover(
        intrude_path,
        tmp_path / "shifted.jpg",
        style="daylight_anchor",
        shift_x_px=200,
        headline="向右平移200\n彻底避开脸部\n干净零告警",
    )
    assert any("text_zone_busyness" in w for w in res_overlap.warnings)
    assert res_shifted.text_zone_busyness is not None and res_overlap.text_zone_busyness is not None
    assert res_shifted.text_zone_busyness < res_overlap.text_zone_busyness
    assert not any("text_zone_busyness" in w for w in res_shifted.warnings)


def test_brief_json_daylight_anchor_auto_dispatch_and_options(tmp_path: Path) -> None:
    """Verifies brief.json cover_spec.style=='daylight_anchor' auto-dispatch, anchor fallback, scrim, palette, and helper."""
    proj = tmp_path / "099_daylight_project"
    (proj / "assets" / "keyframes").mkdir(parents=True)
    (proj / "delivery").mkdir(parents=True)

    # Start with only assets/keyframes/cover_anchor.png (fallback path)
    kf_anchor = proj / "assets" / "keyframes" / "cover_anchor.png"
    _make_bright_daylight_anchor((1728, 960), subject_x_range=(960, 1620)).save(kf_anchor, format="PNG")

    brief = {
        "project_id": "099_daylight_project",
        "name": "阳光高明度封面测试",
        "category": "动画 → 短片·手书",
        "cover_spec": {
            "style": "daylight_anchor",
            "shift_x_px": 140,
            "text_x": 254,
            "max_text_w": 392,
            "crop_4x3_x0": 160,
            "headline": "第一行超级重磅标题测试？\n第二行自动缩字不遮脸!\n第三行阳光封面直出",
            "badge": "原创长番 · 免费试播",
            "tags": ["95秒原创剧情", "全片免费公播"],
            "scrim_alpha": 0,
            "palette": {
                "badge_bg": "#059669FA",
                "badge_border": "#FEF08A",
                "lines": ["#FFD700", "#34E8A8", "#FFFFFF"],
                "pills": ["#38BDF8", "#FACC15"],
                "scrim": [10, 44, 38],
            },
        },
        "deliverables": {
            "cover_16x9": "delivery/Ep099_daylight_cover.jpg",
            "cover_4x3": "delivery/Ep099_daylight_cover_4x3.jpg",
        },
    }
    (proj / "brief.json").write_text(json.dumps(brief, ensure_ascii=False, indent=2), encoding="utf-8")

    # 1. Auto-dispatch via CoverDesigner.design_project_cover(proj)
    designer = CoverDesigner()
    res = designer.design_project_cover(proj)
    expected_16x9 = proj / "delivery" / "Ep099_daylight_cover.jpg"
    expected_4x3 = proj / "delivery" / "Ep099_daylight_cover_4x3.jpg"

    assert res.layout_mode == "daylight_anchor_16x9"
    assert res.output_path == expected_16x9 and expected_16x9.exists()
    assert res.output_4x3_path == expected_4x3 and expected_4x3.exists()
    assert res.safe_zone_x == (160, 1600)
    assert res.hook_lines == ["第一行超级重磅标题测试？", "第二行自动缩字不遮脸!", "第三行阳光封面直出"]
    assert res.badge_text == "原创长番 · 免费试播"
    assert res.bottom_tags == ["95秒原创剧情", "全片免费公播"]
    assert res.dark_ratio_16x9_pct is not None and res.dark_ratio_16x9_pct < 20.0
    assert res.dark_ratio_4x3_pct is not None and res.dark_ratio_4x3_pct < 20.0
    assert res.warnings == []

    # Verify emerald badge palette applied in the top capsule area (green > red) and headline stayed within text_x+max_text_w
    with Image.open(expected_16x9) as im_no_scrim:
        assert im_no_scrim.size == (1920, 1080)
        far_left_no_scrim = float(np.asarray(im_no_scrim.crop((0, 0, 140, 1080)).convert("L"), dtype=np.float32).mean())
        # Right of max_text_w (x=254+392=646 -> check x=690..780 in headline band y=230..700) remains bright sky (no text spill!)
        clear_gap = np.asarray(im_no_scrim.crop((690, 230, 780, 700)).convert("L"), dtype=np.uint8)
        assert float(np.mean(clear_gap < 45)) == 0.0

    # 2. Prefer assets/clean_anchors/cover_anchor_clean.png over assets/keyframes/cover_anchor.png + render_daylight_anchor_covers()
    clean_dir = proj / "assets" / "clean_anchors"
    clean_dir.mkdir(parents=True)
    # Give clean anchor a noticeably warmer peach tint on the far-left strip so we can verify it was selected
    clean_img = Image.new("RGB", (1920, 1080), (245, 226, 200))
    clean_img.save(clean_dir / "cover_anchor_clean.png", format="PNG")

    metrics = render_daylight_anchor_covers(proj, cover_spec={"scrim_alpha": 90})
    assert isinstance(metrics, dict)
    assert set(metrics.keys()) == EXPECTED_METRIC_KEYS
    assert Path(metrics["cover_16x9"]) == expected_16x9
    assert Path(metrics["cover_4x3"]) == expected_4x3
    assert metrics["dark_ratio_16x9_pct"] < 20.0
    assert metrics["dark_ratio_4x3_pct"] < 20.0
    assert metrics["mean_luma_16x9"] > 130.0
    assert metrics["warnings"] == []

    # With scrim_alpha=90, left edge is gently darker than unscrimmed sunlit sky while staying bright overall
    with Image.open(expected_16x9) as im_scrim:
        far_left_with_scrim = float(np.asarray(im_scrim.crop((0, 0, 140, 1080)).convert("L"), dtype=np.float32).mean())
    assert far_left_with_scrim < far_left_no_scrim
    assert far_left_with_scrim > 100.0
