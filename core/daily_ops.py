"""Unified Zero-PII Daily Publish Ops Runner for ContentFlow (K30).

Orchestrates the 4 post-publish operational steps in a safe, deterministic order:
  1. Analytics refresh (via `BilibiliAnalytics`, or cached redacted snapshot in
     `--offline` mode / on refresh fallback).
  2. Pinned comments verification & sync (reusing `MatrixPublisher.sync_live_pinned_comments`
     in read-only `--dry-run` mode unless `--apply` is explicitly enabled; skipped cleanly
     in `--offline` mode).
  3. Collections / Space Series sync (via `core.collection_manager` in `--dry-run` mode
     unless `--apply` is explicitly enabled, supporting `--offline` dry-run against cached
     analytics).
  4. Free-Trial A/B/C race evaluation (via `core.trial_evaluator.evaluate_trial_projects`,
     reporting pilot counts, lifecycle stages, race status, and T+24h/T+72h alerts).

Design Guarantees:
  - Safe by Default: Read-only dry-run semantics unless `options.apply=True`.
  - Graceful Per-Step Error Isolation: If any step raises (network, auth, I/O), a
    scrubbed error record is captured, `ok` becomes `False`, and remaining steps still run.
  - Strict Zero-PII Output Contract: Never emits raw `uid`, `mid`, `vmid`, `uname`,
    `author`, `owner`, `cookies`, `csrf`, `bili_jct`, `sessdata`, `@mentions`, viewer
    comments, or local host home paths in JSON or Markdown.
  - K21 Open-Source Cleanliness: Zero hardcoded private channel IDs, titles, or BVIDs.
"""

from __future__ import annotations

import datetime as dt
import inspect
import json
import re
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple, Union

from config.settings import PROJECTS_DIR
from core.collection_manager import (
    DEFAULT_LEDGER_PATH,
    DEFAULT_MANIFEST_PATH,
    REDACTED_TOKEN,
    VALID_MODES,
    BilibiliCollectionManager,
    CollectionManifest,
)
from core.trial_evaluator import (
    DEFAULT_ANALYTICS_SNAPSHOT,
    DEFAULT_TRIAL_TIER,
    STAGE_T_24H_DIAGNOSTIC,
    STAGE_T_72H_FINAL,
    STAGE_T_LT_24H,
    VERDICT_ITERATE_BELOW_L1,
    VERDICT_L1_GREENLIGHT,
    VERDICT_L2_READY,
    evaluate_trial_projects,
)

STEP_ORDER: Tuple[str, ...] = ("analytics", "pins", "collections", "trials")

_FORBIDDEN_PII_KEYS: Set[str] = {
    "uid",
    "mid",
    "vmid",
    "upmid",
    "up_mid",
    "current_mid",
    "uname",
    "author",
    "owner",
    "requester",
    "dedeuserid",
    "dede_userid",
    "dedeuserid__ckmd5",
    "sessdata",
    "bili_jct",
    "csrf",
    "cookie",
    "cookies",
    "face",
    "tel",
    "email",
    "recent_comments",
    "snapshot_json",
    "snapshot_md",
}

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_MENTION_RE = re.compile(r"@[\w\-\.\u4e00-\u9fff]+")
_SECRET_KV_RE = re.compile(
    r"(?i)\b(SESSDATA|bili_jct|DedeUserID(?:__ckMd5)?|csrf|cookie|cookies|token|sid|uid|mid|vmid|uname)\s*([:=])\s*([^\s,;\"'&)}\]]+)"
)


@dataclass
class DailyOpsOptions:
    """Configuration options for the unified daily post-publish ops runner."""

    apply: bool = False
    offline: bool = False
    tier: str = DEFAULT_TRIAL_TIER
    collection_mode: str = "auto"
    skip_analytics: bool = False
    skip_pins: bool = False
    skip_collections: bool = False
    skip_trials: bool = False

    def validate(self) -> None:
        mode = str(self.collection_mode or "auto").strip().lower()
        if mode not in VALID_MODES:
            raise ValueError(f"Unsupported collection_mode '{self.collection_mode}'. Must be one of {VALID_MODES}")
        self.collection_mode = mode
        if self.apply and self.offline:
            raise ValueError("--offline cannot be combined with --apply")

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _as_dict(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _to_nonneg_int(value: Any) -> int:
    if value is None or isinstance(value, bool):
        return 0
    try:
        return max(0, int(float(value)))
    except (TypeError, ValueError):
        return 0


def _classify_creator_tier(followers: Optional[int]) -> str:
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


def _ts_to_utc_iso(ts: float) -> str:
    return dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc).isoformat()


def _collect_cookie_secrets(cookies: Optional[Dict[str, Any]]) -> Tuple[Set[str], Set[int]]:
    secrets: Set[str] = set()
    uid_ints: Set[int] = set()
    if not isinstance(cookies, dict):
        return secrets, uid_ints
    for key in ("DedeUserID", "SESSDATA", "bili_jct", "DedeUserID__ckMd5", "sid"):
        val = str(cookies.get(key) or "").strip()
        if val and val != REDACTED_TOKEN and len(val) >= 4:
            secrets.add(val)
    raw_uid = str(cookies.get("DedeUserID") or "").strip()
    if raw_uid.isdigit():
        uid_int = int(raw_uid)
        if uid_int >= 1000:
            uid_ints.add(uid_int)
    return secrets, uid_ints


def _collect_snapshot_secrets(snapshot: Dict[str, Any]) -> Tuple[Set[str], Set[int]]:
    secrets: Set[str] = set()
    uid_ints: Set[int] = set()
    acc = _as_dict(snapshot.get("account"))
    for key in ("uid", "mid", "vmid", "uname", "dede_userid", "author", "owner", "cookies", "cookie"):
        raw = acc.get(key)
        if isinstance(raw, int) and not isinstance(raw, bool) and raw >= 1000:
            uid_ints.add(raw)
        val = str(raw or "").strip()
        if val and val != REDACTED_TOKEN and len(val) >= 4:
            secrets.add(val)
            if val.isdigit() and int(val) >= 1000:
                uid_ints.add(int(val))

    for arc in snapshot.get("archives") or []:
        if not isinstance(arc, dict):
            continue
        for cm in arc.get("recent_comments") or []:
            if not isinstance(cm, dict):
                continue
            c_uname = str(cm.get("uname") or "").strip()
            if c_uname and c_uname != REDACTED_TOKEN and len(c_uname) >= 5:
                secrets.add(c_uname)

    for directive in snapshot.get("optimization_directives") or []:
        if not isinstance(directive, dict):
            continue
        req = str(directive.get("requester") or "").strip()
        if req and req != REDACTED_TOKEN and len(req) >= 5:
            secrets.add(req)

    return secrets, uid_ints


def scrub_text(
    text: str,
    *,
    extra_secrets: Iterable[str] = (),
    path_replacements: Sequence[Tuple[str, str]] = (),
) -> str:
    """Scrubs secrets, cookie/ID key-value pairs, emails, @mentions, and local paths from text."""
    cleaned = str(text or "")

    # Replace explicit local filesystem paths before general token scrubbing.
    for raw_path, replacement in sorted(path_replacements, key=lambda pair: len(pair[0]), reverse=True):
        if raw_path and raw_path in cleaned:
            cleaned = cleaned.replace(raw_path, replacement)

    home_str = str(Path.home())
    if home_str and len(home_str) > 1 and home_str in cleaned:
        cleaned = cleaned.replace(home_str, "~")

    for secret in sorted({str(s) for s in extra_secrets if s and str(s) != REDACTED_TOKEN}, key=len, reverse=True):
        if len(secret) >= 3 and secret in cleaned:
            cleaned = cleaned.replace(secret, REDACTED_TOKEN)

    cleaned = _SECRET_KV_RE.sub(rf"\1\2{REDACTED_TOKEN}", cleaned)
    cleaned = _EMAIL_RE.sub(REDACTED_TOKEN, cleaned)
    cleaned = _MENTION_RE.sub("", cleaned)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    return cleaned.strip()


