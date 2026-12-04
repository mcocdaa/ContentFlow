"""Reusable 9:16 (1080x1920) Vertical Video Export Engine for ContentFlow.

Eliminates per-episode vertical export boilerplate by:
  1. Deriving high-CTR 1080x1920 header/footer copy automatically from `brief.json`
     and `delivery/bilibili.md` (with explicit CLI/API overrides and zero hardcoded
     private episode or character names).
  2. Rendering a bright daylight 1080x1920 Pillow framing canvas (`dark_ratio < 20%`)
     with `Noto Sans CJK SC`, top capsule badge, 2-line hook headline, subline pill,
     clean 1080x608 video slot at `y=580`, bottom CTA card, and interactive vote bar
     with automatic font-fitting so text never overflows or clips.
  3. Building and optionally executing the exact 60FPS `bt709` `yuv420p` AAC 192k
     `+faststart` FFmpeg composition command (plus optional sample frame PNG
     extraction) with full `--dry-run` support.
"""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple, Union

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from config.settings import DEFAULT_FONTS

VERTICAL_WIDTH = 1080
VERTICAL_HEIGHT = 1920
VIDEO_SLOT_WIDTH = 1080
VIDEO_SLOT_HEIGHT = 608
VIDEO_SLOT_X = 0
VIDEO_SLOT_Y = 580

DEFAULT_FPS = 60
DEFAULT_AUDIO_BITRATE = "192k"
DEFAULT_CRF = 18
DEFAULT_PRESET = "fast"
DEFAULT_SAMPLE_SEC = 2.0
MAX_DARK_RATIO = 0.20

DEFAULT_BADGE = "60FPS 原创短片"
DEFAULT_CTA_TITLE = "评论区互动 · 下期由你决定"
DEFAULT_CTA_BODY = "觉得有意思记得点赞收藏，在评论区留下你的想法！"
DEFAULT_FOOTER_NOTE = "1080P 60FPS · 原创短片"

FORBIDDEN_FONT_NAMES = {
    "stheitimedium.ttc",
    "microsoftyaheinormal.ttc",
    "msyh.ttc",
    "msyhbd.ttc",
    "simhei.ttf",
}

FontLike = Union[ImageFont.FreeTypeFont, ImageFont.ImageFont]


@dataclass
class VerticalExportSpec:
    """Declarative specification for exporting a 16:9 project video into 9:16 (1080x1920)."""

    project_id: str
    project_dir: Path
    input_video: Optional[Path]
    output_mp4: Path
    badge: str
    headline: str
    subline: str
    cta_title: str
    cta_body: str
    vote_lines: List[str] = field(default_factory=list)
    footer_note: str = DEFAULT_FOOTER_NOTE
    width: int = VERTICAL_WIDTH
    height: int = VERTICAL_HEIGHT
    video_slot_width: int = VIDEO_SLOT_WIDTH
    video_slot_height: int = VIDEO_SLOT_HEIGHT
    video_slot_x: int = VIDEO_SLOT_X
    video_slot_y: int = VIDEO_SLOT_Y
    fps: int = DEFAULT_FPS
    audio_bitrate: str = DEFAULT_AUDIO_BITRATE
    crf: int = DEFAULT_CRF
    preset: str = DEFAULT_PRESET
    font_path: Optional[str] = None
    background_png: Optional[Path] = None
    sample_png: Optional[Path] = None
    sample_sec: float = DEFAULT_SAMPLE_SEC

    @property
    def headline_lines(self) -> Tuple[str, str]:
        return split_headline_two_lines(self.headline)

    def to_dict(self) -> Dict[str, Any]:
        raw = asdict(self)
        for key in ("project_dir", "input_video", "output_mp4", "background_png", "sample_png"):
            val = raw.get(key)
            raw[key] = str(val) if val is not None else None
        raw["headline_lines"] = list(self.headline_lines)
        return raw


@dataclass
class VerticalExportResult:
    """Structured output returned by `export_vertical_video`."""

    project_id: str
    dry_run: bool
    executed: bool
    spec: VerticalExportSpec
    background_png: Path
    output_mp4: Path
    sample_png: Optional[Path]
    ffmpeg_command: List[str]
    sample_command: Optional[List[str]]
    canvas_metrics: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "project_id": self.project_id,
            "dry_run": self.dry_run,
            "executed": self.executed,
            "background_png": str(self.background_png),
            "output_mp4": str(self.output_mp4),
            "sample_png": str(self.sample_png) if self.sample_png is not None else None,
            "ffmpeg_command": list(self.ffmpeg_command),
            "sample_command": list(self.sample_command) if self.sample_command is not None else None,
            "canvas_metrics": dict(self.canvas_metrics),
            "spec": self.spec.to_dict(),
        }

    def __getitem__(self, key: str) -> Any:
        return self.to_dict()[key]

    def get(self, key: str, default: Any = None) -> Any:
        return self.to_dict().get(key, default)


def _sanitize_copy(text: str) -> str:
    """Normalizes whitespace and strips `@username` mentions to uphold zero-PII etiquette."""
    if not text:
        return ""
    cleaned = re.sub(r"@[^\s，,。！？!?：:；;、]+", "", str(text))
    cleaned = re.sub(r"[ \t]+", " ", cleaned)
    return cleaned.strip()


def _normalize_single_line(text: str) -> str:
    cleaned = _sanitize_copy(text)
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned.strip()


def _strip_outer_brackets(title: str) -> str:
    """Removes leading/trailing bracketed campaign tags like `【...】` when cleaner copy remains."""
    cleaned = _normalize_single_line(title)
    without_tail = re.sub(r"(?:\s*【[^】]{1,24}】)+\s*$", "", cleaned).strip()
    without_head = re.sub(r"^(?:【[^】]{1,24}】\s*)+", "", without_tail).strip()
    if len(without_head) >= 8:
        return without_head
    if len(without_tail) >= 8:
        return without_tail
    return cleaned


_PAREN_OPEN_TO_CLOSE: Dict[str, str] = {"（": "）", "(": ")"}
_PAREN_CLOSE_TO_OPEN: Dict[str, str] = {"）": "（", ")": "("}

_TRAILING_VOTE_PROMPT_RE = re.compile(
    r"(?:[，,、；;：:\s]*)"
    r"(?:"
    r"(?:顺手|同时|顺便|并|再|评论区|弹幕|快来|欢迎|记得)?(?:再)?扣(?:字母|个字母|选项|下|选|个|[0-9A-Ca-c]|$)"
    r"|(?:顺手|同时|顺便)(?:扣|投(?:票|出)|选出)"
    r")"
    r"[^\n。！？!?]{0,36}[。！？!?]*$"
)


def _find_balanced_paren_spans(text: str) -> List[Tuple[int, int]]:
    """Returns `(open_idx, close_idx)` spans for all balanced `（...）` and `(...)` pairs."""
    stacks: Dict[str, List[int]] = {"（": [], "(": []}
    spans: List[Tuple[int, int]] = []
    for idx, ch in enumerate(text):
        if ch in _PAREN_OPEN_TO_CLOSE:
            stacks[ch].append(idx)
        elif ch in _PAREN_CLOSE_TO_OPEN:
            opener = _PAREN_CLOSE_TO_OPEN[ch]
            if stacks[opener]:
                spans.append((stacks[opener].pop(), idx))
    spans.sort()
    return spans


def _is_inside_balanced_parens(idx: int, spans: Sequence[Tuple[int, int]]) -> bool:
    """Returns True when `idx` lies within `[open_idx, close_idx)` of any balanced pair."""
    return any(open_idx <= idx < close_idx for open_idx, close_idx in spans)


def _cut_splits_balanced_parens(cut: int, spans: Sequence[Tuple[int, int]]) -> bool:
    """Returns True when slicing `text[:cut]` would split inside a balanced `（...）`/`(...)` pair."""
    return any(open_idx < cut <= close_idx for open_idx, close_idx in spans)


def _is_thousands_comma(text: str, idx: int) -> bool:
    """Returns True when `text[idx]` is a thousands-separator comma between digits (e.g. `1,280`, `¥1,435`)."""
    return text[idx] == "," and 0 < idx < len(text) - 1 and text[idx - 1].isdecimal() and text[idx + 1].isdecimal()


