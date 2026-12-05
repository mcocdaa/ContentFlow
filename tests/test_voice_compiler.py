"""Offline unit tests for core.voice_compiler."""

from __future__ import annotations

import json
import math
from pathlib import Path
import struct
from typing import Any, Dict, List
import wave

import pytest

from core.voice_compiler import (
    compile_episode_voice,
    compute_shot_atempo,
    ffprobe_duration,
    format_srt_timestamp,
    render_srt,
    validate_dialogue_manifest,
)


def _write_sine_wav(path: Path, duration_sec: float, *, freq_hz: float = 440.0, sample_rate: int = 48000) -> None:
    """Writes a lightweight deterministic 48kHz stereo PCM WAV without any external network or heavy deps."""
    path.parent.mkdir(parents=True, exist_ok=True)
    n_frames = max(1, int(round(duration_sec * sample_rate)))
    amp = 8000
    frames = bytearray()
    for i in range(n_frames):
        sample = int(amp * math.sin(2.0 * math.pi * freq_hz * (i / sample_rate)))
        frames.extend(struct.pack("<hh", sample, sample))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(frames))


def _sample_dialogue_manifest(*, with_bgm: bool = True, total_duration: float = 6.0) -> Dict[str, Any]:
    manifest: Dict[str, Any] = {
        "total_duration_sec": total_duration,
        "bgm_db": -16.0,
        "output_wav": "assets/audio/ep_mix.wav",
        "output_srt": "delivery/ep_subtitle.srt",
        "voices": {
            "主角": {"voice": "zh-CN-YunxiNeural", "rate": "+8%", "pitch": "+0Hz"},
            "系统": {"voice": "zh-CN-XiaoyiNeural", "rate": "+12%", "pitch": "+0Hz"},
        },
        "shots": [
            {
                "window": [0.20, 2.80],
                "lines": [
                    {"id": "L01", "speaker": "主角", "text": "别急，我刷学生医保卡。"},
                    {"id": "L02", "speaker": "系统", "text": "实付零元！", "subtitle": "系统：挂号实付¥0！"},
                ],
            },
            {
                "window": [3.10, 5.70],
                "lines": [
                    {"id": "L03", "speaker": "主角", "text": "评论区扣字母投下集！"},
                ],
            },
        ],
    }
    if with_bgm:
        manifest["bgm_path"] = "assets/bgm/test_bgm.wav"
    return manifest


def _write_dialogue(project_dir: Path, payload: Dict[str, Any]) -> Path:
    manifest_path = project_dir / "dialogue.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest_path


def test_format_srt_timestamp_and_render_srt() -> None:
    assert format_srt_timestamp(0.0) == "00:00:00,000"
    assert format_srt_timestamp(0.2) == "00:00:00,200"
    assert format_srt_timestamp(65.432) == "00:01:05,432"
    assert format_srt_timestamp(3723.004) == "01:02:03,004"

    srt = render_srt(
        [
            {"start": 0.20, "end": 2.45, "subtitle": "主角：第一句测试"},
            {"start": 3.10, "end": 6.20, "subtitle": "系统：尾句截断保护"},
        ],
        total_duration_sec=6.0,
    )
    expected = (
        "1\n00:00:00,200 --> 00:00:02,450\n主角：第一句测试\n\n2\n00:00:03,100 --> 00:00:05,900\n系统：尾句截断保护\n"
    )
    assert srt == expected


def test_compute_shot_atempo_bounds_and_value_error_above_1_18() -> None:
    # Fits comfortably -> 1.0
    assert compute_shot_atempo(0.20, 5.00, [1.80, 1.80], gap_sec=0.16) == 1.0

    # Slightly exceeds window (avail = 4.64s, raw = 5.10s -> 1.099x <= 1.18) -> allowed WSOLA tempo
    ratio = compute_shot_atempo(0.20, 5.00, [2.60, 2.50], gap_sec=0.16, max_tempo_ratio=1.18)
    assert 1.09 < ratio < 1.11

    # Exceeds 1.18 ceiling -> hard ValueError (zero chipmunk distortion!)
    with pytest.raises(ValueError, match="atempo="):
        compute_shot_atempo(0.20, 5.00, [3.00, 2.80], gap_sec=0.16, max_tempo_ratio=1.18)