def scrub_daily_ops_payload(
    obj: Any,
    *,
    extra_secrets: Iterable[str] = (),
    redact_uid_ints: Iterable[int] = (),
    path_replacements: Sequence[Tuple[str, str]] = (),
) -> Any:
    """Recursively drops forbidden PII keys and scrubs secrets/@mentions/paths from any payload."""
    secrets_list = tuple(
        sorted({str(s) for s in extra_secrets if s and str(s) != REDACTED_TOKEN}, key=len, reverse=True)
    )
    uid_int_set = {int(v) for v in redact_uid_ints if isinstance(v, int) and not isinstance(v, bool) and v > 0}

    def _walk(node: Any) -> Any:
        if isinstance(node, dict):
            out: Dict[str, Any] = {}
            for k, v in node.items():
                key_str = str(k)
                if key_str.lower() in _FORBIDDEN_PII_KEYS:
                    continue
                out[key_str] = _walk(v)
            return out
        if isinstance(node, list):
            return [_walk(item) for item in node]
        if isinstance(node, tuple):
            return [_walk(item) for item in node]
        if isinstance(node, bool):
            return node
        if isinstance(node, int):
            if node in uid_int_set:
                return REDACTED_TOKEN
            return node
        if isinstance(node, str):
            return scrub_text(node, extra_secrets=secrets_list, path_replacements=path_replacements)
        return node

    return _walk(obj)


def _format_scrubbed_error(
    exc: BaseException,
    *,
    extra_secrets: Iterable[str] = (),
    path_replacements: Sequence[Tuple[str, str]] = (),
) -> str:
    detail = scrub_text(str(exc), extra_secrets=extra_secrets, path_replacements=path_replacements)
    err_type = type(exc).__name__
    return f"{err_type}: {detail}" if detail else err_type


def _build_path_replacements(paths: Sequence[Optional[Path]]) -> List[Tuple[str, str]]:
    replacements: List[Tuple[str, str]] = []
    seen: Set[str] = set()
    for p in paths:
        if p is None:
            continue
        p_str = str(p)
        if p_str and p_str not in seen:
            seen.add(p_str)
            replacements.append((p_str, p.name or "<path>"))
        parent_str = str(p.parent)
        if parent_str and parent_str not in {"/", ".", ""} and parent_str not in seen:
            seen.add(parent_str)
            replacements.append((parent_str, "<dir>"))
    return replacements


def _summarize_analytics_snapshot(
    snapshot: Dict[str, Any],
    *,
    source: str,
    status: str,
    ok: bool,
    snapshot_saved: bool = False,
    fallback_used: bool = False,
    error: Optional[str] = None,
) -> Dict[str, Any]:
    acc = _as_dict(snapshot.get("account"))
    raw_follower = acc.get("follower")
    follower: Optional[int] = _to_nonneg_int(raw_follower) if raw_follower is not None else None

    raw_archives = snapshot.get("archives")
    archives_list = [a for a in raw_archives if isinstance(a, dict)] if isinstance(raw_archives, list) else []

    raw_summary = _as_dict(snapshot.get("archives_summary"))
    if raw_summary:
        pubed = _to_nonneg_int(raw_summary.get("pubed"))
        is_pubing = _to_nonneg_int(raw_summary.get("is_pubing"))
        not_pubed = _to_nonneg_int(raw_summary.get("not_pubed"))
        total_arcs = _to_nonneg_int(raw_summary.get("total")) or len(archives_list)
    else:
        pubed = sum(1 for a in archives_list if int(a.get("state", 0)) == 0)
        is_pubing = sum(
            1 for a in archives_list if int(a.get("state", 0)) < 0 and "退回" not in str(a.get("state_desc") or "")
        )
        not_pubed = max(0, len(archives_list) - pubed - is_pubing)
        total_arcs = len(archives_list)

    raw_totals = _as_dict(snapshot.get("totals"))
    if raw_totals:
        totals = {
            "view": _to_nonneg_int(raw_totals.get("view")),
            "like": _to_nonneg_int(raw_totals.get("like")),
            "coin": _to_nonneg_int(raw_totals.get("coin")),
            "favorite": _to_nonneg_int(raw_totals.get("favorite")),
            "danmaku": _to_nonneg_int(raw_totals.get("danmaku")),
            "reply": _to_nonneg_int(raw_totals.get("reply")),
            "share": _to_nonneg_int(raw_totals.get("share")),
        }
    else:
        totals = {"view": 0, "like": 0, "coin": 0, "favorite": 0, "danmaku": 0, "reply": 0, "share": 0}
        for arc in archives_list:
            stat = _as_dict(arc.get("stat"))
            for k in totals:
                totals[k] += _to_nonneg_int(stat.get(k))

    raw_directives = snapshot.get("optimization_directives")
    directives_count = len(raw_directives) if isinstance(raw_directives, list) else 0

    step: Dict[str, Any] = {
        "status": status,
        "ok": ok,
        "skipped": False,
        "source": source,
        "snapshot_available": True,
        "snapshot_saved": snapshot_saved,
        "fallback_used": fallback_used,
        "timestamp": str(snapshot.get("timestamp") or "") or None,
        "logged_in": bool(acc.get("logged_in", False)),
        "level": acc.get("level"),
        "follower": follower,
        "creator_tier": _classify_creator_tier(follower),
        "archives_summary": {
            "pubed": pubed,
            "is_pubing": is_pubing,
            "not_pubed": not_pubed,
            "total": total_arcs,
        },
        "totals": totals,
        "directives_count": directives_count,
    }
    if error:
        step["error"] = error
    return step


def _load_json_object(path: Path) -> Dict[str, Any]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Expected JSON object in {path.name}")
    return raw