def _trim_at_clause(text: str, max_chars: int) -> str:
    """Trims a string gracefully near punctuation without splitting balanced `（...）`/`(...)` pairs."""
    cleaned = _normalize_single_line(text)
    if len(cleaned) <= max_chars:
        return cleaned

    spans = _find_balanced_paren_spans(cleaned)
    window = cleaned[:max_chars]
    min_cut = max(6, max_chars // 2)

    # 1. Prefer top-level sentence-ending punctuation outside balanced parens.
    for sep in ("！", "？", "。", "!", "?"):
        for idx in range(len(window) - 1, min_cut - 1, -1):
            if window[idx] != sep:
                continue
            if _is_inside_balanced_parens(idx, spans) or _cut_splits_balanced_parens(idx, spans):
                continue
            candidate = window[:idx].rstrip("，,、；;：: ")
            if sep in ("！", "？", "!", "?"):
                candidate += sep
            return candidate

    # 2. Next prefer top-level clause punctuation outside balanced parens (never splitting numeric thousands commas).
    for sep in ("；", ";", "，", ",", "、"):
        for idx in range(len(window) - 1, min_cut - 1, -1):
            if window[idx] != sep:
                continue
            if sep == "," and _is_thousands_comma(cleaned, idx):
                continue
            if _is_inside_balanced_parens(idx, spans) or _cut_splits_balanced_parens(idx, spans):
                continue
            candidate = window[:idx].rstrip("，,、；;：: ")
            if candidate:
                return candidate

    # 3. Next prefer ending right after a top-level closing parenthesis (`）` / `)`), preserving it cleanly.
    for idx in range(len(window) - 1, max(0, min_cut - 1) - 1, -1):
        if window[idx] not in ("）", ")"):
            continue
        cut = idx + 1
        if cut < min_cut:
            continue
        if _cut_splits_balanced_parens(cut, spans):
            continue
        candidate = window[:cut].rstrip("，,、；;：: ")
        if candidate:
            return candidate

    # 4. Next prefer top-level whitespace outside balanced parens.
    for idx in range(len(window) - 1, min_cut - 1, -1):
        if window[idx] != " ":
            continue
        if _is_inside_balanced_parens(idx, spans) or _cut_splits_balanced_parens(idx, spans):
            continue
        candidate = window[:idx].rstrip("，,、；;：: ")
        if candidate:
            return candidate

    # 5. If `max_chars` lands inside a balanced `（...）`/`(...)` pair, back out before its opening paren.
    if _cut_splits_balanced_parens(max_chars, spans):
        outer_open = min(open_idx for open_idx, close_idx in spans if open_idx < max_chars <= close_idx)
        before_paren = cleaned[:outer_open].rstrip("，,、；;：: ")
        if len(before_paren) >= 6:
            if before_paren[-1] in "。！？!?）)":
                return before_paren
            return before_paren + "…"

    return window.rstrip("，,、；;：: ") + "…"


def split_headline_two_lines(text: str) -> Tuple[str, str]:
    """Splits a headline into two balanced high-CTR lines for 9:16 portrait headers."""
    raw = _sanitize_copy(text).replace("\\n", "\n")
    if not raw:
        return ("原创高燃短片", "60FPS 满帧呈现")

    explicit_lines = [
        _normalize_single_line(part) for part in re.split(r"[\r\n|｜]+", raw) if _normalize_single_line(part)
    ]
    if len(explicit_lines) >= 2:
        return (explicit_lines[0], explicit_lines[1])

    single = explicit_lines[0]
    if len(single) <= 7:
        return (single, "")

    mid = len(single) / 2.0
    best_split: Optional[int] = None
    best_score = float("inf")

    # Prefer splitting right after strong punctuation, then softer separators.
    for priority_penalty, chars in ((0.0, "？！?!"), (2.5, "，,：:；;——"), (4.0, "、 ")):
        for idx, ch in enumerate(single[:-1]):
            if ch not in chars:
                continue
            if ch == "," and _is_thousands_comma(single, idx):
                continue
            cut = idx + 1
            left = single[:cut].strip()
            right = single[cut:].strip()
            if len(left) < 3 or len(right) < 3:
                continue
            score = abs(cut - mid) + priority_penalty
            if score < best_score:
                best_score = score
                best_split = cut

    if best_split is not None:
        return (single[:best_split].strip(), single[best_split:].strip())

    # Fallback: split near midpoint without slicing through an ASCII alnum run (e.g. 100%, 120W).
    cut = int(round(mid))
    while 3 < cut < len(single) - 3 and single[cut - 1].isascii() and single[cut].isascii():
        if single[cut - 1].isalnum() and single[cut].isalnum():
            cut += 1
        else:
            break
    return (single[:cut].strip(), single[cut:].strip())


def extract_vote_options(text: str) -> List[str]:
    """Extracts interactive A/B/C vote options from pinned comments or descriptions."""
    if not text:
        return []
    cleaned = _sanitize_copy(text)

    # Pattern matches inline or multi-line A ... B ... [C ...] options while ignoring words like AI/BGM
    # and preserving thousands-separator commas inside numbers (`(?<=\d),(?=\d)` e.g. `1,280 年` or `¥1,435`).
    opt_char = r"(?:[^\n。！？!?；;、,，]|(?<=\d),(?=\d))"
    opt_delim = r"(?:[、，；;\s/|]|(?!(?<=\d),(?=\d)),)+"
    opt_pattern = re.compile(
        rf"(?<![A-Za-z0-9])A(?:[\s.．:：)）]+|(?=[\u4e00-\u9fff]))({opt_char}{{2,42}}?)"
        rf"{opt_delim}"
        rf"(?<![A-Za-z0-9])B(?:[\s.．:：)）]+|(?=[\u4e00-\u9fff]))({opt_char}{{2,42}}?)"
        rf"(?:{opt_delim}(?<![A-Za-z0-9])C(?:[\s.．:：)）]+|(?=[\u4e00-\u9fff]))({opt_char}{{2,42}}?))?"
        r"(?=$|[\n。！？!?；;，]|(?!(?<=\d),(?=\d)),)"
    )
    spans = _find_balanced_paren_spans(cleaned)
    matches = list(opt_pattern.finditer(cleaned))
    if not matches:
        return []
    match = next(
        (m for m in matches if not _is_inside_balanced_parens(m.start(), spans)),
        matches[0],
    )

    options: List[str] = []
    for label, group_val in zip(("A", "B", "C"), match.groups()):
        if not group_val:
            continue
        item = _normalize_single_line(group_val).strip("、,，；;。！？!? ")
        if item:
            options.append(f"{label} {item}")
    return options


def parse_vote_lines_override(vote_lines: Optional[Union[str, Sequence[str]]]) -> Optional[List[str]]:
    """Normalizes `--vote-lines` CLI or API overrides (supports list or pipe/newline string)."""
    if vote_lines is None:
        return None
    raw_items: List[str] = []
    if isinstance(vote_lines, str):
        raw_items = [vote_lines]
    else:
        raw_items = [str(v) for v in vote_lines]

    parsed: List[str] = []
    for chunk in raw_items:
        for piece in re.split(r"[\r\n|｜;；]+", chunk):
            norm = _normalize_single_line(piece)
            if norm:
                parsed.append(norm)
    return parsed


def parse_bilibili_delivery_md(md_text: str) -> Dict[str, Any]:
    """Parses title, category, description, tags, and pinned_comment from `delivery/bilibili.md`."""
    title = ""
    heading_title = ""
    category = ""
    description_lines: List[str] = []
    tags: List[str] = []
    pinned_lines: List[str] = []
    mode: Optional[str] = None

    for raw_line in md_text.splitlines():
        stripped = raw_line.strip()
        if not heading_title and stripped.startswith("# ") and not stripped.startswith("## "):
            heading_title = stripped[2:].strip()

        if "**主选分区**" in stripped or "**分区**" in stripped or "**目标分区**" in stripped:
            parts = re.split(r"[：:]", stripped, maxsplit=1)
            if len(parts) == 2:
                category = parts[1].strip()
            mode = None
            continue

        if "**视频标题" in stripped or "**主标题" in stripped or "**标题" in stripped:
            parts = re.split(r"[：:]", stripped, maxsplit=1)
            if len(parts) == 2 and parts[1].strip():
                candidate = parts[1].strip().strip("`")
                if candidate:
                    title = candidate
                    mode = None
                    continue
            mode = "title"
            continue

        if "**简介" in stripped or stripped.startswith("## 3. 简介"):
            parts = re.split(r"[：:]", stripped, maxsplit=1)
            if len(parts) == 2 and parts[1].strip() and not stripped.startswith("##"):
                description_lines.append(parts[1].strip())
            mode = "description"
            continue

        if "**标签" in stripped:
            parts = re.split(r"[：:]", stripped, maxsplit=1)
            if len(parts) == 2 and parts[1].strip():
                raw_tags = re.split(r"[,，#]+", parts[1])
                tags.extend([t.strip() for t in raw_tags if t.strip()])
            mode = "tags"
            continue

        if "**置顶评论" in stripped:
            parts = re.split(r"[：:]", stripped, maxsplit=1)
            if len(parts) == 2 and parts[1].strip():
                pinned_lines.append(parts[1].strip())
            mode = "pinned_comment"
            continue

        if stripped.startswith("## ") or (
            stripped.startswith("* **") and mode in ("description", "tags", "title", "pinned_comment")
        ):
            mode = None
            continue

        if mode == "title" and not title:
            m = re.match(r"^(?:\d+\.\s*|[-*]\s*)(.+)$", stripped)
            if m:
                candidate = re.sub(r"\s*[\(（]首选[\)）]\s*$", "", m.group(1).strip()).strip()
                if candidate:
                    title = candidate
        elif mode == "description":
            clean_line = raw_line[2:] if raw_line.startswith("  ") else raw_line
            description_lines.append(clean_line.rstrip())
        elif mode == "tags":
            if stripped:
                raw_tags = re.split(r"[,，#]+", stripped)
                tags.extend([t.strip() for t in raw_tags if t.strip()])
        elif mode == "pinned_comment":
            clean_line = raw_line[2:] if raw_line.startswith("  ") else raw_line
            if clean_line.strip():
                pinned_lines.append(clean_line.rstrip())

    # Trim Credits/AIGC compliance blocks from story description body.
    body_lines: List[str] = []
    for line in description_lines:
        if "【借物表" in line or "【AIGC" in line:
            break
        body_lines.append(line)

    return {
        "title": (title or heading_title).strip(),
        "category": category.strip(),
        "description": "\n".join(body_lines).strip(),
        "tags": tags[:12],
        "pinned_comment": "\n".join(pinned_lines).strip().strip("“”\"'"),
    }


def discover_project_video(project_dir: Path, brief: Optional[Dict[str, Any]] = None) -> Optional[Path]:
    """Finds the best 16:9 master MP4 for a project, excluding previously exported `*_9x16.mp4`."""
    declared_path: Optional[Path] = None
    if isinstance(brief, dict):
        deliv = brief.get("deliverables")
        if isinstance(deliv, dict) and deliv.get("final_video"):
            cand = Path(str(deliv["final_video"]))
            declared_path = cand if cand.is_absolute() else (project_dir / cand)
            if declared_path.exists() and declared_path.is_file():
                return declared_path

    search_dirs = (
        project_dir / "delivery",
        project_dir / "output" / "video",
        project_dir / "output",
        project_dir,
    )
    candidates: List[Path] = []
    for sdir in search_dirs:
        if not (sdir.exists() and sdir.is_dir()):
            continue
        for mp4 in sorted(sdir.glob("*.mp4")):
            if not mp4.is_file():
                continue
            stem_lower = mp4.stem.lower()
            if stem_lower.endswith("_9x16") or stem_lower.endswith("_vertical"):
                continue
            candidates.append(mp4)

    if candidates:

        def _score(path: Path) -> Tuple[int, int, int]:
            in_delivery = 1 if path.parent.name == "delivery" else 0
            is_final = 1 if "final" in path.stem.lower() else 0
            try:
                size = path.stat().st_size
            except OSError:
                size = 0
            return (in_delivery, is_final, size)

        candidates.sort(key=_score, reverse=True)
        return candidates[0]

    return declared_path


def _strip_vote_clause_for_cta_body(text: str) -> str:
    """Removes inline A/B/C option lists and trailing vote prompts from CTA body safely."""
    cleaned = _normalize_single_line(text)
    if not cleaned:
        return ""
    spans = _find_balanced_paren_spans(cleaned)
    vote_list_re = re.compile(
        r"(?:[：:]\s*)?(?<![A-Za-z0-9])A(?:[\s.．:：)）]+|(?=[\u4e00-\u9fff]))[^\n。！？!?]{2,42}?"
        r"(?:[、，；;\s/|]|(?!(?<=\d),(?=\d)),)+(?<![A-Za-z0-9])B"
    )
    matches = list(vote_list_re.finditer(cleaned))
    cut_match: Optional[re.Match[str]] = None
    for m in matches:
        if not _is_inside_balanced_parens(m.start(), spans) and not _cut_splits_balanced_parens(m.start(), spans):
            cut_match = m
            break
    if cut_match is None and matches:
        cut_match = matches[0]

    if cut_match:
        prefix = cleaned[: cut_match.start()].rstrip("：:，,、；; ")
        if prefix:
            prefix_spans = _find_balanced_paren_spans(prefix)
            prompt_match = _TRAILING_VOTE_PROMPT_RE.search(prefix)
            if (
                prompt_match
                and not _is_inside_balanced_parens(prompt_match.start(), prefix_spans)
                and not _cut_splits_balanced_parens(prompt_match.start(), prefix_spans)
            ):
                trimmed_prefix = prefix[: prompt_match.start()].rstrip("：:，,、；; ")
                if len(trimmed_prefix) >= 6:
                    prefix = trimmed_prefix
        if len(prefix) >= 8:
            if prefix[-1] not in "。！？!?）)":
                prefix += "！"
            return prefix
    return cleaned


def _derive_default_output_mp4(project_dir: Path, project_id: str, input_video: Optional[Path]) -> Path:
    if input_video is not None:
        base_stem = re.sub(r"_final$", "", input_video.stem, flags=re.IGNORECASE)
        if not base_stem:
            base_stem = project_id
    else:
        base_stem = project_id
    return project_dir / "delivery" / f"{base_stem}_9x16.mp4"


def build_vertical_spec_from_project(
    project_dir: Union[str, Path],
    *,
    input_video: Optional[Union[str, Path]] = None,
    output_mp4: Optional[Union[str, Path]] = None,
    background_png: Optional[Union[str, Path]] = None,
    sample_png: Optional[Union[str, Path]] = None,
    sample_sec: float = DEFAULT_SAMPLE_SEC,
    badge: Optional[str] = None,
    headline: Optional[str] = None,
    subline: Optional[str] = None,
    cta_title: Optional[str] = None,
    cta_body: Optional[str] = None,
    vote_lines: Optional[Union[str, Sequence[str]]] = None,
    footer_note: Optional[str] = None,
    font_path: Optional[Union[str, Path]] = None,
    fps: int = DEFAULT_FPS,
    audio_bitrate: str = DEFAULT_AUDIO_BITRATE,
) -> VerticalExportSpec:
    """Builds a `VerticalExportSpec` from `brief.json` and `delivery/bilibili.md` with CLI overrides."""
    proj_path = Path(project_dir).resolve()
    brief: Dict[str, Any] = {}
    brief_file = proj_path / "brief.json"
    if brief_file.exists():
        try:
            loaded = json.loads(brief_file.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                brief = loaded
        except Exception:
            brief = {}

    bili_meta: Dict[str, Any] = {
        "title": "",
        "category": "",
        "description": "",
        "tags": [],
        "pinned_comment": "",
    }
    bili_md = proj_path / "delivery" / "bilibili.md"
    if bili_md.exists():
        try:
            bili_meta = parse_bilibili_delivery_md(bili_md.read_text(encoding="utf-8"))
        except Exception:
            pass

    project_id = str(brief.get("project_id") or proj_path.name).strip() or proj_path.name
    raw_vertical = brief.get("vertical_spec")
    vertical_spec: Dict[str, Any] = raw_vertical if isinstance(raw_vertical, dict) else {}
    raw_cover = brief.get("cover_spec")
    cover_spec: Dict[str, Any] = raw_cover if isinstance(raw_cover, dict) else {}
    raw_creative = brief.get("creative_spec")
    creative_spec: Dict[str, Any] = raw_creative if isinstance(raw_creative, dict) else {}

    # 1. Resolve input video & output paths.
    resolved_input: Optional[Path]
    if input_video is not None:
        resolved_input = Path(input_video)
    else:
        resolved_input = discover_project_video(proj_path, brief)
        if resolved_input is None:
            resolved_input = proj_path / "delivery" / f"{project_id}_final.mp4"

    resolved_output = (
        Path(output_mp4)
        if output_mp4 is not None
        else _derive_default_output_mp4(proj_path, project_id, resolved_input)
    )
    resolved_bg = Path(background_png) if background_png is not None else None
    resolved_sample = Path(sample_png) if sample_png is not None else None

    # 2. Derive badge.
    cover_tags = [
        _normalize_single_line(str(t)) for t in (cover_spec.get("tags") or []) if _normalize_single_line(str(t))
    ]
    bili_tags = [
        _normalize_single_line(str(t)) for t in (bili_meta.get("tags") or []) if _normalize_single_line(str(t))
    ]
    raw_category = _normalize_single_line(str(brief.get("category") or bili_meta.get("category") or ""))
    short_cat = re.split(r"[→>/-]+", re.sub(r"\(tid=\d+\)", "", raw_category))[-1].strip() if raw_category else ""

    derived_badge = (
        _normalize_single_line(str(vertical_spec.get("badge") or ""))
        or _normalize_single_line(str(cover_spec.get("badge") or ""))
        or (cover_tags[0] if cover_tags else "")
        or (short_cat if short_cat and len(short_cat) <= 14 else "")
        or (bili_tags[0] if bili_tags else "")
        or DEFAULT_BADGE
    )
    final_badge = _normalize_single_line(badge) if badge is not None and badge.strip() else derived_badge

    # 3. Derive 2-line headline & subline from cover_spec / bilibili.md / brief.json.
    cover_headline_lines = [
        _normalize_single_line(ln)
        for ln in re.split(r"[\r\n]+", str(cover_spec.get("headline") or ""))
        if _normalize_single_line(ln)
    ]
    fallback_title = _strip_outer_brackets(
        str(bili_meta.get("title") or brief.get("name") or project_id.replace("_", " "))
    )

    extra_subline_from_cover = ""
    if vertical_spec.get("headline"):
        derived_headline = _sanitize_copy(str(vertical_spec["headline"]))
    elif len(cover_headline_lines) >= 3:
        derived_headline = f"{cover_headline_lines[0]}\n{cover_headline_lines[1]}"
        extra_subline_from_cover = cover_headline_lines[2]
    elif len(cover_headline_lines) == 2:
        derived_headline = f"{cover_headline_lines[0]}\n{cover_headline_lines[1]}"
    elif len(cover_headline_lines) == 1:
        l1, l2 = split_headline_two_lines(cover_headline_lines[0])
        derived_headline = f"{l1}\n{l2}" if l2 else l1
    else:
        l1, l2 = split_headline_two_lines(fallback_title)
        derived_headline = f"{l1}\n{l2}" if l2 else l1

    final_headline = _sanitize_copy(headline) if headline is not None and headline.strip() else derived_headline

    derived_subline = _normalize_single_line(str(vertical_spec.get("subline") or ""))
    if not derived_subline:
        if extra_subline_from_cover:
            accent_tag = next((t for t in cover_tags if t and t != final_badge), "")
            if accent_tag and len(extra_subline_from_cover) + len(accent_tag) + 3 <= 24:
                derived_subline = f"{extra_subline_from_cover} · {accent_tag}"
            else:
                derived_subline = extra_subline_from_cover
        else:
            hook_source = (
                str(creative_spec.get("episode_hook") or "")
                or str(brief.get("tagline") or "")
                or (" · ".join(cover_tags[:2]) if cover_tags else "")
                or (" · ".join(bili_tags[:3]) if bili_tags else "")
            )
            derived_subline = _trim_at_clause(hook_source, 26) or "60FPS 高清满帧 · 评论区互动"

    final_subline = _normalize_single_line(subline) if subline is not None and subline.strip() else derived_subline

    # 4. Derive interactive vote_lines from pinned_comment / description / tags.
    pinned_comment = str(bili_meta.get("pinned_comment") or "")
    desc_text = str(bili_meta.get("description") or brief.get("description") or "")

    spec_vote_lines = parse_vote_lines_override(vertical_spec.get("vote_lines"))
    extracted_votes = extract_vote_options(pinned_comment) or extract_vote_options(desc_text)
    has_vote_prompt = bool(extracted_votes)

    if spec_vote_lines:
        derived_vote_lines = spec_vote_lines
    elif extracted_votes:
        derived_vote_lines = extracted_votes
    elif cover_tags or bili_tags:
        tag_pool: List[str] = []
        for candidate_tag in cover_tags + bili_tags:
            if candidate_tag and candidate_tag not in tag_pool:
                tag_pool.append(candidate_tag)
        derived_vote_lines = [f"{idx:02d} {t}" for idx, t in enumerate(tag_pool[:3], start=1)]
    else:
        derived_vote_lines = ["A 点赞收藏支持更新", "B 评论区留下你的看法", "C 关注追更下一集"]

    override_votes = parse_vote_lines_override(vote_lines)
    final_vote_lines = override_votes if override_votes is not None else derived_vote_lines

    # 5. Derive CTA title & body.
    interactive_tag = next(
        (t for t in cover_tags if any(k in t for k in ("评论", "投票", "报", "测", "选"))),
        "",
    )
    derived_cta_title = _normalize_single_line(str(vertical_spec.get("cta_title") or ""))
    if not derived_cta_title:
        if has_vote_prompt and interactive_tag:
            derived_cta_title = f"评论区互动投票 · {interactive_tag}"
        elif has_vote_prompt:
            derived_cta_title = "评论区扣字母投票 · 决定下期剧情"
        elif interactive_tag:
            derived_cta_title = f"评论区互动 · {interactive_tag}"
        else:
            derived_cta_title = DEFAULT_CTA_TITLE
    final_cta_title = (
        _normalize_single_line(cta_title) if cta_title is not None and cta_title.strip() else derived_cta_title
    )

    derived_cta_body = _normalize_single_line(str(vertical_spec.get("cta_body") or ""))
    if not derived_cta_body:
        pin_body = _strip_vote_clause_for_cta_body(pinned_comment)
        if pin_body:
            derived_cta_body = _trim_at_clause(pin_body, 66)
        elif brief.get("call_to_action"):
            derived_cta_body = _trim_at_clause(str(brief["call_to_action"]), 66)
        elif brief.get("tagline"):
            derived_cta_body = _trim_at_clause(str(brief["tagline"]), 66)
        else:
            derived_cta_body = DEFAULT_CTA_BODY
    final_cta_body = _normalize_single_line(cta_body) if cta_body is not None and cta_body.strip() else derived_cta_body

    derived_footer = _normalize_single_line(str(vertical_spec.get("footer_note") or ""))
    if not derived_footer:
        cat_label = short_cat if short_cat and len(short_cat) <= 12 else "原创短片"
        derived_footer = f"1080P {fps}FPS · {cat_label}"
    final_footer = (
        _normalize_single_line(footer_note) if footer_note is not None and footer_note.strip() else derived_footer
    )

    return VerticalExportSpec(
        project_id=project_id,
        project_dir=proj_path,
        input_video=resolved_input,
        output_mp4=resolved_output,
        badge=final_badge,
        headline=final_headline,
        subline=final_subline,
        cta_title=final_cta_title,
        cta_body=final_cta_body,
        vote_lines=final_vote_lines,
        footer_note=final_footer,
        fps=fps,
        audio_bitrate=audio_bitrate,
        font_path=str(font_path) if font_path is not None else None,
        background_png=resolved_bg,
        sample_png=resolved_sample,
        sample_sec=sample_sec,
    )


def resolve_cjk_font_path(font_path: Optional[Union[str, Path]] = None) -> str:
    """Resolves an open-source commercial-safe CJK bold font (preferring Noto Sans CJK SC)."""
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
        ]
    )
    for cand in candidates:
        p = Path(cand)
        if p.name.lower() in FORBIDDEN_FONT_NAMES:
            continue
        if p.exists():
            return str(p)
    return ""


