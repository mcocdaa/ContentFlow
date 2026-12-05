"""Declarative shot-windowed voiceover, synced UTF-8 SRT, and sidechain-ducked BGM compiler.

Replaces per-episode `synth_ep*_voice.py` copy-paste scripts with one declarative JSON
dialogue manifest (`dialogue.json`). Guarantees zero line overlap across shot windows,
pitch-preserving WSOLA `atempo` capped at `<= 1.18x` (hard `ValueError` above cap — never
`np.interp`), exact `48kHz` stereo timeline mixing, sidechain-ducked BGM, and `-14.0 LUFS`
master loudness normalization.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import os
from pathlib import Path
import subprocess
import tempfile
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

DEFAULT_MAX_TEMPO_RATIO = 1.18
DEFAULT_LINE_GAP_SEC = 0.16
DEFAULT_BGM_DB = -16.0
DEFAULT_TARGET_LUFS = -14.0
DEFAULT_VOICE_LUFS = -16.0
DEFAULT_VOICE_VOLUME = 1.18


def _resolve_base_dir(manifest_path: Path) -> Path:
    parent = manifest_path.resolve().parent
    if parent.name == "audio" and parent.parent.name == "assets":
        return parent.parent.parent
    if parent.name == "assets":
        return parent.parent
    return parent


def _resolve_rel_path(base_dir: Path, raw_path: str) -> Path:
    candidate = Path(raw_path)
    return candidate if candidate.is_absolute() else (base_dir / candidate)


def _display_rel_path(base_dir: Path, target: Path) -> str:
    """Returns a portable project-relative path (avoiding host `/home/<user>/` leaks)."""
    try:
        return target.resolve().relative_to(base_dir.resolve()).as_posix()
    except ValueError:
        return target.name


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def _is_unsafe_line_id(lid: str) -> bool:
    """Returns True if `lid` is empty or contains path separators/traversal tokens."""
    if not lid or lid in {".", ".."}:
        return True
    if "/" in lid or "\\" in lid or "\x00" in lid or ".." in lid:
        return True
    return Path(lid).name != lid


def format_srt_timestamp(seconds: float) -> str:
    """Formats seconds into SubRip `HH:MM:SS,mmm` timestamp format."""
    ms = max(0, int(round(float(seconds) * 1000.0)))
    hours, rem = divmod(ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, millis = divmod(rem, 1_000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def render_srt(
    entries: Sequence[Mapping[str, Any]],
    *,
    total_duration_sec: Optional[float] = None,
) -> str:
    """Renders ordered timeline entries into clean UTF-8 SubRip (`.srt`) content."""
    blocks: List[str] = []
    max_t = max(0.0, float(total_duration_sec)) if total_duration_sec is not None else None
    soft_cap = max(0.0, max_t - 0.1) if max_t is not None else None
    for idx, entry in enumerate(entries, start=1):
        start = max(0.0, float(entry["start"]))
        end = float(entry["end"])
        if max_t is not None:
            if start > max_t:
                start = max(0.0, max_t - 0.05)
            if soft_cap is not None and soft_cap > start:
                end = min(soft_cap, end)
            else:
                end = min(max_t, end)
            if end <= start:
                end = min(max_t, start + 0.05)
                if end <= start and max_t > 0.0:
                    start = max(0.0, max_t - 0.05)
                    end = max_t
        elif end <= start:
            end = start + 0.05

        raw_sub = entry.get("subtitle")
        sub_cand = str(raw_sub).strip() if raw_sub is not None else ""
        raw_txt = entry.get("text")
        txt_cand = str(raw_txt).strip() if raw_txt is not None else ""
        subtitle = sub_cand or txt_cand
        blocks.append(f"{idx}\n{format_srt_timestamp(start)} --> {format_srt_timestamp(end)}\n{subtitle}\n")
    return "\n".join(blocks)


def compute_shot_atempo(
    window_start: float,
    window_end: float,
    raw_durations: Sequence[float],
    *,
    gap_sec: float = DEFAULT_LINE_GAP_SEC,
    max_tempo_ratio: float = DEFAULT_MAX_TEMPO_RATIO,
) -> float:
    """Computes uniform pitch-preserving WSOLA `atempo` for one shot window; raises `ValueError` above cap."""
    start = float(window_start)
    end = float(window_end)
    if end <= start:
        raise ValueError(f"Shot window [{start:.2f}, {end:.2f}] must have end > start.")
    gap = float(gap_sec)
    if gap < 0.0:
        raise ValueError(f"gap_sec={gap} must be >= 0.0.")
    if not raw_durations:
        return 1.0
    if any(float(d) <= 0.0 for d in raw_durations):
        raise ValueError(f"Shot [{start:.2f}, {end:.2f}] has non-positive raw line duration: {list(raw_durations)}")

    avail_speech = (end - start) - gap * max(0, len(raw_durations) - 1)
    if avail_speech <= 0.0:
        raise ValueError(
            f"Shot [{start:.2f}, {end:.2f}] has no speech budget after {len(raw_durations) - 1} gaps of {gap:.2f}s."
        )

    total_raw = sum(float(d) for d in raw_durations)
    if total_raw <= avail_speech:
        return 1.0

    atempo = total_raw / avail_speech
    cap = float(max_tempo_ratio)
    if atempo > cap:
        raise ValueError(
            f"Shot [{start:.2f}, {end:.2f}] requires WSOLA atempo={atempo:.3f} > max_tempo_ratio={cap:.2f} "
            f"(raw={total_raw:.2f}s, available={avail_speech:.2f}s). "
            "Shorten dialogue or widen the shot window instead of speeding up beyond the natural-pitch ceiling."
        )
    return atempo


def ffprobe_duration(media_path: Path) -> float:
    """Measures exact media duration in seconds using `ffprobe`."""
    out = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(media_path),
        ],
        text=True,
    ).strip()
    return float(out)


def _default_ffmpeg_run(cmd: List[str]) -> None:
    subprocess.run(cmd, check=True)


async def _edge_tts_save_async(
    text: str,
    voice: str,
    rate: str,
    pitch: str,
    output_path: Path,
    *,
    proxy: Optional[str] = None,
    max_attempts: int = 4,
) -> None:
    import edge_tts

    output_path.parent.mkdir(parents=True, exist_ok=True)
    last_err: Optional[Exception] = None
    for attempt in range(max(1, int(max_attempts))):
        try:
            comm = edge_tts.Communicate(text, voice=voice, rate=rate, pitch=pitch, proxy=proxy)
            await comm.save(str(output_path))
            return
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            if attempt + 1 < max_attempts:
                await asyncio.sleep(1.5 * (attempt + 1))
    assert last_err is not None
    raise last_err


def _make_default_synthesizer(proxy: Optional[str]) -> Callable[[str, str, str, str, Path], None]:
    def _synth(text: str, voice: str, rate: str, pitch: str, output_path: Path) -> None:
        asyncio.run(_edge_tts_save_async(text, voice, rate, pitch, output_path, proxy=proxy))

    return _synth


def _load_manifest_raw(manifest_path: Path | str) -> tuple[Path, Path, Dict[str, Any]]:
    path = Path(manifest_path)
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(f"Dialogue manifest not found: {path}")
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Dialogue manifest root must be a JSON object: {path.name}")
    return path.resolve(), _resolve_base_dir(path), raw


def validate_dialogue_manifest(
    manifest_path: Path | str,
    *,
    max_tempo_ratio: Optional[float] = None,
    gap_sec: Optional[float] = None,
) -> Dict[str, Any]:
    """Validates a declarative `dialogue.json` manifest before synthesizing any audio."""
    _, base_dir, raw = _load_manifest_raw(manifest_path)

    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []

    total_dur_raw = raw.get("total_duration_sec")
    total_dur = 0.0
    if total_dur_raw is None:
        errors.append({"code": "MISSING_DURATION", "target": "root", "message": "Missing 'total_duration_sec'."})
    else:
        try:
            total_dur = float(total_dur_raw)
        except (TypeError, ValueError):
            errors.append(
                {
                    "code": "INVALID_DURATION",
                    "target": "root",
                    "message": f"total_duration_sec must be numeric, got {total_dur_raw!r}.",
                }
            )
        else:
            if total_dur <= 0.0:
                errors.append(
                    {
                        "code": "INVALID_DURATION",
                        "target": "root",
                        "message": f"total_duration_sec={total_dur} must be positive.",
                    }
                )

    raw_tempo = max_tempo_ratio if max_tempo_ratio is not None else raw.get("max_tempo_ratio", DEFAULT_MAX_TEMPO_RATIO)
    try:
        eff_tempo = float(raw_tempo)
    except (TypeError, ValueError):
        errors.append(
            {
                "code": "INVALID_MAX_TEMPO",
                "target": "root",
                "message": f"max_tempo_ratio must be numeric, got {raw_tempo!r}.",
            }
        )
    else:
        if not (1.0 < eff_tempo <= 2.0):
            errors.append(
                {
                    "code": "INVALID_MAX_TEMPO",
                    "target": "root",
                    "message": f"max_tempo_ratio={eff_tempo} must be within (1.0, 2.0].",
                }
            )

    raw_gap = gap_sec if gap_sec is not None else raw.get("gap_sec", DEFAULT_LINE_GAP_SEC)
    try:
        eff_gap = float(raw_gap)
    except (TypeError, ValueError):
        errors.append(
            {
                "code": "INVALID_GAP_SEC",
                "target": "root",
                "message": f"gap_sec must be numeric, got {raw_gap!r}.",
            }
        )
    else:
        if eff_gap < 0.0:
            errors.append(
                {
                    "code": "INVALID_GAP_SEC",
                    "target": "root",
                    "message": f"gap_sec={eff_gap} must be >= 0.0.",
                }
            )

    output_wav = str(raw.get("output_wav") or "").strip()
    output_srt = str(raw.get("output_srt") or "").strip()
    if not output_wav:
        errors.append({"code": "MISSING_OUTPUT_WAV", "target": "root", "message": "Missing 'output_wav'."})
    if not output_srt:
        errors.append({"code": "MISSING_OUTPUT_SRT", "target": "root", "message": "Missing 'output_srt'."})

    bgm_raw = raw.get("bgm_path")
    has_bgm = bool(str(bgm_raw or "").strip())
    if has_bgm:
        bgm_file = _resolve_rel_path(base_dir, str(bgm_raw).strip())
        if not bgm_file.is_file():
            warnings.append(
                {
                    "code": "BGM_NOT_ON_DISK",
                    "target": "bgm_path",
                    "message": f"Declared bgm_path '{bgm_raw}' does not exist yet on disk.",
                }
            )

    voices = raw.get("voices")
    valid_speakers: set[str] = set()
    if not isinstance(voices, dict) or not voices:
        errors.append(
            {"code": "MISSING_VOICES", "target": "voices", "message": "'voices' must be a non-empty speaker mapping."}
        )
    else:
        for spk, spec in voices.items():
            spk_name = str(spk).strip()
            if not isinstance(spec, dict) or not str(spec.get("voice") or "").strip():
                errors.append(
                    {
                        "code": "INVALID_VOICE_SPEC",
                        "target": f"voices:{spk_name}",
                        "message": f"Voice entry for speaker '{spk_name}' must be an object with non-empty 'voice'.",
                    }
                )
            else:
                valid_speakers.add(spk_name)

    shots = raw.get("shots")
    line_count = 0
    seen_line_ids: set[str] = set()
    prev_end = 0.0

    if not isinstance(shots, list) or not shots:
        errors.append({"code": "MISSING_SHOTS", "target": "shots", "message": "'shots' must be a non-empty array."})
    else:
        for s_idx, shot in enumerate(shots):
            target = f"shot[{s_idx}]"
            if not isinstance(shot, dict):
                errors.append({"code": "INVALID_SHOT", "target": target, "message": f"{target} must be an object."})
                continue

            window = shot.get("window")
            if not isinstance(window, list) or len(window) != 2:
                errors.append(
                    {
                        "code": "INVALID_WINDOW",
                        "target": target,
                        "message": f"{target} must specify 'window': [start_sec, end_sec].",
                    }
                )
            else:
                try:
                    w_start = float(window[0])
                    w_end = float(window[1])
                except (TypeError, ValueError):
                    errors.append(
                        {
                            "code": "INVALID_WINDOW",
                            "target": target,
                            "message": f"{target} window bounds must be numeric.",
                        }
                    )
                else:
                    if w_start < 0.0 or w_end <= w_start:
                        errors.append(
                            {
                                "code": "INVALID_WINDOW",
                                "target": target,
                                "message": f"{target} window [{w_start}, {w_end}] must satisfy 0 <= start < end.",
                            }
                        )
                    if total_dur > 0.0 and w_end > total_dur:
                        errors.append(
                            {
                                "code": "WINDOW_EXCEEDS_DURATION",
                                "target": target,
                                "message": f"{target} window end {w_end}s exceeds total_duration_sec={total_dur}s.",
                            }
                        )
                    if s_idx > 0 and w_start < prev_end - 1e-6:
                        errors.append(
                            {
                                "code": "OVERLAPPING_WINDOW",
                                "target": target,
                                "message": (
                                    f"{target} starts at {w_start:.2f}s before previous shot ends at {prev_end:.2f}s."
                                ),
                            }
                        )
                    prev_end = max(prev_end, w_end)

            lines = shot.get("lines")
            if not isinstance(lines, list) or not lines:
                errors.append(
                    {
                        "code": "EMPTY_SHOT_LINES",
                        "target": target,
                        "message": f"{target} must contain a non-empty 'lines' array.",
                    }
                )
                continue

            for l_idx, line in enumerate(lines):
                l_target = f"{target}.lines[{l_idx}]"
                if not isinstance(line, dict):
                    errors.append(
                        {"code": "INVALID_LINE", "target": l_target, "message": f"{l_target} must be an object."}
                    )
                    continue
                lid = str(line.get("id") or "").strip()
                if not lid:
                    errors.append({"code": "MISSING_LINE_ID", "target": l_target, "message": f"{l_target} missing id."})
                elif _is_unsafe_line_id(lid):
                    errors.append(
                        {
                            "code": "INVALID_LINE_ID",
                            "target": l_target,
                            "message": f"{l_target} id '{lid}' must not contain path separators or traversal segments.",
                        }
                    )
                elif lid in seen_line_ids:
                    errors.append(
                        {"code": "DUPLICATE_LINE_ID", "target": l_target, "message": f"Duplicate line id '{lid}'."}
                    )
                else:
                    seen_line_ids.add(lid)

                text = str(line.get("text") or "").strip()
                if not text:
                    errors.append(
                        {"code": "EMPTY_LINE_TEXT", "target": l_target, "message": f"{l_target} has empty text."}
                    )

                speaker = str(line.get("speaker") or "").strip()
                explicit_voice = str(line.get("voice") or "").strip()
                if not explicit_voice and speaker not in valid_speakers:
                    errors.append(
                        {
                            "code": "UNKNOWN_SPEAKER",
                            "target": l_target,
                            "message": f"{l_target} references unknown speaker '{speaker}' (not in 'voices').",
                        }
                    )
                line_count += 1

    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "total_duration_sec": total_dur,
        "shot_count": len(shots) if isinstance(shots, list) else 0,
        "line_count": line_count,
        "speakers": sorted(valid_speakers),
        "has_bgm": has_bgm,
    }


def _invoke_synthesizer(
    synth_fn: Callable[..., Any],
    text: str,
    voice: str,
    rate: str,
    pitch: str,
    output_path: Path,
) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    result = synth_fn(text, voice, rate, pitch, output_path)
    if inspect.iscoroutine(result):
        asyncio.run(result)


def compile_episode_voice(
    manifest_path: Path | str,
    *,
    dry_run: bool = False,
    max_tempo_ratio: Optional[float] = None,
    gap_sec: Optional[float] = None,
    proxy: Optional[str] = None,
    synthesizer: Optional[Callable[..., Any]] = None,
    probe_duration_fn: Optional[Callable[[Path], float]] = None,
    ffmpeg_runner: Optional[Callable[[List[str]], None]] = None,
) -> Dict[str, Any]:
    """Compiles a declarative `dialogue.json` into a 48kHz stereo timeline WAV, UTF-8 SRT, and ducked BGM mix."""
    validation = validate_dialogue_manifest(manifest_path, max_tempo_ratio=max_tempo_ratio, gap_sec=gap_sec)
    if not validation["ok"]:
        if dry_run:
            return {
                "ok": False,
                "status": "validation_failed",
                "dry_run": True,
                "validation": validation,
            }
        msgs = [str(e.get("message") or e) for e in validation["errors"]]
        raise ValueError(f"Dialogue manifest validation failed ({len(msgs)} error(s)): {'; '.join(msgs[:5])}")

    _, base_dir, raw = _load_manifest_raw(manifest_path)

    total_duration = float(raw["total_duration_sec"])
    eff_max_tempo = float(
        max_tempo_ratio if max_tempo_ratio is not None else raw.get("max_tempo_ratio", DEFAULT_MAX_TEMPO_RATIO)
    )
    eff_gap = float(gap_sec if gap_sec is not None else raw.get("gap_sec", DEFAULT_LINE_GAP_SEC))
    if eff_gap < 0.0:
        raise ValueError(f"gap_sec={eff_gap} must be >= 0.0.")
    bgm_db = float(raw.get("bgm_db", DEFAULT_BGM_DB))
    target_lufs = float(raw.get("target_lufs", DEFAULT_TARGET_LUFS))
    voice_lufs = float(raw.get("voice_lufs", DEFAULT_VOICE_LUFS))
    voice_volume = float(raw.get("voice_volume", DEFAULT_VOICE_VOLUME))
    eff_proxy = proxy if proxy is not None else (str(raw["proxy"]).strip() if raw.get("proxy") else None)

    output_wav = _resolve_rel_path(base_dir, str(raw["output_wav"]).strip())
    output_srt = _resolve_rel_path(base_dir, str(raw["output_srt"]).strip())
    bgm_raw = str(raw.get("bgm_path") or "").strip()
    bgm_path: Optional[Path] = _resolve_rel_path(base_dir, bgm_raw) if bgm_raw else None

    lines_dir_raw = str(raw.get("lines_dir") or "").strip()
    lines_dir = _resolve_rel_path(base_dir, lines_dir_raw) if lines_dir_raw else (output_wav.parent / "lines")
    timeline_raw = str(raw.get("timeline_json") or "").strip()
    timeline_path = (
        _resolve_rel_path(base_dir, timeline_raw) if timeline_raw else (output_wav.parent / "voice_timeline.json")
    )
    voiceover_raw = str(raw.get("voiceover_wav") or "").strip()
    voiceover_wav = (
        _resolve_rel_path(base_dir, voiceover_raw)
        if voiceover_raw
        else (output_wav.parent / f"{output_wav.stem}_voiceover.wav")
    )

    if dry_run:
        return {
            "ok": True,
            "status": "dry_run",
            "dry_run": True,
            "total_duration_sec": total_duration,
            "max_tempo_ratio": eff_max_tempo,
            "gap_sec": eff_gap,
            "bgm_db": bgm_db,
            "target_lufs": target_lufs,
            "output_wav": _display_rel_path(base_dir, output_wav),
            "output_srt": _display_rel_path(base_dir, output_srt),
            "bgm_path": _display_rel_path(base_dir, bgm_path) if bgm_path is not None else None,
            "bgm_exists": bgm_path.is_file() if bgm_path is not None else None,
            "shot_count": validation["shot_count"],
            "line_count": validation["line_count"],
            "validation": validation,
        }

    if bgm_path is not None and not bgm_path.is_file():
        raise FileNotFoundError(
            f"BGM file not found: '{bgm_raw}'. Fetch a royalty-free track via `cli.py fetch-bgm` first."
        )

    output_wav.parent.mkdir(parents=True, exist_ok=True)
    lines_dir.mkdir(parents=True, exist_ok=True)
    lines_dir_resolved = lines_dir.resolve()
    output_srt.parent.mkdir(parents=True, exist_ok=True)

    synth_fn = synthesizer or _make_default_synthesizer(eff_proxy)
    probe_fn = probe_duration_fn or ffprobe_duration
    run_ffmpeg = ffmpeg_runner or _default_ffmpeg_run
    voices_map: Mapping[str, Mapping[str, Any]] = raw["voices"]

    meta: List[Dict[str, Any]] = []
    max_atempo_used = 1.0

    for shot in raw["shots"]:
        s_start = float(shot["window"][0])
        s_end = float(shot["window"][1])
        raw_items: List[Dict[str, Any]] = []

        for line in shot["lines"]:
            lid = str(line["id"]).strip()
            if _is_unsafe_line_id(lid):
                raise ValueError(f"Unsafe dialogue line id '{lid}': path separators and traversal are forbidden.")
            speaker = str(line.get("speaker") or "").strip()
            voice_spec = voices_map.get(speaker, {})
            voice_name = str(line.get("voice") or voice_spec.get("voice") or "").strip()
            rate = str(line.get("rate") or voice_spec.get("rate") or "+0%").strip()
            pitch = str(line.get("pitch") or voice_spec.get("pitch") or "+0Hz").strip()
            base_text = str(line["text"]).strip()
            raw_spoken = line.get("spoken")
            spoken_cand = str(raw_spoken).strip() if raw_spoken is not None else ""
            spoken_text = spoken_cand or base_text
            raw_subtitle = line.get("subtitle")
            subtitle_cand = str(raw_subtitle).strip() if raw_subtitle is not None else ""
            subtitle_text = subtitle_cand or base_text

            raw_audio = (lines_dir_resolved / f"{lid}.mp3").resolve()
            if raw_audio.parent != lines_dir_resolved:
                raise ValueError(f"Dialogue line id '{lid}' resolves outside lines_dir.")
            raw_audio.unlink(missing_ok=True)
            _invoke_synthesizer(synth_fn, spoken_text, voice_name, rate, pitch, raw_audio)
            if not raw_audio.is_file() or raw_audio.stat().st_size == 0:
                raise RuntimeError(f"Synthesizer produced missing or 0-byte audio for line '{lid}': {raw_audio.name}")
            raw_dur = float(probe_fn(raw_audio))
            raw_items.append(
                {
                    "id": lid,
                    "speaker": speaker,
                    "voice": voice_name,
                    "raw_audio": raw_audio,
                    "raw_dur": raw_dur,
                    "subtitle": subtitle_text,
                }
            )

        atempo = compute_shot_atempo(
            s_start,
            s_end,
            [item["raw_dur"] for item in raw_items],
            gap_sec=eff_gap,
            max_tempo_ratio=eff_max_tempo,
        )
        max_atempo_used = max(max_atempo_used, atempo)

        cursor = s_start
        n_lines = len(raw_items)
        for l_idx, item in enumerate(raw_items):
            line_wav = (lines_dir_resolved / f"{item['id']}.wav").resolve()
            if line_wav.parent != lines_dir_resolved:
                raise ValueError(f"Dialogue line id '{item['id']}' resolves outside lines_dir.")
            remaining_after = n_lines - 1 - l_idx
            reserved_tail = sum(r["raw_dur"] / atempo for r in raw_items[l_idx + 1 :]) + remaining_after * eff_gap
            max_line_dur = max(0.0, (s_end - cursor) - reserved_tail)

            af_parts: List[str] = []
            if atempo > 1.0:
                af_parts.append(f"atempo={atempo:.6f}")
            af_parts.append("aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo")
            if max_line_dur > 0.0:
                af_parts.append(f"atrim=0:{max_line_dur:.6f},asetpts=PTS-STARTPTS")
            af = ",".join(af_parts)

            run_ffmpeg(
                [
                    "ffmpeg",
                    "-y",
                    "-v",
                    "error",
                    "-i",
                    str(item["raw_audio"]),
                    "-af",
                    af,
                    "-ar",
                    "48000",
                    "-ac",
                    "2",
                    "-c:a",
                    "pcm_s16le",
                    str(line_wav),
                ]
            )
            measured_dur = float(probe_fn(line_wav)) if line_wav.is_file() else (item["raw_dur"] / atempo)
            final_dur = min(measured_dur, max_line_dur)
            end_t = min(s_end, cursor + final_dur)
            final_dur = max(0.0, end_t - cursor)
            meta.append(
                {
                    "id": item["id"],
                    "speaker": item["speaker"],
                    "voice": item["voice"],
                    "start": round(cursor, 4),
                    "end": round(end_t, 4),
                    "duration": round(final_dur, 4),
                    "raw_duration": round(item["raw_dur"], 4),
                    "atempo": round(atempo, 4),
                    "wav": _display_rel_path(base_dir, line_wav),
                    "wav_abs": str(line_wav),
                    "subtitle": item["subtitle"],
                }
            )
            cursor = min(s_end, end_t + eff_gap)

    # Build exact 48kHz stereo voiceover timeline
    inputs: List[str] = ["-f", "lavfi", "-t", f"{total_duration:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
    filters: List[str] = []
    labels: List[str] = ["[0:a]"]
    for idx, entry in enumerate(meta, start=1):
        inputs.extend(["-i", str(entry["wav_abs"])])
        delay_ms = max(0, int(round(float(entry["start"]) * 1000.0)))
        line_dur = max(0.0, float(entry["duration"]))
        filters.append(
            f"[{idx}:a]atrim=0:{line_dur:.6f},asetpts=PTS-STARTPTS,"
            f"adelay={delay_ms}|{delay_ms},volume={voice_volume:.3f}[a{idx}]"
        )
        labels.append(f"[a{idx}]")

    vo_target = voice_lufs if bgm_path is not None else target_lufs
    filters.append(
        f"{''.join(labels)}amix=inputs={len(labels)}:duration=first:normalize=0,"
        f"loudnorm=I={vo_target:.1f}:TP=-1.5:LRA=9[vout]"
    )
    voice_dest = voiceover_wav if bgm_path is not None else output_wav
    run_ffmpeg(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            *inputs,
            "-filter_complex",
            ";".join(filters),
            "-map",
            "[vout]",
            "-t",
            f"{total_duration:.3f}",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(voice_dest),
        ]
    )

    if bgm_path is not None:
        fade_in_d = min(0.6, total_duration * 0.15)
        fade_out_d = min(1.8, total_duration * 0.25)
        fade_out_st = max(0.0, total_duration - fade_out_d)
        mix_filter = (
            "[0:a]asplit=2[vo_main][vo_sc];"
            f"[1:a]atrim=0:{total_duration:.3f},asetpts=PTS-STARTPTS,"
            f"afade=t=in:st=0:d={fade_in_d:.2f},"
            f"afade=t=out:st={fade_out_st:.2f}:d={fade_out_d:.2f},"
            f"volume={bgm_db:.2f}dB[bgm_raw];"
            "[bgm_raw][vo_sc]sidechaincompress=threshold=0.03:ratio=4.5:attack=35:release=240[bgm_duck];"
            f"[vo_main][bgm_duck]amix=inputs=2:duration=first:normalize=0,"
            f"loudnorm=I={target_lufs:.1f}:TP=-1.5:LRA=8[mix]"
        )
        run_ffmpeg(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-i",
                str(voiceover_wav),
                "-stream_loop",
                "-1",
                "-i",
                str(bgm_path),
                "-filter_complex",
                mix_filter,
                "-map",
                "[mix]",
                "-t",
                f"{total_duration:.3f}",
                "-ar",
                "48000",
                "-ac",
                "2",
                "-c:a",
                "pcm_s16le",
                str(output_wav),
            ]
        )

    srt_content = render_srt(meta, total_duration_sec=total_duration)
    _atomic_write_text(output_srt, srt_content)

    portable_lines = [{k: v for k, v in entry.items() if k != "wav_abs"} for entry in meta]
    timeline_payload = {
        "total_duration_sec": total_duration,
        "max_atempo_used": round(max_atempo_used, 4),
        "target_lufs": target_lufs,
        "bgm_db": bgm_db if bgm_path is not None else None,
        "output_wav": _display_rel_path(base_dir, output_wav),
        "output_srt": _display_rel_path(base_dir, output_srt),
        "lines": portable_lines,
    }
    _atomic_write_text(timeline_path, json.dumps(timeline_payload, ensure_ascii=False, indent=2) + "\n")

    return {
        "ok": True,
        "status": "compiled",
        "dry_run": False,
        "total_duration_sec": total_duration,
        "max_atempo_used": round(max_atempo_used, 4),
        "output_wav": _display_rel_path(base_dir, output_wav),
        "voiceover_wav": _display_rel_path(base_dir, voice_dest),
        "output_srt": _display_rel_path(base_dir, output_srt),
        "timeline_json": _display_rel_path(base_dir, timeline_path),
        "bgm_used": bgm_path is not None,
        "line_count": len(portable_lines),
        "lines": portable_lines,
    }
