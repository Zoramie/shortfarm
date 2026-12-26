"""Musique synthwave et bruitages d'interface générés par le code (aucun droit tiers, pas de risque Content ID).

Recette de l'équipe « art direction » du 15/12 : pads en scie désaccordés avec balayage de filtre, arpège en
doubles croches avec écho, basse filtrée, batterie, « sidechain » sur chaque grosse caisse, saturation douce.
"""
from __future__ import annotations

import numpy as np
from scipy.signal import butter, lfilter, sosfilt

from .tts import SR


def _env(n: int, a: float, r: float) -> np.ndarray:
    t = np.arange(n) / SR
    return np.minimum(t / a, 1) * np.exp(-t / r)


def _saw(f: float, t: np.ndarray, det: float = 0.0) -> np.ndarray:
    return sum(2 * ((t * f * (1 + d)) % 1) - 1 for d in (-det, 0, det)) / 3


def _lp(x: np.ndarray, cut, blk: int = 256) -> np.ndarray:
    """Passe-bas à un pôle, coupure variable par blocs."""
    y = np.empty_like(x)
    s = 0.0
    cuts = np.broadcast_to(cut, x.shape)
    for k in range(0, len(x), blk):
        a = np.exp(-2 * np.pi * float(np.mean(cuts[k:k + blk])) / SR)
        out, _ = lfilter([1 - a], [1, -a], x[k:k + blk], zi=[s * a])
        y[k:k + blk] = out
        s = out[-1]
    return y


def _mtof(m: float) -> float:
    return 440 * 2 ** ((m - 69) / 12)


PROGS = [
    [[57, 60, 64], [53, 57, 60], [48, 52, 55], [55, 59, 62]],  # Am F C G
    [[50, 53, 57], [46, 50, 53], [53, 57, 60], [52, 55, 59]],  # Dm Bb F Em
    [[52, 55, 59], [48, 52, 55], [55, 59, 62], [50, 54, 57]],  # Em C G D
    [[45, 48, 52], [41, 45, 48], [43, 47, 50], [40, 44, 47]],  # Am F G E (tendu)
]


