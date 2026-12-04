#!/usr/bin/env python3
"""Synthesize Ep047 (时间银行纪事 第1集 · 95s免费试播) 7-window voiceover + synced SRT + sidechain mix."""
from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
from pathlib import Path

import edge_tts

PROXY = "http://127.0.0.1:7890"
PROJ = Path("/home/mcocdaa/AI_CODE/ContentFlow/projects/047_vip_trial_time_bank_ep1")
AUDIO_DIR = PROJ / "assets" / "audio"
LINES_DIR = AUDIO_DIR / "lines"

TOTAL_DURATION = 95.0
MAX_ATEMPO = 1.15

# 7 shot windows aligned to the 10-act 95.0s timeline:
#   W1: Act 0+1  (0.0-10.0s)  | W2: Act 2 HUD (10.0-26.0s) | W3: Act 3+4  (26.0-36.0s)
#   W4: Act 5 HUD(36.0-52.0s) | W5: Act 6+7   (52.0-62.0s) | W6: Act 8 Lore (62.0-78.5s)
#   W7: Act 9 Vote (78.5-95.0s)
# Voices:
#   时间首富盛爷 -> zh-CN-YunjianNeural (boastful flashy tycoon)
#   顾沉         -> zh-CN-YunxiNeural   (calm sharp financial analyst)
#   系统         -> zh-CN-XiaoyiNeural  (crisp central time bank announcer)
SHOTS = [
    (
        0.20,
        9.80,
        [
            (
                "L01",
                "时间首富盛爷",
                "zh-CN-YunjianNeural",
                "+17%",
                "哈哈只剩三分钟？时间变存款，我可是首富！",
                "盛爷：哈哈只剩3分钟寿命？全球时间变存款，我可是999年首富！",
            ),
            (
                "L02",
                "顾沉",
                "zh-CN-YunxiNeural",
                "+16%",
                "别急，三分钟够我用复利买断你一辈子。",
                "顾沉：别急，这3分钟够我用复利买断你一辈子。",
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
                "顾沉将两分钟拆成一百八十份微秒定存！",
                "系统：顾沉将2分钟拆成180份高频微秒定存，启动每秒1%复利滚存！",
            ),
            (
                "L04",
                "顾沉",
                "zh-CN-YunxiNeural",
                "+16%",
                "微账复利豁免门槛，指数一滚就能反超你。",
                "顾沉：大额门槛只防普通人，高频微账豁免复利，指数一滚就能反超你。",
            ),
            (
                "L05",
                "系统",
                "zh-CN-XiaoyiNeural",
                "+18%",
                "警告，顾沉冲破一千两百年，盛爷触发负利率！",
                "系统：警告，顾沉净值冲破1280年，盛爷闲置金库触发5%负利率！",
            ),
        ],
    ),
    (
        26.15,
        35.80,
        [
            (
                "L06",
                "时间首富盛爷",
                "zh-CN-YunjianNeural",
                "+18%",
                "我的怀表怎么在倒转，九百年全被冻结了？",
                "盛爷：我的双怀表怎么在倒转，999年怎么全被冻结划走了？",
            ),
            (
                "L07",
                "顾沉",
                "zh-CN-YunxiNeural",
                "+16%",
                "你签的对赌保函生效，谢谢盛爷送来金库。",
                "顾沉：刚才你签的对赌保函已生效，谢谢盛爷送来的整座金库。",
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
                "条款一，微账拆分触发零门槛复利倍增。",
                "系统：条款01通过，180份微账拆分合法触发零门槛复利倍增。",
            ),
            (
                "L09",
                "系统",
                "zh-CN-XiaoyiNeural",
                "+18%",
                "条款二，超五百年闲置仓每小时倒扣百分之五。",
                "系统：条款02生效，超500年闲置金库每小时倒扣5%保管费。",
            ),
            (
                "L10",
                "系统",
                "zh-CN-XiaoyiNeural",
                "+18%",
                "条款三，抵押清算完毕，盛爷余三分钟，顾沉新首富！",
                "系统：条款03清算完毕，盛爷领回00:03:00，顾沉1280年晋升新首富！",
            ),
        ],
    ),
    (
        52.15,
        61.80,
        [
            (
                "L11",
                "系统",
                "zh-CN-XiaoyiNeural",
                "+18%",
                "顾沉获评三S清算师，同步核发机密档案。",
                "系统：顾沉获评SSS级时间清算师，同步核发总行机密档案。",
            ),
            (
                "L12",
                "顾沉",
                "zh-CN-YunxiNeural",
                "+16%",
                "账目不对，谁故意留着这个三分钟缺口？",
                "顾沉：等等账目不对，为什么有人故意留着这个3分钟复利缺口？",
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
                "档案零一解封，有一百年流入第零号金库。",
                "系统：机密档案01解封，盛爷资产中有100年流入第0号清算金库。",
            ),
            (
                "L14",
                "系统",
                "zh-CN-XiaoyiNeural",
                "+18%",
                "全球初始三分钟样本共三人，前两位已失联。",
                "系统：全球初始00:03:00样本共3人，顾沉是03号，前两位已失联。",
            ),
            (
                "L15",
                "顾沉",
                "zh-CN-YunxiNeural",
                "+16%",
                "神秘行长发来回执，今晚二十四点汇率清零重算。",
                "顾沉：匿名行长发来回执，今晚24:00全球时间汇率将首次清零重算。",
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
                "全新九十五秒原创长番，现阶段免费试播！",
                "系统：全新95秒深度原创番《时间银行纪事》100%免费试播，永久不锁！",
            ),
            (
                "L17",
                "顾沉",
                "zh-CN-YunxiNeural",
                "+16%",
                "你只剩三分钟会怎么翻盘？评论扣字母投下集。",
                "顾沉：你开局只剩3分钟会怎么翻盘？评论区扣A或B或C投第2集！",
            ),
            (
                "L18",
                "系统",
                "zh-CN-XiaoyiNeural",
                "+18%",
                "收藏防走丢，投币催更，高赞神评写进第2集！",
                "系统：收藏防走丢加投币催更，高赞神评直接写进第2集彩蛋！",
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
    default_bgm = PROJ / "assets" / "bgm" / "ep047_bgm.wav"
    if default_bgm.exists():
        return default_bgm
    bgm_dir = PROJ / "assets" / "bgm"
    if bgm_dir.exists():
        wavs = sorted(bgm_dir.glob("*.wav"))
        if wavs:
            return wavs[0]
    raise FileNotFoundError(
        f"No BGM WAV found under {bgm_dir}. Fetch a fresh >=96s track via `./.venv/bin/python cli.py fetch-bgm` first."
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
    voice_out = AUDIO_DIR / "ep047_voiceover_master.wav"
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

    mix_out = AUDIO_DIR / "ep047_audio_mix.wav"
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
    srt_path = PROJ / "delivery" / "Ep047_时间银行第1集_subtitle.srt"
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")

    (AUDIO_DIR / "voice_timeline.json").write_text(
        json.dumps({"total_duration": TOTAL_DURATION, "lines": meta}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"[+] PERFECT EP047 AUDIO MASTER: {mix_out} ({ffprobe_dur(mix_out):.2f}s) & {srt_path}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Synthesize Ep047 95.0s 7-window voiceover, synced SRT, and -14 LUFS sidechain audio mix."
    )
    parser.add_argument(
        "--bgm", default=None, help="Path to 48kHz stereo BGM WAV (defaults to assets/bgm/ep047_bgm.wav)."
    )
    parser.add_argument("--proxy", default=PROXY, help="HTTP proxy URL for Edge-TTS (pass empty string to disable).")
    args = parser.parse_args()
    bgm_path = resolve_bgm_path(args.bgm)
    proxy = args.proxy or None
    asyncio.run(synth_all(bgm_path=bgm_path, proxy=proxy))


if __name__ == "__main__":
    main()
