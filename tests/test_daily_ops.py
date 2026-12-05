"""Strictly offline unit tests for core/daily_ops.py and cli.py daily-ops (K30)."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest

import cli
from core.daily_ops import (
    DailyOpsOptions,
    render_daily_ops_markdown,
    run_daily_ops,
)
from core.trial_evaluator import (
    DEFAULT_TRIAL_TIER,
    STAGE_SCHEDULED,
    STAGE_T_24H_DIAGNOSTIC,
    STAGE_T_72H_FINAL,
    VERDICT_ITERATE_BELOW_L1,
    VERDICT_L2_READY,
)

_SYNTHETIC_UID = "9876543210"
_SYNTHETIC_UNAME = "SecretCreatorName"
_SYNTHETIC_SESSDATA = "secret_sessdata_token_xyz"
_SYNTHETIC_CSRF = "secret_bili_jct_token_abc"
_SYNTHETIC_VIEWER = "ViewerAlice999"

_FORBIDDEN_PII_KEYS = {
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
    "sessdata",
    "bili_jct",
    "csrf",
    "cookie",
    "cookies",
    "recent_comments",
    "snapshot_json",
    "snapshot_md",
}


def _assert_zero_pii(report: Dict[str, Any], markdown_text: str, extra_forbidden: Optional[List[str]] = None) -> None:
    def _walk(node: Any) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                assert str(k).lower() not in _FORBIDDEN_PII_KEYS, f"Forbidden PII key leaked: {k}"
                _walk(v)
        elif isinstance(node, list):
            for item in node:
                _walk(item)

    _walk(report)
    serialized = json.dumps(report, ensure_ascii=False)
    forbidden = [
        _SYNTHETIC_UID,
        _SYNTHETIC_UNAME,
        _SYNTHETIC_SESSDATA,
        _SYNTHETIC_CSRF,
        _SYNTHETIC_VIEWER,
        *(extra_forbidden or []),
    ]
    for token in forbidden:
        assert token not in serialized, f"Forbidden token leaked in JSON: {token}"
        assert token not in markdown_text, f"Forbidden token leaked in Markdown: {token}"
    assert re.search(r"@[\w\-\.\u4e00-\u9fff]+", serialized) is None, "Raw @mention leaked in JSON"
    assert re.search(r"@[\w\-\.\u4e00-\u9fff]+", markdown_text) is None, "Raw @mention leaked in Markdown"


def _write_brief(
    projects_dir: Path,
    dir_name: str,
    *,
    series_id: str = "trial_series_a",
    series_tier: str = DEFAULT_TRIAL_TIER,
    title: str = "Synthetic Pilot",
    bvid: Optional[str] = None,
) -> Path:
    pdir = projects_dir / dir_name
    pdir.mkdir(parents=True, exist_ok=True)
    payload: Dict[str, Any] = {
        "project_id": dir_name,
        "name": title,
        "series_id": series_id,
        "series_tier": series_tier,
        "target_duration_sec": 95.0,
        "schedule_at": "2026-12-10T12:00:00+08:00",
    }
    if bvid:
        payload["bvid"] = bvid
    brief_path = pdir / "brief.json"
    brief_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return brief_path


def _write_ledger(path: Path, episodes: List[Dict[str, Any]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"episodes": episodes}, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _write_manifest(path: Path, collections: List[Dict[str, Any]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"version": 1, "default_mode": "auto", "collections": collections}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return path


def _write_analytics(
    path: Path,
    archives: List[Dict[str, Any]],
    *,
    account: Optional[Dict[str, Any]] = None,
    timestamp: str = "2026-12-10T12:00:00+00:00",
    directives: Optional[List[Dict[str, Any]]] = None,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    pubed = sum(1 for a in archives if int(a.get("state", 0)) == 0)
    sched = sum(1 for a in archives if int(a.get("state", 0)) < 0)
    totals = {"view": 0, "like": 0, "coin": 0, "favorite": 0, "danmaku": 0, "reply": 0, "share": 0}
    for arc in archives:
        stat = arc.get("stat") or {}
        for k in totals:
            totals[k] += int(stat.get(k) or 0)
    snap: Dict[str, Any] = {
        "timestamp": timestamp,
        "account": account
        if account is not None
        else {
            "uid": _SYNTHETIC_UID,
            "uname": _SYNTHETIC_UNAME,
            "logged_in": True,
            "level": 5,
            "follower": 42,
        },
        "archives_summary": {"pubed": pubed, "is_pubing": sched, "not_pubed": 0, "total": len(archives)},
        "totals": totals,
        "archives": archives,
        "optimization_directives": directives or [],
    }
    path.write_text(json.dumps(snap, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


class _FakeAnalyticsClient:
    def __init__(
        self,
        report: Optional[Dict[str, Any]] = None,
        *,
        error: Optional[BaseException] = None,
        cookies: Optional[Dict[str, str]] = None,
    ) -> None:
        self.report = report or {}
        self.error = error
        self.cookies = (
            cookies
            if cookies is not None
            else {
                "DedeUserID": _SYNTHETIC_UID,
                "SESSDATA": _SYNTHETIC_SESSDATA,
                "bili_jct": _SYNTHETIC_CSRF,
            }
        )
        self.calls: List[bool] = []

    def generate_report(self, save_snapshot: bool = True) -> Dict[str, Any]:
        self.calls.append(bool(save_snapshot))
        if self.error is not None:
            raise self.error
        out = dict(self.report)
        if save_snapshot:
            out["snapshot_json"] = "/tmp/fake_saved_snapshot.json"
        return out


class _FakePublisher:
    def __init__(
        self,
        items: Optional[List[Dict[str, Any]]] = None,
        *,
        error: Optional[BaseException] = None,
    ) -> None:
        self.items = list(items or [])
        self.error = error
        self.calls: List[bool] = []

    def sync_live_pinned_comments(self, dry_run: bool = False) -> List[Dict[str, Any]]:
        self.calls.append(bool(dry_run))
        if self.error is not None:
            raise self.error
        return list(self.items)


class _FakeCollectionManager:
    def __init__(
        self,
        *,
        plan_result: Optional[Dict[str, Any]] = None,
        apply_result: Optional[Dict[str, Any]] = None,
        error: Optional[BaseException] = None,
    ) -> None:
        self.plan_result = plan_result or {}
        self.apply_result = apply_result or {}
        self.error = error
        self.cookies = {
            "DedeUserID": _SYNTHETIC_UID,
            "SESSDATA": _SYNTHETIC_SESSDATA,
            "bili_jct": _SYNTHETIC_CSRF,
        }
        self.plan_calls: List[Dict[str, Any]] = []
        self.apply_calls: List[Dict[str, Any]] = []

    def plan_sync(self, manifest: Any, **kwargs: Any) -> Dict[str, Any]:
        self.plan_calls.append({"manifest": manifest, **kwargs})
        if self.error is not None:
            raise self.error
        return dict(self.plan_result)

    def apply_sync(self, manifest: Any, **kwargs: Any) -> Dict[str, Any]:
        self.apply_calls.append({"manifest": manifest, **kwargs})
        if self.error is not None:
            raise self.error
        return dict(self.apply_result)


def _setup_workspace(tmp_path: Path) -> Dict[str, Path]:
    projects_dir = tmp_path / "projects"
    _write_brief(projects_dir, "pilot_a", series_id="series_a", title="Trial Alpha", bvid="BV_SYN_TRIAL_A")
    _write_brief(projects_dir, "pilot_b", series_id="series_b", title="Trial Beta", bvid="BV_SYN_TRIAL_B")

    ledger_path = _write_ledger(
        tmp_path / "library" / "creative_ledger.json",
        [
            {"project_id": "pilot_a", "bvid": "BV_SYN_TRIAL_A", "series_id": "series_a"},
            {"project_id": "pilot_b", "bvid": "BV_SYN_TRIAL_B", "series_id": "series_b"},
        ],
    )
    manifest_path = _write_manifest(
        tmp_path / "library" / "collections_manifest.json",
        [
            {"key": "bucket_live", "name": "Live Bucket", "bvids": ["BV_SYN_PUB_1", "BV_SYN_PUB_2"]},
            {"key": "bucket_future", "name": "Future Bucket", "skip_if_empty": True, "bvids": ["BV_SYN_TRIAL_A"]},
        ],
    )
    analytics_path = _write_analytics(
        tmp_path / "analytics" / "bilibili_latest.json",
        [
            {
                "bvid": "BV_SYN_PUB_1",
                "aid": 1001,
                "title": "Public Episode 1",
                "state": 0,
                "state_desc": "开放浏览",
                "stat": {"view": 500, "like": 40, "coin": 10, "favorite": 15, "danmaku": 8, "reply": 12, "share": 5},
            },
            {
                "bvid": "BV_SYN_PUB_2",
                "aid": 1002,
                "title": "Public Episode 2",
                "state": 0,
                "state_desc": "开放浏览",
                "stat": {"view": 300, "like": 20, "coin": 4, "favorite": 8, "danmaku": 3, "reply": 6, "share": 2},
            },
            {
                "bvid": "BV_SYN_TRIAL_A",
                "aid": 1003,
                "title": "Trial Alpha",
                "state": -40,
                "state_desc": "通过审核，等待发布",
                "dtime": 1_900_000_000,
                "stat": {"view": 0, "like": 0, "coin": 0, "favorite": 0, "danmaku": 0, "reply": 0, "share": 0},
            },
        ],
    )
    return {
        "projects_dir": projects_dir,
        "ledger_path": ledger_path,
        "manifest_path": manifest_path,
        "analytics_path": analytics_path,
    }


def test_default_safe_dry_run_makes_zero_writes(tmp_path: Path) -> None:
    ws = _setup_workspace(tmp_path)
    snap_data = json.loads(ws["analytics_path"].read_text(encoding="utf-8"))

    analytics_mock = _FakeAnalyticsClient(report=snap_data)
    pub_mock = _FakePublisher(
        items=[
            {
                "project_id": "ep_01",
                "bvid": "BV_SYN_PUB_1",
                "aid": 1001,
                "status": "already_pinned",
                "rpid": 11,
                "pinned": True,
                "upper_top_verified": True,
                "dry_run": True,
            },
            {
                "project_id": "ep_02",
                "bvid": "BV_SYN_PUB_2",
                "aid": 1002,
                "status": "missing",
                "rpid": None,
                "pinned": False,
                "upper_top_verified": False,
                "dry_run": True,
                "planned_action": "post_and_pin",
            },
        ]
    )
    col_mock = _FakeCollectionManager(
        plan_result={
            "action": "dry_run",
            "requested_mode": "auto",
            "active_mode": "series",
            "blocked_reason": None,
            "account": {"uid": _SYNTHETIC_UID, "logged_in": True},
            "eligibility": {"official_season_enabled": False, "space_series_enabled": True},
            "manifest_coverage": {
                "total_public": 2,
                "covered_public": 2,
                "uncovered_public_count": 0,
                "uncovered_public_bvids": [],
                "coverage_pct": 100.0,
            },
            "summary": {
                "create": 0,
                "add_archives": 1,
                "recreate_public": 0,
                "noop": 1,
                "deferred_empty": 1,
                "blocked": 0,
            },
            "operations": [
                {
                    "key": "bucket_live",
                    "name": "Live Bucket",
                    "action": "add_archives",
                    "remote_id": 7001,
                    "existing_count": 1,
                    "desired_public_count": 2,
                    "missing_public_count": 1,
                    "deferred_scheduled_bvids": [],
                },
                {
                    "key": "bucket_future",
                    "name": "Future Bucket",
                    "action": "deferred_empty",
                    "remote_id": None,
                    "existing_count": 0,
                    "desired_public_count": 0,
                    "missing_public_count": 0,
                    "deferred_scheduled_bvids": ["BV_SYN_TRIAL_A"],
                },
            ],
        }
    )

    opts = DailyOpsOptions()
    assert opts.apply is False
    assert opts.offline is False
    assert opts.tier == DEFAULT_TRIAL_TIER
    assert opts.collection_mode == "auto"

    report = run_daily_ops(
        opts,
        projects_dir=ws["projects_dir"],
        ledger_path=ws["ledger_path"],
        manifest_path=ws["manifest_path"],
        analytics_path=ws["analytics_path"],
        analytics_client=analytics_mock,
        publisher=pub_mock,
        collection_manager=col_mock,
        now_ts=1_800_000_000.0,
    )
    md = render_daily_ops_markdown(report)

    assert report["ok"] is True
    assert report["mode"] == "dry_run"
    assert report["offline"] is False
    assert report["summary"]["steps_ok"] == 4
    assert report["summary"]["steps_failed"] == 0
    assert report["summary"]["steps_skipped"] == 0

    # Safe read-only guarantees
    assert analytics_mock.calls == [False]
    assert pub_mock.calls == [True]
    assert len(col_mock.plan_calls) == 1
    assert len(col_mock.apply_calls) == 0

    # Verify per-step payloads
    assert report["steps"]["analytics"]["status"] == "refreshed"
    assert report["steps"]["analytics"]["snapshot_saved"] is False
    assert report["steps"]["analytics"]["totals"]["view"] == 800

    assert report["steps"]["pins"]["status"] == "dry_run"
    assert report["steps"]["pins"]["already_pinned"] == 1
    assert report["steps"]["pins"]["needs_pin"] == 1
    assert report["steps"]["pins"]["newly_pinned"] == 0

    assert report["steps"]["collections"]["status"] == "dry_run"
    assert report["steps"]["collections"]["active_mode"] == "series"
    assert report["steps"]["collections"]["coverage"]["ratio"] == "2/2"
    assert report["steps"]["collections"]["counts"]["noop"] == 1
    assert report["steps"]["collections"]["counts"]["planned_updates"] == 1
    assert report["steps"]["collections"]["counts"]["updated"] == 0
    assert report["steps"]["collections"]["counts"]["deferred"] == 1

    assert report["steps"]["trials"]["status"] == "evaluated"
    assert report["steps"]["trials"]["pilot_counts"]["total"] == 2
    assert report["steps"]["trials"]["race_status"] == "scheduled_pending"

    assert "DRY-RUN (read-only)" in md
    assert "2/2" in md
    _assert_zero_pii(report, md, extra_forbidden=[str(tmp_path)])


def test_apply_mode_executes_live_writes_and_reports_counts(tmp_path: Path) -> None:
    ws = _setup_workspace(tmp_path)
    snap_data = json.loads(ws["analytics_path"].read_text(encoding="utf-8"))

    analytics_mock = _FakeAnalyticsClient(report=snap_data)
    pub_mock = _FakePublisher(
        items=[
            {
                "project_id": "ep_01",
                "bvid": "BV_SYN_PUB_1",
                "aid": 1001,
                "status": "already_pinned",
                "rpid": 11,
                "pinned": True,
                "upper_top_verified": True,
                "dry_run": False,
            },
            {
                "project_id": "ep_02",
                "bvid": "BV_SYN_PUB_2",
                "aid": 1002,
                "status": "pinned_now",
                "rpid": 22,
                "pinned": True,
                "upper_top_verified": True,
                "dry_run": False,
            },
            {
                "project_id": "ep_03",
                "bvid": "BV_SYN_PUB_3",
                "aid": 1004,
                "status": "pinned_existing",
                "rpid": 33,
                "pinned": True,
                "upper_top_verified": True,
                "dry_run": False,
            },
        ]
    )
    col_mock = _FakeCollectionManager(
        apply_result={
            "action": "apply",
            "requested_mode": "series",
            "active_mode": "series",
            "blocked_reason": None,
            "applied": True,
            "all_verified": True,
            "manifest_saved": True,
            "halted_gate": None,
            "eligibility": {"official_season_enabled": False, "space_series_enabled": True},
            "results": [
                {
                    "key": "bucket_live",
                    "name": "Live Bucket",
                    "action": "add_archives",
                    "status": "updated",
                    "remote_id": 7001,
                },
                {"key": "bucket_noop", "name": "Noop Bucket", "action": "noop", "status": "noop", "remote_id": 7002},
                {
                    "key": "bucket_future",
                    "name": "Future Bucket",
                    "action": "deferred_empty",
                    "status": "deferred_empty",
                    "remote_id": None,
                },
            ],
            "verified_readback": {
                "collections": [
                    {
                        "key": "bucket_live",
                        "name": "Live Bucket",
                        "remote_id": 7001,
                        "remote_state_label": "public",
                        "online_count": 2,
                        "expected_public_count": 2,
                        "deferred_scheduled_count": 0,
                        "verified": True,
                    },
                    {
                        "key": "bucket_future",
                        "name": "Future Bucket",
                        "remote_id": None,
                        "remote_state_label": None,
                        "online_count": 0,
                        "expected_public_count": 0,
                        "deferred_scheduled_count": 1,
                        "verified": True,
                    },
                ],
                "manifest_coverage": {
                    "total_public": 2,
                    "covered_public": 2,
                    "uncovered_public_count": 0,
                    "uncovered_public_bvids": [],
                    "coverage_pct": 100.0,
                },
            },
        }
    )

    report = run_daily_ops(
        DailyOpsOptions(apply=True, collection_mode="series"),
        projects_dir=ws["projects_dir"],
        ledger_path=ws["ledger_path"],
        manifest_path=ws["manifest_path"],
        analytics_path=ws["analytics_path"],
        analytics_client=analytics_mock,
        publisher=pub_mock,
        collection_manager=col_mock,
        now_ts=1_800_000_000.0,
    )
    md = render_daily_ops_markdown(report)

    assert report["ok"] is True
    assert report["mode"] == "apply"
    assert analytics_mock.calls == [True]
    assert report["steps"]["analytics"]["snapshot_saved"] is True

    assert pub_mock.calls == [False]
    assert report["steps"]["pins"]["status"] == "applied"
    assert report["steps"]["pins"]["already_pinned"] == 1
    assert report["steps"]["pins"]["newly_pinned"] == 2
    assert report["steps"]["pins"]["needs_pin"] == 0

    assert len(col_mock.apply_calls) == 1
    assert len(col_mock.plan_calls) == 0
    assert report["steps"]["collections"]["status"] == "applied"
    assert report["steps"]["collections"]["applied"] is True
    assert report["steps"]["collections"]["all_verified"] is True
    assert report["steps"]["collections"]["counts"]["noop"] == 1
    assert report["steps"]["collections"]["counts"]["updated"] == 1
    assert report["steps"]["collections"]["counts"]["deferred"] == 1

    assert "APPLY (live writes)" in md
    assert "Online / Expected" in md
    _assert_zero_pii(report, md, extra_forbidden=[str(tmp_path)])


def test_offline_mode_uses_cached_snapshot_and_zero_network_calls(tmp_path: Path) -> None:
    ws = _setup_workspace(tmp_path)

    class _ForbidNetworkAnalytics:
        def generate_report(self, save_snapshot: bool = True) -> Dict[str, Any]:
            raise AssertionError("generate_report must NOT be called in offline mode")

    class _ForbidNetworkPublisher:
        def sync_live_pinned_comments(self, dry_run: bool = False) -> List[Dict[str, Any]]:
            raise AssertionError("sync_live_pinned_comments must NOT be called in offline mode")

    # Note: collection_manager=None exercises the real BilibiliCollectionManager offline path!
    report = run_daily_ops(
        DailyOpsOptions(offline=True),
        projects_dir=ws["projects_dir"],
        ledger_path=ws["ledger_path"],
        manifest_path=ws["manifest_path"],
        analytics_path=ws["analytics_path"],
        analytics_client=_ForbidNetworkAnalytics(),
        publisher=_ForbidNetworkPublisher(),
        now_ts=1_800_000_000.0,
    )
    md = render_daily_ops_markdown(report)

    assert report["ok"] is True
    assert report["offline"] is True
    assert report["mode"] == "dry_run"
    assert report["summary"]["steps_ok"] == 3
    assert report["summary"]["steps_skipped"] == 1
    assert report["summary"]["steps_failed"] == 0

    assert report["steps"]["analytics"]["status"] == "cached"
    assert report["steps"]["analytics"]["source"] == "cached_snapshot"
    assert report["steps"]["analytics"]["totals"]["view"] == 800

    assert report["steps"]["pins"]["status"] == "skipped_offline"
    assert report["steps"]["pins"]["skipped"] is True

    assert report["steps"]["collections"]["status"] == "dry_run"
    assert report["steps"]["collections"]["offline"] is True
    assert report["steps"]["collections"]["active_mode"] == "series"
    assert report["steps"]["collections"]["coverage"]["ratio"] == "2/2"
    assert report["steps"]["collections"]["counts"]["planned_updates"] == 1
    assert report["steps"]["collections"]["counts"]["deferred"] == 1

    assert report["steps"]["trials"]["status"] == "evaluated"
    assert report["steps"]["trials"]["pilot_counts"]["total"] == 2
    assert "OFFLINE" in md
    _assert_zero_pii(report, md, extra_forbidden=[str(tmp_path)])


def test_skip_flags_and_option_validation(tmp_path: Path) -> None:
    ws = _setup_workspace(tmp_path)

    with pytest.raises(ValueError, match="cannot be combined"):
        run_daily_ops(DailyOpsOptions(apply=True, offline=True))

    with pytest.raises(ValueError, match="collection_mode"):
        run_daily_ops(DailyOpsOptions(collection_mode="invalid_mode"))

    report = run_daily_ops(
        DailyOpsOptions(
            skip_analytics=True,
            skip_pins=True,
            skip_collections=True,
            skip_trials=True,
        ),
        projects_dir=ws["projects_dir"],
        ledger_path=ws["ledger_path"],
        manifest_path=ws["manifest_path"],
        analytics_path=ws["analytics_path"],
    )
    assert report["ok"] is True
    assert report["summary"]["steps_skipped"] == 4
    assert report["summary"]["steps_ok"] == 0
    assert report["summary"]["steps_failed"] == 0
    for step_name in ("analytics", "pins", "collections", "trials"):
        assert report["steps"][step_name]["skipped"] is True
        assert report["steps"][step_name]["ok"] is True


def test_per_step_failure_isolation_continues_remaining_steps(tmp_path: Path) -> None:
    ws = _setup_workspace(tmp_path)

    # 1. Analytics refresh fails (falls back to cached snapshot) + Pins fails, while Collections & Trials still succeed!
    analytics_err = _FakeAnalyticsClient(
        error=RuntimeError(
            f"HTTP 502 upstream failed for uid={_SYNTHETIC_UID} SESSDATA={_SYNTHETIC_SESSDATA} @{_SYNTHETIC_UNAME}"
        )
    )
    pins_err = _FakePublisher(
        error=RuntimeError(f"Auth expired bili_jct={_SYNTHETIC_CSRF} for @SomeMention in {tmp_path}")
    )
    col_ok = _FakeCollectionManager(
        plan_result={
            "action": "dry_run",
            "requested_mode": "auto",
            "active_mode": "series",
            "blocked_reason": None,
            "eligibility": {"official_season_enabled": False, "space_series_enabled": True},
            "manifest_coverage": {
                "total_public": 2,
                "covered_public": 2,
                "uncovered_public_count": 0,
                "coverage_pct": 100.0,
            },
            "summary": {
                "create": 0,
                "add_archives": 0,
                "recreate_public": 0,
                "noop": 1,
                "deferred_empty": 1,
                "blocked": 0,
            },
            "operations": [],
        }
    )

    report = run_daily_ops(
        DailyOpsOptions(),
        projects_dir=ws["projects_dir"],
        ledger_path=ws["ledger_path"],
        manifest_path=ws["manifest_path"],
        analytics_path=ws["analytics_path"],
        analytics_client=analytics_err,
        publisher=pins_err,
        collection_manager=col_ok,
        now_ts=1_800_000_000.0,
    )
    md = render_daily_ops_markdown(report)

    assert report["ok"] is False
    assert report["summary"]["failed_steps"] == ["analytics", "pins"]
    assert report["summary"]["steps_failed"] == 2
    assert report["summary"]["steps_ok"] == 2

    # Step 1 fell back to cached snapshot while recording scrubbed error
    assert report["steps"]["analytics"]["ok"] is False
    assert report["steps"]["analytics"]["status"] == "error_fallback_cached"
    assert report["steps"]["analytics"]["fallback_used"] is True
    assert report["steps"]["analytics"]["totals"]["view"] == 800

    # Step 2 isolated error
    assert report["steps"]["pins"]["ok"] is False
    assert report["steps"]["pins"]["status"] == "error"

    # Steps 3 & 4 still ran cleanly!
    assert report["steps"]["collections"]["ok"] is True
    assert report["steps"]["trials"]["ok"] is True
    assert report["steps"]["trials"]["pilot_counts"]["total"] == 2

    assert "ATTENTION_REQUIRED" in md
    _assert_zero_pii(report, md, extra_forbidden=[str(tmp_path), "SomeMention"])

    # 2. Collections gate_halted + Trials exception isolation
    col_halted = _FakeCollectionManager(
        apply_result={
            "action": "apply",
            "requested_mode": "series",
            "active_mode": "series",
            "blocked_reason": None,
            "applied": False,
            "all_verified": False,
            "manifest_saved": False,
            "halted_gate": {"gate_type": "captcha_or_risk", "message": "风控校验失败"},
            "results": [{"key": "bucket_live", "name": "Live Bucket", "action": "create", "status": "failed"}],
            "verified_readback": {
                "collections": [],
                "manifest_coverage": {"total_public": 2, "covered_public": 0, "coverage_pct": 0.0},
            },
        }
    )

    def _failing_trials(**_kwargs: Any) -> Dict[str, Any]:
        raise ValueError(f"Corrupt trial ledger at {tmp_path}/bad @BadUser")

    report2 = run_daily_ops(
        DailyOpsOptions(apply=True, skip_analytics=True, skip_pins=True),
        projects_dir=ws["projects_dir"],
        ledger_path=ws["ledger_path"],
        manifest_path=ws["manifest_path"],
        analytics_path=ws["analytics_path"],
        collection_manager=col_halted,
        trial_evaluator=_failing_trials,
    )
    md2 = render_daily_ops_markdown(report2)
    assert report2["ok"] is False
    assert report2["steps"]["collections"]["status"] == "gate_halted"
    assert report2["steps"]["collections"]["ok"] is False
    assert report2["steps"]["trials"]["status"] == "error"
    assert report2["steps"]["trials"]["ok"] is False
    _assert_zero_pii(report2, md2, extra_forbidden=[str(tmp_path), "BadUser"])


def test_trial_t24h_and_t72h_alerts_and_dashboard(tmp_path: Path) -> None:
    now_ts = 1_800_000_000.0
    projects_dir = tmp_path / "projects"
    _write_brief(projects_dir, "trial_24h_warn", series_id="s_24", title="Pilot 24h", bvid="BV_SYN_T24")
    _write_brief(projects_dir, "trial_72h_l2", series_id="s_72_l2", title="Pilot 72h L2", bvid="BV_SYN_T72_L2")
    _write_brief(projects_dir, "trial_72h_low", series_id="s_72_low", title="Pilot 72h Low", bvid="BV_SYN_T72_LOW")
    _write_brief(projects_dir, "trial_sched", series_id="s_sched", title="Pilot Scheduled", bvid="BV_SYN_SCHED")

    ledger_path = _write_ledger(
        tmp_path / "library" / "creative_ledger.json",
        [
            {"project_id": "trial_24h_warn", "bvid": "BV_SYN_T24"},
            {"project_id": "trial_72h_l2", "bvid": "BV_SYN_T72_L2"},
            {"project_id": "trial_72h_low", "bvid": "BV_SYN_T72_LOW"},
            {"project_id": "trial_sched", "bvid": "BV_SYN_SCHED"},
        ],
    )
    analytics_path = _write_analytics(
        tmp_path / "analytics.json",
        [
            {
                "bvid": "BV_SYN_T24",
                "aid": 2001,
                "title": "Pilot 24h",
                "state": 0,
                "ptime": int(now_ts - 30 * 3600),
                "stat": {"view": 400, "like": 20, "coin": 2, "favorite": 6, "reply": 5, "danmaku": 4, "share": 1},
                "diagnose": {"tm_stars": 3.0, "crash_rate_pct": 44.5, "full_play_ratio_pct": 28.0},
            },
            {
                "bvid": "BV_SYN_T72_L2",
                "aid": 2002,
                "title": "Pilot 72h L2",
                "state": 0,
                "ptime": int(now_ts - 80 * 3600),
                "stat": {
                    "view": 5000,
                    "like": 400,
                    "coin": 120,
                    "favorite": 300,
                    "reply": 40,
                    "danmaku": 60,
                    "share": 50,
                },
                "diagnose": {"tm_stars": 4.6, "crash_rate_pct": 21.0, "full_play_ratio_pct": 48.0},
            },
            {
                "bvid": "BV_SYN_T72_LOW",
                "aid": 2003,
                "title": "Pilot 72h Low",
                "state": 0,
                "ptime": int(now_ts - 90 * 3600),
                "stat": {"view": 120, "like": 5, "coin": 0, "favorite": 1, "reply": 1, "danmaku": 0, "share": 0},
                "diagnose": {"tm_stars": 2.9, "crash_rate_pct": 52.0, "full_play_ratio_pct": 19.0},
            },
            {
                "bvid": "BV_SYN_SCHED",
                "aid": 2004,
                "title": "Pilot Scheduled",
                "state": -40,
                "dtime": int(now_ts + 48 * 3600),
                "stat": {"view": 0, "like": 0, "coin": 0, "favorite": 0, "reply": 0, "danmaku": 0, "share": 0},
            },
        ],
    )

    report = run_daily_ops(
        DailyOpsOptions(offline=True, skip_collections=True),
        projects_dir=projects_dir,
        ledger_path=ledger_path,
        analytics_path=analytics_path,
        now_ts=now_ts,
    )
    md = render_daily_ops_markdown(report)

    trials = report["steps"]["trials"]
    assert trials["ok"] is True
    assert trials["pilot_counts"]["total"] == 4
    assert trials["pilot_counts"]["active"] == 3
    assert trials["pilot_counts"]["completed_72h"] == 2
    assert trials["stage_counts"][STAGE_T_24H_DIAGNOSTIC] == 1
    assert trials["stage_counts"][STAGE_T_72H_FINAL] == 2
    assert trials["stage_counts"][STAGE_SCHEDULED] == 1
    assert trials["recommended_winner"] == "trial_72h_l2"

    alerts = trials["alerts"]
    by_proj = {a["project_id"]: a for a in alerts}
    assert set(by_proj.keys()) == {"trial_24h_warn", "trial_72h_l2", "trial_72h_low"}
    assert by_proj["trial_24h_warn"]["window"] == "T+24h"
    assert by_proj["trial_24h_warn"]["severity"] == "warning"
    assert by_proj["trial_72h_l2"]["window"] == "T+72h"
    assert by_proj["trial_72h_l2"]["severity"] == "success"
    assert by_proj["trial_72h_l2"]["verdict"] == VERDICT_L2_READY
    assert by_proj["trial_72h_low"]["window"] == "T+72h"
    assert by_proj["trial_72h_low"]["severity"] == "warning"
    assert by_proj["trial_72h_low"]["verdict"] == VERDICT_ITERATE_BELOW_L1

    assert "T+24h" in md
    assert "T+72h" in md
    assert "L2_READY_OPTIONAL_CHARGING" in md
    _assert_zero_pii(report, md, extra_forbidden=[str(tmp_path)])


def test_strict_zero_pii_scrubs_toxic_inputs_and_dirty_markdown(tmp_path: Path) -> None:
    projects_dir = tmp_path / "projects"
    _write_brief(projects_dir, "pii_pilot", series_id="s_pii", title="Clean Title @MentionedViewer", bvid="BV_SYN_PII")
    ledger_path = _write_ledger(
        tmp_path / "library" / "creative_ledger.json", [{"project_id": "pii_pilot", "bvid": "BV_SYN_PII"}]
    )
    manifest_path = _write_manifest(
        tmp_path / "library" / "collections_manifest.json",
        [{"key": "pii_col", "name": "Collection @TagLeaker", "bvids": ["BV_SYN_PII"]}],
    )
    analytics_path = _write_analytics(
        tmp_path / "analytics.json",
        [
            {
                "bvid": "BV_SYN_PII",
                "aid": 3001,
                "title": f"Video by {_SYNTHETIC_UNAME} @HiddenHandle",
                "state": 0,
                "ptime": 1_799_000_000,
                "stat": {"view": 100, "like": 10, "coin": 2, "favorite": 3, "reply": 5, "danmaku": 1, "share": 1},
                "recent_comments": [
                    {"uname": _SYNTHETIC_VIEWER, "message": "Hello @MentionedViewer secret@example.com"},
                    {"uname": _SYNTHETIC_UNAME, "message": "Self reply", "is_upper": True},
                ],
            }
        ],
        account={
            "uid": _SYNTHETIC_UID,
            "mid": int(_SYNTHETIC_UID),
            "uname": _SYNTHETIC_UNAME,
            "cookies": f"SESSDATA={_SYNTHETIC_SESSDATA}; bili_jct={_SYNTHETIC_CSRF}",
            "logged_in": True,
            "follower": 88,
        },
        directives=[
            {
                "priority": "P0",
                "type": "viewer_request",
                "requester": _SYNTHETIC_VIEWER,
                "reason": f"@{_SYNTHETIC_VIEWER}",
            }
        ],
    )

    pub_mock = _FakePublisher(
        items=[
            {
                "project_id": "pii_pilot",
                "bvid": "BV_SYN_PII",
                "aid": 3001,
                "status": "check_failed",
                "error": f"api_error uid={_SYNTHETIC_UID} email=secret@example.com @LeakedHandle",
            }
        ]
    )
    col_mock = _FakeCollectionManager(
        plan_result={
            "action": "dry_run",
            "requested_mode": "auto",
            "active_mode": "series",
            "blocked_reason": None,
            "account": {"uid": _SYNTHETIC_UID, "uname": _SYNTHETIC_UNAME},
            "manifest_coverage": {
                "total_public": 1,
                "covered_public": 1,
                "uncovered_public_count": 0,
                "coverage_pct": 100.0,
            },
            "summary": {
                "create": 0,
                "add_archives": 0,
                "recreate_public": 0,
                "noop": 1,
                "deferred_empty": 0,
                "blocked": 0,
            },
            "operations": [
                {
                    "key": "pii_col",
                    "name": f"Collection @{_SYNTHETIC_VIEWER}",
                    "action": "noop",
                    "remote_id": 9001,
                    "existing_count": 1,
                    "desired_public_count": 1,
                    "missing_public_count": 0,
                    "deferred_scheduled_bvids": [],
                }
            ],
        }
    )

    report = run_daily_ops(
        DailyOpsOptions(),
        projects_dir=projects_dir,
        ledger_path=ledger_path,
        manifest_path=manifest_path,
        analytics_path=analytics_path,
        analytics_client=_FakeAnalyticsClient(report=json.loads(analytics_path.read_text(encoding="utf-8"))),
        publisher=pub_mock,
        collection_manager=col_mock,
        now_ts=1_800_000_000.0,
    )
    md = render_daily_ops_markdown(report)
    _assert_zero_pii(
        report,
        md,
        extra_forbidden=[
            "MentionedViewer",
            "TagLeaker",
            "HiddenHandle",
            "LeakedHandle",
            "secret@example.com",
            str(tmp_path),
            str(Path.home()),
        ],
    )

    # Belt-and-suspenders: render_daily_ops_markdown also scrubs manually crafted dirty dicts
    dirty_md = render_daily_ops_markdown(
        {
            "ok": False,
            "mode": "dry_run",
            "offline": True,
            "uid": _SYNTHETIC_UID,
            "steps": {
                "analytics": {"status": "error", "ok": False, "error": f"SESSDATA={_SYNTHETIC_SESSDATA} @DirtyTag"},
                "pins": {"status": "skipped", "ok": True, "skipped": True},
                "collections": {"status": "skipped", "ok": True, "skipped": True},
                "trials": {"status": "skipped", "ok": True, "skipped": True},
            },
            "alerts": [{"severity": "error", "window": "ops", "message": f"Failed for mid={_SYNTHETIC_UID} @DirtyTag"}],
        }
    )
    assert _SYNTHETIC_SESSDATA not in dirty_md
    assert _SYNTHETIC_UID not in dirty_md
    assert "@DirtyTag" not in dirty_md


def test_cli_daily_ops_json_save_and_subprocess(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    ws = _setup_workspace(tmp_path)
    md_out = tmp_path / "reports" / "daily_ops.md"

    parser = cli.build_parser()
    args = parser.parse_args(
        [
            "daily-ops",
            "--offline",
            "--tier",
            DEFAULT_TRIAL_TIER,
            "--mode",
            "auto",
            "--projects-dir",
            str(ws["projects_dir"]),
            "--ledger",
            str(ws["ledger_path"]),
            "--manifest",
            str(ws["manifest_path"]),
            "--analytics",
            str(ws["analytics_path"]),
            "--json",
            "--save",
            str(md_out),
        ]
    )
    rc = args.func(args)
    assert rc == 0

    captured = capsys.readouterr()
    parsed = json.loads(captured.out)
    assert parsed["ok"] is True
    assert parsed["mode"] == "dry_run"
    assert parsed["offline"] is True
    assert parsed["steps"]["analytics"]["status"] == "cached"
    assert parsed["steps"]["pins"]["status"] == "skipped_offline"
    assert parsed["steps"]["collections"]["coverage"]["ratio"] == "2/2"
    assert parsed["steps"]["trials"]["pilot_counts"]["total"] == 2

    assert md_out.is_file()
    saved_md = md_out.read_text(encoding="utf-8")
    assert "# ContentFlow Daily Publish Ops Dashboard" in saved_md
    assert "2/2" in saved_md
    _assert_zero_pii(parsed, saved_md, extra_forbidden=[str(tmp_path)])

    # Incompatible --apply + --offline returns exit code 1 cleanly
    bad_args = parser.parse_args(["daily-ops", "--apply", "--offline"])
    assert bad_args.func(bad_args) == 1
    _ = capsys.readouterr()

    # Step failure (missing manifest) returns exit code 1 while still printing JSON with remaining steps complete
    fail_args = parser.parse_args(
        [
            "daily-ops",
            "--offline",
            "--projects-dir",
            str(ws["projects_dir"]),
            "--ledger",
            str(ws["ledger_path"]),
            "--manifest",
            str(tmp_path / "nonexistent_manifest.json"),
            "--analytics",
            str(ws["analytics_path"]),
            "--json",
        ]
    )
    assert fail_args.func(fail_args) == 1
    fail_payload = json.loads(capsys.readouterr().out)
    assert fail_payload["ok"] is False
    assert fail_payload["steps"]["collections"]["ok"] is False
    assert fail_payload["steps"]["trials"]["ok"] is True

    # Real subprocess smoke test with --offline --json
    proc = subprocess.run(
        [
            sys.executable,
            str(Path(cli.__file__).resolve()),
            "daily-ops",
            "--offline",
            "--projects-dir",
            str(ws["projects_dir"]),
            "--ledger",
            str(ws["ledger_path"]),
            "--manifest",
            str(ws["manifest_path"]),
            "--analytics",
            str(ws["analytics_path"]),
            "--json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    sub_payload = json.loads(proc.stdout)
    assert sub_payload["ok"] is True
    assert sub_payload["steps"]["collections"]["coverage"]["ratio"] == "2/2"


def test_dry_run_propagates_live_analytics_snapshot_to_trials_without_disk(tmp_path: Path) -> None:
    now_ts = 1_800_000_000.0
    projects_dir = tmp_path / "projects"
    _write_brief(projects_dir, "pilot_live_a", series_id="series_a", title="Live Pilot A", bvid="BV_SYN_LIVE_A")
    ledger_path = _write_ledger(
        tmp_path / "library" / "creative_ledger.json",
        [{"project_id": "pilot_live_a", "bvid": "BV_SYN_LIVE_A", "series_id": "series_a"}],
    )

    # Stale on-disk snapshot where pilot is still scheduled with 0 views
    stale_ts = "2026-12-01T00:00:00+00:00"
    stale_path = _write_analytics(
        tmp_path / "analytics" / "stale_bilibili_latest.json",
        [
            {
                "bvid": "BV_SYN_LIVE_A",
                "aid": 4001,
                "title": "Live Pilot A",
                "state": -40,
                "state_desc": "通过审核，等待发布",
                "dtime": int(now_ts + 24 * 3600),
                "stat": {"view": 0, "like": 0, "coin": 0, "favorite": 0, "danmaku": 0, "reply": 0, "share": 0},
            }
        ],
        timestamp=stale_ts,
    )
    stale_text_before = stale_path.read_text(encoding="utf-8")

    # Fresh live in-memory snapshot returned by Step 1 (T+80h, passing L2 with 4600 views + raw PII to scrub)
    fresh_ts = "2026-12-15T18:45:00+00:00"
    fresh_live_snapshot: Dict[str, Any] = {
        "timestamp": fresh_ts,
        "account": {
            "uid": _SYNTHETIC_UID,
            "uname": _SYNTHETIC_UNAME,
            "logged_in": True,
            "level": 5,
            "follower": 95,
        },
        "archives_summary": {"pubed": 1, "is_pubing": 0, "not_pubed": 0, "total": 1},
        "totals": {"view": 4600, "like": 410, "coin": 95, "favorite": 240, "danmaku": 50, "reply": 34, "share": 40},
        "archives": [
            {
                "bvid": "BV_SYN_LIVE_A",
                "aid": 4001,
                "title": f"Live Pilot A @{_SYNTHETIC_VIEWER}",
                "state": 0,
                "state_desc": "开放浏览",
                "ptime": int(now_ts - 80 * 3600),
                "stat": {
                    "view": 4600,
                    "like": 410,
                    "coin": 95,
                    "favorite": 240,
                    "danmaku": 50,
                    "reply": 34,
                    "share": 40,
                },
                "diagnose": {"tm_stars": 4.6, "crash_rate_pct": 20.5, "full_play_ratio_pct": 49.0},
                "recent_comments": [{"uname": _SYNTHETIC_UNAME, "message": "creator pin", "is_upper": True}],
            }
        ],
        "optimization_directives": [],
    }

    # Case 1: Stale on-disk snapshot exists — dry-run must NOT overwrite disk, yet Step 4 evaluates fresh live data
    analytics_mock = _FakeAnalyticsClient(report=fresh_live_snapshot)
    report = run_daily_ops(
        DailyOpsOptions(apply=False, skip_pins=True, skip_collections=True),
        projects_dir=projects_dir,
        ledger_path=ledger_path,
        analytics_path=stale_path,
        analytics_client=analytics_mock,
        now_ts=now_ts,
    )
    md = render_daily_ops_markdown(report)

    assert analytics_mock.calls == [False]
    assert stale_path.read_text(encoding="utf-8") == stale_text_before
    assert report["ok"] is True
    assert report["steps"]["analytics"]["source"] == "live"
    assert report["steps"]["analytics"]["snapshot_saved"] is False
    assert report["steps"]["trials"]["ok"] is True
    assert report["steps"]["trials"]["analytics_available"] is True
    assert report["steps"]["trials"]["snapshot_timestamp"] == fresh_ts
    assert report["steps"]["trials"]["race_status"] == "l2_ready"
    assert report["steps"]["trials"]["recommended_winner"] == "pilot_live_a"
    assert report["steps"]["trials"]["pilots"][0]["views"] == 4600
    assert report["steps"]["trials"]["pilots"][0]["verdict"] == VERDICT_L2_READY
    _assert_zero_pii(report, md, extra_forbidden=[str(tmp_path)])

    # Case 2: On-disk snapshot does not exist at all — dry-run still evaluates fresh live snapshot in memory
    missing_path = tmp_path / "analytics" / "missing_bilibili_latest.json"
    analytics_mock2 = _FakeAnalyticsClient(report=fresh_live_snapshot)
    report_missing = run_daily_ops(
        DailyOpsOptions(apply=False, skip_pins=True, skip_collections=True),
        projects_dir=projects_dir,
        ledger_path=ledger_path,
        analytics_path=missing_path,
        analytics_client=analytics_mock2,
        now_ts=now_ts,
    )
    assert not missing_path.exists()
    assert report_missing["ok"] is True
    assert report_missing["steps"]["trials"]["analytics_available"] is True
    assert report_missing["steps"]["trials"]["snapshot_timestamp"] == fresh_ts
    assert report_missing["steps"]["trials"]["race_status"] == "l2_ready"
    assert report_missing["steps"]["trials"]["recommended_winner"] == "pilot_live_a"


def test_legacy_trial_evaluator_signature_backwards_compatibility(tmp_path: Path) -> None:
    ws = _setup_workspace(tmp_path)
    snap_data = json.loads(ws["analytics_path"].read_text(encoding="utf-8"))
    captured_legacy: List[Dict[str, Any]] = []

    def _legacy_eval(
        projects_root: Path,
        ledger_path: Path,
        analytics_path: Path,
        tier: str,
        now_ts: Optional[float],
    ) -> Dict[str, Any]:
        captured_legacy.append(
            {
                "projects_root": projects_root,
                "ledger_path": ledger_path,
                "analytics_path": analytics_path,
                "tier": tier,
                "now_ts": now_ts,
            }
        )
        return {
            "tier": tier,
            "analytics_available": True,
            "snapshot_timestamp": snap_data["timestamp"],
            "creator_tier": "<1k",
            "race_status": "scheduled_pending",
            "recommended_winner": None,
            "recommendation": "legacy mock ok",
            "summary": {"total_projects": 0, "active_count": 0, "completed_72h_count": 0},
            "pilots": [],
        }

    report = run_daily_ops(
        DailyOpsOptions(apply=False, skip_pins=True, skip_collections=True),
        projects_dir=ws["projects_dir"],
        ledger_path=ws["ledger_path"],
        analytics_path=ws["analytics_path"],
        analytics_client=_FakeAnalyticsClient(report=snap_data),
        trial_evaluator=_legacy_eval,
        now_ts=1_800_000_000.0,
    )
    assert report["ok"] is True
    assert report["steps"]["trials"]["ok"] is True
    assert report["steps"]["trials"]["recommendation"] == "legacy mock ok"
    assert len(captured_legacy) == 1


def test_cli_broken_pipe_exits_cleanly_zero(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # 1. In-process test: subcommand raises BrokenPipeError -> cli.main() catches and returns 0
    class _FakeArgs:
        @staticmethod
        def func(_args: Any) -> int:
            raise BrokenPipeError(32, "Broken pipe")

    class _FakeParser:
        @staticmethod
        def parse_args() -> _FakeArgs:
            return _FakeArgs()

    monkeypatch.setattr(cli, "build_parser", lambda: _FakeParser())
    assert cli.main() == 0

    # 2. In-process test: SystemExit(0) (e.g. --help) with BrokenPipeError on stdout flush -> returns 0
    class _HelpExitParser:
        @staticmethod
        def parse_args() -> Any:
            raise SystemExit(0)

    class _BrokenFlushStdout:
        def flush(self) -> None:
            raise BrokenPipeError(32, "Broken pipe")

    monkeypatch.setattr(cli, "build_parser", lambda: _HelpExitParser())
    monkeypatch.setattr(sys, "stdout", _BrokenFlushStdout())
    assert cli.main() == 0
    monkeypatch.undo()

    # 3. Real OS pipe subprocess test: large daily-ops JSON (>128 KiB) closed early by reader (like `| head -n 1`)
    ws = _setup_workspace(tmp_path)
    large_collections = [
        {
            "key": f"bucket_{idx:04d}",
            "name": f"Synthetic Large Collection Bucket {idx:04d}",
            "skip_if_empty": True,
            "bvids": [f"BV_SYN_ITEM_{idx:04d}"],
        }
        for idx in range(600)
    ]
    large_manifest = _write_manifest(tmp_path / "library" / "large_manifest.json", large_collections)

    proc = subprocess.Popen(
        [
            sys.executable,
            str(Path(cli.__file__).resolve()),
            "daily-ops",
            "--offline",
            "--projects-dir",
            str(ws["projects_dir"]),
            "--ledger",
            str(ws["ledger_path"]),
            "--manifest",
            str(large_manifest),
            "--analytics",
            str(ws["analytics_path"]),
            "--json",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    assert proc.stdout is not None and proc.stderr is not None
    first_line = proc.stdout.readline()
    # Close the read end immediately while the child still has >100 KiB to write -> deterministic kernel EPIPE
    proc.stdout.close()
    stderr_out = proc.stderr.read()
    proc.stderr.close()
    rc = proc.wait(timeout=15)

    assert first_line.strip() == "{"
    assert rc == 0, f"Expected clean exit code 0 on BrokenPipeError, got {rc}; stderr={stderr_out!r}"
    assert stderr_out == "", f"Expected zero stderr output on BrokenPipeError, got: {stderr_out!r}"


def test_k21_open_source_cleanliness() -> None:
    module_src = Path("core/daily_ops.py").read_text(encoding="utf-8")
    assert re.search(r"BV1[0-9A-Za-z]{10}", module_src) is None
    assert re.search(r"\b\d{3}_[a-z0-9_]+", module_src) is None
    assert "5200807" not in module_src
    assert "5200233" not in module_src
    assert "AI合租搞笑日常" not in module_src


def test_run_daily_ops_cron_wrapper_flock_proxy_and_log_rotation(tmp_path: Path) -> None:
    """Verifies scripts/run_daily_ops_cron.sh permissions, proxy defaults, flock guard, and log rotation."""
    import fcntl
    import os

    script = Path(__file__).resolve().parents[1] / "scripts" / "run_daily_ops_cron.sh"
    assert script.is_file()
    assert os.access(script, os.X_OK), "scripts/run_daily_ops_cron.sh must be executable"
    syntax = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True, check=False)
    assert syntax.returncode == 0, syntax.stderr

    src = script.read_text(encoding="utf-8")
    assert "/home/" not in src
    assert "DedeUserID" not in src
    assert "SESSDATA" not in src
    assert "/tmp/contentflow_daily_ops.lock" not in src
    assert "${HOME}/.contentflow/logs/daily_ops.lock" in src
    assert "${BILIBILI_PROXY-http://127.0.0.1:7890}" in src

    capture_json = tmp_path / "captured.json"
    stub_py = tmp_path / "stub_python.sh"
    stub_py.write_text(
        f"""#!/usr/bin/env bash
