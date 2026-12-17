"""Bande son générée par code : effets (tic-tac, whoosh, ding, jingle), voix, musique avec ducking."""
from __future__ import annotations

import random
from functools import lru_cache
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


SFX = Path(__file__).resolve().parent.parent / "assets" / "sfx"


@lru_cache(maxsize=1)
def _transition_file() -> np.ndarray | None:
    """Son de transition fourni par Nils (assets/sfx/transition.mp3, ElevenLabs), coupé à 0,8 s avec fondu."""
    f = SFX / "transition.mp3"
    if not f.exists():
        return None
    a = decode(f)[: int(0.8 * SR)]
    fade = min(len(a), int(0.08 * SR))
    a[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)
    return 0.7 * a


def whoosh() -> np.ndarray:
    clip = _transition_file()
    if clip is not None:
        return clip
    n = int(0.28 * SR)
    noise = np.random.default_rng(1).standard_normal(n).astype(np.float32)
    kernel = np.ones(24, dtype=np.float32) / 24
    noise = np.convolve(noise, kernel, mode="same")
    shape = np.sin(np.linspace(0, np.pi, n, dtype=np.float32)) ** 2
    return 0.35 * noise * shape


def impact() -> np.ndarray:
    """Coup sourd + claquement à l'image 0 (accroche « punch ») : le son démarre fort, sans montée."""
    n = int(0.45 * SR)
    t = np.arange(n) / SR
    f = 95 * np.exp(-t * 7) + 45  # chute de hauteur = « boum »
    body = np.sin(2 * np.pi * np.cumsum(f) / SR).astype(np.float32) * _env(n, 7)
    click = np.random.default_rng(3).standard_normal(n).astype(np.float32) * _env(n, 60)
    return 0.9 * body + 0.25 * click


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

    def add_music(self, music_dir: Path, volume: float, seed: int, mode: str = "file") -> None:
        """mode : file (pistes .mp3 du dossier, sinon synthèse) | synth (boucle générée) | none."""
        if mode == "none":
            return
        tracks = sorted(music_dir.glob("*.mp3")) if music_dir.exists() and mode == "file" else []
        m = decode(random.Random(seed).choice(tracks)) if tracks else synth_loop(seed)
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


def synth_loop(seed: int, bars: int = 8) -> np.ndarray:
    """Boucle électro rythmée générée par le code (libre de droits) : kick, charleston, basse, arpège."""
    rnd = random.Random(seed)
    bpm = rnd.choice([118, 122, 126, 128])
    beat = int(SR * 60 / bpm)
    n = beat * 4 * bars
    out = np.zeros(n, dtype=np.float32)
    roots = rnd.choice([[57, 53, 48, 55], [52, 48, 55, 50], [50, 46, 53, 48], [55, 52, 48, 50]])  # MIDI
    hz = lambda m: 440.0 * 2 ** ((m - 69) / 12)  # noqa: E731
    kn = int(0.18 * SR)
    kt = np.arange(kn) / SR
    kick = np.sin(2 * np.pi * (50 + 90 * np.exp(-kt * 30)) * kt).astype(np.float32) * _env(kn, 6)
    hn = int(0.03 * SR)
    hat = np.random.default_rng(seed).standard_normal(hn).astype(np.float32) * _env(hn, 8) * 0.18
    hat = np.diff(hat, prepend=0)  # passe-haut grossier
    for b in range(4 * bars):
        st = b * beat
        out[st:st + kn] += kick[: n - st] * 0.9
        for h in (beat // 2,):
            p = st + h
            out[p:p + hn] += hat[: max(0, n - p)]
        root = roots[(b // 4) % 4]
        # basse en croches décalées
        bn = beat // 2
        t = np.arange(bn) / SR
        f = hz(root - 12)
        bass = (np.sign(np.sin(2 * np.pi * f * t)) * 0.12 + np.sin(2 * np.pi * f * t) * 0.25).astype(np.float32)
        p = st + beat // 2
        out[p:p + bn] += (bass * _env(bn, 3))[: max(0, n - p)]
        # arpège pluck en doubles croches
        sn = beat // 4
        t = np.arange(sn) / SR
        for k, iv in enumerate((0, 7, 12, 16) if b % 2 == 0 else (12, 7, 3, 7)):
            p = st + k * sn
            note = np.sin(2 * np.pi * hz(root + 12 + iv) * t).astype(np.float32) * _env(sn, 7) * 0.12
            out[p:p + sn] += note[: max(0, n - p)]
    return out / (np.max(np.abs(out)) or 1) * 0.8
