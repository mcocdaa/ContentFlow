"""Bilibili 16:9 High-CTR Viral Cover Typography Engine for ContentFlow.

Transforms 9:16 portrait or 16:9 landscape raw assets into 1920x1080 (16:9)
Bilibili viral covers with 4:3 center safe-zone (x: 240..1680) typography,
8px black stroke + drop shadow, top capsule badge, and bottom highlight tags.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps, ImageStat

from config.settings import CONTENTFLOW_ROOT, DEFAULT_FONTS
from core.studio_pack import StudioPack, load_studio_pack

SAFE_ZONE_X_MIN = 240
SAFE_ZONE_X_MAX = 1680
CROP_4X3_WIDTH = 1440
TARGET_WIDTH = 1920
TARGET_HEIGHT = 1080
DAYLIGHT_DEFAULT_TEXT_X = 254
DAYLIGHT_DEFAULT_MAX_TEXT_W = 432
DAYLIGHT_DEFAULT_BUSYNESS_THRESHOLD = 18.0
DAYLIGHT_DARK_RATIO_LIMIT_PCT = 20.0

RGBA = Tuple[int, int, int, int]
RGB = Tuple[int, int, int]


def _parse_rgba_color(raw: Any, default: RGBA) -> RGBA:
    """Parses a hex string ('#RRGGBB' / '#RRGGBBAA') or RGB(A) sequence into an RGBA tuple."""
    if raw is None:
        return default
    if isinstance(raw, str):
        token = raw.strip().lstrip("#")
        if len(token) == 3:
            token = "".join(ch * 2 for ch in token) + "FF"
        elif len(token) == 4:
            token = "".join(ch * 2 for ch in token)
        elif len(token) == 6:
            token = token + "FF"
        if len(token) == 8:
            try:
                return (
                    int(token[0:2], 16),
                    int(token[2:4], 16),
                    int(token[4:6], 16),
                    int(token[6:8], 16),
                )
            except ValueError:
                return default
        return default
    if isinstance(raw, (list, tuple)) and len(raw) in (3, 4):
        try:
            r = max(0, min(255, int(raw[0])))
            g = max(0, min(255, int(raw[1])))
            b = max(0, min(255, int(raw[2])))
            a = max(0, min(255, int(raw[3]))) if len(raw) == 4 else default[3]
            return (r, g, b, a)
        except (TypeError, ValueError):
            return default
    return default


def _parse_headline_lines(headline: Any) -> List[str]:
    """Splits a multiline headline string or sequence into up to 3 stripped non-empty lines."""
    if headline is None:
        return []
    if isinstance(headline, (list, tuple)):
        return [str(item).strip() for item in headline if str(item).strip()][:3]
    text = str(headline).replace("\\n", "\n")
    return [line.strip() for line in text.splitlines() if line.strip()][:3]


def _normalize_scrim_alpha(raw: Any) -> int:
    """Normalizes scrim alpha from either 0..255 int or 0.0..1.0 float into clamped 0..255 int."""
    if raw is None or isinstance(raw, bool):
        return 0
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return 0
    if val <= 0.0:
        return 0
    if isinstance(raw, float) and val <= 1.0:
        return max(0, min(255, int(round(val * 255.0))))
    return max(0, min(255, int(round(val))))


def _compute_luma_metrics(img: Image.Image) -> Tuple[float, float]:
    """Returns (dark_ratio_pct, mean_luma) where dark pixels have luma < 45."""
    luma = np.asarray(img.convert("L"), dtype=np.uint8)
    dark_ratio_pct = round(float(np.mean(luma < 45)) * 100.0, 2)
    mean_luma = round(float(np.mean(luma)), 2)
    return dark_ratio_pct, mean_luma


def _measure_text_zone_busyness(img: Image.Image, box: Tuple[int, int, int, int]) -> float:
    """Estimates pre-text edge busyness in `box` via peak 2x3-tile mean 3x3 Sobel gradient magnitude."""
    x0 = max(0, min(img.width, int(box[0])))
    y0 = max(0, min(img.height, int(box[1])))
    x1 = max(0, min(img.width, int(box[2])))
    y1 = max(0, min(img.height, int(box[3])))
    if x1 - x0 < 4 or y1 - y0 < 4:
        return 0.0
    gray = np.asarray(img.crop((x0, y0, x1, y1)).convert("L"), dtype=np.float32)
    gx = (
        -gray[:-2, :-2] + gray[:-2, 2:] - 2.0 * gray[1:-1, :-2] + 2.0 * gray[1:-1, 2:] - gray[2:, :-2] + gray[2:, 2:]
    ) / 4.0
    gy = (
        -gray[:-2, :-2] - 2.0 * gray[:-2, 1:-1] - gray[:-2, 2:] + gray[2:, :-2] + 2.0 * gray[2:, 1:-1] + gray[2:, 2:]
    ) / 4.0
    grad_mag = np.hypot(gx, gy)
    peak_mean = float(np.mean(grad_mag))
    gh, gw = grad_mag.shape
    rows, cols = 3, 2
    if gh >= rows * 4 and gw >= cols * 4:
        for r in range(rows):
            ry0 = (r * gh) // rows
            ry1 = ((r + 1) * gh) // rows
            for c in range(cols):
                cx0 = (c * gw) // cols
                cx1 = ((c + 1) * gw) // cols
                tile_mean = float(np.mean(grad_mag[ry0:ry1, cx0:cx1]))
                if tile_mean > peak_mean:
                    peak_mean = tile_mean
    return round(peak_mean, 2)


def _shift_anchor_with_feathered_mirror(img: Image.Image, shift_x_px: int) -> Image.Image:
    """Shifts an RGB image horizontally and fills the exposed edge via smooth feathered mirrored reflection."""
    rgb = img.convert("RGB")
    w = rgb.width
    shift = max(-(w - 64), min(w - 64, int(shift_x_px)))
    if shift == 0:
        return rgb

    arr = np.asarray(rgb, dtype=np.uint8)
    if shift > 0:
        shifted = np.pad(arr[:, : w - shift], ((0, 0), (shift, 0), (0, 0)), mode="reflect").copy()
        seam_x = shift
    else:
        right_pad = -shift
        shifted = np.pad(arr[:, right_pad:], ((0, 0), (0, right_pad), (0, 0)), mode="reflect").copy()
        seam_x = w - right_pad

    half_w = min(16, abs(shift) // 2, (w - abs(shift)) // 2)
    if half_w >= 2:
        strip_x0 = max(0, seam_x - half_w * 2)
        strip_x1 = min(w, seam_x + half_w * 2)
        strip = shifted[:, strip_x0:strip_x1, :].astype(np.float32)
        sigma = max(2.0, half_w / 2.5)
        k_rad = max(3, int(round(sigma * 2.5)))
        offsets = np.arange(-k_rad, k_rad + 1, dtype=np.float32)
        kernel = np.exp(-0.5 * (offsets / sigma) ** 2)
        kernel /= float(kernel.sum())

        padded_strip = np.pad(strip, ((0, 0), (k_rad, k_rad), (0, 0)), mode="edge")
        blurred = np.zeros_like(strip)
        strip_w = strip.shape[1]
        for idx, weight in enumerate(kernel):
            blurred += float(weight) * padded_strip[:, idx : idx + strip_w, :]

        blend_x0 = max(strip_x0, seam_x - half_w)
        blend_x1 = min(strip_x1, seam_x + half_w + 1)
        xs = np.arange(blend_x0, blend_x1, dtype=np.float32)
        t = np.clip((xs - float(seam_x)) / float(half_w), -1.0, 1.0)
        weights = (0.5 * (1.0 + np.cos(math.pi * t)))[None, :, None]
        orig_slice = shifted[:, blend_x0:blend_x1, :].astype(np.float32)
        blur_slice = blurred[:, (blend_x0 - strip_x0) : (blend_x1 - strip_x0), :]
        blended = (1.0 - weights) * orig_slice + weights * blur_slice
        shifted[:, blend_x0:blend_x1, :] = np.clip(np.rint(blended), 0, 255).astype(np.uint8)

    return Image.fromarray(shifted, mode="RGB")


def _inpaint_zhipu_corner_badge(img: Image.Image) -> Image.Image:
    """Removes the bottom-right Zhipu glm-image badge by delegating to `clean_corner_badge`."""
    import tempfile

    from core.cheap_video_providers import clean_corner_badge

    rgb = img.convert("RGB")
    with tempfile.TemporaryDirectory(prefix="cf_cover_badge_") as tmpdir:
        src_path = Path(tmpdir) / "in.png"
        dst_path = Path(tmpdir) / "out.png"
        rgb.save(src_path, format="PNG")
        clean_corner_badge(src_path, dst_path, preset="zhipu")
        with Image.open(dst_path) as cleaned:
            return cleaned.convert("RGB")


def _safe_int(raw: Any, default: int) -> int:
    if raw is None or isinstance(raw, bool):
        return default
    try:
        return int(raw)
    except (TypeError, ValueError):
        return default


def _safe_float(raw: Any, default: float) -> float:
    if raw is None or isinstance(raw, bool):
        return default
    try:
        return float(raw)
    except (TypeError, ValueError):
        return default


@dataclass
class DaylightPalette:
    badge_bg: RGBA = (217, 119, 6, 250)
    badge_border: RGBA = (254, 240, 138, 255)
    badge_text: RGBA = (255, 255, 255, 255)
    lines: Tuple[RGBA, RGBA, RGBA] = (
        (255, 215, 0, 255),
        (0, 240, 255, 255),
        (255, 255, 255, 255),
    )
    pills: List[RGBA] = field(default_factory=lambda: [(0, 240, 255, 255), (255, 215, 0, 255)])
    pill_bg: RGBA = (10, 22, 42, 230)
    scrim_color: RGB = (12, 30, 48)

    @classmethod
    def from_dict(cls, raw: Optional[Dict[str, Any]]) -> "DaylightPalette":
        defaults = cls()
        if not isinstance(raw, dict):
            return defaults

        badge_bg = _parse_rgba_color(raw.get("badge_bg"), defaults.badge_bg)
        badge_border = _parse_rgba_color(raw.get("badge_border"), defaults.badge_border)
        badge_text = _parse_rgba_color(raw.get("badge_text"), defaults.badge_text)

        raw_lines = raw.get("lines") or raw.get("headline_colors") or raw.get("line_colors")
        parsed_lines = list(defaults.lines)
        if isinstance(raw_lines, (list, tuple)) and raw_lines:
            for idx in range(3):
                src_color = raw_lines[idx % len(raw_lines)]
                parsed_lines[idx] = _parse_rgba_color(src_color, parsed_lines[idx])
        for idx, key in enumerate(("line1", "line2", "line3")):
            if key in raw:
                parsed_lines[idx] = _parse_rgba_color(raw.get(key), parsed_lines[idx])

        raw_pills = raw.get("pills") or raw.get("pill_accents") or raw.get("tag_colors")
        parsed_pills: List[RGBA] = list(defaults.pills)
        if isinstance(raw_pills, (list, tuple)) and raw_pills:
            parsed_pills = [
                _parse_rgba_color(item, defaults.pills[idx % len(defaults.pills)]) for idx, item in enumerate(raw_pills)
            ]

        pill_bg = _parse_rgba_color(raw.get("pill_bg") or raw.get("tag_bg"), defaults.pill_bg)
        scrim_rgba = _parse_rgba_color(
            raw.get("scrim") or raw.get("scrim_color"),
            (defaults.scrim_color[0], defaults.scrim_color[1], defaults.scrim_color[2], 255),
        )
        return cls(
            badge_bg=badge_bg,
            badge_border=badge_border,
            badge_text=badge_text,
            lines=(parsed_lines[0], parsed_lines[1], parsed_lines[2]),
            pills=parsed_pills,
            pill_bg=pill_bg,
            scrim_color=(scrim_rgba[0], scrim_rgba[1], scrim_rgba[2]),
        )


@dataclass
class DaylightAnchorOptions:
    shift_x_px: int = 0
    text_x: int = DAYLIGHT_DEFAULT_TEXT_X
    max_text_w: int = DAYLIGHT_DEFAULT_MAX_TEXT_W
    crop_4x3_x0: int = SAFE_ZONE_X_MIN
    scrim_alpha: int = 0
    scrim_width: Optional[int] = None
    palette: DaylightPalette = field(default_factory=DaylightPalette)
    clean_badge: bool = False
    busyness_warn_threshold: float = DAYLIGHT_DEFAULT_BUSYNESS_THRESHOLD
    badge_y: int = 106
    headline_y: int = 234
    tags_y: int = 860
    headline_sizes: Tuple[int, int, int] = (104, 104, 98)

    @classmethod
    def from_spec(
        cls,
        spec: Optional[Dict[str, Any]],
        *,
        crop_4x3_x0_override: Optional[int] = None,
    ) -> "DaylightAnchorOptions":
        data = spec if isinstance(spec, dict) else {}
        shift_x_px = _safe_int(data.get("shift_x_px"), 0)
        text_x = max(0, min(TARGET_WIDTH - 120, _safe_int(data.get("text_x"), DAYLIGHT_DEFAULT_TEXT_X)))
        max_text_w = max(
            120,
            min(TARGET_WIDTH - text_x, _safe_int(data.get("max_text_w"), DAYLIGHT_DEFAULT_MAX_TEXT_W)),
        )
        raw_crop_x0 = crop_4x3_x0_override if crop_4x3_x0_override is not None else data.get("crop_4x3_x0")
        crop_4x3_x0 = max(0, min(TARGET_WIDTH - CROP_4X3_WIDTH, _safe_int(raw_crop_x0, SAFE_ZONE_X_MIN)))
        scrim_alpha = _normalize_scrim_alpha(data.get("scrim_alpha", 0))
        raw_scrim_w = data.get("scrim_width")
        parsed_scrim_w = _safe_int(raw_scrim_w, -1)
        scrim_width = max(120, min(TARGET_WIDTH, parsed_scrim_w)) if parsed_scrim_w > 0 else None
        palette = DaylightPalette.from_dict(data.get("palette"))
        clean_badge = bool(data.get("clean_badge", False))
        busyness_threshold = _safe_float(
            data.get("busyness_warn_threshold"),
            DAYLIGHT_DEFAULT_BUSYNESS_THRESHOLD,
        )
        badge_y = _safe_int(data.get("badge_y"), 106)
        headline_y = _safe_int(data.get("headline_y"), 234)
        tags_y = _safe_int(data.get("tags_y"), 860)

        raw_sizes = data.get("headline_sizes")
        sizes = [104, 104, 98]
        if isinstance(raw_sizes, (list, tuple)) and raw_sizes:
            for idx in range(3):
                sizes[idx] = max(44, min(140, _safe_int(raw_sizes[idx % len(raw_sizes)], sizes[idx])))

        return cls(
            shift_x_px=shift_x_px,
            text_x=text_x,
            max_text_w=max_text_w,
            crop_4x3_x0=crop_4x3_x0,
            scrim_alpha=scrim_alpha,
            scrim_width=scrim_width,
            palette=palette,
            clean_badge=clean_badge,
            busyness_warn_threshold=busyness_threshold,
            badge_y=badge_y,
            headline_y=headline_y,
            tags_y=tags_y,
            headline_sizes=(sizes[0], sizes[1], sizes[2]),
        )


@dataclass
class CoverDesignResult:
    output_path: Path
    output_4x3_path: Optional[Path]
    width: int
    height: int
    source_size: Tuple[int, int]
    layout_mode: str  # "portrait_to_16x9", "landscape_16x9", "vivid_scene_16x9", or "daylight_anchor_16x9"
    safe_zone_x: Tuple[int, int]
    hook_lines: List[str]
    badge_text: str
    bottom_tags: List[str]
    font_path: str
    dark_ratio_16x9_pct: Optional[float] = None
    dark_ratio_4x3_pct: Optional[float] = None
    mean_luma_16x9: Optional[float] = None
    text_zone_busyness: Optional[float] = None
    warnings: List[str] = field(default_factory=list)

    def __contains__(self, key: object) -> bool:
        return isinstance(key, str) and key in self.to_dict()

    def __getitem__(self, key: str) -> Any:
        mapping = self.to_dict()
        return mapping[key]

    def get(self, key: str, default: Any = None) -> Any:
        try:
            return self[key]
        except KeyError:
            return default

    def metrics_dict(self) -> Dict[str, Any]:
        """Returns the structured daylight cover metrics dictionary."""
        return {
            "cover_16x9": str(self.output_path),
            "cover_4x3": str(self.output_4x3_path) if self.output_4x3_path else None,
            "dark_ratio_16x9_pct": self.dark_ratio_16x9_pct,
            "dark_ratio_4x3_pct": self.dark_ratio_4x3_pct,
            "mean_luma_16x9": self.mean_luma_16x9,
            "text_zone_busyness": self.text_zone_busyness,
            "warnings": list(self.warnings),
        }

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["output_path"] = str(self.output_path)
        d["cover_path"] = str(self.output_path)
        d["cover_16x9"] = str(self.output_path)
        d["output_4x3_path"] = str(self.output_4x3_path) if self.output_4x3_path else None
        d["cover_4x3_path"] = str(self.output_4x3_path) if self.output_4x3_path else None
        d["cover_4x3"] = str(self.output_4x3_path) if self.output_4x3_path else None
        d["warnings"] = list(self.warnings)
        return d


class CoverDesigner:
    """Renders 1920x1080 (16:9) high-CTR Bilibili covers and 1440x1080 (4:3) safe crops."""

    COLOR_GOLD = (255, 215, 0, 255)  # #FFD700
    COLOR_WHITE = (255, 255, 255, 255)  # #FFFFFF
    COLOR_CYAN = (0, 240, 255, 255)  # #00F0FF
    COLOR_BLACK = (0, 0, 0, 255)  # #000000

    def __init__(self, font_path: Optional[Union[str, Path]] = None):
        self.font_path = self._resolve_font_path(font_path)

    @staticmethod
    def _resolve_font_path(font_path: Optional[Union[str, Path]] = None) -> str:
        candidates: List[str] = []
        if font_path:
            candidates.append(str(font_path))
        candidates.extend(DEFAULT_FONTS)
        candidates.extend(
            [
                "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
                "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
                "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            ]
        )
        for cand in candidates:
            if Path(cand).exists():
                return cand
        return ""

    def _load_font(self, size: int) -> Union[ImageFont.FreeTypeFont, ImageFont.ImageFont]:
        if self.font_path and Path(self.font_path).exists():
            if "notosanscjk" in self.font_path.lower() and self.font_path.lower().endswith(".ttc"):
                try:
                    return ImageFont.truetype(self.font_path, size=size, index=2)
                except Exception:
                    pass
            return ImageFont.truetype(self.font_path, size=size)
        return ImageFont.load_default(size=size)

    def _fit_font_to_width(
        self,
        draw: ImageDraw.ImageDraw,
        text: str,
        max_width: int,
        start_size: int,
        min_size: int = 44,
        stroke_width: int = 8,
        step: int = 4,
    ) -> Union[ImageFont.FreeTypeFont, ImageFont.ImageFont]:
        size = start_size
        dec = max(1, int(step))
        while size >= min_size:
            font = self._load_font(size)
            bbox = draw.textbbox((0, 0), text, font=font, stroke_width=stroke_width)
            w = bbox[2] - bbox[0]
            if w <= max_width:
                return font
            size -= dec
        return self._load_font(min_size)

    @staticmethod
    def _draw_stroked_text(
        canvas: Image.Image,
        position: Tuple[int, int],
        text: str,
        font: Union[ImageFont.FreeTypeFont, ImageFont.ImageFont],
        fill: Tuple[int, int, int, int],
        stroke_width: int = 8,
        shadow_offset: Tuple[int, int] = (6, 8),
    ) -> Tuple[int, int, int, int]:
        """Draws text with soft drop shadow and thick pure-black stroke for maximum CTR legibility."""
        if not text:
            return (position[0], position[1], position[0], position[1])

        x, y = position
        # Shadow layer
        shadow_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        s_draw = ImageDraw.Draw(shadow_layer)
        s_draw.text(
            (x + shadow_offset[0], y + shadow_offset[1]),
            text,
            font=font,
            fill=(0, 0, 0, 210),
            stroke_width=stroke_width + 2,
            stroke_fill=(0, 0, 0, 210),
        )
        shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=6))
        canvas.alpha_composite(shadow_layer)

        # Foreground stroked text
        draw = ImageDraw.Draw(canvas)
        draw.text(
            (x, y),
            text,
            font=font,
            fill=fill,
            stroke_width=stroke_width,
            stroke_fill=(0, 0, 0, 255),
        )
        raw_bbox = draw.textbbox((x, y), text, font=font, stroke_width=stroke_width)
        return (int(raw_bbox[0]), int(raw_bbox[1]), int(raw_bbox[2]), int(raw_bbox[3]))

    def _draw_capsule_badge(
        self,
        canvas: Image.Image,
        x: int,
        y: int,
        text: str,
        bg_color: Tuple[int, int, int, int] = (230, 35, 95, 240),
        border_color: Tuple[int, int, int, int] = (255, 215, 0, 255),
        text_color: Tuple[int, int, int, int] = (255, 255, 255, 255),
        max_width: Optional[int] = None,
    ) -> Tuple[int, int]:
        """Draws a glowing top capsule badge at (x, y) and returns (width, height)."""
        draw = ImageDraw.Draw(canvas)
        pad_x, pad_y = 28, 14
        font_size = 36
        font = self._load_font(font_size)
        bbox = draw.textbbox((0, 0), text, font=font)
        tw = int(bbox[2] - bbox[0])
        if max_width is not None:
            while font_size > 22 and tw + pad_x * 2 > max_width:
                font_size -= 2
                font = self._load_font(font_size)
                bbox = draw.textbbox((0, 0), text, font=font)
                tw = int(bbox[2] - bbox[0])
        th = int(bbox[3] - bbox[1])
        w = int(tw + pad_x * 2)
        h = int(th + pad_y * 2)

        draw.rounded_rectangle(
            [x, y, x + w, y + h],
            radius=h // 2,
            fill=bg_color,
            outline=border_color,
            width=3,
        )
        # Draw badge text centered inside capsule
        tx = int(x + (w - tw) // 2 - bbox[0])
        ty = int(y + (h - th) // 2 - bbox[1])
        draw.text(
            (tx, ty),
            text,
            font=font,
            fill=text_color,
            stroke_width=2,
            stroke_fill=(0, 0, 0, 200),
        )
        return w, h

    def _draw_bottom_tags(
        self,
        canvas: Image.Image,
        x: int,
        y: int,
        tags: List[str],
        pill_accents: Optional[List[Tuple[int, int, int, int]]] = None,
        pill_bg: Tuple[int, int, int, int] = (10, 22, 42, 230),
        max_width: Optional[int] = None,
    ) -> None:
        """Draws sleek highlight pill tags at the bottom of the safe zone, constrained within `max_width` if given."""
        clean_tags = [str(t).strip() for t in tags if str(t).strip()]
        if not clean_tags:
            return

        draw = ImageDraw.Draw(canvas)
        accents = pill_accents if pill_accents else [(0, 240, 255, 255), (255, 215, 0, 255)]

        def _measure_row(
            fsize: int,
            px: int,
            py: int,
            gap_px: int,
        ) -> Tuple[
            Union[ImageFont.FreeTypeFont, ImageFont.ImageFont],
            List[Tuple[str, Tuple[int, int, int, int], int, int, int, int]],
            int,
        ]:
            fnt = self._load_font(fsize)
            items: List[Tuple[str, Tuple[int, int, int, int], int, int, int, int]] = []
            total = 0
            for i, tag in enumerate(clean_tags):
                bb = draw.textbbox((0, 0), tag, font=fnt)
                tw_i = int(bb[2] - bb[0])
                th_i = int(bb[3] - bb[1])
                w_i = int(tw_i + px * 2)
                h_i = int(th_i + py * 2)
                items.append((tag, (int(bb[0]), int(bb[1]), int(bb[2]), int(bb[3])), tw_i, th_i, w_i, h_i))
                total += w_i + (gap_px if i > 0 else 0)
            return fnt, items, total

        font_size = 34
        pad_x, pad_y, gap = 24, 12, 20
        font, measured, total_w = _measure_row(font_size, pad_x, pad_y, gap)

        if max_width is not None and max_width > 0 and total_w > max_width:
            while font_size > 16 and total_w > max_width:
                font_size -= 2
                pad_x = max(10, int(round(24 * (font_size / 34.0))))
                pad_y = max(6, int(round(12 * (font_size / 34.0))))
                gap = max(10, int(round(20 * (font_size / 34.0))))
                font, measured, total_w = _measure_row(font_size, pad_x, pad_y, gap)

        cur_x = int(x)
        cur_y = int(y)
        limit_x = (int(x) + int(max_width)) if (max_width is not None and max_width > 0) else None

        for idx, (tag, bbox, tw, th, w, h) in enumerate(measured):
            pill_font = font
            pill_bbox = bbox
            pill_tw, pill_th, pill_w, pill_h = tw, th, w, h

            if limit_x is not None and max_width is not None and pill_w > max_width:
                sub_size = font_size
                while sub_size > 12 and pill_w > max_width:
                    sub_size -= 2
                    sub_pad_x = max(8, int(round(24 * (sub_size / 34.0))))
                    pill_font = self._load_font(sub_size)
                    bb = draw.textbbox((0, 0), tag, font=pill_font)
                    pill_bbox = (int(bb[0]), int(bb[1]), int(bb[2]), int(bb[3]))
                    pill_tw = int(bb[2] - bb[0])
                    pill_th = int(bb[3] - bb[1])
                    pill_w = int(pill_tw + sub_pad_x * 2)
                    pill_h = int(pill_th + pad_y * 2)

            if limit_x is not None and cur_x > int(x) and (cur_x + pill_w) > limit_x:
                cur_x = int(x)
                cur_y += pill_h + 10

            draw_w = min(pill_w, max(1, limit_x - cur_x)) if limit_x is not None else pill_w
            accent = accents[idx % len(accents)]
            draw.rounded_rectangle(
                [cur_x, cur_y, cur_x + draw_w, cur_y + pill_h],
                radius=min(14, max(2, pill_h // 2)),
                fill=pill_bg,
                outline=accent,
                width=3,
            )
            tx = int(cur_x + (draw_w - pill_tw) // 2 - pill_bbox[0])
            ty = int(cur_y + (pill_h - pill_th) // 2 - pill_bbox[1])
            draw.text(
                (tx, ty),
                tag,
                font=pill_font,
                fill=accent,
                stroke_width=2,
                stroke_fill=(0, 0, 0, 220),
            )
            cur_x += draw_w + gap

    @staticmethod
    def _fit_subject_panel(
        src: Image.Image, crop: Tuple[float, float, float], subject_x: float, size: Tuple[int, int]
    ) -> Image.Image:
        """Uniformly fill the panel from the requested vertical band and horizontal focal point."""
        top_ratio, bottom_ratio, focus_x = crop
        width, height = size
        top = min(max(0, int(src.height * top_ratio)), src.height - 1)
        bottom = min(src.height, max(top + 1, int(src.height * bottom_ratio)))
        crop_h = min(bottom - top, src.width * height / width)
        crop_w = min(src.width, crop_h * width / height)
        left = max(0.0, min(src.width - crop_w, focus_x * src.width - subject_x * crop_w))
        upper = top + (bottom - top - crop_h) / 2
        box = (left, upper, min(src.width, left + crop_w), min(src.height, upper + crop_h))
        return src.convert("RGB").resize(size, Image.Resampling.LANCZOS, box=box)

    def _compose_portrait_to_16x9(
        self,
        src: Image.Image,
        hook_lines: List[str],
        badge_text: str,
        bottom_tags: List[str],
    ) -> Image.Image:
        """Converts a 9:16 portrait image into a 1920x1080 viral cover."""
        # 1. Build 1920x1080 deep-sea / cyber glowing background from upscaled blurred base image
        bg_scale = max(TARGET_WIDTH / src.width, TARGET_HEIGHT / src.height) * 1.12
        box_w, box_h = TARGET_WIDTH / bg_scale, TARGET_HEIGHT / bg_scale
        left, top = (src.width - box_w) / 2, (src.height - box_h) / 3
        bg = src.convert("RGB").resize(
            (TARGET_WIDTH, TARGET_HEIGHT), Image.Resampling.LANCZOS, box=(left, top, left + box_w, top + box_h)
        )
        bg = bg.filter(ImageFilter.GaussianBlur(radius=32))
        bg = ImageEnhance.Brightness(bg).enhance(0.42)
        bg = ImageEnhance.Color(bg).enhance(1.35)
        canvas = bg.convert("RGBA")

        # 2. Deep ocean / cyber dark gradient vignette on the left for extreme typography contrast
        grad = Image.new("RGBA", (TARGET_WIDTH, TARGET_HEIGHT), (0, 0, 0, 0))
        g_draw = ImageDraw.Draw(grad)
        for x in range(TARGET_WIDTH):
            if x < 980:
                alpha = int(215 - (x / 980.0) * 55)
            elif x < 1260:
                t = (x - 980) / 280.0
                alpha = int(160 * (1.0 - t) + 35 * t)
            else:
                alpha = 35
            g_draw.line([(x, 0), (x, TARGET_HEIGHT)], fill=(6, 14, 32, alpha))

        # Subtle glowing grid lines in background left safe area
        for gx in range(240, 1020, 120):
            g_draw.line([(gx, 0), (gx, TARGET_HEIGHT)], fill=(0, 210, 255, 18), width=1)
        for gy in range(120, TARGET_HEIGHT, 120):
            g_draw.line([(0, gy), (1050, gy)], fill=(0, 210, 255, 18), width=1)
        canvas.alpha_composite(grad)

        # 3. Place HD character subject in right golden visual zone x: 980..1760
        char_target_w = 780  # 1760 - 980 = 780
        char_scale = char_target_w / float(src.width)
        char_h = round(src.height * char_scale)
        # Keep the top of tall portraits and bottom-align shorter ones without stretching the subject.
        if char_h >= TARGET_HEIGHT:
            char_crop = ImageOps.fit(
                src.convert("RGBA"), (char_target_w, TARGET_HEIGHT), Image.Resampling.LANCZOS, centering=(0.5, 0.0)
            )
        else:
            char_img = src.convert("RGBA").resize((char_target_w, char_h), Image.Resampling.LANCZOS)
            char_crop = Image.new("RGBA", (char_target_w, TARGET_HEIGHT), (0, 0, 0, 0))
            char_crop.paste(char_img, (0, TARGET_HEIGHT - char_h))

        # Soft horizontal alpha feather on left & right edge of character panel so it blends seamlessly
        mask = Image.new("L", (char_target_w, TARGET_HEIGHT), 255)
        m_draw = ImageDraw.Draw(mask)
        feather_left = 95
        feather_right = 55
        for fx in range(feather_left):
            a = int(255 * (fx / float(feather_left)) ** 1.4)
            m_draw.line([(fx, 0), (fx, TARGET_HEIGHT)], fill=a)
        for fx in range(feather_right):
            a = int(255 * (fx / float(feather_right)) ** 1.4)
            m_draw.line([(char_target_w - 1 - fx, 0), (char_target_w - 1 - fx, TARGET_HEIGHT)], fill=a)

        # Subtle cyan rim glow behind character
        glow = Image.new("RGBA", (TARGET_WIDTH, TARGET_HEIGHT), (0, 0, 0, 0))
        glow_draw = ImageDraw.Draw(glow)
        glow_draw.ellipse([1040, 80, 1720, 980], fill=(0, 200, 255, 55))
        glow = glow.filter(ImageFilter.GaussianBlur(radius=60))
        canvas.alpha_composite(glow)

        char_layer = Image.new("RGBA", (TARGET_WIDTH, TARGET_HEIGHT), (0, 0, 0, 0))
        char_layer.paste(char_crop, (980, 0), mask=mask)
        canvas.alpha_composite(char_layer)

        # 4. Left safe-zone typography (x: 240..1020, strictly inside 4:3 safe box x: 240..1680)
        text_x = 255
        max_text_w = 1020 - text_x  # 765px max width so it stays strictly within x: 240..1020

        # Top capsule badge
        if badge_text:
            self._draw_capsule_badge(canvas, text_x, 125, badge_text)

        # 3 lines of giant high-contrast stroked main title
        colors = [self.COLOR_GOLD, self.COLOR_WHITE, self.COLOR_CYAN]
        start_sizes = [104, 96, 92]
        cur_y = 245
        draw = ImageDraw.Draw(canvas)
        for idx, line in enumerate(hook_lines[:3]):
            if not line:
                continue
            color = colors[idx % len(colors)]
            target_sz = start_sizes[idx % len(start_sizes)]
            font = self._fit_font_to_width(draw, line, max_width=max_text_w, start_size=target_sz, min_size=52)
            bbox = self._draw_stroked_text(
                canvas,
                (text_x, cur_y),
                line,
                font=font,
                fill=color,
                stroke_width=8,
                shadow_offset=(6, 8),
            )
            line_h = bbox[3] - bbox[1]
            cur_y += max(line_h + 34, 145)

        # Bottom highlight tags
        if bottom_tags:
            self._draw_bottom_tags(canvas, text_x, 865, bottom_tags)

        return canvas

    def _compose_landscape_16x9(
        self,
        src: Image.Image,
        hook_lines: List[str],
        badge_text: str,
        bottom_tags: List[str],
        repair_whiteboard_artifact: bool = True,
        hero_crop_params: Optional[Tuple[float, float, float]] = None,
        transparent_hero_path: Optional[Union[str, Path]] = None,
        hero_alpha_crop_top_ratio: float = 0.68,
    ) -> Image.Image:
        """Converts a 16:9 landscape scene into a 5-Star Split Hero viral cover (Left Dark Hook + Right Waist-Up Hero)."""
        # 1. Build 1920x1080 darkened blurred cyber atmosphere background
        hero_file = Path(transparent_hero_path) if transparent_hero_path else None
        use_transparent_hero = bool(hero_file is not None and hero_file.exists())

        bg = ImageOps.fit(src.convert("RGB"), (TARGET_WIDTH, TARGET_HEIGHT), Image.Resampling.LANCZOS)
        bg = bg.filter(ImageFilter.GaussianBlur(radius=32 if use_transparent_hero else 28))
        bg = ImageEnhance.Brightness(bg).enhance(0.40 if use_transparent_hero else 0.38)
        bg = ImageEnhance.Color(bg).enhance(1.32 if use_transparent_hero else 1.30)
        base = bg.convert("RGBA")

        # 2. Left deep dark cyber gradient vignette (x: 0..1020) for 100% clean typography contrast
        grad = Image.new("RGBA", (TARGET_WIDTH, TARGET_HEIGHT), (0, 0, 0, 0))
        g_draw = ImageDraw.Draw(grad)
        for x in range(TARGET_WIDTH):
            if x < 960:
                alpha = int(225 - (x / 960.0) * 50)
            elif x < 1240:
                t = (x - 960) / 280.0
                alpha = int(175 * (1.0 - t) + 25 * t)
            else:
                alpha = 25
            g_draw.line([(x, 0), (x, TARGET_HEIGHT)], fill=(6, 14, 32, alpha))

        for gx in range(240, 1020, 120):
            g_draw.line([(gx, 0), (gx, TARGET_HEIGHT)], fill=(0, 210, 255, 20), width=1)
        for gy in range(120, TARGET_HEIGHT, 120):
            g_draw.line([(0, gy), (1020, gy)], fill=(0, 210, 255, 20), width=1)
        base.alpha_composite(grad)

        # 3. Place waist/hip-up hero character in right golden visual zone
        if use_transparent_hero and hero_file is not None:
            glow = Image.new("RGBA", (TARGET_WIDTH, TARGET_HEIGHT), (0, 0, 0, 0))
            glow_draw = ImageDraw.Draw(glow)
            glow_draw.ellipse([1025, 58, 1755, 1012], fill=(0, 206, 255, 86))
            glow = glow.filter(ImageFilter.GaussianBlur(radius=58))
            base.alpha_composite(glow)

            with Image.open(hero_file) as raw_hero:
                hero_rgba = raw_hero.convert("RGBA")
                bbox = hero_rgba.getbbox()
                if bbox is not None:
                    ax0, ay0, ax1, ay1 = bbox
                    cut_bottom = ay0 + max(64, int(round((ay1 - ay0) * hero_alpha_crop_top_ratio)))
                    hero_rgba = hero_rgba.crop((ax0, ay0, ax1, min(ay1, cut_bottom)))

                hw, hh = hero_rgba.size
                scale = min(1048.0 / float(max(1, hh)), 840.0 / float(max(1, hw)))
                scaled_w = max(1, int(round(hw * scale)))
                scaled_h = max(1, int(round(hh * scale)))
                hero_scaled = hero_rgba.resize((scaled_w, scaled_h), Image.Resampling.LANCZOS)

            r_ch, g_ch, b_ch, a_ch = hero_scaled.split()
            hero_rgb = Image.merge("RGB", (r_ch, g_ch, b_ch))
            hero_rgb = ImageEnhance.Brightness(hero_rgb).enhance(1.05)
            hero_rgb = ImageEnhance.Contrast(hero_rgb).enhance(1.06)
            hero_rgb = hero_rgb.filter(ImageFilter.UnsharpMask(radius=1.4, percent=145, threshold=2))
            hr, hg, hb = hero_rgb.split()

            paste_y = max(18, TARGET_HEIGHT - scaled_h)
            if hero_alpha_crop_top_ratio < 0.96 and paste_y + scaled_h < TARGET_HEIGHT:
                fade_px = min(36, scaled_h // 4)
                if fade_px > 0:
                    fade_mask = Image.new("L", (scaled_w, scaled_h), 255)
                    f_draw = ImageDraw.Draw(fade_mask)
                    for fy in range(scaled_h - fade_px, scaled_h):
                        factor = max(0.0, (scaled_h - 1 - fy) / float(fade_px))
                        f_draw.line([(0, fy), (scaled_w, fy)], fill=int(255 * factor))
                    a_ch = ImageChops.multiply(a_ch, fade_mask)

            hero_final = Image.merge("RGBA", (hr, hg, hb, a_ch))
            if scaled_w <= 735:
                paste_x = max(950, min(SAFE_ZONE_X_MAX - scaled_w, 1350 - scaled_w // 2))
            else:
                paste_x = max(965, min(TARGET_WIDTH - scaled_w - 20, 1380 - scaled_w // 2))
            hero_layer = Image.new("RGBA", (TARGET_WIDTH, TARGET_HEIGHT), (0, 0, 0, 0))
            hero_layer.paste(hero_final, (paste_x, paste_y))
            base.alpha_composite(hero_layer)
        else:
            crop = hero_crop_params if hero_crop_params is not None else (0.02, 0.76, 0.355)
            char_target_w = 960
            char_resized = self._fit_subject_panel(src, crop, 0.422, (char_target_w, TARGET_HEIGHT))
            char_resized = ImageEnhance.Brightness(char_resized).enhance(1.06)
            char_resized = ImageEnhance.Contrast(char_resized).enhance(1.06)
            char_resized = char_resized.filter(ImageFilter.UnsharpMask(radius=1.6, percent=155, threshold=2))
            char_rgba = char_resized.convert("RGBA")

            # Soft horizontal alpha feather on left edge of character panel (keep right border full-bleed)
            mask = Image.new("L", (char_target_w, TARGET_HEIGHT), 255)
            m_draw = ImageDraw.Draw(mask)
            feather_left = 115
            for fx in range(feather_left):
                a = int(255 * (fx / float(feather_left)) ** 1.4)
                m_draw.line([(fx, 0), (fx, TARGET_HEIGHT)], fill=a)

            glow = Image.new("RGBA", (TARGET_WIDTH, TARGET_HEIGHT), (0, 0, 0, 0))
            glow_draw = ImageDraw.Draw(glow)
            glow_draw.ellipse([1020, 70, 1720, 990], fill=(0, 210, 255, 58))
            glow = glow.filter(ImageFilter.GaussianBlur(radius=58))
            base.alpha_composite(glow)

            char_layer = Image.new("RGBA", (TARGET_WIDTH, TARGET_HEIGHT), (0, 0, 0, 0))
            char_layer.paste(char_rgba, (960, 0), mask=mask)
            base.alpha_composite(char_layer)

        # 4. Render giant high-contrast typography strictly in left safe zone (x: 255..995)
        text_x = 255
        max_text_w = 995 - text_x  # 740px max width — zero overlap with right character portrait!

        if badge_text:
            self._draw_capsule_badge(
                base,
                text_x,
                120,
                badge_text,
                bg_color=(230, 35, 95, 240),
                border_color=(255, 215, 0, 255),
            )

        colors = [self.COLOR_GOLD, self.COLOR_WHITE, self.COLOR_CYAN]
        start_sizes = [104, 96, 92]
        active_lines = [ln for ln in hook_lines[:3] if ln]
        cur_y = 245
        draw = ImageDraw.Draw(base)
        for idx, line in enumerate(active_lines):
            color = colors[idx % len(colors)]
            target_sz = start_sizes[idx % len(start_sizes)]
            font = self._fit_font_to_width(draw, line, max_width=max_text_w, start_size=target_sz, min_size=52)
            bbox = self._draw_stroked_text(
                base,
                (text_x, cur_y),
                line,
                font=font,
                fill=color,
                stroke_width=8,
                shadow_offset=(6, 8),
            )
            line_h = bbox[3] - bbox[1]
            cur_y += max(line_h + 34, 145)

        if bottom_tags:
            self._draw_bottom_tags(base, text_x, 865, bottom_tags)

        # Crisp micro-contrast sharpening so 16:9 and 4:3 safe-zone typography & portrait pop
        rgb_sharp = base.convert("RGB").filter(ImageFilter.UnsharpMask(radius=1.5, percent=150, threshold=1))
        return rgb_sharp.convert("RGBA")

    def _compose_vivid_scene_16x9(
        self,
        src: Image.Image,
        hook_lines: List[str],
        badge_text: str,
        bottom_tags: List[str],
        hero_crop_params: Optional[Tuple[float, float, float]] = None,
        transparent_hero_path: Optional[Union[str, Path]] = None,
        hero_alpha_crop_top_ratio: float = 0.68,
    ) -> Image.Image:
        """Bright vivid-scene viral cover layout tuned to stand out in Bilibili's light feed."""
        hero_file = Path(transparent_hero_path) if transparent_hero_path else None
        use_transparent_hero = bool(hero_file is not None and hero_file.exists())

        bg = ImageOps.fit(src.convert("RGB"), (TARGET_WIDTH, TARGET_HEIGHT), Image.Resampling.LANCZOS)
        bg = bg.filter(ImageFilter.GaussianBlur(radius=10 if use_transparent_hero else 4))

        # Lift dark stages so feed thumbnails stay vivid and free of pitch-black dead space
        mean_luma = ImageStat.Stat(bg.convert("L")).mean[0]
        gain = min(1.90, max(1.05, 132.0 / max(mean_luma, 38.0)))
        bg = ImageEnhance.Brightness(bg).enhance(gain)
        bg = ImageEnhance.Color(bg).enhance(1.32)
        bg_floor = Image.new("RGB", (TARGET_WIDTH, TARGET_HEIGHT), (28, 22, 50))
        bg = ImageChops.screen(bg, bg_floor)
        base = bg.convert("RGBA")

        # Vibrant stage color blooms + gentle translucent left readability scrim (no grid lines)
        glow = Image.new("RGBA", (TARGET_WIDTH, TARGET_HEIGHT), (0, 0, 0, 0))
        glow_draw = ImageDraw.Draw(glow)
        glow_draw.ellipse([140, -60, 980, 740], fill=(255, 120, 210, 62))
        glow_draw.ellipse([260, 460, 980, 1080], fill=(255, 195, 70, 44))
        glow_draw.ellipse([990, 50, 1780, 1020], fill=(0, 235, 255, 108))
        glow = glow.filter(ImageFilter.GaussianBlur(radius=68))
        base.alpha_composite(glow)

        scrim = Image.new("RGBA", (TARGET_WIDTH, TARGET_HEIGHT), (0, 0, 0, 0))
        s_draw = ImageDraw.Draw(scrim)
        for x in range(1080):
            alpha = int(round(86.0 * (1.0 - x / 1080.0)))
            s_draw.line([(x, 0), (x, TARGET_HEIGHT)], fill=(12, 18, 42, alpha))
        base.alpha_composite(scrim)

        # Place bright high-contrast right character portrait
        if use_transparent_hero and hero_file is not None:
            with Image.open(hero_file) as raw_hero:
                hero_rgba = raw_hero.convert("RGBA")
                bbox = hero_rgba.getbbox()
                if bbox is not None:
                    ax0, ay0, ax1, ay1 = bbox
                    cut_bottom = ay0 + max(64, int(round((ay1 - ay0) * hero_alpha_crop_top_ratio)))
                    hero_rgba = hero_rgba.crop((ax0, ay0, ax1, min(ay1, cut_bottom)))

                hw, hh = hero_rgba.size
                scale = min(1048.0 / float(max(1, hh)), 840.0 / float(max(1, hw)))
                scaled_w = max(1, int(round(hw * scale)))
                scaled_h = max(1, int(round(hh * scale)))
                hero_scaled = hero_rgba.resize((scaled_w, scaled_h), Image.Resampling.LANCZOS)

            r_ch, g_ch, b_ch, a_ch = hero_scaled.split()
            hero_rgb = Image.merge("RGB", (r_ch, g_ch, b_ch))
            hero_rgb = ImageEnhance.Brightness(hero_rgb).enhance(1.08)
            hero_rgb = ImageEnhance.Contrast(hero_rgb).enhance(1.06)
            hero_rgb = hero_rgb.filter(ImageFilter.UnsharpMask(radius=1.4, percent=145, threshold=2))
            hr, hg, hb = hero_rgb.split()

            paste_y = max(18, TARGET_HEIGHT - scaled_h)
            if hero_alpha_crop_top_ratio < 0.96 and paste_y + scaled_h < TARGET_HEIGHT:
                fade_px = min(36, scaled_h // 4)
                if fade_px > 0:
                    fade_mask = Image.new("L", (scaled_w, scaled_h), 255)
                    f_draw = ImageDraw.Draw(fade_mask)
                    for fy in range(scaled_h - fade_px, scaled_h):
                        factor = max(0.0, (scaled_h - 1 - fy) / float(fade_px))
                        f_draw.line([(0, fy), (scaled_w, fy)], fill=int(255 * factor))
                    a_ch = ImageChops.multiply(a_ch, fade_mask)

            if scaled_w <= 735:
                paste_x = max(950, min(SAFE_ZONE_X_MAX - scaled_w, 1350 - scaled_w // 2))
            else:
                paste_x = max(965, min(TARGET_WIDTH - scaled_w - 20, 1380 - scaled_w // 2))

            # Crisp rim silhouette glow behind cutout blurred on full canvas to avoid box-edge cutoffs
            rim_alpha = Image.new("L", (TARGET_WIDTH, TARGET_HEIGHT), 0)
            rim_alpha.paste(a_ch, (paste_x, paste_y))
            rim_alpha = rim_alpha.filter(ImageFilter.GaussianBlur(radius=16))
            rim_layer = Image.new("RGBA", (TARGET_WIDTH, TARGET_HEIGHT), (190, 248, 255, 220))
            rim_layer.putalpha(rim_alpha)
            base.alpha_composite(rim_layer)

            hero_final = Image.merge("RGBA", (hr, hg, hb, a_ch))
            hero_layer = Image.new("RGBA", (TARGET_WIDTH, TARGET_HEIGHT), (0, 0, 0, 0))
            hero_layer.paste(hero_final, (paste_x, paste_y))
            base.alpha_composite(hero_layer)
        else:
            crop = hero_crop_params if hero_crop_params is not None else (0.04, 0.78, 0.50)
            char_target_w = 960
            char_resized = self._fit_subject_panel(src, crop, 0.50, (char_target_w, TARGET_HEIGHT))
            char_resized = ImageEnhance.Brightness(char_resized).enhance(1.10)
            char_resized = ImageEnhance.Contrast(char_resized).enhance(1.06)
            char_rgba = char_resized.convert("RGBA")

            mask = Image.new("L", (char_target_w, TARGET_HEIGHT), 255)
            m_draw = ImageDraw.Draw(mask)
            for fx in range(110):
                m_draw.line([(fx, 0), (fx, TARGET_HEIGHT)], fill=int(255 * (fx / 110.0) ** 1.3))
            char_layer = Image.new("RGBA", (TARGET_WIDTH, TARGET_HEIGHT), (0, 0, 0, 0))
            char_layer.paste(char_rgba, (960, 0), mask=mask)
            base.alpha_composite(char_layer)

        # Crisp thick-stroked typography strictly in left 4:3 safe zone (x: 255..955)
        text_x = 255
        max_text_w = 955 - text_x

        if badge_text:
            self._draw_capsule_badge(
                base,
                text_x,
                120,
                badge_text,
                bg_color=(242, 42, 108, 250),
                border_color=(255, 224, 60, 255),
            )

        colors = [self.COLOR_GOLD, self.COLOR_WHITE, self.COLOR_CYAN]
        start_sizes = [104, 96, 92]
        active_lines = [ln for ln in hook_lines[:3] if ln]
        cur_y = 245
        draw = ImageDraw.Draw(base)
        for idx, line in enumerate(active_lines):
            color = colors[idx % len(colors)]
            target_sz = start_sizes[idx % len(start_sizes)]
            font = self._fit_font_to_width(draw, line, max_width=max_text_w, start_size=target_sz, min_size=52)
            bbox = self._draw_stroked_text(
                base,
                (text_x, cur_y),
                line,
                font=font,
                fill=color,
                stroke_width=10,
                shadow_offset=(5, 7),
            )
            line_h = bbox[3] - bbox[1]
            cur_y += max(line_h + 34, 145)

        if bottom_tags:
            self._draw_bottom_tags(base, text_x, 865, bottom_tags)

        rgb_sharp = base.convert("RGB").filter(ImageFilter.UnsharpMask(radius=1.5, percent=150, threshold=1))
        return rgb_sharp.convert("RGBA")

    def _compose_daylight_anchor_16x9(
        self,
        src: Image.Image,
        hook_lines: List[str],
        badge_text: str,
        bottom_tags: List[str],
        options: DaylightAnchorOptions,
    ) -> Tuple[Image.Image, float, List[str]]:
        """Preserves a sunlit 16:9 anchor with optional feathered mirror shift, safe-zone typography, and busyness check."""
        warnings: List[str] = []

        # 1. Exact aspect-preserving center-fit to 1920x1080 (zero subject stretching)
        anchor_rgb = ImageOps.fit(src.convert("RGB"), (TARGET_WIDTH, TARGET_HEIGHT), Image.Resampling.LANCZOS)
        if options.clean_badge:
            anchor_rgb = _inpaint_zhipu_corner_badge(anchor_rgb)
        if options.shift_x_px != 0:
            anchor_rgb = _shift_anchor_with_feathered_mirror(anchor_rgb, options.shift_x_px)

        # 2. Measure pre-text left-zone edge busyness to warn early if a face/subject intrudes under typography
        zone_x0 = options.text_x
        zone_x1 = min(TARGET_WIDTH, options.text_x + options.max_text_w)
        zone_y0 = max(0, options.badge_y - 6)
        zone_y1 = min(TARGET_HEIGHT, max(780, options.tags_y - 40))
        text_zone_busyness = _measure_text_zone_busyness(anchor_rgb, (zone_x0, zone_y0, zone_x1, zone_y1))
        if text_zone_busyness >= options.busyness_warn_threshold:
            warnings.append(
                f"text_zone_busyness={text_zone_busyness:.2f} >= {options.busyness_warn_threshold:.1f}: "
                f"left text zone (x={zone_x0}..{zone_x1}) has high edge detail; "
                "consider increasing shift_x_px or reducing max_text_w"
            )

        crop_x1 = options.crop_4x3_x0 + CROP_4X3_WIDTH
        if options.text_x < options.crop_4x3_x0 or (options.text_x + options.max_text_w) > crop_x1:
            warnings.append(
                f"text column x={options.text_x}..{options.text_x + options.max_text_w} extends outside "
                f"4:3 crop x={options.crop_4x3_x0}..{crop_x1}"
            )

        base = anchor_rgb.convert("RGBA")

        # 3. Optional left-edge readability scrim (default 0 -> untouched sunlit frame)
        if options.scrim_alpha > 0:
            scrim_w = options.scrim_width or min(TARGET_WIDTH, max(690, options.text_x + options.max_text_w + 54))
            xs = np.arange(scrim_w, dtype=np.float32)
            alphas = np.clip(np.rint(options.scrim_alpha * (1.0 - xs / float(scrim_w))), 0, 255).astype(np.uint8)
            scrim_arr = np.zeros((TARGET_HEIGHT, TARGET_WIDTH, 4), dtype=np.uint8)
            scrim_arr[:, :scrim_w, 0] = options.palette.scrim_color[0]
            scrim_arr[:, :scrim_w, 1] = options.palette.scrim_color[1]
            scrim_arr[:, :scrim_w, 2] = options.palette.scrim_color[2]
            scrim_arr[:, :scrim_w, 3] = alphas[None, :]
            base.alpha_composite(Image.fromarray(scrim_arr, mode="RGBA"))

        # 4. Left safe-zone typography (auto-fitted to max_text_w so headline never spills onto characters)
        if badge_text:
            self._draw_capsule_badge(
                base,
                options.text_x,
                options.badge_y,
                badge_text,
                bg_color=options.palette.badge_bg,
                border_color=options.palette.badge_border,
                text_color=options.palette.badge_text,
                max_width=options.max_text_w + 24,
            )

        active_lines = [ln for ln in hook_lines[:3] if ln]
        cur_y = options.headline_y
        draw = ImageDraw.Draw(base)
        for idx, line in enumerate(active_lines):
            color = options.palette.lines[idx % len(options.palette.lines)]
            target_sz = options.headline_sizes[idx % len(options.headline_sizes)]
            font = self._fit_font_to_width(
                draw,
                line,
                max_width=options.max_text_w,
                start_size=target_sz,
                min_size=24,
                stroke_width=10,
                step=2,
            )
            bbox = self._draw_stroked_text(
                base,
                (options.text_x, cur_y),
                line,
                font=font,
                fill=color,
                stroke_width=10,
                shadow_offset=(5, 7),
            )
            line_h = bbox[3] - bbox[1]
            cur_y += max(line_h + 40, 150)

        if bottom_tags:
            self._draw_bottom_tags(
                base,
                options.text_x,
                options.tags_y,
                bottom_tags,
                pill_accents=options.palette.pills,
                pill_bg=options.palette.pill_bg,
                max_width=options.max_text_w,
            )

        rgb_sharp = base.convert("RGB").filter(ImageFilter.UnsharpMask(radius=1.4, percent=140, threshold=1))
        return rgb_sharp.convert("RGBA"), text_zone_busyness, warnings

    def design_cover(
        self,
        base_image_path: Union[str, Path],
        output_path: Union[str, Path],
        hook_line1: str = "高能内容亮点",
        hook_line2: str = "核心拆解实录",
        hook_line3: str = "60帧高清呈现！",
        badge_text: str = "ContentFlow 制作",
        bottom_tags: Optional[List[str]] = None,
        repair_whiteboard_artifact: bool = True,
        save_4x3_crop: bool = True,
        output_4x3_path: Optional[Union[str, Path]] = None,
        hero_crop_params: Optional[Tuple[float, float, float]] = None,
        transparent_hero_path: Optional[Union[str, Path]] = None,
        hero_alpha_crop_top_ratio: float = 0.68,
        cover_style: str = "tech_split",
        crop_4x3_x0: Optional[int] = None,
        cover_spec: Optional[Dict[str, Any]] = None,
    ) -> CoverDesignResult:
        """Renders a 1920x1080 (16:9) cover and optional 1440x1080 (4:3) safe crop."""
        src_path = Path(base_image_path)
        if not src_path.exists():
            raise FileNotFoundError(f"Base image not found: {src_path}")

        out_path = Path(output_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)

        hook_lines = [ln.strip() for ln in (hook_line1, hook_line2, hook_line3) if ln and ln.strip()]
        if cover_style == "daylight_anchor":
            tags = list(bottom_tags) if bottom_tags is not None else []
        else:
            tags = bottom_tags if bottom_tags is not None else ["2K重绘", "60FPS满帧"]

        eff_crop_x0 = (
            SAFE_ZONE_X_MIN if crop_4x3_x0 is None else max(0, min(TARGET_WIDTH - CROP_4X3_WIDTH, int(crop_4x3_x0)))
        )
        text_zone_busyness: Optional[float] = None
        warnings: List[str] = []

        with Image.open(src_path) as src:
            orig_w, orig_h = src.size
            if cover_style == "daylight_anchor":
                layout_mode = "daylight_anchor_16x9"
                daylight_opts = DaylightAnchorOptions.from_spec(cover_spec, crop_4x3_x0_override=crop_4x3_x0)
                eff_crop_x0 = daylight_opts.crop_4x3_x0
                composed, text_zone_busyness, warnings = self._compose_daylight_anchor_16x9(
                    src=src,
                    hook_lines=hook_lines,
                    badge_text=badge_text,
                    bottom_tags=tags,
                    options=daylight_opts,
                )
            elif cover_style == "vivid_scene" and orig_w >= orig_h:
                layout_mode = "vivid_scene_16x9"
                composed = self._compose_vivid_scene_16x9(
                    src=src,
                    hook_lines=hook_lines,
                    badge_text=badge_text,
                    bottom_tags=tags,
                    hero_crop_params=hero_crop_params,
                    transparent_hero_path=transparent_hero_path,
                    hero_alpha_crop_top_ratio=hero_alpha_crop_top_ratio,
                )
            elif orig_h > orig_w:
                layout_mode = "portrait_to_16x9"
                composed = self._compose_portrait_to_16x9(
                    src=src,
                    hook_lines=hook_lines,
                    badge_text=badge_text,
                    bottom_tags=tags,
                )
            else:
                layout_mode = "landscape_16x9"
                composed = self._compose_landscape_16x9(
                    src=src,
                    hook_lines=hook_lines,
                    badge_text=badge_text,
                    bottom_tags=tags,
                    repair_whiteboard_artifact=repair_whiteboard_artifact,
                    hero_crop_params=hero_crop_params,
                    transparent_hero_path=transparent_hero_path,
                    hero_alpha_crop_top_ratio=hero_alpha_crop_top_ratio,
                )

        rgb_cover = composed.convert("RGB")
        rgb_cover.save(out_path, format="JPEG", quality=95, subsampling=0)
        dark_ratio_16x9_pct, mean_luma_16x9 = _compute_luma_metrics(rgb_cover)

        crop_4x3_file: Optional[Path] = None
        dark_ratio_4x3_pct: Optional[float] = None
        crop_x1 = eff_crop_x0 + CROP_4X3_WIDTH
        if save_4x3_crop:
            if output_4x3_path:
                crop_4x3_file = Path(output_4x3_path)
            else:
                crop_4x3_file = out_path.with_name(f"{out_path.stem}_4x3{out_path.suffix}")
            crop_4x3_file.parent.mkdir(parents=True, exist_ok=True)
            crop_4x3 = rgb_cover.crop((eff_crop_x0, 0, crop_x1, TARGET_HEIGHT))
            crop_4x3.save(crop_4x3_file, format="JPEG", quality=95, subsampling=0)
            dark_ratio_4x3_pct, _ = _compute_luma_metrics(crop_4x3)

        if cover_style == "daylight_anchor":
            if dark_ratio_16x9_pct >= DAYLIGHT_DARK_RATIO_LIMIT_PCT:
                warnings.append(
                    f"dark_ratio_16x9_pct={dark_ratio_16x9_pct:.2f}% exceeds {DAYLIGHT_DARK_RATIO_LIMIT_PCT:.0f}% daylight budget"
                )
            if dark_ratio_4x3_pct is not None and dark_ratio_4x3_pct >= DAYLIGHT_DARK_RATIO_LIMIT_PCT:
                warnings.append(
                    f"dark_ratio_4x3_pct={dark_ratio_4x3_pct:.2f}% exceeds {DAYLIGHT_DARK_RATIO_LIMIT_PCT:.0f}% daylight budget"
                )

        return CoverDesignResult(
            output_path=out_path,
            output_4x3_path=crop_4x3_file,
            width=TARGET_WIDTH,
            height=TARGET_HEIGHT,
            source_size=(orig_w, orig_h),
            layout_mode=layout_mode,
            safe_zone_x=(eff_crop_x0, crop_x1),
            hook_lines=hook_lines,
            badge_text=badge_text,
            bottom_tags=tags,
            font_path=self.font_path,
            dark_ratio_16x9_pct=dark_ratio_16x9_pct,
            dark_ratio_4x3_pct=dark_ratio_4x3_pct,
            mean_luma_16x9=mean_luma_16x9,
            text_zone_busyness=text_zone_busyness,
            warnings=warnings,
        )

    def generate_cover(
        self,
        base_image_path: Optional[Union[str, Path]] = None,
        output_path: Optional[Union[str, Path]] = None,
        *,
        anchor_path: Optional[Union[str, Path]] = None,
        style: Optional[str] = None,
        cover_style: Optional[str] = None,
        headline: Optional[Union[str, List[str]]] = None,
        hook_line1: Optional[str] = None,
        hook_line2: Optional[str] = None,
        hook_line3: Optional[str] = None,
        badge: Optional[str] = None,
        badge_text: Optional[str] = None,
        tags: Optional[List[str]] = None,
        bottom_tags: Optional[List[str]] = None,
        output_4x3_path: Optional[Union[str, Path]] = None,
        save_4x3_crop: bool = True,
        shift_x_px: Optional[int] = None,
        text_x: Optional[int] = None,
        max_text_w: Optional[int] = None,
        crop_4x3_x0: Optional[int] = None,
        scrim_alpha: Optional[Union[int, float]] = None,
        palette: Optional[Dict[str, Any]] = None,
        clean_badge: Optional[bool] = None,
        busyness_warn_threshold: Optional[float] = None,
        cover_spec: Optional[Dict[str, Any]] = None,
        repair_whiteboard_artifact: bool = True,
        hero_crop_params: Optional[Tuple[float, float, float]] = None,
        transparent_hero_path: Optional[Union[str, Path]] = None,
        hero_alpha_crop_top_ratio: float = 0.68,
    ) -> CoverDesignResult:
        """Declarative cover generation facade supporting `style='daylight_anchor'` and legacy presets."""
        merged_spec: Dict[str, Any] = dict(cover_spec) if isinstance(cover_spec, dict) else {}
        if shift_x_px is not None:
            merged_spec["shift_x_px"] = shift_x_px
        if text_x is not None:
            merged_spec["text_x"] = text_x
        if max_text_w is not None:
            merged_spec["max_text_w"] = max_text_w
        if crop_4x3_x0 is not None:
            merged_spec["crop_4x3_x0"] = crop_4x3_x0
        if scrim_alpha is not None:
            merged_spec["scrim_alpha"] = scrim_alpha
        if palette is not None:
            prev_palette = merged_spec.get("palette")
            merged_spec["palette"] = {**(prev_palette if isinstance(prev_palette, dict) else {}), **palette}
        if clean_badge is not None:
            merged_spec["clean_badge"] = clean_badge
        if busyness_warn_threshold is not None:
            merged_spec["busyness_warn_threshold"] = busyness_warn_threshold

        src_candidate = (
            base_image_path or anchor_path or merged_spec.get("anchor_path") or merged_spec.get("base_image")
        )
        if src_candidate is None:
            raise ValueError("base_image_path (or anchor_path) is required")
        if output_path is None:
            raise ValueError("output_path is required")

        eff_style = (
            style
            or cover_style
            or (str(merged_spec.get("style")).strip() if merged_spec.get("style") else None)
            or (str(merged_spec.get("cover_style")).strip() if merged_spec.get("cover_style") else None)
            or "tech_split"
        )

        spec_headline = _parse_headline_lines(headline if headline is not None else merged_spec.get("headline"))
        has_explicit_lines = any(x is not None for x in (headline, hook_line1, hook_line2, hook_line3)) or bool(
            spec_headline
            or merged_spec.get("hook_line1")
            or merged_spec.get("hook_line2")
            or merged_spec.get("hook_line3")
        )
        if has_explicit_lines:
            h1 = (
                hook_line1
                if hook_line1 is not None
                else (spec_headline[0] if len(spec_headline) > 0 else str(merged_spec.get("hook_line1") or ""))
            )
            h2 = (
                hook_line2
                if hook_line2 is not None
                else (spec_headline[1] if len(spec_headline) > 1 else str(merged_spec.get("hook_line2") or ""))
            )
            h3 = (
                hook_line3
                if hook_line3 is not None
                else (spec_headline[2] if len(spec_headline) > 2 else str(merged_spec.get("hook_line3") or ""))
            )
        elif eff_style == "daylight_anchor":
            h1, h2, h3 = "", "", ""
        else:
            h1, h2, h3 = "高能内容亮点", "核心拆解实录", "60帧高清呈现！"

        if badge is not None:
            eff_badge = badge
        elif badge_text is not None:
            eff_badge = badge_text
        elif merged_spec.get("badge") is not None:
            eff_badge = str(merged_spec["badge"]).strip()
        elif merged_spec.get("badge_text") is not None:
            eff_badge = str(merged_spec["badge_text"]).strip()
        else:
            eff_badge = "" if eff_style == "daylight_anchor" else "ContentFlow 制作"

        raw_tags = (
            tags
            if tags is not None
            else (bottom_tags if bottom_tags is not None else merged_spec.get("tags", merged_spec.get("bottom_tags")))
        )
        eff_tags: Optional[List[str]] = None
        if raw_tags is not None:
            if isinstance(raw_tags, str):
                eff_tags = [t.strip() for t in raw_tags.split(",") if t.strip()]
            else:
                eff_tags = [str(t).strip() for t in raw_tags if str(t).strip()]

        return self.design_cover(
            base_image_path=src_candidate,
            output_path=output_path,
            hook_line1=h1,
            hook_line2=h2,
            hook_line3=h3,
            badge_text=eff_badge,
            bottom_tags=eff_tags,
            repair_whiteboard_artifact=repair_whiteboard_artifact,
            save_4x3_crop=save_4x3_crop,
            output_4x3_path=output_4x3_path,
            hero_crop_params=hero_crop_params,
            transparent_hero_path=transparent_hero_path,
            hero_alpha_crop_top_ratio=hero_alpha_crop_top_ratio,
            cover_style=eff_style,
            crop_4x3_x0=crop_4x3_x0,
            cover_spec=merged_spec,
        )

    @staticmethod
    def _resolve_asset_candidate(project_dir: Path, raw_path: Union[str, Path]) -> Optional[Path]:
        cand = Path(raw_path)
        if cand.is_absolute():
            return cand if cand.is_file() else None
        for root in (project_dir, CONTENTFLOW_ROOT):
            resolved = root / cand
            if resolved.is_file():
                return resolved
        return None

    @staticmethod
    def _resolve_project_output_path(project_dir: Path, raw_path: Union[str, Path]) -> Path:
        cand = Path(raw_path)
        return cand if cand.is_absolute() else (project_dir / cand)

    @staticmethod
    def _merge_cover_spec(
        pid: str,
        brief_data: Dict[str, Any],
        explicit_spec: Optional[Dict[str, Any]],
        pack: StudioPack,
    ) -> Dict[str, Any]:
        merged: Dict[str, Any] = {}

        def _apply_layer(layer: Dict[str, Any]) -> None:
            prev_palette = merged.get("palette")
            merged.update(layer)
            if isinstance(prev_palette, dict) and isinstance(layer.get("palette"), dict):
                merged["palette"] = {**prev_palette, **layer["palette"]}
            raw_style = layer.get("style") or layer.get("cover_style")
            if raw_style is not None and str(raw_style).strip():
                norm_style = str(raw_style).strip()
                merged["style"] = norm_style
                merged["cover_style"] = norm_style

        for preset in pack.cover_presets:
            keywords = [str(k).strip().lower() for k in (preset.get("match_keywords") or []) if str(k).strip()]
            if keywords and any(k in pid for k in keywords):
                _apply_layer(preset)
                break
        brief_spec = brief_data.get("cover_spec")
        if isinstance(brief_spec, dict):
            _apply_layer(brief_spec)
        if isinstance(explicit_spec, dict):
            _apply_layer(explicit_spec)
        return merged

    def design_project_cover(
        self,
        project_dir: Union[str, Path],
        hook_line1: Optional[str] = None,
        hook_line2: Optional[str] = None,
        hook_line3: Optional[str] = None,
        badge_text: Optional[str] = None,
        bottom_tags: Optional[List[str]] = None,
        output_path: Optional[Union[str, Path]] = None,
        cover_style: Optional[str] = None,
        cover_spec: Optional[Dict[str, Any]] = None,
        studio_pack: Optional[Union[StudioPack, str, Path]] = None,
        output_4x3_path: Optional[Union[str, Path]] = None,
        base_image_override: Optional[Union[str, Path]] = None,
    ) -> CoverDesignResult:
        """Auto-detects project cover config (`brief.json` / `StudioPack`) and renders a 16:9 + 4:3 viral cover."""
        pdir = Path(project_dir)
        pid = pdir.name.lower()

        assets_dir = pdir / "assets"
        delivery_dir = pdir / "delivery"
        delivery_dir.mkdir(parents=True, exist_ok=True)

        brief_data: Dict[str, Any] = {}
        brief_file = pdir / "brief.json"
        if brief_file.is_file():
            try:
                loaded_brief = json.loads(brief_file.read_text(encoding="utf-8"))
                if isinstance(loaded_brief, dict):
                    brief_data = loaded_brief
            except Exception:
                brief_data = {}

        pack = load_studio_pack(studio_pack)
        spec = self._merge_cover_spec(pid, brief_data, cover_spec, pack)

        resolved_style = (
            cover_style
            or (str(spec.get("style")).strip() if spec.get("style") else None)
            or (str(spec.get("cover_style")).strip() if spec.get("cover_style") else None)
        )
        if resolved_style is None:
            brief_cat = str(brief_data.get("category") or "").strip()
            ent_categories = {"宅舞", "舞蹈", "鬼畜", "整活", "搞笑", "娱乐", "动画", "短剧"}
            if any(cat in brief_cat for cat in ent_categories):
                resolved_style = "vivid_scene"
            else:
                resolved_style = "tech_split"

        raw_keyframe_anchor = assets_dir / "keyframes" / "cover_anchor.png"
        base_candidates: List[Path] = []
        if base_image_override is not None:
            raw_override = Path(base_image_override)
            resolved_override = self._resolve_asset_candidate(pdir, raw_override)
            if resolved_override is None and raw_override.is_file():
                resolved_override = raw_override
            if resolved_override is None:
                raise FileNotFoundError(f"Base image not found: {base_image_override}")
            base_candidates.append(resolved_override)
        else:
            if resolved_style == "daylight_anchor":
                explicit_anchor = spec.get("anchor_path")
                if explicit_anchor:
                    resolved_anchor = self._resolve_asset_candidate(pdir, str(explicit_anchor))
                    if resolved_anchor is None:
                        raise FileNotFoundError(f"Cover anchor not found: {explicit_anchor}")
                    base_candidates.append(resolved_anchor)

            explicit_base_image = spec.get("base_image")
            if explicit_base_image:
                resolved_base = self._resolve_asset_candidate(pdir, str(explicit_base_image))
                if resolved_base is not None:
                    base_candidates.append(resolved_base)

            if resolved_style == "daylight_anchor":
                base_candidates.extend(
                    [
                        assets_dir / "clean_anchors" / "cover_anchor_clean.png",
                        raw_keyframe_anchor,
                    ]
                )

            for raw_cand in list(spec.get("base_image_candidates") or []):
                resolved = self._resolve_asset_candidate(pdir, str(raw_cand))
                if resolved is not None:
                    base_candidates.append(resolved)

            base_candidates.extend(
                [
                    assets_dir / "character_anchor.jpg",
                    assets_dir / "character_anchor.png",
                    assets_dir / "scene_cover.jpg",
                    assets_dir / "scene_cover.png",
                    pdir / "images" / "scene_1.jpg",
                ]
            )
            keyframes_dir = assets_dir / "keyframes"
            if keyframes_dir.is_dir():
                base_candidates.extend(
                    sorted(keyframes_dir.glob("*cover*.png")) + sorted(keyframes_dir.glob("*cover*.jpg"))
                )
            if assets_dir.exists():
                base_candidates.extend(
                    p
                    for p in sorted(assets_dir.glob("*.jpg")) + sorted(assets_dir.glob("*.png"))
                    if p.name != "cover.jpg"
                )

        base_img = next((cand for cand in base_candidates if cand.is_file()), None)
        if base_img is None:
            raise FileNotFoundError(f"No suitable base image found in {pdir}")

        if (
            resolved_style == "daylight_anchor"
            and spec.get("clean_badge") is None
            and base_img.resolve() == raw_keyframe_anchor.resolve()
        ):
            spec["clean_badge"] = True

        raw_deliverables = brief_data.get("deliverables")
        deliverables: Dict[str, Any] = raw_deliverables if isinstance(raw_deliverables, dict) else {}
        target_4x3: Optional[Path] = Path(output_4x3_path) if output_4x3_path else None
        if output_path:
            target_cover = Path(output_path)
        else:
            deliv_16x9 = deliverables.get("cover_16x9") or deliverables.get("cover")
            if deliv_16x9:
                target_cover = self._resolve_project_output_path(pdir, str(deliv_16x9))
            else:
                existing_covers = [p for p in sorted(delivery_dir.glob("*_cover.jpg")) if not p.stem.endswith("_4x3")]
                target_cover = existing_covers[0] if existing_covers else (delivery_dir / f"{pdir.name}_cover.jpg")
            if target_4x3 is None and deliverables.get("cover_4x3"):
                target_4x3 = self._resolve_project_output_path(pdir, str(deliverables["cover_4x3"]))

        repair_wb = bool(spec.get("repair_whiteboard_artifact", False))
        raw_crop = spec.get("hero_crop")
        hero_crop: Optional[Tuple[float, float, float]] = None
        if isinstance(raw_crop, (list, tuple)) and len(raw_crop) == 3:
            hero_crop = (float(raw_crop[0]), float(raw_crop[1]), float(raw_crop[2]))
        hero_top_ratio = _safe_float(spec.get("hero_top_ratio"), 0.68)

        transparent_hero: Optional[Path] = None
        if resolved_style != "daylight_anchor":
            for raw_hero in ([spec["transparent_hero"]] if spec.get("transparent_hero") else []) + list(
                spec.get("transparent_hero_candidates") or []
            ):
                resolved_hero = self._resolve_asset_candidate(pdir, str(raw_hero))
                if resolved_hero is not None:
                    transparent_hero = resolved_hero
                    break
            if transparent_hero is None and not spec.get("disable_auto_cutout"):
                cutout_dir = pdir / "output" / "cutouts"
                if cutout_dir.is_dir():
                    cutouts = sorted(cutout_dir.glob("*.png"))
                    if cutouts:
                        transparent_hero = cutouts[0]

        brief_name = str(brief_data.get("name") or brief_data.get("title") or "").strip()
        headline_lines = _parse_headline_lines(spec.get("headline"))
        if headline_lines and all(x is None for x in (hook_line1, hook_line2, hook_line3)):
            h1 = headline_lines[0] if len(headline_lines) > 0 else ""
            h2 = headline_lines[1] if len(headline_lines) > 1 else ""
            h3 = headline_lines[2] if len(headline_lines) > 2 else ""
        else:
            h1 = (
                hook_line1
                or str(spec.get("hook_line1") or "").strip()
                or (headline_lines[0] if len(headline_lines) > 0 else "")
                or (brief_name[:10] if brief_name else "硬核内容实录")
            )
            h2 = (
                hook_line2
                or str(spec.get("hook_line2") or "").strip()
                or (headline_lines[1] if len(headline_lines) > 1 else "")
                or pdir.name[:12]
            )
            if hook_line3 is not None:
                h3 = hook_line3
            else:
                h3 = (
                    str(spec.get("hook_line3") or "").strip()
                    or (headline_lines[2] if len(headline_lines) > 2 else "")
                    or "全流程高能解析"
                )

        if badge_text is not None:
            badge = badge_text
        elif spec.get("badge") is not None:
            badge = str(spec["badge"]).strip()
        elif spec.get("badge_text") is not None:
            badge = str(spec["badge_text"]).strip()
        else:
            badge = "" if resolved_style == "daylight_anchor" else str(brief_data.get("category") or "ContentFlow出品")

        raw_spec_tags = spec.get("tags") if spec.get("tags") is not None else spec.get("bottom_tags")
        if bottom_tags is not None:
            tags: List[str] = list(bottom_tags)
        elif raw_spec_tags is not None:
            if isinstance(raw_spec_tags, str):
                tags = [t.strip() for t in raw_spec_tags.split(",") if t.strip()]
            else:
                tags = [str(t).strip() for t in raw_spec_tags if str(t).strip()]
        else:
            tags = [] if resolved_style == "daylight_anchor" else ["2K超清渲染", "60FPS满帧"]

        return self.design_cover(
            base_image_path=base_img,
            output_path=target_cover,
            hook_line1=h1,
            hook_line2=h2,
            hook_line3=h3,
            badge_text=badge,
            bottom_tags=tags,
            repair_whiteboard_artifact=repair_wb,
            output_4x3_path=target_4x3,
            hero_crop_params=hero_crop,
            transparent_hero_path=transparent_hero,
            hero_alpha_crop_top_ratio=hero_top_ratio,
            cover_style=resolved_style,
            cover_spec=spec,
        )

    def render_daylight_anchor_covers(
        self,
        project_dir: Union[str, Path],
        *,
        cover_spec: Optional[Dict[str, Any]] = None,
        anchor_path: Optional[Union[str, Path]] = None,
        output_path: Optional[Union[str, Path]] = None,
        output_4x3_path: Optional[Union[str, Path]] = None,
    ) -> Dict[str, Any]:
        """Renders declarative 16:9 + 4:3 daylight_anchor covers for a project and returns structured metrics."""
        eff_spec: Dict[str, Any] = dict(cover_spec) if isinstance(cover_spec, dict) else {}
        eff_spec["style"] = "daylight_anchor"
        if anchor_path is not None:
            eff_spec["anchor_path"] = str(anchor_path)
        result = self.design_project_cover(
            project_dir=project_dir,
            output_path=output_path,
            output_4x3_path=output_4x3_path,
            cover_style="daylight_anchor",
            cover_spec=eff_spec,
        )
        return result.metrics_dict()


def generate_cover(
    base_image_path: Optional[Union[str, Path]] = None,
    output_path: Optional[Union[str, Path]] = None,
    *,
    font_path: Optional[Union[str, Path]] = None,
    **kwargs: Any,
) -> CoverDesignResult:
    """Module-level convenience wrapper around `CoverDesigner.generate_cover`."""
    return CoverDesigner(font_path=font_path).generate_cover(
        base_image_path=base_image_path,
        output_path=output_path,
        **kwargs,
    )


def render_daylight_anchor_covers(
    project_dir: Union[str, Path],
    *,
    cover_spec: Optional[Dict[str, Any]] = None,
    anchor_path: Optional[Union[str, Path]] = None,
    output_path: Optional[Union[str, Path]] = None,
    output_4x3_path: Optional[Union[str, Path]] = None,
    font_path: Optional[Union[str, Path]] = None,
) -> Dict[str, Any]:
    """Renders declarative 16:9 + 4:3 daylight_anchor covers for `project_dir` and returns structured metrics."""
    return CoverDesigner(font_path=font_path).render_daylight_anchor_covers(
        project_dir=project_dir,
        cover_spec=cover_spec,
        anchor_path=anchor_path,
        output_path=output_path,
        output_4x3_path=output_4x3_path,
    )
