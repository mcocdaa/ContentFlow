"""Offline unit tests for cheap video/image API adapters (Zhipu/DashScope/Vidu) and universal production engine (K18/K26)."""

from __future__ import annotations

import io
import json
import ssl
from pathlib import Path
from typing import Any, Dict, List
from unittest.mock import MagicMock, patch

import pytest
from PIL import Image
import requests

import cli
from core.cheap_video_providers import (
    ZHIPU_IMAGE_PRICING,
    ImagePricingSpec,
    clean_corner_badge,
    estimate_clip_cost_cny,
    estimate_image_cost_cny,
    generate_zhipu_image,
    get_image_pricing_spec,
    query_dashscope_wan_task,
    query_vidu_video_task,
    query_zhipu_video_task,
    submit_dashscope_wan_task,
    submit_vidu_video_task,
    submit_zhipu_video_task,
    validate_zhipu_image_size,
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


def _make_png_bytes(width: int, height: int, *, crop_test_bands: bool = False) -> bytes:
    """Builds an in-memory RGB PNG byte buffer for offline download/normalization tests."""
    img = Image.new("RGB", (width, height), color=(40, 200, 90))
    if crop_test_bands and width == 1024 and height == 1024:
        # 16:9 center band for 1024x1024 is y in [224, 800); paint top/bottom bands bright red
        px = img.load()
        assert px is not None
        for y in list(range(0, 224)) + list(range(800, 1024)):
            for x in range(width):
                px[x, y] = (230, 20, 20)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    img.close()
    return buf.getvalue()


def test_zhipu_image_pricing_catalog_and_size_validation() -> None:
    models = {spec.model: spec for spec in ZHIPU_IMAGE_PRICING}
    assert set(models) == {"glm-image", "cogview-4-250304", "cogview-3-flash"}
    assert isinstance(models["glm-image"], ImagePricingSpec)
    assert models["glm-image"].to_dict()["per_call_cny"] == 0.10
    assert models["cogview-4-250304"].per_call_cny == 0.06
    assert models["cogview-3-flash"].per_call_cny == 0.0

    assert get_image_pricing_spec("zhipu", "glm-image") == models["glm-image"]
    assert get_image_pricing_spec("zhipu_image", "cogview-4-250304") == models["cogview-4-250304"]
    assert get_image_pricing_spec("cogview-3-flash") == models["cogview-3-flash"]

    assert estimate_image_cost_cny("glm-image") == 0.10
    assert estimate_image_cost_cny("cogview-4-250304") == 0.06
    assert estimate_image_cost_cny("cogview-3-flash") == 0.0
    assert estimate_image_cost_cny("glm-image", count=4) == 0.40

    # Valid sizes per model rules
    assert validate_zhipu_image_size("1472x832", model="glm-image") == (1472, 832)
    assert validate_zhipu_image_size("2048x2048", model="glm-image") == (2048, 2048)
    assert validate_zhipu_image_size("1008x1008", model="cogview-4-250304") == (1008, 1008)
    assert validate_zhipu_image_size("1472x832", model="cogview-3-flash") == (1472, 832)

    # Invalid sizes: non-multiple, out-of-bounds, pixel cap, bad format, unknown model
    with pytest.raises(ValueError, match="multiples of 32"):
        validate_zhipu_image_size("1920x1080", model="glm-image")
    with pytest.raises(ValueError, match="multiples of 32"):
        validate_zhipu_image_size("1008x1008", model="glm-image")
    with pytest.raises(ValueError, match="multiples of 16"):
        validate_zhipu_image_size("1920x1080", model="cogview-4-250304")
    with pytest.raises(ValueError, match="max pixel budget"):
        validate_zhipu_image_size("2048x2048", model="cogview-4-250304")
    with pytest.raises(ValueError, match="out of bounds"):
        validate_zhipu_image_size("256x256", model="glm-image")
    with pytest.raises(ValueError, match="Invalid image size"):
        validate_zhipu_image_size("16:9", model="glm-image")
    with pytest.raises(ValueError, match="Unsupported Zhipu image model"):
        validate_zhipu_image_size("1472x832", model="unknown-model")


def test_generate_zhipu_image_dry_run_download_normalize_and_errors(tmp_path: Path) -> None:
    # 1. Dry-run must make ZERO HTTP requests and return accurate cost + payload
    with (
        patch("core.cheap_video_providers.requests.post", side_effect=AssertionError("no POST in dry_run")),
        patch("core.cheap_video_providers.requests.get", side_effect=AssertionError("no GET in dry_run")),
    ):
        dry_glm = generate_zhipu_image(
            prompt="bright sunny anime library with warm daylight",
            model="glm-image",
            size="1472x832",
            quality="hd",
            output_path=tmp_path / "never_written.png",
            normalize_1080p=True,
            dry_run=True,
        )
        assert dry_glm["provider"] == "zhipu_image"
        assert dry_glm["model"] == "glm-image"
        assert dry_glm["size"] == "1472x832"
        assert dry_glm["estimated_cny"] == 0.10
        assert dry_glm["image_url"] is None
        assert dry_glm["dry_run"] is True
        assert dry_glm["payload"] == {
            "model": "glm-image",
            "prompt": "bright sunny anime library with warm daylight",
            "size": "1472x832",
            "quality": "hd",
        }
        assert not (tmp_path / "never_written.png").exists()

        # cogview-3-flash omits unsupported `quality` and costs ¥0.00
        dry_flash = generate_zhipu_image(
            prompt="minimal sketch test",
            model="cogview-3-flash",
            size="1472x832",
            dry_run=True,
        )
        assert dry_flash["estimated_cny"] == 0.0
        assert dry_flash["quality"] is None
        assert "quality" not in dry_flash["payload"]

    # 2. Mocked live generation + download + exact 16:9 Lanczos center-crop to 1920x1080
    secret_key = "zhipu_img_live_secret_do_not_leak_42"
    square_png = _make_png_bytes(1024, 1024, crop_test_bands=True)
    wide_png = _make_png_bytes(1472, 832)

    posted: List[Dict[str, Any]] = []
    fetched: List[Dict[str, Any]] = []

    def fake_post(url: str, headers: Dict[str, str], json: Dict[str, Any], timeout: float) -> MagicMock:
        posted.append({"url": url, "headers": headers, "json": json, "timeout": timeout})
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = {"created": 1730000000, "data": [{"url": "https://cdn.example/zhipu_out.png"}]}
        return resp

    def fake_get(url: str, **kwargs: Any) -> MagicMock:
        fetched.append({"url": url, "kwargs": kwargs})
        resp = MagicMock()
        resp.status_code = 200
        resp.content = square_png if "square" in url else wide_png
        return resp

    out_1080 = tmp_path / "anchors" / "norm_1080p.png"
    out_raw = tmp_path / "anchors" / "raw_1472.png"

    with (
        patch("core.cheap_video_providers.requests.post", side_effect=fake_post),
        patch("core.cheap_video_providers.requests.get", side_effect=fake_get),
    ):
        # 2a. Keep native 1472x832 without 1080p normalization
        res_raw = generate_zhipu_image(
            api_key=secret_key,
            prompt="high key classroom hero shot",
            model="cogview-4-250304",
            size="1472x832",
            quality="standard",
            output_path=out_raw,
            normalize_1080p=False,
        )
        assert posted[-1]["url"].endswith("/images/generations")
        assert posted[-1]["headers"]["Authorization"] == f"Bearer {secret_key}"
        assert posted[-1]["json"] == {
            "model": "cogview-4-250304",
            "prompt": "high key classroom hero shot",
            "size": "1472x832",
            "quality": "standard",
        }
        assert "headers" not in fetched[-1]["kwargs"]  # never forward Bearer key to CDN
        assert res_raw["estimated_cny"] == 0.06
        assert res_raw["normalized_1080p"] is False
        assert res_raw["output_dimensions"] == [1472, 832]
        assert secret_key not in json.dumps(res_raw, ensure_ascii=False)
        with Image.open(out_raw) as im_raw:
            assert im_raw.size == (1472, 832)

        # 2b. Square 1024x1024 center-cropped to exact 16:9 and Lanczos-resized to 1920x1080
        def fake_post_square(url: str, headers: Dict[str, str], json: Dict[str, Any], timeout: float) -> MagicMock:
            resp = MagicMock()
            resp.status_code = 200
            resp.json.return_value = {"data": [{"url": "https://cdn.example/square_out.png"}]}
            return resp

        with patch("core.cheap_video_providers.requests.post", side_effect=fake_post_square):
            res_1080 = generate_zhipu_image(
                api_key=secret_key,
                prompt="square to widescreen crop verification",
                model="glm-image",
                size="1024x1024",
                output_path=out_1080,
                normalize_1080p=True,
            )
        assert res_1080["estimated_cny"] == 0.10
        assert res_1080["normalized_1080p"] is True
        assert res_1080["output_dimensions"] == [1920, 1080]
        assert secret_key not in json.dumps(res_1080, ensure_ascii=False)
        with Image.open(out_1080) as im_norm:
            assert im_norm.size == (1920, 1080)
            # Top/bottom red bars outside 16:9 center must be cropped out, leaving green interior
            top_px = im_norm.getpixel((960, 10))
            center_px = im_norm.getpixel((960, 540))
            assert isinstance(top_px, tuple) and top_px[1] > 150 and top_px[0] < 100
            assert isinstance(center_px, tuple) and center_px[1] > 150 and center_px[0] < 100

    # 3. Error handling & secret scrubbing
    err_resp = MagicMock()
    err_resp.status_code = 429
    err_resp.text = f"rate limited for key={secret_key}"
    with patch("core.cheap_video_providers.requests.post", return_value=err_resp):
        with pytest.raises(RuntimeError) as exc_info:
            generate_zhipu_image(api_key=secret_key, prompt="boom")
        assert "HTTP 429" in str(exc_info.value)
        assert secret_key not in str(exc_info.value)
        assert "<REDACTED>" in str(exc_info.value)

    missing_url_resp = MagicMock()
    missing_url_resp.status_code = 200
    missing_url_resp.json.return_value = {"data": []}
    with patch("core.cheap_video_providers.requests.post", return_value=missing_url_resp):
        with pytest.raises(RuntimeError, match="missing valid data"):
            generate_zhipu_image(api_key=secret_key, prompt="empty data")

    ok_post = MagicMock()
    ok_post.status_code = 200
    ok_post.json.return_value = {"data": [{"url": "https://cdn.example/missing.png"}]}
    bad_dl = MagicMock()
    bad_dl.status_code = 404
    bad_dl.text = "not found"
    with (
        patch("core.cheap_video_providers.requests.post", return_value=ok_post),
        patch("core.cheap_video_providers.requests.get", return_value=bad_dl),
    ):
        with pytest.raises(RuntimeError, match="download HTTP 404"):
            generate_zhipu_image(api_key=secret_key, prompt="dl fail", output_path=tmp_path / "dl_fail.png")


def test_cli_generate_image_wiring_dry_run_live_and_zero_secret_leak(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _isolate_video_env(monkeypatch, tmp_path)
    monkeypatch.setattr(cli, "CONTENTFLOW_ROOT", tmp_path)

    # 1. --dry-run succeeds with ZERO API key and ZERO HTTP calls
    with (
        patch("core.cheap_video_providers.requests.post", side_effect=AssertionError("no POST in dry-run")),
        patch("core.cheap_video_providers.requests.get", side_effect=AssertionError("no GET in dry-run")),
    ):
        monkeypatch.setattr(
            "sys.argv",
            [
                "cli.py",
                "generate-image",
                "--provider",
                "zhipu",
                "--model",
                "glm-image",
                "--prompt",
                "bright rooftop keyframe",
                "--size",
                "1472x832",
                "--dry-run",
                "--json",
            ],
        )
        assert cli.main() == 0
        out_dry = capsys.readouterr().out
        parsed_dry = json.loads(out_dry)
        assert parsed_dry["provider"] == "zhipu_image"
        assert parsed_dry["model"] == "glm-image"
        assert parsed_dry["size"] == "1472x832"
        assert parsed_dry["estimated_cny"] == 0.10
        assert parsed_dry["dry_run"] is True

    # 2. Missing / placeholder key fails cleanly in non-dry-run mode
    monkeypatch.setenv("ZHIPU_API_KEY", "dummy_zhipu_key")
    monkeypatch.setattr(
        "sys.argv",
        ["cli.py", "generate-image", "--provider", "zhipu", "--prompt", "needs real key"],
    )
    assert cli.main() == 1
    assert "ZHIPU_API_KEY" in capsys.readouterr().out

    # 3. Live mocked CLI call with --output and --normalize-1080p
    cli_secret = "zhipu_cli_live_secret_888"
    monkeypatch.setenv("ZHIPU_API_KEY", cli_secret)
    out_file = tmp_path / "cli_out" / "hero_1080p.png"
    png_bytes = _make_png_bytes(1472, 832)

    post_resp = MagicMock()
    post_resp.status_code = 200
    post_resp.json.return_value = {"data": [{"url": "https://cdn.example/cli_hero.png"}]}
    get_resp = MagicMock()
    get_resp.status_code = 200
    get_resp.content = png_bytes

    with (
        patch("core.cheap_video_providers.requests.post", return_value=post_resp),
        patch("core.cheap_video_providers.requests.get", return_value=get_resp),
    ):
        monkeypatch.setattr(
            "sys.argv",
            [
                "cli.py",
                "generate-image",
                "--provider",
                "zhipu",
                "--model",
                "glm-image",
                "--prompt",
                "two anime roommates debating in sunlit room",
                "--size",
                "1472x832",
                "--output",
                str(out_file),
                "--normalize-1080p",
                "--json",
            ],
        )
        assert cli.main() == 0
        out_live = capsys.readouterr().out
        assert cli_secret not in out_live
        parsed_live = json.loads(out_live)
        assert parsed_live["provider"] == "zhipu_image"
        assert parsed_live["model"] == "glm-image"
        assert parsed_live["output_path"] == str(out_file)
        assert parsed_live["normalized_1080p"] is True
        assert parsed_live["output_dimensions"] == [1920, 1080]
        assert parsed_live["estimated_cny"] == 0.10
        with Image.open(out_file) as im_cli:
            assert im_cli.size == (1920, 1080)

    # 4. Invalid size via CLI returns exit code 1 cleanly without leaking API key
    monkeypatch.setattr(
        "sys.argv",
        [
            "cli.py",
            "generate-image",
            "--provider",
            "zhipu",
            "--model",
            "glm-image",
            "--prompt",
            "bad size",
            "--size",
            "1920x1080",
        ],
    )
    assert cli.main() == 1
    err_out = capsys.readouterr().out
    assert "multiples of 32" in err_out
    assert cli_secret not in err_out


def _make_badged_png_bytes(width: int, height: int) -> bytes:
    """Builds a sky-blue PNG with a bright red synthetic bottom-right corner badge."""
    img = Image.new("RGB", (width, height), color=(120, 190, 240))
    px = img.load()
    assert px is not None
    x0 = int(round(1720 * width / 1920))
    y0 = int(round(986 * height / 1080))
    x1 = int(round(1916 * width / 1920))
    y1 = int(round(1076 * height / 1080))
    for y in range(y0 + 4, max(y0 + 5, y1 - 4)):
        for x in range(x0 + 4, max(x0 + 5, x1 - 4)):
            px[x, y] = (245, 30, 30)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    img.close()
    return buf.getvalue()


def test_generate_zhipu_image_cdn_download_retry_and_url_preservation(tmp_path: Path) -> None:
    secret_key = "zhipu_retry_secret_token_777"
    cdn_url = "https://maas-watermark-prod-new.cn-wlcb.ufileos.com/test_paid_image_001.png?sign=abc"
    png_bytes = _make_png_bytes(1472, 832)

    ok_post = MagicMock()
    ok_post.status_code = 200
    ok_post.json.return_value = {"data": [{"url": cdn_url}]}

    # 1. Transient SSLEOFError on attempts 1 & 2, succeeds on attempt 3 with exponential backoff.
    get_attempts: List[Dict[str, Any]] = []
    sleeps: List[float] = []

    def flaky_get(url: str, **kwargs: Any) -> MagicMock:
        get_attempts.append({"url": url, "kwargs": kwargs})
        if len(get_attempts) == 1:
            raise requests.exceptions.SSLError(ssl.SSLEOFError("EOF occurred in violation of protocol"))
        if len(get_attempts) == 2:
            raise ssl.SSLEOFError("EOF occurred in violation of protocol")
        resp = MagicMock()
        resp.status_code = 200
        resp.content = png_bytes
        return resp

    out_ok = tmp_path / "retry_recovered.png"
    with (
        patch("core.cheap_video_providers.requests.post", return_value=ok_post),
        patch("core.cheap_video_providers.requests.get", side_effect=flaky_get),
    ):
        res = generate_zhipu_image(
            api_key=secret_key,
            prompt="bright daylight classroom recovery test",
            output_path=out_ok,
            download_retries=3,
            download_backoff_sec=0.5,
            sleep_fn=sleeps.append,
        )

    assert len(get_attempts) == 3
    assert sleeps == [0.5, 1.0]
    assert all("headers" not in call["kwargs"] for call in get_attempts)
    assert res["status"] == "succeeded"
    assert res["image_url"] == cdn_url
    assert out_ok.exists()
    assert secret_key not in json.dumps(res, ensure_ascii=False)

    # 2. Persistent SSLEOFError across all 3 attempts MUST surface the CDN URL & scrub the API key.
    fail_sleeps: List[float] = []

    def always_eof(url: str, **kwargs: Any) -> MagicMock:
        raise requests.exceptions.SSLError(f"SSLEOFError while fetching with leaked={secret_key}")

    with (
        patch("core.cheap_video_providers.requests.post", return_value=ok_post),
        patch("core.cheap_video_providers.requests.get", side_effect=always_eof),
    ):
        with pytest.raises(RuntimeError) as exc_info:
            generate_zhipu_image(
                api_key=secret_key,
                prompt="persistent ssl failure test",
                output_path=tmp_path / "never_saved.png",
                download_retries=3,
                download_backoff_sec=0.25,
                sleep_fn=fail_sleeps.append,
            )

    err_msg = str(exc_info.value)
    assert fail_sleeps == [0.25, 0.5]
    assert "after 3 attempts" in err_msg
    assert cdn_url in err_msg
    assert secret_key not in err_msg
    assert "<REDACTED>" in err_msg

    # 3. Non-retryable HTTP 404 fails immediately without sleeping and still preserves CDN URL.
    no_sleep: List[float] = []
    not_found = MagicMock()
    not_found.status_code = 404
    not_found.text = "missing object"
    with (
        patch("core.cheap_video_providers.requests.post", return_value=ok_post),
        patch("core.cheap_video_providers.requests.get", return_value=not_found),
    ):
        with pytest.raises(RuntimeError) as err_404:
            generate_zhipu_image(
                api_key=secret_key,
                prompt="404 url preservation",
                output_path=tmp_path / "missing.png",
                sleep_fn=no_sleep.append,
            )
    assert no_sleep == []
    assert "download HTTP 404" in str(err_404.value)
    assert cdn_url in str(err_404.value)


def test_clean_corner_badge_cv2_and_pillow_fallback(tmp_path: Path) -> None:
    src_1080 = tmp_path / "badged_1080p.png"
    src_1080.write_bytes(_make_badged_png_bytes(1920, 1080))

    # 1. Default path (uses cv2.inpaint when OpenCV is installed, or Pillow fallback otherwise).
    out_cv2 = tmp_path / "cleaned_cv2.png"
    res_cv2 = clean_corner_badge(src_1080, out_cv2, preset="zhipu")
    assert res_cv2["region"] == [1720, 986, 1916, 1076]
    assert res_cv2["image_dimensions"] == [1920, 1080]
    assert res_cv2["method"] in {"cv2_inpaint", "pillow_border_patch"}
    with Image.open(out_cv2) as im_cv2:
        assert im_cv2.size == (1920, 1080)
        badge_center = im_cv2.getpixel((1818, 1030))
        untouched_px = im_cv2.getpixel((100, 100))
        assert isinstance(badge_center, tuple) and badge_center[2] > 200 and badge_center[0] < 160
        assert untouched_px == (120, 190, 240)

    # 2. Forced pure-Pillow border-patch fallback when cv2 is unavailable.
    out_pil = tmp_path / "cleaned_pillow.png"
    with patch("core.cheap_video_providers._import_cv2", return_value=None):
        res_pil = clean_corner_badge(src_1080, out_pil, preset="zhipu")
    assert res_pil["method"] == "pillow_border_patch"
    assert res_pil["region"] == [1720, 986, 1916, 1076]
    with Image.open(out_pil) as im_pil:
        assert im_pil.size == (1920, 1080)
        pil_center = im_pil.getpixel((1818, 1030))
        assert isinstance(pil_center, tuple) and pil_center[2] > 200 and pil_center[0] < 160

    # 3. Proportional scaling on native 1472x832 image + error guards.
    src_native = tmp_path / "badged_1472.png"
    src_native.write_bytes(_make_badged_png_bytes(1472, 832))
    out_native = tmp_path / "cleaned_1472.png"
    res_native = clean_corner_badge(src_native, out_native, preset="zhipu")
    assert res_native["image_dimensions"] == [1472, 832]
    rx0, ry0, rx1, ry1 = res_native["region"]
    assert 0 <= rx0 < rx1 <= 1472 and 0 <= ry0 < ry1 <= 832
    with Image.open(out_native) as im_nat:
        nat_center = im_nat.getpixel(((rx0 + rx1) // 2, (ry0 + ry1) // 2))
        assert isinstance(nat_center, tuple) and nat_center[2] > 200 and nat_center[0] < 160

    with pytest.raises(ValueError, match="Unsupported corner badge preset"):
        clean_corner_badge(src_1080, tmp_path / "bad.png", preset="unknown_vendor")
    with pytest.raises(FileNotFoundError):
        clean_corner_badge(tmp_path / "does_not_exist.png", tmp_path / "out.png")


def test_cli_generate_image_clean_badge_wiring(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _isolate_video_env(monkeypatch, tmp_path)
    monkeypatch.setattr(cli, "CONTENTFLOW_ROOT", tmp_path)

    # 1. --dry-run --clean-badge records clean_badge=True with ZERO HTTP calls.
    with (
        patch("core.cheap_video_providers.requests.post", side_effect=AssertionError("no POST in dry-run")),
        patch("core.cheap_video_providers.requests.get", side_effect=AssertionError("no GET in dry-run")),
    ):
        monkeypatch.setattr(
            "sys.argv",
            [
                "cli.py",
                "generate-image",
                "--prompt",
                "bright rooftop anchor",
                "--normalize-1080p",
                "--clean-badge",
                "--dry-run",
                "--json",
            ],
        )
        assert cli.main() == 0
        dry_payload = json.loads(capsys.readouterr().out)
        assert dry_payload["clean_badge"] is True
        assert dry_payload["badge_cleaned"] is False
        assert dry_payload["output_dimensions"] == [1920, 1080]

    # 2. Live mocked CLI run with --normalize-1080p --clean-badge erases bottom-right badge cleanly.
    cli_secret = "zhipu_badge_cli_secret_321"
    monkeypatch.setenv("ZHIPU_API_KEY", cli_secret)
    out_file = tmp_path / "clean_cli" / "hero_clean_1080p.png"
    badged_bytes = _make_badged_png_bytes(1472, 832)

    post_resp = MagicMock()
    post_resp.status_code = 200
    post_resp.json.return_value = {"data": [{"url": "https://maas-watermark-prod-new.cn-wlcb.ufileos.com/b.png"}]}
    get_resp = MagicMock()
    get_resp.status_code = 200
    get_resp.content = badged_bytes

    with (
        patch("core.cheap_video_providers.requests.post", return_value=post_resp),
        patch("core.cheap_video_providers.requests.get", return_value=get_resp),
    ):
        monkeypatch.setattr(
            "sys.argv",
            [
                "cli.py",
                "generate-image",
                "--provider",
                "zhipu",
                "--model",
                "glm-image",
                "--prompt",
                "sunlit metro station hero frame",
                "--size",
                "1472x832",
                "--output",
                str(out_file),
                "--normalize-1080p",
                "--clean-badge",
                "--json",
            ],
        )
        assert cli.main() == 0
        out_str = capsys.readouterr().out
        assert cli_secret not in out_str
        parsed = json.loads(out_str)
        assert parsed["normalized_1080p"] is True
        assert parsed["clean_badge"] is True
        assert parsed["badge_cleaned"] is True
        assert parsed["badge_region"] == [1720, 986, 1916, 1076]
        assert parsed["badge_clean_method"] in {"cv2_inpaint", "pillow_border_patch"}
        with Image.open(out_file) as im_out:
            assert im_out.size == (1920, 1080)
            px_badge = im_out.getpixel((1818, 1030))
            assert isinstance(px_badge, tuple) and px_badge[2] > 200 and px_badge[0] < 160
