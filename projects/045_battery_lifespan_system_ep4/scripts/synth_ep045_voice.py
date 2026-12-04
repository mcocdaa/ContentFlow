#!/usr/bin/env python3
"""Synthesize Ep045 (手机电量=寿命 第4集·第一季大结局) shot-windowed zero-overlap voiceover + synced SRT + sidechain mix."""
from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
from pathlib import Path

import edge_tts

PROXY = "http://127.0.0.1:7890"
PROJ = Path("/home/mcocdaa/AI_CODE/ContentFlow/projects/045_battery_lifespan_system_ep4")
AUDIO_DIR = PROJ / "assets" / "audio"
LINES_DIR = AUDIO_DIR / "lines"

TOTAL_DURATION = 67.0
MAX_ATEMPO = 1.15

SHOTS = [
    (0.20, 9.80, [
        (
            "L01",
            "宝总",
            "zh-CN-YunjianNeural",
            "+16%",
            "停电夜六块涨到九十九，借一格电九十九，不借原地休眠！",
            "宝总：停电夜6块涨到99，借一格电99，不借原地休眠！",
        ),
        (
            "L02",
            "陆明",
            "zh-CN-YunxiNeural",
            "+14%",
            "别扫码，我百分之一反向无线充，零元充爆全场。",
            "陆明：别扫码，我1%反向无线充，0元充爆全场。",
        ),
    ]),
    (10.15, 22.80, [
        (
            "L03",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+18%",
            "节电演练警报拉响，宝总把共享充电宝涨到九十九元！",
            "系统：节电演练警报，刺客宝总把充电宝涨到99元/时！",
        ),
        (
            "L04",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+18%",
            "陆明觉醒终极神技，百分之一反向无线充零元救全场！",
            "系统：陆明觉醒季终神技，1%反向无线充¥0救全场！",
        ),
        (
            "L05",
            "陆明",
            "zh-CN-YunxiNeural",
            "+15%",
            "每送同学一格电，我自身百分之一数学锁死零损耗。",
            "陆明：每送同学1%，我自身1%数学锁死零损耗。",
        ),
    ]),
    (23.15, 32.80, [
        (
            "L06",
            "宝总",
            "zh-CN-YunjianNeural",
            "+18%",
            "怎么全场零人扫码？我机柜空转待机费反而血亏冒烟了？",
            "宝总：怎么全场0人扫码？我机柜空转待机费反而血亏冒烟了？",
        ),
        (
            "L07",
            "陆明",
            "zh-CN-YunxiNeural",
            "+15%",
            "你涨价太黑，全广场零元反向充，机柜空转耗干了。",
            "陆明：你涨价太黑，全广场0元反向充，机柜自己耗干了。",
        ),
    ]),
    (33.15, 45.80, [
        (
            "L08",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+19%",
            "法则一，零元反向无线充，当场击穿九十九元暴利！",
            "系统：法则01，¥0反向无线充，当场击穿99元刺客暴利！",
        ),
        (
            "L09",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+19%",
            "法则二，百分之一数学锁死，奶活全场自身零掉电！",
            "系统：法则02，1%数学锁死，奶活188人自身0%掉电！",
        ),
        (
            "L10",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+19%",
            "季终加冕共享充电之神，宝总零单血亏，陆明四连胜！",
            "系统：加冕「共享充电之神」，宝总0单血亏，陆明4-0收官！",
        ),
    ]),
    (46.15, 55.50, [
        (
            "L11",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+18%",
            "百分之一反向充爆全场，第一季大结局封神收官！",
            "系统：1%反向充爆全场，第一季大结局四连胜封神！",
        ),
        (
            "L12",
            "陆明",
            "zh-CN-YunxiNeural",
            "+15%",
            "记住，专治充电宝刺客的，是永远不掉电的百分之一。",
            "陆明：记住，专治充电宝刺客的，是永远不掉电的1%。",
        ),
    ]),
    (56.15, 66.50, [
        (
            "L13",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+18%",
            "评论区报你被充电宝坑过几块，扣字母投第二季和番外！",
            "系统：评论区报你被充电宝刺客坑过几块，扣A/B/C投第二季与番外！",
        ),
        (
            "L14",
            "陆明",
            "zh-CN-YunxiNeural",
            "+15%",
            "高赞吐槽写进第二季开篇，三连充电催更解锁专属番外！",
            "陆明：高赞神评写进第二季，三连加充电解锁专属番外！",
        ),
    ]),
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
    default_bgm = PROJ / "assets" / "bgm" / "ep045_bgm.wav"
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
            meta.append({
                "id": lid,
                "speaker": spk,
                "start": cur,
                "end": end_t,
                "duration": final_dur,
                "atempo": round(atempo, 4),
                "wav": str(wav),
                "subtitle": sub_txt,
            })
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
        f"{''.join(labels)}amix=inputs={len(labels)}:duration=first:normalize=0,"
        "loudnorm=I=-16:TP=-1.5:LRA=9[vout]"
    )
    voice_out = AUDIO_DIR / "ep045_voiceover_master.wav"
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

    mix_out = AUDIO_DIR / "ep045_audio_mix.wav"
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
    srt_path = PROJ / "delivery" / "Ep045_电量寿命第4集_subtitle.srt"
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")

    (AUDIO_DIR / "voice_timeline.json").write_text(
        json.dumps({"total_duration": TOTAL_DURATION, "lines": meta}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"[+] PERFECT EP045 AUDIO MASTER: {mix_out} ({ffprobe_dur(mix_out):.2f}s) & {srt_path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Synthesize Ep045 voiceover, SRT, and sidechain audio mix.")
    parser.add_argument(
        "--bgm", default=None, help="Path to 48kHz stereo BGM WAV (defaults to assets/bgm/ep045_bgm.wav)."
    )
    parser.add_argument("--proxy", default=PROXY, help="HTTP proxy URL for Edge-TTS (pass empty string to disable).")
    args = parser.parse_args()
    bgm_path = resolve_bgm_path(args.bgm)
    proxy = args.proxy or None
    asyncio.run(synth_all(bgm_path=bgm_path, proxy=proxy))


if __name__ == "__main__":
    main()
