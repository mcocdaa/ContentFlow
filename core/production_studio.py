"""Genre-agnostic production engine: SeriesBible, StoryboardPlan, ShotCache & Budget Estimator.

Supports arbitrary content tracks (`photoreal_drama`, `anime_series`, `motion_tool_demo`,
`documentary`, `music_variety`, `hybrid`) with:
- Persistent `SeriesBible` character/location visual locks across episodes
- `ShotCache` keyed on SHA-256 of visual/prompt/backend specs for single-shot recomputation
- Upfront CNY cost estimation across configured or catalog backends
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import hashlib
import json
from pathlib import Path
import shutil
from typing import Any, Dict, List, Optional, Tuple

from core.cheap_video_providers import estimate_clip_cost_cny
from core.video_api_router import TIER_PROVIDER_PRIORITY, VideoApiRouter

PRODUCTION_MODES: Tuple[str, ...] = (
    "photoreal_drama",
    "anime_series",
    "motion_tool_demo",
    "documentary",
    "music_variety",
    "hybrid",
)

LOCAL_ZERO_COST_SHOT_TYPES: frozenset[str] = frozenset({"motion_card", "screen_capture", "still_ken_burns"})

_CATALOG_PLANNING_DEFAULTS: Dict[str, Tuple[str, str]] = {
    "free": ("zhipu_cogvideo", "cogvideox-flash"),
    "economy": ("dashscope_wan", "wan2.6-i2v-flash"),
    "cheapest": ("zhipu_cogvideo", "cogvideox-flash"),
    "balanced": ("vidu", "viduq3-turbo"),
    "flagship": ("kling_ai", "kling-video-v4_0"),
}


@dataclass
class CharacterAsset:
    """Reusable cast member specification locked across episodes."""

    char_id: str
    name: str
    appearance_lock: str
    ref_images: List[str] = field(default_factory=list)
    voice_provider: str = "edge_tts"
    voice_id: str = "zh-CN-YunxiNeural"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> CharacterAsset:
        return cls(
            char_id=str(data["char_id"]),
            name=str(data["name"]),
            appearance_lock=str(data.get("appearance_lock") or ""),
            ref_images=[str(x) for x in (data.get("ref_images") or [])],
            voice_provider=str(data.get("voice_provider") or "edge_tts"),
            voice_id=str(data.get("voice_id") or "zh-CN-YunxiNeural"),
        )


@dataclass
class LocationSet:
    """Recurring stage / filming location anchor to lock lighting and background geometry."""

    loc_id: str
    name: str
    lighting_lock: str
    ref_image: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> LocationSet:
        ref = data.get("ref_image")
        return cls(
            loc_id=str(data["loc_id"]),
            name=str(data["name"]),
            lighting_lock=str(data.get("lighting_lock") or ""),
            ref_image=str(ref) if ref else None,
        )


@dataclass
class PacingProfile:
    """Target shot cadence and subtitle typography profile for a series."""

    min_shot_sec: float = 2.5
    target_shot_sec: float = 5.0
    max_shot_sec: float = 10.0
    subtitle_style: str = "clean_cinema_bottom"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]]) -> PacingProfile:
        raw = data or {}
        return cls(
            min_shot_sec=float(raw.get("min_shot_sec", 2.5)),
            target_shot_sec=float(raw.get("target_shot_sec", 5.0)),
            max_shot_sec=float(raw.get("max_shot_sec", 10.0)),
            subtitle_style=str(raw.get("subtitle_style") or "clean_cinema_bottom"),
        )


@dataclass
class SeriesBible:
    """Multi-episode canon locking visual style, recurring cast, fixed sets, and pacing."""

    series_id: str
    title: str
    production_mode: str = "photoreal_drama"
    visual_style_prompt: str = ""
    negative_prompt: str = "deformed hands, extra fingers, text artifacts, low resolution"
    aspect_ratio: str = "16:9"
    pacing: PacingProfile = field(default_factory=PacingProfile)
    characters: List[CharacterAsset] = field(default_factory=list)
    locations: List[LocationSet] = field(default_factory=list)
    credits_template: str = ""

    def __post_init__(self) -> None:
        if self.production_mode not in PRODUCTION_MODES:
            raise ValueError(
                f"Unsupported production_mode '{self.production_mode}'. Expected one of: {', '.join(PRODUCTION_MODES)}"
            )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "series_id": self.series_id,
            "title": self.title,
            "production_mode": self.production_mode,
            "visual_style_prompt": self.visual_style_prompt,
            "negative_prompt": self.negative_prompt,
            "aspect_ratio": self.aspect_ratio,
            "pacing": self.pacing.to_dict(),
            "characters": [c.to_dict() for c in self.characters],
            "locations": [loc.to_dict() for loc in self.locations],
            "credits_template": self.credits_template,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> SeriesBible:
        return cls(
            series_id=str(data["series_id"]),
            title=str(data["title"]),
            production_mode=str(data.get("production_mode") or "photoreal_drama"),
            visual_style_prompt=str(data.get("visual_style_prompt") or ""),
            negative_prompt=str(data.get("negative_prompt") or ""),
            aspect_ratio=str(data.get("aspect_ratio") or "16:9"),
            pacing=PacingProfile.from_dict(data.get("pacing")),
            characters=[CharacterAsset.from_dict(c) for c in (data.get("characters") or [])],
            locations=[LocationSet.from_dict(loc) for loc in (data.get("locations") or [])],
            credits_template=str(data.get("credits_template") or ""),
        )

    def save(self, path: Path | str) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        return target

    @classmethod
    def load(cls, path: Path | str) -> SeriesBible:
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


@dataclass
class ShotSpec:
    """Single storyboard shot specification supporting both AI video and zero-cost local renders."""

    shot_id: str
    scene_id: str
    shot_type: str = "i2v"
    duration_sec: float = 5.0
    prompt: str = ""
    location_id: Optional[str] = None
    character_ids: List[str] = field(default_factory=list)
    first_frame_path: Optional[str] = None
    last_frame_path: Optional[str] = None
    budget_tier: str = "economy"
    preferred_provider: Optional[str] = None
    preferred_model: Optional[str] = None
    resolution: str = "720p"
    off_peak: bool = True
    with_audio: bool = False
    dialogue_lines: List[Dict[str, str]] = field(default_factory=list)
    ambient_sfx: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> ShotSpec:
        return cls(
            shot_id=str(data["shot_id"]),
            scene_id=str(data.get("scene_id") or "scene_1"),
            shot_type=str(data.get("shot_type") or "i2v"),
            duration_sec=float(data.get("duration_sec", 5.0)),
            prompt=str(data.get("prompt") or ""),
            location_id=str(data["location_id"]) if data.get("location_id") else None,
            character_ids=[str(c) for c in (data.get("character_ids") or [])],
            first_frame_path=str(data["first_frame_path"]) if data.get("first_frame_path") else None,
            last_frame_path=str(data["last_frame_path"]) if data.get("last_frame_path") else None,
            budget_tier=str(data.get("budget_tier") or "economy"),
            preferred_provider=str(data["preferred_provider"]) if data.get("preferred_provider") else None,
            preferred_model=str(data["preferred_model"]) if data.get("preferred_model") else None,
            resolution=str(data.get("resolution") or "720p"),
            off_peak=bool(data.get("off_peak", True)),
            with_audio=bool(data.get("with_audio", False)),
            dialogue_lines=[dict(x) for x in (data.get("dialogue_lines") or [])],
            ambient_sfx=str(data.get("ambient_sfx") or ""),
        )


@dataclass
class StoryboardPlan:
    """Ordered episode storyboard tying shots to a `SeriesBible`."""

    episode_id: str
    series_id: str
    title: str
    shots: List[ShotSpec] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "episode_id": self.episode_id,
            "series_id": self.series_id,
            "title": self.title,
            "shots": [s.to_dict() for s in self.shots],
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> StoryboardPlan:
        return cls(
            episode_id=str(data["episode_id"]),
            series_id=str(data.get("series_id") or ""),
            title=str(data.get("title") or data["episode_id"]),
            shots=[ShotSpec.from_dict(s) for s in (data.get("shots") or [])],
        )

    def save(self, path: Path | str) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        return target

    @classmethod
    def load(cls, path: Path | str) -> StoryboardPlan:
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def resolve_shot_backend(
    shot: ShotSpec,
    router: Optional[VideoApiRouter] = None,
) -> Tuple[str, str, bool]:
    """Resolves `(provider, model, is_catalog_default)` for a single shot."""
    if shot.shot_type in LOCAL_ZERO_COST_SHOT_TYPES:
        return "local_zero_cost", "motion_card_ffmpeg", False

    if shot.preferred_provider:
        prov = shot.preferred_provider
        mod = shot.preferred_model
        if not mod:
            for tier_entries in TIER_PROVIDER_PRIORITY.values():
                for candidate_prov, candidate_mod in tier_entries:
                    if candidate_prov == prov:
                        mod = candidate_mod
                        break
                if mod:
                    break
        return prov, (mod or ""), False

    if router is not None:
        prov, mod = router.select_provider_for_tier(shot.budget_tier)
        if prov != "local_simulator":
            return prov, (shot.preferred_model or mod), False

    tier_key = str(shot.budget_tier or "economy").strip().lower()
    cat_prov, cat_mod = _CATALOG_PLANNING_DEFAULTS.get(tier_key, ("dashscope_wan", "wan2.6-i2v-flash"))
    return cat_prov, (shot.preferred_model or cat_mod), True


def _file_digest_if_exists(raw_path: Optional[str]) -> Optional[str]:
    if not raw_path:
        return None
    p = Path(raw_path)
    if p.exists() and p.is_file():
        return hashlib.sha256(p.read_bytes()).hexdigest()[:16]
    return raw_path


class ShotCache:
    """Content-addressed shot clip cache enabling single-shot recomputation without invalidating unchanged scenes."""

    def __init__(self, cache_dir: Path | str) -> None:
        self.cache_dir = Path(cache_dir)

    def compute_shot_key(
        self,
        bible: SeriesBible,
        shot: ShotSpec,
        provider: str,
        model: str,
    ) -> str:
        """Computes a deterministic 32-char hex SHA-256 prefix for one rendered shot."""
        char_map = {c.char_id: c for c in bible.characters}
        loc_map = {loc.loc_id: loc for loc in bible.locations}
        locked_chars = [
            {
                "char_id": cid,
                "appearance_lock": char_map[cid].appearance_lock if cid in char_map else "",
                "ref_images": char_map[cid].ref_images if cid in char_map else [],
            }
            for cid in shot.character_ids
        ]
        locked_loc = (
            {
                "loc_id": shot.location_id,
                "lighting_lock": loc_map[shot.location_id].lighting_lock,
                "ref_image": loc_map[shot.location_id].ref_image,
            }
            if shot.location_id and shot.location_id in loc_map
            else None
        )
        fingerprint = {
            "series_id": bible.series_id,
            "production_mode": bible.production_mode,
            "visual_style_prompt": bible.visual_style_prompt,
            "negative_prompt": bible.negative_prompt,
            "aspect_ratio": bible.aspect_ratio,
            "shot": {
                "shot_id": shot.shot_id,
                "scene_id": shot.scene_id,
                "shot_type": shot.shot_type,
                "duration_sec": shot.duration_sec,
                "prompt": shot.prompt,
                "resolution": shot.resolution,
                "off_peak": shot.off_peak,
                "with_audio": shot.with_audio,
                "first_frame": _file_digest_if_exists(shot.first_frame_path),
                "last_frame": _file_digest_if_exists(shot.last_frame_path),
                "dialogue_lines": shot.dialogue_lines,
                "ambient_sfx": shot.ambient_sfx,
            },
            "locked_chars": locked_chars,
            "locked_loc": locked_loc,
            "backend": {"provider": provider, "model": model},
        }
        canonical = json.dumps(fingerprint, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:32]

    def _clip_path(self, shot_key: str) -> Path:
        return self.cache_dir / f"{shot_key}.mp4"

    def _meta_path(self, shot_key: str) -> Path:
        return self.cache_dir / f"{shot_key}.json"

    def lookup(self, shot_key: str) -> Optional[Path]:
        """Returns cached clip path if present and non-empty."""
        clip = self._clip_path(shot_key)
        if clip.exists() and clip.is_file() and clip.stat().st_size > 0:
            return clip
        return None

    def store(self, shot_key: str, clip_path: Path | str, metadata: Optional[Dict[str, Any]] = None) -> Path:
        """Copies a rendered shot clip into the cache alongside optional JSON metadata."""
        src = Path(clip_path)
        if not src.exists():
            raise FileNotFoundError(f"Cannot store missing shot clip: {src}")
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        dest = self._clip_path(shot_key)
        if src.resolve() != dest.resolve():
            shutil.copy2(src, dest)
        if metadata is not None:
            self._meta_path(shot_key).write_text(
                json.dumps(metadata, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        return dest

    def diff_plan(
        self,
        bible: SeriesBible,
        plan: StoryboardPlan,
        router: Optional[VideoApiRouter] = None,
    ) -> Dict[str, Any]:
        """Classifies every shot in `plan` as cache hit vs miss without running generation."""
        hits: List[str] = []
        misses: List[str] = []
        reusable_sec = 0.0
        render_sec = 0.0
        shot_keys: Dict[str, str] = {}

        for shot in plan.shots:
            provider, model, _ = resolve_shot_backend(shot, router=router)
            key = self.compute_shot_key(bible, shot, provider, model)
            shot_keys[shot.shot_id] = key
            if self.lookup(key) is not None:
                hits.append(shot.shot_id)
                reusable_sec += float(shot.duration_sec)
            else:
                misses.append(shot.shot_id)
                render_sec += float(shot.duration_sec)

        return {
            "hits": hits,
            "misses": misses,
            "hit_count": len(hits),
            "miss_count": len(misses),
            "reusable_sec": round(reusable_sec, 2),
            "render_sec": round(render_sec, 2),
            "shot_keys": shot_keys,
        }


def estimate_storyboard_budget(
    bible: SeriesBible,
    plan: StoryboardPlan,
    *,
    router: Optional[VideoApiRouter] = None,
    reroll_factor: float = 1.25,
    cache_dir: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Estimates pre-render CNY budget for a storyboard, subtracting any existing `ShotCache` hits."""
    cache = ShotCache(cache_dir) if cache_dir else None
    safe_reroll = max(1.0, float(reroll_factor))

    total_duration_sec = 0.0
    base_cny = 0.0
    uncached_base_cny = 0.0
    cached_savings_cny = 0.0
    zero_cost_shots = 0
    paid_shots = 0
    by_provider: Dict[str, float] = {}
    shot_rows: List[Dict[str, Any]] = []

    for shot in plan.shots:
        prov, model, is_catalog_default = resolve_shot_backend(shot, router=router)
        cost = estimate_clip_cost_cny(
            prov,
            model,
            duration_sec=shot.duration_sec,
            resolution=shot.resolution,
            off_peak=shot.off_peak,
            with_audio=shot.with_audio,
        )
        total_duration_sec += float(shot.duration_sec)
        base_cny += cost

        is_cached = False
        shot_key = ""
        if cache is not None:
            shot_key = cache.compute_shot_key(bible, shot, prov, model)
            is_cached = cache.lookup(shot_key) is not None

        if cost == 0.0:
            zero_cost_shots += 1
        else:
            paid_shots += 1

        if is_cached:
            cached_savings_cny += cost
        else:
            uncached_base_cny += cost
            by_provider[prov] = round(by_provider.get(prov, 0.0) + cost, 2)

        shot_rows.append(
            {
                "shot_id": shot.shot_id,
                "scene_id": shot.scene_id,
                "shot_type": shot.shot_type,
                "duration_sec": shot.duration_sec,
                "budget_tier": shot.budget_tier,
                "provider": prov,
                "model": model,
                "is_catalog_default": is_catalog_default,
                "cached": is_cached,
                "shot_key": shot_key,
                "estimated_cny": cost,
            }
        )

    with_reroll_cny = round(uncached_base_cny * safe_reroll, 2)
    return {
        "episode_id": plan.episode_id,
        "series_id": plan.series_id,
        "production_mode": bible.production_mode,
        "shot_count": len(plan.shots),
        "total_duration_sec": round(total_duration_sec, 2),
        "zero_cost_shots": zero_cost_shots,
        "paid_shots": paid_shots,
        "base_cny": round(base_cny, 2),
        "cached_savings_cny": round(cached_savings_cny, 2),
        "remaining_base_cny": round(uncached_base_cny, 2),
        "reroll_factor": safe_reroll,
        "with_reroll_cny": with_reroll_cny,
        "by_provider": by_provider,
        "shots": shot_rows,
    }


