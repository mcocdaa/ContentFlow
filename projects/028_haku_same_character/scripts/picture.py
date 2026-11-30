"""Edit the two published episodes into the Ep028 recognition and frame-rate comparison."""

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

PROJECT = Path(__file__).resolve().parents[1]
WORK = PROJECT / "output"
CUTS = WORK / "cuts"
STORE = next(PROJECT.parent.glob("018_*/output/raw_acts"))
COURT = next(PROJECT.parent.glob("019_*/output/raw_acts"))
GLASSES = STORE / "act4_haku_glasses_cfo_takeover.mp4"
GAVEL = COURT / "act6_judge_verdict_boss_guilty.mp4"
MASTER = next(STORE.parents[1].glob("delivery/*_final.mp4"))
# See build_018_konbini_mutiny_60fps.py: three preceding 601-frame acts at 60 fps.
ACT4_START = 1803 / 60
PAPER, INK, RED = "#fff3dc", "#242940", "#a4313c"
FONT = "/usr/share/fonts/opentype/noto/NotoSansCJK-{}.ttc"


@dataclass(frozen=True)
class Clip:
    path: Path
    at: float
    slow: float = 1
    crop: str = "1920:1080:0:0"
    freeze: bool = False


def original_pair(at=0.5, slow=1, freeze=False, detail=False):
    crop = "1024:576:440:180" if detail else "1920:1080:0:0"
    return [Clip(GLASSES, at, slow, crop, freeze), Clip(MASTER, ACT4_START + at, slow, crop, freeze)]


roles = ["便利店  /  查账", "法庭  /  宣判"]
rates = ["原始镜头  ·  每秒 24 帧", "第十八期成片  ·  每秒 60 帧"]
roles_close = [Clip(GLASSES, 0.45, 2.5), Clip(GAVEL, 5.5, 2)]
scenes = [
    (2, "昨天，在便利店", [Clip(GLASSES, 0.3)], []),
    (5.5, "今天，在法庭", [Clip(GAVEL, 1.0)], []),
    (9, "是同一个人。她叫弱音。", roles_close, roles),
    (12, "四毛钱的运营经费", [Clip(STORE / "act1_four_mao_oden_panic.mp4", 1.5)], []),
    (15.5, "她带着账单进来了", [Clip(STORE / "act3_haku_door_entrance_receipt.mp4", 5.2)], []),
    (18.5, "这次，她站在审判席上", [Clip(GAVEL, 0.3)], []),
    (21, "这一回轮到她宣判", [Clip(GAVEL, 5.4)], []),
    (27, "有一处细节画得不一样", roles_close, roles),
    (33, "看左边镜框的下沿", [Clip(GLASSES, 0.35, 2.5, "1536:864:144:120")], []),
    (39, "再看法庭的近景", [Clip(GAVEL, 5.5, 2, "1536:864:144:120")], []),
    (
        45,
        "再对一次刘海和瞳色",
        [Clip(GLASSES, 0.6, 3, "1280:720:300:160"), Clip(GAVEL, 6, 2, "1280:720:300:160")],
        roles,
    ),
    (51, "角色相同，画法有差别", [Clip(GLASSES, 5.8, 1.5), Clip(GAVEL, 0.5, 1.5)], roles),
    (55, "补到六十帧，动作会变快吗？", [Clip(GLASSES, 0.25, 1.6)], []),
    (57, "从同一个瞬间开始", original_pair(freeze=True), rates),
    (59.5, "原速  /  两边同时播放", original_pair(), rates),
    (62, "原速  /  再看一遍", original_pair(), rates),
    (67, "半速  /  看指尖和镜桥", original_pair(slow=2), rates),
    (68, "停在这里，一起对时间", original_pair(1, freeze=True, detail=True), rates),
    (74, "原镜头第 1.00 秒", original_pair(1, freeze=True, detail=True), ["原片  ·  帧号 24", "成片  ·  31.050 秒"]),
    (80, "原镜头第 2.00 秒", original_pair(2, freeze=True, detail=True), ["原片  ·  帧号 48", "成片  ·  32.050 秒"]),
    (82.5, "同样长的 2.5 秒", original_pair(), ["原片  ·  60 帧", "成片  ·  150 帧"]),
    (85, "再看一遍完整动作", original_pair(), ["原片  ·  60 帧", "成片  ·  150 帧"]),
    (90, "你第一眼看的是哪里？", [Clip(GLASSES, 0.35, 2), Clip(GAVEL, 5.6, 2)], roles),
]


def label(draw, xy, text, size, color, bold=True):
    face = ImageFont.truetype(FONT.format("Bold" if bold else "Regular"), size=size, index=2)
    draw.text(xy, text, font=face, fill=color, anchor="lm")