def _load_font(font_path: str, size: int) -> FontLike:
    if font_path and Path(font_path).exists():
        lower = font_path.lower()
        if "notosanscjk" in lower and lower.endswith(".ttc"):
            try:
                # Index 2 in NotoSansCJK-*.ttc is Simplified Chinese (SC).
                return ImageFont.truetype(font_path, size=size, index=2)
            except Exception:
                pass
        try:
            return ImageFont.truetype(font_path, size=size)
        except Exception:
            pass
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _text_size(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: FontLike,
    stroke_width: int = 0,
) -> Tuple[int, int, Tuple[int, int, int, int]]:
    bbox = draw.textbbox((0, 0), text, font=font, stroke_width=stroke_width)
    x0, y0, x1, y1 = int(bbox[0]), int(bbox[1]), int(bbox[2]), int(bbox[3])
    return (x1 - x0, y1 - y0, (x0, y0, x1, y1))


def _fit_single_line_font(
    draw: ImageDraw.ImageDraw,
    text: str,
    font_loader: Callable[[int], FontLike],
    max_width: int,
    start_size: int,
    min_size: int,
    stroke_width: int = 0,
) -> Tuple[FontLike, str]:
    """Auto-fits font size to `max_width`, truncating with ellipsis only if needed at `min_size`."""
    content = text.strip()
    if not content:
        return (font_loader(start_size), "")

    size = start_size
    while size >= min_size:
        font = font_loader(size)
        tw, _, _ = _text_size(draw, content, font, stroke_width=stroke_width)
        if tw <= max_width:
            return (font, content)
        size -= 2

    font = font_loader(min_size)
    trimmed = content
    while len(trimmed) > 1:
        candidate = trimmed.rstrip(" ，,、；;：:") + "…"
        tw, _, _ = _text_size(draw, candidate, font, stroke_width=stroke_width)
        if tw <= max_width:
            return (font, candidate)
        trimmed = trimmed[:-1]
    return (font, "…")


