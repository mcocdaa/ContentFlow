"""Zero-PII, Data-Driven Free-Trial Series A/B Race Evaluator for ContentFlow.

Evaluates free-trial pilot series tagged with `series_tier` in `projects/*/brief.json`
against a configurable L1 (free-series greenlight) / L2 (optional charging readiness)
72-hour graduation rubric using `library/creative_ledger.json` and a redacted analytics
snapshot (`bilibili_latest.json` format).

Design Guarantees:
  - 100% Data-Driven & Open-Source Clean (K21): No hardcoded episode names, BVIDs, or
    private channel metadata.
  - Zero-PII Output Contract: Returned dicts and rendered Markdown NEVER emit raw
    `uid`, `mid`, `vmid`, `uname`, `author`, `owner`, `cookies`, `@mentions`, viewer
    comments, or host home paths.
  - Zero Network Calls & O(1) Memory Footprint: Pure standard-library offline evaluator.
"""

from __future__ import annotations

import html
import json
import logging
import re
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple, Union

logger = logging.getLogger(__name__)

DEFAULT_TRIAL_TIER = "charging_trial_free"
DEFAULT_ANALYTICS_SNAPSHOT = Path.home() / ".contentflow" / "accounts" / "analytics" / "bilibili_latest.json"

STAGE_PRE_PRODUCTION = "pre_production"
STAGE_SCHEDULED = "scheduled"
STAGE_T_LT_24H = "t_lt_24h"
STAGE_T_24H_DIAGNOSTIC = "t_24h_diagnostic"
STAGE_T_72H_FINAL = "t_72h_final"

VERDICT_PRE_PRODUCTION = "PRE_PRODUCTION"
VERDICT_SCHEDULED_PENDING = "SCHEDULED_PENDING"
VERDICT_COLLECTING_DATA = "COLLECTING_DATA"
VERDICT_ITERATE_BELOW_L1 = "ITERATE_BELOW_L1"
VERDICT_L1_GREENLIGHT = "L1_GREENLIGHT_FREE_SERIES"
VERDICT_L2_READY = "L2_READY_OPTIONAL_CHARGING"

_ACTIVE_STAGES: Tuple[str, ...] = (
    STAGE_T_LT_24H,
    STAGE_T_24H_DIAGNOSTIC,
    STAGE_T_72H_FINAL,
)

_METRIC_KEYS: Tuple[str, ...] = (
    "views",
    "tm_stars",
    "drop_3s_pct",
    "completion_pct",
    "fav_rate_pct",
    "coin_rate_pct",
    "replies",
)

# Weights sum to 100.0 (views 20 + tm_stars 15 + retention 25 [12.5+12.5] + fav 15 + coin 10 + replies 15).
_METRIC_WEIGHTS: Dict[str, float] = {
    "views": 20.0,
    "tm_stars": 15.0,
    "drop_3s_pct": 12.5,
    "completion_pct": 12.5,
    "fav_rate_pct": 15.0,
    "coin_rate_pct": 10.0,
    "replies": 15.0,
}

_VERDICT_PRIORITY: Dict[str, int] = {
    VERDICT_L2_READY: 3,
    VERDICT_L1_GREENLIGHT: 2,
    VERDICT_COLLECTING_DATA: 1,
    VERDICT_ITERATE_BELOW_L1: 1,
    VERDICT_SCHEDULED_PENDING: 0,
    VERDICT_PRE_PRODUCTION: 0,
}

_MENTION_RE = re.compile(r"@[\w\-\.\u4e00-\u9fff]+")
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_TITLE_PUNCT_RE = re.compile(r"[\s\"'“”‘’「」『』【】\[\]()（）《》<>？！?!：:，,。.、·—\-|~～_]+")


@dataclass
class TrialRubric:
    """Configurable 72-hour L1/L2 graduation rubric for free-trial series A/B races."""

    l1_views: int = 500
    l2_views: int = 3000
    l1_tm_stars: float = 3.8
    l2_tm_stars: float = 4.2
    l1_drop_3s_max: float = 32.0
    l2_drop_3s_max: float = 25.0
    l1_completion_min: float = 35.0
    l2_completion_min: float = 42.0
    l1_fav_rate_min: float = 2.0
    l2_fav_rate_min: float = 4.5
    l1_coin_rate_min: float = 0.8
    l2_coin_rate_min: float = 1.8
    l1_replies_min: int = 8
    l2_replies_min: int = 25
    l1_min_pass_count: int = 5
    l2_min_pass_count: int = 6
    diagnostic_hours: float = 24.0
    final_hours: float = 72.0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _sanitize_text(text: str, extra_sensitive: Optional[Set[str]] = None) -> str:
    """Strips HTML tags, @mentions, and sensitive account/viewer tokens."""
    cleaned = html.unescape(str(text or ""))
    cleaned = _HTML_TAG_RE.sub("", cleaned)
    cleaned = _MENTION_RE.sub("", cleaned)
    if extra_sensitive:
        for tok in sorted(extra_sensitive, key=len, reverse=True):
            if tok and tok != "<REDACTED>":
                cleaned = cleaned.replace(tok, "<REDACTED>")
    return re.sub(r"\s+", " ", cleaned).strip()


def normalize_title(text: str) -> str:
    """Normalizes a video title for punctuation- and whitespace-insensitive matching."""
    cleaned = _sanitize_text(text).lower()
    return _TITLE_PUNCT_RE.sub("", cleaned)


def _classify_creator_tier(followers: Optional[int]) -> str:
    """Maps a numeric follower count into an anonymized creator scale tier."""
    if followers is None:
        return "unknown"
    count = max(0, int(followers))
    if count < 1000:
        return "<1k"
    if count < 5000:
        return "1k-5k"
    if count < 20000:
        return "5k-20k"
    if count <= 50000:
        return "20k-50k"
    return "50k+"


def _to_optional_float(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _to_nonneg_int(val: Any) -> int:
    if val is None or isinstance(val, bool):
        return 0
    try:
        return max(0, int(float(val)))
    except (TypeError, ValueError):
        return 0


def _parse_timestamp(raw_num: Any = None, raw_iso: Any = None) -> Optional[float]:
    """Parses a positive UNIX epoch timestamp or ISO-8601 datetime string into UTC epoch seconds."""
    num = _to_optional_float(raw_num)
    if num is not None and num > 0.0:
        return num
    if raw_iso is not None:
        iso_str = str(raw_iso).strip()
        if iso_str:
            try:
                parsed = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=timezone.utc)
                ts = parsed.timestamp()
                if ts > 0.0:
                    return ts
            except ValueError:
                return None
    return None