def slate(number, title, pair_labels):
    layer = Image.new("RGBA", (1920, 1080))
    draw = ImageDraw.Draw(layer)
    if pair_labels:
        draw.rectangle((0, 0, 1919, 1079), fill=PAPER)
        label(draw, (72, 76), "合租剧场   /   镜头回看", 35, RED)
        label(draw, (68, 160), title, 78, INK)
        for x, name in zip((72, 984), pair_labels, strict=True):
            draw.rectangle((x, 268, x + 863, 753), fill=(0, 0, 0, 0))
            draw.rectangle((x, 754, x + 863, 760), fill=RED)
            label(draw, (x, 817), name, 49, INK)
        draw.rectangle((0, 892, 1919, 1079), fill=INK)
    else:
        font = ImageFont.truetype(FONT.format("Bold"), size=43, index=2)
        width = int(draw.textlength(title, font=font))
        draw.rounded_rectangle((55, 48, 115 + width, 130), radius=18, fill=(29, 33, 51, 233))
        draw.rectangle((54, 65, 61, 113), fill="#ffb76e")
        label(draw, (83, 87), title, 43, "#fff4de")
        for y in range(890, 1080):
            alpha = round(212 * (min(1, (y - 890) / 90)))
            draw.line((0, y, 1919, y), fill=(26, 29, 42, alpha))
    path = CUTS / f"{number:02}.png"
    layer.save(path)
    return path


def captions():
    source = (PROJECT / "design/episode/assets/episode.srt").read_text()
    (PROJECT / "delivery/Ep028_同一个人_subtitle.srt").write_text(source)
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 0
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Voice,Noto Sans CJK SC,64,&H00FFFFFF,&H00FFFFFF,&H001E1C25,&H001E1C25,-1,0,0,0,100,100,0,0,1,2,0,2,100,100,58,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    rows = []
    for _, stamps, words in [cue.strip().split("\n", 2) for cue in source.strip().split("\n\n")]:
        times = [s.replace(",", ".")[:-1] for s in stamps.split(" --> ")]
        # A phrase break keeps mobile subtitles to two short centered lines.
        if len(words) >= 24:
            spaces = [m.end() for m in re.finditer("[，。？]", words) if 7 < m.end() < len(words) - 5]
            if spaces:
                n = min(spaces, key=lambda i: abs(i - len(words) / 2))
                words = words[:n] + r"\N" + words[n:]
        rows.append(f"Dialogue: 0,{times[0]},{times[1]},Voice,,0,0,0,,{words}")
    (CUTS / "voice.ass").write_text(header + "\n".join(rows))


def render(number, start, end, title, clips, names):
    duration = end - start
    badge = slate(number, title, names)
    args = ["ffmpeg", "-v", "error", "-nostdin", "-y", "-filter_complex_threads", "3"]
    graph = []
    for i, clip in enumerate(clips):
        read = 0.12 if clip.freeze else duration / clip.slow + 0.12
        args += ["-threads", "2", "-ss", f"{clip.at:.7f}", "-t", str(read), "-i", str(clip.path)]
        target = "864:486" if names else "1920:1080"
        first = "trim=end_frame=1," if clip.freeze else ""
        graph.append(
            f"[{i}:v]{first}settb=1/60000,setpts=(PTS-STARTPTS)*{clip.slow},crop={clip.crop},"
            f"scale={target}:flags=lanczos,setsar=1,fps=60:round=up,tpad=stop_mode=clone:stop_duration={duration}[v{i}]"
        )
    if names:
        graph += ["[v0]pad=1920:1080:72:268[canvas]", "[canvas][v1]overlay=984:268[base]"]
    else:
        graph += ["[v0]null[base]"]
    args += ["-i", str(badge)]
    graph += [
        f"[base][{len(clips)}:v]overlay=0:0,settb=1/60000,setpts=PTS+{start}/TB,"
        "ass=voice.ass,setpts=PTS-STARTPTS,setsar=1,format=yuv420p[final]"
    ]
    dest = CUTS / f"{number:02}.mp4"
    args += [
        "-filter_complex",
        ";".join(graph),
        "-map",
        "[final]",
        "-an",
        "-frames:v",
        str(round(duration * 60)),
        "-c:v",
        "libx264",
        "-threads",
        "5",
        "-preset",
        "veryfast",
        "-crf",
        "17",
        "-bf",
        "0",
        "-colorspace",
        "bt709",
        "-color_trc",
        "bt709",
        "-color_primaries",
        "bt709",
        "-video_track_timescale",
        "60000",
        str(dest),
    ]
    subprocess.run(args, check=True, cwd=CUTS)
    return dest


if __name__ == "__main__":
    CUTS.mkdir(parents=True, exist_ok=True)
    captions()
    start = 0
    paths = []
    for number, (end, title, clips, names) in enumerate(scenes):
        print(f"{start:g}–{end:g} {title}", flush=True)
        paths.append(render(number, start, end, title, clips, names))
        start = end
    (CUTS / "clips.txt").write_text("".join(f"file '{p.name}'\n" for p in paths))
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            "clips.txt",
            "-c",
            "copy",
            "-video_track_timescale",
            "60000",
            str(WORK / "picture.mp4"),
        ],
        cwd=CUTS,
        check=True,
    )
