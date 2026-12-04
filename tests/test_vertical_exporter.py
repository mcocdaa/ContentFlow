"""100% offline unit tests for `core/vertical_exporter.py` and `cli.py export-vertical`."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any, List

import numpy as np
import pytest
from PIL import Image

import cli
from core.vertical_exporter import (
    VERTICAL_HEIGHT,
    VERTICAL_WIDTH,
    VIDEO_SLOT_HEIGHT,
    VIDEO_SLOT_WIDTH,
    VIDEO_SLOT_Y,
    VerticalExportSpec,
    _strip_vote_clause_for_cta_body,
    _trim_at_clause,
    build_vertical_ffmpeg_command,
    build_vertical_spec_from_project,
    export_vertical_video,
    extract_vote_options,
    measure_canvas_metrics,
    render_vertical_background,
    split_headline_two_lines,
)


def _create_sample_project(tmp_path: Path, *, with_mp4: bool = True, with_decoy_vertical: bool = False) -> Path:
    proj = tmp_path / "099_demo_sci_fi_short"
    delivery = proj / "delivery"
    delivery.mkdir(parents=True)

    brief = {
        "project_id": "099_demo_sci_fi_short",
        "name": "【脑洞短片】如果睡眠时间能存入银行？我攒了300小时反向买下周一！",
        "tagline": "全球开启睡眠时间银行，熬夜党连夜破产，主角反手存满300小时买断周一假期！",
        "category": "动画 → 短片·手书",
        "description": "这是一个关于睡眠银行的原创短片测试简介。",
        "creative_spec": {
            "episode_hook": "睡眠变成货币？主角靠早睡早起攒出300小时买断周一",
        },
        "cover_spec": {
            "style": "vivid_scene",
            "headline": "睡眠变成货币？\n我存了300小时！\n反向买断周一",
            "badge": "脑洞新番 · 第1集",
            "tags": ["100%原创短片", "报你昨晚睡几小时"],
        },
        "deliverables": {
            "final_video": "delivery/DemoEp099_睡眠银行_final.mp4",
        },
    }
    (proj / "brief.json").write_text(json.dumps(brief, ensure_ascii=False, indent=2), encoding="utf-8")

    bili_md = """# 如果睡眠时间能存入银行？我攒了300小时反向买下周一！

* **主选分区**：动画 → 短片·手书 (tid=47)
* **主标题**：如果睡眠时间能存入银行？我攒了300小时反向买下周一！
* **简介**：
  全球开启睡眠时间银行，每少睡一小时就会倒扣信用分。
  主角坚持十点关机早睡，攒满 300 小时反手买断全员周一假期！

  【借物表 (Credits)】
  原创设定｜全剧本与动效均为测试示例原创内容。

  【AIGC 标识】依据 GB 45438-2025 声明：包含 AI 生成素材。
* **标签**：原创动画,脑洞,短片,60帧
* **置顶评论**：
  快算算你昨晚睡了几个小时 @测试用户 评论区报出你的真实时长！顺手扣字母投票下集剧情：A 买断周五下午、B 借给全班补觉、C 兑换永久早起体质！
