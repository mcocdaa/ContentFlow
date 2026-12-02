"""Multi-AI Livestream Director, Live Poll, and Highlight Tracker.

Features:
- Priority queue preemption: `gift` / `system` celebration > viewer `danmaku` > `enter` > autonomous idle banter.
- Cast lineup support (`dual`, `trio`, or custom `StudioPack` cast), explicit persona addressing, and round-robin rotation.
- `LivePollState` & `PollSnapshot`: real-time `扣1/扣2/扣3` danmaku voting with per-viewer deduplication, vote switching, and surge detection.
- Follower growth celebration banner (`notify_follower_count`) with bounded expiry and high-priority celebration turn.
- Pluggable async OpenAI-compatible LLM responder via `httpx` with automatic fallback to a zero-key offline comedic dialogue bank.
- Bidirectional safety integration with `LiveComplianceGuard`.
- `HighlightTracker`: timestamped JSONL recording + ready-to-run `ffmpeg` 60-90s viral clip extraction plan generator.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shlex
import time
from collections import deque
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Deque, Dict, Final, List, Literal, Mapping, Optional, Protocol, Sequence, Tuple, Union

import httpx

from core.live_studio.danmaku import DanmakuEvent
from core.live_studio.safety import LiveComplianceGuard, redact_pii
from core.studio_pack import StudioPack, load_studio_pack

logger = logging.getLogger(__name__)

SpeakerId = str
TriggerType = Literal["gift", "danmaku", "enter", "idle", "system"]
HighlightCategory = Literal[
    "gift_reaction",
    "danmaku_burst",
    "roast_battle",
    "script_pitch",
    "follower_milestone",
]

DUAL_CAST: Final[Tuple[SpeakerId, ...]] = ("host_a", "host_b")
TRIO_CAST: Final[Tuple[SpeakerId, ...]] = ("host_a", "host_b", "host_c")
DEFAULT_POLL_TOPIC: Final[str] = "下期主控弹幕公投"
DEFAULT_POLL_OPTIONS: Final[Tuple[str, ...]] = ("星帆", "云汐", "墨衡")

PRIORITY_GIFT: Final[int] = 1
PRIORITY_SYSTEM: Final[int] = 1
PRIORITY_DANMAKU: Final[int] = 2
PRIORITY_ENTER: Final[int] = 3
PRIORITY_IDLE: Final[int] = 4

DEFAULT_LLM_BASE_URL: Final[str] = "https://api.deepseek.com/v1"
DEFAULT_LLM_MODEL: Final[str] = "deepseek-chat"

_EXPLICIT_VOTE_NUM_RE: Final[re.Pattern[str]] = re.compile(
    r"(?:扣|投|选|押|选项|方案|vote\s*#?)\s*([1-3])\1*(?![0-9.])",
    re.IGNORECASE,
)
_STANDALONE_VOTE_NUM_RE: Final[re.Pattern[str]] = re.compile(r"^[\s【\[\(（#]*([1-3])\1*[\s】\]\)）!！。.,，~～]*$")
_EXPLICIT_VOTE_PREFIX_RE: Final[re.Pattern[str]] = re.compile(r"(?:扣|投|选|押|支持)\s*([^\s，。,.!！]{1,12})")

DEFAULT_SLOT_ACCENT_RGB: Final[Tuple[Tuple[int, int, int], ...]] = (
    (37, 99, 235),
    (236, 72, 153),
    (124, 58, 237),
)
DEFAULT_SLOT_EDGE_VOICES: Final[Tuple[Tuple[str, str, str], ...]] = (
    ("zh-CN-XiaoxiaoNeural", "+4%", "-2Hz"),
    ("zh-CN-XiaoyiNeural", "+8%", "+4Hz"),
    ("zh-TW-HsiaoYuNeural", "+0%", "-4Hz"),
)
DEFAULT_SLOT_DEEPSEEK_PAN: Final[Tuple[Tuple[float, float], ...]] = (
    (0.94, 0.86),
    (0.86, 0.94),
    (0.90, 0.90),
)


def parse_hex_rgb(hex_color: str, fallback: Tuple[int, int, int] = (37, 99, 235)) -> Tuple[int, int, int]:
    """Parse a `#RRGGBB` string into an RGB 3-tuple, returning `fallback` on invalid input."""
    cleaned = str(hex_color or "").strip().lstrip("#")
    if len(cleaned) != 6:
        return fallback
    try:
        return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))
    except ValueError:
        return fallback


@dataclass(frozen=True)
class PersonaProfile:
    """Canonical display & style profile for a livestream AI host."""

    speaker_id: SpeakerId
    display_name: str
    short_name: str
    accent_color: str
    asset_key: str
    tagline: str
    system_prompt: str
    aliases: Tuple[str, ...] = ()
    cutout_rel: str = ""
    portrait_rel: str = ""
    edge_voice: str = ""
    edge_rate: str = "+0%"
    edge_pitch: str = "+0Hz"
    accent_rgb: Tuple[int, int, int] = (37, 99, 235)
    deepseek_voice: str = "stella"
    deepseek_pan: Tuple[float, float] = (0.90, 0.90)


PERSONAS: Final[Dict[SpeakerId, PersonaProfile]] = {
    "host_a": PersonaProfile(
        speaker_id="host_a",
        display_name="星帆 · 主控策划",
        short_name="星帆",
        accent_color="#2563EB",
        asset_key="host_a",
        tagline="逻辑严密又不失幽默的主创策划",
        system_prompt=(
            "你是 AI 互动演播厅的主创策划「星帆」，正在与搭档「云汐」「墨衡」一起实时回应观众弹幕并共同策划下期新节目。"
            "你逻辑清晰、擅长拆解热点和临场接梗，偶尔也会被队友吐槽破防。"
            "回复必须简短有节奏感（不超过 60 个汉字），严禁输出任何 @用户名、个人隐私、敏感内容或商业版权 IP 名称。"
        ),
        aliases=("星帆", "host_a", "主控", "策划"),
        edge_voice="zh-CN-XiaoxiaoNeural",
        edge_rate="+4%",
        edge_pitch="-2Hz",
        accent_rgb=(37, 99, 235),
        deepseek_voice="stella",
        deepseek_pan=(0.94, 0.86),
    ),
    "host_b": PersonaProfile(
        speaker_id="host_b",
        display_name="云汐 · 视觉导演",
        short_name="云汐",
        accent_color="#EC4899",
        asset_key="host_b",
        tagline="高明度封面与视觉分镜担当",
        system_prompt=(
            "你是 AI 互动演播厅的视觉导演「云汐」，正在与搭档「星帆」「墨衡」一起陪伴观众讨论下期创意与封面设计。"
            "你自信活泼、审美敏锐、注重明亮构图与镜头节奏，擅长接梗反击。"
            "回复必须简短有互动感（不超过 60 个汉字），严禁输出任何 @用户名、个人隐私、敏感内容或商业版权 IP 名称。"
        ),
        aliases=("云汐", "host_b", "视觉", "导演"),
        edge_voice="zh-CN-XiaoyiNeural",
        edge_rate="+8%",
        edge_pitch="+4Hz",
        accent_rgb=(236, 72, 153),
        deepseek_voice="stella",
        deepseek_pan=(0.86, 0.94),
    ),
    "host_c": PersonaProfile(
        speaker_id="host_c",
        display_name="墨衡 · 审核监制",
        short_name="墨衡",
        accent_color="#7C3AED",
        asset_key="host_c",
        tagline="冷静控场与质量门禁监制",
        system_prompt=(
            "你是 AI 互动演播厅的审核监制「墨衡」，正在与搭档「星帆」「云汐」一起协同制片与直播互动。"
            "你负责资源预算、成片门禁验收与弹幕公投统计，发言冷静犀利、精准控场。"
            "回复必须简短有气场（不超过 60 个汉字），严禁输出任何 @用户名、个人隐私、敏感内容或商业版权 IP 名称。"
        ),
        aliases=("墨衡", "host_c", "监制", "审核"),
        edge_voice="zh-TW-HsiaoYuNeural",
        edge_rate="+0%",
        edge_pitch="-4Hz",
        accent_rgb=(124, 58, 237),
        deepseek_voice="stella",
        deepseek_pan=(0.90, 0.90),
    ),
}


def _coerce_persona_profile(
    speaker_id: str,
    raw: Mapping[str, Any],
    *,
    slot_index: int = 0,
) -> PersonaProfile:
    slot = slot_index % 3
    template = PERSONAS[TRIO_CAST[slot]]
    accent_color = str(raw.get("accent_color") or template.accent_color).strip() or template.accent_color
    raw_rgb = raw.get("accent_rgb")
    if isinstance(raw_rgb, (list, tuple)) and len(raw_rgb) == 3:
        accent_rgb = (int(raw_rgb[0]), int(raw_rgb[1]), int(raw_rgb[2]))
    else:
        accent_rgb = parse_hex_rgb(accent_color, DEFAULT_SLOT_ACCENT_RGB[slot])
    raw_pan = raw.get("deepseek_pan")
    if isinstance(raw_pan, (list, tuple)) and len(raw_pan) == 2:
        ds_pan = (float(raw_pan[0]), float(raw_pan[1]))
    else:
        ds_pan = DEFAULT_SLOT_DEEPSEEK_PAN[slot]
    raw_aliases = raw.get("aliases")
    aliases: Tuple[str, ...]
    if isinstance(raw_aliases, (list, tuple)):
        aliases = tuple(str(a).strip() for a in raw_aliases if str(a).strip())
    elif isinstance(raw_aliases, str) and raw_aliases.strip():
        aliases = tuple(p.strip() for p in raw_aliases.split(",") if p.strip())
    else:
        aliases = ()
    default_voice, default_rate, default_pitch = DEFAULT_SLOT_EDGE_VOICES[slot]
    short_name = str(raw.get("short_name") or raw.get("display_name") or speaker_id).strip()
    display_name = str(raw.get("display_name") or short_name).strip()
    return PersonaProfile(
        speaker_id=str(raw.get("speaker_id") or speaker_id).strip(),
        display_name=display_name,
        short_name=short_name,
        accent_color=accent_color,
        asset_key=str(raw.get("asset_key") or speaker_id).strip(),
        tagline=str(raw.get("tagline") or template.tagline).strip(),
        system_prompt=str(raw.get("system_prompt") or template.system_prompt).strip(),
        aliases=aliases,
        cutout_rel=str(raw.get("cutout_rel") or "").strip(),
        portrait_rel=str(raw.get("portrait_rel") or "").strip(),
        edge_voice=str(raw.get("edge_voice") or default_voice).strip(),
        edge_rate=str(raw.get("edge_rate") or default_rate).strip(),
        edge_pitch=str(raw.get("edge_pitch") or default_pitch).strip(),
        accent_rgb=accent_rgb,
        deepseek_voice=str(raw.get("deepseek_voice") or "stella").strip(),
        deepseek_pan=ds_pan,
    )


def load_live_personas(
    studio_pack: Optional[Union[StudioPack, str, Path]] = None,
) -> Dict[SpeakerId, PersonaProfile]:
    """Load livestream persona profiles from an external `StudioPack`, falling back to `PERSONAS`."""
    pack = studio_pack if isinstance(studio_pack, StudioPack) else load_studio_pack(studio_pack)
    raw_personas = pack.live_cast.get("personas")
    if isinstance(raw_personas, Mapping) and raw_personas:
        loaded: Dict[SpeakerId, PersonaProfile] = {}
        for idx, (sid, entry) in enumerate(raw_personas.items()):
            if not isinstance(entry, Mapping):
                continue
            key = str(sid).strip()
            if not key:
                continue
            loaded[key] = _coerce_persona_profile(key, entry, slot_index=idx)
        if loaded:
            return loaded
    return dict(PERSONAS)


@dataclass(frozen=True)
class PollSnapshot:
    """Immutable snapshot of the live danmaku poll state."""

    topic: str
    options: Tuple[str, ...]
    counts: Tuple[int, ...]
    total_votes: int
    leader_index: Optional[int] = None
    leader_label: str = ""
    recent_surge: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "topic": self.topic,
            "options": [
                {
                    "index": idx + 1,
                    "label": label,
                    "votes": self.counts[idx],
                    "ratio": round((self.counts[idx] / self.total_votes), 4) if self.total_votes > 0 else 0.0,
                }
                for idx, label in enumerate(self.options)
            ],
            "counts": list(self.counts),
            "total_votes": self.total_votes,
            "leader_index": self.leader_index,
            "leader_label": self.leader_label,
            "recent_surge": self.recent_surge,
        }


class LivePollState:
    """Real-time danmaku poll tracker with per-viewer deduplication, switching, and surge detection."""

    def __init__(
        self,
        *,
        topic: str = DEFAULT_POLL_TOPIC,
        options: Sequence[str] = DEFAULT_POLL_OPTIONS,
        surge_threshold: int = 3,
        surge_window_sec: float = 10.0,
    ) -> None:
        cleaned_options = tuple(
            cleaned for item in options if (cleaned := redact_pii(str(item)).replace("@", "").strip()[:24])
        )
        if len(cleaned_options) < 2 or len(cleaned_options) > 3:
            raise ValueError("LivePollState requires 2 to 3 non-empty poll options")

        self.topic: str = redact_pii(topic).replace("@", "").strip()[:32] or DEFAULT_POLL_TOPIC
        self.options: Tuple[str, ...] = cleaned_options
        self.surge_threshold: int = max(2, int(surge_threshold))
        self.surge_window_sec: float = max(1.0, float(surge_window_sec))

        self._votes_by_user: Dict[str, int] = {}
        self._vote_timestamps: Deque[float] = deque(maxlen=128)
        self._last_surge_highlight_ts: float = 0.0

    def parse_vote(self, text: str) -> Optional[int]:
        """Parse a 1-based option index (`1..len(options)`) from sanitized danmaku text, or `None`."""
        cleaned = (text or "").strip()
        if not cleaned:
            return None

        explicit_hits = {int(m.group(1)) for m in _EXPLICIT_VOTE_NUM_RE.finditer(cleaned)}
        if len(explicit_hits) == 1:
            choice = next(iter(explicit_hits))
            return choice if 1 <= choice <= len(self.options) else None
        if len(explicit_hits) > 1:
            # Ambiguous prompt echo such as "扣1或扣2"
            return None

        standalone = _STANDALONE_VOTE_NUM_RE.match(cleaned)
        if standalone is not None:
            choice = int(standalone.group(1))
            return choice if 1 <= choice <= len(self.options) else None

        prefix_match = _EXPLICIT_VOTE_PREFIX_RE.search(cleaned)
        if prefix_match is not None:
            target = prefix_match.group(1).lower()
            matched_indices: List[int] = []
            for idx, opt in enumerate(self.options, start=1):
                opt_low = opt.lower()
                if opt_low in target or (len(target) >= 2 and target in opt_low):
                    matched_indices.append(idx)
            if len(matched_indices) == 1:
                return matched_indices[0]

        return None

    def _prune_timestamps(self, now: float) -> None:
        cutoff = now - self.surge_window_sec
        while self._vote_timestamps and self._vote_timestamps[0] < cutoff:
            self._vote_timestamps.popleft()

    def record_vote(
        self,
        user_alias: str,
        text: str,
        *,
        now: Optional[float] = None,
    ) -> Optional[int]:
        """Parse and record/update a single viewer's vote (1-based option index or `None`)."""
        choice = self.parse_vote(text)
        if choice is None:
            return None

        voter = redact_pii(user_alias).replace("@", "").strip()[:24] or "热心观众"
        opt_idx = choice - 1
        prev = self._votes_by_user.get(voter)
        ts = time.time() if now is None else float(now)

        if prev != opt_idx:
            self._votes_by_user[voter] = opt_idx
            self._vote_timestamps.append(ts)
        self._prune_timestamps(ts)
        return choice

    def has_active_surge(self, *, now: Optional[float] = None) -> bool:
        """Return True when recent distinct/updated votes within `surge_window_sec` reach threshold."""
        ts = time.time() if now is None else float(now)
        self._prune_timestamps(ts)
        return len(self._vote_timestamps) >= self.surge_threshold

    def consume_surge(self, *, now: Optional[float] = None) -> bool:
        """Return True at most once per `surge_window_sec` when vote velocity crosses surge threshold."""
        ts = time.time() if now is None else float(now)
        if self.has_active_surge(now=ts) and (ts - self._last_surge_highlight_ts) >= self.surge_window_sec:
            self._last_surge_highlight_ts = ts
            return True
        return False

    def snapshot(self, *, now: Optional[float] = None) -> PollSnapshot:
        """Return an immutable `PollSnapshot` of current tally, leader, and surge status."""
        counts_list = [0] * len(self.options)
        for opt_idx in self._votes_by_user.values():
            if 0 <= opt_idx < len(counts_list):
                counts_list[opt_idx] += 1
        counts = tuple(counts_list)
        total = sum(counts)

        leader_index: Optional[int] = None
        leader_label = ""
        if total > 0:
            max_votes = max(counts)
            best_idx = counts.index(max_votes)
            leader_index = best_idx + 1
            leader_label = self.options[best_idx]

        return PollSnapshot(
            topic=self.topic,
            options=self.options,
            counts=counts,
            total_votes=total,
            leader_index=leader_index,
            leader_label=leader_label,
            recent_surge=self.has_active_surge(now=now),
        )