def _run_analytics_step(
    options: DailyOpsOptions,
    *,
    analytics_path: Path,
    analytics_path_explicit: bool,
    analytics_client: Optional[Any],
    extra_secrets: Set[str],
    redact_uid_ints: Set[int],
    path_replacements: Sequence[Tuple[str, str]],
) -> Tuple[Dict[str, Any], Path, Optional[Dict[str, Any]]]:
    """Step 1: Refresh Bilibili analytics (or load redacted cached snapshot)."""
    if options.skip_analytics:
        return (
            {
                "status": "skipped",
                "ok": True,
                "skipped": True,
                "source": "skipped",
                "snapshot_available": analytics_path.is_file(),
                "snapshot_saved": False,
                "fallback_used": False,
            },
            analytics_path,
            None,
        )

    if options.offline:
        if not analytics_path.is_file():
            return (
                {
                    "status": "snapshot_missing",
                    "ok": True,
                    "skipped": False,
                    "source": "unavailable",
                    "snapshot_available": False,
                    "snapshot_saved": False,
                    "fallback_used": False,
                    "warning": "Cached analytics snapshot not found in offline mode.",
                },
                analytics_path,
                None,
            )
        try:
            snap = _load_json_object(analytics_path)
            s_toks, s_uids = _collect_snapshot_secrets(snap)
            extra_secrets.update(s_toks)
            redact_uid_ints.update(s_uids)
            return (
                _summarize_analytics_snapshot(
                    snap,
                    source="cached_snapshot",
                    status="cached",
                    ok=True,
                ),
                analytics_path,
                snap,
            )
        except Exception as exc:
            return (
                {
                    "status": "error",
                    "ok": False,
                    "skipped": False,
                    "source": "unavailable",
                    "snapshot_available": False,
                    "snapshot_saved": False,
                    "fallback_used": False,
                    "error": _format_scrubbed_error(
                        exc, extra_secrets=extra_secrets, path_replacements=path_replacements
                    ),
                },
                analytics_path,
                None,
            )

    # Online refresh path
    client = analytics_client
    if client is None:
        from core.analytics import BilibiliAnalytics

        client = BilibiliAnalytics()
    c_toks, c_uids = _collect_cookie_secrets(getattr(client, "cookies", None))
    extra_secrets.update(c_toks)
    redact_uid_ints.update(c_uids)

    try:
        report = client.generate_report(save_snapshot=bool(options.apply))
        if not isinstance(report, dict):
            raise ValueError("BilibiliAnalytics.generate_report returned non-dict payload")
        s_toks, s_uids = _collect_snapshot_secrets(report)
        extra_secrets.update(s_toks)
        redact_uid_ints.update(s_uids)

        effective_path = analytics_path
        saved_json = report.get("snapshot_json")
        if options.apply and not analytics_path_explicit and saved_json:
            cand = Path(str(saved_json))
            if cand.is_file():
                effective_path = cand

        return (
            _summarize_analytics_snapshot(
                report,
                source="live",
                status="refreshed",
                ok=True,
                snapshot_saved=bool(options.apply and saved_json),
            ),
            effective_path,
            report,
        )
    except Exception as exc:
        err_str = _format_scrubbed_error(exc, extra_secrets=extra_secrets, path_replacements=path_replacements)
        if analytics_path.is_file():
            try:
                snap = _load_json_object(analytics_path)
                s_toks, s_uids = _collect_snapshot_secrets(snap)
                extra_secrets.update(s_toks)
                redact_uid_ints.update(s_uids)
                return (
                    _summarize_analytics_snapshot(
                        snap,
                        source="cached_fallback",
                        status="error_fallback_cached",
                        ok=False,
                        fallback_used=True,
                        error=err_str,
                    ),
                    analytics_path,
                    snap,
                )
            except Exception:
                pass
        return (
            {
                "status": "error",
                "ok": False,
                "skipped": False,
                "source": "unavailable",
                "snapshot_available": False,
                "snapshot_saved": False,
                "fallback_used": False,
                "error": err_str,
            },
            analytics_path,
            None,
        )


def _run_pins_step(
    options: DailyOpsOptions,
    *,
    projects_dir: Path,
    publisher: Optional[Any],
    extra_secrets: Set[str],
    redact_uid_ints: Set[int],
    path_replacements: Sequence[Tuple[str, str]],
) -> Dict[str, Any]:
    """Step 2: Check or sync live `upper.top` pinned comments (dry-run unless apply=True)."""
    if options.skip_pins:
        return {
            "status": "skipped",
            "ok": True,
            "skipped": True,
            "dry_run": not options.apply,
            "matched_count": 0,
            "already_pinned": 0,
            "needs_pin": 0,
            "newly_pinned": 0,
            "failed": 0,
            "status_counts": {},
            "items": [],
        }

    if options.offline:
        return {
            "status": "skipped_offline",
            "ok": True,
            "skipped": True,
            "reason": "offline_mode",
            "dry_run": True,
            "matched_count": 0,
            "already_pinned": 0,
            "needs_pin": 0,
            "newly_pinned": 0,
            "failed": 0,
            "status_counts": {},
            "items": [],
        }

    pub = publisher
    if pub is None:
        from core.publisher import MatrixPublisher

        pub = MatrixPublisher(projects_dir=projects_dir)

    pub_vault = getattr(pub, "vault", None)
    if pub_vault is not None and hasattr(pub_vault, "load_bilibili_cookies"):
        try:
            c_toks, c_uids = _collect_cookie_secrets(pub_vault.load_bilibili_cookies())
            extra_secrets.update(c_toks)
            redact_uid_ints.update(c_uids)
        except Exception:
            pass

    dry_run = not options.apply
    try:
        raw_items = pub.sync_live_pinned_comments(dry_run=dry_run)
        if not isinstance(raw_items, list):
            raise ValueError("sync_live_pinned_comments returned non-list payload")
    except Exception as exc:
        return {
            "status": "error",
            "ok": False,
            "skipped": False,
            "dry_run": dry_run,
            "matched_count": 0,
            "already_pinned": 0,
            "needs_pin": 0,
            "newly_pinned": 0,
            "failed": 0,
            "status_counts": {},
            "items": [],
            "error": _format_scrubbed_error(exc, extra_secrets=extra_secrets, path_replacements=path_replacements),
        }

    status_counts: Dict[str, int] = {}
    already_pinned = 0
    needs_pin = 0
    newly_pinned = 0
    failed = 0
    clean_items: List[Dict[str, Any]] = []

    for row in raw_items:
        if not isinstance(row, dict):
            continue
        st = str(row.get("status") or "unknown").strip()
        status_counts[st] = status_counts.get(st, 0) + 1
        if st == "already_pinned":
            already_pinned += 1
        elif st in ("pinned_now", "pinned_existing"):
            newly_pinned += 1
        elif st in ("missing", "unpinned", "comment_posted_only", "post_failed"):
            needs_pin += 1

        if st in ("check_failed", "post_failed", "comment_posted_only") or (not dry_run and st == "unpinned"):
            failed += 1

        entry: Dict[str, Any] = {
            "project_id": str(row.get("project_id") or ""),
            "bvid": str(row.get("bvid") or ""),
            "aid": row.get("aid"),
            "status": st,
            "rpid": row.get("rpid"),
            "pinned": bool(row.get("pinned", False)),
            "upper_top_verified": bool(row.get("upper_top_verified", False)),
            "dry_run": bool(row.get("dry_run", dry_run)),
        }
        if row.get("planned_action"):
            entry["planned_action"] = str(row["planned_action"])
        if row.get("error"):
            entry["error"] = scrub_text(
                str(row["error"]), extra_secrets=extra_secrets, path_replacements=path_replacements
            )
        clean_items.append(entry)

    step_ok = failed == 0
    if not step_ok:
        step_status = "partial_error"
    else:
        step_status = "applied" if options.apply else "dry_run"

    return {
        "status": step_status,
        "ok": step_ok,
        "skipped": False,
        "dry_run": dry_run,
        "matched_count": len(clean_items),
        "already_pinned": already_pinned,
        "needs_pin": needs_pin,
        "newly_pinned": newly_pinned,
        "failed": failed,
        "status_counts": status_counts,
        "items": clean_items,
    }


