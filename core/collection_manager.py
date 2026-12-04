"""Data-Driven Bilibili Collection (Official Season / Space Series) Manager.

Provides declarative, idempotent, zero-PII synchronization between a local
collection manifest (`library/collections_manifest.json`) and a Bilibili creator
channel via lightweight HTTPS APIs (no Chromium/Playwright required):

1. Inspect live eligibility for BOTH Official Creator Center Seasons (`合集`,
   via `member.bilibili.com/x/vupre/web/archive/pre` + `/x2/creative/web/seasons`)
   and Space Series (`视频列表`, via `api.bilibili.com/x/series/canCreateSeries`,
   `/x/space/series/list`, `/x/polymer/web-space/seasons_series_list`, and
   direct `/x/series/series` + `/x/series/archives` lookups for known IDs).
2. Resolve desired BVIDs dynamically from explicit manifest lists plus matching
   `projects/*/brief.json` and `library/creative_ledger.json` metadata
   (`series_id`, `series_tier`, `project_id`), cleanly separating live public
   archives (`state == 0`) from scheduled/unpublished entries.
3. Compute an exact idempotent diff (`--dry-run`) and apply mutations (`--apply`)
   with automatic mode selection (`auto | season | series`), strict risk-control
   / captcha / eligibility gate detection, optional manifest ID persistence, and
   live post-apply readback verification.

All returned reports, JSON dumps, and Markdown tables scrub account PII
(`uid`, `mid`, `uname`, cookies, CSRF tokens) to `<REDACTED>` or omit them.
"""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

import requests

from config.settings import CONTENTFLOW_ROOT, PROJECTS_DIR
from core.auth_vault import STANDARD_USER_AGENT, AuthVault

DEFAULT_MANIFEST_PATH: Path = CONTENTFLOW_ROOT / "library" / "collections_manifest.json"
DEFAULT_LEDGER_PATH: Path = CONTENTFLOW_ROOT / "library" / "creative_ledger.json"
DEFAULT_PROJECTS_DIR: Path = PROJECTS_DIR

# Official Bilibili Read / Eligibility Endpoints
BILIBILI_VUPRE_ARCHIVE_PRE_URL = "https://member.bilibili.com/x/vupre/web/archive/pre"
BILIBILI_MEMBER_ARCHIVES_URL = "https://member.bilibili.com/x/web/archives"
BILIBILI_MEMBER_SEASONS_URL = "https://member.bilibili.com/x2/creative/web/seasons"
BILIBILI_MEMBER_SEASON_DETAIL_URL = "https://member.bilibili.com/x2/creative/web/season"
BILIBILI_CAN_CREATE_SERIES_URL = "https://api.bilibili.com/x/series/canCreateSeries"
BILIBILI_SPACE_SERIES_LIST_URL = "https://api.bilibili.com/x/space/series/list"
BILIBILI_SPACE_SEASONS_LIST_URL = "https://api.bilibili.com/x/space/seasons/list"
BILIBILI_POLYMER_SEASONS_SERIES_URL = "https://api.bilibili.com/x/polymer/web-space/seasons_series_list"
BILIBILI_POLYMER_HOME_SEASONS_SERIES_URL = "https://api.bilibili.com/x/polymer/web-space/home/seasons_series"
BILIBILI_SERIES_META_URL = "https://api.bilibili.com/x/series/series"
BILIBILI_SERIES_ARCHIVES_URL = "https://api.bilibili.com/x/series/archives"
BILIBILI_SERIES_REC_ARCHIVES_URL = "https://api.bilibili.com/x/series/recArchivesByKeywords"
BILIBILI_VIEW_URL = "https://api.bilibili.com/x/web-interface/view"

# Official Bilibili Write Endpoints (Space Series + Creator Center Seasons)
BILIBILI_SERIES_CREATE_AND_ADD_URL = "https://api.bilibili.com/x/series/series/createAndAddArchives"
BILIBILI_SERIES_ADD_ARCHIVES_URL = "https://api.bilibili.com/x/series/series/addArchives"
BILIBILI_SERIES_DEL_ARCHIVES_URL = "https://api.bilibili.com/x/series/series/delArchives"
BILIBILI_SERIES_UPDATE_URL = "https://api.bilibili.com/x/series/series/update"
BILIBILI_SERIES_DELETE_URL = "https://api.bilibili.com/x/series/series/delete"
BILIBILI_MEMBER_SEASON_ADD_URL = "https://member.bilibili.com/x2/creative/web/season/add"
BILIBILI_MEMBER_SEASON_EPISODES_ADD_URL = "https://member.bilibili.com/x2/creative/web/season/section/episodes/add"

VALID_MODES: Tuple[str, ...] = ("auto", "season", "series")
REDACTED_TOKEN = "<REDACTED>"

_PII_REDACT_KEYS: Set[str] = {
    "uid",
    "mid",
    "vmid",
    "upmid",
    "up_mid",
    "current_mid",
    "uname",
    "author",
    "owner",
    "dedeuserid",
    "dede_userid",
    "sessdata",
    "bili_jct",
    "csrf",
    "cookie",
    "cookies",
    "face",
    "tel",
    "email",
}

_RISK_CODES: Set[int] = {-352, -412, 412, -509, 21000, 21001}
_AUTH_CODES: Set[int] = {-101, -111, -401}
_RISK_KEYWORDS: Tuple[str, ...] = (
    "风控",
    "验证",
    "captcha",
    "v_voucher",
    "极验",
    "人机",
    "安全校验",
    "风险",
)
_ELIGIBILITY_KEYWORDS: Tuple[str, ...] = (
    "无权限",
    "未开通",
    "等级不足",
    "电磁力",
    "不符合",
    "暂不支持",
    "粉丝数",
    "permission",
    "eligibility",
)


def _as_dict(value: Any) -> Dict[str, Any]:
    """Returns value if it is a dict, otherwise an empty dict."""
    return value if isinstance(value, dict) else {}


def scrub_pii(
    obj: Any,
    *,
    extra_secrets: Sequence[str] = (),
    redact_uid_ints: Sequence[int] = (),
) -> Any:
    """Recursively redacts PII keys and secret values from any JSON-like payload."""
    secrets = [str(s) for s in extra_secrets if s and len(str(s)) >= 3]
    uid_ints = {int(v) for v in redact_uid_ints if isinstance(v, int) and v > 0}

    def _walk(node: Any) -> Any:
        if isinstance(node, dict):
            out: Dict[str, Any] = {}
            for k, v in node.items():
                key_str = str(k)
                if key_str.lower() in _PII_REDACT_KEYS:
                    out[key_str] = REDACTED_TOKEN
                else:
                    out[key_str] = _walk(v)
            return out
        if isinstance(node, list):
            return [_walk(item) for item in node]
        if isinstance(node, tuple):
            return [_walk(item) for item in node]
        if isinstance(node, bool):
            return node
        if isinstance(node, int):
            if node in uid_ints:
                return REDACTED_TOKEN
            return node
        if isinstance(node, str):
            text = node
            for secret in secrets:
                if secret in text:
                    text = text.replace(secret, REDACTED_TOKEN)
            return text
        return node

    return _walk(obj)


def classify_api_error(
    *,
    http_status: int,
    api_code: Optional[int],
    message: str,
    endpoint: str,
) -> Dict[str, Any]:
    """Classifies HTTP/Bilibili API errors into risk/captcha, auth, eligibility, or generic gates."""
    msg_lower = (message or "").lower()
    gate_type = "api_error"
    if http_status in (412, 429) or (api_code in _RISK_CODES) or any(k in msg_lower for k in _RISK_KEYWORDS):
        gate_type = "captcha_or_risk"
    elif http_status == 401 or (api_code in _AUTH_CODES):
        gate_type = "auth_required"
    elif http_status == 403 or any(k in msg_lower for k in _ELIGIBILITY_KEYWORDS):
        gate_type = "eligibility_gate"

    return {
        "gate_type": gate_type,
        "http_status": int(http_status),
        "api_code": api_code,
        "message": str(message or ""),
        "endpoint": endpoint,
    }


def series_state_label(state: Optional[int]) -> str:
    """Maps Bilibili Space Series numeric state to a readable status label."""
    if state == 2:
        return "public"
    if state == 1:
        return "pending_review"
    if state == 0:
        return "deleted_or_inactive"
    if state is None:
        return "unknown"
    return f"state_{state}"