def _wrap_text_to_width(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: FontLike,
    max_width: int,
) -> List[str]:
    """Wraps mixed CJK/ASCII text cleanly to `max_width` without mid-ASCII-word splits."""
    if not text:
        return []

    tokens = re.findall(r"[A-Za-z0-9%¥$@#._+-]+|\s+|.", text)
    lines: List[str] = []
    current = ""

    for token in tokens:
        if token.isspace() and not current:
            continue
        candidate = current + token
        tw, _, _ = _text_size(draw, candidate.rstrip(), font)
        if tw <= max_width:
            current = candidate
            continue

        if current.strip():
            lines.append(current.rstrip())
            current = ""

        if token.isspace():
            continue

        tok_w, _, _ = _text_size(draw, token, font)
        if tok_w <= max_width:
            current = token
        else:
            # Break overlong ASCII/unspaced token char-by-char so no line ever exceeds max_width.
            piece = ""
            for ch in token:
                cand_piece = piece + ch
                pw, _, _ = _text_size(draw, cand_piece, font)
                if pw <= max_width or not piece:
                    piece = cand_piece
                else:
                    lines.append(piece)
                    piece = ch
            current = piece

    if current.strip():
        lines.append(current.rstrip())
    return lines


def _fit_wrapped_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font_loader: Callable[[int], FontLike],
    max_width: int,
    max_height: int,
    start_size: int,
    min_size: int,
    max_lines: int = 3,
    line_spacing_ratio: float = 0.30,
) -> Tuple[FontLike, List[str], int]:
    """Auto-fits multi-line body text inside `(max_width, max_height)` with zero overflow."""
    content = _normalize_single_line(text)
    if not content:
        return (font_loader(start_size), [], start_size)

    best_candidate: Optional[Tuple[FontLike, List[str], int]] = None
    for size in range(start_size, min_size - 1, -2):
        font = font_loader(size)
        lines = _wrap_text_to_width(draw, content, font, max_width)
        if not lines or len(lines) > max_lines:
            continue
        if any(_text_size(draw, ln, font)[0] > max_width for ln in lines):
            continue
        line_h = max(size, max(_text_size(draw, ln, font)[1] for ln in lines))
        gap = max(6, int(round(size * line_spacing_ratio)))
        total_h = len(lines) * line_h + max(0, len(lines) - 1) * gap
        if total_h <= max_height:
            # Prefer avoiding lonely 1-4 char orphan last lines if a slightly smaller font fits cleanly.
            if len(lines) >= 2 and len(lines[-1].strip("。！？!?）)")) <= 2 and size - 4 >= min_size:
                if best_candidate is None:
                    best_candidate = (font, lines, line_h)
                continue
            return (font, lines, line_h)

    if best_candidate is not None:
        return best_candidate

    font = font_loader(min_size)
    lines = _wrap_text_to_width(draw, content, font, max_width)
    if len(lines) > max_lines:
        kept = lines[: max_lines - 1]
        tail_source = "".join(lines[max_lines - 1 :])
        _, fitted_tail = _fit_single_line_font(draw, tail_source, font_loader, max_width, min_size, min_size)
        lines = kept + [fitted_tail]
    line_h = max(min_size, max((_text_size(draw, ln, font)[1] for ln in lines), default=min_size))
    return (font, lines, line_h)