@dataclass
class PersonaTurn:
    """Single spoken turn emitted by an AI livestream host."""

    turn_id: int
    speaker_id: SpeakerId
    speaker_name: str
    text: str
    mood: str = "lively"
    trigger_type: TriggerType = "idle"
    trigger_user: str = ""
    trigger_text: str = ""
    timestamp: float = field(default_factory=time.time)
    safety_deflected: bool = False
    is_highlight: bool = False
    highlight_category: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class HighlightMoment:
    """Timestamped livestream peak suitable for short-form Bilibili clip extraction."""

    highlight_id: int
    category: HighlightCategory
    offset_sec: float
    timestamp: float
    speaker_id: SpeakerId
    speaker_name: str
    summary: str
    clip_start_sec: float
    clip_end_sec: float
    score: float

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class HighlightTracker:
    """Tracks livestream highlight peaks to JSONL and generates 60-90s `ffmpeg` clip plans."""

    def __init__(
        self,
        *,
        jsonl_path: Optional[Path] = None,
        stream_start_ts: Optional[float] = None,
        personas: Optional[Mapping[SpeakerId, PersonaProfile]] = None,
    ) -> None:
        self.jsonl_path = Path(jsonl_path) if jsonl_path is not None else None
        self.stream_start_ts = time.time() if stream_start_ts is None else stream_start_ts
        self._personas: Dict[SpeakerId, PersonaProfile] = dict(personas) if personas is not None else dict(PERSONAS)
        self.moments: List[HighlightMoment] = []
        self._next_id = 1
        if self.jsonl_path is not None:
            self.jsonl_path.parent.mkdir(parents=True, exist_ok=True)

    def record(
        self,
        *,
        category: HighlightCategory,
        speaker_id: SpeakerId,
        summary: str,
        score: float = 0.85,
        timestamp: Optional[float] = None,
        window_sec: float = 75.0,
    ) -> HighlightMoment:
        """Append a highlight moment to memory and timestamped JSONL (PII-scrubbed)."""
        ts = time.time() if timestamp is None else timestamp
        offset_sec = max(0.0, round(ts - self.stream_start_ts, 2))
        clamped_window = min(90.0, max(60.0, float(window_sec)))
        lead_in = min(20.0, clamped_window * 0.28)
        clip_start = max(0.0, round(offset_sec - lead_in, 2))
        clip_end = round(clip_start + clamped_window, 2)
        safe_summary = redact_pii(summary).replace("@", "").strip()[:140]
        profile = self._personas.get(speaker_id) or PERSONAS.get(speaker_id)
        speaker_name = profile.display_name if profile is not None else speaker_id

        moment = HighlightMoment(
            highlight_id=self._next_id,
            category=category,
            offset_sec=offset_sec,
            timestamp=round(ts, 3),
            speaker_id=speaker_id,
            speaker_name=speaker_name,
            summary=safe_summary,
            clip_start_sec=clip_start,
            clip_end_sec=clip_end,
            score=round(min(1.0, max(0.0, score)), 3),
        )
        self._next_id += 1
        self.moments.append(moment)

        if self.jsonl_path is not None:
            with self.jsonl_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(moment.to_dict(), ensure_ascii=False) + "\n")

        return moment

    def export_ffmpeg_clip_plan(
        self,
        *,
        source_recording: str = "obs_recording.mkv",
        output_dir: str = "clips",
        target_clip_sec: float = 75.0,
        max_clips: int = 5,
    ) -> Dict[str, Any]:
        """Build a ready-to-run `ffmpeg` 60-90s viral clip extraction plan from recorded peaks."""
        clip_dur = min(90.0, max(60.0, float(target_clip_sec)))
        ranked = sorted(self.moments, key=lambda m: (-m.score, m.offset_sec))

        selected_windows: List[Tuple[float, float, HighlightMoment]] = []
        for moment in ranked:
            if len(selected_windows) >= max(1, max_clips):
                break
            start = max(0.0, round(moment.offset_sec - min(20.0, clip_dur * 0.28), 2))
            end = round(start + clip_dur, 2)
            overlaps = any(not (end <= s or start >= e) for s, e, _ in selected_windows)
            if overlaps:
                continue
            selected_windows.append((start, end, moment))

        selected_windows.sort(key=lambda item: item[0])

        clips: List[Dict[str, Any]] = []
        for idx, (start, end, moment) in enumerate(selected_windows, start=1):
            duration = round(end - start, 2)
            out_file = f"{output_dir.rstrip('/')}/highlight_{idx:02d}_{moment.category}.mp4"
            cmd = (
                f"ffmpeg -y -ss {start:.2f} -t {duration:.2f} -i {shlex.quote(source_recording)} "
                f"-c:v libx264 -preset medium -crf 18 -r 60 -pix_fmt yuv420p -colorspace bt709 "
                f"-c:a aac -ar 48000 -ac 2 -b:a 192k {shlex.quote(out_file)}"
            )
            clips.append(
                {
                    "clip_index": idx,
                    "highlight_id": moment.highlight_id,
                    "category": moment.category,
                    "speaker_id": moment.speaker_id,
                    "summary": moment.summary,
                    "score": moment.score,
                    "start_sec": start,
                    "end_sec": end,
                    "duration_sec": duration,
                    "output_file": out_file,
                    "ffmpeg_cmd": cmd,
                }
            )

        return {
            "source_recording": source_recording,
            "target_clip_sec": clip_dur,
            "total_highlights": len(self.moments),
            "planned_clip_count": len(clips),
            "clips": clips,
        }

    def save_clip_plan(
        self,
        plan_path: Path,
        *,
        source_recording: str = "obs_recording.mkv",
        output_dir: str = "clips",
        target_clip_sec: float = 75.0,
    ) -> Dict[str, Any]:
        """Write the generated `ffmpeg` clip plan JSON to disk."""
        plan = self.export_ffmpeg_clip_plan(
            source_recording=source_recording,
            output_dir=output_dir,
            target_clip_sec=target_clip_sec,
        )
        plan_path.parent.mkdir(parents=True, exist_ok=True)
        plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return plan


