"""Bilibili 16:9 High-CTR Viral Cover Typography Engine for ContentFlow.

Transforms 9:16 portrait or 16:9 landscape raw assets into 1920x1080 (16:9)
Bilibili viral covers with 4:3 center safe-zone (x: 240..1680) typography,
8px black stroke + drop shadow, top capsule badge, and bottom highlight tags.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps, ImageStat

from config.settings import CONTENTFLOW_ROOT, DEFAULT_FONTS
from core.studio_pack import StudioPack, load_studio_pack

SAFE_ZONE_X_MIN = 240
SAFE_ZONE_X_MAX = 1680
TARGET_WIDTH = 1920
TARGET_HEIGHT = 1080


@dataclass
class CoverDesignResult:
    output_path: Path
    output_4x3_path: Optional[Path]
    width: int
    height: int
    source_size: Tuple[int, int]
    layout_mode: str  # "portrait_to_16x9" or "landscape_16x9"
    safe_zone_x: Tuple[int, int]
    hook_lines: List[str]
    badge_text: str
    bottom_tags: List[str]
    font_path: str

    def __getitem__(self, key: str) -> Any:
        mapping = self.to_dict()
        if key == "cover_path":
            return str(self.output_path)
        if key == "cover_4x3_path":
            return str(self.output_4x3_path) if self.output_4x3_path else None
        return mapping[key]

    def get(self, key: str, default: Any = None) -> Any:
        try:
            return self[key]
        except KeyError:
            return default

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["output_path"] = str(self.output_path)
        d["cover_path"] = str(self.output_path)
        d["output_4x3_path"] = str(self.output_4x3_path) if self.output_4x3_path else None
        d["cover_4x3_path"] = str(self.output_4x3_path) if self.output_4x3_path else None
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
        self, draw: ImageDraw.ImageDraw, text: str, max_width: int, start_size: int, min_size: int = 44
    ) -> Union[ImageFont.FreeTypeFont, ImageFont.ImageFont]:
        size = start_size
        while size >= min_size:
            font = self._load_font(size)
            bbox = draw.textbbox((0, 0), text, font=font, stroke_width=8)
            w = bbox[2] - bbox[0]
            if w <= max_width:
                return font
            size -= 4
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
    ) -> Tuple[int, int]:
        """Draws a glowing top capsule badge at (x, y) and returns (width, height)."""
        draw = ImageDraw.Draw(canvas)
        font = self._load_font(36)
        bbox = draw.textbbox((0, 0), text, font=font)
        tw = int(bbox[2] - bbox[0])
        th = int(bbox[3] - bbox[1])
        pad_x, pad_y = 28, 14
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
            fill=(255, 255, 255, 255),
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
    ) -> None:
        """Draws sleek cyber highlight pill tags at the bottom of the safe zone."""
        draw = ImageDraw.Draw(canvas)
        font = self._load_font(34)
        cur_x = int(x)
        for idx, tag in enumerate(tags):
            bbox = draw.textbbox((0, 0), tag, font=font)
            tw = int(bbox[2] - bbox[0])
            th = int(bbox[3] - bbox[1])
            pad_x, pad_y = 24, 12
            w = int(tw + pad_x * 2)
            h = int(th + pad_y * 2)

            accent = (0, 240, 255, 255) if idx % 2 == 0 else (255, 215, 0, 255)
            draw.rounded_rectangle(
                [cur_x, y, cur_x + w, y + h],
                radius=14,
                fill=(10, 22, 42, 230),
                outline=accent,
                width=3,
            )
            tx = int(cur_x + (w - tw) // 2 - bbox[0])
            ty = int(y + (h - th) // 2 - bbox[1])
            draw.text(
                (tx, ty),
                tag,
                font=font,
                fill=accent,
                stroke_width=2,
                stroke_fill=(0, 0, 0, 220),
            )
            cur_x += w + 20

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
    ) -> CoverDesignResult:
        """Renders a 1920x1080 (16:9) cover and optional 1440x1080 (4:3) safe crop."""
        src_path = Path(base_image_path)
        if not src_path.exists():
            raise FileNotFoundError(f"Base image not found: {src_path}")

        out_path = Path(output_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)

        src = Image.open(src_path)
        orig_w, orig_h = src.size
        hook_lines = [ln.strip() for ln in (hook_line1, hook_line2, hook_line3) if ln and ln.strip()]
        tags = bottom_tags if bottom_tags is not None else ["2K重绘", "60FPS满帧"]

        if cover_style == "vivid_scene" and orig_w >= orig_h:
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

        crop_4x3_file: Optional[Path] = None
        if save_4x3_crop:
            if output_4x3_path:
                crop_4x3_file = Path(output_4x3_path)
            else:
                crop_4x3_file = out_path.with_name(f"{out_path.stem}_4x3{out_path.suffix}")
            crop_4x3_file.parent.mkdir(parents=True, exist_ok=True)
            crop_4x3 = rgb_cover.crop((SAFE_ZONE_X_MIN, 0, SAFE_ZONE_X_MAX, TARGET_HEIGHT))
            crop_4x3.save(crop_4x3_file, format="JPEG", quality=95, subsampling=0)

        return CoverDesignResult(
            output_path=out_path,
            output_4x3_path=crop_4x3_file,
            width=TARGET_WIDTH,
            height=TARGET_HEIGHT,
            source_size=(orig_w, orig_h),
            layout_mode=layout_mode,
            safe_zone_x=(SAFE_ZONE_X_MIN, SAFE_ZONE_X_MAX),
            hook_lines=hook_lines,
            badge_text=badge_text,
            bottom_tags=tags,
            font_path=self.font_path,
        )

    @staticmethod
    def _resolve_asset_candidate(project_dir: Path, raw_path: Union[str, Path]) -> Optional[Path]:
        cand = Path(raw_path)
        if cand.is_absolute():
            return cand if cand.exists() else None
        for root in (project_dir, CONTENTFLOW_ROOT):
            resolved = root / cand
            if resolved.exists():
                return resolved
        return None

    @staticmethod
    def _merge_cover_spec(
        pid: str,
        brief_data: Dict[str, Any],
        explicit_spec: Optional[Dict[str, Any]],
        pack: StudioPack,
    ) -> Dict[str, Any]:
        merged: Dict[str, Any] = {}
        for preset in pack.cover_presets:
            keywords = [str(k).strip().lower() for k in (preset.get("match_keywords") or []) if str(k).strip()]
            if keywords and any(k in pid for k in keywords):
                merged.update(preset)
                break
        brief_spec = brief_data.get("cover_spec")
        if isinstance(brief_spec, dict):
            merged.update(brief_spec)
        if isinstance(explicit_spec, dict):
            merged.update(explicit_spec)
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
    ) -> CoverDesignResult:
        """Auto-detects project cover config (`brief.json` / `StudioPack`) and renders a 16:9 + 4:3 viral cover."""
        pdir = Path(project_dir)
        pid = pdir.name.lower()

        assets_dir = pdir / "assets"
        delivery_dir = pdir / "delivery"
        delivery_dir.mkdir(parents=True, exist_ok=True)

        brief_data: Dict[str, Any] = {}
        brief_file = pdir / "brief.json"
        if brief_file.exists():
            try:
                loaded_brief = json.loads(brief_file.read_text(encoding="utf-8"))
                if isinstance(loaded_brief, dict):
                    brief_data = loaded_brief
            except Exception:
                brief_data = {}

        pack = load_studio_pack(studio_pack)
        spec = self._merge_cover_spec(pid, brief_data, cover_spec, pack)

        base_candidates: List[Path] = []
        for raw_cand in ([spec["base_image"]] if spec.get("base_image") else []) + list(
            spec.get("base_image_candidates") or []
        ):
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
                p for p in sorted(assets_dir.glob("*.jpg")) + sorted(assets_dir.glob("*.png")) if p.name != "cover.jpg"
            )

        base_img = next((cand for cand in base_candidates if cand.exists()), None)
        if base_img is None:
            existing_covers = sorted(delivery_dir.glob("*_cover.jpg"))
            if existing_covers:
                base_img = existing_covers[0]
            else:
                raise FileNotFoundError(f"No suitable base image found in {pdir}")

        if output_path:
            target_cover = Path(output_path)
        else:
            existing_covers = [p for p in sorted(delivery_dir.glob("*_cover.jpg")) if not p.stem.endswith("_4x3")]
            target_cover = existing_covers[0] if existing_covers else (delivery_dir / f"{pdir.name}_cover.jpg")

        repair_wb = bool(spec.get("repair_whiteboard_artifact", False))
        raw_crop = spec.get("hero_crop")
        hero_crop: Optional[Tuple[float, float, float]] = None
        if isinstance(raw_crop, (list, tuple)) and len(raw_crop) == 3:
            hero_crop = (float(raw_crop[0]), float(raw_crop[1]), float(raw_crop[2]))
        hero_top_ratio = float(spec.get("hero_top_ratio", 0.68))

        transparent_hero: Optional[Path] = None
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
        h1 = (
            hook_line1
            or str(spec.get("hook_line1") or "").strip()
            or (brief_name[:10] if brief_name else "硬核内容实录")
        )
        h2 = hook_line2 or str(spec.get("hook_line2") or "").strip() or pdir.name[:12]
        if hook_line3 is not None:
            h3 = hook_line3
        else:
            h3 = str(spec.get("hook_line3") or "").strip() or "全流程高能解析"
        badge = (
            badge_text
            or str(spec.get("badge_text") or "").strip()
            or str(brief_data.get("category") or "ContentFlow出品")
        )
        spec_tags = [str(t).strip() for t in (spec.get("bottom_tags") or []) if str(t).strip()]
        tags = bottom_tags or spec_tags or ["2K超清渲染", "60FPS满帧"]

        resolved_style = cover_style or (str(spec.get("cover_style")).strip() if spec.get("cover_style") else None)
        if resolved_style is None:
            brief_cat = str(brief_data.get("category") or "").strip()
            ent_categories = {"宅舞", "舞蹈", "鬼畜", "整活", "搞笑", "娱乐", "动画", "短剧"}
            if any(cat in brief_cat for cat in ent_categories):
                resolved_style = "vivid_scene"
            else:
                resolved_style = "tech_split"

        return self.design_cover(
            base_image_path=base_img,
            output_path=target_cover,
            hook_line1=h1,
            hook_line2=h2,
            hook_line3=h3,
            badge_text=badge,
            bottom_tags=tags,
            repair_whiteboard_artifact=repair_wb,
            hero_crop_params=hero_crop,
            transparent_hero_path=transparent_hero,
            hero_alpha_crop_top_ratio=hero_top_ratio,
            cover_style=resolved_style,
        )
