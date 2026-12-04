#!/usr/bin/env python3
"""Synthesize Ep050 (零元修仙第2季第2集) shot-windowed zero-overlap voiceover + synced SRT + sidechain mix."""

from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
from pathlib import Path

import edge_tts

PROXY = "http://127.0.0.1:7890"
PROJ = Path("/home/mcocdaa/AI_CODE/ContentFlow/projects/050_modern_cultivation_s2_ep2")
AUDIO_DIR = PROJ / "assets" / "audio"
LINES_DIR = AUDIO_DIR / "lines"

TOTAL_DURATION = 67.0
MAX_ATEMPO = 1.15

SHOTS = [
    (
        0.20,
        9.80,
        [
            (
                "L01",
                "炼器少爷",
                "zh-CN-YunjianNeural",
                "+14%",
                "百万水晶炉在这，穷学生能炼元婴法宝？",
                "炼器少爷：百万拍卖水晶炉在这，普通学生也想炼元婴法宝？",
            ),
            (
                "L02",
                "林渊",
                "zh-CN-YunxiNeural",
                "+12%",
                "别急，二手电饭煲按煮饭键就行。",
                "林渊：少爷别急，我插上0元二手电饭煲，按煮饭键就行。",
            ),
        ],
    ),
    (
        10.15,
        22.80,
        [
            (
                "L03",
                "系统",
                "zh-CN-XiaoyiNeural",
                "+15%",
                "百万水晶炉三千八百瓦超载！",
                "系统：功率核验：百万水晶炉高达3800W，远超宿舍800W限流！",
            ),
            (
                "L04",
                "系统",
                "zh-CN-XiaoyiNeural",
                "+15%",
                "林渊零元电饭煲四百瓦恒温！",
                "系统：林渊¥0二手电饭煲仅400W恒温慢炖，稳居安全绿区！",
            ),
            (
                "L05",
                "林渊",
                "zh-CN-YunxiNeural",
                "+13%",
                "糙米焖饭省五十，储蓄一千四百八十五。",
                "林渊：剩糙米蒸汽焖饭顺手省外卖¥50，储蓄冲上¥1,485！",
            ),
        ],
    ),
    (
        23.15,
        32.80,
        [
            (
                "L06",
                "炼器少爷",
                "zh-CN-YunjianNeural",
                "+15%",
                "咋跳闸了？百万水晶炉咋变爆米花机？",
                "炼器少爷：咋触发宿舍800W跳闸了？百万水晶炉咋变爆米花机了！",
            ),
            (
                "L07",
                "林渊",
                "zh-CN-YunxiNeural",
                "+13%",
                "宿舍限八百瓦，我跳保温键法宝成了。",
                "林渊：宿舍限流800W，我电饭煲刚跳保温键，极品法宝就出锅了。",
            ),
        ],
    ),
    (
        33.15,
        45.80,
        [
            (
                "L08",
                "系统",
                "zh-CN-XiaoyiNeural",
                "+15%",
                "法则一，四百瓦慢炖不跳闸！",
                "系统：法则01，400W恒温慢炖24小时，稳过宿舍800W限流！",
            ),
            (
                "L09",
                "系统",
                "zh-CN-XiaoyiNeural",
                "+15%",
                "法则二，糙米蒸汽纯度九九点九八！",
                "系统：法则02，免费糙米蒸汽零杂质共鸣99.98%，倒省外卖¥50！",
            ),
            (
                "L10",
                "系统",
                "zh-CN-XiaoyiNeural",
                "+15%",
                "保温出极品法宝，元婴觉醒过半！",
                "系统：隐藏神技：跳保温键出极品元婴法宝，元婴境觉醒度冲上50%！",
            ),
        ],
    ),
    (
        46.15,
        55.50,
        [
            (
                "L11",
                "系统",
                "zh-CN-XiaoyiNeural",
                "+15%",
                "零元电饭煲完胜，获封炼器宗师！",
                "系统：¥0电饭煲反杀百万水晶炉，林渊获封电饭煲炼器宗师SSS！",
            ),
            (
                "L12",
                "林渊",
                "zh-CN-YunxiNeural",
                "+13%",
                "炼器靠恒温自律，顺手还能焖锅好饭。",
                "林渊：记住，炼器靠恒温自律不靠烧钱，顺手还能省下¥50外卖。",
            ),
        ],
    ),
    (
        56.15,
        66.50,
        [
            (
                "L13",
                "系统",
                "zh-CN-XiaoyiNeural",
                "+15%",
                "评论晒你的电饭煲神菜，扣字母投下集！",
                "系统：评论区晒你用宿舍电饭煲做过最狠的神菜，扣A/B/C投第3集！",
            ),
            (
                "L14",
                "林渊",
                "zh-CN-YunxiNeural",
                "+13%",
                "高赞神评进第三集彩蛋，三连催更元婴！",
                "林渊：高赞电饭煲神评写进S2第3集彩蛋，三连催更马上冲元婴境！",
            ),
        ],
    ),
]


