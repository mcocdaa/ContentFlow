#!/usr/bin/env python3
"""Synthesize Ep043 (零元修仙第2季第1集) shot-windowed zero-overlap voiceover + synced SRT + sidechain mix."""
from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
from pathlib import Path

import edge_tts

PROXY = "http://127.0.0.1:7890"
PROJ = Path("/home/mcocdaa/AI_CODE/ContentFlow/projects/043_modern_cultivation_s2_ep1")
AUDIO_DIR = PROJ / "assets" / "audio"
LINES_DIR = AUDIO_DIR / "lines"

TOTAL_DURATION = 67.0
MAX_ATEMPO = 1.15

SHOTS = [
    (0.20, 9.80, [
        (
            "L01",
            "金少",
            "zh-CN-YunjianNeural",
            "+16%",
            "哈哈刚结金丹就来校医院？不买八十八万体检必炸！",
            "金少：哈哈刚结金丹就敢来校医院？不买88万仙髓体检必爆丹！",
        ),
        (
            "L02",
            "林渊",
            "zh-CN-YunxiNeural",
            "+14%",
            "别急，我刷学生医保卡，顺手挂号费都全免了。",
            "林渊：少主别急，我刷张学生医保卡，顺手挂号费都全免。",
        ),
    ]),
    (10.15, 22.80, [
        (
            "L03",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+18%",
            "账单核验，氪金丹阁八十八万，全自费零报销！",
            "系统：账单核验：氪金丹阁套餐¥880,000，全额自费0%报销！",
        ),
        (
            "L04",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+18%",
            "林渊刷学生医保卡加免费体测，实付零元！",
            "系统：林渊刷学生医保卡叠加年度免费体测，挂号复查实付¥0！",
        ),
        (
            "L05",
            "林渊",
            "zh-CN-YunxiNeural",
            "+15%",
            "再接杯免费温开水省三十五，储蓄涨到一千四百三十五！",
            "林渊：顺手接杯免费温开水再省¥35，累计储蓄涨到¥1,435！",
        ),
    ]),
    (23.15, 32.80, [
        (
            "L06",
            "金少",
            "zh-CN-YunjianNeural",
            "+18%",
            "不可能！八十八万体检咋测出虚火超标，还不给报销？",
            "金少：不可能！我88万仙髓体检咋测出虚火超标，还不给报销？",
        ),
        (
            "L07",
            "林渊",
            "zh-CN-YunxiNeural",
            "+15%",
            "你的高糖补丹全在自费黑名单，校医院温开水最养金丹。",
            "林渊：你的高糖补丹全在自费黑名单，校医院温开水最养金丹。",
        ),
    ]),
    (33.15, 45.80, [
        (
            "L08",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+19%",
            "法则一，激活校医院医保白名单，挂号体检实付零元！",
            "系统：法则01，激活校医院医保白名单，挂号体检实付¥0！",
        ),
        (
            "L09",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+19%",
            "法则二，温开水直通经脉零丹毒，顺手倒省三十五块！",
            "系统：法则02，38°C温开水直通灵脉零丹毒，再省¥35！",
        ),
        (
            "L10",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+19%",
            "隐藏神技医保护盾开启，金丹纯度拉满九十九点九九！",
            "系统：隐藏神技「医保免伤护盾」开启，金丹纯度冲破99.99%！",
        ),
    ]),
    (46.15, 55.50, [
        (
            "L11",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+18%",
            "零元报销反杀八十八万，林渊获封医保金丹战神！",
            "系统：¥0全报销反杀88万，林渊获封医保金丹战神SSS！",
        ),
        (
            "L12",
            "林渊",
            "zh-CN-YunxiNeural",
            "+15%",
            "记住，修仙最怕交智商税，能刷医保绝不花冤枉钱。",
            "林渊：记住，修仙最怕交智商税，能刷医保绝不花冤枉钱。",
        ),
    ]),
    (56.15, 66.50, [
        (
            "L13",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+18%",
            "评论区晒你用医保省过最狠的一笔，再扣字母投下集！",
            "系统：评论区晒你用医保/学生卡省最狠的一笔，扣A/B/C投下集！",
        ),
        (
            "L14",
            "林渊",
            "zh-CN-YunxiNeural",
            "+15%",
            "高赞省钱神评写进第二集彩蛋，三连催更冲元婴篇！",
            "林渊：高赞省钱神评写进S2第2集彩蛋，三连催更冲元婴篇！",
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
    default_bgm = PROJ / "assets" / "bgm" / "ep043_bgm.wav"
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
    voice_out = AUDIO_DIR / "ep043_voiceover_master.wav"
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

    mix_out = AUDIO_DIR / "ep043_audio_mix.wav"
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
    srt_path = PROJ / "delivery" / "Ep043_零元修仙第2季第1集_subtitle.srt"
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")

    (AUDIO_DIR / "voice_timeline.json").write_text(
        json.dumps({"total_duration": TOTAL_DURATION, "lines": meta}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"[+] PERFECT EP043 AUDIO MASTER: {mix_out} ({ffprobe_dur(mix_out):.2f}s) & {srt_path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Synthesize Ep043 voiceover, SRT, and sidechain audio mix.")
    parser.add_argument("--bgm", default=None, help="Path to 48kHz stereo BGM WAV (defaults to assets/bgm/ep043_bgm.wav).")
    parser.add_argument("--proxy", default=PROXY, help="HTTP proxy URL for Edge-TTS (pass empty string to disable).")
    args = parser.parse_args()
    bgm_path = resolve_bgm_path(args.bgm)
    proxy = args.proxy or None
    asyncio.run(synth_all(bgm_path=bgm_path, proxy=proxy))


if __name__ == "__main__":
    main()
