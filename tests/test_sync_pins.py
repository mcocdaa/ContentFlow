"""Offline unit tests for `sync-pins` (`--dry-run` + `/x/v2/reply/main` `upper.top` verification, Zero-PII)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest

import cli
from core.analytics import (
    BILIBILI_ARCHIVE_DIAGNOSE_URL,
    BILIBILI_MEMBER_ARCHIVES_URL,
    BILIBILI_REPLY_LIST_URL,
    BILIBILI_REPLY_MAIN_URL,
    BilibiliAnalytics,
)
from core.auth_vault import AuthVault
from core.publisher import (
    BILIBILI_REPLY_ADD_URL,
    BILIBILI_REPLY_TOP_URL,
    BilibiliUploader,
    MatrixPublisher,
)


class _StubResponse:
    def __init__(self, payload: Dict[str, Any], status_code: int = 200) -> None:
        self._payload = payload
        self.status_code = status_code

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self) -> Dict[str, Any]:
        return self._payload


class _StubSyncPinsSession:
    """100% offline HTTP stub for Creator Center archives, `/x/v2/reply/main`, `/reply/add`, and `/reply/top`."""

    def __init__(
        self,
        *,
        archives: List[Dict[str, Any]],
        reply_main_by_oid: Dict[int, Any],
        top_code_by_oid: Optional[Dict[int, int]] = None,
        add_rpid_by_oid: Optional[Dict[int, int]] = None,
    ) -> None:
        self.archives = archives
        self.reply_main_by_oid = reply_main_by_oid
        self.top_code_by_oid = top_code_by_oid or {}
        self.add_rpid_by_oid = add_rpid_by_oid or {}
        self.get_calls: List[Dict[str, Any]] = []
        self.post_calls: List[Dict[str, Any]] = []

    def get(
        self,
        url: str,
        params: Optional[Dict[str, Any]] = None,
        cookies: Optional[Dict[str, str]] = None,
        headers: Optional[Dict[str, str]] = None,
        timeout: int = 10,
    ) -> _StubResponse:
        self.get_calls.append({"url": url, "params": dict(params or {})})
        if url.startswith(BILIBILI_MEMBER_ARCHIVES_URL):
            return _StubResponse(
                {
                    "code": 0,
                    "data": {
                        "class": {"pubed": len(self.archives), "is_pubing": 0, "not_pubed": 0},
                        "page": {"pn": 1, "ps": 30, "count": len(self.archives)},
                        "arc_audits": self.archives,
                    },
                }
            )
        if url.startswith(BILIBILI_ARCHIVE_DIAGNOSE_URL):
            return _StubResponse({"code": 0, "data": {"list": []}})
        if url.startswith(BILIBILI_REPLY_MAIN_URL):
            oid = int((params or {}).get("oid") or 0)
            outcome = self.reply_main_by_oid.get(oid)
            if isinstance(outcome, Exception):
                raise outcome
            if isinstance(outcome, _StubResponse):
                return outcome
            if isinstance(outcome, dict):
                return _StubResponse(outcome)
            return _StubResponse({"code": 0, "data": {"upper": {"mid": 88881111, "top": None}, "replies": []}})
        if url.startswith(BILIBILI_REPLY_LIST_URL):
            return _StubResponse({"code": 0, "data": {"replies": []}})
        raise AssertionError(f"Unexpected GET URL: {url}")

    def post(
        self,
        url: str,
        data: Optional[Dict[str, Any]] = None,
        cookies: Optional[Dict[str, str]] = None,
        headers: Optional[Dict[str, str]] = None,
        timeout: int = 20,
    ) -> _StubResponse:
        payload = dict(data or {})
        self.post_calls.append({"url": url, "data": payload})
        oid = int(payload.get("oid") or 0)
        if url.startswith(BILIBILI_REPLY_ADD_URL):
            new_rpid = self.add_rpid_by_oid.get(oid, 777000 + oid)
            return _StubResponse({"code": 0, "data": {"rpid": new_rpid}})
        if url.startswith(BILIBILI_REPLY_TOP_URL):
            code = self.top_code_by_oid.get(oid, 0)
            return _StubResponse({"code": code, "message": "OK" if code == 0 else "pin rejected", "data": None})
        raise AssertionError(f"Unexpected POST URL: {url}")


def _assert_zero_pii(obj: Any, forbidden_values: List[str]) -> None:
    forbidden_keys = {"uid", "mid", "vmid", "uname", "author", "owner", "member", "cookies"}

    def _walk(node: Any) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                assert str(k).lower() not in forbidden_keys, f"Forbidden PII key found: {k}"
                _walk(v)
        elif isinstance(node, list):
            for item in node:
                _walk(item)

    _walk(obj)
    serialized = json.dumps(obj, ensure_ascii=False)
    for bad in forbidden_values:
        assert bad not in serialized, f"Forbidden PII value leaked: {bad}"
    assert "@" not in serialized, "Raw @mention leaked into serialized output"


def _create_project(
    root: Path,
    project_id: str,
    bvid: str,
    title: str,
    pinned_comment: str,
) -> None:
    proj = root / project_id
    (proj / "delivery" / "staged_bilibili").mkdir(parents=True, exist_ok=True)
    (proj / "delivery" / "bilibili.md").write_text(
        f"* **主选分区**：动画 -> 短片·手书\n"
        f"* **视频标题**：{title}\n"
        f"* **简介**：含【借物表】与【AIGC】声明\n"
        f"* **置顶评论**：“{pinned_comment}”\n",
        encoding="utf-8",
    )
    (proj / "delivery" / "staged_bilibili" / "publish_manifest.json").write_text(
        json.dumps({"advisor_receipt": {"bvid": bvid}}, ensure_ascii=False),
        encoding="utf-8",
    )


def test_fetch_archive_pin_state_parses_upper_top_fallback_and_zero_pii() -> None:
    """Verifies `/x/v2/reply/main` parsing (`upper.top`, `top.upper` fallback, admin isolation, errors, Zero-PII)."""
    stub = _StubSyncPinsSession(
        archives=[],
        reply_main_by_oid={
            101: {
                "code": 0,
                "data": {
                    "upper": {
                        "mid": 88881111,
                        "top": {
                            "rpid": 9001,
                            "mid": 88881111,
                            "member": {"mid": "88881111", "uname": "SecretUpOwner"},
                            "content": {"message": "欢迎大家投票选下集剧情 @LeakHandle"},
                        },
                    },
                    "replies": [
                        {
                            "rpid": 9001,
                            "mid": 88881111,
                            "member": {"mid": "88881111", "uname": "SecretUpOwner"},
                            "content": {"message": "欢迎大家投票选下集剧情 @LeakHandle"},
                        }
                    ],
                },
            },
            102: {
                "code": 0,
                "data": {
                    "upper": {"mid": 88881111, "top": None},
                    "top": {
                        "upper": {
                            "rpid": 9002,
                            "mid": 88881111,
                            "content": {"message": "通过 top.upper 回退解析的置顶评论"},
                        }
                    },
                    "replies": [],
                },
            },
            103: {
                "code": 0,
                "data": {
                    "upper": {"mid": 88881111, "top": None},
                    "top": {
                        "admin": {
                            "rpid": 9999,
                            "content": {"message": "系统公告不能误判为UP主置顶"},
                        }
                    },
                    "replies": [
                        {
                            "rpid": 9003,
                            "mid": 88881111,
                            "member": {"mid": "88881111", "uname": "SecretUpOwner"},
                            "content": {"message": "UP主已发但未置顶的根评论"},
                        },
                        {
                            "rpid": 9004,
                            "mid": 77772222,
                            "member": {"mid": "77772222", "uname": "SecretViewerName"},
                            "content": {"message": "路人评论 @AnotherLeak"},
                        },
                    ],
                },
            },
            104: {"code": -412, "message": "rate limited"},
            105: _StubResponse({"code": 0}, status_code=503),
            106: RuntimeError("simulated network blip"),
        },
    )
    analytics = BilibiliAnalytics(
        cookies={"SESSDATA": "secret_sess_val", "DedeUserID": "88881111"},
        session=stub,  # type: ignore[arg-type]
    )

    state_top = analytics.fetch_archive_pin_state(101)
    assert state_top["ok"] is True
    assert state_top["upper_top"] == {"rpid": 9001, "message": "欢迎大家投票选下集剧情"}
    assert state_top["root_comments"][0]["is_upper"] is True

    state_fallback = analytics.fetch_archive_pin_state(102)
    assert state_fallback["ok"] is True
    assert state_fallback["upper_top"] == {"rpid": 9002, "message": "通过 top.upper 回退解析的置顶评论"}

    state_unpinned = analytics.fetch_archive_pin_state(103)
    assert state_unpinned["ok"] is True
    assert state_unpinned["upper_top"] is None
    assert len(state_unpinned["root_comments"]) == 2
    assert state_unpinned["root_comments"][0] == {
        "rpid": 9003,
        "message": "UP主已发但未置顶的根评论",
        "is_upper": True,
    }
    assert state_unpinned["root_comments"][1] == {
        "rpid": 9004,
        "message": "路人评论",
        "is_upper": False,
    }

    assert analytics.fetch_archive_pin_state(104)["ok"] is False
    assert analytics.fetch_archive_pin_state(104)["error"] == "api_code_-412"
    assert analytics.fetch_archive_pin_state(105)["error"] == "http_503"
    assert analytics.fetch_archive_pin_state(106)["error"] == "RuntimeError"
    assert analytics.fetch_archive_pin_state(0)["error"] == "missing_aid"

    _assert_zero_pii(
        [state_top, state_fallback, state_unpinned],
        ["88881111", "77772222", "SecretUpOwner", "SecretViewerName", "LeakHandle", "AnotherLeak", "secret_sess_val"],
    )


def test_sync_live_pinned_comments_dry_run_and_live_upper_top_http_e2e(tmp_path: Path) -> None:
    """Tests full mocked-HTTP dry-run + live sync across already_pinned, unpinned, missing, and check_failed."""
    _create_project(tmp_path, "010_verified_pinned", "BV1PinOk", "已置顶验证测试", "第10期已确认置顶的引导评论正文")
    _create_project(tmp_path, "011_unpinned_up_root", "BV1Unpin", "未置顶根评测试", "第11期已发但未置顶的引导评论正文")
    _create_project(tmp_path, "012_missing_comment", "BV1Miss", "缺失置顶测试", "第12期全新待发送并置顶的引导评论")
    _create_project(tmp_path, "013_api_error", "BV1Err", "接口异常测试", "第13期接口限流保护测试评论内容")

    archives: List[Dict[str, Any]] = [
        {
            "bvid": "BV1PinOk",
            "Archive": {
                "aid": 10010,
                "bvid": "BV1PinOk",
                "title": "已置顶验证测试",
                "state": 0,
                "state_desc": "开放浏览",
            },
            "stat": {"view": 100, "like": 5, "reply": 0},
        },
        {
            "bvid": "BV1Unpin",
            "Archive": {
                "aid": 10011,
                "bvid": "BV1Unpin",
                "title": "未置顶根评测试",
                "state": 0,
                "state_desc": "开放浏览",
            },
            "stat": {"view": 120, "like": 6, "reply": 0},
        },
        {
            "bvid": "BV1Miss",
            "Archive": {"aid": 10012, "bvid": "BV1Miss", "title": "缺失置顶测试", "state": 0, "state_desc": "开放浏览"},
            "stat": {"view": 90, "like": 3, "reply": 0},
        },
        {
            "bvid": "BV1Err",
            "Archive": {"aid": 10013, "bvid": "BV1Err", "title": "接口异常测试", "state": 0, "state_desc": "开放浏览"},
            "stat": {"view": 80, "like": 2, "reply": 0},
        },
    ]

    reply_main_by_oid: Dict[int, Any] = {
        10010: {
            "code": 0,
            "data": {
                "upper": {
                    "mid": 88881111,
                    "top": {
                        "rpid": 55500,
                        "mid": 88881111,
                        "member": {"mid": "88881111", "uname": "SecretUpOwner"},
                        "content": {"message": "第10期已确认置顶的引导评论正文"},
                    },
                },
                "replies": [],
            },
        },
        10011: {
            "code": 0,
            "data": {
                "upper": {"mid": 88881111, "top": None},
                "replies": [
                    {
                        "rpid": 55501,
                        "mid": 88881111,
                        "member": {"mid": "88881111", "uname": "SecretUpOwner"},
                        "content": {"message": "第11期已发但未置顶的引导评论正文"},
                    }
                ],
            },
        },
        10012: {
            "code": 0,
            "data": {
                "upper": {"mid": 88881111, "top": None},
                "replies": [
                    {
                        # Viewer quoting our exact text MUST NOT spoof an UP root comment!
                        "rpid": 55502,
                        "mid": 99990000,
                        "member": {"mid": "99990000", "uname": "SpoofingViewer"},
                        "content": {"message": "第12期全新待发送并置顶的引导评论 @SpoofingViewer"},
                    }
                ],
            },
        },
        10013: {"code": -412, "message": "rate limited"},
    }

    vault = AuthVault(vault_dir=tmp_path / "vault")
    vault.save_bilibili_session(
        {"SESSDATA": "sess_secret_val", "bili_jct": "csrf_secret_val", "DedeUserID": "88881111"}
    )

    stub = _StubSyncPinsSession(
        archives=archives,
        reply_main_by_oid=reply_main_by_oid,
        add_rpid_by_oid={10012: 77701},
    )
    mp = MatrixPublisher(projects_dir=tmp_path, vault=vault, session=stub)  # type: ignore[arg-type]

    # 1. Dry-run must perform ZERO POST mutations while surfacing unpinned vs missing cleanly
    dry_items = mp.sync_live_pinned_comments(dry_run=True)
    assert stub.post_calls == []
    by_dry = {item["project_id"]: item for item in dry_items}
    assert by_dry["010_verified_pinned"]["status"] == "already_pinned"
    assert by_dry["010_verified_pinned"]["upper_top_verified"] is True
    assert by_dry["010_verified_pinned"]["rpid"] == 55500
    assert by_dry["010_verified_pinned"]["dry_run"] is True

    assert by_dry["011_unpinned_up_root"]["status"] == "unpinned"
    assert by_dry["011_unpinned_up_root"]["pinned"] is False
    assert by_dry["011_unpinned_up_root"]["upper_top_verified"] is False
    assert by_dry["011_unpinned_up_root"]["rpid"] == 55501
    assert by_dry["011_unpinned_up_root"]["planned_action"] == "pin_existing"

    assert by_dry["012_missing_comment"]["status"] == "missing"
    assert by_dry["012_missing_comment"]["pinned"] is False
    assert by_dry["012_missing_comment"]["rpid"] is None
    assert by_dry["012_missing_comment"]["planned_action"] == "post_and_pin"

    assert by_dry["013_api_error"]["status"] == "check_failed"
    assert by_dry["013_api_error"]["error"] == "api_code_-412"

    forbidden_pii = [
        "88881111",
        "99990000",
        "SecretUpOwner",
        "SpoofingViewer",
        "sess_secret_val",
        "csrf_secret_val",
    ]
    _assert_zero_pii(dry_items, forbidden_pii)

    # 2. Live sync must pin existing 10011 without duplicate reply/add, post+pin 10012, and skip 10010 & 10013
    live_items = mp.sync_live_pinned_comments(dry_run=False)
    by_live = {item["project_id"]: item for item in live_items}

    assert by_live["010_verified_pinned"]["status"] == "already_pinned"
    assert by_live["011_unpinned_up_root"]["status"] == "pinned_existing"
    assert by_live["011_unpinned_up_root"]["added"] is False
    assert by_live["011_unpinned_up_root"]["pinned"] is True
    assert by_live["011_unpinned_up_root"]["rpid"] == 55501

    assert by_live["012_missing_comment"]["status"] == "pinned_now"
    assert by_live["012_missing_comment"]["added"] is True
    assert by_live["012_missing_comment"]["pinned"] is True
    assert by_live["012_missing_comment"]["rpid"] == 77701

    assert by_live["013_api_error"]["status"] == "check_failed"

    # Verify exact HTTP POST mutations: ONLY reply/top for 10011, and reply/add + reply/top for 10012
    assert len(stub.post_calls) == 3
    assert stub.post_calls[0]["url"] == BILIBILI_REPLY_TOP_URL
    assert stub.post_calls[0]["data"]["oid"] == "10011"
    assert stub.post_calls[0]["data"]["rpid"] == "55501"
    assert stub.post_calls[0]["data"]["action"] == "1"

    assert stub.post_calls[1]["url"] == BILIBILI_REPLY_ADD_URL
    assert stub.post_calls[1]["data"]["oid"] == "10012"

    assert stub.post_calls[2]["url"] == BILIBILI_REPLY_TOP_URL
    assert stub.post_calls[2]["data"]["oid"] == "10012"
    assert stub.post_calls[2]["data"]["rpid"] == "77701"

    _assert_zero_pii(live_items, forbidden_pii)


def test_sync_live_pinned_comments_unpinned_top_failure_stays_unpinned(tmp_path: Path) -> None:
    """When pinning an existing UP root comment fails, status remains `unpinned` without posting duplicates."""
    _create_project(tmp_path, "020_pin_fail", "BV1PinFail", "置顶失败测试", "第20期尝试置顶失败保留unpinned")
    archives: List[Dict[str, Any]] = [
        {
            "bvid": "BV1PinFail",
            "Archive": {
                "aid": 10020,
                "bvid": "BV1PinFail",
                "title": "置顶失败测试",
                "state": 0,
                "state_desc": "开放浏览",
            },
            "stat": {"view": 50, "like": 1, "reply": 0},
        }
    ]
    reply_main_by_oid: Dict[int, Any] = {
        10020: {
            "code": 0,
            "data": {
                "upper": {"mid": 88881111, "top": None},
                "replies": [
                    {
                        "rpid": 66601,
                        "mid": 88881111,
                        "content": {"message": "第20期尝试置顶失败保留unpinned"},
                    }
                ],
            },
        }
    }
    vault = AuthVault(vault_dir=tmp_path / "vault")
    vault.save_bilibili_session({"SESSDATA": "sess_pf", "bili_jct": "csrf_pf", "DedeUserID": "88881111"})
    stub = _StubSyncPinsSession(
        archives=archives,
        reply_main_by_oid=reply_main_by_oid,
        top_code_by_oid={10020: 12022},
    )
    mp = MatrixPublisher(projects_dir=tmp_path, vault=vault, session=stub)  # type: ignore[arg-type]

    items = mp.sync_live_pinned_comments(dry_run=False)
    assert len(items) == 1
    assert items[0]["status"] == "unpinned"
    assert items[0]["pinned"] is False
    assert items[0]["added"] is False
    assert items[0]["rpid"] == 66601
    assert len(stub.post_calls) == 1
    assert stub.post_calls[0]["url"] == BILIBILI_REPLY_TOP_URL


def test_uploader_pin_comment_retries_404_without_sleeping() -> None:
    """Verifies BilibiliUploader.pin_comment retries transient -404 and succeeds cleanly."""
    calls: List[Dict[str, Any]] = []

    class _RetrySession:
        def post(self, url: str, data: Optional[Dict[str, Any]] = None, **kwargs: Any) -> _StubResponse:
            calls.append({"url": url, "data": dict(data or {})})
            if len(calls) == 1:
                return _StubResponse({"code": -404, "message": "not ready"})
            return _StubResponse({"code": 0, "message": "OK", "data": None})

    uploader = BilibiliUploader(
        cookies={"SESSDATA": "sess_ok", "bili_jct": "csrf_ok"},
        session=_RetrySession(),  # type: ignore[arg-type]
    )
    res = uploader.pin_comment(aid=30001, rpid=40002, retry_delay_sec=0.0)
    assert res["pinned"] is True
    assert res["rpid"] == 40002
    assert len(calls) == 2
    assert calls[0]["url"] == BILIBILI_REPLY_TOP_URL


def test_cli_sync_pins_dry_run_and_json_zero_pii(monkeypatch: pytest.MonkeyPatch, capsys: Any) -> None:
    """Verifies `cli.py sync-pins --dry-run [--json]` flag parsing, output formatting, and strict Zero-PII."""
    parser = cli.build_parser()
    parsed = parser.parse_args(["sync-pins", "--dry-run", "--json"])
    assert parsed.command == "sync-pins"
    assert parsed.dry_run is True
    assert parsed.json is True

    seen_dry_run: List[bool] = []

    class _FakePublisher:
        def sync_live_pinned_comments(self, dry_run: bool = False) -> List[Dict[str, Any]]:
            seen_dry_run.append(dry_run)
            return [
                {
                    "project_id": "030_demo",
                    "bvid": "BV1DemoTop",
                    "aid": 20030,
                    "status": "already_pinned",
                    "rpid": 11100,
                    "pinned": True,
                    "upper_top_verified": True,
                    "dry_run": dry_run,
                },
                {
                    "project_id": "031_demo",
                    "bvid": "BV1DemoUnpin",
                    "aid": 20031,
                    "status": "unpinned",
                    "rpid": 11101,
                    "pinned": False,
                    "upper_top_verified": False,
                    "dry_run": dry_run,
                    "planned_action": "pin_existing",
                },
                {
                    "project_id": "032_demo",
                    "bvid": "BV1DemoMiss",
                    "aid": 20032,
                    "status": "missing",
                    "rpid": None,
                    "pinned": False,
                    "upper_top_verified": False,
                    "dry_run": dry_run,
                    "planned_action": "post_and_pin",
                },
            ]

    import core.publisher as pub_mod

    monkeypatch.setattr(pub_mod, "MatrixPublisher", _FakePublisher)

    rc_text = cli.cmd_sync_pins(["--dry-run"])
    assert rc_text == 0
    out_text = capsys.readouterr().out
    assert "[DRY-RUN]" in out_text
    assert "031_demo [BV1DemoUnpin]: unpinned" in out_text
    assert "planned=pin_existing" in out_text
    assert "032_demo [BV1DemoMiss]: missing" in out_text
    assert "@" not in out_text

    rc_json = cli.cmd_sync_pins(["--dry-run", "--json"])
    assert rc_json == 0
    out_json = capsys.readouterr().out
    payload = json.loads(out_json)
    assert payload["dry_run"] is True
    assert payload["matched_count"] == 3
    assert payload["status_counts"] == {"already_pinned": 1, "unpinned": 1, "missing": 1}
    assert seen_dry_run == [True, True]
    _assert_zero_pii(payload, ["SESSDATA", "bili_jct"])
