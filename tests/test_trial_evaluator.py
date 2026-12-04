"""Offline unit tests for core/trial_evaluator.py and cli.py evaluate-trials."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest

import cli
from core.trial_evaluator import (
    DEFAULT_TRIAL_TIER,
    STAGE_PRE_PRODUCTION,
    STAGE_SCHEDULED,
    STAGE_T_24H_DIAGNOSTIC,
    STAGE_T_72H_FINAL,
    STAGE_T_LT_24H,
    VERDICT_COLLECTING_DATA,
    VERDICT_ITERATE_BELOW_L1,
    VERDICT_L1_GREENLIGHT,
    VERDICT_L2_READY,
    VERDICT_PRE_PRODUCTION,
    VERDICT_SCHEDULED_PENDING,
    TrialRubric,
    discover_trial_projects,
    evaluate_trial_projects,
    render_trial_report_markdown,
)

_FORBIDDEN_PII_KEYS = {
    "uid",
    "mid",
    "vmid",
    "uname",
    "author",
    "owner",
    "cookies",
    "dede_userid",
    "recent_comments",
}


def _write_brief(
    projects_root: Path,
    dir_name: str,
    *,
    project_id: Optional[str] = None,
    series_id: str = "pilot_series_a",
    series_tier: Optional[str] = DEFAULT_TRIAL_TIER,
    nested_tier: bool = False,
    title: str = "Synthetic Pilot Episode",
    schedule_at: Optional[str] = "2026-12-10T12:00:00+08:00",
    target_duration_sec: float = 95.0,
    bvid: Optional[str] = None,
) -> Path:
    pdir = projects_root / dir_name
    pdir.mkdir(parents=True, exist_ok=True)
    payload: Dict[str, Any] = {
        "project_id": project_id or dir_name,
        "name": title,
        "target_duration_sec": target_duration_sec,
        "creative_spec": {},
    }
    if schedule_at is not None:
        payload["schedule_at"] = schedule_at
    if bvid is not None:
        payload["bvid"] = bvid
    if series_tier is not None:
        if nested_tier:
            payload["creative_spec"]["series_tier"] = series_tier
            payload["creative_spec"]["series_id"] = series_id
        else:
            payload["series_tier"] = series_tier
            payload["series_id"] = series_id
    brief_path = pdir / "brief.json"
    brief_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return brief_path


def _write_ledger(path: Path, episodes: List[Dict[str, Any]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"episodes": episodes}, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _write_analytics(
    path: Path,
    archives: List[Dict[str, Any]],
    *,
    account: Optional[Dict[str, Any]] = None,
    timestamp: str = "2026-12-15T12:00:00+00:00",
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    snap = {
        "timestamp": timestamp,
        "account": account if account is not None else {"uid": "<REDACTED>", "uname": "<REDACTED>", "follower": 42},
        "archives": archives,
    }
    path.write_text(json.dumps(snap, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _assert_zero_pii(report: Dict[str, Any], markdown_text: str, forbidden_values: List[str]) -> None:
    def _walk(node: Any) -> None:
        if isinstance(node, dict):
            for key, val in node.items():
                assert str(key).lower() not in _FORBIDDEN_PII_KEYS, f"Forbidden PII key found: {key}"
                _walk(val)
        elif isinstance(node, list):
            for item in node:
                _walk(item)

    _walk(report)
    serialized = json.dumps(report, ensure_ascii=False)
    for token in forbidden_values:
        assert token not in serialized, f"Forbidden token leaked in JSON: {token}"
        assert token not in markdown_text, f"Forbidden token leaked in Markdown: {token}"


def test_trial_rubric_defaults() -> None:
    rubric = TrialRubric()
    assert rubric.l1_views == 500
    assert rubric.l2_views == 3000
    assert rubric.l1_tm_stars == 3.8
    assert rubric.l2_tm_stars == 4.2
    assert rubric.l1_drop_3s_max == 32.0
    assert rubric.l2_drop_3s_max == 25.0
    assert rubric.l1_completion_min == 35.0
    assert rubric.l2_completion_min == 42.0
    assert rubric.l1_fav_rate_min == 2.0
    assert rubric.l2_fav_rate_min == 4.5
    assert rubric.l1_coin_rate_min == 0.8
    assert rubric.l2_coin_rate_min == 1.8
    assert rubric.l1_replies_min == 8
    assert rubric.l2_replies_min == 25


def test_discover_trial_projects_filters_and_sorts(tmp_path: Path) -> None:
    projects_root = tmp_path / "projects"
    _write_brief(projects_root, "020_pilot_beta", series_id="series_beta", nested_tier=True, title="Beta Pilot")
    _write_brief(projects_root, "010_pilot_alpha", series_id="series_alpha", title="Alpha Pilot")
    _write_brief(projects_root, "015_main_daily", series_id="series_daily", series_tier="main_daily", title="Daily")
    _write_brief(projects_root, "005_untagged", series_tier=None, title="Untagged")

    bad_dir = projects_root / "099_corrupted"
    bad_dir.mkdir(parents=True)
    (bad_dir / "brief.json").write_text("{not valid json", encoding="utf-8")

    matched = discover_trial_projects(projects_root, tier=DEFAULT_TRIAL_TIER)
    assert [p["project_id"] for p in matched] == ["010_pilot_alpha", "020_pilot_beta"]
    assert matched[0]["series_id"] == "series_alpha"
    assert matched[1]["series_id"] == "series_beta"
    assert matched[0]["target_duration_sec"] == 95.0
    assert str(tmp_path) not in json.dumps(matched)

    all_tiered = discover_trial_projects(projects_root, tier="all")
    assert [p["project_id"] for p in all_tiered] == ["010_pilot_alpha", "015_main_daily", "020_pilot_beta"]

    assert discover_trial_projects(tmp_path / "missing_dir") == []


def test_evaluate_pre_production_with_missing_and_empty_analytics(tmp_path: Path) -> None:
    projects_root = tmp_path / "projects"
    _write_brief(projects_root, "101_pilot_pre_a", series_id="s_alpha", title="Pilot Pre A")
    _write_brief(projects_root, "102_pilot_pre_b", series_id="s_beta", title="Pilot Pre B")
    ledger_path = _write_ledger(tmp_path / "library" / "creative_ledger.json", [])

    report = evaluate_trial_projects(
        projects_root=projects_root,
        ledger_path=ledger_path,
        analytics_path=tmp_path / "nonexistent_analytics.json",
        now_ts=1_800_000_000.0,
    )
    assert report["analytics_available"] is False
    assert report["race_status"] == "pre_production"
    assert report["recommended_winner"] is None
    assert report["summary"]["total_projects"] == 2
    assert report["summary"]["stage_counts"][STAGE_PRE_PRODUCTION] == 2
    assert report["summary"]["verdict_counts"][VERDICT_PRE_PRODUCTION] == 2
    assert report["ranking"] == []
    for pilot in report["pilots"]:
        assert pilot["stage"] == STAGE_PRE_PRODUCTION
        assert pilot["verdict"] == VERDICT_PRE_PRODUCTION
        assert pilot["readiness_score"] == 0.0
        assert pilot["rank"] is None

    md = render_trial_report_markdown(report)
    assert "101_pilot_pre_a" in md
    assert "PRE_PRODUCTION" in md


def test_evaluate_scheduled_by_state_and_future_pubtime(tmp_path: Path) -> None:
    now_ts = 1_800_000_000.0
    projects_root = tmp_path / "projects"
    _write_brief(projects_root, "201_sched_state", series_id="s_sched_a", title="Scheduled By State")
    _write_brief(projects_root, "202_sched_pubtime", series_id="s_sched_b", title="Scheduled By Future Pubtime")

    ledger_path = _write_ledger(
        tmp_path / "library" / "creative_ledger.json",
        [{"project_id": "201_sched_state", "bvid": "BV1TESTSCHED01"}],
    )
    analytics_path = _write_analytics(
        tmp_path / "analytics.json",
        [
            {
                "bvid": "BV1TESTSCHED01",
                "title": "Different Upload Title",
                "state": -40,
                "state_desc": "通过审核，等待发布",
                "ptime": int(now_ts - 3600),
                "dtime": int(now_ts + 48 * 3600),
                "stat": {"view": 0, "like": 0, "coin": 0, "favorite": 0, "reply": 0},
                "diagnose": {},
            },
            {
                "bvid": "BV1TESTSCHED02",
                "title": "Scheduled By Future Pubtime",
                "state": 0,
                "state_desc": "定时发布",
                "pubtime": int(now_ts + 10 * 3600),
                "stat": {"view": 0, "like": 0, "coin": 0, "favorite": 0, "reply": 0},
                "diagnose": {},
            },
        ],
    )

    report = evaluate_trial_projects(projects_root, ledger_path, analytics_path, now_ts=now_ts)
    assert report["race_status"] == "scheduled_pending"
    assert report["summary"]["stage_counts"][STAGE_SCHEDULED] == 2
    assert report["summary"]["verdict_counts"][VERDICT_SCHEDULED_PENDING] == 2
    assert report["ranking"] == []

    by_id = {p["project_id"]: p for p in report["pilots"]}
    assert by_id["201_sched_state"]["match_source"] == "ledger_bvid"
    assert by_id["201_sched_state"]["hours_until_publish"] == pytest.approx(48.0, abs=0.05)
    assert by_id["202_sched_pubtime"]["match_source"] == "exact_title"
    assert by_id["202_sched_pubtime"]["hours_until_publish"] == pytest.approx(10.0, abs=0.05)


def test_normalized_title_fallback_and_ignores_rejected_archives(tmp_path: Path) -> None:
    now_ts = 1_800_000_000.0
    projects_root = tmp_path / "projects"
    _write_brief(
        projects_root,
        "250_norm_match",
        series_id="s_norm",
        title="“100x Challenge?” Mystery Vault — Ep1!",
    )
    ledger_path = _write_ledger(tmp_path / "library" / "creative_ledger.json", [])
    analytics_path = _write_analytics(
        tmp_path / "analytics.json",
        [
            {
                "bvid": "BV1TESTREJ0001",
                "title": "100x Challenge Mystery Vault Ep1",
                "state": -2,
                "state_desc": "已退回",
                "reject_reason": "test reject",
                "ptime": int(now_ts - 100 * 3600),
                "stat": {"view": 0, "like": 0, "coin": 0, "favorite": 0, "reply": 0},
                "diagnose": {},
            },
            {
                "bvid": "BV1TESTLIVE001",
                "title": "100x Challenge Mystery Vault Ep1",
                "state": 0,
                "state_desc": "开放浏览",
                "ptime": int(now_ts - 10 * 3600),
                "stat": {"view": 120, "like": 12, "coin": 2, "favorite": 4, "reply": 2},
                "diagnose": {},
            },
        ],
    )

    report = evaluate_trial_projects(projects_root, ledger_path, analytics_path, now_ts=now_ts)
    pilot = report["pilots"][0]
    assert pilot["bvid"] == "BV1TESTLIVE001"
    assert pilot["match_source"] == "normalized_title"
    assert pilot["stage"] == STAGE_T_LT_24H
    assert pilot["verdict"] == VERDICT_COLLECTING_DATA


def test_t_lt_24h_and_t_24h_diagnostic_collecting(tmp_path: Path) -> None:
    now_ts = 1_800_000_000.0
    projects_root = tmp_path / "projects"
    _write_brief(projects_root, "301_early_6h", series_id="s_early", title="Early 6h Pilot")
    _write_brief(projects_root, "302_diag_36h", series_id="s_diag", title="Diagnostic 36h Pilot")

    ledger_path = _write_ledger(
        tmp_path / "library" / "creative_ledger.json",
        [
            {"project_id": "301_early_6h", "bvid": "BV1TESTEARLY01"},
            {"project_id": "302_diag_36h", "bvid": "BV1TESTDIAG002"},
        ],
    )
    analytics_path = _write_analytics(
        tmp_path / "analytics.json",
        [
            {
                "bvid": "BV1TESTEARLY01",
                "title": "Early 6h Pilot",
                "state": 0,
                "ptime": int(now_ts - 6 * 3600),
                "stat": {"view": 80, "like": 6, "coin": 1, "favorite": 2, "reply": 1},
                # Unpopulated 0.0 / 0.0 retention placeholders must become None
                "diagnose": {"tm_stars": 0.0, "crash_rate_pct": 0.0, "full_play_ratio_pct": 0.0},
            },
            {
                "bvid": "BV1TESTDIAG002",
                "title": "Diagnostic 36h Pilot",
                "state": 0,
                "ptime": int(now_ts - 36 * 3600),
                "stat": {"view": 4200, "like": 400, "coin": 90, "favorite": 220, "reply": 30},
                "diagnose": {"tm_stars": 3.4, "crash_rate_pct": 38.5, "full_play_ratio_pct": 44.0},
            },
        ],
    )

    report = evaluate_trial_projects(projects_root, ledger_path, analytics_path, now_ts=now_ts)
    assert report["race_status"] == "collecting_data"
    assert report["recommended_winner"] is None

    by_id = {p["project_id"]: p for p in report["pilots"]}
    early = by_id["301_early_6h"]
    assert early["stage"] == STAGE_T_LT_24H
    assert early["verdict"] == VERDICT_COLLECTING_DATA
    assert early["metrics"]["tm_stars"] is None
    assert early["metrics"]["drop_3s_pct"] is None
    assert early["metrics"]["completion_pct"] is None

    diag = by_id["302_diag_36h"]
    assert diag["stage"] == STAGE_T_24H_DIAGNOSTIC
    assert diag["age_hours"] == pytest.approx(36.0, abs=0.05)
    # Even with high views, verdict stays COLLECTING_DATA until 72h
    assert diag["verdict"] == VERDICT_COLLECTING_DATA
    notes_joined = " ".join(diag["diagnostic_notes"])
    assert "retention alert" in notes_joined.lower()
    assert "ctr alert" in notes_joined.lower()


def test_72h_below_l1_l1_greenlight_l2_ready_and_ranking(tmp_path: Path) -> None:
    now_ts = 1_800_000_000.0
    projects_root = tmp_path / "projects"
    _write_brief(projects_root, "401_pilot_l1", series_id="series_l1", title="Pilot L1 Greenlight")
    _write_brief(projects_root, "402_pilot_l2", series_id="series_l2", title="Pilot L2 Ready")
    _write_brief(projects_root, "403_pilot_low", series_id="series_low", title="Pilot Below L1")

    ledger_path = _write_ledger(
        tmp_path / "library" / "creative_ledger.json",
        [
            {"project_id": "401_pilot_l1", "bvid": "BV1TESTL100001"},
            {"project_id": "402_pilot_l2", "bvid": "BV1TESTL200002"},
            {"project_id": "403_pilot_low", "bvid": "BV1TESTLOW0003"},
        ],
    )
    analytics_path = _write_analytics(
        tmp_path / "analytics.json",
        [
            {
                "bvid": "BV1TESTL100001",
                "title": "Pilot L1 Greenlight",
                "state": 0,
                "ptime": int(now_ts - 80 * 3600),
                "stat": {"view": 900, "like": 63, "coin": 9, "favorite": 24, "reply": 12},
                "diagnose": {"tm_stars": 3.9, "crash_rate_pct": 30.0, "full_play_ratio_pct": 37.5},
                "recent_comments": [
                    {"uname": "<REDACTED>", "message": "pinned prompt"},
                    {"uname": "<REDACTED>", "message": "author reply"},
                ],
            },
            {
                "bvid": "BV1TESTL200002",
                "title": "Pilot L2 Ready",
                "state": 0,
                "ptime": int(now_ts - 84 * 3600),
                "stat": {"view": 4200, "like": 420, "coin": 84, "favorite": 210, "reply": 34},
                "diagnose": {"tm_stars": 4.5, "crash_rate_pct": 21.0, "full_play_ratio_pct": 47.5},
                "recent_comments": [{"uname": "<REDACTED>", "message": "pinned prompt"}],
            },
            {
                "bvid": "BV1TESTLOW0003",
                "title": "Pilot Below L1",
                "state": 0,
                "ptime": int(now_ts - 90 * 3600),
                "stat": {"view": 220, "like": 4, "coin": 0, "favorite": 1, "reply": 3},
                "diagnose": {"tm_stars": 3.1, "crash_rate_pct": 46.0, "full_play_ratio_pct": 22.0},
                "recent_comments": [{"uname": "<REDACTED>", "message": "pinned prompt"}],
            },
        ],
    )

    report = evaluate_trial_projects(projects_root, ledger_path, analytics_path, now_ts=now_ts)
    assert report["race_status"] == "l2_ready"
    assert report["recommended_winner"] == "402_pilot_l2"
    assert report["summary"]["completed_72h_count"] == 3
    assert report["summary"]["verdict_counts"][VERDICT_L2_READY] == 1
    assert report["summary"]["verdict_counts"][VERDICT_L1_GREENLIGHT] == 1
    assert report["summary"]["verdict_counts"][VERDICT_ITERATE_BELOW_L1] == 1

    # Verify ranking order: L2 (#1) > L1 (#2) > Below L1 (#3)
    assert [r["project_id"] for r in report["ranking"]] == [
        "402_pilot_l2",
        "401_pilot_l1",
        "403_pilot_low",
    ]
    assert [r["rank"] for r in report["ranking"]] == [1, 2, 3]

    by_id = {p["project_id"]: p for p in report["pilots"]}

    l1 = by_id["401_pilot_l1"]
    assert l1["stage"] == STAGE_T_72H_FINAL
    assert l1["verdict"] == VERDICT_L1_GREENLIGHT
    assert l1["metrics"]["like_rate_pct"] == 7.0
    assert l1["metrics"]["fav_rate_pct"] == 2.67
    assert l1["metrics"]["coin_rate_pct"] == 1.0
    assert l1["metrics"]["effective_replies"] == 10
    assert l1["l1_passed_count"] == 7
    assert l1["l2_passed_count"] == 0
    assert 65.0 <= l1["readiness_score"] < 85.0

    l2 = by_id["402_pilot_l2"]
    assert l2["stage"] == STAGE_T_72H_FINAL
    assert l2["verdict"] == VERDICT_L2_READY
    assert l2["metrics"]["like_rate_pct"] == 10.0
    assert l2["metrics"]["fav_rate_pct"] == 5.0
    assert l2["metrics"]["coin_rate_pct"] == 2.0
    assert l2["metrics"]["effective_replies"] == 33
    assert l2["l1_passed_count"] == 7
    assert l2["l2_passed_count"] == 7
    assert l2["readiness_score"] == 100.0

    low = by_id["403_pilot_low"]
    assert low["stage"] == STAGE_T_72H_FINAL
    assert low["verdict"] == VERDICT_ITERATE_BELOW_L1
    assert low["metrics"]["effective_replies"] == 2
    assert low["l1_passed_count"] == 0
    assert low["l2_passed_count"] == 0
    assert low["readiness_score"] < 40.0

    md = render_trial_report_markdown(report)
    assert "L2_READY_OPTIONAL_CHARGING" in md
    assert "L1_GREENLIGHT_FREE_SERIES" in md
    assert "ITERATE_BELOW_L1" in md
    assert "## 5. Active / Completed Ranking" in md


def test_l2_and_l1_guards_prevent_premature_graduation(tmp_path: Path) -> None:
    now_ts = 1_800_000_000.0
    projects_root = tmp_path / "projects"
    _write_brief(projects_root, "501_low_views_high_rates", series_id="s1", title="Low Views High Rates")
    _write_brief(projects_root, "502_high_views_bad_drop", series_id="s2", title="High Views Bad Drop")
    _write_brief(projects_root, "503_micro_sample", series_id="s3", title="Micro Sample")

    ledger_path = _write_ledger(
        tmp_path / "library" / "creative_ledger.json",
        [
            {"project_id": "501_low_views_high_rates", "bvid": "BV1TESTGRD0001"},
            {"project_id": "502_high_views_bad_drop", "bvid": "BV1TESTGRD0002"},
            {"project_id": "503_micro_sample", "bvid": "BV1TESTGRD0003"},
        ],
    )
    analytics_path = _write_analytics(
        tmp_path / "analytics.json",
        [
            {
                # 6/7 L2 metrics pass, but views=1500 < 3000 -> must stay L1, not L2
                "bvid": "BV1TESTGRD0001",
                "title": "Low Views High Rates",
                "state": 0,
                "ptime": int(now_ts - 75 * 3600),
                "stat": {"view": 1500, "like": 150, "coin": 35, "favorite": 80, "reply": 30},
                "diagnose": {"tm_stars": 4.4, "crash_rate_pct": 20.0, "full_play_ratio_pct": 48.0},
            },
            {
                # views=4500 and 6/7 L2 pass, but drop_3s=45% fails even L1 -> must stay L1, not L2
                "bvid": "BV1TESTGRD0002",
                "title": "High Views Bad Drop",
                "state": 0,
                "ptime": int(now_ts - 75 * 3600),
                "stat": {"view": 4500, "like": 400, "coin": 95, "favorite": 230, "reply": 35},
                "diagnose": {"tm_stars": 4.5, "crash_rate_pct": 45.0, "full_play_ratio_pct": 46.0},
            },
            {
                # Micro sample views=200 < 500 -> cannot greenlight L1 even with inflated percentages
                "bvid": "BV1TESTGRD0003",
                "title": "Micro Sample",
                "state": 0,
                "ptime": int(now_ts - 75 * 3600),
                "stat": {"view": 200, "like": 40, "coin": 10, "favorite": 20, "reply": 12},
                "diagnose": {"tm_stars": 4.5, "crash_rate_pct": 18.0, "full_play_ratio_pct": 50.0},
            },
        ],
    )

    report = evaluate_trial_projects(projects_root, ledger_path, analytics_path, now_ts=now_ts)
    by_id = {p["project_id"]: p for p in report["pilots"]}
    assert by_id["501_low_views_high_rates"]["verdict"] == VERDICT_L1_GREENLIGHT
    assert by_id["502_high_views_bad_drop"]["verdict"] == VERDICT_L1_GREENLIGHT
    assert by_id["503_micro_sample"]["verdict"] == VERDICT_ITERATE_BELOW_L1
    assert report["race_status"] == "l1_greenlight"


def test_zero_pii_output_guarantee(tmp_path: Path) -> None:
    now_ts = 1_800_000_000.0
    projects_root = tmp_path / "projects"
    _write_brief(
        projects_root,
        "601_pii_scrub_pilot",
        series_id="series_clean",
        title="Clean Pilot Title @HiddenHandle",
    )
    ledger_path = _write_ledger(
        tmp_path / "library" / "creative_ledger.json",
        [{"project_id": "601_pii_scrub_pilot", "bvid": "BV1TESTPII0001"}],
    )
    analytics_path = _write_analytics(
        tmp_path / "analytics.json",
        [
            {
                "bvid": "BV1TESTPII0001",
                "title": "Pilot Featuring SecretCreatorName and @MentionedViewer",
                "state": 0,
                "state_desc": "开放浏览 SecretCreatorName @BadTag",
                "ptime": int(now_ts - 80 * 3600),
                "stat": {"view": 600, "like": 30, "coin": 6, "favorite": 15, "reply": 10},
                "diagnose": {"tm_stars": 4.0, "crash_rate_pct": 28.0, "full_play_ratio_pct": 40.0},
                "recent_comments": [
                    {"uname": "SecretCreatorName", "message": "creator pin"},
                    {"uname": "ViewerAlice999", "message": "love this episode!"},
                ],
            }
        ],
        account={
            "uid": "9876543210",
            "mid": "9876543210",
            "uname": "SecretCreatorName",
            "cookies": "SESSDATA=super_secret_cookie_token",
            "follower": 88,
        },
    )

    report = evaluate_trial_projects(projects_root, ledger_path, analytics_path, now_ts=now_ts)
    md = render_trial_report_markdown(report)

    assert report["creator_tier"] == "<1k"
    assert report["follower_count"] == 88
    assert report["pilots"][0]["metrics"]["effective_replies"] == 9
    _assert_zero_pii(
        report,
        md,
        forbidden_values=[
            "9876543210",
            "SecretCreatorName",
            "super_secret_cookie_token",
            "ViewerAlice999",
            "@MentionedViewer",
            "@HiddenHandle",
            "@BadTag",
            str(tmp_path),
        ],
    )


def test_cli_evaluate_trials_json_and_save_markdown(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    projects_root = tmp_path / "projects"
    _write_brief(projects_root, "701_cli_pilot", series_id="series_cli", title="CLI Smoke Pilot")
    ledger_path = _write_ledger(
        tmp_path / "library" / "creative_ledger.json",
        [{"project_id": "701_cli_pilot", "bvid": "BV1TESTCLI0001"}],
    )
    analytics_path = _write_analytics(
        tmp_path / "analytics.json",
        [
            {
                "bvid": "BV1TESTCLI0001",
                "title": "CLI Smoke Pilot",
                "state": -40,
                "state_desc": "通过审核，等待发布",
                "dtime": 1_900_000_000,
                "stat": {"view": 0, "like": 0, "coin": 0, "favorite": 0, "reply": 0},
                "diagnose": {},
            }
        ],
    )
    md_out = tmp_path / "reports" / "trial_eval.md"

    parser = cli.build_parser()
    args = parser.parse_args(
        [
            "evaluate-trials",
            "--tier",
            DEFAULT_TRIAL_TIER,
            "--projects-dir",
            str(projects_root),
            "--ledger",
            str(ledger_path),
            "--analytics",
            str(analytics_path),
            "--json",
            "--save",
            str(md_out),
        ]
    )
    rc = args.func(args)
    assert rc == 0

    captured = capsys.readouterr()
    parsed = json.loads(captured.out)
    assert parsed["tier"] == DEFAULT_TRIAL_TIER
    assert parsed["race_status"] == "scheduled_pending"
    assert len(parsed["pilots"]) == 1
    assert parsed["pilots"][0]["verdict"] == VERDICT_SCHEDULED_PENDING

    assert md_out.is_file()
    saved_md = md_out.read_text(encoding="utf-8")
    assert "701_cli_pilot" in saved_md
    assert "SCHEDULED_PENDING" in saved_md

    # Explicit nonexistent --analytics returns exit code 1 cleanly
    bad_args = parser.parse_args(
        [
            "evaluate-trials",
            "--projects-dir",
            str(projects_root),
            "--analytics",
            str(tmp_path / "missing_snapshot.json"),
        ]
    )
    assert bad_args.func(bad_args) == 1

    # Subprocess CLI invocation produces clean JSON stdout
    proc = subprocess.run(
        [
            sys.executable,
            str(Path(cli.__file__).resolve()),
            "evaluate-trials",
            "--projects-dir",
            str(projects_root),
            "--ledger",
            str(ledger_path),
            "--analytics",
            str(analytics_path),
            "--json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    sub_payload = json.loads(proc.stdout)
    assert sub_payload["pilots"][0]["project_id"] == "701_cli_pilot"


def test_evaluate_with_in_memory_analytics_data_skips_disk(tmp_path: Path) -> None:
    now_ts = 1_800_000_000.0
    projects_root = tmp_path / "projects"
    _write_brief(projects_root, "801_live_mem_pilot", series_id="s_mem", title="In-Memory Pilot", bvid="BV1TESTMEM0001")
    ledger_path = _write_ledger(
        tmp_path / "library" / "creative_ledger.json",
        [{"project_id": "801_live_mem_pilot", "bvid": "BV1TESTMEM0001"}],
    )

    live_snapshot: Dict[str, Any] = {
        "timestamp": "2026-12-20T09:30:00+00:00",
        "account": {
            "uid": "9876543210",
            "uname": "SecretCreatorName",
            "follower": 120,
        },
        "archives": [
            {
                "bvid": "BV1TESTMEM0001",
                "title": "In-Memory Pilot @ViewerTag",
                "state": 0,
                "state_desc": "开放浏览",
                "ptime": int(now_ts - 80 * 3600),
                "stat": {"view": 4500, "like": 420, "coin": 90, "favorite": 230, "reply": 32},
                "diagnose": {"tm_stars": 4.5, "crash_rate_pct": 21.0, "full_play_ratio_pct": 48.0},
                "recent_comments": [
                    {"uname": "SecretCreatorName", "message": "creator pin"},
                    {"uname": "ViewerBob777", "message": "awesome"},
                ],
            }
        ],
    }

    # 1. Works when analytics_path does not exist at all
    missing_path = tmp_path / "nonexistent_analytics.json"
    report = evaluate_trial_projects(
        projects_root=projects_root,
        ledger_path=ledger_path,
        analytics_path=missing_path,
        now_ts=now_ts,
        analytics_data=live_snapshot,
    )
    assert not missing_path.exists()
    assert report["analytics_available"] is True
    assert report["snapshot_timestamp"] == "2026-12-20T09:30:00+00:00"
    assert report["race_status"] == "l2_ready"
    assert report["recommended_winner"] == "801_live_mem_pilot"
    assert report["pilots"][0]["metrics"]["views"] == 4500
    assert report["pilots"][0]["metrics"]["effective_replies"] == 31
    assert report["pilots"][0]["verdict"] == VERDICT_L2_READY

    md = render_trial_report_markdown(report)
    _assert_zero_pii(
        report,
        md,
        forbidden_values=["9876543210", "SecretCreatorName", "ViewerBob777", "@ViewerTag", str(tmp_path)],
    )

    # 2. Even if analytics_path points to corrupted JSON on disk, analytics_data takes precedence and disk is untouched
    corrupt_path = tmp_path / "corrupt_analytics.json"
    corrupt_path.write_text("{corrupt json that would fail if read", encoding="utf-8")
    report_corrupt = evaluate_trial_projects(
        projects_root=projects_root,
        ledger_path=ledger_path,
        analytics_path=corrupt_path,
        now_ts=now_ts,
        analytics_data=live_snapshot,
    )
    assert report_corrupt["analytics_available"] is True
    assert report_corrupt["pilots"][0]["verdict"] == VERDICT_L2_READY

    # 3. Non-dict analytics_data raises ValueError cleanly
    with pytest.raises(ValueError, match="Invalid analytics_data"):
        evaluate_trial_projects(
            projects_root=projects_root,
            ledger_path=ledger_path,
            analytics_data=["not", "a", "dict"],  # type: ignore[arg-type]
        )


def test_k21_open_source_cleanliness() -> None:
    import re

    module_src = Path("core/trial_evaluator.py").read_text(encoding="utf-8")
    assert re.search(r"BV1[0-9A-Za-z]{10}", module_src) is None
    assert re.search(r"\b\d{3}_[a-z0-9_]+", module_src) is None
