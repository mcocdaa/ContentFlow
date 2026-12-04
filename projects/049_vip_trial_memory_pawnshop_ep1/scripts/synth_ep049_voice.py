#!/usr/bin/env python3
"""Synthesize Ep049 (云端记忆典当行 第1集 · 95s免费试播) 7-window voiceover + synced SRT + sidechain mix."""
from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
from pathlib import Path

import edge_tts

PROXY = "http://127.0.0.1:7890"
PROJ = Path("/home/mcocdaa/AI_CODE/ContentFlow/projects/049_vip_trial_memory_pawnshop_ep1")
AUDIO_DIR = PROJ / "assets" / "audio"
LINES_DIR = AUDIO_DIR / "lines"

TOTAL_DURATION = 95.0
MAX_ATEMPO = 1.15

# 7 shot windows aligned to the 10-act 95.0s timeline:
#   W1: Act 0+1  (0.0-10.0s)  | W2: Act 2 Appraisal HUD (10.0-26.0s) | W3: Act 3+4  (26.0-36.0s)
#   W4: Act 5 Clause HUD(36.0-52.0s) | W5: Act 6+7 (52.0-62.0s) | W6: Act 8 Dossier 00 (62.0-78.5s)
#   W7: Act 9 Series Vote (78.5-95.0s)
# Voices:
#   科技首富周总 -> zh-CN-YunjianNeural  (boastful tech billionaire)
#   林惜         -> zh-CN-XiaoxiaoNeural (warm poised chief memory appraiser)
#   系统         -> zh-CN-XiaoyiNeural   (crisp memory vault appraisal system)
SHOTS = [
    (
        0.20,
        9.80,
        [
            (
                "L01",
                "科技首富周总",
                "zh-CN-YunjianNeural",
                "+17%",
                "一秒记忆换一亿？拿走我十年前最糗那一秒！",
                "周总：典当1秒记忆换1亿？正好拿走我10年前最糗那一秒！",
            ),
            (
                "L02",
                "林惜",
                "zh-CN-XiaoxiaoNeural",
                "+14%",
                "按规矩，记忆典当生效后，关联信息同步封存。",
                "林惜：按规矩，记忆一经典当，关联线索也会同步封存哦。",
            ),
        ],
    ),
    (
        10.15,
        25.80,
        [
            (
                "L03",
                "系统",
                "zh-CN-XiaoyiNeural",
                "+18%",
                "提取十年前创业一秒记忆，情感浓度百分之九十九！",
                "系统：已提取10年前1.00秒记忆，情感浓度99.4%，估值1亿元即刻放款！",
            ),
            (
                "L04",
                "科技首富周总",
                "zh-CN-YunjianNeural",
                "+17%",
                "哈哈一亿到手，等等，我金库密码怎么忘了？",
                "周总：哈哈1亿到手，等等，我86亿冷钱包主金库密码怎么一片空白？",
            ),
            (
                "L05",
                "林惜",
                "zh-CN-XiaoxiaoNeural",
                "+15%",
                "因为那串密码，正藏在你刚典当的一秒里。",
                "林惜：因为你24位主金库密码，正藏在刚才那1秒白板倒影里。",
            ),
        ],
    ),
    (
        26.15,
        35.80,
        [
            (
                "L06",
                "科技首富周总",
                "zh-CN-YunjianNeural",
                "+17%",
                "我马上加价两亿赎回！快把那一秒还给我！",
                "周总：我出2亿立刻赎回！快把那1秒记忆水晶还给我！",
            ),
            (
                "L07",
                "林惜",
                "zh-CN-XiaoxiaoNeural",
                "+15%",
                "别急，先看看你刚才亲手签下的三条估值账。",
                "林惜：别急周总，先看一眼你亲手签下的三条典当估值账。",
            ),
        ],
    ),
    (
        36.15,
        51.80,
        [
            (
                "L08",
                "系统",
                "zh-CN-XiaoyiNeural",
                "+18%",
                "条款一，同帧封存，金库二十四位密码同步锁死！",
                "系统：条款01生效，同帧封存，86亿冷钱包24位主密钥已锁死！",
            ),
            (
                "L09",
                "系统",
                "zh-CN-XiaoyiNeural",
                "+18%",
                "条款二，画面检出创始合伙人原始股权手写回执！",
                "系统：条款02触发，画面检出10年前创始合伙人49%股权原始回执！",
            ),
            (
                "L10",
                "林惜",
                "zh-CN-XiaoxiaoNeural",
                "+15%",
                "条款三，兑现旧约并双倍赎回，密码原封不动还你。",
                "林惜：条款03，归还合伙人股权并退还2亿，密码原封不动还你。",
            ),
        ],
    ),
    (
        52.15,
        61.80,
        [
            (
                "L11",
                "科技首富周总",
                "zh-CN-YunjianNeural",
                "+17%",
                "我签我签！原来那份初心才最值钱。",
                "周总：我签我签！原来那1秒创业初心，比1亿还值钱！",
            ),
            (
                "L12",
                "林惜",
                "zh-CN-XiaoxiaoNeural",
                "+15%",
                "等等，主柜最深处这枚零号水晶，怎么亮了？",
                "林惜：等等，主柜深处这枚「00号记忆碎片」，怎么突然亮了？",
            ),
        ],
    ),
    (
        62.15,
        78.30,
        [
            (
                "L13",
                "系统",
                "zh-CN-XiaoyiNeural",
                "+18%",
                "机密档案零一解锁，五年前曾有人典当零号碎片！",
                "系统：机密档案#01解锁！5年前开业当天，曾有人典当「记忆碎片#00」！",
            ),
            (
                "L14",
                "系统",
                "zh-CN-XiaoyiNeural",
                "+18%",
                "典当人签名吻合度百分之九十九，正是林惜本人！",
                "系统：原始典当人亲笔签名吻合度99.98%——正是店长林惜本人！",
            ),
            (
                "L15",
                "林惜",
                "zh-CN-XiaoxiaoNeural",
                "+15%",
                "五年前的我自己，究竟典当了哪段关键记忆？",
                "林惜：5年前的我自己，究竟在开业那天典当了哪段记忆？",
            ),
        ],
    ),
    (
        78.65,
        94.70,
        [
            (
                "L16",
                "系统",
                "zh-CN-XiaoyiNeural",
                "+18%",
                "给你一个亿，你愿意典当人生哪一秒记忆呢？",
                "系统：给你1个亿，你最想典当哪1秒记忆？还是哪1秒绝不出售？",
            ),
            (
                "L17",
                "系统",
                "zh-CN-XiaoyiNeural",
                "+18%",
                "本集永久免费公域试播，评论扣字母投第二集！",
                "系统：本片100%免费公域试播且永久不锁！评论扣A/B/C投第2集！",
            ),
            (
                "L18",
                "林惜",
                "zh-CN-XiaoxiaoNeural",
                "+15%",
                "高赞脑洞写进下集客人清单，三连催更不见不散！",
                "林惜：高赞神评直接写进第2集客人档案，收藏投币催更不见不散！",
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
    default_bgm = PROJ / "assets" / "bgm" / "ep049_bgm.wav"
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
        f"{''.join(labels)}amix=inputs={len(labels)}:duration=first:normalize=0,"
        "loudnorm=I=-16:TP=-1.5:LRA=9[vout]"
    )
    voice_out = AUDIO_DIR / "ep049_voiceover_master.wav"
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

    mix_out = AUDIO_DIR / "ep049_audio_mix.wav"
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
    srt_path = PROJ / "delivery" / "Ep049_记忆典当行第1集_subtitle.srt"
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")

    (AUDIO_DIR / "voice_timeline.json").write_text(
        json.dumps({"total_duration": TOTAL_DURATION, "lines": meta}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"[+] PERFECT EP049 AUDIO MASTER: {mix_out} ({ffprobe_dur(mix_out):.2f}s) & {srt_path}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Synthesize Ep049 95.0s 7-window voiceover, synced SRT, and -14 LUFS sidechain audio mix."
    )
    parser.add_argument(
        "--bgm", default=None, help="Path to 48kHz stereo BGM WAV (defaults to assets/bgm/ep049_bgm.wav)."
    )
    parser.add_argument("--proxy", default=PROXY, help="HTTP proxy URL for Edge-TTS (pass empty string to disable).")
    args = parser.parse_args()
    bgm_path = resolve_bgm_path(args.bgm)
    proxy = args.proxy or None
    asyncio.run(synth_all(bgm_path=bgm_path, proxy=proxy))


if __name__ == "__main__":
    main()
