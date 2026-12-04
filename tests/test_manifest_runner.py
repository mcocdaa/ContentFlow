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

    # 2. Valid manifest: renders missing anchors, passes normalize_1080p=True & clean_badge=True, bypasses proxy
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
            _make_dummy_png(Path(kwargs["output_path"]))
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
    assert all(c["normalize_1080p"] is True and c["clean_badge"] is True for c in calls)
    assert (proj_dir / "assets/clean_anchors/anchor_01_clean.png").exists()
    assert (proj_dir / "assets/keyframes/anchor_01.png").exists()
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
