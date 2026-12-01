"""Edit the original Ep018 take against its delivered master on a contact-sheet timeline."""

import json
import math
import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

PROJECT = Path(__file__).resolve().parents[1]
STORE = next(PROJECT.parent.glob("018_ai_flatshare*"))
ORIGINAL = STORE / "output/raw_acts/act4_haku_glasses_cfo_takeover.mp4"
MASTER = next((STORE / "delivery").glob("*_final.mp4"))
# The preceding three acts of Ep018 each contain 601 delivery frames at 60 fps.
MASTER_IN = 1803 / 60
WORK = PROJECT / "output"
CUTS = WORK / "workshop"
DELIVERY = PROJECT / "delivery"
SCRIPT = PROJECT / "design/episode"
FONT = "/usr/share/fonts/opentype/noto/NotoSansCJK-{}.ttc"
INK, PAPER, BLUE, CORAL = "#182842", "#f1f4ec", "#155f94", "#a63529"
ORIGIN_X, STEP, LOOP = 357, 462, 2.5
PANEL_XS, PANEL_Y = (64, 992), 224
LAYOUTS = {"wide": "1472:828:224:0", "detail": "1216:684:344:130"}


def ff(args, cwd=WORK):
    subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", *args], cwd=cwd, check=True)


def font(size, weight="Bold"):
    return ImageFont.truetype(FONT.format(weight), size, index=2)


def label(draw, xy, text, size, fill=INK, anchor="lm", weight="Bold"):
    draw.text(xy, text, font=font(size, weight), fill=fill, anchor=anchor)


def tick_x(seconds):
    return round(ORIGIN_X + seconds * STEP)


def board(row, output):
    im = Image.new("RGBA", (1920, 1080), PAPER)
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, 1919, 9), fill="#206a75")
    label(d, (64, 51), "剪辑练习室   /   弱音推眼镜", 31, "#27616b")
    label(d, (1856, 51), row["chapter"], 35, "#27616b", "rm")
    label(d, (62, 119), row["head"], 65)
    label(d, (65, 189), row["note"], 37, "#415465")
    for x, cap, color in zip(PANEL_XS, ("原镜头　24 帧/秒", "交付成片　60 帧/秒"), (BLUE, CORAL), strict=True):
        d.rectangle((x, PANEL_Y, x + 863, PANEL_Y + 485), fill=(0, 0, 0, 0))
        d.rectangle((x, PANEL_Y + 486, x + 863, PANEL_Y + 491), fill=color)
        d.rounded_rectangle((x + 12, PANEL_Y + 12, x + 295, PANEL_Y + 67), radius=9, fill="#fcfaf0")
        label(d, (x + 26, PANEL_Y + 39), cap, 30, color)
    for i in range(13):
        x = tick_x(i / 4)
        d.line((x, 762, x, 909), fill="#bbc8c0", width=2)
        if i % 2 == 0:
            label(d, (x, 750), f"{i / 4:g} s", 27, "#44586b", "mm")
    for y, text, color in [(803, "左轨　原镜头", BLUE), (882, "右轨　成片", CORAL)]:
        label(d, (67, y), text, 36, color)
        d.rounded_rectangle((tick_x(0) - 9, y - 22, tick_x(3) + 15, y + 23), radius=13, fill="#dbe5e0")
    d.rectangle((0, 941, 1919, 1079), fill=INK)
    im.save(output)


def ass_time(sec):
    cs = round(sec * 100)
    return f"{cs // 360000}:{cs // 6000 % 60:02}:{cs // 100 % 60:02}.{cs % 100:02}"


def ass_color(hex_color):
    rgb = hex_color.lstrip("#")
    return f"&H{rgb[4:]}{rgb[2:4]}{rgb[:2]}&"


def subtitles():
    source = SCRIPT / "assets/episode.srt"
    shutil.copyfile(source, DELIVERY / "workshop.srt")

    def to_seconds(stamp):
        return sum(
            float(n) * factor for n, factor in zip(stamp.replace(",", ".").split(":"), (3600, 60, 1), strict=True)
        )

    rows = []
    for cue in source.read_text().strip().split("\n\n"):
        _, time_range, words = cue.split("\n", 2)
        start, stop = time_range.split(" --> ")
        rows.append((to_seconds(start), to_seconds(stop), words.replace("\n", r"\N")))
    return rows