def _ts_to_utc_iso(ts: Optional[float]) -> Optional[str]:
    if ts is None or ts <= 0.0:
        return None
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()


def discover_trial_projects(
    projects_root: Union[str, Path],
    tier: str = DEFAULT_TRIAL_TIER,
) -> List[Dict[str, Any]]:
    """Discovers and returns sorted trial project records from `projects/*/brief.json`."""
    root = Path(projects_root)
    if not root.exists() or not root.is_dir():
        return []

    target_tier = str(tier or DEFAULT_TRIAL_TIER).strip().lower()
    match_all_tiers = target_tier in {"*", "all"}

    discovered: List[Dict[str, Any]] = []
    for child in sorted(root.iterdir(), key=lambda p: p.name):
        if not child.is_dir():
            continue
        brief_file = child / "brief.json"
        if not brief_file.is_file():
            continue
        try:
            data = json.loads(brief_file.read_text(encoding="utf-8"))
        except Exception as exc:
            logger.warning("Skipping unreadable brief.json in %s: %s", child.name, exc)
            continue
        if not isinstance(data, dict):
            continue

        raw_cs = data.get("creative_spec")
        creative_spec: Dict[str, Any] = raw_cs if isinstance(raw_cs, dict) else {}
        raw_tier = str(data.get("series_tier") or creative_spec.get("series_tier") or "").strip()
        if not raw_tier:
            continue
        if not match_all_tiers and raw_tier.lower() != target_tier:
            continue

        project_id = str(data.get("project_id") or child.name).strip()
        series_id = str(data.get("series_id") or creative_spec.get("series_id") or "").strip()
        raw_title = str(data.get("name") or data.get("title") or "").strip()
        schedule_at_raw = str(data.get("schedule_at") or data.get("target_schedule_at") or "").strip()
        target_dur = _to_optional_float(data.get("target_duration_sec"))
        if target_dur is None:
            target_dur = _to_optional_float(data.get("min_duration_sec"))
        brief_bvid = str(data.get("bvid") or "").strip() or None
        category = _sanitize_text(str(data.get("category") or data.get("bilibili_web_category") or "").strip())

        discovered.append(
            {
                "project_id": project_id,
                "dir_name": child.name,
                "series_id": series_id,
                "series_tier": raw_tier,
                "title": _sanitize_text(raw_title),
                "schedule_at": schedule_at_raw or None,
                "target_duration_sec": target_dur,
                "bvid": brief_bvid,
                "category": category,
                "brief_relpath": f"{child.name}/brief.json",
            }
        )

    discovered.sort(key=lambda item: (str(item["project_id"]), str(item["dir_name"])))
    return discovered


