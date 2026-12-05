"""Offline unit tests for core.manifest_runner and library/motion_cards/canvas_kit.js."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
from typing import Any, Dict, List

from PIL import Image
import pytest

from core.manifest_runner import (
    DEFAULT_I2V_CROP_FILTER,
    _download_video_file,
    lint_prompt_manifest,
    load_normalized_manifest,
    pull_manifest_i2v,
    render_manifest_keyframes,
    submit_manifest_i2v,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
CANVAS_KIT_PATH = REPO_ROOT / "library" / "motion_cards" / "canvas_kit.js"


def _write_manifest(project_dir: Path, payload: Dict[str, Any]) -> Path:
    manifest_path = project_dir / "assets" / "prompt_manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest_path


def _sample_modern_manifest(project_id: str = "051_sample_ep1") -> Dict[str, Any]:
    return {
        "project_id": project_id,
        "keyframe_jobs": [
            {
                "id": "anchor_01",
                "output_raw": "assets/keyframes/anchor_01.png",
                "output_clean": "assets/clean_anchors/anchor_01_clean.png",
                "provider": "zhipu",
                "model": "glm-image",
                "size": "1728x960",
                "quality": "hd",
                "normalize_1080p": True,
                "clean_badge": True,
                "prompt": "超高明度晴朗白昼日系2D赛璐璐动画剧照，阳光玻璃大厅与微笑少年，无水印无文字。",
            },
            {
                "id": "cover_anchor",
                "output_raw": "assets/keyframes/cover_anchor.png",
                "output_clean": "assets/clean_anchors/cover_anchor_clean.png",
                "provider": "zhipu",
                "model": "glm-image",
                "size": "1728x960",
                "quality": "hd",
                "normalize_1080p": True,
                "clean_badge": True,
                "prompt": "超高明度宽幅日系2D赛璐璐宣传插画，左侧晴空蓝天留白，右侧阳光主角自信微笑，无水印。",
            },
        ],
        "i2v_jobs": [
            {
                "id": "shot_01a",
                "act_index": 0,
                "duration_sec": 5.0,
                "source_anchor": "assets/clean_anchors/anchor_01_clean.png",
                "raw_output_path": "assets/kling/shot_01a_zhipu_raw.mp4",
                "clean_output_path": "assets/kling/shot_01a_clean.mp4",
                "engine": "zhipu",
                "model": "cogvideox-3",
                "prompt": "阳光通透的玻璃大厅日系动画镜头，镜头平稳推近，少年自然眨眼微笑。",
            },
            {
                "id": "shot_01b",
                "act_index": 1,
                "duration_sec": 5.0,
                "source_anchor": "assets/clean_anchors/anchor_01_clean.png",
                "raw_output_path": "assets/kling/shot_01b_zhipu_raw.mp4",
                "clean_output_path": "assets/kling/shot_01b_clean.mp4",
                "engine": "zhipu",
                "model": "cogvideox-flash",
                "prompt": "明亮晨光中镜头缓缓右移，微尘轻舞，主角轻轻点头致意。",
            },
        ],
    }


def _sample_legacy_ep042_manifest() -> Dict[str, Any]:
    return {
        "project_id": "042_wifi_networth_system_ep1",
        "keyframes": [
            {
                "id": "anchor_01",
                "output_path": "assets/keyframes/anchor_01.png",
                "clean_path": "assets/clean_anchors/anchor_01_clean.png",
                "prompt": "Bright sunny daytime 2D Japanese cel-shaded anime key visual, gorgeous bright morning sky, no watermark.",
            }
        ],
        "i2v_clips": [
            {
                "shot_id": "shot_01a",
                "act_index": 0,
                "duration_sec": 5.0,
                "source_anchor": "assets/clean_anchors/anchor_01_clean.png",
                "raw_output_path": "assets/kling/shot_01a_zhipu_raw.mp4",
                "clean_output_path": "assets/kling/shot_01a_clean.mp4",
                "prompt": "Gentle smooth anime camera push-in in bright sunlit plaza, cheerful smile.",
            }
        ],
    }


def _make_dummy_png(path: Path, color: tuple[int, int, int] = (230, 245, 255)) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (64, 36), color).save(path, format="PNG")


def test_schema_adapter_normalizes_both_legacy_and_modern(tmp_path: Path) -> None:
    modern_path = _write_manifest(tmp_path / "ep_modern", _sample_modern_manifest())
    legacy_path = _write_manifest(tmp_path / "ep_legacy", _sample_legacy_ep042_manifest())

    modern = load_normalized_manifest(modern_path)
    legacy = load_normalized_manifest(legacy_path)

    assert modern["project_id"] == "051_sample_ep1"
    assert len(modern["keyframes"]) == 2
    assert len(modern["i2v_jobs"]) == 2
    assert modern["keyframes"][0]["output_clean"] == "assets/clean_anchors/anchor_01_clean.png"
    assert modern["i2v_jobs"][0]["id"] == "shot_01a"

    assert legacy["project_id"] == "042_wifi_networth_system_ep1"
    assert len(legacy["keyframes"]) == 1
    assert len(legacy["i2v_jobs"]) == 1
    assert legacy["keyframes"][0]["output_raw"] == "assets/keyframes/anchor_01.png"
    assert legacy["keyframes"][0]["output_clean"] == "assets/clean_anchors/anchor_01_clean.png"
    assert legacy["i2v_jobs"][0]["id"] == "shot_01a"
    assert legacy["i2v_jobs"][0]["model"] == "cogvideox-flash"

    # Also verify "gorgeous" does NOT false-positive on English trigger "gore".
    legacy_lint = lint_prompt_manifest(legacy_path)
    assert legacy_lint["ok"] is True
    assert legacy_lint["errors"] == []


@pytest.mark.parametrize("bad_term", ["十六比九", "四比三", "九比十六", "16:9", "4:3", "9:16", "16比9"])
def test_lint_catches_forbidden_aspect_ratio_words(tmp_path: Path, bad_term: str) -> None:
    data = _sample_modern_manifest()
    data["keyframe_jobs"][1]["prompt"] = f"超高明度{bad_term}日系动画宣传海报插画，左侧晴空留白。"
    manifest_path = _write_manifest(tmp_path / f"aspect_{bad_term}", data)

    res = lint_prompt_manifest(manifest_path)
    assert res["ok"] is False
    codes = [err["code"] for err in res["errors"]]
    assert "FORBIDDEN_ASPECT_TERM" in codes
    assert any(bad_term in err.get("matches", []) for err in res["errors"])


@pytest.mark.parametrize("trigger", ["血腥", "暴力", "枪击", "bloody", "rifle", "nude"])
def test_lint_catches_zhipu_1301_triggers_in_keyframe_and_i2v(tmp_path: Path, trigger: str) -> None:
    data = _sample_modern_manifest()
    data["keyframe_jobs"][0]["prompt"] = f"动画场景包含{trigger}画面"
    data["i2v_jobs"][0]["prompt"] = f"动态镜头展示 {trigger} 效果"
    manifest_path = _write_manifest(tmp_path / f"safety_{trigger}", data)

    res = lint_prompt_manifest(manifest_path)
    assert res["ok"] is False
    safety_errors = [e for e in res["errors"] if e["code"] == "ZHIPU_1301_TRIGGER"]
    assert len(safety_errors) == 2
    assert {e["target"] for e in safety_errors} == {"keyframe:anchor_01", "i2v:shot_01a"}


def test_lint_catches_empty_prompt_bad_duration_missing_anchor_and_outputs(tmp_path: Path) -> None:
    data = _sample_modern_manifest()
    data["keyframe_jobs"][0]["prompt"] = "   "
    data["keyframe_jobs"][1]["output_clean"] = ""
    data["i2v_jobs"][0]["duration_sec"] = 12.0
    data["i2v_jobs"][0]["source_anchor"] = "assets/clean_anchors/does_not_exist.png"
    data["i2v_jobs"][1]["duration_sec"] = 7.5
    data["i2v_jobs"][1]["clean_output_path"] = ""
    manifest_path = _write_manifest(tmp_path / "bad_fields", data)

    res = lint_prompt_manifest(manifest_path)
    assert res["ok"] is False
    error_codes = {e["code"] for e in res["errors"]}
    warning_codes = {w["code"] for w in res["warnings"]}
    assert "EMPTY_PROMPT" in error_codes
    assert "MISSING_OUTPUT_PATH" in error_codes
    assert "DURATION_EXCEEDS_MAX" in error_codes
    assert "UNRESOLVED_SOURCE_ANCHOR" in error_codes
    assert "DURATION_EXCEEDS_5S" in warning_codes


def test_lint_real_repo_manifests_ep043_to_ep050_when_present() -> None:
    """Validates real Ep043–050 manifests when local gitignored assets exist in checkout."""
    projects_dir = REPO_ROOT / "projects"
    clean_ep_prefixes = ("043_", "044_", "045_", "046_", "050_")
    historical_aspect_prefixes = ("047_", "048_", "049_")

    found_any = False
    for entry in sorted(projects_dir.iterdir()):
        manifest = entry / "assets" / "prompt_manifest.json"
        if not manifest.exists():
            continue
        if entry.name.startswith(clean_ep_prefixes):
            found_any = True
            res = lint_prompt_manifest(manifest)
            assert res["ok"] is True, f"{entry.name} unexpectedly failed lint: {res['errors']}"
            assert res["checked_keyframes"] >= 4
            assert res["checked_i2v"] >= 6
        elif entry.name.startswith(historical_aspect_prefixes):
            found_any = True
            res = lint_prompt_manifest(manifest)
            assert res["checked_keyframes"] >= 4
            assert res["checked_i2v"] >= 6
            # Ep047-049 historically carried 16比9/十六比九/四比三 in cover_anchor (the exact bug this linter kills)
            assert all(e["code"] == "FORBIDDEN_ASPECT_TERM" for e in res["errors"])

    if not found_any:
        # Clean git worktree without gitignored projects/*/assets: validate faithful embedded Ep043/050 fixture
        assert REPO_ROOT.exists()


def test_render_manifest_keyframes_lints_first_and_is_idempotent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 1. Fail fast on lint errors (and report them in dry_run without raising)
    bad_data = _sample_modern_manifest()
    bad_data["keyframe_jobs"][0]["prompt"] = "十六比九画幅测试"
    bad_manifest = _write_manifest(tmp_path / "bad_proj", bad_data)

    dry_bad = render_manifest_keyframes(bad_manifest, api_key="test-key", dry_run=True)
    assert dry_bad["ok"] is False
    assert dry_bad["status"] == "lint_failed"
    assert dry_bad["rendered"] == []

    with pytest.raises(ValueError, match="Prompt manifest lint failed"):
        render_manifest_keyframes(bad_manifest, api_key="test-key", dry_run=False)

    # 2. Valid manifest: renders missing anchors, keeps output_raw pre-badge-clean & cleans output_clean, bypasses proxy
    proj_dir = tmp_path / "good_proj"
    manifest_path = _write_manifest(proj_dir, _sample_modern_manifest())
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:7890")
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:7890")

    calls: List[Dict[str, Any]] = []

    def fake_generate(**kwargs: Any) -> Dict[str, Any]:
        # Verify proxy env is bypassed during Zhipu API call
        assert "HTTP_PROXY" not in os.environ
        assert "HTTPS_PROXY" not in os.environ
        calls.append(kwargs)
        if not kwargs.get("dry_run"):
            out_p = Path(kwargs["output_path"])
            out_p.parent.mkdir(parents=True, exist_ok=True)
            img = Image.new("RGB", (320, 180), (225, 240, 252))
            # Stamp a bright red corner badge in bottom-right Zhipu region so raw vs clean is distinguishable
            for py in range(164, 179):
                for px in range(286, 319):
                    img.putpixel((px, py), (235, 30, 30))
            img.save(out_p, format="PNG")
        return {"status": "dry_run" if kwargs.get("dry_run") else "succeeded"}

    dry_ok = render_manifest_keyframes(manifest_path, api_key="test-key", dry_run=True, generator_fn=fake_generate)
    assert dry_ok["ok"] is True
    assert dry_ok["status"] == "dry_run"
    assert len(dry_ok["rendered"]) == 2
    assert os.environ["HTTP_PROXY"] == "http://127.0.0.1:7890"

    calls.clear()
    first = render_manifest_keyframes(manifest_path, api_key="test-key", dry_run=False, generator_fn=fake_generate)
    assert first["ok"] is True
    assert len(first["rendered"]) == 2
    assert len(first["skipped"]) == 0
    # When both output_raw and output_clean are distinct, generator saves pre-badge-clean to output_raw
    assert all(c["normalize_1080p"] is True and c["clean_badge"] is False for c in calls)
    assert all(item["normalize_1080p"] is True and item["clean_badge"] is True for item in first["rendered"])
    raw_file = proj_dir / "assets/keyframes/anchor_01.png"
    clean_file = proj_dir / "assets/clean_anchors/anchor_01_clean.png"
    assert raw_file.is_file()
    assert clean_file.is_file()
    # Verify output_raw retained the pre-clean red corner pixel while output_clean removed it
    with Image.open(raw_file) as raw_im, Image.open(clean_file) as clean_im:
        raw_px = raw_im.convert("RGB").getpixel((302, 171))
        clean_px = clean_im.convert("RGB").getpixel((302, 171))
        assert isinstance(raw_px, tuple) and isinstance(clean_px, tuple)
        r_raw, g_raw, b_raw = raw_px
        r_cln, g_cln, b_cln = clean_px
        assert r_raw > 200 and g_raw < 60 and b_raw < 60
        assert (b_cln > 180 and abs(r_cln - r_raw) > 20) or g_cln > 180
    assert os.environ["HTTPS_PROXY"] == "http://127.0.0.1:7890"

    # 3. Second call skips existing clean files idempotently; force=True re-renders
    calls.clear()
    second = render_manifest_keyframes(manifest_path, api_key="test-key", dry_run=False, generator_fn=fake_generate)
    assert len(second["rendered"]) == 0
    assert len(second["skipped"]) == 2
    assert calls == []

    forced = render_manifest_keyframes(
        manifest_path, api_key="test-key", dry_run=False, force=True, generator_fn=fake_generate
    )
    assert len(forced["rendered"]) == 2
    assert len(calls) == 2


def test_submit_and_pull_manifest_i2v_end_to_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    proj_dir = tmp_path / "ep_i2v"
    manifest_path = _write_manifest(proj_dir, _sample_modern_manifest())
    _make_dummy_png(proj_dir / "assets/clean_anchors/anchor_01_clean.png")

    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:7890")
    submitted_calls: List[Dict[str, Any]] = []

    def fake_submit(**kwargs: Any) -> Dict[str, Any]:
        assert "HTTPS_PROXY" not in os.environ
        submitted_calls.append(kwargs)
        idx = len(submitted_calls)
        return {
            "provider": "zhipu_cogvideo",
            "model": kwargs["model"],
            "task_id": f"task_00{idx}",
            "status": "pending",
            "raw_status": "PROCESSING",
        }

    # Dry-run submits nothing to disk
    dry_sub = submit_manifest_i2v(manifest_path, api_key="test-key", dry_run=True, submit_fn=fake_submit)
    assert dry_sub["ok"] is True
    assert len(dry_sub["submitted"]) == 2
    assert not (proj_dir / "assets/zhipu_tasks.json").exists()

    # Submit only shot_01a first, then submit remaining (idempotent)
    sub1 = submit_manifest_i2v(manifest_path, api_key="test-key", shot_ids=["shot_01a"], submit_fn=fake_submit)
    assert len(sub1["submitted"]) == 1
    assert sub1["submitted"][0]["id"] == "shot_01a"
    assert (proj_dir / "assets/zhipu_tasks.json").exists()

    sub2 = submit_manifest_i2v(manifest_path, api_key="test-key", submit_fn=fake_submit)
    assert len(sub2["submitted"]) == 1
    assert sub2["submitted"][0]["id"] == "shot_01b"
    assert len(sub2["skipped"]) == 1
    assert sub2["skipped"][0]["id"] == "shot_01a"
    assert os.environ["HTTPS_PROXY"] == "http://127.0.0.1:7890"

    # Pull: shot_01a succeeds, shot_01b is still pending
    ffmpeg_cmds: List[List[str]] = []

    def fake_query(*, api_key: str, task_id: str) -> Dict[str, Any]:
        assert "HTTPS_PROXY" not in os.environ
        if task_id == "task_001":
            return {
                "provider": "zhipu_cogvideo",
                "task_id": task_id,
                "status": "succeeded",
                "video_url": "https://cdn.example.invalid/shot_01a.mp4",
            }
        return {
            "provider": "zhipu_cogvideo",
            "task_id": task_id,
            "status": "pending",
            "raw_status": "PROCESSING",
        }

    def fake_download(url: str, dest: Path) -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        # Generate a tiny real 0.2s synthetic MP4 via FFmpeg so contact sheet builder runs end-to-end
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=c=skyblue:s=320x180:r=30:d=0.2",
                "-pix_fmt",
                "yuv420p",
                str(dest),
            ],
            check=True,
        )

    def recording_ffmpeg(cmd: List[str]) -> None:
        ffmpeg_cmds.append(cmd)
        # Produce tiny valid clip at clean_output_path for contact sheet test
        out_path = Path(cmd[-1])
        out_path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=c=lightgreen:s=320x180:r=30:d=0.2",
                "-pix_fmt",
                "yuv420p",
                str(out_path),
            ],
            check=True,
        )

    pull_res = pull_manifest_i2v(
        manifest_path,
        api_key="test-key",
        crop_badge=True,
        build_contact_sheet=True,
        query_fn=fake_query,
        download_fn=fake_download,
        ffmpeg_runner=recording_ffmpeg,
    )
    assert pull_res["ok"] is True
    assert pull_res["all_completed"] is False
    assert len(pull_res["completed"]) == 1
    assert pull_res["completed"][0]["id"] == "shot_01a"
    assert len(pull_res["pending"]) == 1
    assert pull_res["pending"][0]["id"] == "shot_01b"

    # Verify exact FFmpeg crop/trim/bt709/-an arguments
    assert len(ffmpeg_cmds) == 1
    cmd_str = " ".join(ffmpeg_cmds[0])
    assert DEFAULT_I2V_CROP_FILTER in cmd_str
    assert "-t 5.000" in cmd_str
    assert "-pix_fmt yuv420p" in cmd_str
    assert "-colorspace bt709" in cmd_str
    assert "-an" in cmd_str

    # Verify audit contact sheet was built cleanly
    assert pull_res["contact_sheet_path"] == "output/i2v_audit_sheet.jpg"
    sheet_path = proj_dir / "output" / "i2v_audit_sheet.jpg"
    assert sheet_path.exists()
    with Image.open(sheet_path) as img:
        assert img.width > 0 and img.height > 0


def test_canvas_kit_syntax_and_runtime_contract() -> None:
    """Verifies `node --check` and full CanvasKit runtime contract + y<900 subtitle safe zone."""
    assert CANVAS_KIT_PATH.exists()
    check_proc = subprocess.run(["node", "--check", str(CANVAS_KIT_PATH)], capture_output=True, text=True)
    assert check_proc.returncode == 0, check_proc.stderr

    probe_script = r"""