def scene_ass(row, subs, dest):
    text = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 0
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Label,Noto Sans CJK SC,35,&H00241914,&H00241914,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1
Style: Voice,Noto Sans CJK SC,55,&H00FFFFFF,&H00FFFFFF,&H00412818,&H00412818,-1,0,0,0,100,100,0,0,1,0,0,5,68,68,0,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = []
    at, dur, mode, shift = row["at"], row["until"] - row["at"], row["mode"], row["offset"]

    def event(start, stop, body, style="Label"):
        if stop > start:
            events.append(f"Dialogue: 0,{ass_time(start)},{ass_time(stop)},{style},,0,0,0,,{body}")

    if at >= 28 and mode != "quiz" and at not in (54,):
        for y, color, offset in ((803, BLUE, 0), (882, CORAL, shift)):
            for time, name in ((1, "A"), (2, "B")):
                if (at < 34 or at in (61, 142)) and name == "B":
                    continue
                for glyph, space, size in (("◆", 0, 36), (name, 33, 35)):
                    x = tick_x(time + offset) + space
                    if mode == "align" and y == 882:
                        pos = rf"\move({x},{y},{tick_x(time) + space},{y},1200,3500)"
                    else:
                        pos = rf"\pos({x},{y})"
                    event(0, dur, rf"{{{pos}\1c{ass_color(color)}\fs{size}}}{glyph}")

    # A pair display may be frozen at the same action on each independently positioned track.
    if mode.startswith("match") or mode.startswith("f") or mode == "align":
        anchor = 2 if mode.endswith("B") else 1
        for y, color, offset in ((803, BLUE, 0), (882, CORAL, shift if mode.startswith("match") else 0)):
            x = tick_x(anchor + offset)
            if mode == "align" and y == 882:
                pos = rf"\move({tick_x(anchor + shift)},{y - 33},{x},{y - 33},1200,3500)"
            else:
                pos = rf"\pos({x},{y - 33})"
            event(0, dur, rf"{{{pos}\1c{ass_color(color)}\fs27}}▼")
    else:
        for i in range(math.ceil(dur / LOOP)):
            left = i * LOOP
            right = min(dur, left + LOOP)
            for y, color in ((803, BLUE), (882, CORAL)):
                event(
                    left,
                    right,
                    rf"{{\move({tick_x(0.5)},{y - 30},{tick_x(0.5 + right - left)},{y - 30})\1c{ass_color(color)}\fs28}}▼",
                )

    for start, stop, words in subs:
        if at <= start < row["until"]:
            event(start - at, min(stop - at, dur), rf"{{\pos(960,1004)}}{words}", "Voice")
    dest.write_text(text + "\n".join(events))


def sources(row):
    mode = row["mode"]
    shift = row["offset"]
    frozen = mode.startswith(("match", "f")) or mode == "align"
    start = (2 if mode.endswith("B") else 1) if frozen else 0.5
    # Match frames show A/A or B/B; live loops sample both tracks at the same playhead.
    if frozen:
        right = start
    else:
        right = start - shift
    layout = "wide" if mode == "run" else "detail"
    return start, right, frozen, layout


def tile(side, start, still, layout):
    name = f"{side}-{round(start * 100):03}-{layout}-{'hold' if still else 'live'}.mp4"
    dest = CUTS / name
    source = MASTER if side == "right" else ORIGINAL
    if dest.exists() and dest.stat().st_mtime >= max(source.stat().st_mtime, Path(__file__).stat().st_mtime):
        return dest
    seconds = start + (MASTER_IN if side == "right" else 0)
    filters = f"crop={LAYOUTS[layout]},scale=864:486:flags=lanczos,setsar=1,setpts=PTS-STARTPTS,fps=60"
    tmp = dest.with_name("tile.tmp.mp4")
    ff(
        [
            "-threads",
            "2",
            "-ss",
            f"{seconds:.6f}",
            "-i",
            str(MASTER if side == "right" else ORIGINAL),
            "-vf",
            filters,
            "-an",
            "-frames:v",
            str(1 if still else round(LOOP * 60)),
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-crf",
            "14",
            "-threads",
            "2",
            "-bf",
            "0",
            "-pix_fmt",
            "yuv420p",
            str(tmp),
        ]
    )
    tmp.replace(dest)
    return dest