def _draw_centered_text(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    text: str,
    font: FontLike,
    fill: Tuple[int, int, int, int],
    stroke_width: int = 0,
    stroke_fill: Optional[Tuple[int, int, int, int]] = None,
) -> Tuple[int, int, int, int]:
    if not text:
        ix, iy = int(round(cx)), int(round(cy))
        return (ix, iy, ix, iy)
    tw, th, (bx0, by0, _, _) = _text_size(draw, text, font, stroke_width=stroke_width)
    tx = int(round(cx - tw / 2.0 - bx0))
    ty = int(round(cy - th / 2.0 - by0))
    draw.text(
        (tx, ty),
        text,
        font=font,
        fill=fill,
        stroke_width=stroke_width,
        stroke_fill=stroke_fill,
    )
    return (tx + bx0, ty + by0, tx + bx0 + tw, ty + by0 + th)


def _create_bright_daylight_canvas(width: int, height: int) -> Image.Image:
    """Generates a bright sunlit daylight vertical gradient background (dark_ratio == 0%)."""
    stops_y = np.array([0.0, 0.30, 0.62, 1.0], dtype=np.float32)
    stops_rgb = np.array(
        [
            [255.0, 248.0, 236.0],  # Warm sunlit cream
            [238.0, 246.0, 255.0],  # Crisp bright sky-white
            [242.0, 248.0, 255.0],  # Clean daylight tint
            [255.0, 242.0, 230.0],  # Soft warm cream-peach
        ],
        dtype=np.float32,
    )
    ys = np.linspace(0.0, 1.0, height, dtype=np.float32)
    grad = np.empty((height, 3), dtype=np.uint8)
    for ch in range(3):
        grad[:, ch] = np.clip(np.interp(ys, stops_y, stops_rgb[:, ch]), 0, 255).astype(np.uint8)

    rgb = np.broadcast_to(grad[:, None, :], (height, width, 3)).copy()
    rgba = np.dstack([rgb, np.full((height, width), 255, dtype=np.uint8)])
    canvas = Image.fromarray(rgba, mode="RGBA")

    # Subtle bright pastel ambient circles for editorial studio polish.
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    odraw.ellipse([-140, -110, 380, 410], fill=(255, 214, 153, 62))
    odraw.ellipse([width - 360, 40, width + 180, 580], fill=(147, 210, 255, 58))
    odraw.ellipse([-160, height - 520, 400, height + 40], fill=(167, 243, 208, 52))
    odraw.ellipse([width - 380, height - 480, width + 160, height + 60], fill=(255, 192, 203, 56))
    canvas.alpha_composite(overlay)
    return canvas