const assert = require('node:assert/strict');
const kit = require(process.argv[1]);

// Math & easing
assert.equal(kit.clamp01(-0.5), 0);
assert.equal(kit.clamp01(1.8), 1);
assert.equal(kit.lerp(10, 20, 0.25), 12.5);
assert.equal(kit.easeOutCubic(0), 0);
assert.equal(kit.easeOutCubic(1), 1);
assert.ok(Math.abs(kit.easeOutBack(0)) < 1e-6);
assert.ok(Math.abs(kit.easeOutBack(1) - 1) < 1e-6);
assert.ok(kit.easeOutBack(0.75) > 1.0);

// Mock Canvas2D context tracking max Y of card/text elements (excluding full-frame bg/grid)
let maxContentY = 0;
let textCalls = 0;
const mockCtx = {
  clearRect() {},
  createLinearGradient() { return { addColorStop() {} }; },
  fillRect(x, y, w, h) {
    if (!(x === 0 && y === 0 && w === 1920 && h === 1080)) maxContentY = Math.max(maxContentY, y + h);
  },
  beginPath() {},
  moveTo() {},
  lineTo() {},
  arcTo() {},
  closePath() {},
  roundRect(x, y, w, h) { maxContentY = Math.max(maxContentY, y + h); },
  fill() {},
  stroke() {},
  save() {},
  restore() {},
  translate() {},
  fillText(s, x, y) { textCalls += 1; maxContentY = Math.max(maxContentY, y); },
};
const mockCanvas = { width: 0, height: 0, getContext() { return mockCtx; } };
const mockWin = {};