def _run_collections_step(
    options: DailyOpsOptions,
    *,
    manifest_path: Path,
    projects_dir: Path,
    ledger_path: Path,
    analytics_path: Path,
    collection_manager: Optional[Any],
    extra_secrets: Set[str],
    redact_uid_ints: Set[int],
    path_replacements: Sequence[Tuple[str, str]],
) -> Dict[str, Any]:
    """Step 3: Plan or apply Bilibili Official Season / Space Series sync."""
    if options.skip_collections:
        return {
            "status": "skipped",
            "ok": True,
            "skipped": True,
            "action": "apply" if options.apply else "dry_run",
            "offline": bool(options.offline),
            "requested_mode": options.collection_mode,
            "active_mode": None,
        }

    mgr = collection_manager
    if mgr is None:
        mgr = BilibiliCollectionManager(cookies={} if options.offline else None)
    c_toks, c_uids = _collect_cookie_secrets(getattr(mgr, "cookies", None))
    extra_secrets.update(c_toks)
    redact_uid_ints.update(c_uids)

    try:
        if not manifest_path.is_file():
            raise FileNotFoundError(f"Collections manifest not found: {manifest_path.name}")
        manifest = CollectionManifest.load(manifest_path)

        if options.apply:
            raw = mgr.apply_sync(
                manifest,
                mode=options.collection_mode,
                projects_dir=projects_dir,
                ledger_path=ledger_path,
                manifest_path=manifest_path,
                save_manifest=True,
            )
        else:
            offline_target = analytics_path if options.offline else None
            if options.offline and collection_manager is None and not analytics_path.is_file():
                raise FileNotFoundError(f"Offline analytics snapshot not found: {analytics_path.name}")
            raw = mgr.plan_sync(
                manifest,
                mode=options.collection_mode,
                projects_dir=projects_dir,
                ledger_path=ledger_path,
                offline_analytics=offline_target,
            )
        if not isinstance(raw, dict):
            raise ValueError("Collection manager returned non-dict payload")
    except Exception as exc:
        return {
            "status": "error",
            "ok": False,
            "skipped": False,
            "action": "apply" if options.apply else "dry_run",
            "offline": bool(options.offline),
            "requested_mode": options.collection_mode,
            "active_mode": None,
            "error": _format_scrubbed_error(exc, extra_secrets=extra_secrets, path_replacements=path_replacements),
        }

    active_mode = raw.get("active_mode")
    blocked_reason = raw.get("blocked_reason")
    halted_gate = raw.get("halted_gate")
    eligibility = _as_dict(raw.get("eligibility"))
    verified_readback = _as_dict(raw.get("verified_readback"))
    cov = _as_dict(verified_readback.get("manifest_coverage")) or _as_dict(raw.get("manifest_coverage"))

    covered_public = _to_nonneg_int(cov.get("covered_public"))
    total_public = _to_nonneg_int(cov.get("total_public"))
    uncovered_count = _to_nonneg_int(cov.get("uncovered_public_count"))
    uncovered_bvids = [str(b) for b in (cov.get("uncovered_public_bvids") or []) if str(b).strip()]
    coverage_pct = float(cov.get("coverage_pct", 100.0 if total_public == 0 else 0.0))

    ops_summary: List[Dict[str, Any]] = []
    if options.apply:
        results_list = [r for r in (raw.get("results") or []) if isinstance(r, dict)]
        noop_cnt = sum(1 for r in results_list if r.get("status") == "noop")
        created_cnt = sum(1 for r in results_list if r.get("status") == "created")
        updated_cnt = sum(1 for r in results_list if r.get("status") in ("created", "updated", "recreated_public"))
        deferred_cnt = sum(1 for r in results_list if r.get("status") == "deferred_empty")
        failed_cnt = sum(1 for r in results_list if r.get("status") in ("failed", "partial_failed"))
        skipped_gate_cnt = sum(1 for r in results_list if r.get("status") == "skipped_after_gate")
        blocked_cnt = _to_nonneg_int(_as_dict(raw.get("summary")).get("blocked"))
        planned_updates_cnt = 0

        rb_rows = [r for r in (verified_readback.get("collections") or []) if isinstance(r, dict)]
        if rb_rows:
            for row in rb_rows:
                ops_summary.append(
                    {
                        "key": str(row.get("key") or ""),
                        "name": str(row.get("name") or ""),
                        "remote_id": row.get("remote_id"),
                        "remote_state_label": row.get("remote_state_label"),
                        "online_count": _to_nonneg_int(row.get("online_count")),
                        "expected_public_count": _to_nonneg_int(row.get("expected_public_count")),
                        "deferred_scheduled_count": _to_nonneg_int(row.get("deferred_scheduled_count")),
                        "verified": bool(row.get("verified", False)),
                    }
                )
        else:
            for res_row in results_list:
                ops_summary.append(
                    {
                        "key": str(res_row.get("key") or ""),
                        "name": str(res_row.get("name") or ""),
                        "action": str(res_row.get("action") or ""),
                        "status": str(res_row.get("status") or ""),
                        "remote_id": res_row.get("remote_id"),
                    }
                )

        if blocked_reason is not None:
            step_status = "blocked"
            step_ok = False
        elif halted_gate is not None:
            step_status = "gate_halted"
            step_ok = False
        elif not bool(raw.get("all_verified", False)):
            step_status = "unverified"
            step_ok = False
        else:
            step_status = "applied"
            step_ok = True
    else:
        summary_map = _as_dict(raw.get("summary"))
        create_cnt = _to_nonneg_int(summary_map.get("create"))
        add_cnt = _to_nonneg_int(summary_map.get("add_archives"))
        recreate_cnt = _to_nonneg_int(summary_map.get("recreate_public"))
        noop_cnt = _to_nonneg_int(summary_map.get("noop"))
        deferred_cnt = _to_nonneg_int(summary_map.get("deferred_empty"))
        blocked_cnt = _to_nonneg_int(summary_map.get("blocked"))
        created_cnt = 0
        updated_cnt = 0
        planned_updates_cnt = create_cnt + add_cnt + recreate_cnt
        failed_cnt = 0
        skipped_gate_cnt = 0

        for op in raw.get("operations") or []:
            if not isinstance(op, dict):
                continue
            ops_summary.append(
                {
                    "key": str(op.get("key") or ""),
                    "name": str(op.get("name") or ""),
                    "action": str(op.get("action") or ""),
                    "remote_id": op.get("remote_id"),
                    "existing_count": _to_nonneg_int(op.get("existing_count")),
                    "desired_public_count": _to_nonneg_int(op.get("desired_public_count")),
                    "missing_public_count": _to_nonneg_int(op.get("missing_public_count")),
                    "deferred_scheduled_count": len(op.get("deferred_scheduled_bvids") or []),
                }
            )

        if blocked_reason is not None:
            step_status = "blocked"
            step_ok = False
        else:
            step_status = "dry_run"
            step_ok = True

    step_payload: Dict[str, Any] = {
        "status": step_status,
        "ok": step_ok,
        "skipped": False,
        "action": "apply" if options.apply else "dry_run",
        "offline": bool(options.offline),
        "requested_mode": str(raw.get("requested_mode") or options.collection_mode),
        "active_mode": active_mode,
        "blocked_reason": blocked_reason,
        "official_season_enabled": bool(eligibility.get("official_season_enabled", False)),
        "space_series_enabled": bool(eligibility.get("space_series_enabled", False)),
        "applied": bool(raw.get("applied", False)) if options.apply else False,
        "all_verified": bool(raw.get("all_verified", False)) if options.apply else None,
        "manifest_saved": bool(raw.get("manifest_saved", False)) if options.apply else False,
        "halted_gate": halted_gate if isinstance(halted_gate, dict) else None,
        "coverage": {
            "covered_public": covered_public,
            "total_public": total_public,
            "ratio": f"{covered_public}/{total_public}",
            "coverage_pct": round(coverage_pct, 2),
            "uncovered_public_count": uncovered_count,
            "uncovered_public_bvids": uncovered_bvids,
        },
        "counts": {
            "noop": noop_cnt,
            "updated": updated_cnt,
            "created": created_cnt,
            "planned_updates": planned_updates_cnt,
            "deferred": deferred_cnt,
            "blocked": blocked_cnt,
            "failed": failed_cnt,
            "skipped_after_gate": skipped_gate_cnt,
        },
        "operations": ops_summary,
    }
    return step_payload


