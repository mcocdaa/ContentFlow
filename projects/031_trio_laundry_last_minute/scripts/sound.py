"""Cast the laundry scene, time the subtitles, and mix the original practical-style foley."""

import hashlib
import json
import sys
import wave
from pathlib import Path

import numpy as np
import torch
from scipy import signal

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT.parents[1]))
from core.audio_router import resolve_character_profile
from core.local_tts import LocalNeuralTTS, format_srt_timestamp

RATE = 24000
LENGTH = 90
OUT = PROJECT / "output"
CACHE = OUT / "voices"
rng = np.random.default_rng(31)
mix = np.zeros((RATE * LENGTH, 2), dtype=np.float32)


def place(start, sound, gain, pan=0):
    first = round(start * RATE)
    sound = sound[: len(mix) - first]
    mix[first : first + len(sound)] += sound[:, None] * gain * np.array([1 - pan, 1 + pan])


def noise(duration, low, high):
    amount = round(duration * RATE)
    filt = signal.butter(2, (low, high), btype="bandpass", fs=RATE, output="sos")
    raw = signal.sosfilt(filt, rng.normal(size=amount))
    return raw / (np.max(np.abs(raw)) + 1e-8)


def foley():
    # A revolving drum, circulating water, and individual cloth impacts.
    t = np.arange(len(mix)) / RATE
    rpm = 0.82 + 0.11 * np.sin(t * 0.45)
    position = 2 * np.pi * np.cumsum(rpm) / RATE
    rotation = 0.25 + 0.75 * (0.5 + 0.5 * np.cos(position)) ** 3
    envelope = np.minimum(1, t * 4) * np.minimum(1, (LENGTH - t) * 2)
    drum = noise(LENGTH, 80, 750) * rotation + 0.13 * np.sin(2 * np.pi * 91 * t + 0.65 * np.sin(position))
    place(0, drum * envelope, 0.093, 0.13)
    for time in np.arange(0.25, LENGTH - 0.4, 1.25):
        u = np.arange(round(RATE * 0.32)) / RATE
        place(time, noise(0.32, 60, 520) * np.exp(-u * 16), 0.13, 0.22)
    # A peeling paper lid, pouring hot water, chopsticks, slurps, and folding fabric.
    for start, dur, low, high, volume, pan in [
        (2.8, 0.44, 1200, 6500, 0.16, -0.35),
        (9.2, 1.15, 500, 6500, 0.21, -0.22),
        (21, 0.65, 700, 5300, 0.14, -0.25),
        (30.2, 0.71, 520, 4100, 0.22, -0.34),
        (38.82, 0.07, 900, 7700, 0.5, -0.15),
        (38.96, 0.06, 1400, 8800, 0.31, -0.1),
        (41.15, 0.62, 450, 3300, 0.24, -0.30),
        (42.28, 0.45, 600, 3900, 0.18, -0.26),
        (46.3, 0.52, 300, 3200, 0.20, -0.15),
        (64.7, 0.85, 110, 2600, 0.20, -0.36),
        (68.25, 0.55, 200, 3100, 0.16, -0.24),
        (75.55, 0.50, 180, 2900, 0.15, -0.24),
        (88.05, 0.09, 540, 3500, 0.32, -0.15),
    ]:
        u = np.linspace(0, 1, round(RATE * dur), endpoint=False)
        env = np.sin(np.pi * u) ** 0.65 * (0.77 + 0.23 * np.cos(13 * u))
        if dur < 0.1:
            env = np.minimum(1, u * 35) * np.exp(-6 * u)
        place(start, noise(dur, low, high) * env, volume, pan)
    for when, hz in [(10.58, 1120), (32.05, 1320), (66.9, 820), (67.16, 1090)]:
        u = np.arange(round(0.33 * RATE)) / RATE
        bell = sum(np.sin(2 * np.pi * hz * m * u) * a for m, a in [(1, 1), (2.51, 0.29), (3.98, 0.14)])
        place(when, bell * np.minimum(u * 420, 1) * np.exp(-15 * u), 0.085, 0.2)


def main():
    torch.set_num_threads(3)
    CACHE.mkdir(parents=True, exist_ok=True)
    scenes = []
    for row in (PROJECT / "dialogue.txt").read_text().splitlines():
        first, second, third = row.split(" ", 2)
        if first[0].isalpha():
            scenes.append(dict(shot=first, start=float(second), end=float(third), lines=[]))
        else:
            scenes[-1]["lines"].append(dict(start=float(first), speaker=second, text=third))
    cast = {"大肥鱼": "dafeiyu", "猫娘": "gemini_neko", "弱音": "yowane_haku"}
    pan = {"大肥鱼": -0.10, "猫娘": 0.12, "弱音": -0.04}
    tts = LocalNeuralTTS(device="cpu")
    cues = [line for scene in scenes for line in scene["lines"]]
    overruns = []
    foley()
    try:
        for i, line in enumerate(cues):
            profile = resolve_character_profile(cast[line["speaker"]])
            name = f"{profile.local_kokoro_voice}-{profile.default_speed}-{line['text']}"
            cache = CACHE / (hashlib.sha256(name.encode()).hexdigest()[:16] + ".npy")
            if not cache.exists():
                raw = tts._synth_kokoro(line["text"], profile.local_kokoro_voice, profile.default_speed)
                np.save(cache, raw)
            sound = np.load(cache)
            line["end"] = round(line["start"] + len(sound) / RATE, 3)
            boundary = next(s["end"] for s in scenes if line in s["lines"])
            deadline = min(cues[i + 1]["start"] if i + 1 < len(cues) else LENGTH, boundary)
            if line["end"] > deadline:
                overruns.append(f"Cue {i + 1} ends at {line['end']} after {deadline}: shorten {line['text']}")
            level = np.sqrt(np.mean(sound**2))
            place(line["start"], sound, 0.112 / max(0.025, level), pan[line["speaker"]])
            print(i + 1, line["speaker"], line["end"], flush=True)
    finally:
        tts.close()
    if overruns:
        raise ValueError("\n".join(overruns))
    timeline = json.dumps(dict(duration=LENGTH, scenes=scenes), ensure_ascii=False, indent=2)
    (PROJECT / "timeline.json").write_text(timeline + "\n")
    (PROJECT / "design/timeline-data.js").write_text("window.laundryTimeline = " + timeline + ";\n")
    dest = PROJECT / "delivery"
    dest.mkdir(exist_ok=True)
    (dest / "laundry.srt").write_text(
        "\n".join(
            f"{i}\n{format_srt_timestamp(x['start'])} --> {format_srt_timestamp(x['end'])}\n{x['speaker']}　{x['text']}\n"
            for i, x in enumerate(cues, 1)
        )
    )
    with wave.open(str(OUT / "episode.wav"), "wb") as w:
        w.setparams((2, 2, RATE, 0, "NONE", "not compressed"))
        w.writeframes(np.rint(mix / max(1.05, np.max(np.abs(mix)) * 1.045) * 32767).astype("<i2").tobytes())


if __name__ == "__main__":
    main()
