"""Unit tests for ContentFlow core modules and CLI."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from PIL import Image

import cli
from core.asset_library import AssetLibrary
from core.html_formatter import _format_inline, markdown_to_wechat_html
from core.models import FactSheet
from core.video_api_router import VideoApiRouter


def test_html_formatter_escaped_inline_and_ordered_lists() -> None:
    md = (
        "# Heading <1>\n\n"
        "Paragraph with **<bold> & text** and `x < y & z > 0`.\n\n"
        "- Bullet one\n"
        "- Bullet two\n\n"
        "1. First ordered item\n"
        "2. Second ordered item\n"
    )
    html_out = markdown_to_wechat_html(md, theme_name="tech_blue", title="Custom <Title>")
    assert "Custom &lt;Title&gt;" in html_out
    assert "Heading &lt;1&gt;" in html_out
    assert "&lt;bold&gt; &amp; text" in html_out
    assert "x &lt; y &amp; z &gt; 0" in html_out
    assert "<ul " in html_out and "</ul>" in html_out
    assert "<ol " in html_out and "</ol>" in html_out
    assert "<li " in html_out
    # Ensure inline formatter escapes raw HTML tags
    inline = _format_inline("<script>alert(1)</script> **ok**", {"primary": "#000", "code_bg": "#eee"})
    assert "<script>" not in inline
    assert "&lt;script&gt;" in inline


def test_asset_library_crud_and_master_reference(tmp_path: Path) -> None:
    lib = AssetLibrary(root_dir=tmp_path)
    src_img = tmp_path / "sample.jpg"
    Image.new("RGB", (64, 64), color=(100, 150, 200)).save(src_img)

    item = lib.register_asset(
        src_path=src_img,
        asset_id="test_char_teaching",
        asset_type="image",
        category="character",
        character_id="test_char",
        emotion="teaching",
        tags=["pointer", "16:9"],
        project_id="001_demo",
    )
    assert item.id == "test_char_teaching"
    assert "001_demo" in item.used_in_projects

    found = lib.search_assets(character_id="test_char", emotion="teaching")
    assert len(found) == 1
    assert found[0].id == "test_char_teaching"

    ref = lib.get_character_master_reference("test_char")
    assert ref is not None and ref.exists()

    master = lib.set_character_master_reference("test_char", src_img)
    assert master.exists()
    assert lib.get_character_master_reference("test_char") == master


def test_video_api_router_does_not_autoselect_stubs(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for real_key in (
        "ARK_API_KEY",
        "ARK_PAYG_API_KEY",
        "KLING_API_KEY",
        "ZHIPU_API_KEY",
        "DASHSCOPE_API_KEY",
        "VIDU_API_KEY",
    ):
        monkeypatch.delenv(real_key, raising=False)
    monkeypatch.setenv("KLING_ACCESS_KEY", "dummy_kling_ak")
    monkeypatch.setenv("KLING_SECRET_KEY", "dummy_kling_sk")
    monkeypatch.setenv("MINIMAX_API_KEY", "dummy_minimax_key")

    router = VideoApiRouter()
    providers = router.get_available_providers()
    assert providers["volcengine_seedance"] is False
    assert providers["kling_ai"] is False
    assert providers["zhipu_cogvideo"] is False
    assert providers["dashscope_wan"] is False
    assert providers["vidu"] is False
    assert providers["minimax"] is False
    assert providers["local_simulator"] is True

    img = tmp_path / "anchor.jpg"
    Image.new("RGB", (64, 64), color=(20, 40, 60)).save(img)
    out_mp4 = tmp_path / "out.mp4"

    with patch.object(router, "_dispatch_simulator", return_value=out_mp4) as mock_sim:
        res = router.generate_video_from_image(
            image_path=img,
            prompt="test dance",
            provider="auto",
            output_path=out_mp4,
        )
        assert res == out_mp4
        mock_sim.assert_called_once()


def test_factsheet_and_active_cli_parser() -> None:
    facts = FactSheet.from_dict(
        {
            "project_id": "001_demo",
            "name": "DemoFlow",
            "tagline": "Fast content automation",
            "category": "AI Tools",
            "description": "End-to-end content suite",
            "pain_points": ["Slow manual editing"],
            "solutions": ["Automated rendering"],
            "key_features": [{"name": "Fast", "headline": "10x speed", "detail": "Uses native pipelines."}],
        }
    )
    assert facts.project_id == "001_demo"
    assert facts.name == "DemoFlow"
    assert len(facts.key_features) == 1

    parser = cli.build_parser()
    subparsers_action = next(a for a in parser._actions if isinstance(a.choices, dict))
    assert isinstance(subparsers_action.choices, dict)
    commands = set(subparsers_action.choices.keys())
    for expected in (
        "fetch-bgm",
        "generate-image",
        "design-cover",
        "assemble-episode",
        "quality-check",
        "export-vertical",
        "publish",
        "analytics",
        "benchmark",
        "breakout-radar",
        "sync-pins",
        "sync-collections",
        "evaluate-trials",
        "daily-ops",
        "auth",
        "human-score",
        "audio-router-status",
        "synthesize-speech",
        "video-router-status",
        "plan-production",
    ):
        assert expected in commands
    for removed in (
        "init-project",
        "init",
        "generate-copy",
        "generate-video",
        "run-all",
        "format-html",
        "figure-status",
        "figure-video",
        "list-assets",
        "reuse-asset",
        "serve",
    ):
        assert removed not in commands