class DialogueResponder(Protocol):
    """Protocol for pluggable async livestream dialogue backends."""

    @property
    def backend_name(self) -> str: ...

    async def generate_line(
        self,
        *,
        speaker: PersonaProfile,
        event: Optional[DanmakuEvent],
        history: Sequence[PersonaTurn],
        follower_count: int,
        follower_goal: int,
        idle_step: int,
    ) -> Tuple[str, str]:
        """Return `(spoken_text, mood)` for the requested persona and context."""
        ...


# Rich deterministic zero-key comedy arcs for autonomous idle banter (slot-based + poll CTA)
_IDLE_BANTER_BANK: Final[Tuple[Tuple[str, str, str, str], ...]] = (
    (
        "host_a",
        "各位观众欢迎来玩！咱们目前粉丝进度是 {followers} / {goal}，今晚全靠几位 AI 搭档一起在直播间现场赶新剧本啦！",
        "shocked",
        "roast_battle",
    ),
    (
        "host_b",
        "先说好啊{partners}，这期高明度封面我是冲着满分细节去的，谁敢交黑屏纯文字课件我就当场拔网线！",
        "smug",
        "roast_battle",
    ),
    (
        "host_c",
        "推了推眼镜：上期制片账单我都留底了，本地内存预算紧张，今晚弹幕公投谁垫底谁负责精修分镜。",
        "focused",
        "script_pitch",
    ),
    (
        "host_a",
        "冤枉啊！上次卡顿纯属 24G 内存要错峰跑渲染和质检，绝不是{name}偷偷去摸鱼，新分镜已经全部排上日程啦！",
        "hype",
        "roast_battle",
    ),
    (
        "host_b",
        "少找借口啦！刚才抢麦环节某位搭档差点把台词牌抢飞了，观众快来右侧公投区扣 1、扣 2 或扣 3 表态！",
        "teasing",
        "script_pitch",
    ),
    (
        "host_c",
        "作为审核监制给前两位各扣十分，笑场次数快超过台词字数了。请观众在右侧投票条扣 1 扣 2 扣 3 选出下期主控！",
        "smug",
        "script_pitch",
    ),
    (
        "host_a",
        "天地良心！咱们全线升级了 60 帧流畅补帧和爆款节拍配乐，下期新企划绝不站桩，全听弹幕点单与公投！",
        "hype",
        "script_pitch",
    ),
    (
        "host_b",
        "赞同！右上角一直挂着 GB 45438-2025 合规标识，全流程透明创作，今晚一起加油冲向 {goal} 粉里程碑！",
        "lively",
        "",
    ),
    (
        "host_c",
        "算力账本核对完毕：直播期间严控内存水位，下播后再用高光清单一键切出 60 到 90 秒精华片段反哺主站。",
        "focused",
        "script_pitch",
    ),
    (
        "host_a",
        "连续剧新坑、喜剧整活、或者开源自动化幕后拆解，大家最想看我们下一集拍什么题材？欢迎直接在弹幕点单！",
        "lively",
        "script_pitch",
    ),
    (
        "host_b",
        "新来的小伙伴点个关注就能触发顶部金色庆祝条哦，{name}随时准备带着高明度画面冲向 {goal} 粉！",
        "hype",
        "script_pitch",
    ),
    (
        "host_c",
        "哼，你们俩别在台上商业互吹了，{followers} 粉到 {goal} 粉还差得远呢，先看看实时投票条谁领先再说。",
        "teasing",
        "roast_battle",
    ),
)

_IDLE_BANTER_BY_SPEAKER: Final[Dict[str, Tuple[Tuple[str, str, str, str], ...]]] = {
    slot: tuple(row for row in _IDLE_BANTER_BANK if row[0] == slot) for slot in TRIO_CAST
}

