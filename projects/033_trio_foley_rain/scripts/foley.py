"""Build the original foley for episode 033. All sounds are synthesized locally."""

from pathlib import Path

import numpy as np
from scipy import signal
from scipy.io import wavfile

RATE = 48_000
OUT = Path(__file__).resolve().parents[1] / "output"
SPEECH = (
    (0.1, 2.9),
    (8.1, 13.5),
    (14, 16.8),
    (22, 29.5),
    (32, 34.8),
    (40, 47.5),
    (50, 52.8),
    (58, 65.5),
    (69, 72.5),
    (81, 87.5),
)


def times(seconds):
    return np.arange(round(RATE * seconds), dtype=np.float32) / RATE


def noise(rng, seconds, band):
    filt = signal.butter(2, band, fs=RATE, btype="bandpass", output="sos")
    filtered = signal.sosfilt(filt, rng.standard_normal(round(seconds * RATE)))
    return (filtered / np.sqrt(np.mean(filtered**2))).astype(np.float32)


def place(track, start, sound, level):
    first = round(start * RATE)
    count = min(len(sound), len(track) - first)
    if count > 0:
        track[first : first + count] += sound[:count] * level


def stereo(mono, pan):
    angle = (1 + pan) * np.pi / 4
    return mono[:, None] * np.array([np.cos(angle), np.sin(angle)], dtype=np.float32)


def rice(rng):
    """Many small grains strike, bounce, and roll across a resonant steel tray."""
    tray = np.zeros((round(RATE * 5.2), 2), np.float32)
    t = times(0.048)
    hits = []
    for _ in range(36):
        scale = rng.uniform(0.76, 1.38)
        click = noise(rng, 0.048, (1_650, 11_400)) * np.exp(-t * 540)
        for hz, decay, strength in [(1920, 145, 0.62), (3365, 205, 0.35), (4980, 330, 0.18)]:
            click += strength * np.sin(2 * np.pi * hz * scale * t) * np.exp(-t * decay)
        hits.append(click * np.minimum(t * 5500, 1))
    for start, roll_length, pan in [(0.05, 1.57, -0.62), (1.16, 2.0, 0.52), (3.32, 1.46, -0.18)]:
        for _ in range(round(roll_length * 132)):
            offset = rng.beta(1.65, 2.55) * roll_length
            gain = rng.uniform(0.08, 0.60)
            stereo_hit = stereo(hits[rng.integers(len(hits))], np.clip(pan + offset / roll_length - 0.5, -1, 1))
            place(tray, start + offset, stereo_hit, gain)
            place(tray, start + offset + rng.uniform(0.015, 0.045), stereo_hit, gain * 0.31)
    return tray


def umbrella(rng):
    """Air catching fabric, then the ribs and wet canopy snapping taut."""
    canopy = np.zeros((round(RATE * 4.8), 2), np.float32)
    for start, duration, pan in [(0.18, 0.78, -0.56), (1.46, 0.54, 0.53), (2.82, 1.11, -0.25)]:
        t = times(duration)
        phase = t / duration
        billow = np.sin(np.pi * phase) ** 1.6
        flutter = 0.62 + 0.38 * np.cos(2 * np.pi * (5 * t + 3 * t**2))
        cloth = noise(rng, duration, (140, 1700)) * billow * flutter
        cloth += 0.30 * noise(rng, duration, (1800, 6500)) * billow**4
        place(canopy, start, stereo(cloth, pan), 0.75)
        snap_t = times(0.19)
        snap = noise(rng, 0.19, (260, 5900)) * np.minimum(snap_t * 820, 1) * np.exp(-snap_t * 44)
        place(canopy, start + duration * 0.70, stereo(snap, pan * -0.45), 1.28)
    return canopy


def thunder_sheet(rng):
    """A buckling sheet excites low, inharmonic modes and rattling edges."""
    sheet = np.zeros((round(RATE * 5.7), 2), np.float32)
    for start, duration, strength, pan in [
        (0.06, 3.8, 0.86, -0.15),
        (1.44, 3.1, 0.63, 0.32),
        (3.22, 2.29, 0.42, -0.30),
    ]:
        t = times(duration)
        attack = 1 - np.exp(-t * 9)
        growl = noise(rng, duration, (44, 184)) * attack * np.exp(-t * 1.45)
        for hz, modal_gain in [(62, 0.39), (109, 0.34), (183, 0.24), (287, 0.14)]:
            drift = rng.uniform(0.84, 1.26)
            phase = 2 * np.pi * (hz * t + 1.25 * np.sin(5 * t * drift))
            growl += np.sin(phase) * modal_gain * attack * np.exp(-t * (1.3 + hz / 290))
        edge = noise(rng, duration, (210, 1120))
        growl += edge * (0.6 + 0.4 * np.cos(30 * t)) * attack * np.exp(-t * 1.96) * 0.64
        place(sheet, start, stereo(growl, pan), strength)
    return sheet


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(33)
    # Match the peak levels without suppressing the sharp grain and fabric transients.
    effects = [rice(rng), umbrella(rng), thunder_sheet(rng)]
    for clip, peak in zip(effects, [0.44, 0.55, 0.56], strict=True):
        clip *= peak / np.abs(clip).max()
    grains, cloth, sheet = effects
    mix = np.zeros((RATE * 90, 2), dtype=np.float32)
    # Quiet room tone gives the pauses an acoustic floor.
    for ch in (0, 1):
        mix[:, ch] = noise(rng, 90, (72, 520)) * 0.008

    # Replay the same take at each reveal so the answer is audible.
    for source, blind, reveal in [(grains, 16.75, 26.7), (cloth, 34.75, 44.9), (sheet, 52.25, 62.9)]:
        place(mix, blind, source, 1)
        place(mix, reveal, source, 1)

    def rain_scene(start, duration):
        weather = np.zeros((round(RATE * duration), 2), dtype=np.float32)
        for second in np.arange(0, duration, 3.7):
            place(weather, second, grains, 0.93)
        for second in np.arange(0.36, duration, 4.45):
            place(weather, second, cloth, 0.47)
        for second in np.arange(0.72, duration, 5.9):
            place(weather, second, sheet, 0.63)
        envelope = np.minimum(times(duration) / 0.08, 1)
        envelope *= np.minimum((duration - times(duration)) / 0.64, 1)
        place(mix, start, weather * envelope[:, None], 1)

    rain_scene(0, 6.6)
    rain_scene(69, 12)
    # One last short spill of rice, after the final line.
    last_grains = grains[: round(1.95 * RATE)].copy()
    last_grains[-4800:] *= np.linspace(1, 0, 4800, dtype=np.float32)[:, None]
    place(mix, 87.85, last_grains, 0.58)

    # Smooth fades leave the exposed audition at full volume after each prompt.
    duck = np.ones(len(mix), dtype=np.float32)
    for begin, end in SPEECH:
        start, stop = round(begin * RATE), round(end * RATE)
        lead, tail = min(round(0.13 * RATE), start), round(0.25 * RATE)
        duck[start - lead : start] = np.linspace(1, 0.30, lead, dtype=np.float32)
        duck[start:stop] = 0.30
        duck[stop : stop + tail] = np.linspace(0.30, 1, tail, dtype=np.float32)
    mix *= duck[:, None]
    mix[:480] *= np.linspace(0, 1, 480, dtype=np.float32)[:, None]
    mix[-RATE // 3 :] *= np.linspace(1, 0, RATE // 3, dtype=np.float32)[:, None]
    wavfile.write(OUT / "foley.wav", RATE, np.rint(np.clip(mix, -1, 1) * 32767).astype("<i2"))


if __name__ == "__main__":
    main()