def test_validate_dialogue_manifest_positive_and_negative(tmp_path: Path) -> None:
    good_path = _write_dialogue(tmp_path / "good", _sample_dialogue_manifest(with_bgm=False))
    res_ok = validate_dialogue_manifest(good_path)
    assert res_ok["ok"] is True
    assert res_ok["shot_count"] == 2
    assert res_ok["line_count"] == 3
    assert res_ok["speakers"] == ["主角", "系统"]

    # Overlapping windows, unknown speaker, duplicate id, window exceeding duration
    bad = _sample_dialogue_manifest(with_bgm=False, total_duration=5.0)
    bad["shots"][1]["window"] = [2.50, 5.50]
    bad["shots"][1]["lines"].append({"id": "L01", "speaker": "未知角色", "text": "重复ID"})
    bad_path = _write_dialogue(tmp_path / "bad", bad)

    res_bad = validate_dialogue_manifest(bad_path)
    assert res_bad["ok"] is False
    codes = {e["code"] for e in res_bad["errors"]}
    assert "OVERLAPPING_WINDOW" in codes
    assert "WINDOW_EXCEEDS_DURATION" in codes
    assert "DUPLICATE_LINE_ID" in codes
    assert "UNKNOWN_SPEAKER" in codes


def test_compile_episode_voice_dry_run_and_atempo_guardrail(tmp_path: Path) -> None:
    proj = tmp_path / "ep_dry"
    manifest_path = _write_dialogue(proj, _sample_dialogue_manifest(with_bgm=True))

    dry_res = compile_episode_voice(manifest_path, dry_run=True)
    assert dry_res["ok"] is True
    assert dry_res["status"] == "dry_run"
    assert dry_res["line_count"] == 3
    assert not (proj / "assets/audio/ep_mix.wav").exists()

    # Over-budget speech (> 1.18x) raises ValueError before mixing
    _write_sine_wav(proj / "assets/bgm/test_bgm.wav", duration_sec=3.0, freq_hz=220.0)

    def synth_long(text: str, voice: str, rate: str, pitch: str, out_path: Path) -> None:
        out_path.write_bytes(b"fake-audio")

    def probe_long(path: Path) -> float:
        return 2.0  # Shot 1 has 2 lines = 4.0s raw inside 2.44s available -> 1.639x > 1.18!

    with pytest.raises(ValueError, match="atempo="):
        compile_episode_voice(
            manifest_path,
            dry_run=False,
            synthesizer=synth_long,
            probe_duration_fn=probe_long,
            ffmpeg_runner=lambda cmd: None,
        )


def test_compile_episode_voice_end_to_end_real_ffmpeg_with_bgm_and_voice_only(tmp_path: Path) -> None:
    # 1. Full end-to-end compilation with real FFmpeg sidechain-ducked BGM + WSOLA atempo
    proj = tmp_path / "ep_real"
    manifest_path = _write_dialogue(proj, _sample_dialogue_manifest(with_bgm=True, total_duration=6.0))
    _write_sine_wav(proj / "assets/bgm/test_bgm.wav", duration_sec=3.5, freq_hz=220.0)

    synth_calls: List[Dict[str, str]] = []
    # Shot 1 window is [0.20, 2.80] -> avail = 2.60 - 0.16 = 2.44s.
    # Two 1.32s lines = 2.64s raw -> requires ~1.082x WSOLA atempo (within 1.18x!).
    line_durations = {"L01": 1.32, "L02": 1.32, "L03": 1.20}

    def synth_wav(text: str, voice: str, rate: str, pitch: str, out_path: Path) -> None:
        lid = out_path.stem
        synth_calls.append({"id": lid, "text": text, "voice": voice, "rate": rate, "pitch": pitch})
        _write_sine_wav(out_path, duration_sec=line_durations[lid], freq_hz=520.0)

    res = compile_episode_voice(manifest_path, dry_run=False, synthesizer=synth_wav)
    assert res["ok"] is True
    assert res["bgm_used"] is True
    assert res["line_count"] == 3
    assert 1.05 < res["max_atempo_used"] <= 1.18
    assert len(synth_calls) == 3
    assert synth_calls[0]["voice"] == "zh-CN-YunxiNeural"
    assert synth_calls[0]["rate"] == "+8%"
    assert synth_calls[0]["pitch"] == "+0Hz"

    mix_wav = proj / "assets/audio/ep_mix.wav"
    srt_file = proj / "delivery/ep_subtitle.srt"
    timeline_file = proj / "assets/audio/voice_timeline.json"
    assert mix_wav.exists()
    assert srt_file.exists()
    assert timeline_file.exists()

    # Verify real 48kHz stereo WAV & exact duration via wave + ffprobe
    with wave.open(str(mix_wav), "rb") as wf:
        assert wf.getnchannels() == 2
        assert wf.getframerate() == 48000
    measured_dur = ffprobe_duration(mix_wav)
    assert abs(measured_dur - 6.0) < 0.08

    # Verify UTF-8 SRT content (L02 uses custom subtitle override, L01/L03 use text)
    srt_text = srt_file.read_text(encoding="utf-8")
    assert "别急，我刷学生医保卡。" in srt_text
    assert "系统：挂号实付¥0！" in srt_text
    assert "评论区扣字母投下集！" in srt_text
    assert "-->" in srt_text

    # Verify timeline JSON has zero absolute host paths
    timeline_raw = timeline_file.read_text(encoding="utf-8")
    assert "/home/" not in timeline_raw
    timeline_data = json.loads(timeline_raw)
    assert len(timeline_data["lines"]) == 3
    assert timeline_data["lines"][0]["end"] < timeline_data["lines"][1]["start"]
    assert timeline_data["lines"][1]["end"] < timeline_data["lines"][2]["start"]

    # 2. Voice-only compilation (no bgm_path)
    proj_no_bgm = tmp_path / "ep_vo_only"
    vo_manifest = _write_dialogue(proj_no_bgm, _sample_dialogue_manifest(with_bgm=False, total_duration=6.0))
    vo_res = compile_episode_voice(vo_manifest, dry_run=False, synthesizer=synth_wav)
    assert vo_res["ok"] is True
    assert vo_res["bgm_used"] is False
    vo_wav = proj_no_bgm / "assets/audio/ep_mix.wav"
    assert vo_wav.exists()
    assert abs(ffprobe_duration(vo_wav) - 6.0) < 0.08