@dataclass
class CollectionSpec:
    """Declarative specification for one channel collection/series bucket."""

    key: str
    name: str
    description: str = ""
    keywords: List[str] = field(default_factory=list)
    series_id: Optional[int] = None
    season_id: Optional[int] = None
    skip_if_empty: bool = False
    bvids: List[str] = field(default_factory=list)
    series_ids: List[str] = field(default_factory=list)
    series_tiers: List[str] = field(default_factory=list)
    project_ids: List[str] = field(default_factory=list)
    cover: str = ""

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CollectionSpec":
        key = str(data.get("key") or "").strip()
        name = str(data.get("name") or "").strip()
        if not key or not name:
            raise ValueError("CollectionSpec requires non-empty 'key' and 'name'")
        raw_sid = data.get("series_id")
        raw_season = data.get("season_id")
        series_id = int(raw_sid) if raw_sid is not None and str(raw_sid).strip() != "" else None
        season_id = int(raw_season) if raw_season is not None and str(raw_season).strip() != "" else None
        return cls(
            key=key,
            name=name,
            description=str(data.get("description") or "").strip(),
            keywords=[str(x).strip() for x in (data.get("keywords") or []) if str(x).strip()],
            series_id=series_id,
            season_id=season_id,
            skip_if_empty=bool(data.get("skip_if_empty", False)),
            bvids=[str(x).strip() for x in (data.get("bvids") or []) if str(x).strip()],
            series_ids=[str(x).strip() for x in (data.get("series_ids") or []) if str(x).strip()],
            series_tiers=[str(x).strip() for x in (data.get("series_tiers") or []) if str(x).strip()],
            project_ids=[str(x).strip() for x in (data.get("project_ids") or []) if str(x).strip()],
            cover=str(data.get("cover") or "").strip(),
        )

    def to_dict(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "key": self.key,
            "name": self.name,
            "description": self.description,
            "keywords": list(self.keywords),
            "series_id": self.series_id,
            "season_id": self.season_id,
            "skip_if_empty": self.skip_if_empty,
            "bvids": list(self.bvids),
            "series_ids": list(self.series_ids),
            "series_tiers": list(self.series_tiers),
            "project_ids": list(self.project_ids),
        }
        if self.cover:
            payload["cover"] = self.cover
        return payload


@dataclass
class CollectionManifest:
    """Top-level declarative collection plan loaded from JSON."""

    version: int = 1
    default_mode: str = "auto"
    collections: List[CollectionSpec] = field(default_factory=list)

    @classmethod
    def load(cls, path: Path) -> "CollectionManifest":
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        default_mode = str(raw.get("default_mode") or "auto").strip().lower()
        if default_mode not in VALID_MODES:
            raise ValueError(f"Unsupported manifest default_mode '{default_mode}'. Must be one of {VALID_MODES}")
        specs = [CollectionSpec.from_dict(item) for item in (raw.get("collections") or [])]
        seen_keys: Set[str] = set()
        for spec in specs:
            if spec.key in seen_keys:
                raise ValueError(f"Duplicate collection key in manifest: '{spec.key}'")
            seen_keys.add(spec.key)
        return cls(
            version=int(raw.get("version") or 1),
            default_mode=default_mode,
            collections=specs,
        )

    def save(self, path: Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": self.version,
            "default_mode": self.default_mode,
            "collections": [spec.to_dict() for spec in self.collections],
        }
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return target


@dataclass
class ArchiveRecord:
    """Minimal sanitized metadata for a creator video archive."""

    bvid: str
    aid: int
    title: str = ""
    state: int = 0
    state_desc: str = ""
    ptime: int = 0
    dtime: Optional[int] = None
    pic: str = ""
    cid: int = 0

    @property
    def is_public(self) -> bool:
        return self.state == 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bvid": self.bvid,
            "aid": self.aid,
            "title": self.title,
            "state": self.state,
            "state_desc": self.state_desc,
            "ptime": self.ptime,
            "dtime": self.dtime,
        }


@dataclass
class RemoteCollection:
    """Normalized live representation of a Bilibili Season or Space Series."""

    kind: str  # "season" or "series"
    remote_id: int
    name: str
    description: str = ""
    keywords: List[str] = field(default_factory=list)
    state: Optional[int] = None
    category: Optional[int] = None
    total_reported: int = 0
    bvids: List[str] = field(default_factory=list)
    aids: List[int] = field(default_factory=list)
    section_id: Optional[int] = None
    visible_in_space_list: bool = False
    source: str = "direct"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "kind": self.kind,
            "id": self.remote_id,
            "name": self.name,
            "description": self.description,
            "keywords": list(self.keywords),
            "state": self.state,
            "state_label": series_state_label(self.state) if self.kind == "series" else "active",
            "category": self.category,
            "total_reported": self.total_reported,
            "archive_count": len(self.bvids),
            "bvids": list(self.bvids),
            "aids": list(self.aids),
            "section_id": self.section_id,
            "visible_in_space_list": self.visible_in_space_list,
            "source": self.source,
        }


def discover_project_catalog(
    projects_dir: Optional[Path] = None,
    ledger_path: Optional[Path] = None,
) -> Dict[str, Dict[str, Any]]:
    """Discovers project_id -> {series_id, series_tier, bvid} from briefs & ledger."""
    catalog: Dict[str, Dict[str, Any]] = {}

    if projects_dir and Path(projects_dir).is_dir():
        for pdir in sorted(Path(projects_dir).iterdir()):
            if not pdir.is_dir():
                continue
            brief_file = pdir / "brief.json"
            if not brief_file.is_file():
                continue
            try:
                data = json.loads(brief_file.read_text(encoding="utf-8"))
            except Exception:
                continue
            if not isinstance(data, dict):
                continue
            cs = _as_dict(data.get("creative_spec"))
            pid = str(data.get("project_id") or pdir.name).strip()
            catalog[pid] = {
                "project_id": pid,
                "series_id": str(data.get("series_id") or cs.get("series_id") or "").strip(),
                "series_tier": str(data.get("series_tier") or cs.get("series_tier") or "").strip(),
                "bvid": str(data.get("bvid") or cs.get("bvid") or "").strip(),
            }

    if ledger_path and Path(ledger_path).is_file():
        try:
            raw_ledger = json.loads(Path(ledger_path).read_text(encoding="utf-8"))
        except Exception:
            raw_ledger = {}
        episodes = raw_ledger.get("episodes") if isinstance(raw_ledger, dict) else []
        if isinstance(episodes, list):
            for ep in episodes:
                if not isinstance(ep, dict):
                    continue
                pid = str(ep.get("project_id") or "").strip()
                if not pid:
                    continue
                entry = catalog.setdefault(
                    pid,
                    {"project_id": pid, "series_id": "", "series_tier": "", "bvid": ""},
                )
                ep_sid = str(ep.get("series_id") or "").strip()
                ep_tier = str(ep.get("series_tier") or "").strip()
                ep_bvid = str(ep.get("bvid") or "").strip()
                if ep_sid and not entry["series_id"]:
                    entry["series_id"] = ep_sid
                if ep_tier and not entry["series_tier"]:
                    entry["series_tier"] = ep_tier
                if ep_bvid and not entry["bvid"]:
                    entry["bvid"] = ep_bvid

    return catalog


def load_archives_from_analytics(analytics_path: Path) -> Tuple[Dict[str, ArchiveRecord], Dict[str, Any]]:
    """Loads public & scheduled archives from an offline Bilibili analytics snapshot."""
    raw = json.loads(Path(analytics_path).read_text(encoding="utf-8"))
    archives_map: Dict[str, ArchiveRecord] = {}
    for item in raw.get("archives") or []:
        if not isinstance(item, dict):
            continue
        bvid = str(item.get("bvid") or "").strip()
        aid_raw = item.get("aid")
        if not bvid or aid_raw is None:
            continue
        try:
            aid = int(aid_raw)
        except (TypeError, ValueError):
            continue
        dtime_raw = item.get("dtime")
        dtime = int(dtime_raw) if dtime_raw is not None else None
        archives_map[bvid] = ArchiveRecord(
            bvid=bvid,
            aid=aid,
            title=str(item.get("title") or "").strip(),
            state=int(item.get("state", 0)),
            state_desc=str(item.get("state_desc") or "").strip(),
            ptime=int(item.get("ptime") or 0),
            dtime=dtime,
            pic=str(item.get("pic") or "").strip(),
        )
    raw_acc = raw.get("account") if isinstance(raw.get("account"), dict) else {}
    account_summary = {
        "uid": REDACTED_TOKEN,
        "logged_in": bool(raw_acc.get("logged_in", False)),
        "level": raw_acc.get("level"),
        "follower": raw_acc.get("follower"),
        "source": "offline_analytics",
    }
    return archives_map, account_summary


