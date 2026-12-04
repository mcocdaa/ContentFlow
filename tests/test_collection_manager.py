"""Strictly offline unit tests for core/collection_manager.py and cli.py sync-collections."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import pytest

import cli
from core.collection_manager import (
    BILIBILI_CAN_CREATE_SERIES_URL,
    BILIBILI_MEMBER_ARCHIVES_URL,
    BILIBILI_MEMBER_SEASON_ADD_URL,
    BILIBILI_MEMBER_SEASON_DETAIL_URL,
    BILIBILI_MEMBER_SEASON_EPISODES_ADD_URL,
    BILIBILI_MEMBER_SEASONS_URL,
    BILIBILI_POLYMER_HOME_SEASONS_SERIES_URL,
    BILIBILI_POLYMER_SEASONS_SERIES_URL,
    BILIBILI_SERIES_ADD_ARCHIVES_URL,
    BILIBILI_SERIES_ARCHIVES_URL,
    BILIBILI_SERIES_CREATE_AND_ADD_URL,
    BILIBILI_SERIES_DELETE_URL,
    BILIBILI_SERIES_META_URL,
    BILIBILI_SPACE_SERIES_LIST_URL,
    BILIBILI_VIEW_URL,
    BILIBILI_VUPRE_ARCHIVE_PRE_URL,
    REDACTED_TOKEN,
    ArchiveRecord,
    BilibiliCollectionManager,
    CollectionManifest,
    classify_api_error,
    discover_project_catalog,
    render_collection_report_markdown,
    resolve_collection_targets,
    scrub_pii,
)

_SYNTHETIC_UID = "987654321"
_SYNTHETIC_SESSDATA = "synthetic_sessdata_token_xyz"
_SYNTHETIC_CSRF = "synthetic_bili_jct_token_abc"
_SYNTHETIC_UNAME = "SyntheticSecretCreator"

_SYNTHETIC_COOKIES: Dict[str, str] = {
    "DedeUserID": _SYNTHETIC_UID,
    "SESSDATA": _SYNTHETIC_SESSDATA,
    "bili_jct": _SYNTHETIC_CSRF,
}


class _FakeResponse:
    def __init__(self, status_code: int, payload: Dict[str, Any]) -> None:
        self.status_code = status_code
        self._payload = payload
        self.text = json.dumps(payload, ensure_ascii=False)

    def json(self) -> Dict[str, Any]:
        return self._payload


class _FakeSession:
    """In-memory programmable HTTP session emulating Bilibili API endpoints."""

    def __init__(self) -> None:
        self.get_handlers: Dict[str, Callable[[Dict[str, Any]], Tuple[int, Dict[str, Any]]]] = {}
        self.post_handlers: Dict[str, Callable[[Dict[str, Any], Any, Any], Tuple[int, Dict[str, Any]]]] = {}
        self.calls: List[Tuple[str, str, Dict[str, Any]]] = []

    def get(
        self,
        url: str,
        *,
        params: Optional[Dict[str, Any]] = None,
        cookies: Optional[Dict[str, str]] = None,
        headers: Optional[Dict[str, str]] = None,
        timeout: float = 15.0,
    ) -> _FakeResponse:
        del cookies, headers, timeout
        p = dict(params or {})
        self.calls.append(("GET", url, p))
        handler = self.get_handlers.get(url)
        if handler is None:
            return _FakeResponse(404, {"code": -404, "message": f"unhandled GET {url}"})
        code, body = handler(p)
        return _FakeResponse(code, body)

    def post(
        self,
        url: str,
        *,
        params: Optional[Dict[str, Any]] = None,
        data: Any = None,
        json: Any = None,
        cookies: Optional[Dict[str, str]] = None,
        headers: Optional[Dict[str, str]] = None,
        timeout: float = 15.0,
    ) -> _FakeResponse:
        del cookies, headers, timeout
        p = dict(params or {})
        self.calls.append(("POST", url, {"params": p, "data": data, "json": json}))
        handler = self.post_handlers.get(url)
        if handler is None:
            return _FakeResponse(404, {"code": -404, "message": f"unhandled POST {url}"})
        code, body = handler(p, data, json)
        return _FakeResponse(code, body)


def _assert_zero_pii(payload: Any, markdown: str = "") -> None:
    serialized = json.dumps(payload, ensure_ascii=False)
    for forbidden in (_SYNTHETIC_UID, _SYNTHETIC_SESSDATA, _SYNTHETIC_CSRF, _SYNTHETIC_UNAME):
        assert forbidden not in serialized, f"Leaked secret {forbidden} in JSON"
        assert forbidden not in markdown, f"Leaked secret {forbidden} in Markdown"


def _make_manifest(tmp_path: Path, data: Dict[str, Any]) -> Path:
    path = tmp_path / "collections_manifest.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _build_series_emulator(
    *,
    official_season_enabled: bool = False,
    space_series_enabled: bool = True,
    initial_series: Optional[Dict[int, Dict[str, Any]]] = None,
    initial_seasons: Optional[Dict[int, Dict[str, Any]]] = None,
    public_archives: Optional[List[Dict[str, Any]]] = None,
    scheduled_archives: Optional[List[Dict[str, Any]]] = None,
    create_error: Optional[Tuple[int, Dict[str, Any]]] = None,
    add_error: Optional[Tuple[int, Dict[str, Any]]] = None,
) -> Tuple[_FakeSession, Dict[int, Dict[str, Any]], Dict[int, Dict[str, Any]]]:
    sess = _FakeSession()
    series_db: Dict[int, Dict[str, Any]] = dict(initial_series or {})
    seasons_db: Dict[int, Dict[str, Any]] = dict(initial_seasons or {})
    next_series_id = max(series_db.keys(), default=7000000) + 1
    next_season_id = max(seasons_db.keys(), default=8000000) + 1

    pub_list = list(public_archives or [])
    sched_list = list(scheduled_archives or [])
    aid_to_bvid = {int(a["aid"]): str(a["bvid"]) for a in [*pub_list, *sched_list]}

    def _vupre(_params: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        return (
            200,
            {
                "code": 0,
                "data": {
                    "season": official_season_enabled,
                    "myinfo": {
                        "mid": int(_SYNTHETIC_UID),
                        "uname": _SYNTHETIC_UNAME,
                        "level": 5,
                        "follower": 42,
                    },
                },
            },
        )

    def _can_create(_params: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        return (
            200,
            {
                "code": 0,
                "data": {"is_can_create_series": space_series_enabled, "fans_count": 0},
            },
        )

    def _member_archives(params: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        status = str(params.get("status") or "")
        rows = pub_list if status == "pubed" else sched_list
        audits = [
            {
                "Archive": {
                    "bvid": item["bvid"],
                    "aid": item["aid"],
                    "title": item.get("title", f"Title {item['bvid']}"),
                    "state": item.get("state", 0 if status == "pubed" else -40),
                    "state_desc": "开放浏览" if status == "pubed" else "通过审核，等待发布",
                    "ptime": item.get("ptime", 1796000000),
                    "dtime": item.get("dtime"),
                    "cover": item.get("cover", "https://i0.hdslb.com/bfs/archive/mock.jpg"),
                },
                "Videos": [{"cid": item.get("cid", 9001)}],
            }
            for item in rows
        ]
        return 200, {"code": 0, "data": {"arc_audits": audits, "page": {"count": len(audits)}}}

    def _space_series_list(_params: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        # Emulate Bilibili behavior: state=2 series appear in list; state=1 pending-review are hidden
        visible = [
            {
                "meta": {
                    "series_id": sid,
                    "mid": int(_SYNTHETIC_UID),
                    "name": s["name"],
                    "state": s.get("state", 1),
                    "total": len(s["aids"]),
                }
            }
            for sid, s in series_db.items()
            if s.get("state", 1) == 2
        ]
        return 200, {"code": 0, "data": {"page": {"total": len(visible)}, "list": visible}}

    def _polymer_list(_params: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        visible = [
            {"meta": {"series_id": sid, "name": s["name"], "state": s.get("state", 1), "total": len(s["aids"])}}
            for sid, s in series_db.items()
            if s.get("state", 1) == 2
        ]
        return (
            200,
            {
                "code": 0,
                "data": {
                    "items_lists": {
                        "page": {"total": len(visible)},
                        "seasons_list": [],
                        "series_list": visible,
                    }
                },
            },
        )

    def _polymer_home(_params: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        return (
            200,
            {
                "code": 0,
                "data": {
                    "items_lists": {
                        "page": {"total": len(series_db)},
                        "seasons_list": [],
                        "series_list": [],
                    }
                },
            },
        )

    def _series_meta(params: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        sid = int(params["series_id"])
        if sid not in series_db:
            return 200, {"code": -404, "message": "not found"}
        s = series_db[sid]
        return (
            200,
            {
                "code": 0,
                "data": {
                    "meta": {
                        "series_id": sid,
                        "mid": int(_SYNTHETIC_UID),
                        "name": s["name"],
                        "description": s.get("description", ""),
                        "keywords": s.get("keywords", []),
                        "state": s.get("state", 1),
                        "category": 1,
                        "total": len(s["aids"]),
                    }
                },
            },
        )

    def _series_archives(params: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        sid = int(params["series_id"])
        if sid not in series_db:
            return 200, {"code": -404, "message": "not found"}
        s = series_db[sid]
        arcs = [
            {
                "aid": aid,
                "bvid": aid_to_bvid.get(aid, f"BV_MOCK_{aid}"),
                "upMid": int(_SYNTHETIC_UID),
                "title": f"Arc {aid}",
            }
            for aid in s["aids"]
        ]
        return 200, {"code": 0, "data": {"page": {"total": len(arcs)}, "archives": arcs}}

    def _series_create(_params: Dict[str, Any], data: Any, _json: Any) -> Tuple[int, Dict[str, Any]]:
        nonlocal next_series_id
        if create_error is not None:
            return create_error
        assert data["csrf"] == _SYNTHETIC_CSRF
        assert data["mid"] == _SYNTHETIC_UID
        sid = next_series_id
        next_series_id += 1
        aids = [int(x) for x in str(data.get("aids") or "").split(",") if x.strip()]
        series_db[sid] = {
            "name": str(data["name"]),
            "description": str(data.get("description") or ""),
            "keywords": [k for k in str(data.get("keywords") or "").split(",") if k],
            "state": 2,
            "aids": aids,
        }
        return 200, {"code": 0, "message": "0", "data": {"series_id": sid}}

    def _series_delete(_params: Dict[str, Any], data: Any, _json: Any) -> Tuple[int, Dict[str, Any]]:
        assert data["csrf"] == _SYNTHETIC_CSRF
        sid = int(data["series_id"])
        series_db.pop(sid, None)
        return 200, {"code": 0, "message": "0", "data": None}

    def _series_add(_params: Dict[str, Any], data: Any, _json: Any) -> Tuple[int, Dict[str, Any]]:
        if add_error is not None:
            return add_error
        assert data["csrf"] == _SYNTHETIC_CSRF
        sid = int(data["series_id"])
        new_aids = [int(x) for x in str(data.get("aids") or "").split(",") if x.strip()]
        for aid in new_aids:
            if aid not in series_db[sid]["aids"]:
                series_db[sid]["aids"].append(aid)
        return 200, {"code": 0, "message": "0", "data": None}

    def _member_seasons(_params: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        out = [
            {
                "season": {
                    "id": sid,
                    "title": s["title"],
                    "desc": s.get("desc", ""),
                    "epCount": len(s["episodes"]),
                }
            }
            for sid, s in seasons_db.items()
        ]
        return 200, {"code": 0, "data": {"seasons": out or None, "total": len(out)}}

    def _member_season_detail(params: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        sid = int(params["id"])
        s = seasons_db.get(sid)
        if not s:
            return 200, {"code": -404, "message": "not found"}
        return (
            200,
            {
                "code": 0,
                "data": {
                    "season": {"id": sid, "title": s["title"]},
                    "sections": [
                        {
                            "id": s["section_id"],
                            "episodes": list(s["episodes"]),
                        }
                    ],
                },
            },
        )

    def _member_season_add(_params: Dict[str, Any], data: Any, _json: Any) -> Tuple[int, Dict[str, Any]]:
        nonlocal next_season_id
        if create_error is not None:
            return create_error
        assert data["csrf"] == _SYNTHETIC_CSRF
        sid = next_season_id
        next_season_id += 1
        seasons_db[sid] = {
            "title": str(data["title"]),
            "desc": str(data.get("desc") or ""),
            "section_id": sid + 500,
            "episodes": [],
        }
        return 200, {"code": 0, "data": sid}

    def _member_season_ep_add(_params: Dict[str, Any], _data: Any, json_body: Any) -> Tuple[int, Dict[str, Any]]:
        if add_error is not None:
            return add_error
        sec_id = int(json_body["sectionId"])
        target = next(s for s in seasons_db.values() if s["section_id"] == sec_id)
        for ep in json_body["episodes"]:
            aid = int(ep["aid"])
            bvid = aid_to_bvid.get(aid, f"BV_MOCK_{aid}")
            if not any(int(x["aid"]) == aid for x in target["episodes"]):
                target["episodes"].append({"aid": aid, "bvid": bvid, "title": ep["title"]})
        return 200, {"code": 0, "data": None}

    def _view(params: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        bvid = str(params.get("bvid") or "")
        return 200, {"code": 0, "data": {"bvid": bvid, "cid": 7777}}

    sess.get_handlers = {
        BILIBILI_VUPRE_ARCHIVE_PRE_URL: _vupre,
        BILIBILI_CAN_CREATE_SERIES_URL: _can_create,
        BILIBILI_MEMBER_ARCHIVES_URL: _member_archives,
        BILIBILI_SPACE_SERIES_LIST_URL: _space_series_list,
        BILIBILI_POLYMER_SEASONS_SERIES_URL: _polymer_list,
        BILIBILI_POLYMER_HOME_SEASONS_SERIES_URL: _polymer_home,
        BILIBILI_SERIES_META_URL: _series_meta,
        BILIBILI_SERIES_ARCHIVES_URL: _series_archives,
        BILIBILI_MEMBER_SEASONS_URL: _member_seasons,
        BILIBILI_MEMBER_SEASON_DETAIL_URL: _member_season_detail,
        BILIBILI_VIEW_URL: _view,
    }
    sess.post_handlers = {
        BILIBILI_SERIES_CREATE_AND_ADD_URL: _series_create,
        BILIBILI_SERIES_ADD_ARCHIVES_URL: _series_add,
        BILIBILI_SERIES_DELETE_URL: _series_delete,
        BILIBILI_MEMBER_SEASON_ADD_URL: _member_season_add,
        BILIBILI_MEMBER_SEASON_EPISODES_ADD_URL: _member_season_ep_add,
    }
    return sess, series_db, seasons_db


def test_scrub_pii_and_error_classification() -> None:
    dirty = {
        "uid": _SYNTHETIC_UID,
        "mid": int(_SYNTHETIC_UID),
        "upMid": int(_SYNTHETIC_UID),
        "uname": _SYNTHETIC_UNAME,
        "nested": [{"note": f"url=https://space.bilibili.com/{_SYNTHETIC_UID}/lists", "token": _SYNTHETIC_CSRF}],
        "count": 24,
    }
    clean = scrub_pii(
        dirty,
        extra_secrets=[_SYNTHETIC_UID, _SYNTHETIC_CSRF, _SYNTHETIC_UNAME],
        redact_uid_ints=[int(_SYNTHETIC_UID)],
    )
    assert clean["uid"] == REDACTED_TOKEN
    assert clean["mid"] == REDACTED_TOKEN
    assert clean["upMid"] == REDACTED_TOKEN
    assert clean["uname"] == REDACTED_TOKEN
    assert clean["count"] == 24
    _assert_zero_pii(clean)

    assert classify_api_error(http_status=412, api_code=-352, message="风控校验失败", endpoint="/x")["gate_type"] == (
        "captcha_or_risk"
    )
    assert classify_api_error(http_status=200, api_code=-111, message="csrf error", endpoint="/x")["gate_type"] == (
        "auth_required"
    )
    assert classify_api_error(http_status=200, api_code=20001, message="未开通合集权限", endpoint="/x")[
        "gate_type"
    ] == ("eligibility_gate")


def test_manifest_validation_and_dynamic_resolution(tmp_path: Path) -> None:
    projects_dir = tmp_path / "projects"
    p1 = projects_dir / "901_alpha_ep1"
    p1.mkdir(parents=True)
    (p1 / "brief.json").write_text(
        json.dumps({"project_id": "901_alpha_ep1", "series_id": "alpha_saga"}),
        encoding="utf-8",
    )
    p2 = projects_dir / "902_beta_trial"
    p2.mkdir(parents=True)
    (p2 / "brief.json").write_text(
        json.dumps({"project_id": "902_beta_trial", "creative_spec": {"series_tier": "trial_free"}}),
        encoding="utf-8",
    )
    ledger_path = tmp_path / "creative_ledger.json"
    ledger_path.write_text(
        json.dumps(
            {
                "episodes": [
                    {"project_id": "901_alpha_ep1", "series_id": "alpha_saga", "bvid": "BV_ALPHA_01"},
                ]
            }
        ),
        encoding="utf-8",
    )

    mpath = _make_manifest(
        tmp_path,
        {
            "version": 1,
            "default_mode": "auto",
            "collections": [
                {
                    "key": "bucket_alpha",
                    "name": "Alpha Series",
                    "bvids": ["BV_EXPLICIT_01"],
                    "series_ids": ["alpha_saga"],
                },
                {
                    "key": "bucket_trials",
                    "name": "Trial Pilots",
                    "skip_if_empty": True,
                    "series_tiers": ["trial_free"],
                },
            ],
        },
    )
    manifest = CollectionManifest.load(mpath)
    catalog = discover_project_catalog(projects_dir=projects_dir, ledger_path=ledger_path)
    archives = {
        "BV_EXPLICIT_01": ArchiveRecord(bvid="BV_EXPLICIT_01", aid=101, state=0),
        "BV_ALPHA_01": ArchiveRecord(bvid="BV_ALPHA_01", aid=102, state=-40),
        "BV_ORPHAN_99": ArchiveRecord(bvid="BV_ORPHAN_99", aid=199, state=0),
    }

    resolved = resolve_collection_targets(manifest, archives, catalog)
    alpha = resolved["per_collection"]["bucket_alpha"]
    assert [r.bvid for r in alpha["public_targets"]] == ["BV_EXPLICIT_01"]
    assert alpha["deferred_scheduled_bvids"] == ["BV_ALPHA_01"]
    assert resolved["per_collection"]["bucket_trials"]["pending_projects"] == ["902_beta_trial"]
    assert resolved["coverage"]["total_public"] == 2
    assert resolved["coverage"]["covered_public"] == 1
    assert resolved["coverage"]["uncovered_public_bvids"] == ["BV_ORPHAN_99"]

    # Reject duplicate keys
    dup_path = _make_manifest(
        tmp_path,
        {
            "version": 1,
            "collections": [
                {"key": "dup", "name": "One"},
                {"key": "dup", "name": "Two"},
            ],
        },
    )
    with pytest.raises(ValueError, match="Duplicate collection key"):
        CollectionManifest.load(dup_path)


def test_inspect_and_idempotent_series_apply_with_state1_pending_review(tmp_path: Path) -> None:
    pub_archives = [
        {"bvid": "BV_A1", "aid": 1001, "title": "A1"},
        {"bvid": "BV_A2", "aid": 1002, "title": "A2"},
        {"bvid": "BV_B1", "aid": 2001, "title": "B1"},
        {"bvid": "BV_B2", "aid": 2002, "title": "B2"},
    ]
    sched_archives = [
        {"bvid": "BV_C1", "aid": 3001, "title": "C1 Scheduled", "state": -40, "dtime": 1800000000},
    ]
    sess, series_db, _ = _build_series_emulator(
        official_season_enabled=False,
        space_series_enabled=True,
        initial_series={
            7000100: {
                "name": "Existing Bucket",
                "description": "Existing",
                "keywords": ["tagA"],
                "state": 1,  # pending review -> hidden from /x/space/series/list!
                "aids": [1001],
            }
        },
        public_archives=pub_archives,
        scheduled_archives=sched_archives,
    )
    mpath = _make_manifest(
        tmp_path,
        {
            "version": 1,
            "default_mode": "auto",
            "collections": [
                {
                    "key": "existing_bucket",
                    "name": "Existing Bucket",
                    "series_id": 7000100,
                    "bvids": ["BV_A1", "BV_A2"],
                },
                {
                    "key": "new_bucket",
                    "name": "Brand New Bucket",
                    "description": "Fresh collection",
                    "bvids": ["BV_B1", "BV_B2"],
                },
                {
                    "key": "upcoming_bucket",
                    "name": "Upcoming Serial",
                    "skip_if_empty": True,
                    "bvids": ["BV_C1"],
                },
            ],
        },
    )
    manifest = CollectionManifest.load(mpath)
    mgr = BilibiliCollectionManager(cookies=_SYNTHETIC_COOKIES, session=sess)  # type: ignore[arg-type]

    # 1. Inspect detects state=1 existing series even though /x/space/series/list returned 0
    insp = mgr.inspect_live(manifest=manifest)
    _assert_zero_pii(insp, render_collection_report_markdown(insp))
    assert insp["eligibility"]["official_season_enabled"] is False
    assert insp["eligibility"]["space_series_enabled"] is True
    assert insp["eligibility"]["recommended_mode"] == "series"
    assert insp["space_series_diagnostics"]["space_series_list_total"] == 0
    assert insp["space_series_diagnostics"]["polymer_home_total"] == 1
    assert len(insp["space_series"]) == 1
    assert insp["space_series"][0]["id"] == 7000100
    assert insp["space_series"][0]["state_label"] == "pending_review"
    assert insp["online_coverage"]["in_any_collection"] == 1
    assert insp["online_coverage"]["total_public"] == 4

    # 2. Dry-run computes exact diff
    plan = mgr.plan_sync(manifest, mode="auto")
    _assert_zero_pii(plan, render_collection_report_markdown(plan))
    assert plan["active_mode"] == "series"
    assert plan["summary"] == {
        "create": 1,
        "add_archives": 1,
        "recreate_public": 0,
        "noop": 0,
        "deferred_empty": 1,
        "blocked": 0,
    }
    ops_by_key = {op["key"]: op for op in plan["operations"]}
    assert ops_by_key["existing_bucket"]["missing_public_bvids"] == ["BV_A2"]
    assert ops_by_key["new_bucket"]["missing_public_bvids"] == ["BV_B1", "BV_B2"]
    assert ops_by_key["upcoming_bucket"]["action"] == "deferred_empty"

    # 3. Apply creates new bucket, updates existing bucket, persists new series_id, verifies readback
    applied = mgr.apply_sync(manifest, mode="auto", manifest_path=mpath, save_manifest=True)
    _assert_zero_pii(applied, render_collection_report_markdown(applied))
    assert applied["applied"] is True
    assert applied["all_verified"] is True
    assert applied["manifest_saved"] is True
    assert len(series_db) == 2
    assert series_db[7000100]["aids"] == [1001, 1002]

    reloaded = CollectionManifest.load(mpath)
    new_spec = next(s for s in reloaded.collections if s.key == "new_bucket")
    assert new_spec.series_id is not None and new_spec.series_id in series_db
    assert series_db[new_spec.series_id]["aids"] == [2001, 2002]

    # 4. Re-running dry-run after apply is 100% idempotent (all noop / deferred)
    plan2 = mgr.plan_sync(reloaded, mode="auto")
    assert plan2["summary"] == {
        "create": 0,
        "add_archives": 0,
        "recreate_public": 0,
        "noop": 2,
        "deferred_empty": 1,
        "blocked": 0,
    }

    # 5. --repair-drafts upgrades invisible state=1 draft 7000100 to public state=2 cleanly
    repaired = mgr.apply_sync(reloaded, mode="series", manifest_path=mpath, save_manifest=True, repair_drafts=True)
    _assert_zero_pii(repaired, render_collection_report_markdown(repaired))
    assert repaired["applied"] is True
    assert repaired["all_verified"] is True
    assert 7000100 not in series_db
    reloaded2 = CollectionManifest.load(mpath)
    fixed_spec = next(s for s in reloaded2.collections if s.key == "existing_bucket")
    assert fixed_spec.series_id is not None and fixed_spec.series_id != 7000100
    assert series_db[fixed_spec.series_id]["state"] == 2
    assert series_db[fixed_spec.series_id]["aids"] == [1001, 1002]


def test_official_season_auto_mode_and_ineligible_season_block(tmp_path: Path) -> None:
    pub_archives = [
        {"bvid": "BV_S1", "aid": 5001, "title": "Season Ep1", "cid": 8801},
        {"bvid": "BV_S2", "aid": 5002, "title": "Season Ep2", "cid": 8802},
    ]
    mpath = _make_manifest(
        tmp_path,
        {
            "version": 1,
            "default_mode": "auto",
            "collections": [
                {
                    "key": "season_bucket",
                    "name": "Official Season Test",
                    "description": "Season desc",
                    "bvids": ["BV_S1", "BV_S2"],
                }
            ],
        },
    )

    # Case A: Official season disabled + explicit --mode season -> blocked cleanly with zero POSTs
    sess_blocked, _, _ = _build_series_emulator(
        official_season_enabled=False,
        space_series_enabled=True,
        public_archives=pub_archives,
    )
    mgr_blocked = BilibiliCollectionManager(cookies=_SYNTHETIC_COOKIES, session=sess_blocked)  # type: ignore[arg-type]
    blocked_res = mgr_blocked.apply_sync(CollectionManifest.load(mpath), mode="season")
    assert blocked_res["applied"] is False
    assert blocked_res["all_verified"] is False
    assert blocked_res["blocked_reason"] == "official_season_not_enabled"
    assert not any(method == "POST" for method, _, _ in sess_blocked.calls)

    # Case B: Official season enabled + --mode auto -> prefers season, creates & attaches episodes
    sess_ok, _, seasons_db = _build_series_emulator(
        official_season_enabled=True,
        space_series_enabled=True,
        public_archives=pub_archives,
    )
    mgr_ok = BilibiliCollectionManager(cookies=_SYNTHETIC_COOKIES, session=sess_ok)  # type: ignore[arg-type]
    res_ok = mgr_ok.apply_sync(CollectionManifest.load(mpath), mode="auto", manifest_path=mpath, save_manifest=True)
    _assert_zero_pii(res_ok, render_collection_report_markdown(res_ok))
    assert res_ok["active_mode"] == "season"
    assert res_ok["applied"] is True
    assert res_ok["all_verified"] is True
    assert len(seasons_db) == 1
    season_obj = next(iter(seasons_db.values()))
    assert [ep["aid"] for ep in season_obj["episodes"]] == [5001, 5002]


def test_risk_control_gate_halts_immediately_without_blind_retries(tmp_path: Path) -> None:
    pub_archives = [
        {"bvid": "BV_R1", "aid": 6001, "title": "R1"},
        {"bvid": "BV_R2", "aid": 6002, "title": "R2"},
    ]
    sess, _, _ = _build_series_emulator(
        official_season_enabled=False,
        space_series_enabled=True,
        public_archives=pub_archives,
        create_error=(200, {"code": -352, "message": "风控校验失败，请完成人机验证"}),
    )
    mpath = _make_manifest(
        tmp_path,
        {
            "version": 1,
            "collections": [
                {"key": "first", "name": "First", "bvids": ["BV_R1"]},
                {"key": "second", "name": "Second", "bvids": ["BV_R2"]},
            ],
        },
    )
    mgr = BilibiliCollectionManager(cookies=_SYNTHETIC_COOKIES, session=sess)  # type: ignore[arg-type]
    res = mgr.apply_sync(CollectionManifest.load(mpath), mode="series", save_manifest=False)
    _assert_zero_pii(res, render_collection_report_markdown(res))
    assert res["applied"] is False
    assert res["all_verified"] is False
    assert res["halted_gate"]["gate_type"] == "captcha_or_risk"
    assert res["results"][0]["status"] == "failed"
    assert res["results"][1]["status"] == "skipped_after_gate"
    # Verify only ONE write POST was attempted (no blind retry or hammering the second collection)
    post_calls = [c for c in sess.calls if c[0] == "POST"]
    assert len(post_calls) == 1


def test_cli_sync_collections_offline_dry_run_and_flags(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    mpath = _make_manifest(
        tmp_path,
        {
            "version": 1,
            "collections": [
                {"key": "cli_bucket", "name": "CLI Bucket", "bvids": ["BV_CLI_1", "BV_CLI_2"]},
                {"key": "cli_future", "name": "CLI Future", "skip_if_empty": True, "bvids": ["BV_CLI_3"]},
            ],
        },
    )
    analytics_path = tmp_path / "analytics.json"
    analytics_path.write_text(
        json.dumps(
            {
                "account": {"uid": _SYNTHETIC_UID, "uname": _SYNTHETIC_UNAME, "logged_in": True, "follower": 10},
                "archives": [
                    {"bvid": "BV_CLI_1", "aid": 11, "title": "Pub 1", "state": 0},
                    {"bvid": "BV_CLI_2", "aid": 12, "title": "Pub 2", "state": 0},
                    {"bvid": "BV_CLI_3", "aid": 13, "title": "Sched 3", "state": -40},
                ],
            }
        ),
        encoding="utf-8",
    )
    md_out = tmp_path / "out" / "report.md"

    parser = cli.build_parser()
    args = parser.parse_args(
        [
            "sync-collections",
            "--dry-run",
            "--offline",
            "--manifest",
            str(mpath),
            "--analytics",
            str(analytics_path),
            "--projects-dir",
            str(tmp_path / "no_projects"),
            "--ledger",
            str(tmp_path / "no_ledger.json"),
            "--json",
            "--save",
            str(md_out),
        ]
    )
    assert args.func(args) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["action"] == "dry_run"
    assert payload["manifest_coverage"]["total_public"] == 2
    assert payload["manifest_coverage"]["covered_public"] == 2
    assert payload["summary"]["create"] == 1
    assert payload["summary"]["deferred_empty"] == 1
    assert md_out.is_file()
    _assert_zero_pii(payload, md_out.read_text(encoding="utf-8"))

    # Conflicting flags fail cleanly
    bad1 = parser.parse_args(["sync-collections", "--inspect", "--apply"])
    assert bad1.func(bad1) == 1
    bad2 = parser.parse_args(["sync-collections", "--apply", "--offline"])
    assert bad2.func(bad2) == 1
    bad3 = parser.parse_args(["sync-collections", "--dry-run", "--manifest", str(tmp_path / "missing.json")])
    assert bad3.func(bad3) == 1


def test_live_manifest_schema_and_k21_open_source_cleanliness() -> None:
    # 1. core/collection_manager.py must stay 100% data-driven (zero hardcoded channel BVIDs/IDs/projects)
    src = Path("core/collection_manager.py").read_text(encoding="utf-8")
    assert re.search(r"BV1[0-9A-Za-z]{10}", src) is None
    assert re.search(r"\b\d{3}_[a-z0-9_]+", src) is None
    assert "5200233" not in src
    assert "AI合租搞笑日常" not in src

    # 2. Repo's library/collections_manifest.json must be valid, non-overlapping, and zero-PII
    manifest_path = Path("library/collections_manifest.json")
    manifest = CollectionManifest.load(manifest_path)
    assert len(manifest.collections) >= 4
    seen_bvids: Dict[str, str] = {}
    for spec in manifest.collections:
        for bv in spec.bvids:
            assert bv not in seen_bvids, f"Duplicate BVID {bv} in {seen_bvids[bv]} and {spec.key}"
            seen_bvids[bv] = spec.key
    raw_text = manifest_path.read_text(encoding="utf-8")
    assert "SESSDATA" not in raw_text
    assert "DedeUserID" not in raw_text
    assert "bili_jct" not in raw_text
