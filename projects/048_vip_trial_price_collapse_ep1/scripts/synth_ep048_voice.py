#!/usr/bin/env python3
"""Synthesize Ep048 (全球物价贬值1万倍 第1集) 95.0s 7-window voiceover + synced SRT + sidechain mix."""
from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
from pathlib import Path

import edge_tts

PROXY = "http://127.0.0.1:7890"
PROJ = Path("/home/mcocdaa/AI_CODE/ContentFlow/projects/048_vip_trial_price_collapse_ep1")
AUDIO_DIR = PROJ / "assets" / "audio"
LINES_DIR = AUDIO_DIR / "lines"

TOTAL_DURATION = 95.0
MAX_ATEMPO = 1.15

# 7 shot windows aligned to the 10-act 95.0s timeline:
#   Act 1a+1b (0.0-10.0s)   | Act 2 Price Board HUD (10.0-26.0s)
#   Act 3a+3b (26.0-36.0s)  | Act 4 Asset Arbitrage HUD (36.0-52.0s)
#   Act 5a+5b (52.0-62.0s)  | Act 6 Mystery Dossier HUD (62.0-78.5s)
#   Act 7 Series Vote HUD (78.5-95.0s)
# Voices:
#   拍卖行经理 郝经理 -> zh-CN-YunjianNeural (theatrical auction manager)
#   陈默             -> zh-CN-YunxiNeural   (calm witty programmer protagonist)
#   系统             -> zh-CN-XiaoyiNeural  (crisp urban narrator / system)
SHOTS = [
    (0.20, 9.80, [
        (
            "L01",
            "拍卖行经理 郝经理",
            "zh-CN-YunjianNeural",
            "+16%",
            "一万块买整栋楼？先生，这可是海景地标写字楼！",
            "郝经理：一万块买整栋楼？先生，这可是海景地标写字楼！",
        ),
        (
            "L02",
            "陈默",
            "zh-CN-YunxiNeural",
            "+15%",
            "起拍九千八，正好我余额一万二千八没缩水。",
            "陈默：起拍9800元，正好我余额12800元没缩水。",
        ),
    ]),
    (10.15, 25.80, [
        (
            "L03",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+18%",
            "全球物价缩水一万倍！奶茶两厘，超跑八十，海景楼九千八！",
            "系统：全球物价缩水1万倍！奶茶2厘，超跑80元，海景楼9800元！",
        ),
        (
            "L04",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+18%",
            "全人类存款同步除以一万，平均月薪只剩八毛钱。",
            "系统：全人类存款同步除以10000，平均月薪只剩0.80元。",
        ),
        (
            "L05",
            "陈默",
            "zh-CN-YunxiNeural",
            "+15%",
            "唯独我的一万二千八定存完好无损，直接全款拿下！",
            "陈默：唯独我的12800元定存1:1完整保留，直接全款拿下！",
        ),
    ]),
    (26.15, 35.80, [
        (
            "L06",
            "拍卖行经理 郝经理",
            "zh-CN-YunjianNeural",
            "+17%",
            "天啊！余额真的没缩水，这栋海景大楼归您了！",
            "郝经理：天啊！余额真的没缩水，这栋海景大楼归您了！",
        ),
        (
            "L07",
            "陈默",
            "zh-CN-YunxiNeural",
            "+15%",
            "不急着炫富，先把工位月租降到五毛钱。",
            "陈默：不急着炫富，先把28层工位月租降到0.50元。",
        ),
    ]),
    (36.15, 51.80, [
        (
            "L08",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+18%",
            "套利法则一，九千八百元全款锁死海景楼核心产权！",
            "系统：法则01，9800元全款锁死28层海景写字楼产权！",
        ),
        (
            "L09",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+18%",
            "法则二，工位月租降到五毛，吸引全城独立创作者入驻！",
            "系统：法则02，工位月租降至0.50元，汇聚全城独立创作者！",
        ),
        (
            "L10",
            "陈默",
            "zh-CN-YunxiNeural",
            "+15%",
            "留两千九百元当现金护城河，零负债稳赢周期。",
            "陈默：留2900元现金护城河，折合旧时代2900万零负债！",
        ),
    ]),
    (52.15, 61.80, [
        (
            "L11",
            "拍卖行经理 郝经理",
            "zh-CN-YunjianNeural",
            "+17%",
            "您买下整栋楼，却收五毛租金，图什么呀？",
            "郝经理：您买下整栋楼，却只收5毛租金，图什么呀？",
        ),
        (
            "L12",
            "陈默",
            "zh-CN-YunxiNeural",
            "+15%",
            "嘘，刚收到一条加密消息，事情远没这么简单。",
            "陈默：嘘，刚收到一条加密私信，事情远没这么简单。",
        ),
    ]),
    (62.15, 78.30, [
        (
            "L13",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+18%",
            "机密档案解锁！全球八十亿人里，仅七人逃过一万倍缩水！",
            "系统：档案解锁！全球80亿人里，仅7人逃过1万倍缩水！",
        ),
        (
            "L14",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+18%",
            "二号白鸦手握八万八，已在凌晨买断三座跨海物流港！",
            "系统：02号「白鸦」手握88000元，已买断三座跨海物流港！",
        ),
        (
            "L15",
            "陈默",
            "zh-CN-YunxiNeural",
            "+15%",
            "对方发来警告，三十天后物价二次回调，别花光现金。",
            "陈默：对方警告30天后物价将二次回调，千万别把现金花光。",
        ),
    ]),
    (78.65, 94.70, [
        (
            "L16",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+18%",
            "快看一眼你现在的余额！物价缩水一万倍，你先买什么？",
            "系统：快看你现在的余额！物价除以10000后，你第一件买啥？",
        ),
        (
            "L17",
            "系统",
            "zh-CN-XiaoyiNeural",
            "+18%",
            "本系列全程免费公域试播，扣字母投出第二集剧情！",
            "系统：本系列100%免费公域试播，扣A/B/C投出第2集剧情！",
        ),
        (
            "L18",
            "陈默",
            "zh-CN-YunxiNeural",
            "+15%",
            "最脑洞的采购清单写进下集，三连催更马上安排！",
            "陈默：最脑洞采购清单写进第2集，三连催更马上安排！",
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
    default_bgm = PROJ / "assets" / "bgm" / "ep048_bgm.wav"
    if default_bgm.exists():
        return default_bgm
    bgm_dir = PROJ / "assets" / "bgm"
    if bgm_dir.exists():
        wavs = sorted(bgm_dir.glob("*.wav"))
        if wavs:
            return wavs[0]
    raise FileNotFoundError(
        f"No BGM WAV found under {bgm_dir}. Fetch a fresh >=98s track via `./.venv/bin/python cli.py fetch-bgm` first."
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
    voice_out = AUDIO_DIR / "ep048_voiceover_master.wav"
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

    mix_out = AUDIO_DIR / "ep048_audio_mix.wav"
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
    srt_path = PROJ / "delivery" / "Ep048_物价贬值第1集_subtitle.srt"
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")

    (AUDIO_DIR / "voice_timeline.json").write_text(
        json.dumps({"total_duration": TOTAL_DURATION, "lines": meta}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"[+] PERFECT EP048 AUDIO MASTER: {mix_out} ({ffprobe_dur(mix_out):.2f}s) & {srt_path}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Synthesize Ep048 95.0s voiceover, SRT, and -14 LUFS sidechain audio mix."
    )
    parser.add_argument(
        "--bgm", default=None, help="Path to 48kHz stereo BGM WAV (defaults to assets/bgm/ep048_bgm.wav)."
    )
    parser.add_argument("--proxy", default=PROXY, help="HTTP proxy URL for Edge-TTS (pass empty string to disable).")
    args = parser.parse_args()
    bgm_path = resolve_bgm_path(args.bgm)
    proxy = args.proxy or None
    asyncio.run(synth_all(bgm_path=bgm_path, proxy=proxy))


if __name__ == "__main__":
    main()