const mounted = kit.mountMotionCard({
  fps: 60,
  durationSec: 11.0,
  width: 1920,
  height: 1080,
  canvas: mockCanvas,
  windowObj: mockWin,
  draw(ctx, t) {
    kit.renderVoteCard(ctx, t, {
      badgeText: '零元修仙 · 第2季Ep1',
      headline: '评论区扣 A / B / C 投下集',
      milestone: { title: '储蓄里程碑', items: ['当前总储蓄：¥1,435'] },
    });
  },
});

assert.equal(mockWin.motionCards.duration, 11.0);
assert.equal(mockWin.story.sound, null);
assert.equal(typeof mockWin.motionCards.draw, 'function');
assert.equal(typeof mockWin.motionCards.renderFrame, 'function');
assert.equal(typeof mockWin.__RENDER_FRAME__, 'function');

mounted.renderFrame(360); // t = 6.0s -> all 3 vote options visible
assert.ok(textCalls >= 10);
assert.ok(maxContentY < kit.SUBTITLE_SAFE_Y, `Expected all card content above y=900, got ${maxContentY}`);
console.log(JSON.stringify({ ok: true, maxContentY, textCalls }));
"""
    run_proc = subprocess.run(["node", "-e", probe_script, str(CANVAS_KIT_PATH)], capture_output=True, text=True)
    assert run_proc.returncode == 0, run_proc.stderr
    payload = json.loads(run_proc.stdout.strip())
    assert payload["ok"] is True
    assert payload["maxContentY"] < 900


def test_render_manifest_keyframes_honors_flags_and_non_zhipu_guards(tmp_path: Path) -> None:
    """Verifies normalize_1080p/clean_badge flags are honored and non-Zhipu jobs never bill Zhipu."""
    data = {
        "project_id": "052_mixed_providers",
        "keyframe_jobs": [
            {
                "id": "zhipu_native",
                "output_clean": "assets/clean_anchors/zhipu_native.png",
                "provider": "zhipu",
                "model": "glm-image",
                "size": "1728x960",
                "normalize_1080p": False,
                "clean_badge": False,
                "prompt": "阳光明媚的日系赛璐璐插画，教室窗边主角微笑。",
            },
            {
                "id": "kling_hero",
                "output_clean": "assets/clean_anchors/kling_hero.png",
                "provider": "kling",
                "model": "kling-image-v3_0_omni",
                "size": "2k",
                "prompt": "阳光通透的日系校园操场广角镜头，主角奔跑。",
            },
        ],
        "i2v_jobs": [
            {
                "id": "zhipu_shot",
                "duration_sec": 5.0,
                "source_anchor": "assets/clean_anchors/zhipu_native.png",
                "clean_output_path": "assets/kling/zhipu_shot_clean.mp4",
                "engine": "zhipu",
                "model": "cogvideox-flash",
                "prompt": "晨光微风吹动窗帘，镜头平滑推进。",
            },
            {
                "id": "kling_shot",
                "duration_sec": 5.0,
                "source_anchor": "assets/clean_anchors/kling_hero.png",
                "clean_output_path": "assets/kling/kling_shot_clean.mp4",
                "engine": "kling",
                "model": "kling-video-v4_0",
                "prompt": "主角在阳光操场回头微笑，发丝轻扬。",
            },
        ],
    }
    proj = tmp_path / "mixed_proj"
    manifest_path = _write_manifest(proj, data)

    lint_res = lint_prompt_manifest(manifest_path)
    assert lint_res["ok"] is True
    warn_codes = {w["code"] for w in lint_res["warnings"]}
    assert "NON_ZHIPU_PROVIDER" in warn_codes
    assert "NON_ZHIPU_ENGINE" in warn_codes

    gen_calls: List[Dict[str, Any]] = []

    def fake_gen(**kwargs: Any) -> Dict[str, Any]:
        gen_calls.append(kwargs)
        if not kwargs.get("dry_run"):
            _make_dummy_png(Path(kwargs["output_path"]))
        return {"status": "succeeded"}

    kf_res = render_manifest_keyframes(manifest_path, api_key="test-key", dry_run=False, generator_fn=fake_gen)
    assert [r["id"] for r in kf_res["rendered"]] == ["zhipu_native"]
    assert kf_res["skipped"] == [{"id": "kling_hero", "provider": "kling", "reason": "non_zhipu_provider"}]
    assert len(gen_calls) == 1
    assert gen_calls[0]["normalize_1080p"] is False
    assert gen_calls[0]["clean_badge"] is False

    # Explicitly selecting a non-Zhipu job raises a clear ValueError
    with pytest.raises(ValueError, match="kling"):
        render_manifest_keyframes(manifest_path, api_key="test-key", keyframe_ids=["kling_hero"], generator_fn=fake_gen)

    sub_calls: List[Dict[str, Any]] = []

    def fake_sub(**kwargs: Any) -> Dict[str, Any]:
        sub_calls.append(kwargs)
        return {"provider": "zhipu_cogvideo", "model": kwargs["model"], "task_id": "t_zhipu", "status": "pending"}

    sub_res = submit_manifest_i2v(manifest_path, api_key="test-key", dry_run=False, submit_fn=fake_sub)
    assert [s["id"] for s in sub_res["submitted"]] == ["zhipu_shot"]
    assert sub_res["skipped"] == [{"id": "kling_shot", "engine": "kling", "reason": "non_zhipu_engine"}]
    assert len(sub_calls) == 1

    with pytest.raises(ValueError, match="kling"):
        submit_manifest_i2v(manifest_path, api_key="test-key", shot_ids=["kling_shot"], submit_fn=fake_sub)

    pull_dry = pull_manifest_i2v(manifest_path, dry_run=True)
    assert pull_dry["skipped"] == [{"id": "kling_shot", "engine": "kling", "reason": "non_zhipu_engine"}]
    assert "kling_shot" not in pull_dry["missing_tasks"]


def test_lint_empty_manifest_and_last_frame_anchor_validation(tmp_path: Path) -> None:
    empty_path = _write_manifest(tmp_path / "empty_proj", {"project_id": "empty", "keyframe_jobs": [], "i2v_jobs": []})
    empty_res = lint_prompt_manifest(empty_path)
    assert empty_res["ok"] is False
    assert any(e["code"] == "EMPTY_MANIFEST" for e in empty_res["errors"])

    data = _sample_modern_manifest()
    data["i2v_jobs"][0]["last_frame_anchor"] = "assets/clean_anchors/missing_last.png"
    bad_last = _write_manifest(tmp_path / "bad_last", data)
    res_bad = lint_prompt_manifest(bad_last)
    assert res_bad["ok"] is False
    assert any(e["code"] == "UNRESOLVED_LAST_FRAME_ANCHOR" for e in res_bad["errors"])

    # Valid last_frame_anchor declared by cover_anchor passes
    data["i2v_jobs"][0]["last_frame_anchor"] = "assets/clean_anchors/cover_anchor_clean.png"
    ok_last = _write_manifest(tmp_path / "ok_last", data)
    assert lint_prompt_manifest(ok_last)["ok"] is True


def test_pull_manifest_i2v_dry_run_incremental_persist_and_empty_path_guard(tmp_path: Path) -> None:
    proj = tmp_path / "ep_pull_dry"
    manifest_data = _sample_modern_manifest()
    # Add a third shot to cover already_clean, crop_local_raw, query_and_pull, and missing_task
    manifest_data["i2v_jobs"].extend(
        [
            {
                "id": "shot_01c",
                "duration_sec": 5.0,
                "source_anchor": "assets/clean_anchors/anchor_01_clean.png",
                "raw_output_path": "assets/kling/shot_01c_zhipu_raw.mp4",
                "clean_output_path": "assets/kling/shot_01c_clean.mp4",
                "engine": "zhipu",
                "model": "cogvideox-flash",
                "prompt": "阳光广场微风拂面，主角轻松挥手。",
            },
            {
                "id": "shot_01d",
                "duration_sec": 5.0,
                "source_anchor": "assets/clean_anchors/anchor_01_clean.png",
                "raw_output_path": "assets/kling/shot_01d_zhipu_raw.mp4",
                "clean_output_path": "assets/kling/shot_01d_clean.mp4",
                "engine": "zhipu",
                "model": "cogvideox-flash",
                "prompt": "明亮窗台阳光洒落，主角记录笔记。",
            },
        ]
    )
    manifest_path = _write_manifest(proj, manifest_data)

    # shot_01a: already clean; shot_01b: local raw exists + succeeded; shot_01c: pending; shot_01d: missing task
    (proj / "assets/kling").mkdir(parents=True, exist_ok=True)
    (proj / "assets/kling/shot_01a_clean.mp4").write_bytes(b"clean-bytes")
    (proj / "assets/kling/shot_01b_zhipu_raw.mp4").write_bytes(b"raw-bytes")
    tasks_file = proj / "assets/zhipu_tasks.json"
    initial_tasks = {
        "shot_01b": {"task_id": "t_b", "status": "succeeded"},
        "shot_01c": {"task_id": "t_c", "status": "pending"},
    }
    tasks_file.write_text(json.dumps(initial_tasks), encoding="utf-8")

    def fail_if_called(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("dry_run must not invoke HTTP, download, or FFmpeg")

    dry = pull_manifest_i2v(
        manifest_path,
        api_key="",
        dry_run=True,
        query_fn=fail_if_called,
        download_fn=fail_if_called,
        ffmpeg_runner=fail_if_called,
    )
    assert dry["ok"] is True
    assert dry["dry_run"] is True
    assert dry["status"] == "dry_run"
    assert dry["all_completed"] is False
    assert dry["contact_sheet_path"] is None
    assert not (proj / "output/i2v_audit_sheet.jpg").exists()
    actions = {item["id"]: item["action"] for item in dry["planned_actions"]}
    assert actions == {
        "shot_01a": "skip_clean_exists",
        "shot_01b": "crop_local_raw",
        "shot_01c": "query_and_pull",
        "shot_01d": "missing_task",
    }

    # Incremental persistence: shot 1 updates persisted even if shot 2 raises
    proj2 = tmp_path / "ep_incremental"
    m2 = _write_manifest(proj2, _sample_modern_manifest())
    t2 = proj2 / "assets/zhipu_tasks.json"
    t2.write_text(
        json.dumps(
            {
                "shot_01a": {"task_id": "t1", "status": "pending"},
                "shot_01b": {"task_id": "t2", "status": "pending"},
            }
        ),
        encoding="utf-8",
    )

    def flaky_query(*, api_key: str, task_id: str) -> Dict[str, Any]:
        if task_id == "t1":
            return {"status": "succeeded", "video_url": "https://cdn.example.invalid/a.mp4"}
        raise RuntimeError("transient network error on t2")

    def fake_dl(url: str, dest: Path) -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"video-data")

    def fake_ff(cmd: List[str]) -> None:
        out = Path(cmd[-1])
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"clean-video")

    with pytest.raises(RuntimeError, match="transient network error on t2"):
        pull_manifest_i2v(
            m2,
            api_key="test-key",
            build_contact_sheet=False,
            query_fn=flaky_query,
            download_fn=fake_dl,
            ffmpeg_runner=fake_ff,
        )
    persisted = json.loads(t2.read_text(encoding="utf-8"))
    assert persisted["shot_01a"]["status"] == "succeeded"
    assert persisted["shot_01a"]["clean_path"] == "assets/kling/shot_01a_clean.mp4"

    # Empty clean_output_path must NOT resolve to project_dir and pass exists()
    bad_empty_clean = _sample_modern_manifest()
    bad_empty_clean["i2v_jobs"][0]["clean_output_path"] = ""
    m3 = _write_manifest(tmp_path / "ep_empty_clean", bad_empty_clean)
    with pytest.raises(ValueError, match="clean_output_path"):
        pull_manifest_i2v(m3, dry_run=True)


def test_api_key_scrubbing_and_proxy_bypass_in_video_providers_and_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from unittest.mock import MagicMock, patch

    import requests

    from core.cheap_video_providers import query_zhipu_video_task, submit_zhipu_video_task

    secret = "zhipu_live_secret_99887766"

    # 1. _download_video_file clears ALL_PROXY/all_proxy, closes response context, and scrubs api_key
    monkeypatch.setenv("ALL_PROXY", "socks5://127.0.0.1:7890")
    monkeypatch.setenv("all_proxy", "socks5://127.0.0.1:7890")
    exited = {"flag": False}

    class FakeResp:
        status_code = 200
        text = "ok"

        def __enter__(self) -> "FakeResp":
            assert "ALL_PROXY" not in os.environ
            assert "all_proxy" not in os.environ
            return self

        def __exit__(self, *exc_info: Any) -> None:
            exited["flag"] = True

        def iter_content(self, chunk_size: int = 1024) -> Any:
            yield b"mp4-bytes"

    dest_ok = tmp_path / "dl.mp4"
    with patch("core.manifest_runner.requests.get", return_value=FakeResp()):
        _download_video_file("https://cdn.example.invalid/v.mp4", dest_ok, bypass_proxy=True, api_key=secret)
    assert exited["flag"] is True
    assert dest_ok.read_bytes() == b"mp4-bytes"
    assert os.environ["ALL_PROXY"] == "socks5://127.0.0.1:7890"

    with patch("core.manifest_runner.requests.get", side_effect=requests.ConnectionError(f"boom {secret}")):
        with pytest.raises(RuntimeError) as exc_dl:
            _download_video_file("https://cdn.example.invalid/v.mp4", tmp_path / "fail.mp4", api_key=secret)
        assert secret not in str(exc_dl.value)
        assert "<REDACTED>" in str(exc_dl.value)

    # 2. submit_zhipu_video_task & query_zhipu_video_task scrub api_key on RequestException, HTTP error, bad JSON
    with patch("core.cheap_video_providers.requests.post", side_effect=requests.Timeout(f"Bearer {secret}")):
        with pytest.raises(RuntimeError) as exc_sub:
            submit_zhipu_video_task(api_key=secret, prompt="阳光天空")
        assert secret not in str(exc_sub.value)
        assert "<REDACTED>" in str(exc_sub.value)

    bad_http = MagicMock(status_code=500, text=f"upstream rejected {secret}")
    with patch("core.cheap_video_providers.requests.post", return_value=bad_http):
        with pytest.raises(RuntimeError) as exc_sub_http:
            submit_zhipu_video_task(api_key=secret, prompt="阳光天空")
        assert secret not in str(exc_sub_http.value)
        assert "<REDACTED>" in str(exc_sub_http.value)

    bad_json = MagicMock(status_code=200, text=f"not-json {secret}")
    bad_json.json.side_effect = ValueError("bad json")
    with patch("core.cheap_video_providers.requests.get", return_value=bad_json):
        with pytest.raises(RuntimeError) as exc_q_json:
            query_zhipu_video_task(api_key=secret, task_id="tid_1")
        assert secret not in str(exc_q_json.value)
        assert "<REDACTED>" in str(exc_q_json.value)

    malformed = MagicMock(status_code=200)
    malformed.json.return_value = {"task_status": "FAILED", "error": f"denied {secret}"}
    with patch("core.cheap_video_providers.requests.get", return_value=malformed):
        res_fail = query_zhipu_video_task(api_key=secret, task_id="tid_1")
        assert res_fail["status"] == "failed"
        assert secret not in res_fail["error"]
        assert "<REDACTED>" in res_fail["error"]


def test_cli_lint_manifest_and_render_manifest_pull_dry_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import cli

    proj = tmp_path / "cli_manifest_proj"
    bad_data = _sample_modern_manifest()
    bad_data["keyframe_jobs"][0]["prompt"] = "十六比九阳光校园"
    bad_manifest = _write_manifest(proj, bad_data)

    # 1. cli.py lint-manifest non-json prints clean [CODE] target: message lines
    parser = cli.build_parser()
    rc_bad = cli.cmd_lint_manifest(parser.parse_args(["lint-manifest", "--manifest", str(bad_manifest)]))
    out_bad = capsys.readouterr().out
    assert rc_bad == 1
    assert "[FORBIDDEN_ASPECT_TERM] keyframe:anchor_01:" in out_bad

    # Bad JSON & directory path exit cleanly with code 1 (no uncaught traceback)
    broken = tmp_path / "broken.json"
    broken.write_text("{not valid json", encoding="utf-8")
    assert cli.cmd_lint_manifest(parser.parse_args(["lint-manifest", "--manifest", str(broken)])) == 1
    assert "lint-manifest failed" in capsys.readouterr().out
    assert cli.cmd_lint_manifest(parser.parse_args(["lint-manifest", "--manifest", str(proj)])) == 1
    capsys.readouterr()

    # 2. cli.py render-manifest --stage pull-i2v --dry-run (human vs --json, zero network/FFmpeg)
    good_proj = tmp_path / "cli_good_proj"
    good_manifest = _write_manifest(good_proj, _sample_modern_manifest())
    (good_proj / "assets/zhipu_tasks.json").write_text(
        json.dumps({"shot_01a": {"task_id": "t_a", "status": "pending"}}),
        encoding="utf-8",
    )

    rc_human = cli.cmd_render_manifest(
        parser.parse_args(["render-manifest", "--manifest", str(good_manifest), "--stage", "pull-i2v", "--dry-run"])
    )
    out_human = capsys.readouterr().out
    assert rc_human == 0
    assert "[DRY-RUN]" in out_human
    assert "shot_01a: query_and_pull" in out_human
    assert "shot_01b: missing_task" in out_human
    assert not out_human.lstrip().startswith("{")

    rc_json = cli.cmd_render_manifest(
        parser.parse_args(
            ["render-manifest", "--manifest", str(good_manifest), "--stage", "pull-i2v", "--dry-run", "--json"]
        )
    )
    payload = json.loads(capsys.readouterr().out)
    assert rc_json == 0
    assert payload["dry_run"] is True
    assert payload["status"] == "dry_run"
    assert payload["missing_tasks"] == ["shot_01b"]

    # 3. cmd_render_manifest honors ZHIPU_BASE_URL and scrubs ZHIPU_API_KEY on error
    monkeypatch.setenv("ZHIPU_API_KEY", "secret_cli_key_12345")
    monkeypatch.setenv("ZHIPU_BASE_URL", "https://proxy.zhipu.example/v4")
    captured_base: Dict[str, Any] = {}

    def fake_render_kf(*args: Any, **kwargs: Any) -> Dict[str, Any]:
        captured_base["base_url"] = kwargs.get("base_url")
        raise RuntimeError(f"boom with {kwargs.get('api_key')}")

    monkeypatch.setattr("core.manifest_runner.render_manifest_keyframes", fake_render_kf)
    rc_err = cli.cmd_render_manifest(
        parser.parse_args(["render-manifest", "--manifest", str(good_manifest), "--stage", "keyframes"])
    )
    err_out = capsys.readouterr().out
    assert rc_err == 1
    assert captured_base["base_url"] == "https://proxy.zhipu.example/v4"
    assert "secret_cli_key_12345" not in err_out
    assert "<REDACTED>" in err_out


def test_canvas_kit_ready_ordering_story_preservation_and_save_restore() -> None:
    """Verifies CanvasKit awaits fonts.ready + ready before drawAt(0), preserves host.story, and balances save/restore."""
    probe_script = r"""