def test_voice_compiler_small_atempo_and_strict_shot_boundary_clamp(tmp_path: Path) -> None:
    """Never skips atempo in (1.0, 1.005] and strictly clamps end_t <= s_end across adjacent shots."""
    proj = tmp_path / "ep_clamp"
    manifest = {
        "total_duration_sec": 4.0,
        "output_wav": "assets/audio/clamp_mix.wav",
        "output_srt": "delivery/clamp.srt",
        "voices": {"主角": {"voice": "zh-CN-YunxiNeural", "rate": "+0%", "pitch": "+0Hz"}},
        "shots": [
            {"window": [0.00, 2.00], "lines": [{"id": "L01", "speaker": "主角", "text": "紧贴边界第一句"}]},
            {"window": [2.00, 4.00], "lines": [{"id": "L02", "speaker": "主角", "text": "无缝衔接第二句"}]},
        ],
    }
    mpath = _write_dialogue(proj, manifest)

    # 1. Mock FFmpeg: raw_dur=2.006s inside [0.00, 2.00] -> atempo=1.003 (must NOT be skipped!),
    #    and even if probed WAV slightly overshoots (2.04s), metadata end_t clamps strictly <= 2.00.
    ffmpeg_cmds: List[List[str]] = []

    def fake_synth(text: str, voice: str, rate: str, pitch: str, out_path: Path) -> None:
        out_path.write_bytes(b"audio-bytes")

    def fake_probe(path: Path) -> float:
        if path.suffix == ".mp3":
            return 2.006 if path.stem == "L01" else 1.50
        return 2.04 if path.stem == "L01" else 1.50

    def record_ffmpeg(cmd: List[str]) -> None:
        ffmpeg_cmds.append(cmd)
        out_p = Path(cmd[-1])
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_bytes(b"wav-bytes")

    res = compile_episode_voice(
        mpath,
        dry_run=False,
        synthesizer=fake_synth,
        probe_duration_fn=fake_probe,
        ffmpeg_runner=record_ffmpeg,
    )
    assert res["ok"] is True
    l1_cmd = " ".join(ffmpeg_cmds[0])
    assert "atempo=1.003000" in l1_cmd
    assert "atrim=0:2.000000" in l1_cmd
    assert res["lines"][0]["end"] <= 2.00
    assert res["lines"][0]["end"] <= res["lines"][1]["start"]

    # 2. Real FFmpeg check with 2.006s WAV inside [0.00, 2.00] adjacent to [2.00, 4.00]
    proj_real = tmp_path / "ep_clamp_real"
    mpath_real = _write_dialogue(proj_real, manifest)

    def real_synth(text: str, voice: str, rate: str, pitch: str, out_path: Path) -> None:
        dur = 2.006 if out_path.stem == "L01" else 1.20
        _write_sine_wav(out_path, duration_sec=dur, freq_hz=440.0)

    real_res = compile_episode_voice(mpath_real, dry_run=False, synthesizer=real_synth)
    assert real_res["ok"] is True
    assert real_res["lines"][0]["end"] <= 2.00
    assert real_res["lines"][0]["end"] <= real_res["lines"][1]["start"]