def render_scene(n, row, subs):
    output = CUTS / f"cut{n:02}.mp4"
    overlay = CUTS / f"labels{n:02}.png"
    board(row, overlay)
    ass = CUTS / f"rows{n:02}.ass"
    scene_ass(row, subs, ass)
    left_at, right_at, frozen, layout = sources(row)
    left, right = tile("left", left_at, frozen, layout), tile("right", right_at, frozen, layout)
    seconds = row["until"] - row["at"]
    inputs = []
    for file in (left, right):
        inputs.extend(["-threads", "1", "-stream_loop", "-1", "-i", str(file)])
    inputs += ["-i", str(overlay)]
    graph = (
        f"[0:v]pad=1920:1080:{PANEL_XS[0]}:{PANEL_Y}[base];"
        f"[base][1:v]overlay={PANEL_XS[1]}:{PANEL_Y}[views];"
        f"[views][2:v]overlay=0:0,ass={ass.name},setsar=1,format=yuv420p[frame]"
    )
    tmp = CUTS / "cut.tmp.mp4"
    ff(
        [
            "-filter_complex_threads",
            "3",
            *inputs,
            "-filter_complex",
            graph,
            "-map",
            "[frame]",
            "-an",
            "-frames:v",
            str(round(seconds * 60)),
            "-c:v",
            "libx264",
            "-threads",
            "4",
            "-preset",
            "veryfast",
            "-crf",
            "18",
            "-colorspace",
            "bt709",
            "-color_trc",
            "bt709",
            "-color_primaries",
            "bt709",
            "-bf",
            "0",
            "-video_track_timescale",
            "60000",
            str(tmp),
        ],
        CUTS,
    )
    tmp.replace(output)
    return output


def covers():
    still = WORK / "cover_source.jpg"
    ff(["-ss", "1.000", "-i", str(ORIGINAL), "-frames:v", "1", "-threads", "1", "-update", "1", str(still)])
    with Image.open(still) as photo:
        for width, suffix in ((1920, ""), (1440, "_4x3")):
            im = Image.new("RGB", (width, 1080), "#faf1dd")
            art_width = round(width * 0.52)
            top = 0
            units = 0.88
            left = 953 - art_width * units * 0.52
            box = (left, top, left + art_width * units, top + 1080 * units)
            im.paste(photo.resize((art_width, 1080), Image.Resampling.LANCZOS, box=box))
            d = ImageDraw.Draw(im)
            d.rectangle((art_width, 0, art_width + 15, 1080), fill="#ef945c")
            x = art_width + round(width * 0.033)
            label(d, (x, 184), "剪 辑 跟 练", round(width * 0.035), BLUE)
            label(d, (x, 340), "这一下", round(width * 0.067))
            label(d, (x, 528), "快了？", round(width * 0.10))
            label(d, (x, 702), "错开半秒再看", round(width * 0.052), CORAL)
            for y, w, c in ((857, 0, BLUE), (926, 0.07, CORAL)):
                d.rounded_rectangle((x, y, width - 45, y + 19), radius=9, fill="#d8d8c9")
                marker = x + width * (0.12 + w)
                d.ellipse((marker - 14, y - 6, marker + 14, y + 25), fill=c)
            im.save(DELIVERY / f"workshop_cover{suffix}.jpg", quality=94, subsampling=0)


def main():
    CUTS.mkdir(parents=True, exist_ok=True)
    DELIVERY.mkdir(exist_ok=True)
    plan = json.loads((SCRIPT / "narration.json").read_text())
    subs = subtitles()
    covers()
    files = []
    for n, row in enumerate(plan):
        print(f"{row['at']:3d}–{row['until']:3d} {row['head']}", flush=True)
        cut = render_scene(n, row, subs)
        files.append(cut)
        if row["at"] in (0, 34, 61, 98, 150, 174):
            ff(
                [
                    "-ss",
                    "2",
                    "-i",
                    str(cut),
                    "-vf",
                    "scale=960:540",
                    "-frames:v",
                    "1",
                    "-threads",
                    "1",
                    "-update",
                    "1",
                    str(WORK / f"preview_{row['at']:03}.jpg"),
                ]
            )
    (CUTS / "list.txt").write_text("".join(f"file '{p.name}'\n" for p in files))
    ff(
        [
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            "list.txt",
            "-c",
            "copy",
            "-video_track_timescale",
            "60000",
            str(WORK / "picture.mp4"),
        ],
        CUTS,
    )


if __name__ == "__main__":
    main()