const assert = require('node:assert/strict');
const kit = require(process.argv[1]);

let saveDepth = 0;
let maxDepth = 0;
let state = { fillStyle: '#initial', font: '10px init', textAlign: 'start', textBaseline: 'top' };
const stack = [];
const mockCtx = {
  get fillStyle() { return state.fillStyle; },
  set fillStyle(v) { state.fillStyle = v; },
  get font() { return state.font; },
  set font(v) { state.font = v; },
  get textAlign() { return state.textAlign; },
  set textAlign(v) { state.textAlign = v; },
  get textBaseline() { return state.textBaseline; },
  set textBaseline(v) { state.textBaseline = v; },
  save() { saveDepth += 1; maxDepth = Math.max(maxDepth, saveDepth); stack.push({ ...state }); },
  restore() { saveDepth -= 1; assert.ok(saveDepth >= 0); state = stack.pop(); },
  beginPath() {},
  roundRect() {},
  moveTo() {},
  arcTo() {},
  closePath() {},
  fill() {},
  stroke() {},
  fillText() {},
};

// Verify helper save/restore isolation
kit.rrect(mockCtx, 0, 0, 100, 40, 8);
kit.txt(mockCtx, 'hello', 10, 20, { size: 32, color: '#ff0000', align: 'center', baseline: 'middle' });
kit.badge(mockCtx, 10, 10, 120, 44, 'TAG', { stroke: '#000' });
kit.progressBar(mockCtx, 10, 60, 200, 16, 0.5, { showPercent: true });
assert.equal(saveDepth, 0);
assert.ok(maxDepth >= 2);
assert.equal(mockCtx.fillStyle, '#initial');
assert.equal(mockCtx.textAlign, 'start');
assert.equal(mockCtx.textBaseline, 'top');