def ffprobe_dur(path: Path) -> float:
    out = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        text=True,
    ).strip()
    return float(out)


def fmt_srt(sec: float) -> str:
    ms = int(round(sec * 1000))
    h, rem = divmod(ms, 3600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def resolve_bgm_path(explicit_bgm: str | None) -> Path:
    if explicit_bgm:
        p = Path(explicit_bgm)
        if not p.exists():
            raise FileNotFoundError(f"BGM file not found: {p}")
        return p
    default_bgm = PROJ / "assets" / "bgm" / "ep050_bgm.wav"
    if default_bgm.exists():
        return default_bgm
    bgm_dir = PROJ / "assets" / "bgm"
    if bgm_dir.exists():
        wavs = sorted(bgm_dir.glob("*.wav"))
        if wavs:
            return wavs[0]
    raise FileNotFoundError(
        f"No BGM WAV found under {bgm_dir}. Fetch a fresh >=68s track via `./.venv/bin/python cli.py fetch-bgm` first."
    )


async def synth_all(bgm_path: Path, proxy: str | None) -> None:
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    LINES_DIR.mkdir(parents=True, exist_ok=True)
    (PROJ / "delivery").mkdir(parents=True, exist_ok=True)

    meta = []
    for s_start, s_end, lines in SHOTS:
        raw_items = []
        for lid, spk, voice, rate, spoken, sub_txt in lines:
            mp3 = LINES_DIR / f"{lid}.mp3"
            last_err: Exception | None = None
            for attempt in range(4):
                try:
                    comm = edge_tts.Communicate(spoken, voice=voice, rate=rate, proxy=proxy)
                    await comm.save(str(mp3))
                    last_err = None
                    break
                except Exception as exc:  # noqa: BLE001
                    last_err = exc
                    await asyncio.sleep(1.5 * (attempt + 1))
            if last_err is not None:
                raise last_err
            raw_dur = ffprobe_dur(mp3)
            raw_items.append((lid, spk, mp3, raw_dur, sub_txt))

        gap = 0.16
        avail_speech = (s_end - s_start) - gap * max(0, len(raw_items) - 1)
        total_raw = sum(x[3] for x in raw_items)
        atempo = 1.0
        if total_raw > avail_speech:
            atempo = total_raw / avail_speech
            if atempo > MAX_ATEMPO:
                raise RuntimeError(
                    f"Shot [{s_start},{s_end}] needs atempo={atempo:.3f} > {MAX_ATEMPO:.2f} "
                    f"(raw={total_raw:.2f}s, avail={avail_speech:.2f}s)"
                )

        cur = s_start
        for lid, spk, mp3, raw_dur, sub_txt in raw_items:
            wav = LINES_DIR / f"{lid}.wav"
            af = "aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo"
            if atempo > 1.005:
                af = f"atempo={atempo:.4f}," + af
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-i", str(mp3), "-af", af, "-ar", "48000", "-ac", "2", str(wav)],
                check=True,
            )
            final_dur = ffprobe_dur(wav)
            end_t = cur + final_dur
            print(
                f"{lid} [{spk}] {cur:5.2f}->{end_t:5.2f} "
                f"(raw={raw_dur:.2f}s atempo={atempo:.3f} final={final_dur:.2f}s) OK"
            )
            meta.append(
                {
                    "id": lid,
                    "speaker": spk,
                    "start": cur,
                    "end": end_t,
                    "duration": final_dur,
                    "atempo": round(atempo, 4),
                    "wav": str(wav),
                    "subtitle": sub_txt,
                }
            )
            cur = end_t + gap

    inputs = ["-f", "lavfi", "-t", f"{TOTAL_DURATION:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
    filters = []
    labels = ["[0:a]"]
    for idx, item in enumerate(meta, start=1):
        inputs += ["-i", item["wav"]]
        delay_ms = int(round(item["start"] * 1000))
        filters.append(f"[{idx}:a]adelay={delay_ms}|{delay_ms},volume=1.18[a{idx}]")
        labels.append(f"[a{idx}]")
    filters.append(
        f"{''.join(labels)}amix=inputs={len(labels)}:duration=first:normalize=0,loudnorm=I=-16:TP=-1.5:LRA=9[vout]"
    )
    voice_out = AUDIO_DIR / "ep050_voiceover_master.wav"
    subprocess.run(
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
            "-ar",
            "48000",
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(voice_out),
        ],
        check=True,
    )

    mix_out = AUDIO_DIR / "ep050_audio_mix.wav"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(voice_out),
            "-stream_loop",
            "-1",
            "-i",
            str(bgm_path),
            "-filter_complex",
            "[0:a]asplit=2[vo_main][vo_sc];"
            f"[1:a]atrim=0:{TOTAL_DURATION:.1f},afade=t=in:st=0:d=0.6,"
            f"afade=t=out:st={TOTAL_DURATION - 1.8:.1f}:d=1.8,volume=0.22[bgm_raw];"
            "[bgm_raw][vo_sc]sidechaincompress=threshold=0.03:ratio=4.5:attack=35:release=240[bgm_duck];"
            "[vo_main][bgm_duck]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-14.0:TP=-1.5:LRA=8[mix]",
            "-map",
            "[mix]",
            "-t",
            f"{TOTAL_DURATION:.3f}",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(mix_out),
        ],
        check=True,
    )

    srt_lines = []
    for idx, item in enumerate(meta, start=1):
        srt_lines.append(
            f"{idx}\n{fmt_srt(item['start'])} --> {fmt_srt(min(TOTAL_DURATION - 0.1, item['end']))}\n"
            f"{item['subtitle']}\n"
        )
    srt_path = PROJ / "delivery" / "Ep050_零元修仙第2季第2集_subtitle.srt"
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")

    (AUDIO_DIR / "voice_timeline.json").write_text(
        json.dumps({"total_duration": TOTAL_DURATION, "lines": meta}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"[+] PERFECT EP050 AUDIO MASTER: {mix_out} ({ffprobe_dur(mix_out):.2f}s) & {srt_path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Synthesize Ep050 voiceover, SRT, and sidechain audio mix.")
    parser.add_argument(
        "--bgm",
        default=None,
        help="Path to 48kHz stereo BGM WAV (defaults to assets/bgm/ep050_bgm.wav).",
    )
    parser.add_argument("--proxy", default=PROXY, help="HTTP proxy URL for Edge-TTS (pass empty string to disable).")
    args = parser.parse_args()
    bgm_path = resolve_bgm_path(args.bgm)
    proxy = args.proxy or None
    asyncio.run(synth_all(bgm_path=bgm_path, proxy=proxy))


if __name__ == "__main__":
    main()