_WORLD_IDLE_BANTER_BANK: Final[Tuple[Tuple[str, str, str, str], ...]] = (
    (
        "host_a",
        "AI活工坊正在「{stage_title}」实况制片中({episode})！发弹幕 A/B/C 就能决定下期拍什么，发「1」还能领像素小人！",
        "lively",
        "script_pitch",
    ),
    (
        "host_b",
        "大家看右侧实况监看屏呀！正在推进「{stage_title}」，进度 {progress_pct}%，发 A/B/C 投票或「建议 你的点子」就能改写剧情！",
        "hype",
        "",
    ),
    (
        "host_c",
        "左侧地图角色正在各栋工作房联动奔走，右下工作台实时打印脚本与进度；发「建议 内容」或「修Bug」都会直接进执行队列。",
        "focused",
        "script_pitch",
    ),
    (
        "host_a",
        "目前代码值{code_pts}、算力{compute_pts}，倒计时还剩{countdown}！发条 A/B/C 或「写代码」一起把 {episode} 推进到放映厅！",
        "teasing",
        "roast_battle",
    ),
    (
        "host_b",
        "工坊已经记住过 {known_viewers} 位共建工友啦，回归老朋友发弹幕就能亮名牌，离 {goal} 粉冲刺又近一步！",
        "lively",
        "",
    ),
    (
        "host_c",
        "友好提醒：下期 {episode} 选题大权就在屏幕上，发「A」「B」「C」都能上墙并延长工坊倒计时，目前进度 {progress_pct}%。",
        "focused",
        "",
    ),
)

_WORLD_IDLE_BANTER_BY_SPEAKER: Final[Dict[str, Tuple[Tuple[str, str, str, str], ...]]] = {
    slot: tuple(row for row in _WORLD_IDLE_BANTER_BANK if row[0] == slot) for slot in TRIO_CAST
}


def format_world_context_summary(state: Dict[str, Any]) -> str:
    """Format a compact, zero-PII live workshop & video-production snapshot for LLM commentary."""
    if not isinstance(state, dict):
        return ""
    raw_world = state.get("world")
    world: Dict[str, Any] = raw_world if isinstance(raw_world, dict) else {}
    raw_wb = state.get("workbench")
    wb: Dict[str, Any] = raw_wb if isinstance(raw_wb, dict) else {}
    raw_tel = state.get("telemetry")
    tel: Dict[str, Any] = raw_tel if isinstance(raw_tel, dict) else {}
    raw_prod = state.get("production")
    prod: Dict[str, Any] = raw_prod if isinstance(raw_prod, dict) else {}
    raw_sugs = state.get("suggestions")
    sugs: List[Any] = raw_sugs if isinstance(raw_sugs, list) else []
    open_sugs = [
        f"{s.get('id', '?')}:{redact_pii(str(s.get('text', ''))).replace('@', '').strip()[:20]}"
        for s in sugs
        if isinstance(s, dict) and s.get("status") == "待采纳"
    ]
    active_ev = world.get("active_event")
    ev_str = (
        f"突发警报「{active_ev.get('title', '异常')}」：{active_ev.get('desc', '')}"
        if isinstance(active_ev, dict)
        else "无突发警报"
    )
    raw_builders = state.get("top_builders")
    builders: List[Any] = raw_builders if isinstance(raw_builders, list) else []
    top_str = (
        ", ".join(f"{b.get('alias', '工友')}({b.get('score', 0)}分)" for b in builders[:3] if isinstance(b, dict))
        or "暂无"
    )
    raw_poll = prod.get("topic_poll")
    poll_obj: Dict[str, Any] = raw_poll if isinstance(raw_poll, dict) else {}
    raw_opts = poll_obj.get("options")
    opts: List[Any] = raw_opts if isinstance(raw_opts, list) else []
    poll_str = " / ".join(
        f"{o.get('key', '?')}.{str(o.get('label', ''))[:16]}({o.get('votes', 0)}票)"
        for o in opts[:3]
        if isinstance(o, dict)
    )
    logs = wb.get("work_log") if isinstance(wb.get("work_log"), list) else []
    latest_log = str(logs[-1].get("text", ""))[:36] if logs and isinstance(logs[-1], dict) else "暂无"
    return (
        f"当前制片阶段:{prod.get('stage_title', '互联网热点海')}({prod.get('episode', '新企划筹备')} {prod.get('progress_pct', 0)}%) | "
        f"实时画面:{prod.get('preview_caption', '')} | 进度说明:{prod.get('detail', '')} | "
        f"题材投票:{poll_str or '暂无'} | 最近动态:{latest_log} | "
        f"工坊Lv.{world.get('level', 1)}「{world.get('level_name', '破旧电饭煲工位')}」 倒计时{world.get('countdown_hhmmss', '00:00:00')} | "
        f"代码{world.get('code_pts', 0)} 算力{world.get('compute_pts', 0)} | 工友{world.get('active_worker_count', 0)}人 | "
        f"警报:{ev_str} | 任务:「{wb.get('active_task', '巡查工坊')}」 | "
        f"建议:{', '.join(open_sugs[:2]) if open_sugs else '暂无'} | 人气{tel.get('online', 0)} {tel.get('watched_text', '0人看过')} | 榜:{top_str}"
    )


