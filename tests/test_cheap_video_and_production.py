"""Offline unit tests for cheap video API adapters (Zhipu/DashScope/Vidu) and universal production engine (K18)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List
from unittest.mock import MagicMock, patch

import pytest
from PIL import Image

import cli
from core.cheap_video_providers import (
    estimate_clip_cost_cny,
    query_dashscope_wan_task,
    query_vidu_video_task,
    query_zhipu_video_task,
    submit_dashscope_wan_task,
    submit_vidu_video_task,
    submit_zhipu_video_task,
)
from core.production_studio import (
    PRODUCTION_MODES,
    SeriesBible,
    ShotCache,
    ShotSpec,
    StoryboardPlan,
    estimate_storyboard_budget,
    scaffold_production_template,
)
from core.quality_gate import VideoQualityGate
from core.video_api_router import VideoApiRouter


def _mk_img(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (64, 64), color=(140, 180, 210)).save(path)
    return path


def _isolate_video_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for var in (
        "ARK_API_KEY",
        "ARK_PAYG_API_KEY",
        "KLING_ACCESS_KEY",
        "KLING_SECRET_KEY",
        "KLING_API_KEY",
        "MINIMAX_API_KEY",
        "ZHIPU_API_KEY",
        "DASHSCOPE_API_KEY",
        "VIDU_API_KEY",
    ):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("KLING_CREDENTIALS_PATH", str(tmp_path / "missing_kling_creds"))


def test_pricing_estimates_and_cheap_api_submit_query(tmp_path: Path) -> None:
    assert estimate_clip_cost_cny("zhipu_cogvideo", "cogvideox-flash", duration_sec=10) == 0.0
    assert estimate_clip_cost_cny("zhipu_cogvideo", "cogvideox-3", duration_sec=5) == 1.00
    assert estimate_clip_cost_cny("dashscope_wan", "wan2.6-i2v-flash", duration_sec=10, resolution="1080p") == 2.50
    assert (
        estimate_clip_cost_cny(
            "dashscope_wan", "wan2.6-i2v-flash", duration_sec=10, resolution="1080p", with_audio=True
        )
        == 5.00
    )
    assert estimate_clip_cost_cny("dashscope_wan", "wan2.2-i2v-flash", duration_sec=5, resolution="480p") == 0.50
    assert estimate_clip_cost_cny("vidu", "viduq3-turbo", duration_sec=10, resolution="1080p", off_peak=True) == 2.20
    assert estimate_clip_cost_cny("vidu", "viduq3-turbo", duration_sec=10, resolution="1080p", off_peak=False) == 4.40

    first_frame = _mk_img(tmp_path / "first.jpg")
    last_frame = _mk_img(tmp_path / "last.jpg")

    posted: List[Dict[str, Any]] = []

    def fake_post(url: str, headers: Dict[str, str], json: Dict[str, Any], timeout: float) -> MagicMock:
        posted.append({"url": url, "headers": headers, "json": json, "timeout": timeout})
        resp = MagicMock()
        resp.status_code = 200
        if "bigmodel.cn" in url:
            resp.json.return_value = {"id": "zhipu_t1", "task_status": "PROCESSING"}
        elif "dashscope" in url:
            resp.json.return_value = {"output": {"task_id": "dash_t1", "task_status": "PENDING"}}
        else:
            resp.json.return_value = {"task_id": "vidu_t1", "state": "created"}
        return resp

    def fake_get(url: str, headers: Dict[str, str], timeout: float) -> MagicMock:
        resp = MagicMock()
        resp.status_code = 200
        if "zhipu_t1" in url:
            resp.json.return_value = {
                "task_status": "SUCCESS",
                "video_result": [{"url": "https://cdn.example/zhipu.mp4"}],
            }
        elif "dash_t1" in url:
            resp.json.return_value = {
                "output": {"task_status": "SUCCEEDED", "video_url": "https://cdn.example/dash.mp4"}
            }
        else:
            resp.json.return_value = {
                "state": "success",
                "creations": [{"url": "https://cdn.example/vidu.mp4"}],
            }
        return resp

    with (
        patch("core.cheap_video_providers.requests.post", side_effect=fake_post),
        patch("core.cheap_video_providers.requests.get", side_effect=fake_get),
    ):
        # 1. Zhipu cogvideox-3 first/last frame
        z_sub = submit_zhipu_video_task(
            api_key="zhipu_secret_key_test",
            prompt="camera slowly pans between two characters",
            image_input=first_frame,
            last_frame_input=last_frame,
            model="cogvideox-3",
            duration=10,
        )
        assert z_sub["task_id"] == "zhipu_t1"
        assert posted[-1]["headers"]["Authorization"] == "Bearer zhipu_secret_key_test"
        assert posted[-1]["json"]["last_frame_url"].startswith("data:image/jpeg;base64,")
        z_q = query_zhipu_video_task(api_key="zhipu_secret_key_test", task_id="zhipu_t1")
        assert z_q["status"] == "succeeded" and z_q["video_url"] == "https://cdn.example/zhipu.mp4"

        # 2. DashScope Wan2.2 kf2v first/last frame + X-DashScope-Async
        d_sub = submit_dashscope_wan_task(
            api_key="dash_secret_key_test",
            prompt="over shoulder dialogue",
            image_input=first_frame,
            last_frame_input=last_frame,
            resolution="720p",
        )
        assert d_sub["model"] == "wan2.2-kf2v-flash"
        assert posted[-1]["headers"]["X-DashScope-Async"] == "enable"
        assert "first_frame_url" in posted[-1]["json"]["input"]
        assert "last_frame_url" in posted[-1]["json"]["input"]
        d_q = query_dashscope_wan_task(api_key="dash_secret_key_test", task_id="dash_t1")
        assert d_q["status"] == "succeeded" and d_q["video_url"] == "https://cdn.example/dash.mp4"

        # 3. Vidu start-end2video with off_peak=True and reference2video
        v_sub = submit_vidu_video_task(
            api_key="vidu_secret_key_test",
            prompt="smooth character turn",
            image_input=first_frame,
            last_frame_input=last_frame,
            off_peak=True,
        )
        assert v_sub["endpoint"] == "start-end2video"
        assert posted[-1]["headers"]["Authorization"] == "Token vidu_secret_key_test"
        assert posted[-1]["json"]["off_peak"] is True
        v_ref = submit_vidu_video_task(
            api_key="vidu_secret_key_test",
            prompt="subject walking in rain",
            reference_images=[first_frame, last_frame],
        )
        assert v_ref["endpoint"] == "reference2video"
        v_q = query_vidu_video_task(api_key="vidu_secret_key_test", task_id="vidu_t1")
        assert v_q["status"] == "succeeded" and v_q["video_url"] == "https://cdn.example/vidu.mp4"


def test_router_tier_selection_placeholder_guard_and_generate_dispatch(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _isolate_video_env(monkeypatch, tmp_path)
    monkeypatch.setenv("ZHIPU_API_KEY", "dummy_zhipu_key")
    monkeypatch.setenv("DASHSCOPE_API_KEY", "dummy_dashscope_key")
    monkeypatch.setenv("VIDU_API_KEY", "dummy_vidu_key")

    router_stub = VideoApiRouter()
    avail_stub = router_stub.get_available_providers()
    assert avail_stub["zhipu_cogvideo"] is False
    assert avail_stub["dashscope_wan"] is False
    assert avail_stub["vidu"] is False
    assert router_stub.select_provider_for_tier("economy") == ("local_simulator", "ffmpeg")

    env_file = tmp_path / ".env.cheap"
    env_file.write_text(
        "ZHIPU_API_KEY=zhipu_live_token_secret_999\n"
        "DASHSCOPE_API_KEY=sk-dashscope-live-secret-888\n"
        "VIDU_API_KEY=vidu_live_secret_777\n",
        encoding="utf-8",
    )
    router = VideoApiRouter(dotenv_path=env_file)
    avail = router.get_available_providers()
    assert avail["zhipu_cogvideo"] is True
    assert avail["dashscope_wan"] is True
    assert avail["vidu"] is True

    assert router.select_provider_for_tier("free") == ("zhipu_cogvideo", "cogvideox-flash")
    assert router.select_provider_for_tier("cheapest") == ("zhipu_cogvideo", "cogvideox-flash")
    assert router.select_provider_for_tier("balanced") == ("vidu", "viduq3-turbo")

    creds_json = json.dumps(router.verify_credentials(check_remote=False), ensure_ascii=False)
    for secret in ("zhipu_live_token_secret_999", "sk-dashscope-live-secret-888", "vidu_live_secret_777"):
        assert secret not in creds_json

    anchor = _mk_img(tmp_path / "anchor.jpg")
    out_mp4 = tmp_path / "generated.mp4"

    with (
        patch("core.cheap_video_providers.requests.post") as m_post,
        patch("core.cheap_video_providers.requests.get") as m_get,
        patch.object(router, "_download_media_file") as m_dl,
    ):
        post_resp = MagicMock()
        post_resp.status_code = 200
        post_resp.json.return_value = {"task_id": "vidu_job_99", "state": "created"}
        m_post.return_value = post_resp

        get_resp = MagicMock()
        get_resp.status_code = 200
        get_resp.json.return_value = {"state": "success", "creations": [{"url": "https://cdn.example/balanced.mp4"}]}
        m_get.return_value = get_resp
        m_dl.return_value = out_mp4

        result = router.generate_video_from_image(
            image_path=anchor,
            prompt="balanced dialogue scene",
            provider="balanced",
            resolution="1080p",
            output_path=out_mp4,
            off_peak=True,
        )
        assert result == out_mp4
        m_dl.assert_called_once()


def test_production_studio_scaffold_shot_cache_and_budget(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _isolate_video_env(monkeypatch, tmp_path)

    for mode in PRODUCTION_MODES:
        mode_dir = tmp_path / f"mode_{mode}"
        paths = scaffold_production_template(
            mode=mode,
            series_id=f"series_{mode}",
            title=f"测试剧集_{mode}",
            out_dir=mode_dir,
        )
        bible = SeriesBible.load(paths["bible_path"])
        plan = StoryboardPlan.load(paths["storyboard_path"])
        assert bible.production_mode == mode
        assert len(plan.shots) >= 2

    # Focus on photoreal_drama single-shot cache invalidation + budget savings
    drama_dir = tmp_path / "mode_photoreal_drama"
    bible = SeriesBible.load(drama_dir / "bible.json")
    plan = StoryboardPlan.load(drama_dir / "storyboard.json")
    plan.shots.append(
        ShotSpec(
            shot_id="shot_04",
            scene_id="scene_2",
            shot_type="motion_card",
            duration_sec=10.0,
            prompt="Zero-cost telemetry card insert",
            budget_tier="free",
        )
    )

    router = VideoApiRouter()
    cache = ShotCache(tmp_path / "shot_cache")
    budget_before = estimate_storyboard_budget(
        bible, plan, router=router, reroll_factor=1.25, cache_dir=cache.cache_dir
    )
    assert budget_before["zero_cost_shots"] == 1
    assert budget_before["paid_shots"] == 3
    assert budget_before["base_cny"] > 0.0
    assert budget_before["cached_savings_cny"] == 0.0

    # Store rendered clips for all 4 shots in cache
    dummy_clip = tmp_path / "dummy_clip.mp4"
    dummy_clip.write_bytes(b"fake_mp4_bytes")
    diff0 = cache.diff_plan(bible, plan, router=router)
    assert diff0["hit_count"] == 0 and diff0["miss_count"] == 4
    for sid, skey in diff0["shot_keys"].items():
        cache.store(skey, dummy_clip, {"shot_id": sid})

    # Edit ONLY shot_02 prompt -> shots 01, 03, 04 must remain cache hits!
    plan.shots[1].prompt = "Modified dialogue beat on shot 2 only"
    diff1 = cache.diff_plan(bible, plan, router=router)
    assert diff1["misses"] == ["shot_02"]
    assert set(diff1["hits"]) == {"shot_01", "shot_03", "shot_04"}

    budget_after = estimate_storyboard_budget(bible, plan, router=router, reroll_factor=1.25, cache_dir=cache.cache_dir)
    assert budget_after["cached_savings_cny"] > 0.0
    assert budget_after["remaining_base_cny"] < budget_before["base_cny"]


def test_quality_gate_allows_serialized_continuity_without_novelty_penalty(tmp_path: Path) -> None:
    root = tmp_path
    lib_dir = root / "library"
    lib_dir.mkdir(parents=True, exist_ok=True)
    (lib_dir / "creative_ledger.json").write_text(
        json.dumps(
            {
                "episodes": [
                    {
                        "project_id": "029_drama_ep1",
                        "series_id": "doomsday_chronicle",
                        "archetype": "photoreal_drama",
                        "setting": "外围检查站公路",
                        "episode_hook": "第1集：检查站递烟试探",
                        "date": "2026-12-05",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    def _make_proj(name: str, creative_spec: Dict[str, Any]) -> Path:
        p = root / "projects" / name
        (p / "delivery").mkdir(parents=True, exist_ok=True)
        (p / "brief.json").write_text(
            json.dumps({"project_id": name, "creative_spec": creative_spec}, ensure_ascii=False),
            encoding="utf-8",
        )
        (p / "delivery" / "bilibili.md").write_text(
            (
                "# 【AI真人剧】检查站风云\n\n"
                "【借物表 (Credits)】\n"
                "原创｜本剧剧本与分镜由 ContentFlow 原创制作，字体 Noto Sans CJK SC（SIL OFL 1.1）。\n"
                "【AIGC 标识】依据 GB 45438-2025 声明，本片含 AI 生成画面与旁白。\n"
            ),
            encoding="utf-8",
        )
        return p

    gate = VideoQualityGate(root_dir=root)

    # 1. Serialized Ep2 with same series_id + same recurring setting/archetype + NEW hook -> NO penalty
    ep2 = _make_proj(
        "030_drama_ep2",
        {
            "series_id": "doomsday_chronicle",
            "archetype": "photoreal_drama",
            "setting": "外围检查站公路",
            "episode_hook": "第2集：自治委员会第8次密会",
        },
    )
    dim_serial = gate._eval_compliance(ep2, [])
    assert not any("创意雷同警告" in msg for msg in dim_serial.issues)

    # 2. Standalone non-serialized episode repeating same archetype/setting -> STILL penalized
    standalone = _make_proj(
        "031_standalone",
        {
            "archetype": "photoreal_drama",
            "setting": "外围检查站公路",
        },
    )
    dim_standalone = gate._eval_compliance(standalone, [])
    assert any("创意雷同警告" in msg for msg in dim_standalone.issues)


def test_cli_video_router_status_and_plan_production_smoke(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _isolate_video_env(monkeypatch, tmp_path)
    monkeypatch.setenv("DASHSCOPE_API_KEY", "sk-secret-do-not-print-dash")
    monkeypatch.setattr(cli, "CONTENTFLOW_ROOT", tmp_path)
    monkeypatch.setattr(cli, "PROJECTS_DIR", tmp_path / "projects")

    rc1 = cli.main_args(["video-router-status", "--json"]) if hasattr(cli, "main_args") else None
    assert rc1 is None  # verify standard sys.argv path below
    monkeypatch.setattr("sys.argv", ["cli.py", "video-router-status", "--json"])
    assert cli.main() == 0
    out1 = capsys.readouterr().out
    assert "sk-secret-do-not-print-dash" not in out1
    parsed1 = json.loads(out1)
    assert parsed1["available_providers"]["dashscope_wan"] is True
    assert len(parsed1["pricing"]) >= 10

    monkeypatch.setattr(
        "sys.argv",
        [
            "cli.py",
            "plan-production",
            "--init-mode",
            "photoreal_drama",
            "--out-dir",
            str(tmp_path / "my_drama"),
            "--series-id",
            "test_drama",
            "--title",
            "测试真人剧",
            "--json",
        ],
    )
    assert cli.main() == 0
    out2 = capsys.readouterr().out
    parsed2 = json.loads(out2)
    assert parsed2["budget"]["production_mode"] == "photoreal_drama"
    assert (tmp_path / "my_drama" / "bible.json").exists()
    assert (tmp_path / "my_drama" / "storyboard.json").exists()
