"""Longue « The Ultimate CYBERPUNK Quiz » (16:9, anglais) : 40 questions, 4 manches de 10, Easy → Impossible.

Version 2 (15/12, demande de Nils : « que des quiz de qualité pro, pas d'emojis »). Format décidé par l'équipe de
recherche (Recherches.md du coffre) : 4 manches nommées, 7 types de questions (QCM, vrai/faux, intrus, qui est sorti
en premier, citation à compléter, nombre, chronologie), fait « INTEL » à chaque révélation, rang final à commenter.
Questions vérifiées une par une (data/cyberquiz_questions.json, une source par question).

Habillage 100 % généré par le code : ville néon en parallaxe, sol en grille qui défile, HUD à coins coupés, effets de
glitch et de décodage du texte, minuteur circulaire. Polices OFL (Orbitron, Rajdhani, Share Tech Mono, assets/fonts).
Musique synthwave et bruitages générés (shortfarm/synth.py) : aucun extrait de jeu, de film ni de musique protégée.

Usage : python -m shortfarm.cyberquiz [--out DIR] [--intro clip.mp4] [--outro clip.mp4] [--preview]
Intro/outro de Maya (ElevenLabs) : project-files shortfarm/longues/cyberpunk/maya/ (trop lourds pour le dépôt).
"""
from __future__ import annotations

import argparse
import json
import math
import random
import subprocess
import wave
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import synth
from .config import OUT
from .tts import SR

ROOT = Path(__file__).resolve().parent.parent
FONTS = ROOT / "assets" / "fonts"
LW, LH, FPS = 1920, 1080, 30
HOR = 700  # ligne d'horizon

WHITE, INK = (255, 255, 255), (6, 3, 16)
CYAN, YELLOW, MAGENTA, RED, GREEN = (0, 240, 255), (252, 238, 10), (255, 42, 160), (255, 60, 80), (40, 255, 160)
DIM = (70, 60, 100)

QS: list[dict] = json.loads((ROOT / "data" / "cyberquiz_questions.json").read_text(encoding="utf-8"))
ROUNDS = [
    {"name": "WAKE UP, SAMURAI", "level": "EASY", "color": CYAN},
    {"name": "NEON CLASSICS", "level": "MEDIUM", "color": YELLOW},
    {"name": "DEEP CUTS", "level": "HARD", "color": MAGENTA},
    {"name": "LORE MASTERS", "level": "IMPOSSIBLE", "color": RED},
]
RANKS = [("0-10", "GONK", (150, 150, 170)), ("11-20", "CHOOM", CYAN), ("21-30", "EDGERUNNER", YELLOW),
         ("31-37", "NETRUNNER", MAGENTA), ("38-40", "LEGEND", RED)]
TYPE_LABEL = {"multiple_choice": "MULTIPLE CHOICE", "true_false": "TRUE OR FALSE", "odd_one_out": "ODD ONE OUT",
              "which_came_first": "WHICH CAME FIRST?", "complete_the_quote": "COMPLETE THE QUOTE",
              "closest_number": "NAME THE NUMBER", "timeline_order": "TIMELINE"}
# (réflexion, révélation) en secondes
TIMING = {"multiple_choice": (8, 4.5), "odd_one_out": (8, 4.5), "true_false": (6, 4.5), "which_came_first": (6, 4.5),
          "complete_the_quote": (7, 4.5), "closest_number": (7, 4.5), "timeline_order": (10, 5.5)}
TITLE = "The Ultimate CYBERPUNK Quiz | 40 Questions from Easy to Impossible"
CARD_TITLE, CARD_ROUND, CARD_FINAL = 5.0, 4.0, 8.0


# ---------- polices et texte ----------
@lru_cache(maxsize=None)
def F(kind: str, size: int) -> ImageFont.FreeTypeFont:
    name = {"title": "Orbitron-Black.ttf", "body": "Rajdhani-Bold.ttf", "semi": "Rajdhani-SemiBold.ttf",
            "mono": "ShareTechMono-Regular.ttf"}[kind]
    return ImageFont.truetype(str(FONTS / name), size)


def fit(kind: str, text: str, max_w: int, size: int, min_size: int = 26) -> ImageFont.FreeTypeFont:
    while size > min_size and F(kind, size).getlength(text) > max_w:
        size -= 2
    return F(kind, size)


def wrap(kind: str, text: str, max_w: int, size: int, max_lines: int = 2, min_size: int = 30):
    """Coupe en lignes, réduit la taille jusqu'à ce que tout rentre. Renvoie (police, lignes)."""
    while True:
        f = F(kind, size)
        lines, cur = [], ""
        for w in text.split():
            trial = (cur + " " + w).strip()
            if f.getlength(trial) <= max_w or not cur:
                cur = trial
            else:
                lines.append(cur)
                cur = w
        lines.append(cur)
        if (len(lines) <= max_lines and all(f.getlength(x) <= max_w for x in lines)) or size <= min_size:
            return f, lines
        size -= 2


