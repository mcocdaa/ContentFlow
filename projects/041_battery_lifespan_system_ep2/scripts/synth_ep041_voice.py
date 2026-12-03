#!/usr/bin/env python3
"""Synthesize Ep041 (手机电量=寿命 第2集) shot-windowed zero-overlap voiceover + synced SRT + sidechain mix."""
from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
from pathlib import Path

import edge_tts

PROXY = "http://127.0.0.1:7890"
PROJ = Path("/home/mcocdaa/AI_CODE/ContentFlow/projects/041_battery_lifespan_system_ep2")
AUDIO_DIR = PROJ / "assets" / "audio"
LINES_DIR = AUDIO_DIR / "lines"

TOTAL_DURATION = 67.0
MAX_ATEMPO = 1.15

SHOTS = [
    (0.20, 9.80, [
        (
            "L01",
            "雷少",
            "zh-CN-YunjianNeural",
            "+16%",
            "哈哈就剩百分之一红电，也配跟我百瓦快充抢图书馆唯一插座？",
            "雷少：哈哈就剩1%红电，也配跟我120W快充抢唯一插座？",
        ),
        (
            "L02",
            "陆明",
            "zh-CN-YunxiNeural",
            "+14%",
            "让给你，但我这五福一安真怕你把空开干跳闸。",
            "陆明：插座让给你，但我这五福一安真怕你把空开干跳闸。",
        ),
    ]),
    (10.15, 22.80, [
        (
            "L03",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+20%",
            "电表警告：单口限流百瓦，超标立断！",
            "系统：电表警告：单口限流100W，超标立即断电！",
        ),
        (
            "L04",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+20%",
            "雷少插百瓦金砖加背夹，瞬间飙到一百六十五瓦！",
            "系统：雷少插120W金砖加背夹，瞬间飙到165W！",
        ),
        (
            "L05",
            "陆明",
            "zh-CN-YunxiNeural",
            "+18%",
            "我这五福一安才五瓦，恒温二十六度稳在安全区。",
            "陆明：我这五福一安才5W，恒温26度稳在安全区。",
        ),
    ]),
    (23.15, 32.80, [
        (
            "L06",
            "雷少",
            "zh-CN-YunjianNeural",
            "+18%",
            "砰！怎么直接跳闸断电了？我一百二十瓦金砖怎么黑屏了？",
            "雷少：砰！怎么直接跳闸断电了？！我120W金砖怎么黑屏了？！",
        ),
        (
            "L07",
            "陆明",
            "zh-CN-YunxiNeural",
            "+15%",
            "大功率口被限流锁死了，只有五瓦备用口还通着电。",
            "陆明：大功率主口被限流锁死了，只有5W备用口还通着电。",
        ),
    ]),
    (33.15, 45.80, [
        (
            "L08",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+20%",
            "法则一，五瓦涓流不触红线，宿舍图书馆零跳闸！",
            "系统：法则01，5W涓流不触红线，宿舍图书馆零跳闸！",
        ),
        (
            "L09",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+20%",
            "法则二，跳闸切换低瓦备用口，陆明独享供电！",
            "系统：法则02，跳闸触发低瓦白名单，陆明独享备用口！",
        ),
        (
            "L10",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+20%",
            "隐藏被动慢充养电池，健康度拉满百分百！",
            "系统：隐藏被动「慢充养电池」，电池健康度反向拉满100%！",
        ),
    ]),
    (46.15, 55.50, [
        (
            "L11",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+18%",
            "五瓦反杀百瓦快充，陆明获封校园插座守护神！",
            "系统：5W反杀120W快充，陆明获封校园插座守护神SSS！",
        ),
        (
            "L12",
            "陆明",
            "zh-CN-YunxiNeural",
            "+15%",
            "记住，充电不是越快越强，不断电才能笑到最后。",
            "陆明：记住，充电不是越快越强，不断电才能笑到最后。",
        ),
    ]),
    (56.15, 66.50, [
        (
            "L13",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+18%",
            "评论区报出你充电器是多少瓦，顺手扣字母投第3集！",
            "系统：评论区报出你的充电器瓦数，并扣A/B/C投第3集！",
        ),
        (
            "L14",
            "陆明",
            "zh-CN-YunxiNeural",
            "+15%",
            "高赞神评直接写进下集彩蛋，三连催更马上开拍！",
            "陆明：高赞神评写进第3集彩蛋，三连催更马上开拍！",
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
    default_bgm = PROJ / "assets" / "bgm" / "ep041_bgm.wav"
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
    voice_out = AUDIO_DIR / "ep041_voiceover_master.wav"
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

    mix_out = AUDIO_DIR / "ep041_audio_mix.wav"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(voice_out),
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
    srt_path = PROJ / "delivery" / "Ep041_电量寿命第2集_subtitle.srt"
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")

    (AUDIO_DIR / "voice_timeline.json").write_text(
        json.dumps({"total_duration": TOTAL_DURATION, "lines": meta}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"[+] PERFECT EP041 AUDIO MASTER: {mix_out} ({ffprobe_dur(mix_out):.2f}s) & {srt_path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Synthesize Ep041 voiceover, SRT, and sidechain audio mix.")
    parser.add_argument("--bgm", default=None, help="Path to 48kHz stereo BGM WAV (defaults to assets/bgm/ep041_bgm.wav).")
    parser.add_argument("--proxy", default=PROXY, help="HTTP proxy URL for Edge-TTS (pass empty string to disable).")
    args = parser.parse_args()
    bgm_path = resolve_bgm_path(args.bgm)
    proxy = args.proxy or None
    asyncio.run(synth_all(bgm_path=bgm_path, proxy=proxy))


if __name__ == "__main__":
    main()
