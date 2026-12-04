#!/usr/bin/env python3
"""Synthesize Ep046 (全球网速=身价 第2集) shot-windowed zero-overlap voiceover + synced SRT + sidechain mix."""
from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
from pathlib import Path

import edge_tts

PROXY = "http://127.0.0.1:7890"
PROJ = Path("/home/mcocdaa/AI_CODE/ContentFlow/projects/046_wifi_networth_system_ep2")
AUDIO_DIR = PROJ / "assets" / "audio"
LINES_DIR = AUDIO_DIR / "lines"

TOTAL_DURATION = 67.0
MAX_ATEMPO = 1.15

# 6 shot windows aligned to the 9-act 67.0s timeline:
#   Act 1a+1b (0.0-10.0s)  | Act 2 HUD (10.0-23.0s) | Act 3a+3b (23.0-33.0s)
#   Act 4 HUD (33.0-46.0s) | Act 5a+5b (46.0-56.0s) | Act 6 Vote (56.0-67.0s)
# Voices:
#   千兆少爷钱坤 -> zh-CN-YunjianNeural (boastful rich rival)
#   林舟         -> zh-CN-YunxiNeural   (calm witty protagonist)
#   系统         -> zh-CN-XiaoyiNeural  (crisp urban system announcer)
SHOTS = [
    (0.20, 9.80, [
        (
            "L01",
            "千兆少爷钱坤",
            "zh-CN-YunjianNeural",
            "+16%",
            "哈哈地铁没信号？我背满格五G信号塔，千兆身价直接碾压你！",
            "钱坤：哈哈地铁没信号？我背满格5G信号塔，千兆身价直接碾压你！",
        ),
        (
            "L02",
            "林舟",
            "zh-CN-YunxiNeural",
            "+15%",
            "进了盲区塔也没用，看我五百一十二G离线缓存。",
            "林舟：进了盲区塔也没用，看我512GB离线缓存。",
        ),
    ]),
    (10.15, 22.80, [
        (
            "L03",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+18%",
            "警告！列车驶入隧道盲区，钱坤千兆秒跌负九百九十九！",
            "系统：警告！列车驶入盲区，钱坤千兆秒跌-999Mbps负资产！",
        ),
        (
            "L04",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+18%",
            "便携信号塔死搜基站，十八秒过热变砖，少爷原地冻结！",
            "系统：便携5G信号塔18秒过热变砖，钱坤无服务破产冻结！",
        ),
        (
            "L05",
            "林舟",
            "zh-CN-YunxiNeural",
            "+15%",
            "我提前下了五百一十二G离线缓存，零毫秒丝滑追番。",
            "林舟：我提前下了512GB离线缓存，0ms丝滑追番零卡顿。",
        ),
    ]),
    (23.15, 32.80, [
        (
            "L06",
            "千兆少爷钱坤",
            "zh-CN-YunjianNeural",
            "+17%",
            "怎么变负资产了？我的五G信号塔十八秒变砖，腿都冻住了！",
            "钱坤：怎么变负资产了？我的5G信号塔18秒变砖，腿都冻住了！",
        ),
        (
            "L07",
            "林舟",
            "zh-CN-YunxiNeural",
            "+15%",
            "没网你就是砖头，我有离线缓存加飞行模式，先下车了。",
            "林舟：没网你就是砖头，我有离线缓存加飞行模式，先下车了。",
        ),
    ]),
    (33.15, 45.80, [
        (
            "L08",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+18%",
            "绝技一，五百一十二G离线缓存，番剧笔记本地零缓冲！",
            "系统：绝技01，512GB离线缓存，高清番剧笔记本地0缓冲！",
        ),
        (
            "L09",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+18%",
            "绝技二，飞行模式物理免伤，拒收无服务负资产！",
            "系统：绝技02，飞行模式物理免伤，拒收无服务破产惩罚！",
        ),
        (
            "L10",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+18%",
            "觉醒离线满级领域，钱坤信号塔变砖，林舟二连胜夺冠！",
            "系统：觉醒「离线满级领域SSS」，林舟地铁竞速2-0连胜！",
        ),
    ]),
    (46.15, 55.50, [
        (
            "L11",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+18%",
            "地铁盲区竞速结算，林舟靠离线缓存反杀满格信号塔！",
            "系统：地铁竞速结算，林舟靠512GB离线缓存反杀5G信号塔！",
        ),
        (
            "L12",
            "林舟",
            "zh-CN-YunxiNeural",
            "+15%",
            "记住，云端再快也有盲区，装进本地的才是真身价。",
            "林舟：记住，云端再快也有盲区，装进本地的才是真身价。",
        ),
    ]),
    (56.15, 66.50, [
        (
            "L13",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+18%",
            "评论区报出你去过最没信号的地方，再扣字母投第3集！",
            "系统：评论区报你去过最没信号的地方，扣A/B/C投第3集！",
        ),
        (
            "L14",
            "林舟",
            "zh-CN-YunxiNeural",
            "+15%",
            "最离谱的断网吐槽写进下集，三连催更马上开拍！",
            "林舟：最离谱断网经历写进第3集，三连催更马上开拍！",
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
    default_bgm = PROJ / "assets" / "bgm" / "ep046_bgm.wav"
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
    voice_out = AUDIO_DIR / "ep046_voiceover_master.wav"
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

    mix_out = AUDIO_DIR / "ep046_audio_mix.wav"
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
    srt_path = PROJ / "delivery" / "Ep046_网速身价第2集_subtitle.srt"
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")

    (AUDIO_DIR / "voice_timeline.json").write_text(
        json.dumps({"total_duration": TOTAL_DURATION, "lines": meta}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"[+] PERFECT EP046 AUDIO MASTER: {mix_out} ({ffprobe_dur(mix_out):.2f}s) & {srt_path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Synthesize Ep046 voiceover, SRT, and -14 LUFS sidechain audio mix.")
    parser.add_argument(
        "--bgm", default=None, help="Path to 48kHz stereo BGM WAV (defaults to assets/bgm/ep046_bgm.wav)."
    )
    parser.add_argument("--proxy", default=PROXY, help="HTTP proxy URL for Edge-TTS (pass empty string to disable).")
    args = parser.parse_args()
    bgm_path = resolve_bgm_path(args.bgm)
    proxy = args.proxy or None
    asyncio.run(synth_all(bgm_path=bgm_path, proxy=proxy))


if __name__ == "__main__":
    main()