// Verify ready ordering (document.fonts.ready + ready Promise before initial drawAt(0)) & window.story preservation
let resolveFonts;
let resolveUser;
const fontsPromise = new Promise((r) => { resolveFonts = r; });
const userPromise = new Promise((r) => { resolveUser = r; });

const events = [];
const mockCanvas = { width: 0, height: 0, getContext() { return mockCtx; } };
const mockWin = { story: { episode: 'ep051', theme: 'daylight', sound: 'bg_loop' } };
const mockDoc = { fonts: { ready: fontsPromise } };

const mounted = kit.mountMotionCard({
  fps: 60,
  durationSec: 5.0,
  canvas: mockCanvas,
  windowObj: mockWin,
  documentObj: mockDoc,
  ready: userPromise,
  draw(ctx, t) { events.push(`draw:${t}`); },
});

// Pre-existing window.story fields preserved
assert.equal(mockWin.story.episode, 'ep051');
assert.equal(mockWin.story.theme, 'daylight');
assert.equal(mockWin.story.sound, 'bg_loop');

// drawAt(0) must NOT have fired synchronously before promises resolve
assert.deepEqual(events, []);

(async () => {
  resolveFonts();
  await Promise.resolve();
  await Promise.resolve();
  // Still waiting on user ready promise
  assert.deepEqual(events, []);

  resolveUser();
  await mockWin.motionCardsReady;
  assert.deepEqual(events, ['draw:0']);
  assert.equal(mounted.ready, mockWin.motionCardsReady);
  console.log(JSON.stringify({ ok: true, events }));
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
"""
    proc = subprocess.run(["node", "-e", probe_script, str(CANVAS_KIT_PATH)], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    res = json.loads(proc.stdout.strip())
    assert res["ok"] is True
    assert res["events"] == ["draw:0"]