def _extract_trial_alerts(trial_report: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Extracts structured T+24h diagnostic and T+72h final decision alerts from a trial report."""
    rubric = _as_dict(trial_report.get("rubric"))
    l1_drop_max = float(rubric.get("l1_drop_3s_max", 32.0))
    l1_tm_min = float(rubric.get("l1_tm_stars", 3.8))

    alerts: List[Dict[str, Any]] = []
    for pilot in trial_report.get("pilots") or []:
        if not isinstance(pilot, dict):
            continue
        stage = str(pilot.get("stage") or "")
        project_id = str(pilot.get("project_id") or "")
        bvid = pilot.get("bvid")
        age_hours = pilot.get("age_hours")
        verdict = str(pilot.get("verdict") or "")
        score = float(pilot.get("readiness_score") or 0.0)
        metrics = _as_dict(pilot.get("metrics"))
        views = _to_nonneg_int(metrics.get("views"))
        tm_stars = metrics.get("tm_stars")
        drop_3s = metrics.get("drop_3s_pct")
        l1_pass = _to_nonneg_int(pilot.get("l1_passed_count"))
        l2_pass = _to_nonneg_int(pilot.get("l2_passed_count"))
        m_total = _to_nonneg_int(pilot.get("metrics_total")) or 7

        if stage == STAGE_T_24H_DIAGNOSTIC:
            issues: List[str] = []
            if isinstance(drop_3s, (int, float)) and float(drop_3s) > l1_drop_max:
                issues.append(f"3s drop {float(drop_3s):.1f}% > L1 ceiling {l1_drop_max:.1f}%")
            if isinstance(tm_stars, (int, float)) and float(tm_stars) < l1_tm_min:
                issues.append(f"cover/title {float(tm_stars):.1f}★ < L1 target {l1_tm_min:.1f}★")
            if views == 0:
                issues.append("0 views recorded")

            severity = "warning" if issues else "info"
            detail = "; ".join(issues) if issues else f"views={views}, score={score:.1f}/100, L1={l1_pass}/{m_total}"
            alerts.append(
                {
                    "step": "trials",
                    "window": "T+24h",
                    "kind": "t24h_diagnostic",
                    "severity": severity,
                    "project_id": project_id,
                    "bvid": bvid,
                    "stage": stage,
                    "age_hours": age_hours,
                    "verdict": verdict,
                    "message": f"T+24h diagnostic checkpoint for {project_id}: {detail}.",
                }
            )
        elif stage == STAGE_T_72H_FINAL:
            if verdict == VERDICT_L2_READY:
                severity = "success"
                msg = (
                    f"T+72h final verdict for {project_id}: {verdict} "
                    f"(score={score:.1f}/100, L2={l2_pass}/{m_total}) — optional charging extras ready."
                )
            elif verdict == VERDICT_L1_GREENLIGHT:
                severity = "info"
                msg = (
                    f"T+72h final verdict for {project_id}: {verdict} "
                    f"(score={score:.1f}/100, L1={l1_pass}/{m_total}) — greenlit for free Ep2-Ep4."
                )
            elif verdict == VERDICT_ITERATE_BELOW_L1:
                severity = "warning"
                msg = (
                    f"T+72h final verdict for {project_id}: {verdict} "
                    f"(score={score:.1f}/100, L1={l1_pass}/{m_total}) — below L1 bar; hold charging."
                )
            else:
                severity = "info"
                msg = f"T+72h final checkpoint for {project_id}: verdict={verdict} (score={score:.1f}/100)."
            alerts.append(
                {
                    "step": "trials",
                    "window": "T+72h",
                    "kind": "t72h_final_verdict",
                    "severity": severity,
                    "project_id": project_id,
                    "bvid": bvid,
                    "stage": stage,
                    "age_hours": age_hours,
                    "verdict": verdict,
                    "message": msg,
                }
            )
        elif stage == STAGE_T_LT_24H:
            early_issues: List[str] = []
            if isinstance(drop_3s, (int, float)) and float(drop_3s) > l1_drop_max:
                early_issues.append(f"3s drop {float(drop_3s):.1f}% > {l1_drop_max:.1f}%")
            if isinstance(tm_stars, (int, float)) and float(tm_stars) < l1_tm_min:
                early_issues.append(f"cover/title {float(tm_stars):.1f}★ < {l1_tm_min:.1f}★")
            if early_issues:
                alerts.append(
                    {
                        "step": "trials",
                        "window": "T+<24h",
                        "kind": "early_cold_start_alert",
                        "severity": "warning",
                        "project_id": project_id,
                        "bvid": bvid,
                        "stage": stage,
                        "age_hours": age_hours,
                        "verdict": verdict,
                        "message": f"Early (<24h) alert for {project_id}: {'; '.join(early_issues)}.",
                    }
                )
    return alerts


def _callable_accepts_kwarg(fn: Callable[..., Any], param_name: str) -> bool:
    """Returns True if `fn` accepts `param_name` as a keyword argument (explicitly or via **kwargs)."""
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return False
    for param in sig.parameters.values():
        if param.kind == inspect.Parameter.VAR_KEYWORD:
            return True
        if param.name == param_name and param.kind in (
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
            inspect.Parameter.KEYWORD_ONLY,
        ):
            return True
    return False


def _run_trials_step(
    options: DailyOpsOptions,
    *,
    projects_dir: Path,
    ledger_path: Path,
    analytics_path: Path,
    analytics_snapshot: Optional[Dict[str, Any]] = None,
    trial_evaluator: Optional[Callable[..., Dict[str, Any]]],
    now_ts: Optional[float],
    extra_secrets: Set[str],
    path_replacements: Sequence[Tuple[str, str]],
) -> Dict[str, Any]:
    """Step 4: Run Free-Trial A/B/C race evaluation (pure offline evaluator)."""
    if options.skip_trials:
        return {
            "status": "skipped",
            "ok": True,
            "skipped": True,
            "tier": options.tier,
            "alerts": [],
        }

    eval_fn = trial_evaluator if trial_evaluator is not None else evaluate_trial_projects
    eval_kwargs: Dict[str, Any] = {
        "projects_root": projects_dir,
        "ledger_path": ledger_path,
        "analytics_path": analytics_path,
        "tier": options.tier,
        "now_ts": now_ts,
    }
    if analytics_snapshot is not None and _callable_accepts_kwarg(eval_fn, "analytics_data"):
        eval_kwargs["analytics_data"] = analytics_snapshot
    try:
        report = eval_fn(**eval_kwargs)
        if not isinstance(report, dict):
            raise ValueError("trial_evaluator returned non-dict payload")
    except Exception as exc:
        return {
            "status": "error",
            "ok": False,
            "skipped": False,
            "tier": options.tier,
            "alerts": [],
            "error": _format_scrubbed_error(exc, extra_secrets=extra_secrets, path_replacements=path_replacements),
        }

    summary = _as_dict(report.get("summary"))
    alerts = _extract_trial_alerts(report)
    pilot_rows: List[Dict[str, Any]] = []
    for p in report.get("pilots") or []:
        if not isinstance(p, dict):
            continue
        metrics = _as_dict(p.get("metrics"))
        pilot_rows.append(
            {
                "project_id": str(p.get("project_id") or ""),
                "series_id": str(p.get("series_id") or ""),
                "bvid": p.get("bvid"),
                "stage": str(p.get("stage") or ""),
                "age_hours": p.get("age_hours"),
                "hours_until_publish": p.get("hours_until_publish"),
                "verdict": str(p.get("verdict") or ""),
                "readiness_score": float(p.get("readiness_score") or 0.0),
                "l1_passed_count": _to_nonneg_int(p.get("l1_passed_count")),
                "l2_passed_count": _to_nonneg_int(p.get("l2_passed_count")),
                "metrics_total": _to_nonneg_int(p.get("metrics_total")) or 7,
                "views": _to_nonneg_int(metrics.get("views")),
                "tm_stars": metrics.get("tm_stars"),
                "drop_3s_pct": metrics.get("drop_3s_pct"),
            }
        )

    return {
        "status": "evaluated",
        "ok": True,
        "skipped": False,
        "tier": str(report.get("tier") or options.tier),
        "analytics_available": bool(report.get("analytics_available", False)),
        "snapshot_timestamp": report.get("snapshot_timestamp"),
        "creator_tier": str(report.get("creator_tier") or "unknown"),
        "race_status": str(report.get("race_status") or "unknown"),
        "recommended_winner": report.get("recommended_winner"),
        "recommendation": str(report.get("recommendation") or ""),
        "pilot_counts": {
            "total": _to_nonneg_int(summary.get("total_projects")),
            "active": _to_nonneg_int(summary.get("active_count")),
            "completed_72h": _to_nonneg_int(summary.get("completed_72h_count")),
        },
        "stage_counts": dict(_as_dict(summary.get("stage_counts"))),
        "verdict_counts": dict(_as_dict(summary.get("verdict_counts"))),
        "alerts": alerts,
        "pilots": pilot_rows,
    }


def run_daily_ops(
    options: Optional[DailyOpsOptions] = None,
    *,
    projects_dir: Optional[Union[str, Path]] = None,
    ledger_path: Optional[Union[str, Path]] = None,
    manifest_path: Optional[Union[str, Path]] = None,
    analytics_path: Optional[Union[str, Path]] = None,
    analytics_client: Optional[Any] = None,
    publisher: Optional[Any] = None,
    collection_manager: Optional[Any] = None,
    trial_evaluator: Optional[Callable[..., Dict[str, Any]]] = None,
    now_ts: Optional[float] = None,
) -> Dict[str, Any]:
    """Runs the 4 unified post-publish ops steps with graceful per-step error isolation."""
    eff_options = options if options is not None else DailyOpsOptions()
    eff_options.validate()

    eff_now = float(now_ts) if now_ts is not None else time.time()
    eff_projects_dir = Path(projects_dir) if projects_dir is not None else PROJECTS_DIR
    eff_ledger_path = Path(ledger_path) if ledger_path is not None else DEFAULT_LEDGER_PATH
    eff_manifest_path = Path(manifest_path) if manifest_path is not None else DEFAULT_MANIFEST_PATH
    eff_analytics_path = Path(analytics_path) if analytics_path is not None else DEFAULT_ANALYTICS_SNAPSHOT

    extra_secrets: Set[str] = set()
    redact_uid_ints: Set[int] = set()
    path_replacements = _build_path_replacements(
        [eff_projects_dir, eff_ledger_path, eff_manifest_path, eff_analytics_path]
    )

    # Step 1: Analytics refresh / cached redacted snapshot
    analytics_step, active_analytics_path, active_analytics_snapshot = _run_analytics_step(
        eff_options,
        analytics_path=eff_analytics_path,
        analytics_path_explicit=analytics_path is not None,
        analytics_client=analytics_client,
        extra_secrets=extra_secrets,
        redact_uid_ints=redact_uid_ints,
        path_replacements=path_replacements,
    )

    # Step 2: Pinned comments verification / sync
    pins_step = _run_pins_step(
        eff_options,
        projects_dir=eff_projects_dir,
        publisher=publisher,
        extra_secrets=extra_secrets,
        redact_uid_ints=redact_uid_ints,
        path_replacements=path_replacements,
    )

    # Step 3: Collections / Space Series sync
    collections_step = _run_collections_step(
        eff_options,
        manifest_path=eff_manifest_path,
        projects_dir=eff_projects_dir,
        ledger_path=eff_ledger_path,
        analytics_path=active_analytics_path,
        collection_manager=collection_manager,
        extra_secrets=extra_secrets,
        redact_uid_ints=redact_uid_ints,
        path_replacements=path_replacements,
    )

    # Step 4: Free-Trial A/B/C race evaluation (reuses Step 1's live in-memory snapshot when available)
    trials_step = _run_trials_step(
        eff_options,
        projects_dir=eff_projects_dir,
        ledger_path=eff_ledger_path,
        analytics_path=active_analytics_path,
        analytics_snapshot=active_analytics_snapshot,
        trial_evaluator=trial_evaluator,
        now_ts=eff_now,
        extra_secrets=extra_secrets,
        path_replacements=path_replacements,
    )

    steps: Dict[str, Dict[str, Any]] = {
        "analytics": analytics_step,
        "pins": pins_step,
        "collections": collections_step,
        "trials": trials_step,
    }

    consolidated_alerts: List[Dict[str, Any]] = []
    for step_name in STEP_ORDER:
        st_obj = steps[step_name]
        if not st_obj.get("ok", False):
            err_detail = st_obj.get("error") or st_obj.get("blocked_reason") or st_obj.get("status")
            consolidated_alerts.append(
                {
                    "step": step_name,
                    "window": "ops",
                    "kind": "step_failure",
                    "severity": "error",
                    "message": f"Step '{step_name}' did not succeed ({st_obj.get('status')}): {err_detail}",
                }
            )
    for t_alert in trials_step.get("alerts") or []:
        if isinstance(t_alert, dict):
            consolidated_alerts.append(dict(t_alert))

    failed_steps = [name for name in STEP_ORDER if not steps[name].get("ok", False)]
    skipped_steps = [name for name in STEP_ORDER if bool(steps[name].get("skipped", False))]
    ok_steps = [name for name in STEP_ORDER if steps[name].get("ok", False) and not steps[name].get("skipped", False)]

    raw_report: Dict[str, Any] = {
        "ok": len(failed_steps) == 0,
        "generated_at": _ts_to_utc_iso(eff_now),
        "mode": "apply" if eff_options.apply else "dry_run",
        "offline": bool(eff_options.offline),
        "options": eff_options.to_dict(),
        "summary": {
            "steps_total": len(STEP_ORDER),
            "steps_ok": len(ok_steps),
            "steps_failed": len(failed_steps),
            "steps_skipped": len(skipped_steps),
            "failed_steps": failed_steps,
            "alerts_count": len(consolidated_alerts),
        },
        "steps": steps,
        "alerts": consolidated_alerts,
    }

    return scrub_daily_ops_payload(
        raw_report,
        extra_secrets=extra_secrets,
        redact_uid_ints=redact_uid_ints,
        path_replacements=path_replacements,
    )


def _step_highlight(step_name: str, step: Dict[str, Any]) -> str:
    if step.get("skipped"):
        reason = step.get("reason")
        return f"skipped ({reason})" if reason else "skipped"
    if step.get("error") and not step.get("fallback_used"):
        return f"error: {step['error']}"

    if step_name == "analytics":
        if not step.get("snapshot_available"):
            return str(step.get("warning") or "snapshot unavailable")
        arcs = _as_dict(step.get("archives_summary"))
        totals = _as_dict(step.get("totals"))
        fb_note = " (cached fallback after refresh error)" if step.get("fallback_used") else ""
        return (
            f"source=`{step.get('source')}`, tier=`{step.get('creator_tier', 'unknown')}`, "
            f"archives={arcs.get('pubed', 0)} pub / {arcs.get('is_pubing', 0)} sched, "
            f"views={totals.get('view', 0)}{fb_note}"
        )

    if step_name == "pins":
        return (
            f"matched={step.get('matched_count', 0)}, "
            f"already_pinned={step.get('already_pinned', 0)}, "
            f"needs_pin={step.get('needs_pin', 0)}, "
            f"newly_pinned={step.get('newly_pinned', 0)}"
        )

    if step_name == "collections":
        cov = _as_dict(step.get("coverage"))
        cnt = _as_dict(step.get("counts"))
        mode_lbl = step.get("active_mode") or "none"
        ratio = cov.get("ratio") or f"{cov.get('covered_public', 0)}/{cov.get('total_public', 0)}"
        if step.get("action") == "apply":
            return (
                f"mode=`{mode_lbl}`, coverage=`{ratio}`, "
                f"noop={cnt.get('noop', 0)}, updated={cnt.get('updated', 0)}, deferred={cnt.get('deferred', 0)}"
            )
        return (
            f"mode=`{mode_lbl}`, coverage=`{ratio}`, "
            f"noop={cnt.get('noop', 0)}, planned={cnt.get('planned_updates', 0)}, deferred={cnt.get('deferred', 0)}"
        )

    if step_name == "trials":
        p_cnt = _as_dict(step.get("pilot_counts"))
        alerts_cnt = len(step.get("alerts") or [])
        return (
            f"tier=`{step.get('tier', DEFAULT_TRIAL_TIER)}`, race=`{step.get('race_status', 'unknown')}`, "
            f"pilots={p_cnt.get('total', 0)} (active={p_cnt.get('active', 0)}), alerts={alerts_cnt}"
        )

    return str(step.get("status") or "")


def render_daily_ops_markdown(report: Dict[str, Any]) -> str:
    """Renders a crisp, scannable, strictly Zero-PII Markdown dashboard from a daily ops report."""
    safe_report = scrub_daily_ops_payload(report)
    overall_ok = bool(safe_report.get("ok", False))
    mode_label = "APPLY (live writes)" if safe_report.get("mode") == "apply" else "DRY-RUN (read-only)"
    net_label = "OFFLINE" if safe_report.get("offline") else "ONLINE"
    summary = _as_dict(safe_report.get("summary"))
    steps = _as_dict(safe_report.get("steps"))
    alerts = safe_report.get("alerts") or []

    lines: List[str] = [
        "# ContentFlow Daily Publish Ops Dashboard",
        "",
        "> **Zero-PII Guarantee**: No raw account IDs, handles, viewer usernames, cookies, user mentions, or host home paths are emitted.",
        "",
        f"- **Overall Status**: `{'OK' if overall_ok else 'ATTENTION_REQUIRED'}` (`ok={overall_ok}`)",
        f"- **Execution Mode**: `{mode_label}` | **Network**: `{net_label}`",
        f"- **Generated At (UTC)**: `{safe_report.get('generated_at') or 'unknown'}`",
        (
            f"- **Steps**: `{summary.get('steps_ok', 0)}` ok | "
            f"`{summary.get('steps_failed', 0)}` failed | "
            f"`{summary.get('steps_skipped', 0)}` skipped | "
            f"`{len(alerts)}` alert(s)"
        ),
        "",
        "## Step Overview",
        "",
        "| # | Step | Status | OK | Highlights |",
        "| :---: | :--- | :--- | :---: | :--- |",
    ]

    step_titles = {
        "analytics": "Analytics Refresh",
        "pins": "Pinned Comments",
        "collections": "Collections / Space Series",
        "trials": "Free-Trial A/B/C Race",
    }
    for idx, step_name in enumerate(STEP_ORDER, start=1):
        st = _as_dict(steps.get(step_name))
        ok_badge = "PASS" if st.get("ok", False) else "FAIL"
        highlight = _step_highlight(step_name, st).replace("|", "\\|")
        lines.append(
            f"| {idx} | {step_titles[step_name]} | `{st.get('status', 'unknown')}` | `{ok_badge}` | {highlight} |"
        )

    # Section 1: Analytics
    ana = _as_dict(steps.get("analytics"))
    lines.extend(["", "## 1. Analytics Refresh", ""])
    if ana.get("skipped"):
        lines.append("- Skipped via `--skip-analytics`.")
    elif not ana.get("snapshot_available"):
        if ana.get("error"):
            lines.append(f"- **Error**: `{ana['error']}`")
        else:
            lines.append(f"- {ana.get('warning') or 'Analytics snapshot unavailable.'}")
    else:
        arcs = _as_dict(ana.get("archives_summary"))
        totals = _as_dict(ana.get("totals"))
        follower_str = str(ana["follower"]) if ana.get("follower") is not None else "n/a"
        lines.append(
            f"- **Source**: `{ana.get('source')}` | **Snapshot Saved**: `{bool(ana.get('snapshot_saved'))}` | "
            f"**Snapshot Time**: `{ana.get('timestamp') or 'unknown'}`"
        )
        lines.append(
            f"- **Channel Scale**: `{ana.get('creator_tier', 'unknown')}` (followers=`{follower_str}`, "
            f"logged_in=`{bool(ana.get('logged_in'))}`)"
        )
        lines.append(
            f"- **Archives**: `{arcs.get('pubed', 0)}` public | `{arcs.get('is_pubing', 0)}` scheduled/auditing | "
            f"`{arcs.get('not_pubed', 0)}` rejected | `{arcs.get('total', 0)}` total"
        )
        lines.append(
            f"- **Totals**: views=`{totals.get('view', 0)}` | likes=`{totals.get('like', 0)}` | "
            f"coins=`{totals.get('coin', 0)}` | favs=`{totals.get('favorite', 0)}` | "
            f"danmaku=`{totals.get('danmaku', 0)}` | replies=`{totals.get('reply', 0)}`"
        )
        if ana.get("error"):
            lines.append(f"- **Refresh Error (used cached fallback)**: `{ana['error']}`")

    # Section 2: Pinned Comments
    pins = _as_dict(steps.get("pins"))
    lines.extend(["", "## 2. Pinned Comments Sync", ""])
    if pins.get("skipped"):
        reason = pins.get("reason")
        if reason == "offline_mode":
            lines.append("- Skipped in `--offline` mode (live comment pin check requires network access).")
        else:
            lines.append("- Skipped via `--skip-pins`.")
    elif pins.get("error"):
        lines.append(f"- **Error**: `{pins['error']}`")
    else:
        lines.append(
            f"- **Mode**: `{'dry_run' if pins.get('dry_run', True) else 'apply'}` | "
            f"**Matched**: `{pins.get('matched_count', 0)}` | "
            f"**Already Pinned**: `{pins.get('already_pinned', 0)}` | "
            f"**Needs Pin**: `{pins.get('needs_pin', 0)}` | "
            f"**Newly Pinned**: `{pins.get('newly_pinned', 0)}` | "
            f"**Failed**: `{pins.get('failed', 0)}`"
        )
        actionable_pins = [
            it for it in (pins.get("items") or []) if isinstance(it, dict) and it.get("status") != "already_pinned"
        ]
        if actionable_pins:
            lines.extend(
                [
                    "",
                    "| Project ID | BVID | Status | Planned / Error |",
                    "| :--- | :--- | :--- | :--- |",
                ]
            )
            for it in actionable_pins:
                note = it.get("planned_action") or it.get("error") or "—"
                lines.append(
                    f"| `{it.get('project_id', '')}` | `{it.get('bvid', '')}` | `{it.get('status', '')}` | `{note}` |"
                )

    # Section 3: Collections / Space Series
    cols = _as_dict(steps.get("collections"))
    lines.extend(["", "## 3. Collections & Space Series Sync", ""])
    if cols.get("skipped"):
        lines.append("- Skipped via `--skip-collections`.")
    elif cols.get("error"):
        lines.append(f"- **Error**: `{cols['error']}`")
    else:
        cov = _as_dict(cols.get("coverage"))
        cnt = _as_dict(cols.get("counts"))
        offline_note = " *(offline manifest diff; remote collections not queried)*" if cols.get("offline") else ""
        lines.append(
            f"- **Action**: `{cols.get('action', 'dry_run')}` | **Active Mode**: `{cols.get('active_mode') or 'none'}`"
            f"{offline_note}"
        )
        lines.append(
            f"- **Public Coverage**: `{cov.get('ratio', '0/0')}` (`{cov.get('coverage_pct', 0.0)}%`, "
            f"uncovered=`{cov.get('uncovered_public_count', 0)}`)"
        )
        lines.append(
            f"- **Counts**: noop=`{cnt.get('noop', 0)}` | updated=`{cnt.get('updated', 0)}` | "
            f"planned_updates=`{cnt.get('planned_updates', 0)}` | deferred=`{cnt.get('deferred', 0)}` | "
            f"blocked=`{cnt.get('blocked', 0)}` | failed=`{cnt.get('failed', 0)}`"
        )
        if cols.get("blocked_reason"):
            lines.append(f"- **Blocked Reason**: `{cols['blocked_reason']}`")
        if cols.get("halted_gate"):
            gate = _as_dict(cols["halted_gate"])
            lines.append(
                f"- **Halted Gate**: `{gate.get('gate_type')}` ({gate.get('message') or gate.get('reason') or ''})"
            )

        ops = [o for o in (cols.get("operations") or []) if isinstance(o, dict)]
        if ops:
            if cols.get("action") == "apply" and "verified" in ops[0]:
                lines.extend(
                    [
                        "",
                        "| Key | Name | Remote ID | Online / Expected | Deferred | Verified |",
                        "| :--- | :--- | :--- | :---: | :---: | :---: |",
                    ]
                )
                for row in ops:
                    rid = row.get("remote_id") if row.get("remote_id") is not None else "—"
                    safe_name = str(row.get("name") or "").replace("|", "\\|")
                    lines.append(
                        f"| `{row.get('key', '')}` | {safe_name} | `{rid}` | "
                        f"{row.get('online_count', 0)}/{row.get('expected_public_count', 0)} | "
                        f"{row.get('deferred_scheduled_count', 0)} | `{row.get('verified', False)}` |"
                    )
            else:
                lines.extend(
                    [
                        "",
                        "| Key | Name | Action | Remote ID | Existing | Missing Public | Deferred |",
                        "| :--- | :--- | :--- | :--- | :---: | :---: | :---: |",
                    ]
                )
                for row in ops:
                    rid = row.get("remote_id") if row.get("remote_id") is not None else "*(new)*"
                    safe_name = str(row.get("name") or "").replace("|", "\\|")
                    action_val = row.get("action") or row.get("status") or "—"
                    lines.append(
                        f"| `{row.get('key', '')}` | {safe_name} | `{action_val}` | `{rid}` | "
                        f"{row.get('existing_count', 0)} | {row.get('missing_public_count', 0)} | "
                        f"{row.get('deferred_scheduled_count', 0)} |"
                    )

    # Section 4: Free-Trial A/B/C Race
    trials = _as_dict(steps.get("trials"))
    lines.extend(["", "## 4. Free-Trial Series A/B/C Race", ""])
    if trials.get("skipped"):
        lines.append("- Skipped via `--skip-trials`.")
    elif trials.get("error"):
        lines.append(f"- **Error**: `{trials['error']}`")
    else:
        p_cnt = _as_dict(trials.get("pilot_counts"))
        stages = _as_dict(trials.get("stage_counts"))
        stage_str = ", ".join(f"{k}={v}" for k, v in stages.items() if int(v or 0) > 0) or "none"
        lines.append(
            f"- **Tier**: `{trials.get('tier', DEFAULT_TRIAL_TIER)}` | "
            f"**Race Status**: `{trials.get('race_status', 'unknown')}` | "
            f"**Recommended Winner**: `{trials.get('recommended_winner') or 'Pending'}`"
        )
        lines.append(
            f"- **Pilots**: total=`{p_cnt.get('total', 0)}`, active=`{p_cnt.get('active', 0)}`, "
            f"t_72h_final=`{p_cnt.get('completed_72h', 0)}` | **Stages**: `{stage_str}`"
        )
        if trials.get("recommendation"):
            lines.append(f"- **Decision**: {trials['recommendation']}")

        pilots = [p for p in (trials.get("pilots") or []) if isinstance(p, dict)]
        if pilots:
            lines.extend(
                [
                    "",
                    "| Project ID | Series | BVID | Stage | Age(h) | Views | L1 | L2 | Score | Verdict |",
                    "| :--- | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- |",
                ]
            )
            for p in pilots:
                bvid_str = f"`{p['bvid']}`" if p.get("bvid") else "—"
                age_val = p.get("age_hours")
                age_str = f"{float(age_val):.1f}" if isinstance(age_val, (int, float)) else "—"
                m_tot = _to_nonneg_int(p.get("metrics_total")) or 7
                lines.append(
                    f"| `{p.get('project_id', '')}` | `{p.get('series_id') or '—'}` | {bvid_str} | "
                    f"`{p.get('stage', '')}` | {age_str} | {p.get('views', 0)} | "
                    f"{p.get('l1_passed_count', 0)}/{m_tot} | {p.get('l2_passed_count', 0)}/{m_tot} | "
                    f"{float(p.get('readiness_score') or 0.0):.1f} | `{p.get('verdict', '')}` |"
                )

    # Alerts section
    lines.extend(["", "## Actionable Alerts", ""])
    if not alerts:
        lines.append("- No active alerts.")
    else:
        for alert in alerts:
            if not isinstance(alert, dict):
                continue
            sev = str(alert.get("severity") or "info").upper()
            win = str(alert.get("window") or alert.get("step") or "ops")
            lines.append(f"- **[{sev} · {win}]** {alert.get('message', '')}")

    rendered = "\n".join(lines).rstrip() + "\n"
    return scrub_text(rendered) + "\n"