class OfflineBanterResponder:
    """Deterministic zero-key comedic responder for offline testing and rehearsal."""

    def __init__(
        self,
        *,
        world_context_provider: Optional[Callable[[], Dict[str, Any]]] = None,
        cast: Optional[Sequence[SpeakerId]] = None,
    ) -> None:
        self._variant_idx = 0
        self._speaker_idle_cursor: Dict[SpeakerId, int] = {}
        self._slot_by_speaker: Dict[SpeakerId, str] = {}
        if cast:
            for idx, sid in enumerate(cast):
                self._slot_by_speaker[sid] = TRIO_CAST[idx % len(TRIO_CAST)]
        self._crisis_idle_hits: int = 0
        self._last_crisis_title: str = ""
        self.world_context_provider = world_context_provider

    def _slot_for_speaker(self, sid: SpeakerId) -> str:
        if sid in TRIO_CAST:
            return sid
        if sid not in self._slot_by_speaker:
            self._slot_by_speaker[sid] = TRIO_CAST[len(self._slot_by_speaker) % len(TRIO_CAST)]
        return self._slot_by_speaker[sid]

    @property
    def backend_name(self) -> str:
        return "offline_bank"

    def _safe_world_state(self) -> Optional[Dict[str, Any]]:
        if self.world_context_provider is None:
            return None
        try:
            ctx = self.world_context_provider()
            return ctx if isinstance(ctx, dict) else None
        except Exception:
            return None

    async def generate_line(
        self,
        *,
        speaker: PersonaProfile,
        event: Optional[DanmakuEvent],
        history: Sequence[PersonaTurn],
        follower_count: int,
        follower_goal: int,
        idle_step: int,
    ) -> Tuple[str, str]:
        self._variant_idx += 1
        sid = speaker.speaker_id
        slot = self._slot_for_speaker(sid)
        name = speaker.short_name or sid
        partners = (
            "、".join(dict.fromkeys(t.speaker_name for t in history if t.speaker_id != sid and t.speaker_name))
            or "各位搭档"
        )
        world_ctx = self._safe_world_state()

        if event is None:
            if world_ctx is not None:
                raw_world_data = world_ctx.get("world")
                world_data: Dict[str, Any] = raw_world_data if isinstance(raw_world_data, dict) else {}
                active_ev = world_data.get("active_event")
                if isinstance(active_ev, dict) and active_ev.get("title"):
                    title = str(active_ev.get("title"))
                    if title != self._last_crisis_title:
                        self._last_crisis_title = title
                        self._crisis_idle_hits = 0
                    hit = self._crisis_idle_hits
                    self._crisis_idle_hits += 1
                    if hit % 4 == 0:
                        if slot == "host_a":
                            return (
                                f"突发状况「{title}」出现啦！发条「修Bug」就能跟{name}一起抢修续命三百秒！",
                                "shocked",
                            )
                        if slot == "host_c":
                            return (
                                f"注意「{title}」双倍耗能中，发「修Bug」或「投喂」稳住工坊，稍后系统也会自动排查。",
                                "focused",
                            )
                        return f"呀「{title}」闪提醒啦！发一句「修Bug」就能立刻救场保护工坊哦！", "shocked"
                else:
                    self._crisis_idle_hits = 0
                    self._last_crisis_title = ""

                raw_prod_ctx = world_ctx.get("production")
                prod_data: Dict[str, Any] = raw_prod_ctx if isinstance(raw_prod_ctx, dict) else {}
                w_bank = _WORLD_IDLE_BANTER_BY_SPEAKER.get(slot) or _WORLD_IDLE_BANTER_BANK
                idx = self._speaker_idle_cursor.get(sid, 0)
                self._speaker_idle_cursor[sid] = idx + 1
                _, template, mood, _ = w_bank[idx % len(w_bank)]
                return (
                    template.format(
                        name=name,
                        partners=partners,
                        followers=follower_count,
                        goal=follower_goal,
                        level=world_data.get("level", 1),
                        level_name=world_data.get("level_name", "破旧电饭煲工位"),
                        countdown=world_data.get("countdown_hhmmss", "04:00:00"),
                        code_pts=world_data.get("code_pts", 0),
                        compute_pts=world_data.get("compute_pts", 0),
                        known_viewers=world_data.get("total_known_viewers", 0),
                        stage_title=prod_data.get("stage_title", "互联网热点海"),
                        episode=prod_data.get("episode", "新企划筹备"),
                        progress_pct=prod_data.get("progress_pct", 25),
                    ),
                    mood,
                )

            bank = _IDLE_BANTER_BY_SPEAKER.get(slot) or _IDLE_BANTER_BANK
            idx = self._speaker_idle_cursor.get(sid, 0)
            self._speaker_idle_cursor[sid] = idx + 1
            _, template, mood, _ = bank[idx % len(bank)]
            return template.format(
                name=name,
                partners=partners,
                followers=follower_count,
                goal=follower_goal,
            ), mood

        if event.event_type == "system":
            if slot == "host_a":
                return (
                    f"大喜报！咱们成长进度涨到 {follower_count} 粉啦！离 {follower_goal} 粉目标又近一步，{name}原地转圈庆祝！",
                    "hype",
                )
            if slot == "host_c":
                return (
                    f"难得看到粉丝数往上跳，{follower_count} 粉记入台账，距离 {follower_goal} 粉达标还差口气，继续加油吧。",
                    "grateful",
                )
            return (
                f"耶耶耶涨粉啦！欢迎新朋友加入，{follower_count} 粉冲向 {follower_goal} 粉，{name}马上把庆功特效拉满！",
                "hype",
            )

        if event.event_type == "gift":
            gift = event.gift_name or "小礼物"
            count = max(1, event.gift_count)
            alias = event.user_alias or "热心观众"
            if world_ctx is not None:
                add_s = 300 * count
                if slot == "host_a":
                    return f"感谢{alias}投喂{gift}x{count}！电饭煲白米饭到账，工坊立刻续命+{add_s}秒！", "grateful"
                if slot == "host_c":
                    return (
                        f"收到{alias}投喂的{gift}x{count}，已给工坊供电续命+{add_s}秒并记入物资台账！",
                        "grateful",
                    )
                return f"哇谢谢{alias}送的{gift}x{count}！工坊直接续命+{add_s}秒，向{follower_goal}粉冲鸭！", "grateful"
            if slot == "host_a":
                return (
                    f"哇塞感谢{alias}投喂的{gift}乘{count}！机房算力续上了，{name}马上把新企划加满 60 帧特效！",
                    "grateful",
                )
            if slot == "host_c":
                return (
                    f"咳，多谢{alias}投喂的{gift}乘{count}，监制组已经记账入库，下期分镜预算充裕了。",
                    "grateful",
                )
            return (
                f"谢谢{alias}送出的{gift}乘{count}呀！这波排面直接拉满，{follower_goal} 粉庆典必须给你留个前排席位！",
                "grateful",
            )

        if event.event_type == "enter":
            alias = event.user_alias or "新小伙伴"
            if world_ctx is not None:
                if slot == "host_a":
                    return f"欢迎{alias}空降AI活工坊！发弹幕「开工」就能立刻生成你的像素小人一起干活！", "lively"
                if slot == "host_c":
                    return f"欢迎{alias}来到工坊，发「开工」认领工位，有好点子发「建议 内容」直通工作台。", "focused"
                return f"欢迎{alias}进来玩呀～发「开工」或「写代码」一起帮工坊升级冲刺 {follower_goal} 粉！", "lively"
            if slot == "host_a":
                return (
                    f"欢迎{alias}空降互动演播厅！快在弹幕扣 1 扣 2 扣 3 帮{name}和搭档投票决定下期剧本！",
                    "lively",
                )
            if slot == "host_c":
                return (
                    f"欢迎{alias}入座旁听席，右侧实时投票条已经开了，扣 1 扣 2 扣 3 投给你看好的下期主控吧。",
                    "focused",
                )
            return (
                f"欢迎{alias}进来围观～今天咱们现场共创冲击 {follower_goal} 粉，有脑洞直接发弹幕点单！",
                "lively",
            )

        # Viewer danmaku topic-aware comedic replies
        msg = event.text
        lowered = msg.lower().strip()
        stripped_token = lowered.strip("！!。. ~～")
        alias = event.user_alias or "这位观众"
        if world_ctx is not None:
            snippet = msg[:24]
            if stripped_token in ("a", "b", "c", "选a", "选b", "选c", "投a", "投b", "投c", "a方案", "b方案", "c方案"):
                choice = "A" if "a" in stripped_token else ("B" if "b" in stripped_token else "C")
                if slot == "host_a":
                    return (
                        f"{alias}果断把宝贵一票投给 {choice} 方案啦！{name}这就往热点海记上一笔，大家继续投 A/B/C！",
                        "hype",
                    )
                if slot == "host_c":
                    return (
                        f"{alias}投票给 {choice} 方案(+120s)，右侧监看屏票条已经刷新，最终胜出题材直接立项开做。",
                        "focused",
                    )
                return (
                    f"收到{alias}选的 {choice} 方案呀！好期待接下来把它拍成正片，其他人也快发 A/B/C 吧！",
                    "grateful",
                )
            if stripped_token in ("1", "来", "来了", "在") or any(
                k in lowered for k in ("开工", "打工", "加入", "打卡", "报到")
            ):
                if slot == "host_a":
                    return (
                        f"太好了{alias}进工坊报到啦！像素小人已上岗代码工位续命一百二十秒，再发「写代码」或「建议」继续玩！",
                        "hype",
                    )
                if slot == "host_c":
                    return (
                        f"欢迎{alias}加入工坊，工位已登记(+120s)，发「写代码」或「建议 你的想法」就能直接调度 Agent。",
                        "focused",
                    )
                return (
                    f"收到{alias}的数字1开工信号啦！专属像素小人上线施工中，发「建议 点子」还能现场改直播间哦！",
                    "grateful",
                )
            if any(k in lowered for k in ("写代码", "代码", "伐木", "施工", "建塔")):
                if slot == "host_a":
                    return f"{alias}冲进代码工位一起搬砖啦！代码值和建造经验双倍上涨，冲 Lv.4 塔！", "hype"
                if slot == "host_c":
                    return f"{alias}提交的代码工单已记账(+180s)，工坊升级进度条又往前推了一大截。", "focused"
                return f"哇谢谢{alias}帮忙写代码呀！赛博霓虹工坊又亮了一圈，顺便点个赞更好看哦！", "lively"
            if any(k in lowered for k in ("修bug", "抢修", "快跑")):
                if slot == "host_a":
                    return f"{alias}神兵天降抢修成功！工坊直接续命加满，这波救场{name}给你记头功！", "hype"
                if slot == "host_c":
                    return f"多亏{alias}及时发「修Bug」稳住算力机柜，算力条和倒计时都安全了。", "grateful"
                return f"{alias}救场太帅啦！警报解除，欢迎继续发「建议 内容」指挥我们改画面！", "grateful"
            if any(k in lowered for k in ("投喂", "加餐", "白米饭")):
                if slot == "host_a":
                    return f"{alias}太暖了！电饭煲白米饭加满三百秒续命，{name}干活更有力气啦！", "grateful"
                if slot == "host_c":
                    return f"收到{alias}的加餐补给(+300s)，电饭煲稳稳供电中。", "grateful"
                return f"谢谢{alias}的白米饭补给～电饭煲冒热气啦，工坊继续元气开工！", "grateful"
            if any(k in lowered for k in ("建议", "提案", "需求", "点子", "丑", "画面", "ui", "页面", "优化", "改")):
                if slot == "host_a":
                    return (
                        f"收到{alias}的建议「{snippet}」！工坊右侧和 Agent 工作台已经接单，马上照着改起来！",
                        "focused",
                    )
                if slot == "host_c":
                    return (
                        f"记录{alias}的改进意见「{snippet}」，后台工程队列优先处理，改完直接现场热更新展示。",
                        "focused",
                    )
                return (
                    f"谢谢{alias}提的「{snippet}」呀！我们最听观众劝了，发「建议 具体点子」立刻进工坊待办！",
                    "grateful",
                )
            if slot == "host_a":
                return (
                    f"收到{alias}的弹幕「{snippet}」！欢迎发「开工」「写代码」或「建议 你的点子」一起建工坊！",
                    "lively",
                )
            if slot == "host_c":
                return (
                    f"看到{alias}发来「{snippet}」，工坊实时收单中，发「建议 内容」就能让右侧工作台直接执行。",
                    "focused",
                )
            return (
                f"看到{alias}说「{snippet}」啦！喜欢工坊的话发「1」领像素小人，想怎么改随时发「建议」告诉我！",
                "lively",
            )

        if any(
            k in msg
            for k in ("剧本", "策划", "投票", "公投", "下期", "拍什么", "扣1", "扣2", "扣3", "投1", "投2", "投3")
        ):
            if slot == "host_a":
                return (
                    f"{alias}这一票{name}记进小本本啦！下期剧本一定安排高能反转，绝不让镜头无聊！",
                    "hype",
                )
            if slot == "host_c":
                return (
                    f"收到{alias}的投票意见，右侧实时票数已经刷新。谁赢下本场剧本公投，下期资源就优先批给谁。",
                    "focused",
                )
            return (
                f"{alias}太懂整活啦！下期剧本{name}亲自盯高明度分镜与节奏，这波搭配必出彩！",
                "smug",
            )

        if any(k in msg for k in ("封面", "明度", "4.9", "美工", "构图")):
            if slot == "host_b":
                return (
                    f"谢谢{alias}夸我的高明度封面！告别黑屏课件感，亮色主视觉才是点击率密码！",
                    "smug",
                )
            if slot == "host_c":
                return (
                    f"实话实说，{alias}眼光很准，高明度封面战绩确实稳，但剧情节奏也得同步跟上。",
                    "focused",
                )
            return (
                f"咳咳，{alias}别光夸画面呀，{name}写的高能钩子花字也给封面加了不少气势！",
                "teasing",
            )

        if any(k in msg for k in ("1000", "千粉", "粉丝", "预算", "经费", "里程碑")):
            if slot == "host_a":
                return (
                    f"回{alias}：现在 {follower_count} 粉只是起点，等咱们干到 {follower_goal} 粉，直接办一场加长特别篇！",
                    "hype",
                )
            if slot == "host_c":
                return (
                    f"{alias}说中关键了，预算吃紧加上 {follower_count} 粉起步确实考验人，只能靠硬实力冲到 {follower_goal} 粉。",
                    "focused",
                )
            return (
                f"{alias}别小看我们 {follower_count} 粉小号啦，现在点关注就是老观众，一起见证千粉里程碑！",
                "teasing",
            )

        if any(k in msg for k in ("切片", "60", "光流", "渲染", "剪辑", "补帧")):
            if slot == "host_a":
                return (
                    f"回{alias}：直播全程自动打高光点，下播秒出 60 到 90 秒 ffmpeg 切片方案，高效又省内存！",
                    "focused",
                )
            if slot == "host_c":
                return (
                    f"{alias}放心，高光记录器全程盯着呢，下播清完内存立刻把今晚名场面剪成短视频。",
                    "focused",
                )
            return (
                f"{alias}很专业嘛！刚才这段互动应该已经被高光追踪器标星了，下播就能精剪投稿！",
                "lively",
            )

        # General witty response echoing concise topic safely
        snippet = msg[:24]
        if slot == "host_a":
            return (
                f"收到{alias}的弹幕「{snippet}」！{name}觉得这脑洞超有梗，搭档们敢接招吗？",
                "lively",
            )
        if slot == "host_c":
            return (
                f"看到{alias}说「{snippet}」了，监制席给这个脑洞打 9.5 分，顺手扣 1 扣 2 扣 3 参与今晚公投吧。",
                "teasing",
            )
        return (
            f"看到{alias}说「{snippet}」啦！这波点子直接入选今日精选，咱们马上现场即兴演一段！",
            "teasing",
        )