def _blur_q(mask: Image.Image, r: float) -> Image.Image:
    """Flou large calculé au quart de la taille (rapide)."""
    w, h = mask.size
    s = mask.resize((max(1, w // 4), max(1, h // 4)), Image.BILINEAR).filter(ImageFilter.GaussianBlur(max(1, r / 4)))
    return s.resize((w, h), Image.BILINEAR)


def glow_text(text: str, f: ImageFont.FreeTypeFont, color: tuple, glow: int = 12, core=None) -> Image.Image:
    """Texte néon : halo coloré + cœur clair."""
    pad = glow * 2 + 8
    l, t, r, b = f.getbbox(text)
    w, h = r - l + 2 * pad, b - t + 2 * pad
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).text((pad - l, pad - t), text, font=f, fill=255)
    halo = _blur_q(m, glow).point(lambda v: min(255, int(v * 2.2)))
    out = Image.new("RGBA", (w, h), (*color, 0))
    out.putalpha(halo)
    core = core or tuple(int(c + (255 - c) * 0.55) for c in color)
    c = Image.new("RGBA", (w, h), (*core, 0))
    c.putalpha(m)
    out.alpha_composite(c)
    return out


def plain_text(text: str, f: ImageFont.FreeTypeFont, color: tuple, stroke: int = 0) -> Image.Image:
    l, t, r, b = f.getbbox(text, stroke_width=stroke)
    im = Image.new("RGBA", (r - l + 4, b - t + 4), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((2 - l, 2 - t), text, font=f, fill=color, stroke_width=stroke, stroke_fill=INK)
    return im


def put(canvas: Image.Image, layer: Image.Image, cx: float, cy: float, alpha: float = 1.0, scale: float = 1.0):
    """Colle un calque RGBA centré en (cx, cy)."""
    if alpha <= 0.01 or scale <= 0.01:
        return
    if abs(scale - 1) > 1e-3:
        layer = layer.resize((max(1, int(layer.width * scale)), max(1, int(layer.height * scale))), Image.BILINEAR)
    if alpha < 0.999:
        layer = layer.copy()
        layer.putalpha(layer.getchannel("A").point(lambda v: int(v * alpha)))
    canvas.alpha_composite(layer, (int(cx - layer.width / 2), int(cy - layer.height / 2)))


GLYPHS = "#$%&*<>/\\|01XZ"


def decoded(s: str, k: int, n: int = 15) -> str:
    """Effet « décodage » : les lettres se figent de gauche à droite sur n images."""
    if k >= n:
        return s
    rng = random.Random(k * 7919 + len(s))
    cut = int(len(s) * k / n)
    return s[:cut] + "".join(c if c == " " else rng.choice(GLYPHS) for c in s[cut:])


def ease(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return 1 - (1 - x) ** 3


# ---------- éléments d'interface ----------
P = 22  # marge autour des panneaux (halo)


def hud_panel(w: int, h: int, color: tuple, fill=(8, 5, 24, 215), cut: int = 26, width: int = 3,
              glow: bool = True) -> Image.Image:
    """Panneau HUD à coins coupés (haut-gauche, bas-droite), liseré néon et petites équerres."""
    W, H = w + 2 * P, h + 2 * P
    pts = [(P + cut, P), (P + w, P), (P + w, P + h - cut), (P + w - cut, P + h), (P, P + h), (P, P + cut)]
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if glow:
        m = Image.new("L", (W, H), 0)
        ImageDraw.Draw(m).line(pts + [pts[0]], fill=255, width=width + 4)
        g = Image.new("RGBA", (W, H), (*color, 0))
        g.putalpha(m.filter(ImageFilter.GaussianBlur(9)).point(lambda v: int(v * 0.9)))
        im.alpha_composite(g)
    d = ImageDraw.Draw(im)
    d.polygon(pts, fill=fill)
    d.line(pts + [pts[0]], fill=(*color, 255), width=width)
    s = 18  # équerres décoratives (haut-droite, bas-gauche)
    d.line([(P + w - s, P - 7), (P + w + 7, P - 7), (P + w + 7, P + s)], fill=(*color, 200), width=2)
    d.line([(P - 7, P + h - s), (P - 7, P + h + 7), (P + s, P + h + 7)], fill=(*color, 200), width=2)
    return im


def badge(text: str, color: tuple, size: int = 96, fsize: int = 60, fg=INK) -> Image.Image:
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = size // 5
    d.polygon([(c, 0), (size, 0), (size, size - c), (size - c, size), (0, size), (0, c)], fill=(*color, 255))
    d.text((size / 2, size / 2 + 2), text, font=F("title", fsize), fill=fg, anchor="mm")
    return im


def tag(text: str, color: tuple, fsize: int = 30, fg=INK) -> Image.Image:
    f = F("title", fsize)
    w, h = int(f.getlength(text)) + 40, fsize + 22
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.polygon([(12, 0), (w, 0), (w - 12, h), (0, h)], fill=(*color, 255))
    d.text((w / 2, h / 2 + 1), text, font=f, fill=fg, anchor="mm")
    return im


def fade(layer: Image.Image, a: float) -> Image.Image:
    out = layer.copy()
    out.putalpha(layer.getchannel("A").point(lambda v: int(v * a)))
    return out


def timer_ring(frac: float, secs: int, color: tuple, size: int = 150) -> Image.Image:
    """Minuteur circulaire anti-crénelé (dessiné x4 puis réduit)."""
    S = 4
    big = Image.new("RGBA", (size * S, size * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    m = 10 * S
    box = (m, m, size * S - m, size * S - m)
    d.ellipse(box, fill=(8, 5, 24, 210))
    d.arc(box, 0, 360, fill=(255, 255, 255, 45), width=9 * S)
    if frac > 0.002:
        d.arc(box, -90, -90 + 360 * frac, fill=(*color, 255), width=9 * S)
    im = big.resize((size, size), Image.LANCZOS)
    ImageDraw.Draw(im).text((size / 2, size / 2 + 2), str(secs), font=F("title", 56), fill=WHITE, anchor="mm")
    return im


def chevron(color: tuple, w: int = 46, h: int = 70) -> Image.Image:
    im = Image.new("RGBA", (w + 20, h + 20), (0, 0, 0, 0))
    ImageDraw.Draw(im).line([(10, 10), (w + 6, h / 2 + 10), (10, h + 10)], fill=(*color, 255), width=9, joint="curve")
    return im


# ---------- décor animé ----------
class Backdrop:
    """Ville néon en 3 plans de parallaxe + sol en grille qui défile + poussière de données."""

    def __init__(self, accent: tuple, seed: int = 7):
        rng = np.random.default_rng(seed)
        self.accent = accent
        acc = np.array(accent, np.float32)
        y = np.linspace(0, 1, HOR, dtype=np.float32)[:, None]
        top, mid = np.array([3, 2, 12], np.float32), np.array([30, 8, 52], np.float32)
        sky = top + (mid - top) * y ** 1.5
        glowband = np.exp(-(1 - y) * HOR / 110)[..., None] * 0.55
        sky = sky[:, None, :] + glowband * (0.6 * acc + 0.4 * np.array(MAGENTA, np.float32))
        sky = np.broadcast_to(sky, (HOR, LW, 3)).copy()
        for _ in range(140):  # étoiles discrètes
            sy, sx = rng.integers(0, 380), rng.integers(0, LW)
            sky[sy, sx] = np.minimum(255, sky[sy, sx] + rng.integers(60, 160))
        full = np.zeros((LH, LW, 3), np.float32)
        full[:HOR] = sky
        self.sky = Image.fromarray(np.clip(full, 0, 255).astype(np.uint8))
        self.layers = [self._city(rng, 150, 360, (32, 14, 64), 70, 4, 6),
                       self._city(rng, 90, 280, (18, 8, 40), 140, 7, 14),
                       self._city(rng, 50, 200, (8, 4, 20), 210, 10, 30)]
        self.floor = [self._floor(p / 30) for p in range(30)]
        # vignette + lignes de balayage, en un seul masque
        yy, xx = np.mgrid[0:LH, 0:LW].astype(np.float32)
        r = np.sqrt(((xx - LW / 2) / (LW / 2)) ** 2 + ((yy - LH / 2) / (LH / 2)) ** 2)
        vig = np.clip((r - 0.55) / 0.9, 0, 1) ** 1.6 * 190
        vig[::3] += 16
        self.vmask = Image.fromarray(np.clip(vig, 0, 255).astype(np.uint8), "L")
        self.black = Image.new("RGB", (LW, LH), (0, 0, 0))
        self.dust = [(rng.uniform(0, LW), rng.uniform(0, LH), rng.uniform(8, 30), rng.integers(1, 3),
                      rng.uniform(0.25, 0.9)) for _ in range(46)]

    def _city(self, rng, hmin, hmax, col, win_a, n_neon, speed):
        h = hmax + 60
        im = Image.new("RGBA", (2 * LW, h), (0, 0, 0, 0))
        glow = Image.new("RGBA", (2 * LW, h), (0, 0, 0, 0))
        d, gd = ImageDraw.Draw(im), ImageDraw.Draw(glow)
        palette = [(255, 196, 120), CYAN, MAGENTA, (255, 230, 170)]
        x = 0
        while x < LW:
            w = int(rng.integers(50, 210))
            bh = int(rng.integers(hmin, hmax))
            top = h - bh
            for o in (0, LW, -LW):
                d.rectangle((x + o, top, x + o + w, h), fill=(*col, 255))
                if rng.random() < 0.25:  # antenne
                    ax = x + o + w // 2
                    d.rectangle((ax - 2, top - 40, ax + 2, top), fill=(*col, 255))
            for wy in range(top + 14, h - 10, 18):
                for wx in range(x + 8, x + w - 10, 14):
                    if rng.random() < 0.22:
                        c = palette[int(rng.integers(0, len(palette)))]
                        a = int(win_a * rng.uniform(0.5, 1))
                        for o in (0, LW, -LW):
                            d.rectangle((wx + o, wy, wx + o + 5, wy + 8), fill=(*c, a))
            x += w + int(rng.integers(0, 14))
        for _ in range(n_neon):  # enseignes verticales
            nx = int(rng.integers(0, LW))
            ny = int(rng.integers(h - hmax + 20, h - 60))
            c = [self.accent, MAGENTA, CYAN][int(rng.integers(0, 3))]
            nh = int(rng.integers(50, 130))
            for o in (0, LW, -LW):
                gd.rectangle((nx + o - 6, ny - 6, nx + o + 18, ny + nh + 6), fill=(*c, 160))
                d.rectangle((nx + o, ny, nx + o + 12, ny + nh), fill=(*[min(255, v + 90) for v in c], 255))
        out = Image.new("RGBA", im.size, (0, 0, 0, 0))
        g = _blur_q(glow.getchannel("A"), 26)
        gl = Image.new("RGBA", im.size, (*self.accent, 0))
        gl.putalpha(g)
        out.alpha_composite(gl)
        out.alpha_composite(im)
        return out, HOR - h, speed

    def _floor(self, ph: float) -> Image.Image:
        H = LH - HOR
        m = Image.new("L", (LW, H), 0)
        d = ImageDraw.Draw(m)
        for i in range(0, 26):
            s = i - ph
            yy = H * 3 / (s + 3) - 1 if s > -2.9 else H * 3
            if 0 <= yy < H:
                d.line([(0, yy), (LW, yy)], fill=int(90 + 165 * yy / H), width=2 if yy > 60 else 1)
        for k in range(-16, 17):
            d.line([(LW / 2 + k * 30, 0), (LW / 2 + k * 260, H)], fill=200, width=2)
        a = np.asarray(m, np.float32) / 255
        g = np.asarray(_blur_q(m, 14), np.float32) / 255
        fadev = np.linspace(0.35, 1, H, dtype=np.float32)[:, None]
        base = np.array([6, 2, 16], np.float32)
        acc = np.array(self.accent, np.float32)
        out = base + ((a * 0.75 + g * 0.9) * fadev)[..., None] * acc
        hz = np.exp(-np.arange(H, dtype=np.float32) / 30)[:, None, None] * acc * 0.45  # lueur d'horizon
        return Image.fromarray(np.clip(out + hz, 0, 255).astype(np.uint8))

    def frame(self, t: float) -> Image.Image:
        im = self.sky.copy()
        for lay, y, sp in self.layers:
            off = int(t * sp) % LW
            crop = lay.crop((off, 0, off + LW, lay.height))
            im.paste(crop, (0, y), crop)
        im.paste(self.floor[int(t * FPS) % 30], (0, HOR))
        d = ImageDraw.Draw(im)
        for x0, y0, sp, r, a in self.dust:
            yy = (y0 - t * sp) % LH
            xx = (x0 + 12 * math.sin(t * 0.7 + y0)) % LW
            c = tuple(int(v * a) for v in self.accent)
            d.ellipse((xx - r, yy - r, xx + r, yy + r), fill=c)
        im.paste(self.black, (0, 0), self.vmask)
        return im


@lru_cache(maxsize=4)
def backdrop(ri: int) -> Backdrop:
    return Backdrop(ROUNDS[ri]["color"], seed=11 + ri)


def glitch(im: Image.Image, k: int, seed: int) -> Image.Image:
    """Aberration chromatique + bandes décalées, qui s'éteint en quelques images."""
    a = np.asarray(im).copy()
    rng = np.random.default_rng(seed * 31 + k)
    amp = 1 - k / 6
    dx = int(14 * amp) + 2
    a[:, :, 0] = np.roll(a[:, :, 0], dx, axis=1)
    a[:, :, 2] = np.roll(a[:, :, 2], -dx, axis=1)
    for _ in range(int(5 * amp) + 1):
        y0 = int(rng.integers(0, LH - 60))
        hh = int(rng.integers(6, 50))
        a[y0:y0 + hh] = np.roll(a[y0:y0 + hh], int(rng.integers(-70, 70) * amp), axis=1)
    return Image.fromarray(a)


# ---------- écrans de question ----------
def header_layer(g: int) -> Image.Image:
    q = QS[g]
    ri = q["round"] - 1
    acc = ROUNDS[ri]["color"]
    im = Image.new("RGBA", (LW, LH), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, LW, 92), fill=(4, 2, 14, 190))
    d.line([(0, 92), (LW, 92)], fill=(*acc, 255), width=2)
    d.text((60, 47), f"ROUND {ri + 1} // {ROUNDS[ri]['name']}", font=F("mono", 34), fill=(*acc, 255), anchor="lm")
    d.text((LW / 2, 47), TYPE_LABEL[q["type"]], font=F("title", 28), fill=WHITE, anchor="mm")
    d.text((LW - 60, 47), f"Q {g + 1:02d}/{len(QS)}", font=F("title", 34), fill=WHITE, anchor="rm")
    x0, x1, gap = 60, LW - 60, 6
    sw = (x1 - x0 - gap * (len(QS) - 1)) / len(QS)
    for k in range(len(QS)):
        x = x0 + k * (sw + gap)
        if k < g:
            c = (*ROUNDS[QS[k]["round"] - 1]["color"], 230)
        elif k == g:
            c = (255, 255, 255, 255)
        else:
            c = (*DIM, 150)
        d.rectangle((x, 106, x + sw, 114), fill=c)
    return im


def _options(g: int) -> list[str]:
    q = QS[g]
    opts = list(q["options"])
    if q["type"] in ("multiple_choice", "odd_one_out"):
        random.Random(f"cq-{g}").shuffle(opts)
    return opts


def option_box(letter: str, text: str, acc: tuple, w: int = 790, h: int = 136, state: str = "") -> Image.Image:
    col = GREEN if state == "ok" else acc
    fill = (8, 50, 36, 230) if state == "ok" else (8, 5, 24, 215)
    im = hud_panel(w, h, col, fill=fill, glow=state != "off")
    put(im, badge(letter, col, 100, 58), P + 14 + 50, P + h / 2)
    f, lines = wrap("body", text, w - 170, 58, 2, 36)
    lh = f.size * 0.98
    y0 = P + h / 2 - lh * (len(lines) - 1) / 2
    d = ImageDraw.Draw(im)
    for i, ln in enumerate(lines):
        d.text((P + 140, y0 + i * lh), ln, font=f, fill=WHITE, anchor="lm")
    return fade(im, 0.32) if state == "off" else im


def question_panel(text: str, acc: tuple, size: int = 70, w: int = 1600) -> tuple[Image.Image, ImageFont.FreeTypeFont, list]:
    f, lines = wrap("body", text, w - 120, size, 2, 44)
    h = int(70 + len(lines) * f.size * 1.02)
    return hud_panel(w, h, acc, fill=(6, 4, 20, 225)), f, lines


def text_block(lines: list[str], f, color=WHITE) -> Image.Image:
    lh = int(f.size * 1.02)
    w = int(max(f.getlength(x) for x in lines)) + 8
    im = Image.new("RGBA", (w, lh * len(lines) + 10), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for i, ln in enumerate(lines):
        d.text((w / 2, lh * i + lh / 2 + 4), ln, font=f, fill=color, anchor="mm")
    return im


def intel_panel(fact: str, acc: tuple) -> Image.Image:
    w, h = 1600, 150
    im = hud_panel(w, h, acc, fill=(6, 4, 20, 232))
    d = ImageDraw.Draw(im)
    d.text((P + 40, P + 34), "INTEL //", font=F("mono", 32), fill=(*acc, 255), anchor="lm")
    f, lines = wrap("semi", fact, w - 100, 46, 2, 32)
    lh = f.size * 1.0
    y0 = P + 95 - lh * (len(lines) - 1) / 2
    for i, ln in enumerate(lines):
        d.text((P + w / 2, y0 + i * lh), ln, font=f, fill=WHITE, anchor="mm")
    return im


def _quote_parts(q: dict) -> tuple[str, str, str]:
    """« Complete X's line: "debut ___ fin" » -> (étiquette, avant, après)."""
    label, quote = q["question"].split(":", 1)
    quote = quote.strip()
    if "___" in quote:
        a, b = quote.split("___", 1)
    else:  # se termine par ...", le trou est à la fin
        a, b = quote.rstrip('"').rstrip(".").rstrip(), '"'
        a += " "
    return label.strip(), a, b


def quote_layer(q: dict, acc: tuple, reveal: bool) -> Image.Image:
    _, a, b = _quote_parts(q)
    words: list[tuple[str, tuple]] = [(w, WHITE) for w in a.split()]
    blank = q["answer"] if reveal else "______"
    tail = b.split()
    glue = ""
    if tail and not b[0].isspace():  # ponctuation collée au trou (« burn" ») : même ligne que le mot
        glue = tail.pop(0)
    words.append((blank, GREEN if reveal else acc))
    if glue:
        words.append(("\0" + glue, WHITE))
    words += [(w, WHITE) for w in tail]
    f = F("body", 80)
    maxw = 1440
    lines, cur, curw = [], [], 0.0
    sp = f.getlength(" ")
    for w, c in words:
        if w.startswith("\0"):  # collé au mot précédent
            w = w[1:]
            pw, pc, pww, _ = cur[-1]
            cur[-1] = (pw, pc, pww, w)
            curw += f.getlength(w)
            continue
        ww = f.getlength(w)
        if cur and curw + sp + ww > maxw:
            lines.append(cur)
            cur, curw = [], 0.0
        cur.append((w, c, ww, ""))
        curw += (sp if len(cur) > 1 else 0) + ww
    lines.append(cur)
    lh = 100
    im = Image.new("RGBA", (maxw + 40, lh * len(lines) + 20), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for i, ln in enumerate(lines):
        tw = sum(x[2] + f.getlength(x[3]) for x in ln) + sp * (len(ln) - 1)
        x = (im.width - tw) / 2
        for w, c, ww, gl_ in ln:
            if c == GREEN:
                gl = glow_text(w, f, GREEN, 10)
                im.alpha_composite(gl, (int(x - (gl.width - ww) / 2), int(lh * i + 10 + lh / 2 - gl.height / 2)))
            d.text((x, lh * i + 10 + lh / 2), w, font=f, fill=c, anchor="lm")
            if gl_:
                d.text((x + ww, lh * i + 10 + lh / 2), gl_, font=f, fill=WHITE, anchor="lm")
                ww += f.getlength(gl_)
            x += ww + sp
    return im


def _timeline(q: dict) -> list[tuple[str, str]]:
    """Ordre correct : [(intitulé affiché, année)], intitulés pris dans les options."""
    entries = []
    for part in q["answer"].split("→"):
        part = part.strip()
        name, year = part.rsplit("(", 1)
        entries.append((name.strip(), year.rstrip(")").strip()))
    opts = list(q["options"])
    shown: list[str | None] = [None] * len(entries)
    for i, (n, _) in enumerate(entries):
        if n in opts:
            shown[i] = n
            opts.remove(n)
    for i in range(len(entries)):
        if shown[i] is None:
            shown[i] = opts.pop(0)
    return [(shown[i], entries[i][1]) for i in range(len(entries))]


class QScreen:
    """Calques d'une question : éléments de l'énoncé (apparition décalée) et de la révélation."""

    def __init__(self, g: int):
        q = self.q = QS[g]
        self.g = g
        self.ri = q["round"] - 1
        acc = self.acc = ROUNDS[self.ri]["color"]
        self.header = header_layer(g)
        typ = q["type"]
        self.qy = 270
        qtext = q["question"]
        if typ == "complete_the_quote":
            qtext = _quote_parts(q)[0]
        if typ == "true_false":
            qtext = qtext.split(":", 1)[1].strip() if qtext.lower().startswith("true or false") else qtext
        self.qpanel, self.qf, self.qlines = question_panel(qtext, acc, 74 if typ != "complete_the_quote" else 60)
        if typ == "true_false":
            self.qy = 330
        think, reveal = [], []
        if typ in ("multiple_choice", "odd_one_out"):
            opts = _options(g)
            pos = [(545, 520), (1375, 520), (545, 690), (1375, 690)]
            for i, o in enumerate(opts):
                think.append((option_box("ABCD"[i], o, acc), *pos[i]))
                ok = o == q["answer"]
                reveal.append((option_box("ABCD"[i], o, acc, state="ok" if ok else "off"), *pos[i]))
                if ok:
                    t = tag("CORRECT", GREEN, 24)
                    reveal.append((t, pos[i][0] + 290, pos[i][1] - 78))
        elif typ == "true_false":
            for i, o in enumerate(["TRUE", "FALSE"]):
                x = 640 + 640 * i
                for st, lst in (("", think), ("ok" if o == q["answer"] else "off", reveal)):
                    col = GREEN if st == "ok" else acc
                    box = hud_panel(560, 190, col, fill=(8, 50, 36, 230) if st == "ok" else (8, 5, 24, 215),
                                    glow=st != "off")
                    put(box, glow_text(o, F("title", 96), col, 10), box.width / 2, box.height / 2)
                    lst.append((fade(box, 0.32) if st == "off" else box, x, 640))
        elif typ == "which_came_first":
            opts = q["options"]
            years = q.get("years") or {}
            vs = glow_text("VS", F("title", 84), MAGENTA, 12)
            for i, o in enumerate(opts):
                x = 560 + 800 * i
                ok = o == q["answer"]
                for st, lst in (("", think), ("ok" if ok else "off", reveal)):
                    col = GREEN if st == "ok" else acc
                    box = hud_panel(620, 250, col, fill=(8, 50, 36, 230) if st == "ok" else (8, 5, 24, 215),
                                    glow=st != "off")
                    f, lines = wrap("body", o, 560, 72, 2, 44)
                    tb = text_block(lines, f)
                    if st:
                        put(box, tb, box.width / 2, box.height / 2 - 34)
                        put(box, plain_text(str(years.get(o, "")), F("mono", 64), col), box.width / 2,
                            box.height / 2 + 62)
                    else:
                        put(box, tb, box.width / 2, box.height / 2)
                    lst.append((fade(box, 0.4) if st == "off" else box, x, 610))
                if ok:
                    reveal.append((tag("FIRST", GREEN, 28), x + 220, 470))
            think.append((vs, LW / 2, 610))
            reveal.append((vs, LW / 2, 610))
        elif typ == "complete_the_quote":
            box = hud_panel(1600, 300, acc, fill=(6, 4, 20, 225))
            mark = glow_text("“", F("title", 160), acc, 10)
            think.append((box, LW / 2, 590))
            think.append((mark, 200, 470))
            think.append((quote_layer(q, acc, False), LW / 2, 590))
            reveal.append((box, LW / 2, 590))
            reveal.append((mark, 200, 470))
            reveal.append((quote_layer(q, acc, True), LW / 2, 590))
        elif typ == "closest_number":
            for st, lst in (("", think), ("ok", reveal)):
                col = GREEN if st else acc
                ring = Image.new("RGBA", (420, 420), (0, 0, 0, 0))
                m = Image.new("L", ring.size, 0)
                ImageDraw.Draw(m).ellipse((40, 40, 380, 380), outline=255, width=10)
                gl = Image.new("RGBA", ring.size, (*col, 0))
                gl.putalpha(m.filter(ImageFilter.GaussianBlur(14)))
                ring.alpha_composite(gl)
                dd = ImageDraw.Draw(ring)
                dd.ellipse((40, 40, 380, 380), fill=(6, 4, 20, 220), outline=(*col, 255), width=6)
                dd.arc((14, 14, 406, 406), 200, 340, fill=(*col, 160), width=4)
                dd.arc((14, 14, 406, 406), 20, 160, fill=(*col, 160), width=4)
                txt = q["answer"] if st else "?"
                put(ring, glow_text(txt, F("title", 200), col, 14), 210, 214)
                lst.append((ring, LW / 2, 630))
            reveal.append((tag("ANSWER", GREEN, 26), LW / 2, 400))
        elif typ == "timeline_order":
            xs = [400, 960, 1520]
            for i, o in enumerate(q["options"]):
                box = hud_panel(500, 230, acc)
                put(box, badge("ABC"[i], acc, 70, 40), P + 50, P + 50)
                f, lines = wrap("body", o, 440, 60, 2, 40)
                put(box, text_block(lines, f), box.width / 2, box.height / 2 + 18)
                think.append((box, xs[i], 600))
            for i, (name, year) in enumerate(_timeline(q)):
                box = hud_panel(500, 230, GREEN, fill=(8, 40, 30, 230))
                put(box, badge(str(i + 1), GREEN, 70, 40), P + 50, P + 50)
                f, lines = wrap("body", name, 440, 56, 2, 38)
                put(box, text_block(lines, f), box.width / 2, box.height / 2 - 4)
                put(box, plain_text(year, F("mono", 50), GREEN), box.width / 2, box.height - P - 38)
                reveal.append((box, xs[i], 600))
            for x in (680, 1240):
                reveal.append((chevron(GREEN), x, 600))
            think.append((plain_text("OLDEST  >>>  NEWEST", F("mono", 34), acc), LW / 2, 760))
        self.think, self.reveal = think, reveal
        self.intel = intel_panel(q["fact"], acc)
        self._static_q = None
        self._static_r = None

    def qtext(self, k: int) -> Image.Image:
        return text_block([decoded(x, k) for x in self.qlines], self.qf)

    def think_ui(self, k: int) -> Image.Image:
        """Calque d'interface de l'image k de la phase de réflexion."""
        N = 26
        if k >= N and self._static_q is not None:
            return self._static_q
        im = self.header.copy()
        a = ease(k / 6)
        put(im, self.qpanel, LW / 2, self.qy, alpha=a)
        put(im, self.qtext(k), LW / 2, self.qy, alpha=a)
        for i, (lay, x, y) in enumerate(self.think):
            e = ease((k - 5 - 3 * i) / 7)
            if e > 0:
                put(im, lay, x, y + 40 * (1 - e), alpha=e)
        if k >= N:
            self._static_q = im
        return im

    def reveal_ui(self, j: int) -> Image.Image:
        N = 14
        if j >= N and self._static_r is not None:
            return self._static_r
        im = self.header.copy()
        put(im, self.qpanel, LW / 2, self.qy)
        put(im, self.qtext(99), LW / 2, self.qy)
        for lay, x, y in self.reveal:
            put(im, lay, x, y, scale=1 + 0.06 * max(0, 1 - j / 6) if lay.width > 300 else 1)
        e = ease(j / 10)
        put(im, self.intel, LW / 2, 905 + 60 * (1 - e), alpha=e)
        if j >= N:
            self._static_r = im
        return im


def _encode(frames, n: int, out: Path):
    p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{LW}x{LH}",
                          "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
                          "-pix_fmt", "yuv420p", str(out)], stdin=subprocess.PIPE)
    for k in range(n):
        p.stdin.write(frames(k))
    p.stdin.close()
    p.wait()


def _compose(bg: Image.Image, ui: Image.Image) -> Image.Image:
    bb = ui.getbbox()
    if bb:
        crop = ui.crop(bb)
        bg.paste(crop, bb[:2], crop)
    return bg


def question_frame(s: QScreen, k: int, t0: float) -> Image.Image:
    think, _ = TIMING[s.q["type"]]
    nt = int(think * FPS)
    bd = backdrop(s.ri)
    im = bd.frame(t0 + k / FPS)
    if k < nt:
        _compose(im, s.think_ui(k))
        left = think - k / FPS
        ring = timer_ring(left / think, math.ceil(left - 1e-6), RED if left <= 3 else s.acc)
        im.paste(ring, (LW // 2 - ring.width // 2, 905 - ring.height // 2), ring)
        if k < 6:
            im = glitch(im, k, s.g)
    else:
        j = k - nt
        _compose(im, s.reveal_ui(j))
        if j < 3:
            im = Image.blend(im, Image.new("RGB", im.size, GREEN), 0.18 * (1 - j / 3))
        if j < 5:
            im = glitch(im, j + 1, s.g + 100)
    return im


def render_question(job) -> str:
    g, t0, out = job
    s = QScreen(g)
    think, reveal = TIMING[s.q["type"]]
    n = int(think * FPS) + int(reveal * FPS)
    _encode(lambda k: question_frame(s, k, t0).tobytes(), n, Path(out))
    return out


# ---------- cartons (titre, manches, score final) ----------
def card_ui(kind: str, ri: int, k: int) -> Image.Image:
    im = Image.new("RGBA", (LW, LH), (0, 0, 0, 0))
    acc = ROUNDS[ri]["color"]

    def line(txt, lay_fn, y, delay):
        e = ease((k - delay) / 8)
        if e > 0:
            put(im, lay_fn(decoded(txt, max(0, k - delay), 14)), LW / 2, y + 30 * (1 - e), alpha=e)

    if kind == "title":
        line("THE ULTIMATE", lambda s: plain_text(s, F("mono", 54), WHITE), 250, 0)
        line("CYBERPUNK", lambda s: glow_text(s, F("title", 200), MAGENTA, 20), 420, 4)
        line("QUIZ", lambda s: glow_text(s, F("title", 150), CYAN, 18), 600, 8)
        line("40 QUESTIONS  //  EASY TO IMPOSSIBLE", lambda s: plain_text(s, F("body", 62), YELLOW, 3), 760, 12)
        line("GRAB A PEN AND KEEP SCORE", lambda s: plain_text(s, F("mono", 40), WHITE), 850, 16)
    elif kind == "round":
        r = ROUNDS[ri]
        line(f"ROUND {ri + 1} / 4", lambda s: plain_text(s, F("mono", 60), WHITE), 330, 0)
        line(r["name"], lambda s: glow_text(s, fit("title", s, LW - 220, 150), acc, 18), 490, 4)
        line(f"{r['level']}  //  10 QUESTIONS", lambda s: plain_text(s, F("body", 66), acc, 3), 650, 8)
        if ri:
            line("SCORE CHECK: HOW ARE YOU DOING SO FAR?", lambda s: plain_text(s, F("mono", 40), YELLOW), 760, 12)
    else:
        line("FINAL SCORE", lambda s: glow_text(s, F("title", 120), YELLOW, 16), 170, 0)
        line("HOW MANY DID YOU GET OUT OF 40?", lambda s: plain_text(s, F("body", 58), WHITE, 3), 285, 4)
        for i, (rng_, name, col) in enumerate(RANKS):
            e = ease((k - 10 - 4 * i) / 8)
            if e <= 0:
                continue
            row = hud_panel(900, 92, col, fill=(6, 4, 20, 225))
            d = ImageDraw.Draw(row)
            d.text((P + 40, P + 46), rng_, font=F("mono", 46), fill=(*col, 255), anchor="lm")
            d.text((P + 860, P + 46), name, font=F("title", 50), fill=WHITE, anchor="rm")
            put(im, row, LW / 2 + 40 * (1 - e), 410 + i * 112, alpha=e)
        line("COMMENT YOUR RANK BELOW", lambda s: plain_text(s, F("mono", 44), CYAN), 990, 34)
    return im


def render_card(job) -> str:
    kind, ri, dur, t0, out = job
    bd = backdrop(ri)
    cache: dict[int, Image.Image] = {}
    N = 60

    def frame(k):
        kk = min(k, N)
        if kk not in cache:
            cache[kk] = card_ui(kind, ri, kk)
        im = _compose(bd.frame(t0 + k / FPS), cache[kk])
        if k < 6:
            im = glitch(im, k, 500 + ri)
        return im.tobytes()

    _encode(frame, int(dur * FPS), Path(out))
    return out


# ---------- audio ----------
def soundtrack(sections: list[tuple[float, float, int]], events: list[tuple[float, str]], total: float,
               mute: list[tuple[float, float]], seed: int) -> np.ndarray:
    n = int(total * SR) + SR
    music = np.zeros(n, np.float32)
    xf = int(0.6 * SR)
    for a, b, ri in sections:
        seg = synth.synthwave(b - a + 0.6, seed=seed + ri, bpm=100 + 4 * ri, prog=ri, transpose=[0, 2, 0, 1][ri])
        p = int(a * SR)
        seg = seg[: max(0, n - p)].copy()
        seg[:xf] *= np.linspace(0, 1, min(xf, len(seg)))[: len(seg[:xf])]
        tail = seg[-xf:]
        tail *= np.linspace(1, 0, len(tail))
        music[p:p + len(seg)] += seg
    music *= 0.32
    for a, b in mute:  # sous la voix de Maya, la musique baisse (fondu de 0,3 s)
        i, j = int(a * SR), int(b * SR)
        env = np.ones(n, np.float32)
        env[i:j] = 0.35
        r = int(0.3 * SR)
        env[max(0, i - r):i] = np.linspace(1, 0.35, i - max(0, i - r))
        env[j:j + r] = np.linspace(0.35, 1, len(env[j:j + r]))
        music *= env
    out = music
    clips = {"tick": synth.sfx_tick(), "tick2": synth.sfx_tick(True), "ding": synth.sfx_ding(),
             "whoosh": synth.sfx_whoosh(), "glitch": synth.sfx_glitch(), "riser": synth.sfx_riser()}
    gains = {"tick": 0.8, "tick2": 0.9, "ding": 0.9, "whoosh": 0.9, "glitch": 0.7, "riser": 0.8}
    for t, kind in events:
        c = clips[kind] * gains[kind]
        p = int(t * SR)
        if p < 0 or p >= n:
            continue
        out[p:p + len(c)] += c[: n - p]
    return out


def _wav(a: np.ndarray, path: Path):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(a, -1, 1) * 32767).astype(np.int16).tobytes())


def _ts(s: float) -> str:
    s = int(s)
    return f"{s // 60}:{s % 60:02d}"


def _probe_dur(p: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True, check=True)
    return float(r.stdout.strip())


def _norm_clip(src: Path, out: Path) -> tuple[Path, float]:
    """Clip de Maya mis au format du reste (1920x1080, 30 i/s, h264) ; son traité à part."""
    if not out.exists():
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-vf",
                        f"scale={LW}:{LH}:force_original_aspect_ratio=decrease,pad={LW}:{LH}:(ow-iw)/2:(oh-ih)/2,"
                        f"fps={FPS}", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
                        "-pix_fmt", "yuv420p", str(out)], check=True)
    return out, _probe_dur(out)


def _clip_audio(src: Path) -> np.ndarray:
    from .tts import decode

    try:
        return decode(src)
    except Exception:
        return np.zeros(1, np.float32)


# ---------- miniature ----------
def thumbnail(out: Path) -> Path:
    W, H = 1280, 720
    bg = Backdrop(MAGENTA, seed=5).frame(3.0).resize((W, H), Image.LANCZOS).convert("RGBA")
    bg.alpha_composite(Image.new("RGBA", (W, H), (0, 0, 0, 70)))
    size = 140
    while F("title", size).getlength("CYBERPUNK QUIZ") > W - 90:
        size -= 2
    f = F("title", size)
    x0 = (W - f.getlength("CYBERPUNK QUIZ")) / 2
    a, b = glow_text("CYBERPUNK", f, MAGENTA, 18), glow_text("QUIZ", f, CYAN, 18)
    put(bg, a, x0 + f.getlength("CYBERPUNK") / 2, 110)
    put(bg, b, x0 + f.getlength("CYBERPUNK ") + f.getlength("QUIZ") / 2, 110)
    q = QS[23]
    pn = hud_panel(860, 96, YELLOW, fill=(6, 4, 20, 235))
    put(pn, plain_text("WHO CREATED SOULKILLER?", F("body", 66), WHITE), pn.width / 2, pn.height / 2)
    put(bg, pn, 500, 268)
    opts = ["Alt Cunningham", "Lucy Kushinada", "Song So Mi", "T-Bug"]
    assert q["answer"] in opts
    for i, o in enumerate(opts):
        x, y = 290 + (i % 2) * 430, 410 + (i // 2) * 132
        box = hud_panel(400, 104, CYAN, fill=(8, 5, 24, 230))
        put(box, badge("ABCD"[i], CYAN, 74, 44), P + 12 + 37, P + 52)
        ImageDraw.Draw(box).text((P + 100, P + 52), o, font=fit("body", o, 280, 50), fill=WHITE, anchor="lm")
        put(bg, box, x, y)
    sc = glow_text("40/40?", F("title", 84), YELLOW, 14)
    put(bg, sc.rotate(8, expand=True, resample=Image.BICUBIC), 1095, 470)
    tiers = [("EASY", CYAN), ("MEDIUM", YELLOW), ("HARD", MAGENTA), ("IMPOSSIBLE", RED)]
    x = 70
    for name, col in tiers:
        t = tag(name, col, 30)
        bg.alpha_composite(t, (x, 640))
        x += t.width + 14
    bg.convert("RGB").save(out, quality=92)
    return out


# ---------- plan, aperçu, rendu complet ----------
def plan(intro_dur: float = 0.0, outro_dur: float = 0.0):
    """Ordre des segments + événements sonores + chapitres + plages de musique."""
    segs, events, chapters, sections, mute = [], [], [], [], []
    t = 0.0
    if intro_dur:
        segs.append(("intro", None, intro_dur, t))
        mute.append((t, t + intro_dur))
        t += intro_dur
    chapters.append((0.0, "Intro"))
    segs.append(("card", ("title", 0), CARD_TITLE, t))
    events += [(t, "glitch"), (t + 0.1, "whoosh")]
    t += CARD_TITLE
    g = 0
    sec_start = 0.0
    for ri in range(4):
        if ri:
            sections.append((sec_start, t, ri - 1))
            sec_start = t
        chapters.append((t, f"Round {ri + 1}: {ROUNDS[ri]['name'].title()} ({ROUNDS[ri]['level'].title()})"))
        events += [(t - 1.2, "riser"), (t, "glitch"), (t + 0.1, "whoosh")]
        segs.append(("card", ("round", ri), CARD_ROUND, t))
        t += CARD_ROUND
        while g < len(QS) and QS[g]["round"] == ri + 1:
            think, reveal = TIMING[QS[g]["type"]]
            segs.append(("q", g, think + reveal, t))
            events.append((t, "glitch"))
            for s in range(int(think)):
                events.append((t + s, "tick2" if s >= think - 3 else "tick"))
            events += [(t + think, "ding"), (t + think, "glitch")]
            t += int(think * FPS) / FPS + int(reveal * FPS) / FPS
            g += 1
    chapters.append((t, "Final score: what's your rank?"))
    events += [(t - 1.2, "riser"), (t, "glitch"), (t + 0.1, "whoosh")]
    segs.append(("card", ("final", 3), CARD_FINAL, t))
    t += CARD_FINAL
    if outro_dur:
        segs.append(("outro", None, outro_dur, t))
        mute.append((t, t + outro_dur))
        t += outro_dur
    sections.append((sec_start, t, 3))
    return segs, events, chapters, sections, mute, t


def preview(out_dir: Path) -> Path:
    """Planche des écrans clés (un exemple de chaque type, question puis révélation, + cartons + miniature)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    picks, seen = [], set()
    for g, q in enumerate(QS):
        if q["type"] not in seen:
            seen.add(q["type"])
            picks.append(g)
    tiles = []
    for g in picks:
        s = QScreen(g)
        think, _ = TIMING[s.q["type"]]
        tiles.append(question_frame(s, int(2.5 * FPS), 3.0))
        tiles.append(question_frame(s, int(think * FPS) + 40, 9.0))
    for kind, ri in (("title", 0), ("round", 2), ("final", 3)):
        tiles.append(_compose(backdrop(ri).frame(1.0), card_ui(kind, ri, 80)))
    tiles.append(Image.open(thumbnail(out_dir / "thumb.jpg")).convert("RGB").resize((LW, LH)))
    cols = 2
    rows = (len(tiles) + 1) // cols
    sheet = Image.new("RGB", (cols * 960, rows * 540))
    for k, im in enumerate(tiles):
        sheet.paste(im.resize((960, 540), Image.LANCZOS), ((k % cols) * 960, (k // cols) * 540))
    p = out_dir / "preview.jpg"
    sheet.save(p, quality=85)
    for k, im in enumerate(tiles):
        im.save(out_dir / f"tile_{k:02d}.jpg", quality=88)
    return p


def make(out_dir: Path, seed: int = 2077, intro: Path | None = None, outro: Path | None = None) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    seg = out_dir / "seg"
    seg.mkdir(exist_ok=True)
    clips = {}
    if intro:
        clips["intro"] = _norm_clip(Path(intro), seg / "maya_intro.mp4")
    if outro:
        clips["outro"] = _norm_clip(Path(outro), seg / "maya_outro.mp4")
    segs, events, chapters, sections, mute, total = plan(clips.get("intro", (0, 0))[1], clips.get("outro", (0, 0))[1])
    with ProcessPoolExecutor(max_workers=4) as ex:
        futs = []
        for i, (kind, payload, dur, t0) in enumerate(segs):
            if kind in ("intro", "outro"):
                futs.append(str(clips[kind][0]))
                continue
            out = seg / (f"q{payload:02d}.mp4" if kind == "q" else f"card_{payload[0]}_{payload[1]}.mp4")
            if out.exists() and out.stat().st_size > 0:  # segment déjà rendu (relance)
                futs.append(str(out))
            elif kind == "q":
                futs.append(ex.submit(render_question, (payload, t0, str(out))))
            else:
                futs.append(ex.submit(render_card, (payload[0], payload[1], dur, t0, str(out))))
        parts = [f if isinstance(f, str) else f.result() for f in futs]
    lst = out_dir / "list.txt"
    lst.write_text("".join(f"file '{Path(p).resolve()}'\n" for p in parts))
    silent = out_dir / "video_silent.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
                    str(silent)], check=True)
    total = _probe_dur(silent)
    audio = soundtrack(sections, events, total, mute, seed)
    bed = np.ones(len(audio), bool)
    for a, b in mute:
        bed[int(a * SR):int(b * SR)] = False
    bed_rms = float(np.sqrt(np.mean(audio[bed] ** 2))) if bed.any() else 0.1
    for (a, _), src in zip(mute, [p for p in (intro, outro) if p]):
        v = _clip_audio(Path(src))
        act = np.abs(v) > 0.02
        v_rms = float(np.sqrt(np.mean(v[act] ** 2))) if act.any() else 1.0
        v = v * (1.25 * bed_rms / v_rms)  # voix à peine plus forte que le quiz (pas de saut de volume)
        p = int(a * SR)
        audio[p:p + len(v)] += v[: max(0, len(audio) - p)]
    wav = out_dir / "audio.wav"
    _wav(audio, wav)
    from .qc import loudness

    for _ in range(4):  # gain vers -14 LUFS puis écrêtage doux
        lufs = loudness(wav)
        if lufs is None or abs(lufs + 14) < 0.5:
            break
        audio = audio * 10 ** ((-14.0 - lufs) / 20)
        audio = np.where(np.abs(audio) > 0.8, np.sign(audio) * (0.8 + 0.19 * np.tanh((np.abs(audio) - 0.8) / 0.19)),
                         audio)
        _wav(audio, wav)
    video = out_dir / "cyberpunk-quiz.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(silent), "-i", str(wav), "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-shortest",
                    "-movflags", "+faststart", str(video)], check=True)
    thumbnail(out_dir / "thumb.jpg")
    desc = ("Think you know Night City? 40 questions on Cyberpunk 2077, Phantom Liberty, Cyberpunk: Edgerunners, "
            "the tabletop RPG and the classics that started it all (Blade Runner, The Matrix, Neuromancer). "
            "Four rounds, from Easy to Impossible. Keep score and tell us your rank in the comments!\n\n"
            + "\n".join(f"{_ts(s)} {n}" for s, n in chapters)
            + "\n\nRanks: 0-10 Gonk · 11-20 Choom · 21-30 Edgerunner · 31-37 Netrunner · 38-40 Legend\n\n"
              "Subscribe to Quiz Planet for a new quiz every day!\n\n"
              "Unofficial fan quiz, not affiliated with CD Projekt Red, Netflix, Studio Trigger or R. Talsorian Games. "
              "All visuals and music are original (made in code); fonts Orbitron, Rajdhani and Share Tech Mono "
              "(SIL Open Font License). The host is an AI-generated presenter.\n\n"
              "#cyberpunk2077 #quiz #cyberpunk #trivia #edgerunners")
    tags = ("cyberpunk quiz, cyberpunk 2077 quiz, cyberpunk trivia, cyberpunk 2077 trivia, edgerunners quiz, "
            "phantom liberty quiz, night city, blade runner quiz, matrix quiz, neuromancer, video game quiz, "
            "gaming trivia, easy to impossible quiz, ultimate quiz, pop culture quiz")
    (out_dir / "youtube.txt").write_text(f"TITLE\n{TITLE}\n\nDESCRIPTION\n{desc}\n\nTAGS\n{tags}\n", encoding="utf-8")
    print(f"[cyberquiz] {video} ({total / 60:.1f} min)")
    return {"path": video, "duration": total, "title": TITLE, "description": desc, "tags": tags.split(", "),
            "chapters": chapters}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(OUT / "cyberquiz"))
    ap.add_argument("--seed", type=int, default=2077)
    ap.add_argument("--intro")
    ap.add_argument("--outro")
    ap.add_argument("--preview", action="store_true", help="planche d'images seulement")
    a = ap.parse_args()
    if a.preview:
        print(preview(Path(a.out)))
    else:
        make(Path(a.out), a.seed, a.intro and Path(a.intro), a.outro and Path(a.outro))