"{sys.executable}" -c '
import json, os, sys
out = {{
    "argv": sys.argv[1:],
    "HTTP_PROXY": os.environ.get("HTTP_PROXY"),
    "HTTPS_PROXY": os.environ.get("HTTPS_PROXY"),
    "http_proxy": os.environ.get("http_proxy"),
    "https_proxy": os.environ.get("https_proxy"),
    "ALL_PROXY": os.environ.get("ALL_PROXY"),
    "all_proxy": os.environ.get("all_proxy"),
}}
open(os.environ["CAPTURE_JSON"], "w", encoding="utf-8").write(json.dumps(out))
print("STUB_DAILY_OPS_OK")
' "$@"
""",
        encoding="utf-8",
    )
    stub_py.chmod(0o755)

    lock_file = tmp_path / "daily_ops.lock"
    log_file = tmp_path / "logs" / "daily_ops.log"
    save_file = tmp_path / "analytics" / "daily_ops_latest.md"

    base_env = {
        k: v
        for k, v in os.environ.items()
        if k
        not in {"BILIBILI_PROXY", "HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"}
    }
    base_env.update(
        {
            "CONTENTFLOW_PYTHON": str(stub_py),
            "CONTENTFLOW_DAILY_OPS_LOCK": str(lock_file),
            "CONTENTFLOW_DAILY_OPS_LOG": str(log_file),
            "CONTENTFLOW_DAILY_OPS_SAVE": str(save_file),
            "CAPTURE_JSON": str(capture_json),
        }
    )

    # 1. Default proxy (http://127.0.0.1:7890) & exact daily-ops --apply --save argv
    res1 = subprocess.run([str(script)], env=base_env, capture_output=True, text=True, check=False, timeout=15)
    assert res1.returncode == 0, res1.stderr
    cap1 = json.loads(capture_json.read_text(encoding="utf-8"))
    assert cap1["argv"] == ["cli.py", "daily-ops", "--apply", "--save", str(save_file)]
    assert cap1["HTTP_PROXY"] == "http://127.0.0.1:7890"
    assert cap1["HTTPS_PROXY"] == "http://127.0.0.1:7890"
    assert "STUB_DAILY_OPS_OK" in log_file.read_text(encoding="utf-8")

    # 2. Custom BILIBILI_PROXY, BILIBILI_PROXY=none, and BILIBILI_PROXY="" (empty string disables proxy + ALL_PROXY)
    res2 = subprocess.run(
        [str(script)],
        env={**base_env, "BILIBILI_PROXY": "http://127.0.0.1:9876"},
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert res2.returncode == 0
    assert json.loads(capture_json.read_text(encoding="utf-8"))["HTTPS_PROXY"] == "http://127.0.0.1:9876"

    res3 = subprocess.run(
        [str(script)],
        env={
            **base_env,
            "BILIBILI_PROXY": "none",
            "ALL_PROXY": "socks5://127.0.0.1:7890",
            "all_proxy": "socks5://127.0.0.1:7890",
        },
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert res3.returncode == 0
    cap3 = json.loads(capture_json.read_text(encoding="utf-8"))
    assert cap3["HTTPS_PROXY"] is None
    assert cap3["ALL_PROXY"] is None
    assert cap3["all_proxy"] is None

    res_empty_proxy = subprocess.run(
        [str(script)],
        env={
            **base_env,
            "BILIBILI_PROXY": "",
            "HTTP_PROXY": "http://127.0.0.1:7890",
            "HTTPS_PROXY": "http://127.0.0.1:7890",
            "ALL_PROXY": "socks5://127.0.0.1:7890",
            "all_proxy": "socks5://127.0.0.1:7890",
        },
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert res_empty_proxy.returncode == 0
    cap_empty = json.loads(capture_json.read_text(encoding="utf-8"))
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
        assert cap_empty[key] is None, f"BILIBILI_PROXY='' failed to unset {key}"

    # 2b. Caller passing --offline or --dry-run must NOT get hardcoded --apply
    res_offline = subprocess.run(
        [str(script), "--offline"], env=base_env, capture_output=True, text=True, check=False, timeout=15
    )
    assert res_offline.returncode == 0
    cap_offline = json.loads(capture_json.read_text(encoding="utf-8"))
    assert "--apply" not in cap_offline["argv"]
    assert cap_offline["argv"] == ["cli.py", "daily-ops", "--save", str(save_file), "--offline"]

    res_dry = subprocess.run(
        [str(script), "--dry-run"], env=base_env, capture_output=True, text=True, check=False, timeout=15
    )
    assert res_dry.returncode == 0
    cap_dry = json.loads(capture_json.read_text(encoding="utf-8"))
    assert "--apply" not in cap_dry["argv"]
    assert cap_dry["argv"] == ["cli.py", "daily-ops", "--save", str(save_file), "--dry-run"]

    # 3. Flock guard skips cleanly when lock is already held
    capture_json.unlink()
    with lock_file.open("w", encoding="utf-8") as lock_fh:
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            res_busy = subprocess.run(
                [str(script)], env=base_env, capture_output=True, text=True, check=False, timeout=15
            )
        finally:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
    assert res_busy.returncode == 0
    assert not capture_json.exists()
    assert "SKIP: daily-ops lock busy" in log_file.read_text(encoding="utf-8")

    # 4. Log rotation moves oversized daily_ops.log to daily_ops.log.1
    rot_env = {**base_env, "CONTENTFLOW_DAILY_OPS_LOG_MAX_BYTES": "64", "CONTENTFLOW_DAILY_OPS_LOG_BACKUPS": "2"}
    res_rot = subprocess.run([str(script)], env=rot_env, capture_output=True, text=True, check=False, timeout=15)
    assert res_rot.returncode == 0
    assert (log_file.parent / "daily_ops.log.1").is_file()
    assert "START: daily-ops" in log_file.read_text(encoding="utf-8")

    # 4b. CONTENTFLOW_DAILY_OPS_LOG_BACKUPS=0 must NOT create .1 backup
    zero_log = tmp_path / "logs_zero" / "daily_ops.log"
    zero_log.parent.mkdir(parents=True, exist_ok=True)
    zero_log.write_text("X" * 200 + "\n", encoding="utf-8")
    zero_env = {
        **base_env,
        "CONTENTFLOW_DAILY_OPS_LOG": str(zero_log),
        "CONTENTFLOW_DAILY_OPS_LOG_MAX_BYTES": "64",
        "CONTENTFLOW_DAILY_OPS_LOG_BACKUPS": "0",
    }
    res_zero = subprocess.run([str(script)], env=zero_env, capture_output=True, text=True, check=False, timeout=15)
    assert res_zero.returncode == 0
    assert not (zero_log.parent / "daily_ops.log.1").exists()
    assert "START: daily-ops" in zero_log.read_text(encoding="utf-8")

    # 5. Default lock under $HOME/.contentflow/logs (0700) and home path masked to ~/ in logs
    import stat

    fake_home = tmp_path / "fake_user_home"
    fake_home.mkdir()
    home_env = {
        k: v
        for k, v in base_env.items()
        if k not in {"CONTENTFLOW_DAILY_OPS_LOCK", "CONTENTFLOW_DAILY_OPS_LOG", "CONTENTFLOW_DAILY_OPS_SAVE"}
    }
    home_env["HOME"] = str(fake_home)
    res_home = subprocess.run([str(script)], env=home_env, capture_output=True, text=True, check=False, timeout=15)
    assert res_home.returncode == 0, res_home.stderr
    default_lock = fake_home / ".contentflow" / "logs" / "daily_ops.lock"
    default_log = fake_home / ".contentflow" / "logs" / "daily_ops.log"
    assert default_lock.is_file()
    assert stat.S_IMODE(default_lock.parent.stat().st_mode) == 0o700
    log_text = default_log.read_text(encoding="utf-8")
    assert str(fake_home) not in log_text
    assert "~/.contentflow/accounts/analytics/daily_ops_latest.md" in log_text

    # Also verify SKIP lock-busy log masks $HOME to ~/
    with default_lock.open("w", encoding="utf-8") as lock_fh:
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            res_home_busy = subprocess.run(
                [str(script)], env=home_env, capture_output=True, text=True, check=False, timeout=15
            )
        finally:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
    assert res_home_busy.returncode == 0
    log_text_busy = default_log.read_text(encoding="utf-8")
    assert str(fake_home) not in log_text_busy
    assert "~/.contentflow/logs/daily_ops.lock" in log_text_busy