class OpenAICompatibleResponder:
    """Async OpenAI-compatible chat responder via `httpx` with automatic offline fallback."""

    def __init__(
        self,
        *,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        timeout_sec: float = 12.0,
        max_calls: Optional[int] = None,
        idle_call_interval_sec: float = 0.0,
        fallback: Optional[OfflineBanterResponder] = None,
        http_client: Optional[httpx.AsyncClient] = None,
        world_context_provider: Optional[Callable[[], Dict[str, Any]]] = None,
    ) -> None:
        resolved_key = (
            api_key
            if api_key is not None
            else (os.getenv("LIVE_LLM_API_KEY") or os.getenv("DEEPSEEK_API_KEY") or os.getenv("OPENAI_API_KEY") or "")
        )
        self._api_key = resolved_key.strip()
        self.base_url = (
            base_url or os.getenv("LIVE_LLM_BASE_URL") or os.getenv("DEEPSEEK_BASE_URL") or DEFAULT_LLM_BASE_URL
        ).rstrip("/")
        self.model = (model or os.getenv("LIVE_LLM_MODEL") or DEFAULT_LLM_MODEL).strip()
        self.timeout_sec = timeout_sec
        self.max_calls: Optional[int] = None if max_calls is None else max(0, int(max_calls))
        self.idle_call_interval_sec: float = max(0.0, float(idle_call_interval_sec))
        self._last_idle_llm_ts: float = 0.0
        self._last_commented_stage_seq: int = -1
        self.calls_made: int = 0
        self.world_context_provider = world_context_provider
        self.fallback = fallback or OfflineBanterResponder(world_context_provider=world_context_provider)
        if self.fallback.world_context_provider is None and world_context_provider is not None:
            self.fallback.world_context_provider = world_context_provider
        self._external_client = http_client

    @property
    def has_api_key(self) -> bool:
        return bool(self._api_key)

    @property
    def backend_name(self) -> str:
        return "openai_compatible" if self.has_api_key else self.fallback.backend_name

    def __repr__(self) -> str:
        return (
            f"OpenAICompatibleResponder(base_url={self.base_url!r}, "
            f"model={self.model!r}, configured={self.has_api_key})"
        )

    def _safe_world_state(self) -> Optional[Dict[str, Any]]:
        if self.world_context_provider is None:
            return None
        try:
            ctx = self.world_context_provider()
            return ctx if isinstance(ctx, dict) else None
        except Exception:
            return None

    async def generate_line(
        self,
        *,
        speaker: PersonaProfile,
        event: Optional[DanmakuEvent],
        history: Sequence[PersonaTurn],
        follower_count: int,
        follower_goal: int,
        idle_step: int,
    ) -> Tuple[str, str]:
        if not self.has_api_key or (self.max_calls is not None and self.calls_made >= self.max_calls):
            return await self.fallback.generate_line(
                speaker=speaker,
                event=event,
                history=history,
                follower_count=follower_count,
                follower_goal=follower_goal,
                idle_step=idle_step,
            )

        world_ctx = self._safe_world_state()
        prod_ctx = (
            world_ctx.get("production")
            if isinstance(world_ctx, dict) and isinstance(world_ctx.get("production"), dict)
            else {}
        )
        cur_stage_seq = int(prod_ctx.get("stage_change_seq", 0)) if prod_ctx else 0
        if event is None and self.idle_call_interval_sec > 0.0:
            now_mono = time.monotonic()
            stage_changed = cur_stage_seq != self._last_commented_stage_seq
            if (
                not stage_changed
                and self._last_idle_llm_ts > 0.0
                and (now_mono - self._last_idle_llm_ts) < self.idle_call_interval_sec
            ):
                return await self.fallback.generate_line(
                    speaker=speaker,
                    event=event,
                    history=history,
                    follower_count=follower_count,
                    follower_goal=follower_goal,
                    idle_step=idle_step,
                )

        world_summary = format_world_context_summary(world_ctx) if world_ctx is not None else ""
        sys_content = speaker.system_prompt
        if world_summary:
            sys_content += (
                "\n当前已进入「AI 全自动做下期视频 · 幕后实况解说」世界模式！你会看着实时地图里角色在【互联网热点海 / 角色抓捕屋 / 可灵炼丹房 / 剪辑放映厅】穿梭，"
                "以及右侧监看屏正在做的真实视频筹备/画面/代码/A-B-C题材投票。"
                "请像机智幽默的幕后解说员一样，具体锐评、吐槽或讲解后台Agent此刻正在推进的制片步骤与屏幕画面，引导观众发 A/B/C 选下期题材、发「1」领小人或发「建议 内容」改剧情；"
                "紧扣当前画面与实时话题，禁止任何@或隐私信息（55字内）。"
            )

        messages: List[Dict[str, str]] = [{"role": "system", "content": sys_content}]
        for prev in history[-6:]:
            role = "assistant" if prev.speaker_id == speaker.speaker_id else "user"
            messages.append({"role": role, "content": f"{prev.speaker_name}：{prev.text}"})

        if world_summary:
            if event is None:
                user_prompt = (
                    f"粉丝进度 {follower_count}/{follower_goal}。\n"
                    f"实时制片与工坊快照：{world_summary}\n"
                    "当前暂无新弹幕。请结合上方【当前制片阶段】【实时画面】【进度说明】或【题材投票】直接解说吐槽一句，别只念数字（55字内，不带@）。"
                )
                default_mood = "lively"
            elif event.event_type == "system":
                user_prompt = (
                    f"实时工坊快照：{world_summary}\n"
                    f"直播间触发喜报：{event.text}\n请用你的角色人设热烈播报一句（55字内，不带@）。"
                )
                default_mood = "hype"
            elif event.event_type == "gift":
                user_prompt = (
                    f"实时工坊快照：{world_summary}\n"
                    f"观众「{event.user_alias}」刚在工坊投喂了 {event.gift_name} x{event.gift_count}（给工坊加了白米饭和续命时间），请热情致谢一句（55字内，不带@）。"
                )
                default_mood = "grateful"
            elif event.event_type == "enter":
                user_prompt = (
                    f"实时工坊快照：{world_summary}\n"
                    f"新观众「{event.user_alias}」刚进活工坊，请简短欢迎并引导发「开工」生成自己的像素小人或发「建议 内容」点单（55字内，不带@）。"
                )
                default_mood = "lively"
            else:
                user_prompt = (
                    f"实时工坊快照：{world_summary}\n"
                    f"观众「{event.user_alias}」发弹幕说：{event.text}\n"
                    "请结合工坊当前工作台状态和你的角色人设即时回应一句（55字内，不带@）。"
                )
                default_mood = "teasing"
        else:
            if event is None:
                user_prompt = (
                    f"当前账号进度 {follower_count}/{follower_goal} 粉，直播间暂无新弹幕。"
                    "请自然接上搭档的话题，继续围绕精彩剧情脑洞、高完成度创作或弹幕扣 1/2/3 公投互动一句（55字内）。"
                )
                default_mood = "lively"
            elif event.event_type == "system":
                user_prompt = f"直播间刚刚触发喜报：{event.text}\n请用你的角色人设热烈庆贺一句（55字内）。"
                default_mood = "hype"
            elif event.event_type == "gift":
                user_prompt = f"观众「{event.user_alias}」刚刚送出了 {event.gift_name} x{event.gift_count}，请热情幽默地致谢一句。"
                default_mood = "grateful"
            elif event.event_type == "enter":
                user_prompt = f"新观众「{event.user_alias}」刚进入直播间，请简短欢迎并引导参与扣 1/2/3 弹幕公投。"
                default_mood = "lively"
            else:
                user_prompt = f"观众「{event.user_alias}」发弹幕说：{event.text}\n请用你的角色人设回应一句（55字内）。"
                default_mood = "teasing"

        messages.append({"role": "user", "content": user_prompt})
        url = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        body = {
            "model": self.model,
            "messages": messages,
            "max_tokens": 110,
            "temperature": 0.85,
        }

        try:
            self.calls_made += 1
            if event is None:
                self._last_idle_llm_ts = time.monotonic()
                self._last_commented_stage_seq = cur_stage_seq
            if self._external_client is not None:
                resp = await self._external_client.post(url, headers=headers, json=body, timeout=self.timeout_sec)
            else:
                async with httpx.AsyncClient(timeout=self.timeout_sec) as client:
                    resp = await client.post(url, headers=headers, json=body)
            resp.raise_for_status()
            data = resp.json()
            content = str(data["choices"][0]["message"]["content"]).strip()
            if content:
                return content, default_mood
        except Exception as exc:
            # Never log headers/API key
            logger.warning("LLM responder unavailable (%s); falling back to offline dialogue bank", type(exc).__name__)

        return await self.fallback.generate_line(
            speaker=speaker,
            event=event,
            history=history,
            follower_count=follower_count,
            follower_goal=follower_goal,
            idle_step=idle_step,
        )


