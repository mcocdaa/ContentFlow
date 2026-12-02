"""Unit tests for external pluggable `StudioPack` configuration and isolation."""

from __future__ import annotations

import asyncio
import json
import urllib.parse
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from core.asset_library import load_attribution_rules
from core.audio_router import AudioGenerationRouter, resolve_character_profile
from core.breakout_radar import BreakoutRadarEngine
from core.cover_designer import CoverDesigner
from core.live_studio.danmaku import DanmakuEvent
from core.live_studio.director import DualAILiveDirector, OfflineBanterResponder
from core.live_studio.stage_server import StageServer
from core.studio_pack import (
    StudioPack,
    load_studio_pack,
    resolve_studio_dir,
    resolve_studio_pack_path,
)


def test_studio_pack_resolution_none_isolation_and_malformed_handling(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    custom_dir = tmp_path / "custom_studio"
    assert resolve_studio_dir({"CONTENTFLOW_STUDIO_DIR": str(custom_dir)}) == custom_dir

    pack_file = custom_dir / "studio_pack.json"
    pack_file.parent.mkdir(parents=True, exist_ok=True)
    pack_file.write_text(json.dumps({"radar": {"queries": ["AI短剧"]}}), encoding="utf-8")

    # Disabled sentinels bypass default home pack discovery
    for sentinel in ("none", "OFF", "false", "0", ""):
        assert resolve_studio_pack_path(sentinel, env={}) is None
        assert (
            resolve_studio_pack_path(
                None, env={"CONTENTFLOW_STUDIO_PACK": sentinel, "CONTENTFLOW_STUDIO_DIR": str(custom_dir)}
            )
            is None
        )
        empty = load_studio_pack(env={"CONTENTFLOW_STUDIO_PACK": sentinel, "CONTENTFLOW_STUDIO_DIR": str(custom_dir)})
        assert empty == StudioPack()

    # Discovery via CONTENTFLOW_STUDIO_DIR cleanly locates studio_pack.json when enabled
    monkeypatch.delenv("CONTENTFLOW_STUDIO_PACK", raising=False)
    resolved = resolve_studio_pack_path(None, env={"CONTENTFLOW_STUDIO_DIR": str(custom_dir)})
    assert resolved == pack_file
    loaded = load_studio_pack(env={"CONTENTFLOW_STUDIO_DIR": str(custom_dir)})
    assert loaded.source_path == pack_file
    assert loaded.radar["queries"] == ["AI短剧"]

    # Missing or malformed pack JSON degrades gracefully to empty StudioPack
    assert load_studio_pack(tmp_path / "does_not_exist.json") == StudioPack()
    bad_json = tmp_path / "bad_pack.json"
    bad_json.write_text("{broken json", encoding="utf-8")
    assert load_studio_pack(bad_json) == StudioPack()
    list_json = tmp_path / "list_pack.json"
    list_json.write_text('["not", "an", "object"]', encoding="utf-8")
    assert load_studio_pack(list_json) == StudioPack()


def test_studio_pack_end_to_end_audio_attribution_cover_and_radar(tmp_path: Path) -> None:
    proj_dir = tmp_path / "projects" / "999_custom_demo"
    (proj_dir / "assets").mkdir(parents=True, exist_ok=True)
    (proj_dir / "delivery").mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (640, 360), (210, 232, 250)).save(proj_dir / "assets" / "hero.png", format="PNG")
    (proj_dir / "brief.json").write_text(
        json.dumps({"project_id": "999_custom_demo", "category": "tech_tutorial"}),
        encoding="utf-8",
    )

    pack_path = tmp_path / "pack.json"
    pack_path.write_text(
        json.dumps(
            {
                "voice_profiles": {
                    "custom_lead": {
                        "display_name": "测试主控",
                        "aliases": ["主控别名"],
                        "edge_tts_voice": "zh-CN-YunxiNeural",
                        "fish_env_var": "FISH_AUDIO_REF_CUSTOM_LEAD",
                    }
                },
                "attribution_rules": {
                    "demo_creator": {
                        "author": "@DemoAuthor",
                        "credit_line": "- 特邀参考：@DemoAuthor",
                    }
                },
                "cover_presets": [
                    {
                        "match_keywords": ["999_custom_demo"],
                        "hook_line1": "自定义包测试",
                        "hook_line2": "Plug-in StudioPack",
                        "hook_line3": "零硬编码跑通！",
                        "badge_text": "PackPreset",
                        "cover_style": "tech_split",
                    }
                ],
                "radar": {
                    "queries": ["AI短剧", "自定义雷达词"],
                    "extra_bucket_keywords": {"ai_persona_comedy": ["测试喜剧词"]},
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    # Audio router loads custom profile & resolves alias without mutating defaults
    router = AudioGenerationRouter(env={}, studio_pack=pack_path)
    resolved_prof = resolve_character_profile("主控别名", profiles=router.voice_profiles)
    assert resolved_prof.character_id == "custom_lead"

    # Attribution rules load cleanly from pack
    rules = load_attribution_rules(tmp_path, studio_pack=pack_path)
    assert rules["demo_creator"]["author"] == "@DemoAuthor"

    # CoverDesigner applies matching pack preset when brief omits cover_spec
    designer = CoverDesigner()
    cover_res = designer.design_project_cover(project_dir=proj_dir, studio_pack=pack_path)
    assert cover_res.output_path.is_file()
    assert cover_res.output_4x3_path is not None and cover_res.output_4x3_path.is_file()
    assert cover_res.hook_lines == ["自定义包测试", "Plug-in StudioPack", "零硬编码跑通！"]

    # BreakoutRadarEngine injects queries & custom title bucket keywords from pack
    seen_queries: list[str] = []

    class _StubResp:
        def __init__(self, payload: dict[str, Any]) -> None:
            self._payload = payload

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, Any]:
            return self._payload

    class _StubSess:
        def get(self, url: str, params: Any = None, **_kw: Any) -> Any:
            if "nav" in url:
                return _StubResp(
                    {
                        "code": 0,
                        "data": {
                            "wbi_img": {
                                "img_url": "https://i0.hdslb.com/bfs/wbi/7cd084941338484aae1ad9425b84077c.png",
                                "sub_url": "https://i0.hdslb.com/bfs/wbi/4932caff0ff746eab6f01bf08b70ac45.png",
                            }
                        },
                    }
                )
            if "search" in url:
                kw = ""
                if isinstance(params, dict) and params.get("keyword"):
                    kw = str(params["keyword"])
                else:
                    qs = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
                    if qs.get("keyword"):
                        kw = str(qs["keyword"][0])
                seen_queries.append(kw)
                return _StubResp({"code": 0, "data": {"result": []}})
            raise RuntimeError("offline_stub")

    radar = BreakoutRadarEngine(
        root_dir=tmp_path,
        session=_StubSess(),  # type: ignore[arg-type]
        cookies={},
        request_delay_sec=0.0,
        studio_pack=pack_path,
    )
    assert radar.default_queries == ("AI短剧", "自定义雷达词")
    radar.scan_dark_horses(per_query_limit=5)
    assert seen_queries == ["AI短剧", "自定义雷达词"]


def test_studio_pack_live_director_and_stage_server(tmp_path: Path) -> None:
    (tmp_path / "assets").mkdir(parents=True, exist_ok=True)
    Image.new("RGBA", (128, 128), (59, 130, 246, 255)).save(tmp_path / "assets" / "lin.png", format="PNG")
    Image.new("RGBA", (128, 128), (236, 72, 153, 255)).save(tmp_path / "assets" / "sys.png", format="PNG")

    pack = StudioPack(
        live_cast={
            "default_cast": ["alpha", "beta"],
            "poll_topic": "下一回功法投票",
            "poll_options": ["选项甲", "选项乙"],
            "character_assets": {
                "alpha": "assets/lin.png",
                "beta": "assets/sys.png",
            },
            "deflections": {
                "alpha": "触发合规护栏，自定义角色已安全切回正题！",
            },
            "personas": {
                "alpha": {
                    "display_name": "林清 · 主角",
                    "short_name": "林清",
                    "accent_color": "#2563EB",
                    "asset_key": "alpha",
                    "tagline": "自定义测试角色",
                    "system_prompt": "你是测试角色林清。",
                    "aliases": ["清哥", "主角A"],
                    "portrait_rel": "assets/lin.png",
                },
                "beta": {
                    "display_name": "系统 · 播报",
                    "short_name": "系统",
                    "accent_color": "#EC4899",
                    "asset_key": "beta",
                    "tagline": "辅助播报",
                    "system_prompt": "你是辅助系统。",
                    "aliases": ["播报君"],
                    "portrait_rel": "assets/sys.png",
                },
            },
        }
    )

    director = DualAILiveDirector(responder=OfflineBanterResponder(), studio_pack=pack)
    assert director.cast == ("alpha", "beta")
    assert director.poll.topic == "下一回功法投票"
    assert director.poll.options == ("选项甲", "选项乙")
    assert "自定义角色已安全切回正题" in director.safety_guard.get_deflection("alpha")

    reply = asyncio.run(
        director.process_event(DanmakuEvent(event_type="danmaku", user_alias="粉丝", text="清哥 这段怎么看？"))
    )
    assert reply.speaker_id == "alpha"
    assert reply.speaker_name == "林清 · 主角"

    server = StageServer(director=director, repo_root=tmp_path, studio_pack=pack)
    assert server.resolve_character_asset("alpha") == (tmp_path / "assets" / "lin.png").resolve()
    assert server.resolve_character_asset("../etc/passwd") is None
    init_payload = server.build_init_payload()
    assert set(init_payload["personas"].keys()) == {"alpha", "beta"}
    assert init_payload["status"]["cast"] == ["alpha", "beta"]
