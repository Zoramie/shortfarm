"""Faux drapeaux crédibles pour le format « Spot the real flag » (couleurs échangées, teinte décalée, miroir)."""
from __future__ import annotations

from functools import lru_cache

import numpy as np
from PIL import Image

from .config import DATA

MODES_BY_TIER = {
    "easy": ["swap"],
    "medium": ["swap", "far"],
    "hard": ["mirror", "near"],
    "impossible": ["mirror", "near"],
}

# Couleurs « crédibles » de drapeaux : un faux reste dans cette palette (pas de violet fluo).
FLAG_PALETTE = [
    (206, 17, 38), (128, 0, 32), (255, 130, 0), (252, 209, 22), (0, 122, 61), (0, 170, 80),
    (0, 155, 220), (0, 56, 147), (0, 33, 71), (20, 20, 20), (245, 245, 245),
]


def _load(code: str) -> np.ndarray:
    return np.asarray(Image.open(DATA / "flags" / f"{code.lower()}.png").convert("RGBA")).astype(np.int16)


def _dominant(rgb: np.ndarray, k: int = 4) -> list[tuple[int, int, int]]:
    small = Image.fromarray(rgb.astype(np.uint8)).resize((120, 80), Image.NEAREST)
    q = small.quantize(colors=6, method=Image.MEDIANCUT)
    pal = q.getpalette()[: 6 * 3]
    counts = sorted(q.getcolors(), reverse=True)
    out = []
    for _, idx in counts:
        c = tuple(pal[idx * 3: idx * 3 + 3])
        if all(sum(abs(c[i] - o[i]) for i in range(3)) > 90 for o in out):
            out.append(c)
    return out[:k]


def _near(rgb: np.ndarray, c, tol: int = 70) -> np.ndarray:
    return np.abs(rgb - np.array(c, dtype=np.int16)).sum(axis=2) < tol


def _apply(code: str, mode: str, seed: float) -> np.ndarray | None:
    im = _load(code)
    rgb, a = im[..., :3], im[..., 3:]
    if mode == "mirror":
        out = rgb[:, ::-1]
    else:
        cols = _dominant(rgb)
        if mode == "swap":
            if len(cols) < 2:
                return None
            i = int(seed * 97) % (len(cols) - 1)
            c1, c2 = cols[i], cols[i + 1]
            m1, m2 = _near(rgb, c1), _near(rgb, c2)
            out = rgb.copy()
            out[m1] = rgb[m1] - np.array(c1) + np.array(c2)
            out[m2] = rgb[m2] - np.array(c2) + np.array(c1)
        else:  # far / near : remplace une couleur par une autre couleur de drapeau
            vivid = [c for c in cols if max(c) - min(c) > 60] or cols
            c = vivid[int(seed * 89) % len(vivid)]
            dist = lambda p: sum(abs(p[k] - c[k]) for k in range(3))  # noqa: E731
            lo = 50 if mode == "near" else 90
            cands = sorted((p for p in FLAG_PALETTE if dist(p) > lo and p not in cols
                            and all(sum(abs(p[k] - o[k]) for k in range(3)) > lo for o in cols)), key=dist)
            if not cands:
                return None
            nc = cands[0] if mode == "near" else cands[min(len(cands) - 1, 2 + int(seed * 3))]
            m = _near(rgb, c)
            out = rgb.copy()
            out[m] = rgb[m] - np.array(c) + np.array(nc)
    out = np.clip(out, 0, 255)
    diff = np.abs(out - rgb).sum(axis=2)
    if (diff > 60).mean() < 0.04:  # trop proche de l'original : pas un vrai faux
        return None
    return np.concatenate([out, a], axis=2).astype(np.uint8)


def pick_mode(code: str, tier: str, seed: float) -> str | None:
    modes = MODES_BY_TIER.get(tier, ["swap"])
    order = modes[int(seed * 10) % len(modes):] + modes[: int(seed * 10) % len(modes)]
    for m in order + ["swap", "far"]:
        if _apply(code, m, seed) is not None:
            return m
    return None


@lru_cache(maxsize=32)
def fake_image(code: str, mode: str, seed: float) -> Image.Image:
    arr = _apply(code, mode, seed)
    if arr is None:
        raise ValueError(f"pas de faux possible pour {code}/{mode}")
    return Image.fromarray(arr, "RGBA")