_MODE_TEMPLATES: Dict[str, Dict[str, Any]] = {
    "photoreal_drama": {
        "visual_style_prompt": "35mm live-action Chinese cinema realism, natural overcast & dusk key light, crisp skin texture, filmic shallow depth of field",
        "pacing": PacingProfile(
            min_shot_sec=4.0, target_shot_sec=7.0, max_shot_sec=10.0, subtitle_style="clean_cinema_bottom"
        ),
        "characters": [
            CharacterAsset(
                "lead_a",
                "林默 (检查官)",
                "30yo East Asian man, tied-back dark hair, charcoal field jacket, calm stern expression",
                voice_id="zh-CN-YunxiNeural",
            ),
            CharacterAsset(
                "lead_b",
                "苏夏 (幸存者)",
                "22yo East Asian woman, beige knit sweater, white hairclip, sharp observant eyes",
                voice_id="zh-CN-XiaoyiNeural",
            ),
        ],
        "locations": [
            LocationSet(
                "loc_checkpoint", "外围检查站公路", "warm late-afternoon dusk backlight, sandbag barrier, heavy truck"
            ),
            LocationSet(
                "loc_briefing",
                "冷白会议室",
                "cool fluorescent overcast office light, long dark table, blue wall screen",
            ),
        ],
        "shots": [
            (
                "shot_01",
                "scene_1",
                "i2v",
                5.0,
                "Slow push-in at checkpoint barrier as lead_a inspects papers, natural wind in hair",
                "loc_checkpoint",
                ["lead_a"],
                "economy",
            ),
            (
                "shot_02",
                "scene_1",
                "i2v",
                8.0,
                "Over-shoulder reverse close-up on lead_b giving tense reply without blinking",
                "loc_checkpoint",
                ["lead_a", "lead_b"],
                "balanced",
            ),
            (
                "shot_03",
                "scene_2",
                "i2v",
                7.0,
                "Static wide two-shot across long conference table under cool fluorescent light",
                "loc_briefing",
                ["lead_a", "lead_b"],
                "economy",
            ),
        ],
    },
    "anime_series": {
        "visual_style_prompt": "2D theatrical anime film aesthetic, crisp cel shading, warm sunlit studio rim light, expressive eyes",
        "pacing": PacingProfile(
            min_shot_sec=3.0, target_shot_sec=5.0, max_shot_sec=8.0, subtitle_style="clean_cinema_bottom"
        ),
        "characters": [
            CharacterAsset(
                "protagonist",
                "苍羽 (主角)",
                "anime character, cerulean hair gradient, tailored dark jacket, expressive amber eyes",
                voice_id="zh-CN-XiaoxiaoNeural",
            ),
        ],
        "locations": [
            LocationSet(
                "loc_rooftop",
                "晴空天台长廊",
                "bright azure sky, afternoon golden sunlight, gentle cherry petals",
            ),
        ],
        "shots": [
            (
                "shot_01",
                "scene_1",
                "i2v",
                5.0,
                "Gentle wind sweeps across school rooftop as protagonist turns toward camera",
                "loc_rooftop",
                ["protagonist"],
                "economy",
            ),
            (
                "shot_02",
                "scene_1",
                "i2v",
                5.0,
                "Dialogue close-up with lively brow micro-expression and hand gesture",
                "loc_rooftop",
                ["protagonist"],
                "balanced",
            ),
        ],
    },
    "motion_tool_demo": {
        "visual_style_prompt": "High-key warm paper UI studio, crisp vector typography, 60fps smooth pointer telemetry",
        "pacing": PacingProfile(
            min_shot_sec=3.0, target_shot_sec=6.0, max_shot_sec=12.0, subtitle_style="editorial_caption"
        ),
        "characters": [
            CharacterAsset("narrator", "工作室旁白", "clean studio voiceover narrator", voice_id="zh-CN-XiaoyiNeural"),
        ],
        "locations": [
            LocationSet("loc_canvas", "交互实验画布", "warm off-white #FFF4DA background with sharp UI cards"),
        ],
        "shots": [
            (
                "shot_01",
                "scene_1",
                "motion_card",
                10.0,
                "Cold-open visual proof comparing real vs fake alpha mask on live browser canvas",
                "loc_canvas",
                ["narrator"],
                "free",
            ),
            (
                "shot_02",
                "scene_1",
                "screen_capture",
                15.0,
                "Real-time tool run showing instant CLI diagnostic output and before/after toggle",
                "loc_canvas",
                ["narrator"],
                "free",
            ),
        ],
    },
    "documentary": {
        "visual_style_prompt": "Crisp investigative tech-doc visual language, clean data overlays, grounded lighting",
        "pacing": PacingProfile(
            min_shot_sec=4.0, target_shot_sec=8.0, max_shot_sec=12.0, subtitle_style="clean_cinema_bottom"
        ),
        "characters": [
            CharacterAsset("host", "主讲旁白", "calm analytical documentary narrator", voice_id="zh-CN-YunyangNeural"),
        ],
        "locations": [
            LocationSet("loc_lab", "实验评测台", "clean dark slate table under overhead softbox light"),
        ],
        "shots": [
            (
                "shot_01",
                "scene_1",
                "still_ken_burns",
                6.0,
                "Slow zoom onto archival blueprint showing experiment thesis",
                "loc_lab",
                ["host"],
                "free",
            ),
            (
                "shot_02",
                "scene_1",
                "i2v",
                5.0,
                "Atmospheric slow dolly over lab hardware setup with subtle dust motes",
                "loc_lab",
                ["host"],
                "economy",
            ),
        ],
    },
    "music_variety": {
        "visual_style_prompt": "Bright pastel music variety stage, saturated studio key lights, clean 1080p choreography framing",
        "pacing": PacingProfile(
            min_shot_sec=2.5, target_shot_sec=3.5, max_shot_sec=5.0, subtitle_style="variety_clean"
        ),
        "characters": [
            CharacterAsset(
                "performer_a",
                "主唱 A",
                "vibrant stage idol outfit, wireless mic, high-energy choreography",
                voice_id="zh-CN-XiaoyiNeural",
            ),
        ],
        "locations": [
            LocationSet("loc_stage", "高明度打歌舞台", "bright sky pastel backdrop with warm spotlight beams"),
        ],
        "shots": [
            (
                "shot_01",
                "scene_1",
                "i2v",
                5.0,
                "Medium-wide upbeat dance chorus phrase with camera smoothly tracking stage left",
                "loc_stage",
                ["performer_a"],
                "balanced",
            ),
            (
                "shot_02",
                "scene_1",
                "i2v",
                5.0,
                "High-energy finale pose with confetti burst and bright smiles",
                "loc_stage",
                ["performer_a"],
                "flagship",
            ),
        ],
    },
    "hybrid": {
        "visual_style_prompt": "Modular mixed pipeline blending local motion cards with targeted AI hero shots",
        "pacing": PacingProfile(
            min_shot_sec=3.0, target_shot_sec=5.0, max_shot_sec=10.0, subtitle_style="clean_cinema_bottom"
        ),
        "characters": [
            CharacterAsset("host", "主创角色", "consistent protagonist anchor sheet", voice_id="zh-CN-XiaoxiaoNeural"),
        ],
        "locations": [
            LocationSet("loc_studio", "混合制片室", "balanced daylight desk with holographic preview board"),
        ],
        "shots": [
            (
                "shot_01",
                "scene_1",
                "i2v",
                5.0,
                "Hero cold-open AI shot establishing episode conflict in first 3 seconds",
                "loc_studio",
                ["host"],
                "economy",
            ),
            (
                "shot_02",
                "scene_1",
                "motion_card",
                10.0,
                "Zero-cost interactive explanation card driving plot progression",
                "loc_studio",
                ["host"],
                "free",
            ),
        ],
    },
}


