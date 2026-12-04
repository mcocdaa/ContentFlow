"""Unit tests for CompetitorBenchmarkEngine, EpisodeAssembler, and vivid_scene CoverDesigner."""

from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import wave
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image, ImageDraw

from config.settings import CONTENTFLOW_ROOT
from core.aesthetic_evaluator import release_pyiqa_models
from core.bgm_hunter import BilibiliBgmHunter
from core.competitor_benchmark import (
    CompetitorBenchmarkEngine,
    _resolve_default_analytics_snapshot,
)
from core.cover_designer import CoverDesigner
from core.episode_assembler import (
    ActSpec,
    EpisodeAssembler,
    EpisodeSpec,
    apply_beat_camera_framing,
    apply_hook_banner_overlay,
    iter_interpolated_60fps,
    load_cropped_1080p_frames,
    probe_video_frame_info,
    render_hook_banner_rgba,
    stream_interpolated_60fps,
)
from core.quality_gate import VideoQualityGate


def _write_test_wav(path: Path, dur_sec: float = 0.6, sr: int = 48000) -> None:
    n = int(round(dur_sec * sr))
    t = np.arange(n, dtype=np.float32) / float(sr)
    tone = 0.25 * np.sin(2.0 * np.pi * 440.0 * t)
    stereo = np.stack([tone, tone], axis=-1)
    pcm = (stereo * 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def _write_synthetic_video(path: Path, width: int = 640, height: int = 360, fps: int = 24, n_frames: int = 8) -> None:
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")  # type: ignore[attr-defined]
    vw = cv2.VideoWriter(str(path), fourcc, float(fps), (width, height))
    assert vw.isOpened()
    for i in range(n_frames):
        frame = np.full((height, width, 3), (45, 70, 120), dtype=np.uint8)
        cx = int(width * 0.25 + i * 25)
        cv2.circle(frame, (cx % width, height // 2), 40, (240, 220, 80), -1)
        vw.write(frame)
    vw.release()


def test_vivid_scene_cover_and_benchmark_gap_detection(tmp_path: Path) -> None:
    """Verifies vivid_scene eliminates pitch-black voids, scores 20/20 on Cover QC, and removes cover gaps."""
    proj = tmp_path / "projects" / "091_vivid_meme"
    (proj / "delivery").mkdir(parents=True)

    # Dark textured stage source image (mirrors real anime night stage luma ~40-60)
    dark_src = tmp_path / "dark_stage.png"
    arr = np.full((1080, 1920, 3), (30, 34, 52), dtype=np.uint8)
    for lx in range(80, 1920, 180):
        arr[:, lx : lx + 24] = (68, 92, 148)
    for ly in range(90, 1080, 160):
        arr[ly : ly + 12, :] = np.maximum(arr[ly : ly + 12, :], np.array([58, 76, 128], dtype=np.uint8))
    arr[120:980, 1060:1620] = (145, 195, 245)
    arr[220:380, 1220:1460] = (45, 65, 110)
    Image.fromarray(arr, mode="RGB").save(dark_src)

    hero_cutout = tmp_path / "hero_cutout.png"
    hero_img = Image.new("RGBA", (640, 920), (0, 0, 0, 0))
    hdraw = ImageDraw.Draw(hero_img)
    hdraw.rounded_rectangle([80, 30, 560, 900], radius=90, fill=(235, 244, 255, 255))
    for hx in range(100, 540, 14):
        hdraw.line([(hx, 40), (hx + 18, 880)], fill=(20, 30, 58, 255), width=3)
    hero_img.save(hero_cutout)

    designer = CoverDesigner()
    vivid_cov = proj / "delivery" / "demo_cover.jpg"
    res = designer.design_cover(
        base_image_path=dark_src,
        output_path=vivid_cov,
        hook_line1="前一秒深夜敲代码",
        hook_line2="下一秒六点半打卡",
        hook_line3="街头丝滑开摇！",
        badge_text="热梗新创实录",
        bottom_tags=["60FPS街头潮舞", "高明度实景"],
        transparent_hero_path=hero_cutout,
        cover_style="vivid_scene",
    )
    assert res.layout_mode == "vivid_scene_16x9"
    assert vivid_cov.exists()
    assert res.output_4x3_path is not None and res.output_4x3_path.exists()

    engine = CompetitorBenchmarkEngine(root_dir=tmp_path)
    cov_metrics = engine.measure_cover(vivid_cov)
    assert cov_metrics["mean_brightness"] >= 105.0
    assert cov_metrics["dark_area_ratio"] <= 0.20

    report_vivid = engine.compare_project_against_benchmarks(proj)
    assert not any(g["area"] == "cover" for g in report_vivid["gaps"])

    gate = VideoQualityGate(root_dir=tmp_path)
    blockers: list[str] = []
    try:
        cov_dim = gate._eval_cover_ctr(vivid_cov, blockers)
        assert not blockers
        assert cov_dim.score == 20.0
        assert cov_dim.details.get("cover_split_hierarchy_ok") is True
    finally:
        release_pyiqa_models()

    # Verify benchmark catches an overly dark cover
    pitch_dark_cov = proj / "delivery" / "demo_cover.jpg"
    Image.new("RGB", (1920, 1080), (10, 10, 14)).save(pitch_dark_cov)
    report_dark = engine.compare_project_against_benchmarks(proj)
    assert any(g["area"] == "cover" and g["severity"] == "P0" for g in report_dark["gaps"])


def test_beat_camera_framing_and_episode_assembler_60fps(tmp_path: Path) -> None:
    """Verifies beat-synced wide/close-up framing and 24fps->60fps SAR=1:1/DAR=16:9 EpisodeAssembler output."""
    wide = np.zeros((1080, 1920, 3), dtype=np.uint8)
    wide[:, :] = (40, 80, 160)
    # Place high-contrast checkerboard around the upper-body focus point (x=960, y=367)
    wide[300:440, 880:1040] = (245, 240, 120)

    # Beat 0..3 @ 120 BPM (0.0s..1.9s) -> shot 0 (wide, unchanged)
    f_wide = apply_beat_camera_framing(wide, t_act_sec=0.5, bpm=120.0, punch_scale=1.32, beats_per_shot=4)
    assert np.array_equal(f_wide, wide)

    # Beat 4..7 @ 120 BPM (2.0s..3.9s) -> shot 1 (punched-in medium close-up)
    f_punch = apply_beat_camera_framing(wide, t_act_sec=2.1, bpm=120.0, punch_scale=1.32, beats_per_shot=4)
    assert f_punch.shape == (1080, 1920, 3)
    assert not np.array_equal(f_punch, wide)
    # Bright focus region grows substantially inside the punched-in frame
    assert (f_punch[..., 0] > 200).sum() > (wide[..., 0] > 200).sum()

    # Full EpisodeAssembler synthetic 24fps -> 60fps pipeline test (scaled 640x360 for fast CI)
    act_vid = tmp_path / "act1_24fps.mp4"
    _write_synthetic_video(act_vid, width=640, height=360, fps=24, n_frames=8)
    aud_wav = tmp_path / "track.wav"
    _write_test_wav(aud_wav, dur_sec=0.8)
    srt_path = tmp_path / "subs.srt"
    srt_path.write_text("1\n00:00:00,000 --> 00:00:00,400\n鼓点切镜测试\n", encoding="utf-8")
    out_mp4 = tmp_path / "assembled_60fps.mp4"

    spec = EpisodeSpec(
        acts=[ActSpec(video_path=act_vid, transition_in="flash_cyan", beat_punch_bpm=180.0, beats_per_shot=1)],
        audio_path=aud_wav,
        output_mp4_path=out_mp4,
        subtitle_srt_path=srt_path,
        target_fps=60.0,
        width=640,
        height=360,
    )
    res = EpisodeAssembler.assemble(spec)
    assert out_mp4.exists()
    assert res["frames"] >= 16

    probe_proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,width,height,sample_aspect_ratio,display_aspect_ratio,r_frame_rate,pix_fmt",
            "-of",
            "json",
            str(out_mp4),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    streams = json.loads(probe_proc.stdout)["streams"]
    v_stream = next(s for s in streams if s["codec_type"] == "video")
    assert v_stream["width"] == 640
    assert v_stream["height"] == 360
    assert v_stream["sample_aspect_ratio"] == "1:1"
    assert v_stream["display_aspect_ratio"] == "16:9"
    assert v_stream["r_frame_rate"] == "60/1"
    assert v_stream["pix_fmt"] == "yuv420p"

    # Verify O(1) streaming probe & frame interpolation match eager loader
    n_in, src_fps = probe_video_frame_info(act_vid)
    raw_frames, loaded_fps = load_cropped_1080p_frames(act_vid, target_w=640, target_h=360)
    assert n_in == len(raw_frames) == 8
    assert src_fps == loaded_fps
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)  # type: ignore[attr-defined]
    streamed = list(
        stream_interpolated_60fps(
            act_vid, n_in=n_in, src_fps=src_fps, dis=dis, target_fps=60.0, target_w=640, target_h=360
        )
    )
    eager = list(iter_interpolated_60fps(raw_frames, src_fps=loaded_fps, dis=dis, target_fps=60.0))
    assert len(streamed) == len(eager)
    assert np.array_equal(streamed[0], eager[0])
    assert np.array_equal(streamed[-1], eager[-1])


def test_bgm_hunter_local_extract_and_sidechain_duck_and_punch_start(tmp_path: Path) -> None:
    """Verifies local WAV slice extraction, multi-segment sidechain ducking, and beat punch_start_sec."""
    src_wav = tmp_path / "full_song.wav"
    _write_test_wav(src_wav, dur_sec=1.2, sr=48000)

    hunter = BilibiliBgmHunter(cookies={})
    sliced_wav = tmp_path / "slice.wav"
    info = hunter.extract_audio_clip(
        source=src_wav,
        output_wav=sliced_wav,
        start_sec=0.1,
        duration_sec=0.5,
        fade_in_sec=0.02,
        fade_out_sec=0.05,
    )
    assert sliced_wav.exists()
    assert abs(float(info["duration_sec"]) - 0.5) <= 0.02
    assert "credit_line" in info and "full_song.wav" in info["credit_line"]
    with wave.open(str(sliced_wav), "rb") as wf:
        assert wf.getnchannels() == 2
        assert wf.getframerate() == 48000
        assert wf.getsampwidth() == 2

    vocal_wav = tmp_path / "vocal.wav"
    _write_test_wav(vocal_wav, dur_sec=0.35, sr=48000)
    master_wav = tmp_path / "master.wav"
    BilibiliBgmHunter.concat_or_duck_segments(
        segments=[
            {"wav_path": sliced_wav, "duration_sec": 0.45, "gain": 0.9},
            {"wav_path": sliced_wav, "duration_sec": 0.50, "gain": 1.0},
        ],
        output_wav=master_wav,
        vocal_overlays=[{"wav_path": vocal_wav, "start_sec": 0.05, "gain": 1.1, "duck_gain": 0.35}],
        impact_times_sec=[0.42],
        sr=48000,
    )
    assert master_wav.exists()
    with wave.open(str(master_wav), "rb") as wf:
        assert wf.getnchannels() == 2
        assert wf.getframerate() == 48000
        assert wf.getsampwidth() == 2
        assert wf.getnframes() == int(round((0.45 + 0.50) * 48000))

    wide = np.zeros((1080, 1920, 3), dtype=np.uint8)
    wide[300:440, 880:1040] = (240, 220, 100)
    before_punch = apply_beat_camera_framing(
        wide,
        t_act_sec=2.1,
        bpm=120.0,
        punch_scale=1.32,
        beats_per_shot=4,
        punch_start_sec=2.5,
    )
    assert np.array_equal(before_punch, wide)
    at_punch = apply_beat_camera_framing(
        wide,
        t_act_sec=2.6,
        bpm=120.0,
        punch_scale=1.32,
        beats_per_shot=4,
        punch_start_sec=2.5,
    )
    assert not np.array_equal(at_punch, wide)
    assert (at_punch[..., 0] > 200).sum() > (wide[..., 0] > 200).sum()


def test_concat_or_duck_segments_preserves_pitch_no_chipmunk(tmp_path: Path) -> None:
    """Ensures concat_or_duck_segments uses pitch-preserving atempo (not np.interp) and rejects huge overruns."""
    sr = 48000
    bed_wav = tmp_path / "silent_bed.wav"
    _write_test_wav(bed_wav, dur_sec=2.0, sr=sr)

    # 1.10s 440Hz sine compressed slightly into 1.00s (ratio=1.10 <= 1.18): pitch must stay ~440 Hz
    t_voc = np.arange(int(1.10 * sr), dtype=np.float32) / float(sr)
    sine_440 = (0.45 * np.sin(2.0 * math.pi * 440.0 * t_voc)).astype(np.float32)
    vocal_wav = tmp_path / "voc_440.wav"
    with wave.open(str(vocal_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        pcm = (np.stack([sine_440, sine_440], axis=1) * 32767.0).astype(np.int16)
        wf.writeframes(pcm.tobytes())

    master_wav = tmp_path / "pitched_master.wav"
    BilibiliBgmHunter.concat_or_duck_segments(
        segments=[{"wav_path": bed_wav, "duration_sec": 1.2, "gain": 0.0}],
        output_wav=master_wav,
        vocal_overlays=[{"wav_path": vocal_wav, "start_sec": 0.05, "max_duration_sec": 1.00, "gain": 1.0}],
        sr=sr,
    )
    loaded = BilibiliBgmHunter.load_wav_stereo_f32(master_wav, target_sr=sr)
    assert loaded.shape == (int(round(1.2 * sr)), 2)

    mid = loaded[int(0.15 * sr) : int(0.85 * sr), 0]
    freqs = np.fft.rfftfreq(len(mid), d=1.0 / sr)
    mag = np.abs(np.fft.rfft(mid * np.hanning(len(mid))))
    peak_hz = float(freqs[int(np.argmax(mag))])
    assert abs(peak_hz - 440.0) <= 20.0

    # 1.80s vocal into 1.00s window (ratio=1.80 > 1.18) must fail loudly instead of chipmunk-shifting
    t_long = np.arange(int(1.80 * sr), dtype=np.float32) / float(sr)
    long_sine = (0.45 * np.sin(2.0 * math.pi * 440.0 * t_long)).astype(np.float32)
    long_wav = tmp_path / "voc_long.wav"
    with wave.open(str(long_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        pcm_l = (np.stack([long_sine, long_sine], axis=1) * 32767.0).astype(np.int16)
        wf.writeframes(pcm_l.tobytes())

    with pytest.raises(ValueError, match="exceeds max_duration_sec"):
        BilibiliBgmHunter.concat_or_duck_segments(
            segments=[{"wav_path": bed_wav, "duration_sec": 1.5, "gain": 0.0}],
            output_wav=tmp_path / "should_fail.wav",
            vocal_overlays=[{"wav_path": long_wav, "start_sec": 0.05, "max_duration_sec": 1.00}],
            sr=sr,
        )


def test_episode_assembler_hook_banner_overlay(tmp_path: Path) -> None:
    """Verifies EpisodeSpec/_parse_spec_dict hook fields, <1 MiB RGBA patch, and t < hook_banner_sec gating."""
    default_spec = EpisodeSpec(
        acts=[ActSpec(video_path=tmp_path / "act1.mp4")],
        audio_path=tmp_path / "audio.wav",
        output_mp4_path=tmp_path / "out.mp4",
    )
    assert default_spec.hook_banner_text is None
    assert default_spec.hook_banner_sec == 1.6

    parsed = EpisodeAssembler._parse_spec_dict(
        {
            "acts": [{"video_path": "act1.mp4"}],
            "audio_path": "bgm.wav",
            "output_mp4_path": "final.mp4",
            "hook_banner_text": "  高能预警：下一秒全员开摇！  ",
            "hook_banner_sec": 1.35,
        },
        base_dir=tmp_path,
    )
    assert parsed.hook_banner_text == "高能预警：下一秒全员开摇！"
    assert parsed.hook_banner_sec == 1.35

    parsed_blank = EpisodeAssembler._parse_spec_dict(
        {
            "acts": [{"video_path": "act1.mp4"}],
            "audio_path": "bgm.wav",
            "output_mp4_path": "final.mp4",
            "hook_banner_text": "   ",
            "hook_banner_sec": 0.0,
        },
        base_dir=tmp_path,
    )
    assert parsed_blank.hook_banner_text is None
    assert parsed_blank.hook_banner_sec == 0.0

    # Pre-rendered 1080p RGBA patch must stay compact (< 1 MiB) and leave inactive frames untouched
    patch_1080 = render_hook_banner_rgba("⚡ 高能预警：深夜机房突然开摇！", frame_width=1920, frame_height=1080)
    assert patch_1080 is not None
    assert patch_1080.ndim == 3 and patch_1080.shape[2] == 4 and patch_1080.dtype == np.uint8
    assert patch_1080.nbytes < 1024 * 1024

    base_frame = np.full((1080, 1920, 3), (45, 70, 120), dtype=np.uint8)
    base_snapshot = base_frame.copy()
    f_pop = apply_hook_banner_overlay(base_frame, patch_1080, t_sec=0.0, hook_banner_sec=1.6)
    f_steady = apply_hook_banner_overlay(base_frame, patch_1080, t_sec=0.25, hook_banner_sec=1.6)
    f_inactive = apply_hook_banner_overlay(base_frame, patch_1080, t_sec=1.6, hook_banner_sec=1.6)

    assert np.array_equal(base_frame, base_snapshot)
    assert f_inactive is base_frame
    assert not np.array_equal(f_pop[:180, 560:1360], base_frame[:180, 560:1360])
    assert not np.array_equal(f_steady[:180, 560:1360], base_frame[:180, 560:1360])
    assert not np.array_equal(f_pop[:180, 560:1360], f_steady[:180, 560:1360])
    assert np.array_equal(f_steady[240:, :], base_frame[240:, :])

    # End-to-end streaming assembly via JSON spec: active window (t < 0.35s) vs clean tail (t >= 0.40s)
    act_vid = tmp_path / "hook_act_24fps.mp4"
    _write_synthetic_video(act_vid, width=640, height=360, fps=24, n_frames=18)
    aud_wav = tmp_path / "hook_track.wav"
    _write_test_wav(aud_wav, dur_sec=0.85)
    out_mp4 = tmp_path / "hook_assembled_60fps.mp4"
    spec_json = tmp_path / "episode_spec.json"
    spec_json.write_text(
        json.dumps(
            {
                "acts": [{"video_path": act_vid.name}],
                "audio_path": aud_wav.name,
                "output_mp4_path": out_mp4.name,
                "target_fps": 60.0,
                "width": 640,
                "height": 360,
                "hook_banner_text": "高能预警：下一秒丝滑开摇！",
                "hook_banner_sec": 0.35,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    res = EpisodeAssembler.assemble_from_json(spec_json)
    assert out_mp4.exists()
    assert res["frames"] >= 40

    cap = cv2.VideoCapture(str(out_mp4))
    assert cap.isOpened()
    decoded_frames: list[np.ndarray] = []
    try:
        while True:
            ok, frm = cap.read()
            if not ok:
                break
            decoded_frames.append(frm)
    finally:
        cap.release()

    assert len(decoded_frames) >= 36
    for idx in range(1, 18):
        frm = decoded_frames[idx]
        ref_bg = frm[15:52, 10:60].astype(np.float32).mean(axis=(0, 1))
        top_center_diff = float(np.abs(frm[15:52, 230:410].astype(np.float32) - ref_bg).mean())
        assert top_center_diff > 18.0, f"Expected active hook banner at frame {idx}, got diff={top_center_diff:.2f}"

    for idx in range(24, len(decoded_frames)):
        frm = decoded_frames[idx]
        ref_bg = frm[15:52, 10:60].astype(np.float32).mean(axis=(0, 1))
        top_center_diff = float(np.abs(frm[15:52, 230:410].astype(np.float32) - ref_bg).mean())
        assert top_center_diff < 5.0, (
            f"Expected un-overlaid frame {idx} after hook_banner_sec, got diff={top_center_diff:.2f}"
        )


def test_telemetry_attribution_cli_and_beat_punch_pacing(tmp_path: Path) -> None:
    """Verifies K3 telemetry cohort attribution (zero PII), cli.py benchmark --attribution, and Beat Punch-In cuts."""
    snap_json = tmp_path / "bilibili_latest.json"
    snap_payload = {
        "timestamp": "2026-11-17T02:00:00+08:00",
        "account": {
            "uid": "999888777",
            "uname": "synthetic_owner",
            "level": 5,
            "follower": 15,
        },
        "archives": [
            {
                "bvid": "BV121sw62EGg",
                "title": "【DeepSeek大肥鱼整活】司凤战损版雨爱×邦吧星奇摇 @synthetic_owner",
                "state": 0,
                "stat": {"view": 126, "like": 6},
                "diagnose": {"tm_stars": 3.7, "crash_rate_pct": 0.0, "full_play_ratio_pct": 58.0},
            },
            {
                "bvid": "BV18AWC6YEPa",
                "title": "【DeepSeek蓝色大肥鱼】后台监控抓拍机房偷跳舞",
                "state": 0,
                "stat": {"view": 11, "like": 1},
                "diagnose": {"tm_stars": 2.0, "crash_rate_pct": 45.45, "full_play_ratio_pct": 54.08},
            },
            {
                "bvid": "BV1Uy4j6hE1T",
                "title": "【DeepSeek蓝色大肥鱼】连夜肝出60帧女仆热舞",
                "state": 0,
                "stat": {"view": 98, "like": 13},
                "diagnose": {"tm_stars": 5.0, "crash_rate_pct": 43.8, "full_play_ratio_pct": 52.63},
            },
            {
                "bvid": "BV1nAWy6pEfZ",
                "title": "【3D手办弱音科普】避开CI/CD三大玄学坑点",
                "state": 0,
                "stat": {"view": 43, "like": 0},
                "diagnose": {"tm_stars": 2.0, "crash_rate_pct": 72.22, "full_play_ratio_pct": 71.42},
            },
            {
                "bvid": "BV1vKWb6NE9f",
                "title": "【3D手办2B硬核科普】秒解大模型API报错401/404",
                "state": 0,
                "stat": {"view": 52, "like": 1},
                "diagnose": {"tm_stars": 3.3, "crash_rate_pct": 63.63, "full_play_ratio_pct": 40.32},
            },
            {
                "bvid": "BV18r4j6YEeu",
                "title": "【3D能代硬核科普】拆解Transformer底层原理",
                "state": 0,
                "stat": {"view": 8, "like": 0},
                "diagnose": {"tm_stars": 2.0, "crash_rate_pct": 20.0, "full_play_ratio_pct": 34.85},
            },
            {
                "bvid": "BV18AWC6YE3M",
                "title": "【早八弱音整活】樱花天台狂跳《李羲承进行曲》",
                "state": -40,
                "stat": {"view": 0, "like": 0},
                "diagnose": {},
            },
        ],
    }
    snap_json.write_text(json.dumps(snap_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    engine = CompetitorBenchmarkEngine(root_dir=tmp_path)
    attr = engine.analyze_telemetry_attribution(snap_json)
    serialized = json.dumps(attr, ensure_ascii=False)
    assert "999888777" not in serialized
    assert "synthetic_owner" not in serialized
    assert attr["published_count"] == 6
    assert attr["scheduled_count"] == 1

    vivid = attr["cohorts"]["vivid_entertainment"]
    legacy = attr["cohorts"]["legacy_whiteboard_tech"]
    assert vivid["count"] == 3
    assert legacy["count"] == 3
    assert vivid["avg_views"] == 78.33
    assert legacy["avg_views"] == 34.33
    assert vivid["like_rate_pct"] > legacy["like_rate_pct"]
    assert vivid["avg_tm_stars"] > legacy["avg_tm_stars"]
    assert vivid["avg_crash_rate_pct"] == 29.75
    assert legacy["avg_crash_rate_pct"] == 51.95
    assert attr["deltas"]["crash_rate_pct_diff"] < -20.0
    assert attr["top_episode"]["bvid"] == "BV121sw62EGg"
    assert "| 新娱乐高明度热舞/整活赛道 |" in attr["markdown_summary"]

    # CLI: cli.py benchmark --attribution (--project omitted) in Markdown and JSON modes
    cli_md = subprocess.run(
        [
            sys.executable,
            str(CONTENTFLOW_ROOT / "cli.py"),
            "benchmark",
            "--attribution",
            "--analytics-json",
            str(snap_json),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "发布后流水归因对比报告" in cli_md.stdout
    assert "999888777" not in cli_md.stdout
    assert "synthetic_owner" not in cli_md.stdout

    cli_json = subprocess.run(
        [
            sys.executable,
            str(CONTENTFLOW_ROOT / "cli.py"),
            "benchmark",
            "--attribution",
            "--analytics-json",
            str(snap_json),
            "--json",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    cli_parsed = json.loads(cli_json.stdout)
    assert cli_parsed["published_count"] == 6
    assert cli_parsed["deltas"]["avg_views_diff"] == 44.0

    # Beat Punch-In (1.32x zoom cuts on identical color palette) vs locked 1.0x wide camera
    fps = 24
    n_frames = 108  # 4.5s -> 1.0s shot intervals @ 120 BPM, beats_per_shot=2 (cuts at 1s, 2s, 3s, 4s)
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")  # type: ignore[attr-defined]
    wide_mp4 = tmp_path / "stage_wide.mp4"
    punch_mp4 = tmp_path / "stage_punch.mp4"
    vw_wide = cv2.VideoWriter(str(wide_mp4), fourcc, float(fps), (640, 360))
    vw_punch = cv2.VideoWriter(str(punch_mp4), fourcc, float(fps), (640, 360))
    assert vw_wide.isOpened() and vw_punch.isOpened()
    try:
        for i in range(n_frames):
            stage = np.full((360, 640, 3), (36, 44, 72), dtype=np.uint8)
            for px in range(40, 640, 64):
                stage[:, px : px + 10] = (85, 130, 210)
            for py in range(36, 360, 48):
                stage[py : py + 5, :] = (70, 95, 160)
            sway = int(round(4.0 * math.sin(2.0 * math.pi * i / 24.0)))
            stage[68:332, 268 + sway : 372 + sway] = (235, 220, 140)
            stage[95:145, 295 + sway : 345 + sway] = (55, 75, 130)

            vw_wide.write(stage)
            punched = apply_beat_camera_framing(
                stage,
                t_act_sec=i / float(fps),
                bpm=120.0,
                punch_scale=1.32,
                focus_y_ratio=0.34,
                beats_per_shot=2,
            )
            vw_punch.write(punched)
    finally:
        vw_wide.release()
        vw_punch.release()

    pacing_wide = CompetitorBenchmarkEngine.measure_video_pacing(wide_mp4)
    pacing_punch = CompetitorBenchmarkEngine.measure_video_pacing(punch_mp4)
    assert pacing_wide["scene_cuts"] == 0.0
    assert pacing_punch["scene_cuts"] >= 3.0
    assert pacing_punch["zoom_or_spatial_cuts"] >= 3.0
    assert pacing_punch["cuts_per_10s"] >= 6.0


def test_default_analytics_snapshot_portability_and_env_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ensures DEFAULT_ANALYTICS_SNAPSHOT is portable (Path.home()) and honors CONTENTFLOW_ANALYTICS_SNAPSHOT."""
    fake_home = tmp_path / "fake_home"
    fake_home.mkdir()
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.delenv("CONTENTFLOW_ANALYTICS_SNAPSHOT", raising=False)

    expected_default = fake_home / ".contentflow" / "accounts" / "analytics" / "bilibili_latest.json"
    assert _resolve_default_analytics_snapshot() == expected_default

    # Whitespace-only env var falls back cleanly to ~/.contentflow/...
    monkeypatch.setenv("CONTENTFLOW_ANALYTICS_SNAPSHOT", "   ")
    assert _resolve_default_analytics_snapshot() == expected_default

    # Tilde expansion in CONTENTFLOW_ANALYTICS_SNAPSHOT
    monkeypatch.setenv("CONTENTFLOW_ANALYTICS_SNAPSHOT", "~/custom_analytics/snap.json")
    expected_env_snap = fake_home / "custom_analytics" / "snap.json"
    assert _resolve_default_analytics_snapshot() == expected_env_snap

    # Fresh import honors HOME and CONTENTFLOW_ANALYTICS_SNAPSHOT without hardcoded user paths
    env_default = {k: v for k, v in os.environ.items() if k != "CONTENTFLOW_ANALYTICS_SNAPSHOT"}
    env_default["HOME"] = str(fake_home)
    env_default["USERPROFILE"] = str(fake_home)
    proc_default = subprocess.run(
        [
            sys.executable,
            "-c",
            "from core.competitor_benchmark import DEFAULT_ANALYTICS_SNAPSHOT; print(DEFAULT_ANALYTICS_SNAPSHOT)",
        ],
        cwd=str(CONTENTFLOW_ROOT),
        env=env_default,
        capture_output=True,
        text=True,
        check=True,
    )
    assert Path(proc_default.stdout.strip()) == expected_default

    env_override = {**env_default, "CONTENTFLOW_ANALYTICS_SNAPSHOT": "~/custom_analytics/snap.json"}
    proc_override = subprocess.run(
        [
            sys.executable,
            "-c",
            "from core.competitor_benchmark import DEFAULT_ANALYTICS_SNAPSHOT; print(DEFAULT_ANALYTICS_SNAPSHOT)",
        ],
        cwd=str(CONTENTFLOW_ROOT),
        env=env_override,
        capture_output=True,
        text=True,
        check=True,
    )
    assert Path(proc_override.stdout.strip()) == expected_env_snap

    # analyze_telemetry_attribution() honors CONTENTFLOW_ANALYTICS_SNAPSHOT dynamically,
    # while explicit analytics_json_path takes precedence
    expected_env_snap.parent.mkdir(parents=True, exist_ok=True)
    expected_env_snap.write_text(
        json.dumps(
            {
                "timestamp": "2026-12-02T00:00:00+08:00",
                "account": {"uid": "<REDACTED>"},
                "archives": [
                    {
                        "bvid": "BV1env000001",
                        "title": "【测试热舞整活】环境变量覆盖样本",
                        "state": 0,
                        "stat": {"view": 120, "like": 12},
                        "diagnose": {"tm_stars": 4.5, "crash_rate_pct": 25.0, "full_play_ratio_pct": 60.0},
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    explicit_snap = tmp_path / "explicit.json"
    explicit_snap.write_text(
        json.dumps(
            {
                "timestamp": "2026-12-02T01:00:00+08:00",
                "account": {"uid": "<REDACTED>"},
                "archives": [
                    {
                        "bvid": "BV1exp000002",
                        "title": "【测试科普】显式参数优先样本",
                        "state": 0,
                        "stat": {"view": 50, "like": 5},
                        "diagnose": {"tm_stars": 3.0, "crash_rate_pct": 40.0, "full_play_ratio_pct": 45.0},
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    engine = CompetitorBenchmarkEngine(root_dir=tmp_path)
    env_report = engine.analyze_telemetry_attribution()
    assert env_report["published_count"] == 1
    assert env_report["top_episode"]["bvid"] == "BV1env000001"

    explicit_report = engine.analyze_telemetry_attribution(explicit_snap)
    assert explicit_report["published_count"] == 1
    assert explicit_report["top_episode"]["bvid"] == "BV1exp000002"


def test_episode_assembler_act_max_duration_sec_and_broken_pipe_handling(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verifies ActSpec.max_duration_sec clamping and graceful BrokenPipeError handling in EpisodeAssembler."""
    from unittest.mock import MagicMock

    act1 = tmp_path / "act1_long.mp4"
    act2 = tmp_path / "act2_long.mp4"
    _write_synthetic_video(act1, width=640, height=360, fps=24, n_frames=24)  # ~1.0s
    _write_synthetic_video(act2, width=640, height=360, fps=24, n_frames=24)  # ~1.0s

    # 1. _parse_spec_dict parses max_duration_sec and rejects non-positive values
    parsed = EpisodeAssembler._parse_spec_dict(
        {
            "acts": [
                {"video_path": act1.name, "max_duration_sec": 0.2},
                {"video_path": act2.name, "max_duration_sec": 0.25},
            ],
            "audio_path": "bgm.wav",
            "output_mp4_path": "clamped.mp4",
            "target_fps": 60.0,
            "width": 640,
            "height": 360,
        },
        base_dir=tmp_path,
    )
    assert parsed.acts[0].max_duration_sec == 0.2
    assert parsed.acts[1].max_duration_sec == 0.25

    with pytest.raises(ValueError, match="max_duration_sec"):
        EpisodeAssembler._parse_spec_dict(
            {
                "acts": [{"video_path": act1.name, "max_duration_sec": 0.0}],
                "audio_path": "bgm.wav",
                "output_mp4_path": "bad.mp4",
            },
            base_dir=tmp_path,
        )

    # 2. stream_interpolated_60fps clamps emitted frames to int(round(max_duration_sec * target_fps))
    n_in, src_fps = probe_video_frame_info(act1)
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)  # type: ignore[attr-defined]
    clamped_frames = list(
        stream_interpolated_60fps(
            act1,
            n_in=n_in,
            src_fps=src_fps,
            dis=dis,
            target_fps=60.0,
            target_w=640,
            target_h=360,
            max_duration_sec=0.25,
        )
    )
    assert len(clamped_frames) == 15

    # 3. Full EpisodeAssembler with per-act max_duration_sec clamps both acts cleanly
    aud_long = tmp_path / "bgm_long.wav"
    _write_test_wav(aud_long, dur_sec=1.0)
    clamped_mp4 = tmp_path / "clamped_two_acts.mp4"
    res = EpisodeAssembler.assemble(
        EpisodeSpec(
            acts=[
                ActSpec(video_path=act1, max_duration_sec=0.20),
                ActSpec(video_path=act2, max_duration_sec=0.25),
            ],
            audio_path=aud_long,
            output_mp4_path=clamped_mp4,
            target_fps=60.0,
            width=640,
            height=360,
        )
    )
    assert clamped_mp4.exists()
    assert res["frames"] == 27  # 12 + 15
    assert res["act_start_times"] == [0.0, 0.2]

    # 4. Real FFmpeg -shortest where audio is much shorter than video completes cleanly without corruption
    aud_short = tmp_path / "bgm_short.wav"
    _write_test_wav(aud_short, dur_sec=0.15)
    short_mp4 = tmp_path / "shortest_ok.mp4"
    res_short = EpisodeAssembler.assemble(
        EpisodeSpec(
            acts=[ActSpec(video_path=act1), ActSpec(video_path=act2)],
            audio_path=aud_short,
            output_mp4_path=short_mp4,
            target_fps=60.0,
            width=640,
            height=360,
        )
    )
    assert short_mp4.exists()
    assert res_short["frames"] > 0
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(short_mp4)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert float(json.loads(probe.stdout)["format"]["duration"]) > 0.0

    # 5. Deterministic mocked BrokenPipeError on stdin.write + stdin.close:
    #    - returncode == 0 -> finishes cleanly via communicate() and NEVER calls proc.kill()
    #    - returncode != 0 -> surfaces FFmpeg stderr as RuntimeError
    class _FakeStdin:
        def __init__(self, fail_after: int) -> None:
            self.writes = 0
            self.closed = False
            self.fail_after = fail_after

        def write(self, _data: bytes) -> int:
            if self.writes >= self.fail_after:
                raise BrokenPipeError("simulated -shortest EPIPE")
            self.writes += 1
            return len(_data)

        def close(self) -> None:
            self.closed = True
            raise BrokenPipeError("flush after EPIPE")

    def _make_fake_proc(returncode: int, stderr_bytes: bytes) -> MagicMock:
        proc = MagicMock()
        proc.stdin = _FakeStdin(fail_after=4)
        proc.returncode = returncode
        proc.communicate.return_value = (None, stderr_bytes)
        proc.poll.return_value = returncode
        return proc

    ok_proc = _make_fake_proc(0, b"")
    monkeypatch.setattr("core.episode_assembler.subprocess.Popen", lambda *a, **kw: ok_proc)
    res_epipe_ok = EpisodeAssembler.assemble(
        EpisodeSpec(
            acts=[ActSpec(video_path=act1)],
            audio_path=aud_short,
            output_mp4_path=tmp_path / "mock_epipe_ok.mp4",
            target_fps=60.0,
            width=640,
            height=360,
        )
    )
    assert res_epipe_ok["frames"] == 4
    assert ok_proc.communicate.call_count == 1
    assert ok_proc.kill.call_count == 0

    fail_proc = _make_fake_proc(1, b"mock encoder fatal error")
    monkeypatch.setattr("core.episode_assembler.subprocess.Popen", lambda *a, **kw: fail_proc)
    with pytest.raises(RuntimeError, match="mock encoder fatal error"):
        EpisodeAssembler.assemble(
            EpisodeSpec(
                acts=[ActSpec(video_path=act1)],
                audio_path=aud_short,
                output_mp4_path=tmp_path / "mock_epipe_fail.mp4",
                target_fps=60.0,
                width=640,
                height=360,
            )
        )
    assert fail_proc.communicate.call_count == 1
    assert fail_proc.kill.call_count == 0