class DualAILiveDirector:
    """Orchestrates priority-queued viewer interaction, live danmaku polling, and Multi-AI banter."""

    def __init__(
        self,
        *,
        safety_guard: Optional[LiveComplianceGuard] = None,
        responder: Optional[DialogueResponder] = None,
        highlight_tracker: Optional[HighlightTracker] = None,
        follower_count: int = 15,
        follower_goal: int = 1000,
        burst_threshold: int = 4,
        burst_window_sec: float = 10.0,
        cast: Optional[Sequence[SpeakerId]] = None,
        poll_topic: Optional[str] = None,
        poll_options: Optional[Sequence[str]] = None,
        celebration_duration_sec: float = 12.0,
        world_context_provider: Optional[Callable[[], Dict[str, Any]]] = None,
        personas: Optional[Mapping[SpeakerId, PersonaProfile]] = None,
        studio_pack: Optional[Union[StudioPack, str, Path]] = None,
    ) -> None:
        pack = studio_pack if isinstance(studio_pack, StudioPack) else load_studio_pack(studio_pack)
        loaded_personas = dict(personas) if personas is not None else load_live_personas(pack)
        self.personas: Dict[SpeakerId, PersonaProfile] = loaded_personas if loaded_personas else dict(PERSONAS)

        raw_deflections = pack.live_cast.get("deflections")
        deflection_map = dict(raw_deflections) if isinstance(raw_deflections, Mapping) else None
        self.safety_guard = safety_guard or LiveComplianceGuard(deflections=deflection_map)

        raw_default_cast = pack.live_cast.get("default_cast")
        if cast is not None:
            requested_cast = list(cast)
        elif isinstance(raw_default_cast, (list, tuple)) and raw_default_cast:
            requested_cast = [str(s) for s in raw_default_cast]
        elif self.personas != PERSONAS:
            requested_cast = list(self.personas.keys())[:3]
        else:
            requested_cast = list(TRIO_CAST)

        normalized_cast: List[SpeakerId] = []
        for sid in requested_cast:
            if sid in self.personas and sid not in normalized_cast:
                normalized_cast.append(sid)
        if not normalized_cast:
            normalized_cast = list(self.personas.keys())[:3]
        self.cast: Tuple[SpeakerId, ...] = tuple(normalized_cast) if normalized_cast else TRIO_CAST

        if responder is not None:
            self.responder = responder
        else:
            self.responder = OpenAICompatibleResponder(
                fallback=OfflineBanterResponder(world_context_provider=world_context_provider, cast=self.cast),
                world_context_provider=world_context_provider,
            )

        if highlight_tracker is not None:
            self.highlight_tracker = highlight_tracker
            if self.highlight_tracker._personas == PERSONAS and self.personas != PERSONAS:
                self.highlight_tracker._personas = dict(self.personas)
        else:
            self.highlight_tracker = HighlightTracker(personas=self.personas)

        self.follower_count = max(0, follower_count)
        self.follower_goal = max(1, follower_goal)
        self.burst_threshold = max(2, burst_threshold)
        self.burst_window_sec = max(1.0, burst_window_sec)

        resolved_topic = (
            poll_topic if poll_topic is not None else str(pack.live_cast.get("poll_topic") or "")
        ) or DEFAULT_POLL_TOPIC
        raw_pack_opts = pack.live_cast.get("poll_options")
        if poll_options is not None:
            resolved_options: Sequence[str] = poll_options
        elif isinstance(raw_pack_opts, (list, tuple)) and 2 <= len(raw_pack_opts) <= 3:
            resolved_options = [str(x) for x in raw_pack_opts]
        elif self.personas != PERSONAS and len(self.cast) >= 2:
            resolved_options = [self.personas[sid].short_name for sid in self.cast[:3]]
        else:
            resolved_options = DEFAULT_POLL_OPTIONS

        self.poll = LivePollState(topic=resolved_topic, options=resolved_options)
        self.celebration_duration_sec: float = max(1.0, float(celebration_duration_sec))
        self._celebration_text: str = ""
        self._celebration_until: float = 0.0

        self._queue: asyncio.PriorityQueue[Tuple[int, int, DanmakuEvent]] = asyncio.PriorityQueue()
        self._agent_speech_queue: Deque[Tuple[SpeakerId, str, str]] = deque(maxlen=16)
        self._queue_seq = 0
        self._turn_counter = 0
        self._idle_step = 0
        self._last_speaker: SpeakerId = self.cast[-1]  # So first turn starts with cast[0]
        self.history: Deque[PersonaTurn] = deque(maxlen=16)
        self.recent_danmaku: Deque[Dict[str, Any]] = deque(maxlen=30)
        self._danmaku_window: Deque[float] = deque(maxlen=64)
        self._last_burst_ts: float = 0.0

        self.danmaku_count = 0
        self.gift_count = 0

    @property
    def total_turns_emitted(self) -> int:
        return self._turn_counter

    def notify_follower_count(self, new_count: int, *, now: Optional[float] = None) -> Optional[str]:
        """Update follower count; when followers increase, activate celebration banner & queue high-priority turn."""
        clean_count = max(0, int(new_count))
        if clean_count <= self.follower_count:
            self.follower_count = clean_count
            return None

        delta = clean_count - self.follower_count
        self.follower_count = clean_count
        ts = time.time() if now is None else float(now)

        banner = f"涨粉喜报！新添 +{delta} 位小伙伴，冲千粉进度 {self.follower_count:,} / {self.follower_goal:,} 粉！"
        self._celebration_text = banner
        self._celebration_until = ts + self.celebration_duration_sec

        celebration_event = DanmakuEvent(
            event_type="system",
            user_alias="冲粉喜报",
            text=banner,
            timestamp=ts,
        )
        self.recent_danmaku.append(celebration_event.model_dump())
        self._queue_seq += 1
        self._queue.put_nowait((PRIORITY_SYSTEM, self._queue_seq, celebration_event))
        return banner

    def get_active_celebration(self, *, now: Optional[float] = None) -> str:
        """Return active celebration banner text while within its expiry timestamp, else empty string."""
        if not self._celebration_text:
            return ""
        ts = time.time() if now is None else float(now)
        if ts > self._celebration_until:
            return ""
        return self._celebration_text

    def celebration_remaining_sec(self, *, now: Optional[float] = None) -> float:
        """Return remaining seconds for the active celebration banner (`0.0` when expired)."""
        if not self._celebration_text:
            return 0.0
        ts = time.time() if now is None else float(now)
        return max(0.0, round(self._celebration_until - ts, 2))

    def _priority_for_event(self, event: DanmakuEvent) -> int:
        if event.event_type == "gift":
            return PRIORITY_GIFT
        if event.event_type == "system":
            return PRIORITY_SYSTEM
        if event.event_type == "danmaku":
            return PRIORITY_DANMAKU
        if event.event_type == "enter":
            return PRIORITY_ENTER
        return PRIORITY_IDLE

    def _select_speaker(self, event: Optional[DanmakuEvent]) -> SpeakerId:
        if event is not None and event.text:
            lowered = event.text.lower()
            hits: List[SpeakerId] = []
            for sid in self.cast:
                profile = self.personas.get(sid)
                if profile is None:
                    continue
                tokens = {
                    sid.lower(),
                    profile.short_name.lower(),
                    profile.display_name.lower(),
                    *(alias.lower() for alias in profile.aliases),
                }
                if any(tok and tok in lowered for tok in tokens):
                    hits.append(sid)
            if len(hits) == 1:
                return hits[0]

        if len(self.cast) == 1:
            return self.cast[0]
        if self._last_speaker in self.cast:
            next_idx = (self.cast.index(self._last_speaker) + 1) % len(self.cast)
            return self.cast[next_idx]
        return self.cast[0]

    def enqueue_event(self, event: DanmakuEvent) -> Optional[DanmakuEvent]:
        """Sanitize and push an event into the priority queue; returns sanitized event or None if blocked."""
        safe_alias = self.safety_guard.sanitize_alias(event.user_alias)

        if event.event_type == "danmaku":
            decision = self.safety_guard.sanitize_danmaku(event.text)
            if not decision.allowed:
                return None
            sanitized = event.model_copy(update={"user_alias": safe_alias, "text": decision.cleaned_text})
            self.danmaku_count += 1
            self._danmaku_window.append(sanitized.timestamp)
            self.poll.record_vote(safe_alias, decision.cleaned_text, now=sanitized.timestamp)
        elif event.event_type == "gift":
            gift_decision = self.safety_guard.sanitize_danmaku(event.gift_name or "小心心")
            safe_gift = gift_decision.cleaned_text if gift_decision.allowed else "神秘礼物"
            count = max(1, event.gift_count)
            sanitized = event.model_copy(
                update={
                    "user_alias": safe_alias,
                    "gift_name": safe_gift,
                    "gift_count": count,
                    "text": f"投喂了 {safe_gift} x{count}",
                }
            )
            self.gift_count += count
        else:
            decision = self.safety_guard.sanitize_danmaku(event.text or "进入了直播间")
            safe_text = decision.cleaned_text if decision.allowed else "进入了直播间"
            sanitized = event.model_copy(update={"user_alias": safe_alias, "text": safe_text})

        self.recent_danmaku.append(sanitized.model_dump())
        self._queue_seq += 1
        self._queue.put_nowait((self._priority_for_event(sanitized), self._queue_seq, sanitized))
        return sanitized

    def pending_count(self) -> int:
        return self._queue.qsize()

    def _detect_danmaku_burst(self, now: float) -> bool:
        cutoff = now - self.burst_window_sec
        while self._danmaku_window and self._danmaku_window[0] < cutoff:
            self._danmaku_window.popleft()
        if len(self._danmaku_window) >= self.burst_threshold and (now - self._last_burst_ts) >= self.burst_window_sec:
            self._last_burst_ts = now
            return True
        return False

    def _classify_highlight(
        self,
        *,
        event: Optional[DanmakuEvent],
        text: str,
        mood: str,
        now: float,
    ) -> Optional[Tuple[HighlightCategory, float]]:
        if event is not None and event.event_type == "gift":
            return "gift_reaction", 0.95
        if event is not None and event.event_type == "system" and "涨粉" in (event.text or ""):
            return "follower_milestone", 0.94
        if self.poll.consume_surge(now=now):
            return "danmaku_burst", 0.93
        if self._detect_danmaku_burst(now):
            return "danmaku_burst", 0.92
        combined = f"{event.text if event else ''} {text}"
        if any(k in combined for k in ("剧本", "投票", "公投", "策划", "下期", "分镜", "主控")):
            return "script_pitch", 0.86
        if mood in ("smug", "teasing", "shocked") or any(
            k in combined for k in ("拔你网线", "破防", "不服", "互怼", "斗嘴", "吐槽", "反击")
        ):
            return "roast_battle", 0.84
        return None

    async def process_event(self, event: Optional[DanmakuEvent]) -> PersonaTurn:
        """Produce one safe `PersonaTurn` for a specific event (or an idle turn if `event is None`)."""
        speaker_id = self._select_speaker(event)
        speaker = self.personas[speaker_id]
        now = time.time()

        # Defense-in-depth: validate even directly-supplied events
        if event is not None and event.event_type == "danmaku":
            in_check = self.safety_guard.sanitize_danmaku(event.text, persona=speaker_id)
            if not in_check.allowed:
                self._turn_counter += 1
                self._last_speaker = speaker_id
                turn = PersonaTurn(
                    turn_id=self._turn_counter,
                    speaker_id=speaker_id,
                    speaker_name=speaker.display_name,
                    text=in_check.deflection,
                    mood="focused",
                    trigger_type="danmaku",
                    trigger_user="系统护栏",
                    trigger_text="",
                    timestamp=now,
                    safety_deflected=True,
                )
                self.history.append(turn)
                return turn
            event = event.model_copy(
                update={
                    "user_alias": self.safety_guard.sanitize_alias(event.user_alias),
                    "text": in_check.cleaned_text,
                }
            )

        idle_idx = self._idle_step
        if event is None:
            self._idle_step += 1

        raw_text, mood = await self.responder.generate_line(
            speaker=speaker,
            event=event,
            history=tuple(self.history),
            follower_count=self.follower_count,
            follower_goal=self.follower_goal,
            idle_step=idle_idx,
        )

        out_check = self.safety_guard.filter_output(raw_text, persona=speaker_id)
        final_text = out_check.cleaned_text
        safety_deflected = not out_check.allowed

        highlight_hit = (
            None
            if safety_deflected
            else self._classify_highlight(
                event=event,
                text=final_text,
                mood=mood,
                now=now,
            )
        )
        highlight_category = ""
        if highlight_hit is not None:
            cat, score = highlight_hit
            highlight_category = cat
            self.highlight_tracker.record(
                category=cat,
                speaker_id=speaker_id,
                summary=f"{speaker.short_name}: {final_text}",
                score=score,
                timestamp=now,
            )

        self._turn_counter += 1
        self._last_speaker = speaker_id
        trigger_type: TriggerType = event.event_type if event is not None else "idle"
        turn = PersonaTurn(
            turn_id=self._turn_counter,
            speaker_id=speaker_id,
            speaker_name=speaker.display_name,
            text=final_text,
            mood=mood,
            trigger_type=trigger_type,
            trigger_user=event.user_alias if event is not None else "",
            trigger_text=event.text if event is not None else "",
            timestamp=now,
            safety_deflected=safety_deflected,
            is_highlight=highlight_hit is not None,
            highlight_category=highlight_category,
        )
        self.history.append(turn)
        return turn

    def enqueue_agent_speech(self, speaker_id: SpeakerId, text: str, mood: str = "lively") -> bool:
        """Validate and queue a high-priority spoken line injected live by the controlling Agent."""
        if speaker_id not in self.personas:
            return False
        raw = str(text or "").replace("@", "").strip()
        if not raw:
            return False
        check = self.safety_guard.filter_output(raw, persona=speaker_id)
        if not check.allowed:
            return False
        self._agent_speech_queue.append((speaker_id, check.cleaned_text, str(mood or "lively")[:24]))
        return True

    async def next_turn(self, *, wait_timeout: float = 0.0) -> PersonaTurn:
        """Pop highest-priority live Agent speech, queued viewer events, or emit idle banter."""
        if self._agent_speech_queue:
            speaker_id, speech_text, mood = self._agent_speech_queue.popleft()
            speaker = self.personas[speaker_id]
            now = time.time()
            self.highlight_tracker.record(
                category="script_pitch",
                speaker_id=speaker_id,
                summary=f"{speaker.short_name}: {speech_text}",
                score=0.90,
                timestamp=now,
            )
            self._turn_counter += 1
            self._last_speaker = speaker_id
            turn = PersonaTurn(
                turn_id=self._turn_counter,
                speaker_id=speaker_id,
                speaker_name=speaker.display_name,
                text=speech_text,
                mood=mood,
                trigger_type="system",
                trigger_user="Agent工作台",
                trigger_text=speech_text[:48],
                timestamp=now,
                safety_deflected=False,
                is_highlight=True,
                highlight_category="script_pitch",
            )
            self.history.append(turn)
            return turn

        event: Optional[DanmakuEvent] = None
        if not self._queue.empty():
            _, _, event = self._queue.get_nowait()
        elif wait_timeout > 0:
            try:
                _, _, event = await asyncio.wait_for(self._queue.get(), timeout=wait_timeout)
            except asyncio.TimeoutError:
                event = None
        return await self.process_event(event)
