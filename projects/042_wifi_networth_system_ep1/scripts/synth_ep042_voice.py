#!/usr/bin/env python3
"""Synthesize Ep042 (全球网速=身价 第1集) shot-windowed zero-overlap voiceover + synced SRT + sidechain mix."""
from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
from pathlib import Path

import edge_tts

PROXY = "http://127.0.0.1:7890"
PROJ = Path("/home/mcocdaa/AI_CODE/ContentFlow/projects/042_wifi_networth_system_ep1")
AUDIO_DIR = PROJ / "assets" / "audio"
LINES_DIR = AUDIO_DIR / "lines"
DEFAULT_BGM = PROJ / "assets" / "bgm" / "ep042_bgm.wav"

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
    (0.20, 9.85, [
        (
            "L01",
            "千兆少爷钱坤",
            "zh-CN-YunjianNeural",
            "+16%",
            "哈哈你才一KB？全球网速变身价，你连咖啡都加载不出吧！",
            "钱坤：哈哈你才1KB？全球网速变身价，你连咖啡都加载不出吧！",
        ),
        (
            "L02",
            "林舟",
            "zh-CN-YunxiNeural",
            "+15%",
            "别急，先看我这招一键飞行模式。",
            "林舟：别急，先看我这招一键飞行模式。",
        ),
    ]),
    (10.15, 22.85, [
        (
            "L03",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+18%",
            "警告！全广场狂蹭钱坤热点，四天线丢包九成六！",
            "系统：警告！全广场288人狂蹭钱坤热点，四天线丢包96%！",
        ),
        (
            "L04",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+18%",
            "千兆网速暴跌，延迟飙到九百九十九毫秒卡死！",
            "系统：1000Mbps暴跌，延迟飙升999ms原地卡死！",
        ),
        (
            "L05",
            "林舟",
            "zh-CN-YunxiNeural",
            "+16%",
            "我开飞行模式零毫秒免伤，离线丝滑满帧！",
            "林舟：而我飞行模式0ms免伤，离线丝滑120帧！",
        ),
    ]),
    (23.15, 32.85, [
        (
            "L06",
            "千兆少爷钱坤",
            "zh-CN-YunjianNeural",
            "+18%",
            "可恶！全广场都在蹭我热点，我怎么原地转圈动不了了？",
            "钱坤：可恶！全广场都在蹭我热点，我怎么999ms转圈卡死了？！",
        ),
        (
            "L07",
            "林舟",
            "zh-CN-YunxiNeural",
            "+16%",
            "少爷慢慢转圈，我已断网免伤，拿铁先走了。",
            "林舟：少爷慢慢转圈，我已断网免伤，最后一杯拿铁先走了。",
        ),
    ]),
    (33.15, 45.85, [
        (
            "L08",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+18%",
            "绝技一，飞行模式物理断网，千兆威压全部拒收！",
            "系统：绝技01，飞行模式物理断网，千兆威压404拒收！",
        ),
        (
            "L09",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+18%",
            "绝技二，零广告零弹窗，瞬间屏蔽网络内耗！",
            "系统：绝技02，零广告零弹窗，屏蔽99%网络焦虑！",
        ),
        (
            "L10",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+18%",
            "隐藏神技本地单机领域，离线免伤零毫秒！",
            "系统：隐藏神技「本地单机大佬」，0ms物理免伤丝滑MAX！",
        ),
    ]),
    (46.15, 55.85, [
        (
            "L11",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+18%",
            "林舟靠一KB反杀千兆少爷，获评离线免伤王者！",
            "系统：1KB断网反杀千兆大佬，林舟获评离线免伤王者SSS！",
        ),
        (
            "L12",
            "林舟",
            "zh-CN-YunxiNeural",
            "+16%",
            "记住，只要我主动断网，谁也别想用网速卡住我。",
            "林舟：记住，只要我主动断网，谁也别想用网速卡住我。",
        ),
    ]),
    (56.15, 66.80, [
        (
            "L13",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+18%",
            "测测你现在的网速！评论区报出兆数，并投第2集剧情！",
            "系统：测测你现在的Wi-Fi/5G网速！评论报数并扣A/B/C投第2集！",
        ),
        (
            "L14",
            "林舟",
            "zh-CN-YunxiNeural",
            "+16%",
            "最卡的神评直接写进下集，三连催更马上开拍！",
            "林舟：最低网速神评写进第2集，三连催更马上开拍！",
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
            print(f"{lid} [{spk}] {cur:5.2f}->{end_t:5.2f} (raw={raw_dur:.2f}s atempo={atempo:.3f} final={final_dur:.2f}s) OK")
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
        f"loudnorm=I=-16:TP=-1.5:LRA=9[vout]"
    )
    voice_out = AUDIO_DIR / "ep042_voiceover_master.wav"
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

    srt_lines = []
    for idx, item in enumerate(meta, start=1):
        srt_lines.append(
            f"{idx}\n{fmt_srt(item['start'])} --> {fmt_srt(min(TOTAL_DURATION - 0.1, item['end']))}\n{item['subtitle']}\n"
        )
    srt_path = PROJ / "delivery" / "Ep042_网速身价第1集_subtitle.srt"
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")

    (AUDIO_DIR / "voice_timeline.json").write_text(
        json.dumps({"total_duration": TOTAL_DURATION, "lines": meta}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    if not bgm_path.exists():
        raise FileNotFoundError(
            f"BGM file not found: {bgm_path}. Fetch a royalty-free 48kHz stereo track first via:\n"
            f"  ./.venv/bin/python cli.py fetch-bgm --query '欢快 无版权 都市 喜剧 BGM' --limit 8"
        )

    mix_out = AUDIO_DIR / "ep042_audio_mix.wav"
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
            "[1:a]atrim=0:67.0,afade=t=in:st=0:d=0.6,afade=t=out:st=65.2:d=1.8,volume=0.22[bgm_raw];"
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
    print(f"[+] PERFECT EP042 AUDIO MASTER: {mix_out} ({ffprobe_dur(mix_out):.2f}s) & {srt_path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Synthesize Ep042 voiceover, synced SRT, and -14 LUFS sidechain mix.")
    parser.add_argument("--bgm", type=Path, default=DEFAULT_BGM, help="Path to 48kHz stereo royalty-free BGM WAV.")
    parser.add_argument("--proxy", type=str, default=PROXY, help="HTTP proxy for Edge-TTS (empty string to disable).")
    args = parser.parse_args()
    asyncio.run(synth_all(args.bgm, args.proxy or None))


if __name__ == "__main__":
    main()