def _draw_horizontal_gradient_bar(
    canvas: Image.Image,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    left_rgb: Tuple[int, int, int],
    right_rgb: Tuple[int, int, int],
) -> None:
    bar_w = max(1, x1 - x0)
    bar_h = max(1, y1 - y0)
    t = np.linspace(0.0, 1.0, bar_w, dtype=np.float32)
    row = np.empty((bar_w, 4), dtype=np.uint8)
    for ch in range(3):
        row[:, ch] = np.clip(left_rgb[ch] * (1.0 - t) + right_rgb[ch] * t, 0, 255).astype(np.uint8)
    row[:, 3] = 255
    arr = np.broadcast_to(row[None, :, :], (bar_h, bar_w, 4)).copy()
    strip = Image.fromarray(arr, mode="RGBA")
    canvas.alpha_composite(strip, dest=(x0, y0))


def _split_vote_chip_and_text(line: str, index: int) -> Tuple[str, str]:
    """Splits `'A 选项内容'` into `('A', '选项内容')`, falling back to `'01'`/`'02'`/`'03'`."""
    cleaned = _normalize_single_line(line)
    m_sym = re.match(r"^([★☆✦◆●])\s*(.+)$", cleaned)
    if m_sym:
        return (m_sym.group(1), m_sym.group(2).strip())
    m = re.match(r"^([A-Za-z])(?:[\s.．:：)）]+|(?=[\u4e00-\u9fff]))(.+)$", cleaned)
    if m:
        return (m.group(1).upper(), m.group(2).strip())
    m_num = re.match(r"^(\d{1,2})(?:[\s.．:：)）]+)(.+)$", cleaned)
    if m_num:
        return (m_num.group(1).zfill(2), m_num.group(2).strip())
    return (f"{index + 1:02d}", cleaned)


def measure_canvas_metrics(image_or_path: Union[str, Path, Image.Image]) -> Dict[str, Any]:
    """Measures width, height, mean brightness (HSV-like RGB max), luma std, and near-black ratio (<45)."""
    if isinstance(image_or_path, Image.Image):
        rgb_img = image_or_path.convert("RGB")
        w, h = rgb_img.size
        arr = np.asarray(rgb_img, dtype=np.uint8)
    else:
        with Image.open(image_or_path) as img:
            rgb_img = img.convert("RGB")
            w, h = rgb_img.size
            arr = np.asarray(rgb_img, dtype=np.uint8)

    max_channel = arr.max(axis=-1)
    dark_ratio = float((max_channel < 45).mean())
    mean_brightness = float(max_channel.mean())
    luma = 0.299 * arr[..., 0] + 0.587 * arr[..., 1] + 0.114 * arr[..., 2]
    mean_luma = float(luma.mean())
    luma_std = float(luma.std())

    return {
        "width": int(w),
        "height": int(h),
        "dark_ratio": round(dark_ratio, 4),
        "mean_brightness": round(mean_brightness, 2),
        "mean_luma": round(mean_luma, 2),
        "luma_std": round(luma_std, 2),
        "non_blank": bool(luma_std > 5.0),
    }


