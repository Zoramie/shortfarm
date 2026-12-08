"""Bande son générée par code : effets (tic-tac, whoosh, ding, jingle), voix, musique avec ducking."""
from __future__ import annotations

import random
from pathlib import Path

import numpy as np

from .tts import SR, decode


def _env(n: int, decay: float) -> np.ndarray:
    return np.exp(-np.linspace(0, decay, n, dtype=np.float32))


def tick(strong: bool = False) -> np.ndarray:
    n = int(0.035 * SR)
    t = np.arange(n) / SR
    f = 1700 if strong else 1300
    return (0.5 if strong else 0.32) * np.sin(2 * np.pi * f * t).astype(np.float32) * _env(n, 9)


def whoosh() -> np.ndarray:
    n = int(0.28 * SR)
    noise = np.random.default_rng(1).standard_normal(n).astype(np.float32)
    kernel = np.ones(24, dtype=np.float32) / 24
    noise = np.convolve(noise, kernel, mode="same")
    shape = np.sin(np.linspace(0, np.pi, n, dtype=np.float32)) ** 2
    return 0.35 * noise * shape


def ding() -> np.ndarray:
    n = int(0.7 * SR)
    t = np.arange(n) / SR
    s = sum(a * np.sin(2 * np.pi * f * t) for f, a in ((1046.5, 0.5), (1568, 0.3), (2093, 0.15)))
    return (0.55 * s * _env(n, 6)).astype(np.float32)


def jingle() -> np.ndarray:
    out = np.zeros(int(0.9 * SR), dtype=np.float32)
    for i, f in enumerate((523.25, 659.25, 783.99, 1046.5)):
        n = int(0.35 * SR)
        t = np.arange(n) / SR
        note = 0.35 * np.sin(2 * np.pi * f * t).astype(np.float32) * _env(n, 5)
        s = int(i * 0.11 * SR)
        out[s:s + n] += note[: len(out) - s]
    return out


class Mixer:
    def __init__(self, duration: float):
        self.buf = np.zeros(int(duration * SR) + SR, dtype=np.float32)
        self.voice = np.zeros_like(self.buf)

    def add(self, clip: np.ndarray | None, at: float, gain: float = 1.0, is_voice: bool = False) -> None:
        if clip is None:
            return
        s = int(at * SR)
        e = min(len(self.buf), s + len(clip))
        if e <= s:
            return
        self.buf[s:e] += gain * clip[: e - s]
        if is_voice:
            self.voice[s:e] += np.abs(clip[: e - s])

    def add_music(self, music_dir: Path, volume: float, seed: int) -> None:
        tracks = sorted(music_dir.glob("*.mp3")) if music_dir.exists() else []
        if not tracks:
            return
        m = decode(random.Random(seed).choice(tracks))
        reps = int(np.ceil(len(self.buf) / len(m)))
        m = np.tile(m, reps)[: len(self.buf)]
        # ducking : la musique baisse quand la voix parle
        k = int(0.15 * SR)
        envv = np.convolve(self.voice, np.ones(k, dtype=np.float32) / k, mode="same")
        duck = 1.0 - 0.65 * np.clip(envv * 8, 0, 1)
        self.buf += volume * m * duck

    def write(self, path: Path, duration: float) -> Path:
        import wave

        x = self.buf[: int(duration * SR)]
        peak = float(np.max(np.abs(x))) or 1.0
        x = x / peak * 0.89
        pcm = (x * 32767).astype("<i2").tobytes()
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes(pcm)
        return path