def scaffold_production_template(
    *,
    mode: str,
    series_id: str,
    title: str,
    out_dir: Path | str,
    episode_id: str = "ep001",
) -> Dict[str, Path]:
    """Generates starter `bible.json` and `storyboard.json` for any supported production mode."""
    if mode not in PRODUCTION_MODES:
        raise ValueError(f"Unsupported mode '{mode}'. Choose from: {', '.join(PRODUCTION_MODES)}")

    tpl = _MODE_TEMPLATES[mode]
    bible = SeriesBible(
        series_id=series_id,
        title=title,
        production_mode=mode,
        visual_style_prompt=tpl["visual_style_prompt"],
        pacing=tpl["pacing"],
        characters=list(tpl["characters"]),
        locations=list(tpl["locations"]),
        credits_template=(
            "【借物表 (Credits)】\n"
            "原创｜《{title}》剧本、分镜与后期编排由 ContentFlow 原创制作。\n"
            "字体｜Noto Sans CJK SC（SIL OFL 1.1）。\n"
            "【AIGC 标识】依据 GB 45438-2025 声明，本片含人工智能生成的视觉与配音内容。"
        ).format(title=title),
    )

    shots = [
        ShotSpec(
            shot_id=sid,
            scene_id=scid,
            shot_type=stype,
            duration_sec=dur,
            prompt=prompt,
            location_id=loc_id,
            character_ids=list(chars),
            budget_tier=tier,
        )
        for sid, scid, stype, dur, prompt, loc_id, chars, tier in tpl["shots"]
    ]
    storyboard = StoryboardPlan(
        episode_id=episode_id,
        series_id=series_id,
        title=f"{title} 第 1 集",
        shots=shots,
    )

    base = Path(out_dir)
    bible_path = bible.save(base / "bible.json")
    storyboard_path = storyboard.save(base / "storyboard.json")
    return {"bible_path": bible_path, "storyboard_path": storyboard_path}