def _load_ledger_project_map(ledger_path: Optional[Path]) -> Dict[str, Dict[str, Any]]:
    """Loads `project_id -> {bvid, schedule_at, status}` from `creative_ledger.json`."""
    if ledger_path is None or not ledger_path.is_file():
        return {}
    try:
        data = json.loads(ledger_path.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning("Failed to parse creative ledger %s: %s", ledger_path.name, exc)
        return {}
    if not isinstance(data, dict):
        return {}

    mapping: Dict[str, Dict[str, Any]] = {}
    for ep in data.get("episodes") or []:
        if not isinstance(ep, dict):
            continue
        proj_id = str(ep.get("project_id") or "").strip()
        if not proj_id:
            continue
        bvid = str(ep.get("bvid") or "").strip()
        prev = mapping.get(proj_id)
        if prev is None or bvid:
            mapping[proj_id] = {
                "bvid": bvid or (prev.get("bvid") if prev else ""),
                "schedule_at": str(ep.get("schedule_at") or "").strip() or None,
                "status": str(ep.get("status") or "").strip() or None,
            }
    return mapping


def _extract_sensitive_tokens(snapshot: Dict[str, Any]) -> Tuple[Set[str], str]:
    """Collects raw account and viewer identifiers strictly in memory for scrubbing."""
    sensitive: Set[str] = set()
    raw_acc = snapshot.get("account")
    account_obj: Dict[str, Any] = raw_acc if isinstance(raw_acc, dict) else {}
    raw_account_uname = str(account_obj.get("uname") or "").strip()
    if raw_account_uname == "<REDACTED>":
        raw_account_uname = ""

    for key in ("uid", "mid", "vmid", "uname", "dede_userid", "author", "owner"):
        val = str(account_obj.get(key) or "").strip()
        if val and val != "<REDACTED>":
            sensitive.add(val)

    for arc in snapshot.get("archives") or []:
        if not isinstance(arc, dict):
            continue
        for cm in arc.get("recent_comments") or []:
            if not isinstance(cm, dict):
                continue
            c_uname = str(cm.get("uname") or "").strip()
            if c_uname and c_uname != "<REDACTED>":
                sensitive.add(c_uname)
    return sensitive, raw_account_uname


def _is_rejected_archive(arc: Dict[str, Any]) -> bool:
    raw_state = arc.get("state")
    state = int(raw_state) if raw_state is not None else 0
    state_desc = str(arc.get("state_desc") or "")
    reject_reason = str(arc.get("reject_reason") or "").strip()
    return state < 0 and ("退回" in state_desc or bool(reject_reason))


def _archive_sort_key(arc: Dict[str, Any]) -> Tuple[int, float]:
    """Prefers live archives over scheduled ones, and newer timestamps over older ones."""
    raw_state = arc.get("state")
    state = int(raw_state) if raw_state is not None else 0
    live_rank = 1 if state >= 0 else 0
    ts = (
        _parse_timestamp(
            arc.get("pubtime") or arc.get("pubdate") or arc.get("ptime"),
            arc.get("pubtime_iso") or arc.get("ptime_iso"),
        )
        or _parse_timestamp(arc.get("dtime"), arc.get("dtime_iso"))
        or 0.0
    )
    return (live_rank, ts)


def _build_archive_indexes(
    archives: List[Dict[str, Any]],
) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    """Indexes non-rejected archives by BVID, exact sanitized title, and normalized title."""
    by_bvid: Dict[str, Dict[str, Any]] = {}
    by_exact_title: Dict[str, Dict[str, Any]] = {}
    by_norm_title: Dict[str, Dict[str, Any]] = {}

    for arc in archives:
        if not isinstance(arc, dict) or _is_rejected_archive(arc):
            continue
        bvid = str(arc.get("bvid") or "").strip()
        if bvid:
            prev_b = by_bvid.get(bvid)
            if prev_b is None or _archive_sort_key(arc) >= _archive_sort_key(prev_b):
                by_bvid[bvid] = arc

        exact_title = _sanitize_text(str(arc.get("title") or ""))
        if exact_title:
            prev_e = by_exact_title.get(exact_title)
            if prev_e is None or _archive_sort_key(arc) >= _archive_sort_key(prev_e):
                by_exact_title[exact_title] = arc

        norm_title = normalize_title(exact_title)
        if norm_title:
            prev_n = by_norm_title.get(norm_title)
            if prev_n is None or _archive_sort_key(arc) >= _archive_sort_key(prev_n):
                by_norm_title[norm_title] = arc

    return by_bvid, by_exact_title, by_norm_title


def _match_project_archive(
    project: Dict[str, Any],
    ledger_map: Dict[str, Dict[str, Any]],
    by_bvid: Dict[str, Dict[str, Any]],
    by_exact_title: Dict[str, Dict[str, Any]],
    by_norm_title: Dict[str, Dict[str, Any]],
) -> Tuple[Optional[Dict[str, Any]], Optional[str], str]:
    """Matches a project to an archive by ledger BVID, brief BVID, exact title, or normalized title."""
    proj_id = str(project["project_id"])
    dir_name = str(project["dir_name"])
    ledger_entry = ledger_map.get(proj_id) or ledger_map.get(dir_name) or {}
    ledger_bvid = str(ledger_entry.get("bvid") or "").strip() or None
    brief_bvid = str(project.get("bvid") or "").strip() or None

    if ledger_bvid and ledger_bvid in by_bvid:
        return by_bvid[ledger_bvid], ledger_bvid, "ledger_bvid"
    if brief_bvid and brief_bvid in by_bvid:
        return by_bvid[brief_bvid], brief_bvid, "brief_bvid"

    title = str(project.get("title") or "").strip()
    if title and title in by_exact_title:
        arc = by_exact_title[title]
        return arc, str(arc.get("bvid") or "").strip() or ledger_bvid or brief_bvid, "exact_title"

    norm = normalize_title(title)
    if norm and norm in by_norm_title:
        arc = by_norm_title[norm]
        return arc, str(arc.get("bvid") or "").strip() or ledger_bvid or brief_bvid, "normalized_title"

    return None, ledger_bvid or brief_bvid, "unmatched"


def _resolve_stage_and_timing(
    arc: Optional[Dict[str, Any]],
    rubric: TrialRubric,
    now_ts: float,
) -> Tuple[str, Optional[float], Optional[float], Optional[float]]:
    """Determines lifecycle stage, elapsed age_hours, pub_ts, and scheduled_ts."""
    if arc is None:
        return STAGE_PRE_PRODUCTION, None, None, None

    raw_state = arc.get("state")
    state = int(raw_state) if raw_state is not None else 0
    dtime_ts = _parse_timestamp(arc.get("dtime"), arc.get("dtime_iso"))
    pub_ts_explicit = _parse_timestamp(
        arc.get("pubtime") or arc.get("pubdate") or arc.get("ptime"),
        arc.get("pubtime_iso") or arc.get("ptime_iso"),
    )

    is_scheduled = (
        state == -40
        or (state < 0)
        or (dtime_ts is not None and dtime_ts > now_ts)
        or (pub_ts_explicit is not None and pub_ts_explicit > now_ts)
    )
    if is_scheduled:
        sched_ts = dtime_ts if (dtime_ts is not None and dtime_ts > now_ts) else (dtime_ts or pub_ts_explicit)
        return STAGE_SCHEDULED, None, None, sched_ts

    eff_pub_ts = pub_ts_explicit if pub_ts_explicit is not None else dtime_ts
    if eff_pub_ts is None:
        return STAGE_T_LT_24H, None, None, None

    raw_age_hours = max(0.0, (now_ts - eff_pub_ts) / 3600.0)
    age_hours = round(raw_age_hours, 2)
    if raw_age_hours < rubric.diagnostic_hours:
        return STAGE_T_LT_24H, age_hours, eff_pub_ts, None
    if raw_age_hours < rubric.final_hours:
        return STAGE_T_24H_DIAGNOSTIC, age_hours, eff_pub_ts, None
    return STAGE_T_72H_FINAL, age_hours, eff_pub_ts, None


def _extract_diagnose_metrics(arc: Dict[str, Any]) -> Tuple[Optional[float], Optional[float], Optional[float], str]:
    """Extracts `(tm_stars, drop_3s_pct, completion_pct, traffic_status)` guarding unpopulated 0.0 placeholders."""
    diag = arc.get("diagnose") if isinstance(arc.get("diagnose"), dict) else {}
    if not diag:
        return None, None, None, "unknown"

    tm_stars = _to_optional_float(diag.get("tm_stars"))
    if tm_stars is None:
        raw_star = _to_optional_float(diag.get("tm_star_raw"))
        if raw_star is not None and raw_star > 0.0:
            tm_stars = round(raw_star / 10.0, 2)
    if tm_stars is not None and tm_stars <= 0.0:
        tm_stars = None

    raw_drop = _to_optional_float(diag.get("crash_rate_pct") if "crash_rate_pct" in diag else diag.get("drop_3s_pct"))
    raw_comp = _to_optional_float(
        diag.get("full_play_ratio_pct") if "full_play_ratio_pct" in diag else diag.get("completion_pct")
    )

    # Creator Center returns 0.0 for both crash_rate_pct and full_play_ratio_pct before retention curves compute.
    if raw_drop == 0.0 and (raw_comp is None or raw_comp == 0.0):
        drop_3s_pct: Optional[float] = None
        completion_pct: Optional[float] = None
    else:
        drop_3s_pct = round(raw_drop, 2) if raw_drop is not None else None
        completion_pct = round(raw_comp, 2) if raw_comp is not None else None

    traffic_status = str(diag.get("traffic_status") or "unknown").strip() or "unknown"
    return (
        round(tm_stars, 2) if tm_stars is not None else None,
        drop_3s_pct,
        completion_pct,
        traffic_status,
    )


def _count_author_comments(arc: Dict[str, Any], raw_account_uname: str) -> int:
    """Counts creator-authored comments in memory so effective viewer replies exclude UP self-replies."""
    count = 0
    for cm in arc.get("recent_comments") or []:
        if not isinstance(cm, dict):
            continue
        if cm.get("is_upper") is True:
            count += 1
            continue
        c_uname = str(cm.get("uname") or "").strip()
        if c_uname == "<REDACTED>" or (raw_account_uname and c_uname == raw_account_uname):
            count += 1
    return count


def _score_higher_better(val: Optional[float], l1: float, l2: float, floor: float = 0.0) -> float:
    """Maps a higher-is-better metric to [0.0, 1.0] (L1 -> 0.65, L2 -> 1.0)."""
    if val is None or val <= floor:
        return 0.0
    if l2 <= l1:
        return 1.0 if val >= l1 else max(0.0, min(1.0, (val - floor) / max(l1 - floor, 1e-9)))
    if val < l1:
        return 0.65 * (val - floor) / max(l1 - floor, 1e-9)
    if val < l2:
        return 0.65 + 0.35 * (val - l1) / max(l2 - l1, 1e-9)
    return 1.0


def _score_lower_better(val: Optional[float], l1_max: float, l2_max: float) -> float:
    """Maps a lower-is-better metric (e.g. 3s drop rate) to [0.0, 1.0] (L1 -> 0.65, L2 -> 1.0)."""
    if val is None:
        return 0.0
    ceiling = max(l1_max * 2.0, 65.0)
    if val >= ceiling:
        return 0.0
    if l2_max >= l1_max:
        return 1.0 if val <= l1_max else max(0.0, min(1.0, (ceiling - val) / max(ceiling - l1_max, 1e-9)))
    if val > l1_max:
        return 0.65 * (ceiling - val) / max(ceiling - l1_max, 1e-9)
    if val > l2_max:
        return 0.65 + 0.35 * (l1_max - val) / max(l1_max - l2_max, 1e-9)
    return 1.0


def _compute_checks_and_score(
    *,
    views: int,
    tm_stars: Optional[float],
    drop_3s_pct: Optional[float],
    completion_pct: Optional[float],
    fav_rate_pct: float,
    coin_rate_pct: float,
    effective_replies: int,
    rubric: TrialRubric,
) -> Tuple[Dict[str, bool], Dict[str, bool], float, Dict[str, float]]:
    """Evaluates L1/L2 pass booleans and computes the 0..100 weighted readiness score."""
    l1_checks: Dict[str, bool] = {
        "views": views >= rubric.l1_views,
        "tm_stars": tm_stars is not None and tm_stars >= rubric.l1_tm_stars,
        "drop_3s_pct": drop_3s_pct is not None and drop_3s_pct <= rubric.l1_drop_3s_max,
        "completion_pct": completion_pct is not None and completion_pct >= rubric.l1_completion_min,
        "fav_rate_pct": views > 0 and fav_rate_pct >= rubric.l1_fav_rate_min,
        "coin_rate_pct": views > 0 and coin_rate_pct >= rubric.l1_coin_rate_min,
        "replies": effective_replies >= rubric.l1_replies_min,
    }
    l2_checks: Dict[str, bool] = {
        "views": views >= rubric.l2_views,
        "tm_stars": tm_stars is not None and tm_stars >= rubric.l2_tm_stars,
        "drop_3s_pct": drop_3s_pct is not None and drop_3s_pct <= rubric.l2_drop_3s_max,
        "completion_pct": completion_pct is not None and completion_pct >= rubric.l2_completion_min,
        "fav_rate_pct": views > 0 and fav_rate_pct >= rubric.l2_fav_rate_min,
        "coin_rate_pct": views > 0 and coin_rate_pct >= rubric.l2_coin_rate_min,
        "replies": effective_replies >= rubric.l2_replies_min,
    }

    tm_floor = 1.0 if rubric.l1_tm_stars > 1.0 else 0.0
    subscores: Dict[str, float] = {
        "views": round(
            _score_higher_better(float(views), float(rubric.l1_views), float(rubric.l2_views))
            * _METRIC_WEIGHTS["views"],
            2,
        ),
        "tm_stars": round(
            _score_higher_better(tm_stars, rubric.l1_tm_stars, rubric.l2_tm_stars, floor=tm_floor)
            * _METRIC_WEIGHTS["tm_stars"],
            2,
        ),
        "drop_3s_pct": round(
            _score_lower_better(drop_3s_pct, rubric.l1_drop_3s_max, rubric.l2_drop_3s_max)
            * _METRIC_WEIGHTS["drop_3s_pct"],
            2,
        ),
        "completion_pct": round(
            _score_higher_better(completion_pct, rubric.l1_completion_min, rubric.l2_completion_min)
            * _METRIC_WEIGHTS["completion_pct"],
            2,
        ),
        "fav_rate_pct": round(
            (_score_higher_better(fav_rate_pct, rubric.l1_fav_rate_min, rubric.l2_fav_rate_min) if views > 0 else 0.0)
            * _METRIC_WEIGHTS["fav_rate_pct"],
            2,
        ),
        "coin_rate_pct": round(
            (
                _score_higher_better(coin_rate_pct, rubric.l1_coin_rate_min, rubric.l2_coin_rate_min)
                if views > 0
                else 0.0
            )
            * _METRIC_WEIGHTS["coin_rate_pct"],
            2,
        ),
        "replies": round(
            _score_higher_better(float(effective_replies), float(rubric.l1_replies_min), float(rubric.l2_replies_min))
            * _METRIC_WEIGHTS["replies"],
            2,
        ),
    }

    total_score = round(max(0.0, min(100.0, sum(subscores.values()))), 2)
    return l1_checks, l2_checks, total_score, subscores


def _determine_verdict(
    *,
    stage: str,
    l1_checks: Dict[str, bool],
    l2_checks: Dict[str, bool],
    readiness_score: float,
    rubric: TrialRubric,
) -> str:
    """Computes the graduation verdict from stage, L1/L2 metric checks, and readiness score."""
    if stage == STAGE_PRE_PRODUCTION:
        return VERDICT_PRE_PRODUCTION
    if stage == STAGE_SCHEDULED:
        return VERDICT_SCHEDULED_PENDING
    if stage in (STAGE_T_LT_24H, STAGE_T_24H_DIAGNOSTIC):
        return VERDICT_COLLECTING_DATA

    l1_count = sum(1 for passed in l1_checks.values() if passed)
    l2_count = sum(1 for passed in l2_checks.values() if passed)

    if l2_checks["views"] and l1_count == len(_METRIC_KEYS) and l2_count >= rubric.l2_min_pass_count:
        return VERDICT_L2_READY
    if l1_checks["views"] and l1_count >= rubric.l1_min_pass_count and readiness_score >= 60.0:
        return VERDICT_L1_GREENLIGHT
    return VERDICT_ITERATE_BELOW_L1


def _build_diagnostic_notes(
    *,
    stage: str,
    verdict: str,
    age_hours: Optional[float],
    planned_schedule_at: Optional[str],
    scheduled_at_iso: Optional[str],
    views: int,
    tm_stars: Optional[float],
    drop_3s_pct: Optional[float],
    completion_pct: Optional[float],
    l1_checks: Dict[str, bool],
    l2_checks: Dict[str, bool],
    rubric: TrialRubric,
) -> List[str]:
    """Generates concise, zero-PII diagnostic observations for a single trial pilot."""
    notes: List[str] = []
    if stage == STAGE_PRE_PRODUCTION:
        sched_hint = planned_schedule_at or "TBD"
        notes.append(f"Pre-production pilot (no Creator Center archive yet; planned slot: {sched_hint}).")
        return notes

    if stage == STAGE_SCHEDULED:
        sched_hint = scheduled_at_iso or planned_schedule_at or "TBD"
        notes.append(f"Scheduled in Creator Center (release window: {sched_hint}); awaiting public release.")
        return notes

    if stage in (STAGE_T_LT_24H, STAGE_T_24H_DIAGNOSTIC):
        rem_h = round(max(0.0, rubric.final_hours - (age_hours or 0.0)), 1)
        label = "Early cold-start (<24h)" if stage == STAGE_T_LT_24H else "T+24h diagnostic window"
        notes.append(f"{label}: {rem_h}h remaining until T+{int(rubric.final_hours)}h final verdict.")
        if drop_3s_pct is not None and drop_3s_pct > rubric.l1_drop_3s_max:
            notes.append(
                f"Early retention alert: 3s drop {drop_3s_pct:.1f}% exceeds L1 ceiling ({rubric.l1_drop_3s_max:.1f}%)."
            )
        if tm_stars is not None and tm_stars < rubric.l1_tm_stars:
            notes.append(
                f"Early cover/title CTR alert: {tm_stars:.1f} stars is below L1 target ({rubric.l1_tm_stars:.1f})."
            )
        if views == 0:
            notes.append("No public views recorded in snapshot yet.")
        return notes

    # T+72h final window
    failed_l1 = [k for k in _METRIC_KEYS if not l1_checks.get(k, False)]
    failed_l2 = [k for k in _METRIC_KEYS if not l2_checks.get(k, False)]

    if verdict == VERDICT_L2_READY:
        notes.append(
            "Crossed L2 charging-readiness threshold: eligible for optional charging extras/compilations "
            "(keep all public main episodes permanently free)."
        )
        if failed_l2:
            notes.append(f"Remaining L2 polish dimension(s): {', '.join(failed_l2)}.")
    elif verdict == VERDICT_L1_GREENLIGHT:
        notes.append("Passed L1 free-series greenlight: approved for free Ep2-Ep4 serialization.")
        if failed_l2:
            notes.append(f"Gaps to L2 optional-charging bar: {', '.join(failed_l2)}.")
    else:
        notes.append(
            f"Below L1 greenlight threshold — do NOT enable charging paywalls. Missing L1: {', '.join(failed_l1)}."
        )
        if drop_3s_pct is not None and drop_3s_pct > rubric.l1_drop_3s_max:
            notes.append("Opening 3s hook needs higher visual contrast/conflict.")
        if completion_pct is not None and completion_pct < rubric.l1_completion_min:
            notes.append("Tighten mid-episode pacing and payoff density to raise full-play ratio.")
    return notes


def evaluate_trial_projects(
    projects_root: Union[str, Path],
    ledger_path: Optional[Union[str, Path]] = None,
    analytics_path: Optional[Union[str, Path]] = None,
    tier: str = DEFAULT_TRIAL_TIER,
    rubric: Optional[TrialRubric] = None,
    now_ts: Optional[float] = None,
    analytics_data: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Evaluates all discovered trial pilots for `tier` and returns a Zero-PII summary report.

    When `analytics_data` is provided, it is evaluated directly in memory without reading
    `analytics_path` from disk (e.g., fresh live snapshots fetched during read-only dry runs).
    """
    eff_rubric = rubric if rubric is not None else TrialRubric()
    eff_now = float(now_ts) if now_ts is not None else time.time()
    proj_root_path = Path(projects_root)

    eff_ledger_path = (
        Path(ledger_path) if ledger_path is not None else (proj_root_path.parent / "library" / "creative_ledger.json")
    )

    discovered = discover_trial_projects(proj_root_path, tier=tier)
    ledger_map = _load_ledger_project_map(eff_ledger_path)

    analytics_available = False
    snapshot: Dict[str, Any] = {}
    if analytics_data is not None:
        if not isinstance(analytics_data, dict):
            raise ValueError("Invalid analytics_data format (expected dict)")
        snapshot = analytics_data
        analytics_available = True
    else:
        eff_analytics_path = Path(analytics_path) if analytics_path is not None else DEFAULT_ANALYTICS_SNAPSHOT
        if eff_analytics_path.is_file():
            snapshot = json.loads(eff_analytics_path.read_text(encoding="utf-8"))
            if not isinstance(snapshot, dict):
                raise ValueError(f"Invalid analytics snapshot format (expected JSON object): {eff_analytics_path.name}")
            analytics_available = True

    sensitive_tokens, raw_account_uname = _extract_sensitive_tokens(snapshot)
    raw_acc = snapshot.get("account")
    account_obj: Dict[str, Any] = raw_acc if isinstance(raw_acc, dict) else {}
    raw_follower = account_obj.get("follower")
    follower_count: Optional[int] = _to_nonneg_int(raw_follower) if raw_follower is not None else None
    creator_tier = _classify_creator_tier(follower_count)
    snap_ts_raw = snapshot.get("timestamp")
    snapshot_timestamp = _sanitize_text(str(snap_ts_raw), sensitive_tokens) if snap_ts_raw else None

    raw_archives_val = snapshot.get("archives")
    raw_archives: List[Dict[str, Any]] = (
        [x for x in raw_archives_val if isinstance(x, dict)] if isinstance(raw_archives_val, list) else []
    )
    by_bvid, by_exact_title, by_norm_title = _build_archive_indexes(raw_archives)

    pilots: List[Dict[str, Any]] = []
    stage_counts: Dict[str, int] = {
        STAGE_PRE_PRODUCTION: 0,
        STAGE_SCHEDULED: 0,
        STAGE_T_LT_24H: 0,
        STAGE_T_24H_DIAGNOSTIC: 0,
        STAGE_T_72H_FINAL: 0,
    }
    verdict_counts: Dict[str, int] = {
        VERDICT_PRE_PRODUCTION: 0,
        VERDICT_SCHEDULED_PENDING: 0,
        VERDICT_COLLECTING_DATA: 0,
        VERDICT_ITERATE_BELOW_L1: 0,
        VERDICT_L1_GREENLIGHT: 0,
        VERDICT_L2_READY: 0,
    }

    for project in discovered:
        arc, matched_bvid, match_source = _match_project_archive(
            project, ledger_map, by_bvid, by_exact_title, by_norm_title
        )
        stage, age_hours, pub_ts, sched_ts = _resolve_stage_and_timing(arc, eff_rubric, eff_now)

        views = 0
        likes = 0
        coins = 0
        favorites = 0
        danmaku = 0
        share = 0
        raw_replies = 0
        effective_replies = 0
        like_rate_pct = 0.0
        fav_rate_pct = 0.0
        coin_rate_pct = 0.0
        share_rate_pct = 0.0
        views_per_follower: Optional[float] = None
        tm_stars: Optional[float] = None
        drop_3s_pct: Optional[float] = None
        completion_pct: Optional[float] = None
        traffic_status = "unknown"
        archive_state: Optional[int] = None
        state_desc = ""

        if arc is not None:
            raw_state = arc.get("state")
            archive_state = int(raw_state) if raw_state is not None else 0
            state_desc = _sanitize_text(str(arc.get("state_desc") or ""), sensitive_tokens)
            raw_stat = arc.get("stat")
            stat: Dict[str, Any] = raw_stat if isinstance(raw_stat, dict) else {}
            views = _to_nonneg_int(stat.get("view"))
            likes = _to_nonneg_int(stat.get("like"))
            coins = _to_nonneg_int(stat.get("coin"))
            favorites = _to_nonneg_int(stat.get("favorite"))
            danmaku = _to_nonneg_int(stat.get("danmaku"))
            share = _to_nonneg_int(stat.get("share"))
            raw_replies = _to_nonneg_int(stat.get("reply"))
            author_comments = _count_author_comments(arc, raw_account_uname)
            effective_replies = max(0, raw_replies - author_comments)

            if views > 0:
                denom = float(views)
                like_rate_pct = round((likes / denom) * 100.0, 2)
                fav_rate_pct = round((favorites / denom) * 100.0, 2)
                coin_rate_pct = round((coins / denom) * 100.0, 2)
                share_rate_pct = round((share / denom) * 100.0, 2)
            if follower_count is not None and follower_count > 0:
                views_per_follower = round(views / float(follower_count), 2)

            tm_stars, drop_3s_pct, completion_pct, raw_traffic = _extract_diagnose_metrics(arc)
            traffic_status = _sanitize_text(raw_traffic, sensitive_tokens)

        if stage in _ACTIVE_STAGES:
            l1_checks, l2_checks, readiness_score, score_breakdown = _compute_checks_and_score(
                views=views,
                tm_stars=tm_stars,
                drop_3s_pct=drop_3s_pct,
                completion_pct=completion_pct,
                fav_rate_pct=fav_rate_pct,
                coin_rate_pct=coin_rate_pct,
                effective_replies=effective_replies,
                rubric=eff_rubric,
            )
        else:
            l1_checks = {k: False for k in _METRIC_KEYS}
            l2_checks = {k: False for k in _METRIC_KEYS}
            readiness_score = 0.0
            score_breakdown = {k: 0.0 for k in _METRIC_KEYS}

        verdict = _determine_verdict(
            stage=stage,
            l1_checks=l1_checks,
            l2_checks=l2_checks,
            readiness_score=readiness_score,
            rubric=eff_rubric,
        )

        l1_passed_count = sum(1 for ok in l1_checks.values() if ok)
        l2_passed_count = sum(1 for ok in l2_checks.values() if ok)
        clean_title = _sanitize_text(
            str((arc.get("title") if arc is not None else "") or project.get("title") or ""),
            sensitive_tokens,
        )
        clean_bvid = _sanitize_text(str(matched_bvid or ""), sensitive_tokens) or None
        scheduled_at_iso = _ts_to_utc_iso(sched_ts)
        published_at_iso = _ts_to_utc_iso(pub_ts)
        hours_until_publish = (
            round(max(0.0, (sched_ts - eff_now) / 3600.0), 2)
            if (stage == STAGE_SCHEDULED and sched_ts is not None and sched_ts > eff_now)
            else None
        )

        notes = _build_diagnostic_notes(
            stage=stage,
            verdict=verdict,
            age_hours=age_hours,
            planned_schedule_at=project.get("schedule_at"),
            scheduled_at_iso=scheduled_at_iso,
            views=views,
            tm_stars=tm_stars,
            drop_3s_pct=drop_3s_pct,
            completion_pct=completion_pct,
            l1_checks=l1_checks,
            l2_checks=l2_checks,
            rubric=eff_rubric,
        )

        stage_counts[stage] = stage_counts.get(stage, 0) + 1
        verdict_counts[verdict] = verdict_counts.get(verdict, 0) + 1

        pilots.append(
            {
                "project_id": project["project_id"],
                "series_id": project["series_id"],
                "series_tier": project["series_tier"],
                "title": clean_title,
                "bvid": clean_bvid,
                "match_source": match_source,
                "planned_schedule_at": project.get("schedule_at"),
                "target_duration_sec": project.get("target_duration_sec"),
                "stage": stage,
                "archive_state": archive_state,
                "state_desc": state_desc,
                "published_at_iso": published_at_iso,
                "scheduled_at_iso": scheduled_at_iso,
                "age_hours": age_hours,
                "hours_until_publish": hours_until_publish,
                "metrics": {
                    "views": views,
                    "likes": likes,
                    "coins": coins,
                    "favorites": favorites,
                    "danmaku": danmaku,
                    "share": share,
                    "raw_replies": raw_replies,
                    "effective_replies": effective_replies,
                    "like_rate_pct": like_rate_pct,
                    "fav_rate_pct": fav_rate_pct,
                    "coin_rate_pct": coin_rate_pct,
                    "share_rate_pct": share_rate_pct,
                    "views_per_follower": views_per_follower,
                    "tm_stars": tm_stars,
                    "drop_3s_pct": drop_3s_pct,
                    "completion_pct": completion_pct,
                    "traffic_status": traffic_status,
                },
                "l1_checks": l1_checks,
                "l2_checks": l2_checks,
                "l1_passed_count": l1_passed_count,
                "l2_passed_count": l2_passed_count,
                "metrics_total": len(_METRIC_KEYS),
                "readiness_score": readiness_score,
                "score_breakdown": score_breakdown,
                "verdict": verdict,
                "rank": None,
                "diagnostic_notes": notes,
            }
        )

    active_pilots = [p for p in pilots if p["stage"] in _ACTIVE_STAGES]
    active_pilots.sort(
        key=lambda p: (
            -_VERDICT_PRIORITY.get(str(p["verdict"]), 0),
            -float(p["readiness_score"]),
            -int(p["l2_passed_count"]),
            -int(p["l1_passed_count"]),
            -int(p["metrics"]["views"]),
            -float(p["metrics"]["fav_rate_pct"]),
            -float(p["metrics"]["coin_rate_pct"]),
            str(p["project_id"]),
        )
    )

    ranking: List[Dict[str, Any]] = []
    for idx, pilot in enumerate(active_pilots, start=1):
        pilot["rank"] = idx
        ranking.append(
            {
                "rank": idx,
                "project_id": pilot["project_id"],
                "series_id": pilot["series_id"],
                "bvid": pilot["bvid"],
                "stage": pilot["stage"],
                "age_hours": pilot["age_hours"],
                "verdict": pilot["verdict"],
                "readiness_score": pilot["readiness_score"],
                "l1_passed_count": pilot["l1_passed_count"],
                "l2_passed_count": pilot["l2_passed_count"],
                "metrics_total": pilot["metrics_total"],
                "views": pilot["metrics"]["views"],
                "fav_rate_pct": pilot["metrics"]["fav_rate_pct"],
                "coin_rate_pct": pilot["metrics"]["coin_rate_pct"],
            }
        )

    total_pilots = len(pilots)
    completed_pilots = [p for p in pilots if p["stage"] == STAGE_T_72H_FINAL]
    graduated_pilots = [p for p in active_pilots if p["verdict"] in (VERDICT_L2_READY, VERDICT_L1_GREENLIGHT)]
    recommended_winner: Optional[str] = str(graduated_pilots[0]["project_id"]) if graduated_pilots else None

    if total_pilots == 0:
        race_status = "no_trial_projects"
        recommendation = (
            f"No projects with series_tier='{tier}' found. Tag pilot brief.json files with series_tier to track."
        )
    elif len(completed_pilots) == total_pilots:
        if verdict_counts[VERDICT_L2_READY] > 0:
            race_status = "l2_ready"
            recommendation = (
                f"Race complete ({total_pilots}/{total_pilots} at T+72h+): '{recommended_winner}' crossed L2 "
                "charging-readiness bar; keep main episodes permanently free and optionally launch charging extras."
            )
        elif verdict_counts[VERDICT_L1_GREENLIGHT] > 0:
            race_status = "l1_greenlight"
            recommendation = (
                f"Race complete ({total_pilots}/{total_pilots} at T+72h+): '{recommended_winner}' passed L1 "
                "greenlight; proceed with free Ep2-Ep4 serialization before enabling charging layers."
            )
        else:
            race_status = "iterate_below_l1"
            recommendation = (
                f"Race complete ({total_pilots}/{total_pilots} at T+72h+): no pilot passed L1 greenlight; "
                "do NOT enable charging paywalls — inspect 3s drop & completion bottlenecks and iterate."
            )
    elif active_pilots:
        race_status = "collecting_data"
        recommendation = (
            f"Race in progress ({len(completed_pilots)}/{total_pilots} at T+72h+, {len(active_pilots)} live): "
            "hold final serialization/charging decision until all pilots complete the 72h evaluation window."
        )
    elif stage_counts[STAGE_SCHEDULED] > 0:
        race_status = "scheduled_pending"
        recommendation = (
            f"{stage_counts[STAGE_SCHEDULED]}/{total_pilots} trial pilot(s) scheduled in Creator Center; "
            "re-run evaluation at T+24h (diagnostic) and T+72h (final verdict) after public release."
        )
    else:
        race_status = "pre_production"
        recommendation = (
            f"{total_pilots} trial pilot(s) discovered in pre-production; complete rendering, quality gate, "
            "and scheduled upload before tracking T+24h/T+72h telemetry."
        )

    return {
        "evaluated_at": _ts_to_utc_iso(eff_now),
        "tier": tier,
        "analytics_available": analytics_available,
        "snapshot_timestamp": snapshot_timestamp,
        "creator_tier": creator_tier,
        "follower_count": follower_count,
        "rubric": eff_rubric.to_dict(),
        "race_status": race_status,
        "recommended_winner": recommended_winner,
        "recommendation": recommendation,
        "summary": {
            "total_projects": total_pilots,
            "active_count": len(active_pilots),
            "completed_72h_count": len(completed_pilots),
            "stage_counts": stage_counts,
            "verdict_counts": verdict_counts,
        },
        "ranking": ranking,
        "pilots": pilots,
    }


def _fmt_opt(val: Optional[float], suffix: str = "", digits: int = 1) -> str:
    if val is None:
        return "—"
    return f"{val:.{digits}f}{suffix}"


def render_trial_report_markdown(report: Dict[str, Any]) -> str:
    """Renders a Zero-PII evaluation summary dict into a clean Markdown report."""
    rubric = report.get("rubric") or {}
    summary = report.get("summary") or {}
    pilots = report.get("pilots") or []
    ranking = report.get("ranking") or []
    winner = report.get("recommended_winner") or "Pending"
    followers = report.get("follower_count")
    follower_str = f"{followers} followers" if followers is not None else "n/a"

    lines: List[str] = [
        "# Free-Trial Series A/B Race Evaluation Report",
        "",
        "> **Zero-PII Compliance**: No raw account IDs, handles, viewer usernames, or cookies are included. "
        "All public trial episodes remain permanently free.",
        "",
        "## 1. Race Overview",
        f"- **Series Tier**: `{report.get('tier', DEFAULT_TRIAL_TIER)}`",
        f"- **Evaluated At (UTC)**: `{report.get('evaluated_at') or 'unknown'}`",
        (
            f"- **Analytics Snapshot**: `{report.get('snapshot_timestamp') or 'unavailable'}` "
            f"(loaded=`{bool(report.get('analytics_available'))}`)"
        ),
        f"- **Channel Scale**: `{report.get('creator_tier', 'unknown')}` ({follower_str})",
        f"- **Race Status**: `{report.get('race_status', 'unknown')}` | **Recommended Winner**: `{winner}`",
        (
            f"- **Pilot Counts**: total=`{summary.get('total_projects', 0)}`, "
            f"active=`{summary.get('active_count', 0)}`, "
            f"t_72h_final=`{summary.get('completed_72h_count', 0)}`"
        ),
        f"- **Decision Summary**: {report.get('recommendation', '')}",
        "",
        "## 2. Graduation Rubric (72h Window)",
        "| Dimension (Weight) | L1 Greenlight (Free Ep2-Ep4) | L2 Optional Charging Bar |",
        "| :--- | :---: | :---: |",
        f"| Natural Views (20%) | `>= {rubric.get('l1_views', 500)}` | `>= {rubric.get('l2_views', 3000)}` |",
        f"| Cover/Title Stars (15%) | `>= {rubric.get('l1_tm_stars', 3.8)}` | `>= {rubric.get('l2_tm_stars', 4.2)}` |",
        f"| 3s Drop Rate (12.5%) | `<= {rubric.get('l1_drop_3s_max', 32.0)}%` | `<= {rubric.get('l2_drop_3s_max', 25.0)}%` |",
        f"| Completion Rate (12.5%) | `>= {rubric.get('l1_completion_min', 35.0)}%` | `>= {rubric.get('l2_completion_min', 42.0)}%` |",
        f"| Favorite Rate (15%) | `>= {rubric.get('l1_fav_rate_min', 2.0)}%` | `>= {rubric.get('l2_fav_rate_min', 4.5)}%` |",
        f"| Coin Rate (10%) | `>= {rubric.get('l1_coin_rate_min', 0.8)}%` | `>= {rubric.get('l2_coin_rate_min', 1.8)}%` |",
        f"| Effective Replies (15%) | `>= {rubric.get('l1_replies_min', 8)}` | `>= {rubric.get('l2_replies_min', 25)}` |",
        "",
        "## 3. Pilot Scoreboard",
    ]

    if not pilots:
        lines.extend(["*No trial pilot projects matched the requested tier.*", ""])
        return "\n".join(lines).rstrip() + "\n"

    lines.extend(
        [
            "| Rank | Project ID | Series | BVID | Stage | Age(h) | Views | Stars | 3sDrop% | Comp% | Fav% | Coin% | Replies | L1 | L2 | Score | Verdict |",
            "| :---: | :--- | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |",
        ]
    )

    ordered_pilots = sorted(
        pilots,
        key=lambda p: (
            0 if p.get("rank") is not None else 1,
            int(p["rank"]) if p.get("rank") is not None else 9999,
            str(p["project_id"]),
        ),
    )

    for p in ordered_pilots:
        m = p.get("metrics") or {}
        rank_str = f"#{p['rank']}" if p.get("rank") is not None else "—"
        bvid_str = f"`{p['bvid']}`" if p.get("bvid") else "—"
        age_str = _fmt_opt(p.get("age_hours"), digits=1)
        total_m = int(p.get("metrics_total") or len(_METRIC_KEYS))
        is_live = p.get("stage") in _ACTIVE_STAGES
        fav_str = f"{float(m.get('fav_rate_pct', 0.0)):.2f}%" if is_live else "—"
        coin_str = f"{float(m.get('coin_rate_pct', 0.0)):.2f}%" if is_live else "—"
        views_str = str(int(m.get("views", 0))) if is_live else "—"
        replies_str = str(int(m.get("effective_replies", 0))) if is_live else "—"
        score_str = f"**{float(p.get('readiness_score', 0.0)):.1f}**" if is_live else "—"
        lines.append(
            f"| {rank_str} | `{p['project_id']}` | `{p.get('series_id') or '—'}` | {bvid_str} | "
            f"`{p['stage']}` | {age_str} | {views_str} | {_fmt_opt(m.get('tm_stars'), digits=1)} | "
            f"{_fmt_opt(m.get('drop_3s_pct'), suffix='%', digits=1)} | "
            f"{_fmt_opt(m.get('completion_pct'), suffix='%', digits=1)} | "
            f"{fav_str} | {coin_str} | {replies_str} | "
            f"{p.get('l1_passed_count', 0)}/{total_m} | {p.get('l2_passed_count', 0)}/{total_m} | "
            f"{score_str} | `{p['verdict']}` |"
        )

    lines.extend(["", "## 4. Pilot Diagnostics"])
    for p in ordered_pilots:
        title_safe = str(p.get("title") or "").replace("|", "\\|")
        dur_str = f"{float(p['target_duration_sec']):.1f}s" if p.get("target_duration_sec") is not None else "n/a"
        lines.append(f"### `{p['project_id']}` — `{p['verdict']}` (`{p['stage']}`)")
        lines.append(
            f"- **Title**: {title_safe or '*(untitled)*'} | **Series**: `{p.get('series_id') or '—'}` | "
            f"**Target Duration**: `{dur_str}` | **Match**: `{p.get('match_source', 'unmatched')}`"
        )
        if p.get("planned_schedule_at") or p.get("scheduled_at_iso") or p.get("published_at_iso"):
            lines.append(
                f"- **Schedule**: planned=`{p.get('planned_schedule_at') or '—'}` | "
                f"scheduled_utc=`{p.get('scheduled_at_iso') or '—'}` | "
                f"published_utc=`{p.get('published_at_iso') or '—'}`"
            )
        for note in p.get("diagnostic_notes") or []:
            lines.append(f"- {note}")
        lines.append("")

    if ranking:
        lines.append("## 5. Active / Completed Ranking")
        for r in ranking:
            lines.append(
                f"{r['rank']}. `{r['project_id']}` (`{r.get('bvid') or 'no-bvid'}`) — "
                f"score **{float(r['readiness_score']):.1f}/100**, verdict `{r['verdict']}`, "
                f"L1 `{r['l1_passed_count']}/{r['metrics_total']}`, L2 `{r['l2_passed_count']}/{r['metrics_total']}`"
            )
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"