def synthwave(sec: float, seed: int = 0, bpm: float = 100, prog: int = 0, transpose: int = 0) -> np.ndarray:
    """Boucle synthwave mono float32 (-1..1)."""
    rng = np.random.default_rng(seed)
    B = 60 / bpm
    n = int(sec * SR)
    t = np.arange(n) / SR
    chords = [[m + transpose for m in c] for c in PROGS[prog % len(PROGS)]]
    bar = 4 * B
    pad = np.zeros(n)
    for k in range(int(sec / bar) + 1):
        s, e = int(k * bar * SR), min(n, int((k + 1) * bar * SR))
        if s >= n:
            break
        pad[s:e] = sum(_saw(_mtof(m), t[s:e], 0.005) for m in chords[k % 4]) / 3
    pad = _lp(pad, 600 + 500 * np.sin(2 * np.pi * t / (8 * bar)))
    step = B / 4
    arp = np.zeros(n)
    for k in range(int(sec / step)):
        ch = chords[int(k * step / bar) % 4]
        m = ch[[0, 1, 2, 1][k % 4]] + 12 * (1 + (k // 8) % 2)
        s = int(k * step * SR)
        L = min(int(step * SR), n - s)
        tt = np.arange(L) / SR
        arp[s:s + L] += np.sign(np.sin(2 * np.pi * _mtof(m) * tt)) * _env(L, 0.003, 0.08)
    arp = _lp(arp, 2200)
    d = int(3 * step * SR)
    arp[d:] += 0.45 * arp[:-d].copy()
    bass = np.zeros(n)
    for k in range(int(sec / (B / 2))):
        m = chords[int(k * B / 2 / bar) % 4][0] - 24
        s = int(k * B / 2 * SR)
        L = min(int(B / 2 * SR), n - s)
        bass[s:s + L] = _saw(_mtof(m), np.arange(L) / SR, 0.003) * _env(L, 0.005, 0.25)
    bass = _lp(bass, 400)
    kick, sn, hat = np.zeros(n), np.zeros(n), np.zeros(n)
    L = int(0.35 * SR)
    tt = np.arange(L) / SR
    k1 = np.sin(2 * np.pi * (45 * tt + 60 * (1 - np.exp(-tt * 30)) / 30)) * np.exp(-tt * 9)
    nz = rng.standard_normal(int(0.25 * SR))
    s1 = nz * np.exp(-np.arange(len(nz)) / SR * 18)
    h1 = np.diff(rng.standard_normal(int(0.05 * SR) + 1)) * np.exp(-np.arange(int(0.05 * SR)) / SR * 80)

    def add(dst, x, o):
        e = min(n, o + len(x))
        if e > o:
            dst[o:e] += x[:e - o]

    for b in range(int(sec / B)):
        s = int(b * B * SR)
        add(kick, k1, s)
        if b % 2:
            add(sn, s1, s)
        add(hat, h1, s)
        add(hat, h1 * 0.6, int((b + 0.5) * B * SR))
    duck = 1 - 0.6 * np.exp(-((t % B) / B) * 12)
    mix = (0.30 * pad + 0.11 * arp + 0.35 * bass) * duck + 0.5 * kick + 0.15 * sn + 0.03 * hat
    mix = np.tanh(1.2 * mix)
    return (mix / (np.abs(mix).max() or 1) * 0.8).astype(np.float32)


# ---------- bruitages ----------
_rng = np.random.default_rng(7)


def _t(d: float) -> np.ndarray:
    return np.arange(int(d * SR)) / SR


def _bp_sweep(x: np.ndarray, f0: float, f1: float, blk: int = 512) -> np.ndarray:
    y = np.zeros_like(x)
    nb = len(x) // blk + 1
    for i, k in enumerate(range(0, len(x), blk)):
        f = f0 * (f1 / f0) ** (i / nb)
        sos = butter(2, [f * 0.7, min(f * 1.4, SR / 2 - 100)], "band", fs=SR, output="sos")
        y[k:k + blk] = sosfilt(sos, x[k:k + blk])
    return y


def _norm(x: np.ndarray, peak: float) -> np.ndarray:
    return (x / (np.abs(x).max() or 1) * peak).astype(np.float32)


def sfx_whoosh(d: float = 0.55) -> np.ndarray:
    x = _bp_sweep(_rng.standard_normal(int(d * SR)), 300, 5000)
    return _norm(x * np.sin(np.pi * _t(d) / d) ** 2, 0.45)


def sfx_glitch(d: float = 0.3) -> np.ndarray:
    x = np.zeros(int(d * SR))
    for _ in range(9):
        s = _rng.integers(0, len(x) - 2000)
        L = _rng.integers(300, 2000)
        f = _rng.choice([110, 220, 880, 1760, 3520])
        x[s:s + L] += np.sign(np.sin(2 * np.pi * f * np.arange(L) / SR)) * _rng.uniform(.3, 1)
    x = np.round(x * 4) / 4 + 0.2 * _rng.standard_normal(len(x)) * (np.abs(x) > 0)
    return _norm(x, 0.22)


def sfx_ding(d: float = 1.1) -> np.ndarray:
    tt = _t(d)
    e = np.exp(-tt * 4)
    x = sum(a * np.sin(2 * np.pi * f * tt + 2 * e * np.sin(2 * np.pi * f * 1.4 * tt))
            for f, a in ((1318.5, 1), (1975.5, .6))) * e
    return _norm(x, 0.5)


def sfx_tick(strong: bool = False) -> np.ndarray:
    tt = _t(0.05)
    x = (np.sin(2 * np.pi * (2900 if strong else 2400) * tt) + 0.3 * _rng.standard_normal(len(tt))) * np.exp(-tt * 150)
    return _norm(x, 0.42 if strong else 0.28)


def sfx_riser(d: float = 1.2) -> np.ndarray:
    tt = _t(d)
    f = 200 * (8 ** (tt / d))
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * (tt / d) ** 2 + 0.3 * _bp_sweep(_rng.standard_normal(len(tt)), 500, 6000)
    return _norm(x * (tt / d), 0.35)