"""
    (delivery / "bilibili.md").write_text(bili_md, encoding="utf-8")

    if with_mp4:
        (delivery / "DemoEp099_睡眠银行_final.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 512)
    if with_decoy_vertical:
        (delivery / "DemoEp099_睡眠银行_9x16.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 2048)

    return proj


def test_build_vertical_spec_from_project_derives_copy_and_votes(tmp_path: Path) -> None:
    proj = _create_sample_project(tmp_path, with_mp4=True, with_decoy_vertical=True)

    spec = build_vertical_spec_from_project(proj)

    assert spec.project_id == "099_demo_sci_fi_short"
    assert spec.input_video == proj / "delivery" / "DemoEp099_睡眠银行_final.mp4"
    assert spec.output_mp4 == proj / "delivery" / "DemoEp099_睡眠银行_9x16.mp4"
    assert spec.badge == "脑洞新番 · 第1集"
    assert spec.headline_lines == ("睡眠变成货币？", "我存了300小时！")
    assert "反向买断周一" in spec.subline
    assert "评论区" in spec.cta_title
    assert "@" not in spec.cta_body
    assert "买断周五下午" not in spec.cta_body
    assert spec.vote_lines == [
        "A 买断周五下午",
        "B 借给全班补觉",
        "C 兑换永久早起体质",
    ]


def test_build_vertical_spec_minimal_fallback_and_overrides(tmp_path: Path) -> None:
    proj = tmp_path / "101_minimal_project"
    proj.mkdir(parents=True)
    (proj / "brief.json").write_text(
        json.dumps(
            {
                "project_id": "101_minimal_project",
                "name": "【公开赛】凌晨三点的自动售货机为什么总多吐一罐冰可乐？真相太离谱",
                "tagline": "一罐多出来的冰可乐引发整栋楼连环反转！",
                "category": "动画 → 短片·手书",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    derived = build_vertical_spec_from_project(proj)
    assert derived.badge == "短片·手书"
    assert derived.headline_lines[0] and derived.headline_lines[1]
    assert "【公开赛】" not in derived.headline
    assert derived.subline
    assert derived.cta_title
    assert derived.cta_body
    assert len(derived.vote_lines) == 3

    custom_out = tmp_path / "custom" / "out_9x16.mp4"
    custom_sample = tmp_path / "custom" / "sample.png"
    overridden = build_vertical_spec_from_project(
        proj,
        badge="定制徽章",
        headline="自定义第一行\\n自定义第二行",
        subline="自定义副标题钩子",
        cta_title="自定义互动标题",
        cta_body="自定义互动正文说明",
        vote_lines="A 选项一|B 选项二|C 选项三",
        output_mp4=custom_out,
        sample_png=custom_sample,
    )
    assert overridden.badge == "定制徽章"
    assert overridden.headline_lines == ("自定义第一行", "自定义第二行")
    assert overridden.subline == "自定义副标题钩子"
    assert overridden.cta_title == "自定义互动标题"
    assert overridden.cta_body == "自定义互动正文说明"
    assert overridden.vote_lines == ["A 选项一", "B 选项二", "C 选项三"]
    assert overridden.output_mp4 == custom_out
    assert overridden.sample_png == custom_sample


def test_split_headline_and_extract_vote_options_edge_cases() -> None:
    assert split_headline_two_lines("第一行|第二行") == ("第一行", "第二行")
    assert split_headline_two_lines("短标题") == ("短标题", "")
    l1, l2 = split_headline_two_lines("为什么所有闹钟都在周一失效？全员提前一小时破防")
    assert l1.endswith("？")
    assert l2 == "全员提前一小时破防"

    # Must ignore normal ASCII words like AI/BGM when no A/B vote sequence exists.
    assert extract_vote_options("本片由 AI 动画生成并搭配免费 BGM 制作。") == []

    # Must parse compact CJK A/B/C without spaces as well as spaced A/B/C.
    compact = extract_vote_options("扣字母决定下一集：A宿舍节能篇、B图书馆静音篇、C天台反杀篇，高票开拍！")
    assert compact == ["A 宿舍节能篇", "B 图书馆静音篇", "C 天台反杀篇"]


def test_thousands_separator_commas_preserved_in_votes_and_clause_trimming() -> None:
    # 1. Thousands commas inside A, B, and C options must never truncate or break matching.
    cn_sep = extract_vote_options(
        "扣字母投票：A 存 1,280 年买断全球、B 兑换 ¥1,435 现金、C 反向做空 10,000,000 信用点！"
    )
    assert cn_sep == [
        "A 存 1,280 年买断全球",
        "B 兑换 ¥1,435 现金",
        "C 反向做空 10,000,000 信用点",
    ]

    ascii_sep = extract_vote_options("A 买下 1,280 年, B 提现 ¥1,435, C 锁仓 2,500 小时, 快来投票！")
    assert ascii_sep == [
        "A 买下 1,280 年",
        "B 提现 ¥1,435",
        "C 锁仓 2,500 小时",
    ]

    last_opt = extract_vote_options("投票：A 早睡、B 省电、C 攒满 1,280 年寿命！")
    assert last_opt == ["A 早睡", "B 省电", "C 攒满 1,280 年寿命"]

    # 2. _trim_at_clause must never split on thousands-separator commas (`(?<=\d),(?=\d)`).
    text_years = "全球时间银行上线后，首富一口气存下 1,280 年的寿命余额准备买断全城！"
    trimmed_years = _trim_at_clause(text_years, 24)
    assert not trimmed_years.endswith("1")
    assert "1," not in trimmed_years or "1,280" in trimmed_years

    # Even when max_chars lands right after `1,` in `1,280`, it must not cut at the thousands comma.
    trimmed_boundary = _trim_at_clause(text_years, 20)
    assert not trimmed_boundary.endswith("1")
    assert trimmed_boundary == "全球时间银行上线后，首富一口气存下"

    text_price = "全场物价暴跌之后，打工人掏出仅剩的 ¥1,435 居然反手买下整栋写字楼！"
    trimmed_price = _trim_at_clause(text_price, 25)
    assert not trimmed_price.endswith("¥1")

    # Regular ASCII clause commas (not between digits) still work normally.
    regular_comma = _trim_at_clause("全球时间银行上线, 熬夜党瞬间破产, 主角反手买断周一", 20)
    assert regular_comma == "全球时间银行上线, 熬夜党瞬间破产"

    # 3. split_headline_two_lines must not split inside ¥1,435.
    h1, h2 = split_headline_two_lines("打工人靠¥1,435反手买下整栋楼")
    assert not h1.endswith("¥1,")
    assert "¥1,435" in h1 or "¥1,435" in h2


def test_parenthesis_safe_cta_extraction_and_clause_trimming(tmp_path: Path) -> None:
    # 1. Balanced full-width （...！） before `顺手扣字母` must keep closing `）` cleanly.
    pin_fullwidth = (
        "测测你此刻的实时网速值多少身价？评论区报出你的真实数值"
        "（比如家里千兆直接变豪门，电梯 1KB/s 直接负资产！）"
        "顺手扣字母投票下集剧情：A 隧道断网反杀、B 校园限速危机、C 离线缓存满级！"
    )
    stripped_fw = _strip_vote_clause_for_cta_body(pin_fullwidth)
    assert stripped_fw.endswith("！）")
    assert stripped_fw.count("（") == stripped_fw.count("）") == 1
    assert "顺手扣字母" not in stripped_fw
    assert "隧道断网反杀" not in stripped_fw

    # 2. Balanced full-width （...） before `，同时扣` (both with and without extra words) must keep `）`.
    pin_tongshi_bare = (
        "评论区报出你的实测网速（如 500M=500W，1KB/s=负资产），同时扣 A 地铁无信号、B 校园断网、C 机房停电！"
    )
    stripped_bare = _strip_vote_clause_for_cta_body(pin_tongshi_bare)
    assert stripped_bare == "评论区报出你的实测网速（如 500M=500W，1KB/s=负资产）"
    assert "同时扣" not in stripped_bare

    # 3. Balanced ASCII (...) before `同时扣` must keep closing `)` cleanly.
    pin_ascii = (
        "评论区晒出你的最慢瞬间(比如宿舍 999ms, 地铁隧道直接无服务!)同时扣字母决定下集："
        "A 地铁反杀、B 图书馆静音、C 天台逆袭！"
    )
    stripped_ascii = _strip_vote_clause_for_cta_body(pin_ascii)
    assert stripped_ascii == "评论区晒出你的最慢瞬间(比如宿舍 999ms, 地铁隧道直接无服务!)"
    assert stripped_ascii.count("(") == stripped_ascii.count(")") == 1

    # 4. `_trim_at_clause` must NEVER split at `！`/`，` inside balanced （...） or (...) pairs.
    long_fw = (
        "评论区报出你的实时测速身价（比如家里千兆宽带直接变豪门，地铁地下二层 1KB/s 直接变负资产！）"
        "顺手扣字母投出你最想看的下一集高燃剧情吧！"
    )
    trimmed_fw = _trim_at_clause(long_fw, 58)
    assert trimmed_fw == "评论区报出你的实时测速身价（比如家里千兆宽带直接变豪门，地铁地下二层 1KB/s 直接变负资产！）"
    assert trimmed_fw.endswith("）")
    assert trimmed_fw.count("（") == trimmed_fw.count("）") == 1

    long_ascii = (
        "评论区报出你的实时测速身价(比如家里千兆宽带直接变豪门, 地铁地下二层 1KB/s 直接变负资产!)"
        "同时扣字母投出你最想看的下一集高燃剧情吧!"
    )
    trimmed_ascii = _trim_at_clause(long_ascii, 58)
    assert trimmed_ascii == "评论区报出你的实时测速身价(比如家里千兆宽带直接变豪门, 地铁地下二层 1KB/s 直接变负资产!)"
    assert trimmed_ascii.endswith(")")
    assert trimmed_ascii.count("(") == trimmed_ascii.count(")") == 1

    # 5. When `max_chars` falls strictly inside a balanced （...） pair, back out before `（`.
    mid_paren_text = (
        "评论区报出你最怕断网的场景（比如宿舍打团关键时刻突然999ms、地铁地下二层刷不出码、电梯里直接变无服务）"
    )
    trimmed_mid = _trim_at_clause(mid_paren_text, 40)
    assert trimmed_mid == "评论区报出你最怕断网的场景…"
    assert "（" not in trimmed_mid
    assert trimmed_mid.count("（") == trimmed_mid.count("）") == 0

    # 6. End-to-end `build_vertical_spec_from_project` with parenthetical A/B example before real vote list.
    proj = tmp_path / "102_paren_cta_demo"
    (proj / "delivery").mkdir(parents=True)
    (proj / "brief.json").write_text(
        json.dumps(
            {
                "project_id": "102_paren_cta_demo",
                "name": "如果睡眠能换算成身价？全员熬夜瞬间破产",
                "category": "动画 → 短片·手书",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (proj / "delivery" / "bilibili.md").write_text(
        "# 如果睡眠能换算成身价？全员熬夜瞬间破产\n\n"
        "* **主选分区**：动画 → 短片·手书 (tid=47)\n"
        "* **主标题**：如果睡眠能换算成身价？全员熬夜瞬间破产\n"
        "* **置顶评论**：\n"
        "  评论区报出你此刻的档位（比如 A 档早睡首富、B 档熬夜负资产！），同时扣字母决定第2集："
        "A 午休逆袭、B 通宵补觉、C 周末回血！\n",
        encoding="utf-8",
    )
    spec = build_vertical_spec_from_project(proj)
    assert spec.cta_body == "评论区报出你此刻的档位（比如 A 档早睡首富、B 档熬夜负资产！）"
    assert spec.cta_body.count("（") == spec.cta_body.count("）") == 1
    assert spec.vote_lines == ["A 午休逆袭", "B 通宵补觉", "C 周末回血"]


def test_render_vertical_background_bright_1080x1920_and_auto_fit(tmp_path: Path) -> None:
    proj = _create_sample_project(tmp_path, with_mp4=True)
    spec = build_vertical_spec_from_project(proj)

    out_png = tmp_path / "bg_standard.png"
    metrics = render_vertical_background(spec, out_png)

    assert out_png.exists()
    with Image.open(out_png) as img:
        assert img.size == (VERTICAL_WIDTH, VERTICAL_HEIGHT)
        rgb = np.asarray(img.convert("RGB"), dtype=np.uint8)

    assert metrics["width"] == 1080
    assert metrics["height"] == 1920
    assert metrics["dark_ratio"] < 0.20
    assert metrics["dark_ratio"] < 0.25
    assert metrics["mean_brightness"] >= 180.0
    assert metrics["non_blank"] is True
    assert metrics["video_slot"] == {
        "x": 0,
        "y": VIDEO_SLOT_Y,
        "width": VIDEO_SLOT_WIDTH,
        "height": VIDEO_SLOT_HEIGHT,
    }

    # Check header band, video slot band, and bottom CTA/vote band independently.
    header_luma = 0.299 * rgb[:560, :, 0] + 0.587 * rgb[:560, :, 1] + 0.114 * rgb[:560, :, 2]
    slot_max = rgb[580:1188, :, :].max(axis=-1)
    footer_luma = 0.299 * rgb[1210:1850, :, 0] + 0.587 * rgb[1210:1850, :, 1] + 0.114 * rgb[1210:1850, :, 2]
    assert float(header_luma.std()) > 10.0
    assert float((slot_max < 45).mean()) < 0.05
    assert float(footer_luma.std()) > 10.0

    # Stress-test extreme overlong copy to guarantee auto font-fit never crashes or darkens the canvas.
    stress_spec = VerticalExportSpec(
        project_id="stress",
        project_dir=tmp_path,
        input_video=tmp_path / "in.mp4",
        output_mp4=tmp_path / "out.mp4",
        badge="超长顶部徽章测试" * 6,
        headline=("超长标题第一行测试AutoFit1234567890" * 3) + "\n" + ("超长标题第二行测试ZeroClipping" * 3),
        subline="这是一个超级超级超级长的副标题测试用于验证自动缩放与省略号裁剪绝不溢出画布边界" * 2,
        cta_title="超级长的底部互动卡片标题用来验证单行自动缩放不越界" * 2,
        cta_body=(
            "超长不带空格TokenABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ "
            + "这是一段超长的底部引导互动文案用于测试多行自动换行与最大三行高度兜底裁切。" * 4
        ),
        vote_lines=[
            "A " + "超长选项一文案测试自动字号适配不越界" * 4,
            "B " + "超长选项二文案测试自动字号适配不越界" * 4,
            "C " + "超长选项三文案测试自动字号适配不越界" * 4,
            "D " + "第四条选项同样安全排布在底部区域内" * 3,
        ],
    )
    stress_png = tmp_path / "bg_stress.png"
    stress_metrics = render_vertical_background(stress_spec, stress_png)
    assert stress_png.exists()
    rechecked = measure_canvas_metrics(stress_png)
    assert rechecked["width"] == 1080
    assert rechecked["height"] == 1920
    assert stress_metrics["dark_ratio"] < 0.25
    assert stress_metrics["non_blank"] is True


def test_export_vertical_video_dry_run_skips_ffmpeg(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    proj = _create_sample_project(tmp_path, with_mp4=False)
    out_mp4 = tmp_path / "exports" / "demo_9x16.mp4"
    sample_png = tmp_path / "exports" / "demo_sample.png"

    def _forbid_subprocess(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("subprocess.run must NOT be invoked in dry_run mode")

    monkeypatch.setattr("core.vertical_exporter.subprocess.run", _forbid_subprocess)

    res = export_vertical_video(
        proj,
        output_mp4=out_mp4,
        sample_png=sample_png,
        sample_sec=3.5,
        dry_run=True,
    )

    assert res.dry_run is True
    assert res.executed is False
    assert res.background_png.exists()
    assert not out_mp4.exists()
    assert res.canvas_metrics["dark_ratio"] < 0.20

    cmd_str = " ".join(res.ffmpeg_command)
    assert "scale=1080:608:flags=lanczos" in cmd_str
    assert "overlay=0:580:shortest=1" in cmd_str
    assert "fps=60" in cmd_str
    assert "-r 60" in cmd_str
    assert "-pix_fmt yuv420p" in cmd_str
    assert "-color_primaries bt709" in cmd_str
    assert "-color_trc bt709" in cmd_str
    assert "-colorspace bt709" in cmd_str
    assert "-c:a aac" in cmd_str
    assert "-b:a 192k" in cmd_str
    assert "-movflags +faststart" in cmd_str
    assert str(out_mp4) == res.ffmpeg_command[-1]

    assert res.sample_command is not None
    sample_str = " ".join(res.sample_command)
    assert "-ss 3.500" in sample_str
    assert "-frames:v 1" in sample_str
    assert str(sample_png) == res.sample_command[-1]


def test_export_vertical_video_executes_ffmpeg_with_mocked_subprocess(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    proj = _create_sample_project(tmp_path, with_mp4=True)
    out_mp4 = tmp_path / "out" / "ep099_9x16.mp4"
    sample_png = tmp_path / "out" / "ep099_sample.png"
    recorded_cmds: List[List[str]] = []

    def _fake_run(cmd: List[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        recorded_cmds.append(list(cmd))
        return subprocess.CompletedProcess(cmd, returncode=0, stdout="", stderr="")

    monkeypatch.setattr("core.vertical_exporter.subprocess.run", _fake_run)

    res = export_vertical_video(
        proj,
        output_mp4=out_mp4,
        sample_png=sample_png,
        dry_run=False,
    )

    assert res.dry_run is False
    assert res.executed is True
    assert res.background_png.exists()
    assert len(recorded_cmds) == 2
    assert recorded_cmds[0] == res.ffmpeg_command
    assert recorded_cmds[1] == res.sample_command
    assert "scale=1080:608:flags=lanczos" in " ".join(recorded_cmds[0])
    assert "overlay=0:580:shortest=1" in " ".join(recorded_cmds[0])
    assert str(sample_png) in recorded_cmds[1]

    # Missing source video fails fast when dry_run=False.
    missing_proj = _create_sample_project(tmp_path / "missing_case", with_mp4=False)
    with pytest.raises(FileNotFoundError):
        export_vertical_video(missing_proj, dry_run=False)

    # Non-zero FFmpeg exit code raises RuntimeError.
    def _failing_run(cmd: List[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, returncode=1, stdout="", stderr="mock ffmpeg failure")

    monkeypatch.setattr("core.vertical_exporter.subprocess.run", _failing_run)
    with pytest.raises(RuntimeError, match="mock ffmpeg failure"):
        export_vertical_video(proj, output_mp4=tmp_path / "fail.mp4", dry_run=False)


def test_build_vertical_ffmpeg_command_requires_input_video(tmp_path: Path) -> None:
    spec = VerticalExportSpec(
        project_id="no_input",
        project_dir=tmp_path,
        input_video=None,
        output_mp4=tmp_path / "out.mp4",
        badge="测试",
        headline="行一\n行二",
        subline="副标题",
        cta_title="互动",
        cta_body="正文",
    )
    with pytest.raises(ValueError, match="input_video"):
        build_vertical_ffmpeg_command(spec, tmp_path / "bg.png")


def test_cli_export_vertical_parser_and_dry_run_json(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    proj = _create_sample_project(tmp_path, with_mp4=False)
    out_mp4 = tmp_path / "cli_out" / "vertical.mp4"
    sample_png = tmp_path / "cli_out" / "sample.png"

    def _forbid_subprocess(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("FFmpeg must not run during CLI --dry-run")

    monkeypatch.setattr("core.vertical_exporter.subprocess.run", _forbid_subprocess)

    parser = cli.build_parser()
    args = parser.parse_args(
        [
            "export-vertical",
            "--project",
            str(proj),
            "--output",
            str(out_mp4),
            "--sample-png",
            str(sample_png),
            "--badge",
            "CLI徽章",
            "--headline",
            "CLI钩子第一行|CLI钩子第二行",
            "--subline",
            "CLI副标题",
            "--cta-title",
            "CLI互动标题",
            "--cta-body",
            "CLI互动正文",
            "--vote-lines",
            "A 方案甲",
            "B 方案乙",
            "--dry-run",
            "--json",
        ]
    )
    assert args.command == "export-vertical"
    assert args.func is cli.cmd_export_vertical

    rc = args.func(args)
    assert rc == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["dry_run"] is True
    assert payload["executed"] is False
    assert Path(payload["background_png"]).exists()
    assert payload["output_mp4"] == str(out_mp4)
    assert payload["sample_png"] == str(sample_png)
    assert payload["canvas_metrics"]["width"] == 1080
    assert payload["canvas_metrics"]["height"] == 1920
    assert payload["canvas_metrics"]["dark_ratio"] < 0.25
    assert payload["spec"]["badge"] == "CLI徽章"
    assert payload["spec"]["headline_lines"] == ["CLI钩子第一行", "CLI钩子第二行"]
    assert payload["spec"]["subline"] == "CLI副标题"
    assert payload["spec"]["cta_title"] == "CLI互动标题"
    assert payload["spec"]["cta_body"] == "CLI互动正文"
    assert payload["spec"]["vote_lines"] == ["A 方案甲", "B 方案乙"]
    assert "scale=1080:608:flags=lanczos" in " ".join(payload["ffmpeg_command"])
    assert "overlay=0:580:shortest=1" in " ".join(payload["ffmpeg_command"])


def test_vertical_exporter_is_generic_with_zero_private_hardcodes() -> None:
    source = (Path(__file__).resolve().parent.parent / "core" / "vertical_exporter.py").read_text(encoding="utf-8")
    forbidden_private_tokens = (
        "大肥鱼",
        "弱音",
        "Gemini娘",
        "林渊",
        "陆明",
        "林舟",
        "零元修仙",
        "Ep040",
        "Ep039",
        "DedeUserID",
    )
    for token in forbidden_private_tokens:
        assert token not in source, f"Found hardcoded private token in core/vertical_exporter.py: {token}"