def resolve_collection_targets(
    manifest: CollectionManifest,
    archives_by_bvid: Dict[str, ArchiveRecord],
    project_catalog: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Resolves manifest rules into ordered public targets, deferred BVIDs, and coverage stats."""
    catalog = project_catalog or {}
    per_collection: Dict[str, Dict[str, Any]] = {}
    bvid_owners: Dict[str, List[str]] = {}

    for spec in manifest.collections:
        ordered_bvids: List[str] = []
        seen_bvids: Set[str] = set()
        pending_projects: List[str] = []

        def _add_bvid(bv: str) -> None:
            bv_clean = bv.strip()
            if bv_clean and bv_clean not in seen_bvids:
                seen_bvids.add(bv_clean)
                ordered_bvids.append(bv_clean)

        for bv in spec.bvids:
            _add_bvid(bv)

        spec_series_ids = set(spec.series_ids)
        spec_series_tiers = set(spec.series_tiers)
        spec_project_ids = set(spec.project_ids)

        for pid, meta in sorted(catalog.items()):
            matched = (
                pid in spec_project_ids
                or (bool(meta.get("series_id")) and meta["series_id"] in spec_series_ids)
                or (bool(meta.get("series_tier")) and meta["series_tier"] in spec_series_tiers)
            )
            if not matched:
                continue
            bvid = str(meta.get("bvid") or "").strip()
            if bvid:
                _add_bvid(bvid)
            else:
                pending_projects.append(pid)

        public_targets: List[ArchiveRecord] = []
        deferred_scheduled: List[str] = []
        unknown_bvids: List[str] = []

        for bv in ordered_bvids:
            bvid_owners.setdefault(bv, []).append(spec.key)
            rec = archives_by_bvid.get(bv)
            if rec is None:
                unknown_bvids.append(bv)
            elif rec.is_public:
                public_targets.append(rec)
            else:
                deferred_scheduled.append(bv)

        per_collection[spec.key] = {
            "spec": spec,
            "desired_bvids": ordered_bvids,
            "public_targets": public_targets,
            "deferred_scheduled_bvids": deferred_scheduled,
            "unknown_bvids": unknown_bvids,
            "pending_projects": sorted(set(pending_projects)),
        }

    all_public_bvids = sorted(bv for bv, rec in archives_by_bvid.items() if rec.is_public)
    covered_public: Set[str] = set()
    for info in per_collection.values():
        for rec in info["public_targets"]:
            covered_public.add(rec.bvid)

    uncovered_public = [bv for bv in all_public_bvids if bv not in covered_public]
    duplicate_assignments = {bv: owners for bv, owners in sorted(bvid_owners.items()) if len(owners) > 1}

    return {
        "per_collection": per_collection,
        "coverage": {
            "total_public": len(all_public_bvids),
            "covered_public": len(covered_public),
            "uncovered_public_count": len(uncovered_public),
            "uncovered_public_bvids": uncovered_public,
            "coverage_pct": round((len(covered_public) / len(all_public_bvids) * 100.0), 2)
            if all_public_bvids
            else 100.0,
            "duplicate_manifest_assignments": duplicate_assignments,
        },
    }


class BilibiliCollectionManager:
    """Zero-PII HTTP client and idempotent synchronizer for Bilibili Seasons & Space Series."""

    def __init__(
        self,
        *,
        vault: Optional[AuthVault] = None,
        cookies: Optional[Dict[str, str]] = None,
        session: Optional[requests.Session] = None,
        timeout: float = 15.0,
    ) -> None:
        self.vault = vault or AuthVault()
        self.cookies: Dict[str, str] = dict(cookies) if cookies is not None else self.vault.load_bilibili_cookies()
        self.session: requests.Session = session or requests.Session()
        self.timeout = float(timeout)

    @property
    def _uid(self) -> str:
        return str(self.cookies.get("DedeUserID") or "").strip()

    @property
    def _csrf(self) -> str:
        return str(self.cookies.get("bili_jct") or "").strip()

    def _secret_tokens(self) -> Tuple[List[str], List[int]]:
        secrets: List[str] = []
        uid_ints: List[int] = []
        for k in ("DedeUserID", "SESSDATA", "bili_jct", "DedeUserID__ckMd5", "sid"):
            val = str(self.cookies.get(k) or "").strip()
            if val:
                secrets.append(val)
        if self._uid.isdigit():
            uid_ints.append(int(self._uid))
        return secrets, uid_ints

    def sanitize(self, payload: Any) -> Any:
        secrets, uid_ints = self._secret_tokens()
        return scrub_pii(payload, extra_secrets=secrets, redact_uid_ints=uid_ints)

    def _space_headers(self) -> Dict[str, str]:
        referer = f"https://space.bilibili.com/{self._uid}/lists" if self._uid else "https://space.bilibili.com/"
        return {
            "User-Agent": STANDARD_USER_AGENT,
            "Referer": referer,
            "Origin": "https://space.bilibili.com",
            "Accept": "application/json, text/plain, */*",
        }

    def _member_headers(self) -> Dict[str, str]:
        return {
            "User-Agent": STANDARD_USER_AGENT,
            "Referer": "https://member.bilibili.com/platform/upload-manager/ep",
            "Origin": "https://member.bilibili.com",
            "Accept": "application/json, text/plain, */*",
        }

    def _get_json(
        self,
        url: str,
        *,
        params: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> Tuple[int, Dict[str, Any]]:
        resp = self.session.get(
            url,
            params=params or {},
            cookies=self.cookies,
            headers=headers or self._space_headers(),
            timeout=self.timeout,
        )
        try:
            body = resp.json()
            if not isinstance(body, dict):
                body = {"code": -1, "message": "non-object JSON response"}
        except Exception:
            body = {"code": -1, "message": f"non-JSON response (HTTP {resp.status_code})"}
        return resp.status_code, body

    def _post_form_json(
        self,
        url: str,
        *,
        data: Dict[str, Any],
        params: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> Tuple[int, Dict[str, Any]]:
        hdrs = dict(headers or self._space_headers())
        hdrs["Content-Type"] = "application/x-www-form-urlencoded"
        resp = self.session.post(
            url,
            params=params or {},
            data=data,
            cookies=self.cookies,
            headers=hdrs,
            timeout=self.timeout,
        )
        try:
            body = resp.json()
            if not isinstance(body, dict):
                body = {"code": -1, "message": "non-object JSON response"}
        except Exception:
            body = {"code": -1, "message": f"non-JSON response (HTTP {resp.status_code})"}
        return resp.status_code, body

    def _post_json(
        self,
        url: str,
        *,
        json_body: Dict[str, Any],
        params: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> Tuple[int, Dict[str, Any]]:
        hdrs = dict(headers or self._member_headers())
        hdrs["Content-Type"] = "application/json"
        resp = self.session.post(
            url,
            params=params or {},
            json=json_body,
            cookies=self.cookies,
            headers=hdrs,
            timeout=self.timeout,
        )
        try:
            body = resp.json()
            if not isinstance(body, dict):
                body = {"code": -1, "message": "non-object JSON response"}
        except Exception:
            body = {"code": -1, "message": f"non-JSON response (HTTP {resp.status_code})"}
        return resp.status_code, body

    # ------------------------------------------------------------------
    # Read-Only Eligibility & Live Inventory
    # ------------------------------------------------------------------

    def fetch_eligibility(self) -> Dict[str, Any]:
        """Checks live eligibility for Official Seasons (合集) and Space Series (视频列表)."""
        official_season_enabled = False
        space_series_enabled = False
        space_series_fans_threshold: Optional[int] = None
        account_info: Dict[str, Any] = {
            "uid": REDACTED_TOKEN,
            "logged_in": bool(self._uid and self.cookies.get("SESSDATA")),
            "level": None,
            "follower": None,
        }
        checks: Dict[str, Any] = {}

        # 1. Creator Center Official Seasons check
        http_pre, pre_body = self._get_json(BILIBILI_VUPRE_ARCHIVE_PRE_URL, headers=self._member_headers())
        pre_code = pre_body.get("code")
        pre_data = _as_dict(pre_body.get("data"))
        if http_pre == 200 and pre_code == 0:
            official_season_enabled = bool(pre_data.get("season", False))
            myinfo = _as_dict(pre_data.get("myinfo"))
            if myinfo:
                account_info["logged_in"] = True
                account_info["level"] = myinfo.get("level")
                account_info["follower"] = myinfo.get("follower")
        checks["creator_vupre_season"] = {
            "http_status": http_pre,
            "code": pre_code,
            "enabled": official_season_enabled,
        }

        # 2. Space Series eligibility check
        if self._uid:
            http_can, can_body = self._get_json(
                BILIBILI_CAN_CREATE_SERIES_URL,
                params={"mid": self._uid},
                headers=self._space_headers(),
            )
            can_code = can_body.get("code")
            can_data = _as_dict(can_body.get("data"))
            if http_can == 200 and can_code == 0:
                space_series_enabled = bool(can_data.get("is_can_create_series", False))
                if can_data.get("fans_count") is not None:
                    space_series_fans_threshold = int(can_data["fans_count"])
            checks["space_can_create_series"] = {
                "http_status": http_can,
                "code": can_code,
                "enabled": space_series_enabled,
                "fans_count_threshold": space_series_fans_threshold,
            }
        else:
            checks["space_can_create_series"] = {
                "http_status": 0,
                "code": -101,
                "enabled": False,
                "fans_count_threshold": None,
            }

        recommended_mode: Optional[str] = None
        if official_season_enabled:
            recommended_mode = "season"
        elif space_series_enabled:
            recommended_mode = "series"

        return {
            "account": account_info,
            "official_season_enabled": official_season_enabled,
            "space_series_enabled": space_series_enabled,
            "space_series_fans_threshold": space_series_fans_threshold,
            "recommended_mode": recommended_mode,
            "checks": checks,
        }

    def fetch_creator_archives(self, *, max_pages: int = 20, page_size: int = 50) -> Dict[str, ArchiveRecord]:
        """Fetches all public and non-public creator archives via Creator Center API."""
        records: Dict[str, ArchiveRecord] = {}
        for status_filter in ("pubed", "is_pubing,not_pubed"):
            for pn in range(1, max(1, max_pages) + 1):
                http_code, body = self._get_json(
                    BILIBILI_MEMBER_ARCHIVES_URL,
                    params={"status": status_filter, "pn": pn, "ps": page_size},
                    headers=self._member_headers(),
                )
                if http_code != 200 or body.get("code") != 0:
                    break
                data = _as_dict(body.get("data"))
                audits = data.get("arc_audits") or []
                if not audits:
                    break
                for row in audits:
                    if not isinstance(row, dict):
                        continue
                    arc = _as_dict(row.get("Archive"))
                    bvid = str(arc.get("bvid") or "").strip()
                    aid_raw = arc.get("aid")
                    if not bvid or aid_raw is None:
                        continue
                    try:
                        aid = int(aid_raw)
                    except (TypeError, ValueError):
                        continue
                    dtime_raw = arc.get("dtime")
                    dtime = int(dtime_raw) if dtime_raw else None
                    videos = row.get("Videos") if isinstance(row.get("Videos"), list) else []
                    cid = 0
                    if videos and isinstance(videos[0], dict) and videos[0].get("cid"):
                        try:
                            cid = int(videos[0]["cid"])
                        except (TypeError, ValueError):
                            cid = 0
                    records[bvid] = ArchiveRecord(
                        bvid=bvid,
                        aid=aid,
                        title=str(arc.get("title") or "").strip(),
                        state=int(arc.get("state", 0)),
                        state_desc=str(arc.get("state_desc") or "").strip(),
                        ptime=int(arc.get("ptime") or 0),
                        dtime=dtime,
                        pic=str(arc.get("cover") or "").strip(),
                        cid=cid,
                    )
                page_info = _as_dict(data.get("page"))
                total_count = int(page_info.get("count") or 0)
                if len(audits) < page_size or (total_count > 0 and pn * page_size >= total_count):
                    break
        return records

    def fetch_official_seasons(self, *, page_size: int = 30) -> List[RemoteCollection]:
        """Fetches official Creator Center Seasons (合集) and their episode BVIDs/AIDs."""
        seasons: List[RemoteCollection] = []
        http_code, body = self._get_json(
            BILIBILI_MEMBER_SEASONS_URL,
            params={"pn": 1, "ps": page_size, "order": "mtime", "sort": "desc", "draft": 1},
            headers=self._member_headers(),
        )
        if http_code != 200 or body.get("code") != 0:
            return seasons
        data = _as_dict(body.get("data"))
        raw_seasons = data.get("seasons") or []
        for entry in raw_seasons:
            if not isinstance(entry, dict):
                continue
            s_obj = _as_dict(entry.get("season")) or entry
            sid_raw = s_obj.get("id") or s_obj.get("season_id")
            if sid_raw is None:
                continue
            season_id = int(sid_raw)
            name = str(s_obj.get("title") or s_obj.get("name") or "").strip()
            desc = str(s_obj.get("desc") or s_obj.get("description") or "").strip()
            total_rep = int(s_obj.get("epCount") or s_obj.get("total") or 0)

            section_id: Optional[int] = None
            bvids: List[str] = []
            aids: List[int] = []
            d_http, d_body = self._get_json(
                BILIBILI_MEMBER_SEASON_DETAIL_URL,
                params={"id": season_id},
                headers=self._member_headers(),
            )
            if d_http == 200 and d_body.get("code") == 0 and isinstance(d_body.get("data"), dict):
                d_data = d_body["data"]
                sections = d_data.get("sections") or []
                if isinstance(sections, dict):
                    sections = sections.get("sections") or []
                if isinstance(sections, list):
                    for sec in sections:
                        if not isinstance(sec, dict):
                            continue
                        if section_id is None and sec.get("id") is not None:
                            section_id = int(sec["id"])
                        for ep in sec.get("episodes") or []:
                            if not isinstance(ep, dict):
                                continue
                            bv = str(ep.get("bvid") or "").strip()
                            aid_val = ep.get("aid")
                            if bv and bv not in bvids:
                                bvids.append(bv)
                            if aid_val is not None:
                                aid_int = int(aid_val)
                                if aid_int not in aids:
                                    aids.append(aid_int)

            seasons.append(
                RemoteCollection(
                    kind="season",
                    remote_id=season_id,
                    name=name,
                    description=desc,
                    total_reported=total_rep or len(bvids),
                    bvids=bvids,
                    aids=aids,
                    section_id=section_id,
                    visible_in_space_list=True,
                    source="creator_seasons",
                )
            )
        return seasons

    def fetch_series_detail(
        self,
        series_id: int,
        *,
        visible_in_space_list: bool = False,
        source: str = "direct",
    ) -> Optional[RemoteCollection]:
        """Fetches exact metadata and full paginated archive membership for one Space Series."""
        http_meta, meta_body = self._get_json(
            BILIBILI_SERIES_META_URL,
            params={"series_id": int(series_id)},
            headers=self._space_headers(),
        )
        if http_meta != 200 or meta_body.get("code") != 0:
            return None
        meta_data = _as_dict(meta_body.get("data"))
        meta = _as_dict(meta_data.get("meta"))
        if not meta or meta.get("series_id") is None:
            return None

        bvids: List[str] = []
        aids: List[int] = []
        seen_aids: Set[int] = set()
        if self._uid:
            for pn in range(1, 21):
                http_arc, arc_body = self._get_json(
                    BILIBILI_SERIES_ARCHIVES_URL,
                    params={
                        "mid": self._uid,
                        "current_mid": self._uid,
                        "series_id": int(series_id),
                        "only_normal": "true",
                        "sort": "asc",
                        "pn": pn,
                        "ps": 50,
                    },
                    headers=self._space_headers(),
                )
                if http_arc != 200 or arc_body.get("code") != 0:
                    break
                arc_data = _as_dict(arc_body.get("data"))
                items = arc_data.get("archives") or []
                if not items:
                    break
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    aid_raw = item.get("aid")
                    bv = str(item.get("bvid") or "").strip()
                    if aid_raw is not None:
                        aid_int = int(aid_raw)
                        if aid_int not in seen_aids:
                            seen_aids.add(aid_int)
                            aids.append(aid_int)
                            if bv:
                                bvids.append(bv)
                    elif bv and bv not in bvids:
                        bvids.append(bv)
                page_obj = _as_dict(arc_data.get("page"))
                total = int(page_obj.get("total") or 0)
                if len(items) < 50 or (total > 0 and len(aids) >= total):
                    break

        raw_kw = meta.get("keywords") or []
        keywords = [str(k).strip() for k in raw_kw if str(k).strip()]
        return RemoteCollection(
            kind="series",
            remote_id=int(meta["series_id"]),
            name=str(meta.get("name") or "").strip(),
            description=str(meta.get("description") or "").strip(),
            keywords=keywords,
            state=int(meta["state"]) if meta.get("state") is not None else None,
            category=int(meta["category"]) if meta.get("category") is not None else None,
            total_reported=int(meta.get("total") or len(bvids)),
            bvids=bvids,
            aids=aids,
            visible_in_space_list=visible_in_space_list,
            source=source,
        )

    def fetch_space_series(
        self,
        *,
        known_series_ids: Iterable[int] = (),
    ) -> Tuple[List[RemoteCollection], Dict[str, Any]]:
        """Discovers Space Series via Space list APIs plus direct lookups for manifest-known IDs."""
        visible_ids: List[int] = []
        visible_set: Set[int] = set()
        diagnostics: Dict[str, Any] = {
            "space_series_list_total": 0,
            "polymer_list_total": 0,
            "polymer_home_total": 0,
        }

        if self._uid:
            # 1. Owner Space Series list (/x/space/series/list)
            for pn in range(1, 11):
                h1, b1 = self._get_json(
                    BILIBILI_SPACE_SERIES_LIST_URL,
                    params={"mid": self._uid, "page_num": pn, "page_size": 20},
                    headers=self._space_headers(),
                )
                if h1 != 200 or b1.get("code") != 0:
                    break
                d1 = _as_dict(b1.get("data"))
                page1 = _as_dict(d1.get("page"))
                if pn == 1:
                    diagnostics["space_series_list_total"] = int(page1.get("total") or 0)
                items1 = d1.get("list") or []
                if not items1:
                    break
                for it in items1:
                    meta = _as_dict(_as_dict(it).get("meta"))
                    if meta.get("series_id") is not None:
                        sid = int(meta["series_id"])
                        if sid not in visible_set:
                            visible_set.add(sid)
                            visible_ids.append(sid)
                if len(items1) < 20:
                    break

            # 2. Public polymer seasons_series_list cross-check
            h2, b2 = self._get_json(
                BILIBILI_POLYMER_SEASONS_SERIES_URL,
                params={"mid": self._uid, "page_num": 1, "page_size": 20},
                headers=self._space_headers(),
            )
            if h2 == 200 and b2.get("code") == 0:
                il2 = _as_dict(_as_dict(b2.get("data")).get("items_lists"))
                diagnostics["polymer_list_total"] = int(_as_dict(il2.get("page")).get("total") or 0)
                for it in il2.get("series_list") or []:
                    meta = _as_dict(_as_dict(it).get("meta"))
                    if meta.get("series_id") is not None:
                        sid = int(meta["series_id"])
                        if sid not in visible_set:
                            visible_set.add(sid)
                            visible_ids.append(sid)

            # 3. Home seasons_series total cross-check (reveals state=1 pending-review count)
            h3, b3 = self._get_json(
                BILIBILI_POLYMER_HOME_SEASONS_SERIES_URL,
                params={"mid": self._uid, "page_num": 1, "page_size": 20},
                headers=self._space_headers(),
            )
            if h3 == 200 and b3.get("code") == 0:
                il3 = _as_dict(_as_dict(b3.get("data")).get("items_lists"))
                diagnostics["polymer_home_total"] = int(_as_dict(il3.get("page")).get("total") or 0)

        ordered_ids: List[int] = list(visible_ids)
        seen_ids: Set[int] = set(visible_ids)
        for known_id in known_series_ids:
            sid_int = int(known_id)
            if sid_int not in seen_ids:
                seen_ids.add(sid_int)
                ordered_ids.append(sid_int)

        series_list: List[RemoteCollection] = []
        for sid in ordered_ids:
            is_vis = sid in visible_set
            detail = self.fetch_series_detail(
                sid,
                visible_in_space_list=is_vis,
                source="space_list" if is_vis else "manifest_direct",
            )
            if detail is not None:
                series_list.append(detail)
        return series_list, diagnostics

    def inspect_live(
        self,
        manifest: Optional[CollectionManifest] = None,
        *,
        projects_dir: Optional[Path] = None,
        ledger_path: Optional[Path] = None,
    ) -> Dict[str, Any]:
        """Performs a strictly read-only live inspection of Seasons, Space Series, and coverage."""
        eligibility = self.fetch_eligibility()
        archives = self.fetch_creator_archives()
        seasons = self.fetch_official_seasons()
        known_series_ids = [s.series_id for s in (manifest.collections if manifest else []) if s.series_id is not None]
        series_list, series_diag = self.fetch_space_series(known_series_ids=known_series_ids)

        public_archives = [rec for rec in archives.values() if rec.is_public]
        scheduled_archives = [rec for rec in archives.values() if not rec.is_public]

        assigned_online_bvids: Set[str] = set()
        for col in [*seasons, *series_list]:
            assigned_online_bvids.update(col.bvids)

        online_public_bvids = sorted(rec.bvid for rec in public_archives)
        covered_online = [bv for bv in online_public_bvids if bv in assigned_online_bvids]
        uncovered_online = [bv for bv in online_public_bvids if bv not in assigned_online_bvids]

        report: Dict[str, Any] = {
            "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
            "action": "inspect",
            "account": eligibility["account"],
            "eligibility": {
                "official_season_enabled": eligibility["official_season_enabled"],
                "space_series_enabled": eligibility["space_series_enabled"],
                "space_series_fans_threshold": eligibility["space_series_fans_threshold"],
                "recommended_mode": eligibility["recommended_mode"],
                "checks": eligibility["checks"],
            },
            "archives_summary": {
                "public_count": len(public_archives),
                "scheduled_or_pending_count": len(scheduled_archives),
                "total_count": len(archives),
            },
            "official_seasons": [s.to_dict() for s in seasons],
            "space_series": [s.to_dict() for s in series_list],
            "space_series_diagnostics": series_diag,
            "online_coverage": {
                "total_public": len(online_public_bvids),
                "in_any_collection": len(covered_online),
                "uncovered_count": len(uncovered_online),
                "uncovered_bvids": uncovered_online,
                "coverage_pct": round((len(covered_online) / len(online_public_bvids) * 100.0), 2)
                if online_public_bvids
                else 100.0,
            },
        }

        if manifest is not None:
            catalog = discover_project_catalog(projects_dir=projects_dir, ledger_path=ledger_path)
            resolved = resolve_collection_targets(manifest, archives, catalog)
            report["manifest_coverage"] = resolved["coverage"]

        return self.sanitize(report)

    # ------------------------------------------------------------------
    # Idempotent Planning (--dry-run) & Live Execution (--apply)
    # ------------------------------------------------------------------

    def _resolve_active_mode(
        self,
        requested_mode: str,
        eligibility: Dict[str, Any],
    ) -> Tuple[Optional[str], Optional[str]]:
        mode = (requested_mode or "auto").strip().lower()
        if mode not in VALID_MODES:
            raise ValueError(f"Unsupported mode '{mode}'. Choose from {VALID_MODES}")

        season_ok = bool(eligibility.get("official_season_enabled", False))
        series_ok = bool(eligibility.get("space_series_enabled", False))

        if mode == "auto":
            if season_ok:
                return "season", None
            if series_ok:
                return "series", None
            return None, "neither_season_nor_series_enabled"
        if mode == "season":
            if not season_ok:
                return "season", "official_season_not_enabled"
            return "season", None
        if mode == "series":
            if not series_ok:
                return "series", "space_series_not_enabled"
            return "series", None
        return None, "invalid_mode"

    def _match_remote(
        self,
        spec: CollectionSpec,
        active_mode: str,
        remote_collections: List[RemoteCollection],
    ) -> Optional[RemoteCollection]:
        target_id = spec.season_id if active_mode == "season" else spec.series_id
        if target_id is not None:
            for col in remote_collections:
                if col.kind == active_mode and col.remote_id == target_id:
                    return col
        for col in remote_collections:
            if col.kind == active_mode and col.name == spec.name:
                return col
        return None

    def plan_sync(
        self,
        manifest: CollectionManifest,
        *,
        mode: str = "auto",
        projects_dir: Optional[Path] = None,
        ledger_path: Optional[Path] = None,
        offline_analytics: Optional[Path] = None,
        repair_drafts: bool = False,
    ) -> Dict[str, Any]:
        """Computes an idempotent diff plan against live Bilibili state (or offline snapshot)."""
        if offline_analytics is not None:
            archives, account_info = load_archives_from_analytics(offline_analytics)
            eligibility: Dict[str, Any] = {
                "account": account_info,
                "official_season_enabled": False,
                "space_series_enabled": True,
                "space_series_fans_threshold": 0,
                "recommended_mode": "series",
                "checks": {"offline_mode": True},
            }
            seasons: List[RemoteCollection] = []
            series_list: List[RemoteCollection] = []
            series_diag: Dict[str, Any] = {"offline_mode": True}
        else:
            eligibility = self.fetch_eligibility()
            archives = self.fetch_creator_archives()
            seasons = self.fetch_official_seasons()
            known_ids = [s.series_id for s in manifest.collections if s.series_id is not None]
            series_list, series_diag = self.fetch_space_series(known_series_ids=known_ids)

        requested_mode = mode or manifest.default_mode or "auto"
        active_mode, blocked_reason = self._resolve_active_mode(requested_mode, eligibility)
        remote_pool = seasons if active_mode == "season" else series_list

        catalog = discover_project_catalog(projects_dir=projects_dir, ledger_path=ledger_path)
        resolved = resolve_collection_targets(manifest, archives, catalog)

        operations: List[Dict[str, Any]] = []
        counts = {
            "create": 0,
            "add_archives": 0,
            "recreate_public": 0,
            "noop": 0,
            "deferred_empty": 0,
            "blocked": 0,
        }

        for spec in manifest.collections:
            target_info = resolved["per_collection"][spec.key]
            public_targets: List[ArchiveRecord] = target_info["public_targets"]
            deferred_bvids: List[str] = target_info["deferred_scheduled_bvids"]
            pending_projects: List[str] = target_info["pending_projects"]
            unknown_bvids: List[str] = target_info["unknown_bvids"]

            remote = self._match_remote(spec, active_mode or "series", remote_pool) if active_mode else None
            existing_bvids = list(remote.bvids) if remote else []
            existing_aids_set = set(remote.aids) if remote else set()
            existing_bvids_set = set(existing_bvids)

            missing_records = [
                rec for rec in public_targets if rec.bvid not in existing_bvids_set and rec.aid not in existing_aids_set
            ]
            missing_bvids = [rec.bvid for rec in missing_records]
            missing_aids = [rec.aid for rec in missing_records]
            desired_aids = [rec.aid for rec in public_targets]

            if blocked_reason is not None:
                action = "blocked"
            elif remote is None:
                if not public_targets and spec.skip_if_empty:
                    action = "deferred_empty"
                elif not public_targets:
                    action = "deferred_empty"
                else:
                    action = "create"
            elif (
                repair_drafts
                and active_mode == "series"
                and remote.state == 1
                and not remote.visible_in_space_list
                and bool(public_targets)
            ):
                action = "recreate_public"
            elif missing_records:
                action = "add_archives"
            else:
                action = "noop"

            counts[action] += 1
            operations.append(
                {
                    "key": spec.key,
                    "name": spec.name,
                    "description": spec.description,
                    "keywords": list(spec.keywords),
                    "mode": active_mode,
                    "action": action,
                    "skip_if_empty": spec.skip_if_empty,
                    "remote_id": remote.remote_id if remote else None,
                    "remote_state": remote.state if remote else None,
                    "remote_state_label": series_state_label(remote.state)
                    if (remote and remote.kind == "series")
                    else ("active" if remote else None),
                    "remote_section_id": remote.section_id if remote else None,
                    "remote_visible_in_space_list": remote.visible_in_space_list if remote else False,
                    "existing_count": len(existing_bvids),
                    "existing_bvids": existing_bvids,
                    "desired_public_count": len(public_targets),
                    "desired_public_bvids": [rec.bvid for rec in public_targets],
                    "desired_public_aids": desired_aids,
                    "missing_public_count": len(missing_bvids),
                    "missing_public_bvids": missing_bvids,
                    "missing_public_aids": missing_aids,
                    "deferred_scheduled_bvids": deferred_bvids,
                    "pending_projects": pending_projects,
                    "unknown_bvids": unknown_bvids,
                    "cover": spec.cover or (public_targets[0].pic if public_targets else ""),
                }
            )

        plan: Dict[str, Any] = {
            "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
            "action": "dry_run",
            "requested_mode": requested_mode,
            "active_mode": active_mode,
            "blocked_reason": blocked_reason,
            "account": eligibility["account"],
            "eligibility": {
                "official_season_enabled": eligibility["official_season_enabled"],
                "space_series_enabled": eligibility["space_series_enabled"],
                "space_series_fans_threshold": eligibility["space_series_fans_threshold"],
                "recommended_mode": eligibility["recommended_mode"],
            },
            "archives_summary": {
                "public_count": sum(1 for r in archives.values() if r.is_public),
                "scheduled_or_pending_count": sum(1 for r in archives.values() if not r.is_public),
                "total_count": len(archives),
            },
            "space_series_diagnostics": series_diag,
            "manifest_coverage": resolved["coverage"],
            "summary": counts,
            "operations": operations,
        }
        return self.sanitize(plan)

    def _create_space_series(
        self,
        *,
        name: str,
        description: str,
        keywords: Sequence[str],
        aids: Sequence[int],
    ) -> Tuple[Optional[int], Optional[Dict[str, Any]]]:
        if not self._uid or not self._csrf:
            return None, classify_api_error(
                http_status=401,
                api_code=-101,
                message="Missing DedeUserID or bili_jct cookie",
                endpoint=BILIBILI_SERIES_CREATE_AND_ADD_URL,
            )
        payload = {
            "mid": self._uid,
            "name": name,
            "keywords": ",".join(keywords),
            "description": description,
            "aids": ",".join(str(a) for a in aids),
            "csrf": self._csrf,
        }
        http_code, body = self._post_form_json(
            BILIBILI_SERIES_CREATE_AND_ADD_URL,
            data=payload,
            params={"csrf": self._csrf},
            headers=self._space_headers(),
        )
        api_code = body.get("code")
        if http_code != 200 or api_code != 0:
            return None, classify_api_error(
                http_status=http_code,
                api_code=int(api_code) if isinstance(api_code, int) else None,
                message=str(body.get("message") or body.get("msg") or ""),
                endpoint=BILIBILI_SERIES_CREATE_AND_ADD_URL,
            )
        raw_data = body.get("data")
        if isinstance(raw_data, dict) and raw_data.get("series_id") is not None:
            return int(raw_data["series_id"]), None
        if isinstance(raw_data, int) and raw_data > 0:
            return int(raw_data), None
        return None, classify_api_error(
            http_status=http_code,
            api_code=-1,
            message="createAndAddArchives succeeded without returning series_id",
            endpoint=BILIBILI_SERIES_CREATE_AND_ADD_URL,
        )

    def _add_space_series_archives(
        self,
        *,
        series_id: int,
        aids: Sequence[int],
    ) -> Optional[Dict[str, Any]]:
        if not self._uid or not self._csrf:
            return classify_api_error(
                http_status=401,
                api_code=-101,
                message="Missing DedeUserID or bili_jct cookie",
                endpoint=BILIBILI_SERIES_ADD_ARCHIVES_URL,
            )
        payload = {
            "mid": self._uid,
            "series_id": str(series_id),
            "aids": ",".join(str(a) for a in aids),
            "csrf": self._csrf,
        }
        http_code, body = self._post_form_json(
            BILIBILI_SERIES_ADD_ARCHIVES_URL,
            data=payload,
            params={"csrf": self._csrf},
            headers=self._space_headers(),
        )
        api_code = body.get("code")
        if http_code != 200 or api_code != 0:
            return classify_api_error(
                http_status=http_code,
                api_code=int(api_code) if isinstance(api_code, int) else None,
                message=str(body.get("message") or body.get("msg") or ""),
                endpoint=BILIBILI_SERIES_ADD_ARCHIVES_URL,
            )
        return None

    def _delete_space_series(self, *, series_id: int) -> Optional[Dict[str, Any]]:
        if not self._uid or not self._csrf:
            return classify_api_error(
                http_status=401,
                api_code=-101,
                message="Missing DedeUserID or bili_jct cookie",
                endpoint=BILIBILI_SERIES_DELETE_URL,
            )
        payload = {
            "mid": self._uid,
            "series_id": str(series_id),
            "csrf": self._csrf,
        }
        http_code, body = self._post_form_json(
            BILIBILI_SERIES_DELETE_URL,
            data=payload,
            params={"csrf": self._csrf},
            headers=self._space_headers(),
        )
        api_code = body.get("code")
        if http_code != 200 or api_code != 0:
            return classify_api_error(
                http_status=http_code,
                api_code=int(api_code) if isinstance(api_code, int) else None,
                message=str(body.get("message") or body.get("msg") or ""),
                endpoint=BILIBILI_SERIES_DELETE_URL,
            )
        return None

    def _create_official_season(
        self,
        *,
        title: str,
        description: str,
        cover: str,
    ) -> Tuple[Optional[int], Optional[int], Optional[Dict[str, Any]]]:
        if not self._csrf:
            return (
                None,
                None,
                classify_api_error(
                    http_status=401,
                    api_code=-101,
                    message="Missing bili_jct cookie",
                    endpoint=BILIBILI_MEMBER_SEASON_ADD_URL,
                ),
            )
        payload = {
            "title": title,
            "desc": description,
            "cover": cover,
            "season_price": "0",
            "csrf": self._csrf,
        }
        http_code, body = self._post_form_json(
            BILIBILI_MEMBER_SEASON_ADD_URL,
            data=payload,
            params={"csrf": self._csrf},
            headers=self._member_headers(),
        )
        api_code = body.get("code")
        if http_code != 200 or api_code != 0:
            return (
                None,
                None,
                classify_api_error(
                    http_status=http_code,
                    api_code=int(api_code) if isinstance(api_code, int) else None,
                    message=str(body.get("message") or body.get("msg") or ""),
                    endpoint=BILIBILI_MEMBER_SEASON_ADD_URL,
                ),
            )
        raw_data = body.get("data")
        season_id: Optional[int] = None
        if isinstance(raw_data, int) and raw_data > 0:
            season_id = raw_data
        elif isinstance(raw_data, dict):
            sid = raw_data.get("id") or raw_data.get("season_id")
            if sid is not None:
                season_id = int(sid)
        if season_id is None:
            return (
                None,
                None,
                classify_api_error(
                    http_status=http_code,
                    api_code=-1,
                    message="season/add succeeded without returning season_id",
                    endpoint=BILIBILI_MEMBER_SEASON_ADD_URL,
                ),
            )

        # Fetch default section_id for the newly created season
        section_id: Optional[int] = None
        d_http, d_body = self._get_json(
            BILIBILI_MEMBER_SEASON_DETAIL_URL,
            params={"id": season_id},
            headers=self._member_headers(),
        )
        if d_http == 200 and d_body.get("code") == 0 and isinstance(d_body.get("data"), dict):
            sections = d_body["data"].get("sections") or []
            if isinstance(sections, dict):
                sections = sections.get("sections") or []
            if isinstance(sections, list) and sections and isinstance(sections[0], dict):
                if sections[0].get("id") is not None:
                    section_id = int(sections[0]["id"])
        return season_id, section_id, None

    def _add_official_season_episodes(
        self,
        *,
        section_id: int,
        records: Sequence[ArchiveRecord],
    ) -> Optional[Dict[str, Any]]:
        if not self._csrf:
            return classify_api_error(
                http_status=401,
                api_code=-101,
                message="Missing bili_jct cookie",
                endpoint=BILIBILI_MEMBER_SEASON_EPISODES_ADD_URL,
            )
        episodes_payload: List[Dict[str, Any]] = []
        for rec in records:
            cid = rec.cid
            if cid <= 0:
                v_http, v_body = self._get_json(
                    BILIBILI_VIEW_URL,
                    params={"bvid": rec.bvid},
                    headers=self._space_headers(),
                )
                if v_http == 200 and v_body.get("code") == 0 and isinstance(v_body.get("data"), dict):
                    cid = int(v_body["data"].get("cid") or 0)
            episodes_payload.append({"aid": rec.aid, "cid": cid, "title": rec.title})

        http_code, body = self._post_json(
            BILIBILI_MEMBER_SEASON_EPISODES_ADD_URL,
            json_body={"sectionId": int(section_id), "episodes": episodes_payload},
            params={"csrf": self._csrf},
            headers=self._member_headers(),
        )
        api_code = body.get("code")
        if http_code != 200 or api_code != 0:
            return classify_api_error(
                http_status=http_code,
                api_code=int(api_code) if isinstance(api_code, int) else None,
                message=str(body.get("message") or body.get("msg") or ""),
                endpoint=BILIBILI_MEMBER_SEASON_EPISODES_ADD_URL,
            )
        return None

    def apply_sync(
        self,
        manifest: CollectionManifest,
        *,
        mode: str = "auto",
        projects_dir: Optional[Path] = None,
        ledger_path: Optional[Path] = None,
        manifest_path: Optional[Path] = None,
        save_manifest: bool = True,
        repair_drafts: bool = False,
    ) -> Dict[str, Any]:
        """Executes idempotent collection sync against live Bilibili APIs and verifies readback."""
        plan = self.plan_sync(
            manifest,
            mode=mode,
            projects_dir=projects_dir,
            ledger_path=ledger_path,
            repair_drafts=repair_drafts,
        )
        active_mode = plan["active_mode"]
        blocked_reason = plan["blocked_reason"]

        if blocked_reason is not None or active_mode is None:
            result = dict(plan)
            result["action"] = "apply"
            result["applied"] = False
            result["halted_gate"] = {
                "gate_type": "eligibility_gate",
                "reason": blocked_reason or "no_mode_available",
            }
            result["results"] = []
            result["verified_readback"] = None
            result["all_verified"] = False
            return self.sanitize(result)

        # Needed for official season episode titles/cids if mode == "season"
        archives_map = self.fetch_creator_archives() if active_mode == "season" else {}
        spec_by_key = {spec.key: spec for spec in manifest.collections}
        manifest_mutated = False
        halted_gate: Optional[Dict[str, Any]] = None
        results: List[Dict[str, Any]] = []

        for op in plan["operations"]:
            key = op["key"]
            action = op["action"]
            spec = spec_by_key[key]

            if halted_gate is not None:
                results.append(
                    {
                        "key": key,
                        "name": op["name"],
                        "action": action,
                        "status": "skipped_after_gate",
                        "remote_id": op["remote_id"],
                    }
                )
                continue

            if action in ("noop", "deferred_empty"):
                results.append(
                    {
                        "key": key,
                        "name": op["name"],
                        "action": action,
                        "status": action,
                        "remote_id": op["remote_id"],
                        "added_bvids": [],
                    }
                )
                continue

            if active_mode == "series":
                if action == "create":
                    new_sid, err = self._create_space_series(
                        name=spec.name,
                        description=spec.description,
                        keywords=spec.keywords,
                        aids=op["missing_public_aids"],
                    )
                    if err is not None:
                        halted_gate = err
                        results.append(
                            {
                                "key": key,
                                "name": spec.name,
                                "action": action,
                                "status": "failed",
                                "error": err,
                            }
                        )
                        continue
                    spec.series_id = new_sid
                    manifest_mutated = True
                    results.append(
                        {
                            "key": key,
                            "name": spec.name,
                            "action": action,
                            "status": "created",
                            "remote_id": new_sid,
                            "added_bvids": list(op["missing_public_bvids"]),
                        }
                    )
                elif action == "add_archives":
                    target_sid = int(op["remote_id"])
                    err = self._add_space_series_archives(
                        series_id=target_sid,
                        aids=op["missing_public_aids"],
                    )
                    if err is not None:
                        halted_gate = err
                        results.append(
                            {
                                "key": key,
                                "name": spec.name,
                                "action": action,
                                "status": "failed",
                                "remote_id": target_sid,
                                "error": err,
                            }
                        )
                        continue
                    if spec.series_id != target_sid:
                        spec.series_id = target_sid
                        manifest_mutated = True
                    results.append(
                        {
                            "key": key,
                            "name": spec.name,
                            "action": action,
                            "status": "updated",
                            "remote_id": target_sid,
                            "added_bvids": list(op["missing_public_bvids"]),
                        }
                    )
                elif action == "recreate_public":
                    old_sid = int(op["remote_id"])
                    del_err = self._delete_space_series(series_id=old_sid)
                    if del_err is not None:
                        halted_gate = del_err
                        results.append(
                            {
                                "key": key,
                                "name": spec.name,
                                "action": action,
                                "status": "failed",
                                "remote_id": old_sid,
                                "error": del_err,
                            }
                        )
                        continue
                    new_sid, create_err = self._create_space_series(
                        name=spec.name,
                        description=spec.description,
                        keywords=spec.keywords,
                        aids=op["desired_public_aids"],
                    )
                    if create_err is not None:
                        halted_gate = create_err
                        results.append(
                            {
                                "key": key,
                                "name": spec.name,
                                "action": action,
                                "status": "failed",
                                "replaced_id": old_sid,
                                "error": create_err,
                            }
                        )
                        continue
                    spec.series_id = new_sid
                    manifest_mutated = True
                    results.append(
                        {
                            "key": key,
                            "name": spec.name,
                            "action": action,
                            "status": "recreated_public",
                            "replaced_id": old_sid,
                            "remote_id": new_sid,
                            "added_bvids": list(op["desired_public_bvids"]),
                        }
                    )
            elif active_mode == "season":
                target_records = [archives_map[bv] for bv in op["missing_public_bvids"] if bv in archives_map]
                if action == "create":
                    new_season_id, section_id, err = self._create_official_season(
                        title=spec.name,
                        description=spec.description,
                        cover=op["cover"],
                    )
                    if err is not None or new_season_id is None:
                        halted_gate = err or {"gate_type": "api_error", "message": "failed to create season"}
                        results.append(
                            {
                                "key": key,
                                "name": spec.name,
                                "action": action,
                                "status": "failed",
                                "error": halted_gate,
                            }
                        )
                        continue
                    spec.season_id = new_season_id
                    manifest_mutated = True
                    if section_id is not None and target_records:
                        ep_err = self._add_official_season_episodes(
                            section_id=section_id,
                            records=target_records,
                        )
                        if ep_err is not None:
                            halted_gate = ep_err
                            results.append(
                                {
                                    "key": key,
                                    "name": spec.name,
                                    "action": action,
                                    "status": "partial_failed",
                                    "remote_id": new_season_id,
                                    "error": ep_err,
                                }
                            )
                            continue
                    results.append(
                        {
                            "key": key,
                            "name": spec.name,
                            "action": action,
                            "status": "created",
                            "remote_id": new_season_id,
                            "added_bvids": list(op["missing_public_bvids"]),
                        }
                    )
                elif action == "add_archives":
                    target_season_id = int(op["remote_id"])
                    target_section_id = op.get("remote_section_id")
                    if target_section_id is None:
                        halted_gate = {
                            "gate_type": "api_error",
                            "message": f"Missing section_id for season {target_season_id}",
                        }
                        results.append(
                            {
                                "key": key,
                                "name": spec.name,
                                "action": action,
                                "status": "failed",
                                "remote_id": target_season_id,
                                "error": halted_gate,
                            }
                        )
                        continue
                    ep_err = self._add_official_season_episodes(
                        section_id=int(target_section_id),
                        records=target_records,
                    )
                    if ep_err is not None:
                        halted_gate = ep_err
                        results.append(
                            {
                                "key": key,
                                "name": spec.name,
                                "action": action,
                                "status": "failed",
                                "remote_id": target_season_id,
                                "error": ep_err,
                            }
                        )
                        continue
                    results.append(
                        {
                            "key": key,
                            "name": spec.name,
                            "action": action,
                            "status": "updated",
                            "remote_id": target_season_id,
                            "added_bvids": list(op["missing_public_bvids"]),
                        }
                    )

        manifest_saved = False
        if save_manifest and manifest_mutated and manifest_path is not None:
            manifest.save(manifest_path)
            manifest_saved = True

        # Live post-apply readback verification
        readback = self.plan_sync(
            manifest,
            mode=active_mode,
            projects_dir=projects_dir,
            ledger_path=ledger_path,
        )
        verification_rows: List[Dict[str, Any]] = []
        all_verified = halted_gate is None
        for op in readback["operations"]:
            if op["desired_public_count"] == 0 and op["skip_if_empty"]:
                verified = True
            else:
                verified = op["remote_id"] is not None and op["missing_public_count"] == 0
            if not verified:
                all_verified = False
            verification_rows.append(
                {
                    "key": op["key"],
                    "name": op["name"],
                    "remote_id": op["remote_id"],
                    "remote_state": op["remote_state"],
                    "remote_state_label": op["remote_state_label"],
                    "online_count": op["existing_count"],
                    "expected_public_count": op["desired_public_count"],
                    "missing_after_apply": op["missing_public_bvids"],
                    "deferred_scheduled_count": len(op["deferred_scheduled_bvids"]),
                    "verified": verified,
                }
            )

        out: Dict[str, Any] = {
            "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
            "action": "apply",
            "requested_mode": plan["requested_mode"],
            "active_mode": active_mode,
            "blocked_reason": None,
            "account": plan["account"],
            "eligibility": plan["eligibility"],
            "applied": halted_gate is None,
            "halted_gate": halted_gate,
            "manifest_saved": manifest_saved,
            "results": results,
            "verified_readback": {
                "collections": verification_rows,
                "archives_summary": readback["archives_summary"],
                "manifest_coverage": readback["manifest_coverage"],
            },
            "all_verified": all_verified,
        }
        return self.sanitize(out)


def render_collection_report_markdown(report: Dict[str, Any]) -> str:
    """Renders a zero-PII Markdown summary for inspect, dry-run, or apply reports."""
    action = str(report.get("action") or "inspect")
    elig = report.get("eligibility") or {}
    arc_sum = report.get("archives_summary") or (report.get("verified_readback") or {}).get("archives_summary") or {}

    lines: List[str] = [
        f"# Bilibili Collection Sync Report (`{action}`)",
        "",
        f"- **Timestamp**: `{report.get('timestamp', '')}`",
        f"- **Official Seasons (`合集`) Eligible**: `{elig.get('official_season_enabled', False)}`",
        f"- **Space Series (`视频列表`) Eligible**: `{elig.get('space_series_enabled', False)}`",
        f"- **Recommended / Active Mode**: `{report.get('active_mode') or elig.get('recommended_mode') or 'none'}`",
        f"- **Archives**: `{arc_sum.get('public_count', 0)}` public / "
        f"`{arc_sum.get('scheduled_or_pending_count', 0)}` scheduled / `{arc_sum.get('total_count', 0)}` total",
    ]

    if report.get("blocked_reason"):
        lines.append(f"- **Blocked Reason**: `{report['blocked_reason']}`")
    if report.get("halted_gate"):
        gate = report["halted_gate"]
        lines.append(
            f"- **Halted Gate**: `{gate.get('gate_type')}` ({gate.get('message') or gate.get('reason') or ''})"
        )

    if action == "inspect":
        cov = report.get("online_coverage") or {}
        lines.extend(
            [
                f"- **Online Public Coverage**: `{cov.get('in_any_collection', 0)}/{cov.get('total_public', 0)}` "
                f"(`{cov.get('coverage_pct', 0.0)}%`)",
                "",
                "## Online Collections",
                "",
                "| Kind | ID | Name | State | Archives | Visible in Space List |",
                "| --- | --- | --- | --- | ---: | --- |",
            ]
        )
        all_cols = [*(report.get("official_seasons") or []), *(report.get("space_series") or [])]
        if all_cols:
            for c in all_cols:
                lines.append(
                    f"| `{c.get('kind')}` | `{c.get('id')}` | {c.get('name')} | "
                    f"`{c.get('state_label')}` | {c.get('archive_count', 0)} | `{c.get('visible_in_space_list')}` |"
                )
        else:
            lines.append("| — | — | *(none)* | — | 0 | `False` |")
    elif action == "dry_run":
        cov = report.get("manifest_coverage") or {}
        lines.extend(
            [
                f"- **Manifest Public Coverage**: `{cov.get('covered_public', 0)}/{cov.get('total_public', 0)}` "
                f"(`{cov.get('coverage_pct', 0.0)}%`)",
                "",
                "## Planned Operations",
                "",
                "| Key | Name | Action | Remote ID | Existing | Missing Public | Deferred Scheduled |",
                "| --- | --- | --- | --- | ---: | ---: | ---: |",
            ]
        )
        for op in report.get("operations") or []:
            rid = op["remote_id"] if op["remote_id"] is not None else "*(new)*"
            lines.append(
                f"| `{op['key']}` | {op['name']} | `{op['action']}` | `{rid}` | "
                f"{op['existing_count']} | {op['missing_public_count']} | {len(op['deferred_scheduled_bvids'])} |"
            )
    elif action == "apply":
        rb = report.get("verified_readback") or {}
        cov = rb.get("manifest_coverage") or {}
        lines.extend(
            [
                f"- **Applied**: `{report.get('applied', False)}` | **All Verified**: `{report.get('all_verified', False)}` "
                f"| **Manifest Saved**: `{report.get('manifest_saved', False)}`",
                f"- **Manifest Public Coverage**: `{cov.get('covered_public', 0)}/{cov.get('total_public', 0)}` "
                f"(`{cov.get('coverage_pct', 0.0)}%`)",
                "",
                "## Post-Apply Readback Verification",
                "",
                "| Key | Name | Remote ID | State | Online / Expected | Deferred | Verified |",
                "| --- | --- | --- | --- | --- | ---: | --- |",
            ]
        )
        for row in rb.get("collections") or []:
            rid = row["remote_id"] if row["remote_id"] is not None else "—"
            state_lbl = row.get("remote_state_label") or "—"
            lines.append(
                f"| `{row['key']}` | {row['name']} | `{rid}` | `{state_lbl}` | "
                f"{row['online_count']}/{row['expected_public_count']} | "
                f"{row['deferred_scheduled_count']} | `{row['verified']}` |"
            )

    lines.append("")
    return "\n".join(lines)