def render_vertical_background(spec: VerticalExportSpec, output_png: Union[str, Path]) -> Dict[str, Any]:
    """Renders a crisp, bright 1080x1920 vertical framing PNG with auto font-fit and zero clipping."""
    out_path = Path(output_png)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    w = int(spec.width)
    h = int(spec.height)
    slot_x = int(spec.video_slot_x)
    slot_y = int(spec.video_slot_y)
    slot_w = int(spec.video_slot_width)
    slot_h = int(spec.video_slot_height)

    resolved_font = resolve_cjk_font_path(spec.font_path)
    font_cache: Dict[int, FontLike] = {}

    def get_font(sz: int) -> FontLike:
        if sz not in font_cache:
            font_cache[sz] = _load_font(resolved_font, sz)
        return font_cache[sz]

    canvas = _create_bright_daylight_canvas(w, h)
    draw = ImageDraw.Draw(canvas)

    # Top and bottom slim studio accent strips.
    _draw_horizontal_gradient_bar(canvas, 0, 0, w, 10, (230, 57, 86), (37, 99, 235))
    _draw_horizontal_gradient_bar(canvas, 0, h - 10, w, h, (37, 99, 235), (230, 57, 86))

    # --- 1. Top Capsule Badge (y = 114 .. 190, centered) ---
    badge_text = _normalize_single_line(spec.badge) or DEFAULT_BADGE
    badge_font, fitted_badge = _fit_single_line_font(
        draw, badge_text, get_font, max_width=820, start_size=38, min_size=22
    )
    bw, bh, _ = _text_size(draw, fitted_badge, badge_font)
    pill_w = min(w - 112, bw + 80)
    pill_h = max(66, bh + 30)
    pill_x0 = (w - pill_w) // 2
    pill_y0 = 116
    pill_x1 = pill_x0 + pill_w
    pill_y1 = pill_y0 + pill_h

    # Soft pastel badge shadow
    shadow_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(shadow_layer)
    sdraw.rounded_rectangle(
        [pill_x0, pill_y0 + 6, pill_x1, pill_y1 + 6],
        radius=pill_h // 2,
        fill=(230, 57, 86, 48),
    )
    canvas.alpha_composite(shadow_layer)
    draw = ImageDraw.Draw(canvas)

    draw.rounded_rectangle(
        [pill_x0, pill_y0, pill_x1, pill_y1],
        radius=pill_h // 2,
        fill=(230, 57, 86, 255),
        outline=(255, 209, 102, 255),
        width=4,
    )
    _draw_centered_text(
        draw,
        cx=w / 2.0,
        cy=(pill_y0 + pill_y1) / 2.0,
        text=fitted_badge,
        font=badge_font,
        fill=(255, 255, 255, 255),
    )

    # --- 2. Two-Line High-CTR Hook Headline (y = 212 .. 454, centered) ---
    line1, line2 = spec.headline_lines
    headline_max_w = w - 120  # 960px safe width

    if line2:
        f1, t1 = _fit_single_line_font(
            draw, line1, get_font, max_width=headline_max_w, start_size=88, min_size=28, stroke_width=6
        )
        f2, t2 = _fit_single_line_font(
            draw, line2, get_font, max_width=headline_max_w, start_size=88, min_size=28, stroke_width=6
        )
        # Soft warm gold highlight ribbon behind line 2 for scroll-stopping punch.
        t2_w, t2_h, _ = _text_size(draw, t2, f2, stroke_width=6)
        hl_w = min(w - 100, t2_w + 56)
        hl_h = min(106, max(44, t2_h + 18))
        hl_x0 = (w - hl_w) // 2
        hl_cy = 392
        hl_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        hldraw = ImageDraw.Draw(hl_layer)
        hldraw.rounded_rectangle(
            [hl_x0, hl_cy - hl_h // 2, hl_x0 + hl_w, hl_cy + hl_h // 2],
            radius=22,
            fill=(255, 234, 167, 175),
        )
        canvas.alpha_composite(hl_layer)
        draw = ImageDraw.Draw(canvas)

        _draw_centered_text(
            draw,
            cx=w / 2.0,
            cy=276.0,
            text=t1,
            font=f1,
            fill=(20, 37, 68, 255),
            stroke_width=6,
            stroke_fill=(255, 255, 255, 255),
        )
        _draw_centered_text(
            draw,
            cx=w / 2.0,
            cy=float(hl_cy),
            text=t2,
            font=f2,
            fill=(217, 43, 75, 255),
            stroke_width=6,
            stroke_fill=(255, 255, 255, 255),
        )
    else:
        f1, t1 = _fit_single_line_font(
            draw, line1, get_font, max_width=headline_max_w, start_size=92, min_size=30, stroke_width=6
        )
        _draw_centered_text(
            draw,
            cx=w / 2.0,
            cy=332.0,
            text=t1,
            font=f1,
            fill=(20, 37, 68, 255),
            stroke_width=6,
            stroke_fill=(255, 255, 255, 255),
        )

    # --- 3. Subline Hook Pill (y = 468 .. 542, centered) ---
    sub_text = _normalize_single_line(spec.subline)
    if sub_text:
        sub_font, fitted_sub = _fit_single_line_font(
            draw, sub_text, get_font, max_width=860, start_size=34, min_size=20
        )
        sw, sh, _ = _text_size(draw, fitted_sub, sub_font)
        sp_w = min(w - 112, sw + 68)
        sp_h = max(62, sh + 26)
        sp_x0 = (w - sp_w) // 2
        sp_y0 = 472
        sp_y1 = min(slot_y - 24, sp_y0 + sp_h)
        draw.rounded_rectangle(
            [sp_x0, sp_y0, sp_x0 + sp_w, sp_y1],
            radius=(sp_y1 - sp_y0) // 2,
            fill=(255, 255, 255, 245),
            outline=(37, 99, 235, 220),
            width=3,
        )
        _draw_centered_text(
            draw,
            cx=w / 2.0,
            cy=(sp_y0 + sp_y1) / 2.0,
            text=fitted_sub,
            font=sub_font,
            fill=(30, 58, 95, 255),
        )

    # --- 4. Clean 1080x608 Video Framing Slot at y = 580 ---
    _draw_horizontal_gradient_bar(canvas, slot_x, slot_y - 8, slot_x + slot_w, slot_y, (37, 99, 235), (230, 57, 86))
    draw = ImageDraw.Draw(canvas)
    draw.rectangle(
        [slot_x, slot_y, slot_x + slot_w, slot_y + slot_h],
        fill=(233, 242, 252, 255),
    )
    # Subtle daylight framing guide inside placeholder slot (overlaid by 16:9 video in FFmpeg).
    tick = 36
    pad = 24
    tick_color = (176, 200, 226, 255)
    for cx0, cy0, dx, dy in (
        (slot_x + pad, slot_y + pad, 1, 1),
        (slot_x + slot_w - pad, slot_y + pad, -1, 1),
        (slot_x + pad, slot_y + slot_h - pad, 1, -1),
        (slot_x + slot_w - pad, slot_y + slot_h - pad, -1, -1),
    ):
        draw.line([(cx0, cy0), (cx0 + dx * tick, cy0)], fill=tick_color, width=4)
        draw.line([(cx0, cy0), (cx0, cy0 + dy * tick)], fill=tick_color, width=4)

    _draw_horizontal_gradient_bar(
        canvas,
        slot_x,
        slot_y + slot_h,
        slot_x + slot_w,
        slot_y + slot_h + 8,
        (230, 57, 86),
        (37, 99, 235),
    )

    # --- 5. Bottom CTA Card (y = 1222 .. 1474) ---
    card_x0 = 56
    card_x1 = w - 56
    card_y0 = slot_y + slot_h + 34  # 1222
    card_h = 252
    card_y1 = card_y0 + card_h  # 1474
    header_h = 70

    card_shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    csdraw = ImageDraw.Draw(card_shadow)
    csdraw.rounded_rectangle(
        [card_x0, card_y0 + 8, card_x1, card_y1 + 8],
        radius=26,
        fill=(30, 64, 120, 34),
    )
    canvas.alpha_composite(card_shadow)
    draw = ImageDraw.Draw(canvas)

    draw.rounded_rectangle(
        [card_x0, card_y0, card_x1, card_y1],
        radius=26,
        fill=(255, 255, 255, 252),
        outline=(37, 99, 235, 225),
        width=4,
    )
    # Vibrant top header strip inside CTA card.
    draw.rounded_rectangle(
        [card_x0, card_y0, card_x1, card_y0 + header_h],
        radius=24,
        fill=(37, 99, 235, 255),
    )
    draw.rectangle(
        [card_x0, card_y0 + header_h - 24, card_x1, card_y0 + header_h],
        fill=(37, 99, 235, 255),
    )
    # Re-stroke outer card border cleanly on top.
    draw.rounded_rectangle(
        [card_x0, card_y0, card_x1, card_y1],
        radius=26,
        outline=(37, 99, 235, 235),
        width=4,
    )

    cta_title_text = _normalize_single_line(spec.cta_title) or DEFAULT_CTA_TITLE
    ct_font, fitted_ct = _fit_single_line_font(
        draw,
        cta_title_text,
        get_font,
        max_width=(card_x1 - card_x0) - 64,
        start_size=36,
        min_size=20,
    )
    _draw_centered_text(
        draw,
        cx=w / 2.0,
        cy=card_y0 + header_h / 2.0,
        text=fitted_ct,
        font=ct_font,
        fill=(255, 255, 255, 255),
    )

    cta_body_text = _normalize_single_line(spec.cta_body) or DEFAULT_CTA_BODY
    body_pad_x = 38
    body_top = card_y0 + header_h + 16
    body_bottom = card_y1 - 14
    cb_font, wrapped_body, line_h = _fit_wrapped_text(
        draw,
        cta_body_text,
        get_font,
        max_width=(card_x1 - card_x0) - body_pad_x * 2,
        max_height=body_bottom - body_top,
        start_size=33,
        min_size=20,
        max_lines=3,
    )
    if wrapped_body:
        line_gap = max(8, int(round(line_h * 0.28)))
        block_h = len(wrapped_body) * line_h + max(0, len(wrapped_body) - 1) * line_gap
        cur_y = body_top + max(0, (body_bottom - body_top - block_h) // 2)
        for ln in wrapped_body:
            _draw_centered_text(
                draw,
                cx=w / 2.0,
                cy=cur_y + line_h / 2.0,
                text=ln,
                font=cb_font,
                fill=(30, 41, 59, 255),
            )
            cur_y += line_h + line_gap

    # --- 6. Interactive Vote Bar Section (y = 1498 .. 1756) ---
    vote_area_top = card_y1 + 24  # 1498
    vote_area_bottom = 1756
    vote_items = [ln for ln in spec.vote_lines if _normalize_single_line(ln)][:4]
    if not vote_items:
        vote_items = ["★ 点赞 · 收藏 · 评论区互动追更"]

    palette = [
        ((230, 57, 86, 255), (255, 241, 244, 255), (230, 57, 86, 175)),
        ((37, 99, 235, 255), (239, 246, 255, 255), (37, 99, 235, 175)),
        ((13, 148, 136, 255), (240, 253, 250, 255), (13, 148, 136, 175)),
        ((217, 119, 6, 255), (255, 251, 235, 255), (217, 119, 6, 175)),
    ]

    n_items = len(vote_items)
    if n_items <= 2:
        bar_h = 84
        bar_gap = 20
    elif n_items == 3:
        bar_h = 72
        bar_gap = 16
    else:
        bar_h = 56
        bar_gap = 10

    total_bars_h = n_items * bar_h + max(0, n_items - 1) * bar_gap
    bar_y = vote_area_top + max(0, (vote_area_bottom - vote_area_top - total_bars_h) // 2)
    chip_w = 84

    for idx, raw_line in enumerate(vote_items):
        chip_fill, bar_fill, border_col = palette[idx % len(palette)]
        chip_label, option_text = _split_vote_chip_and_text(raw_line, idx)
        by0 = bar_y
        by1 = bar_y + bar_h

        draw.rounded_rectangle(
            [card_x0, by0, card_x1, by1],
            radius=20,
            fill=bar_fill,
            outline=border_col,
            width=3,
        )
        # Left solid accent chip.
        draw.rounded_rectangle(
            [card_x0, by0, card_x0 + chip_w, by1],
            radius=18,
            fill=chip_fill,
        )
        draw.rectangle(
            [card_x0 + chip_w - 18, by0, card_x0 + chip_w, by1],
            fill=chip_fill,
        )
        draw.rounded_rectangle(
            [card_x0, by0, card_x1, by1],
            radius=20,
            outline=border_col,
            width=3,
        )

        chip_font, fitted_chip = _fit_single_line_font(
            draw, chip_label, get_font, max_width=chip_w - 16, start_size=34, min_size=18
        )
        _draw_centered_text(
            draw,
            cx=card_x0 + chip_w / 2.0,
            cy=(by0 + by1) / 2.0,
            text=fitted_chip,
            font=chip_font,
            fill=(255, 255, 255, 255),
        )

        text_left = card_x0 + chip_w + 26
        text_max_w = card_x1 - text_left - 24
        opt_start = 33 if bar_h >= 70 else 28
        opt_font, fitted_opt = _fit_single_line_font(
            draw, option_text, get_font, max_width=text_max_w, start_size=opt_start, min_size=18
        )
        _, oth, (_, oby0, _, _) = _text_size(draw, fitted_opt, opt_font)
        opt_ty = int(round((by0 + by1) / 2.0 - oth / 2.0 - oby0))
        draw.text((text_left, opt_ty), fitted_opt, font=opt_font, fill=(20, 37, 68, 255))

        bar_y += bar_h + bar_gap

    # --- 7. Subtle Footer Note (y = 1780 .. 1824) ---
    footer_text = _normalize_single_line(spec.footer_note)
    if footer_text:
        ft_font, fitted_ft = _fit_single_line_font(
            draw, footer_text, get_font, max_width=w - 120, start_size=22, min_size=16
        )
        _draw_centered_text(
            draw,
            cx=w / 2.0,
            cy=1804.0,
            text=fitted_ft,
            font=ft_font,
            fill=(100, 116, 139, 255),
        )

    rgb_out = canvas.convert("RGB")
    rgb_out.save(out_path, format="PNG", optimize=True)

    metrics = measure_canvas_metrics(rgb_out)
    metrics["output_png"] = str(out_path)
    metrics["font_path"] = resolved_font
    metrics["video_slot"] = {
        "x": slot_x,
        "y": slot_y,
        "width": slot_w,
        "height": slot_h,
    }
    return metrics


def build_vertical_ffmpeg_command(
    spec: VerticalExportSpec,
    bg_png: Union[str, Path],
    ffmpeg_bin: str = "ffmpeg",
) -> List[str]:
    """Builds the exact 60FPS `bt709` `yuv420p` AAC 192k `+faststart` FFmpeg composition command."""
    if spec.input_video is None:
        raise ValueError("VerticalExportSpec.input_video is required to build the FFmpeg command")

    filter_complex = (
        f"[1:v]scale={spec.video_slot_width}:{spec.video_slot_height}:flags=lanczos,setsar=1[vid];"
        f"[0:v][vid]overlay={spec.video_slot_x}:{spec.video_slot_y}:shortest=1,"
        f"fps={spec.fps},setsar=1,setdar=9/16,format=yuv420p[vout]"
    )
    return [
        ffmpeg_bin,
        "-y",
        "-hide_banner",
        "-loop",
        "1",
        "-framerate",
        str(spec.fps),
        "-i",
        str(bg_png),
        "-i",
        str(spec.input_video),
        "-filter_complex",
        filter_complex,
        "-map",
        "[vout]",
        "-map",
        "1:a:0?",
        "-c:v",
        "libx264",
        "-profile:v",
        "high",
        "-preset",
        spec.preset,
        "-crf",
        str(spec.crf),
        "-r",
        str(spec.fps),
        "-pix_fmt",
        "yuv420p",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-colorspace",
        "bt709",
        "-c:a",
        "aac",
        "-ar",
        "48000",
        "-ac",
        "2",
        "-b:a",
        spec.audio_bitrate,
        "-shortest",
        "-movflags",
        "+faststart",
        str(spec.output_mp4),
    ]


def build_sample_frame_command(
    output_mp4: Union[str, Path],
    sample_png: Union[str, Path],
    sample_sec: float = DEFAULT_SAMPLE_SEC,
    ffmpeg_bin: str = "ffmpeg",
) -> List[str]:
    """Builds an FFmpeg command to extract a single 9:16 composite sample PNG for visual review."""
    seek_val = max(0.0, float(sample_sec))
    return [
        ffmpeg_bin,
        "-y",
        "-hide_banner",
        "-ss",
        f"{seek_val:.3f}",
        "-i",
        str(output_mp4),
        "-frames:v",
        "1",
        str(sample_png),
    ]


def export_vertical_video(
    project_dir: Union[str, Path],
    *,
    spec: Optional[VerticalExportSpec] = None,
    input_video: Optional[Union[str, Path]] = None,
    output_mp4: Optional[Union[str, Path]] = None,
    background_png: Optional[Union[str, Path]] = None,
    sample_png: Optional[Union[str, Path]] = None,
    sample_sec: float = DEFAULT_SAMPLE_SEC,
    badge: Optional[str] = None,
    headline: Optional[str] = None,
    subline: Optional[str] = None,
    cta_title: Optional[str] = None,
    cta_body: Optional[str] = None,
    vote_lines: Optional[Union[str, Sequence[str]]] = None,
    footer_note: Optional[str] = None,
    font_path: Optional[Union[str, Path]] = None,
    dry_run: bool = False,
    ffmpeg_bin: str = "ffmpeg",
) -> VerticalExportResult:
    """Renders the bright 1080x1920 background and builds/runs the 9:16 FFmpeg export pipeline."""
    resolved_spec = spec or build_vertical_spec_from_project(
        project_dir,
        input_video=input_video,
        output_mp4=output_mp4,
        background_png=background_png,
        sample_png=sample_png,
        sample_sec=sample_sec,
        badge=badge,
        headline=headline,
        subline=subline,
        cta_title=cta_title,
        cta_body=cta_body,
        vote_lines=vote_lines,
        footer_note=footer_note,
        font_path=font_path,
    )

    bg_png_path = resolved_spec.background_png or resolved_spec.output_mp4.with_name(
        f"{resolved_spec.output_mp4.stem}_bg.png"
    )
    resolved_spec.background_png = bg_png_path

    canvas_metrics = render_vertical_background(resolved_spec, bg_png_path)
    ffmpeg_cmd = build_vertical_ffmpeg_command(resolved_spec, bg_png_path, ffmpeg_bin=ffmpeg_bin)
    sample_cmd = (
        build_sample_frame_command(
            resolved_spec.output_mp4,
            resolved_spec.sample_png,
            sample_sec=resolved_spec.sample_sec,
            ffmpeg_bin=ffmpeg_bin,
        )
        if resolved_spec.sample_png is not None
        else None
    )

    if dry_run:
        return VerticalExportResult(
            project_id=resolved_spec.project_id,
            dry_run=True,
            executed=False,
            spec=resolved_spec,
            background_png=bg_png_path,
            output_mp4=resolved_spec.output_mp4,
            sample_png=resolved_spec.sample_png,
            ffmpeg_command=ffmpeg_cmd,
            sample_command=sample_cmd,
            canvas_metrics=canvas_metrics,
        )

    if resolved_spec.input_video is None or not resolved_spec.input_video.exists():
        raise FileNotFoundError(f"Source 16:9 video not found: {resolved_spec.input_video}")

    resolved_spec.output_mp4.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(ffmpeg_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False)
    if proc.returncode != 0:
        err_tail = (proc.stderr or "").strip()[-600:]
        raise RuntimeError(f"FFmpeg vertical export failed (rc={proc.returncode}): {err_tail}")

    if sample_cmd is not None and resolved_spec.sample_png is not None:
        resolved_spec.sample_png.parent.mkdir(parents=True, exist_ok=True)
        sproc = subprocess.run(sample_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False)
        if sproc.returncode != 0:
            err_tail = (sproc.stderr or "").strip()[-600:]
            raise RuntimeError(f"FFmpeg sample frame extraction failed (rc={sproc.returncode}): {err_tail}")

    return VerticalExportResult(
        project_id=resolved_spec.project_id,
        dry_run=False,
        executed=True,
        spec=resolved_spec,
        background_png=bg_png_path,
        output_mp4=resolved_spec.output_mp4,
        sample_png=resolved_spec.sample_png,
        ffmpeg_command=ffmpeg_cmd,
        sample_command=sample_cmd,
        canvas_metrics=canvas_metrics,
    )