def test_voice_compiler_rejects_negative_gap_sec_and_unsafe_inputs(tmp_path: Path) -> None:
    """Validates negative gap_sec rejection, whitespace spoken/subtitle fallback, SRT clamp, bgm.is_file, lid sanitize, 0-byte guard."""
    with pytest.raises(ValueError, match="gap_sec"):
        compute_shot_atempo(0.0, 2.0, [0.5, 0.5], gap_sec=-0.1)

    proj = tmp_path / "ep_neg_gap"
    data = _sample_dialogue_manifest(with_bgm=False)
    data["gap_sec"] = -0.05
    neg_path = _write_dialogue(proj, data)

    val_neg = validate_dialogue_manifest(neg_path)
    assert val_neg["ok"] is False
    assert any(e["code"] == "INVALID_GAP_SEC" for e in val_neg["errors"])

    dry_neg = compile_episode_voice(neg_path, dry_run=True)
    assert dry_neg["ok"] is False
    assert dry_neg["status"] == "validation_failed"

    with pytest.raises(ValueError, match="gap_sec"):
        compile_episode_voice(neg_path, dry_run=False)

    # Render SRT clamps timestamps strictly <= total_duration_sec even when start >= total - 0.1 or start > total
    srt = render_srt(
        [
            {"start": 5.95, "end": 6.20, "subtitle": "   ", "text": "  尾帧回退文本  "},
            {"start": 6.15, "end": 6.50, "subtitle": "超界保护"},
        ],
        total_duration_sec=6.0,
    )
    assert "00:00:05,950 --> 00:00:06,000\n尾帧回退文本" in srt
    assert "00:00:06,200" not in srt
    assert "00:00:06,500" not in srt
    assert "00:00:05,950 --> 00:00:06,000\n超界保护" in srt

    # Unsafe lid containing path separators rejected
    bad_lid = _sample_dialogue_manifest(with_bgm=False)
    bad_lid["shots"][0]["lines"][0]["id"] = "../escape"
    bad_lid_path = _write_dialogue(tmp_path / "ep_bad_lid", bad_lid)
    val_lid = validate_dialogue_manifest(bad_lid_path)
    assert val_lid["ok"] is False
    assert any(e["code"] == "INVALID_LINE_ID" for e in val_lid["errors"])

    # bgm_path pointing to a directory (not a file) is flagged and rejected
    proj_dir_bgm = tmp_path / "ep_dir_bgm"
    (proj_dir_bgm / "assets/bgm").mkdir(parents=True, exist_ok=True)
    dir_bgm = _sample_dialogue_manifest(with_bgm=False)
    dir_bgm["bgm_path"] = "assets/bgm"
    dir_bgm_path = _write_dialogue(proj_dir_bgm, dir_bgm)
    assert any(w["code"] == "BGM_NOT_ON_DISK" for w in validate_dialogue_manifest(dir_bgm_path)["warnings"])
    assert compile_episode_voice(dir_bgm_path, dry_run=True)["bgm_exists"] is False
    with pytest.raises(FileNotFoundError, match="BGM file not found"):
        compile_episode_voice(dir_bgm_path, dry_run=False)

    # Whitespace-only spoken/subtitle falls back to text, and 0-byte synthesized output fails BEFORE probe_fn
    proj_ws = tmp_path / "ep_ws"
    ws_data = _sample_dialogue_manifest(with_bgm=False)
    ws_data["shots"][0]["lines"][0]["spoken"] = "   \t  "
    ws_data["shots"][0]["lines"][0]["subtitle"] = "  "
    ws_path = _write_dialogue(proj_ws, ws_data)

    seen_spoken: List[str] = []

    def synth_empty(text: str, voice: str, rate: str, pitch: str, out_path: Path) -> None:
        seen_spoken.append(text)
        out_path.write_bytes(b"")  # 0-byte output

    def fail_probe(p: Path) -> float:
        raise AssertionError("probe_duration_fn must not be called on 0-byte output")

    with pytest.raises(RuntimeError, match="0-byte"):
        compile_episode_voice(ws_path, dry_run=False, synthesizer=synth_empty, probe_duration_fn=fail_probe)
    assert seen_spoken == ["别急，我刷学生医保卡。"]


def test_cli_render_voice_dry_run_human_and_json(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    import cli

    proj = tmp_path / "cli_voice_proj"
    manifest_path = _write_dialogue(proj, _sample_dialogue_manifest(with_bgm=False))
    parser = cli.build_parser()

    rc_human = cli.cmd_render_voice(parser.parse_args(["render-voice", "--manifest", str(manifest_path), "--dry-run"]))
    out_human = capsys.readouterr().out
    assert rc_human == 0
    assert "render-voice [DRY_RUN]" in out_human
    assert "Output WAV:" in out_human
    assert not out_human.lstrip().startswith("{")

    rc_json = cli.cmd_render_voice(
        parser.parse_args(["render-voice", "--manifest", str(manifest_path), "--dry-run", "--json"])
    )
    payload = json.loads(capsys.readouterr().out)
    assert rc_json == 0
    assert payload["ok"] is True
    assert payload["status"] == "dry_run"
    assert payload["line_count"] == 3
