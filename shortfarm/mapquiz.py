"""Longue « Guess the Country on the Map » (16:9) : 60 pays surlignés en rouge, 4 niveaux (Easy → Impossible).

Pourquoi (analyse large du 16/12, Recherches.md du coffre) : « Guess The Country on The Map » est la longue de quiz
géo la plus vue (16 M, Kiddopedia, 16 min ; 4,6 M et 2,4 M pour ses versions Asie / Europe). Format pro, sans emoji
(règle de Nils du 15/12) : carte régionale dessinée à partir de data/shapes.json, pays cible en rouge, carte du
monde en médaillon, 4 réponses A/B/C/D, révélation 3,5 s avec drapeau, capitale et population.
Usage : python -m shortfarm.mapquiz [--out DIR] [--seed N]
"""
from __future__ import annotations

import argparse
import math
import random
import subprocess
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from . import quiz
from .atoz import FPS, YELLOW, _encode, _pill, _ts, _wav, card_frame, soundtrack
import json

from .config import DATA, OUT
from .render import (GREEN, INK, RED, TIER_COLOR, WHITE, ease_out_back, fit_font, flag_img, font, paste_center,
                     shadowed, text_center)
from .render169 import LH, LW, background169

LEVELS = ["easy", "medium", "hard", "impossible"]
PER_LEVEL = 15
THINK = {"easy": 6.0, "medium": 7.0, "hard": 8.0, "impossible": 9.0}
REVEAL = 3.5
PHOTO = 4.0  # photo plein écran du pays après la révélation (si assets/photos/{CODE}.jpg existe)
PHOTOS = DATA.parent / "assets" / "photos"
ACCENT = (40, 170, 255)
SEA = (166, 216, 250)
LAND = (255, 255, 255)
BORDER = (40, 40, 40)
TARGET = (170, 18, 24)
TOP = 120  # bandeau rouge du haut
MAP_CX = 0.33  # le pays cible est centré à 1/3 de la largeur (la colonne de droite porte les réponses)
MIN_SPAN = {"easy": 46.0, "medium": 34.0, "hard": 26.0, "impossible": 20.0}  # largeur mini de la vue, en degrés


# ---------- géométrie ----------
@lru_cache(maxsize=1)
def _rings() -> list[tuple[str, list, tuple]]:
    """(code, anneau, bbox) pour chaque anneau de chaque pays."""
    out = []
    for code, rings in quiz.shapes().items():
        for r in rings:
            xs, ys = [p[0] for p in r], [p[1] for p in r]
            out.append((code, r, (min(xs), min(ys), max(xs), max(ys))))
    return out


def _main_ring(code: str) -> list:
    return max(quiz.shapes()[code], key=len)


def _target_view(code: str, level: str, aspect: float) -> tuple[float, float, float, float]:
    """Centre (lon, lat) et étendue (degrés projetés) de la vue autour du pays."""
    main = _main_ring(code)
    cx = sum(p[0] for p in main) / len(main)
    cy = sum(p[1] for p in main) / len(main)
    k = math.cos(math.radians(cy))
    # étendue : anneaux du pays proches du principal (évite les territoires lointains : Alaska ok, Réunion non)
    xs, ys = [], []
    for r in quiz.shapes()[code]:
        rx = sum(p[0] for p in r) / len(r)
        rx += 360 * round((cx - rx) / 360)
        if abs(rx - cx) * k < 40 and abs(sum(p[1] for p in r) / len(r) - cy) < 30:
            xs += [p[0] + 360 * round((cx - rx) / 360) for p in r]
            ys += [p[1] for p in r]
    bw, bh = (max(xs) - min(xs)) * k, max(ys) - min(ys)
    cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    span_x = max(MIN_SPAN[level], bw * 2.2, bh * 2.2 * aspect)
    return cx, cy, span_x, span_x / aspect


PASTEL = [(255, 205, 60), (255, 150, 70), (120, 200, 120), (150, 170, 255), (240, 140, 200), (90, 205, 210)]


def draw_map(code: str, level: str, w: int, h: int, hl: tuple, fx: float = 0.5, fy: float = 0.5,
             done: tuple = ()) -> tuple[Image.Image, tuple]:
    """Carte régionale w x h avec le pays `code` en couleur `hl`. Renvoie aussi la vue (lon0, lat0, lon1, lat1)."""
    cx, cy, sx, sy = _target_view(code, level, w / h)
    k = math.cos(math.radians(cy))
    # le pays est placé en (fx, fy) : on décale le centre de la vue
    sx = sx / (1 - abs(fx - 0.5) * 1.2)
    sy = sx * h / w
    cx += (0.5 - fx) * sx / k
    cy -= (0.5 - fy) * sy
    ss = 2
    s = w * ss / sx  # pixels par degré projeté
    big = Image.new("RGB", (w * ss, h * ss), SEA)
    d = ImageDraw.Draw(big)
    lon_half = sx / 2 / k
    vx0, vx1, vy0, vy1 = cx - lon_half, cx + lon_half, cy - sy / 2, cy + sy / 2
    target_px = []
    for c, r, (x0, y0, x1, y1) in _rings():
        shift = 360 * round((cx - (x0 + x1) / 2) / 360)
        if x1 + shift < vx0 - 2 or x0 + shift > vx1 + 2 or y1 < vy0 - 2 or y0 > vy1 + 2:
            continue
        poly = [(((x + shift) - cx) * k * s + w * ss / 2, (cy - y) * s + h * ss / 2) for x, y in r]
        if len(poly) < 3:
            continue
        if c == code:
            target_px.append(poly)
        else:
            fill = PASTEL[done.index(c) % len(PASTEL)] if c in done else LAND
            d.polygon(poly, fill=fill, outline=BORDER, width=max(2, ss + 1))
    for poly in target_px:
        d.polygon(poly, fill=hl, outline=BORDER, width=max(2, ss + 1))
    # petit pays : cercle de repère autour
    pxs = [p for poly in target_px for p in poly]
    if pxs:
        bx0, by0 = min(p[0] for p in pxs), min(p[1] for p in pxs)
        bx1, by1 = max(p[0] for p in pxs), max(p[1] for p in pxs)
        if max(bx1 - bx0, by1 - by0) < 70 * ss:
            mx, my, rr = (bx0 + bx1) / 2, (by0 + by1) / 2, 60 * ss
            d.ellipse((mx - rr, my - rr, mx + rr, my + rr), outline=hl, width=7 * ss)
    img = big.resize((w, h), Image.LANCZOS)
    return img, (vx0, vy0, vx1, vy1)


@lru_cache(maxsize=1)
def _world(w: int, h: int) -> Image.Image:
    """Médaillon carte du monde (équirectangulaire, -170..190 / -58..84)."""
    ss = 2
    im = Image.new("RGB", (w * ss, h * ss), SEA)
    d = ImageDraw.Draw(im)
    lon0, lon1, lat0, lat1 = -170, 190, -58, 84
    for _, r, (x0, _, x1, _) in _rings():
        shift = 360 if (x0 + x1) / 2 < lon0 else 0
        poly = [((x + shift - lon0) / (lon1 - lon0) * w * ss, (lat1 - y) / (lat1 - lat0) * h * ss) for x, y in r]
        if len(poly) >= 3:
            d.polygon(poly, fill=(250, 250, 250), outline=(90, 90, 90))
    return im.resize((w, h), Image.LANCZOS)


def locator(view: tuple, w: int = 300, h: int = 140) -> Image.Image:
    im = _world(w, h).convert("RGBA").copy()
    lon0, lon1, lat0, lat1 = -170, 190, -58, 84
    vx0, vy0, vx1, vy1 = view
    if vx0 < lon0:
        vx0, vx1 = vx0 + 360, vx1 + 360
    box = ((vx0 - lon0) / (lon1 - lon0) * w, (lat1 - vy1) / (lat1 - lat0) * h,
           (vx1 - lon0) / (lon1 - lon0) * w, (lat1 - vy0) / (lat1 - lat0) * h)
    d = ImageDraw.Draw(im)
    d.rectangle(box, outline=(*RED, 255), width=3)
    d.rectangle((0, 0, w - 1, h - 1), outline=INK, width=4)
    return im


# ---------- questions ----------
def build_questions(seed: int) -> list[dict]:
    rnd = random.Random(seed)
    used: set[str] = set()
    qs = []
    for lvl in LEVELS:
        pool = [c for c in quiz._pool(lvl, used, need_shape=True)]
        # les micro-États (< 2 000 km²) se voient mal même zoomés : on les garde pour Impossible seulement
        if lvl != "impossible":
            pool = [c for c in pool if c["area_km2"] > 20000]
        # îles du Pacifique : océan vide autour, carte illisible (et souvent à cheval sur l'antiméridien)
        pool = [c for c in pool if c["region"] != "Oceania" or c["cca2"] in ("AU", "NZ", "PG")]
        pick = rnd.sample(pool, PER_LEVEL)
        pick.sort(key=lambda c: c["obscurity"])
        for c in pick:
            used.add(c["cca2"])
            opts = [c] + quiz._distractors(c, 3, lvl, rnd)
            rnd.shuffle(opts)
            qs.append({"level": lvl, "code": c["cca2"], "answer": c["name"], "capital": c["capital"],
                       "population": c["population"], "options": [SHORT.get(o["name"], o["name"]) for o in opts], "codes": [o["cca2"] for o in opts],
                       "correct": [o["cca2"] for o in opts].index(c["cca2"])})
    return qs


SHORT = {"Saint Vincent and the Grenadines": "St Vincent & Grenadines", "Saint Kitts and Nevis": "St Kitts & Nevis",
         "Bosnia and Herzegovina": "Bosnia & Herzegovina", "Antigua and Barbuda": "Antigua & Barbuda",
         "Trinidad and Tobago": "Trinidad & Tobago", "Central African Republic": "Central African Rep.",
         "Democratic Republic of the Congo": "DR Congo", "Sao Tome and Principe": "São Tomé & Príncipe"}


def _pop(n: int) -> str:
    if n >= 1e9:
        return f"{n / 1e9:.1f} billion"
    if n >= 1e6:
        return f"{n / 1e6:.1f} million" if n < 1e8 else f"{round(n / 1e6)} million"
    return f"{round(n / 1e3)} thousand" if n >= 1e3 else str(n)


# ---------- images ----------
def _base(q: dict, i: int, n: int, hl: tuple, done: tuple = ()) -> Image.Image:
    lvl = q["level"]
    mp, view = draw_map(q["code"], lvl, LW, LH - TOP, hl, fx=MAP_CX, fy=0.5, done=done)
    im = Image.new("RGBA", (LW, LH), (*SEA, 255))
    im.paste(mp, (0, TOP))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, LW, TOP), fill=(226, 32, 40, 255))
    d.rectangle((0, TOP, LW, TOP + 8), fill=(150, 10, 20, 255))
    text_center(d, (LW / 2, TOP / 2 + 2), "GUESS THE COUNTRY", font(70, "Black"), stroke=6)
    f = font(36, "ExtraBold")
    li = LEVELS.index(lvl)
    a = _pill(f"LEVEL {li + 1} · {lvl.upper()}", f, (*TIER_COLOR[lvl], 255), color=WHITE)
    im.alpha_composite(a, (30, (TOP - a.height) // 2))
    b = _pill(f"{i + 1}/{n}", f, (255, 255, 255, 240))
    im.alpha_composite(b, (LW - 30 - b.width, (TOP - b.height) // 2))
    # colonne de droite : panneau sombre pour que les réponses restent lisibles sur la carte
    pan = Image.new("RGBA", (RX1 - RX0 + 50, LH - TOP - 60), (0, 0, 0, 0))
    ImageDraw.Draw(pan).rounded_rectangle((0, 0, pan.width - 1, pan.height - 1), 34, fill=(16, 28, 58, 215),
                                          outline=WHITE, width=4)
    im.alpha_composite(pan, (RX0 - 25, TOP + 26))
    loc = locator(view, 330, 154)
    im.alpha_composite(shadowed(loc, radius=8, offset=5), (24, LH - loc.height - 50))
    d = ImageDraw.Draw(im)
    # barre de progression sur toute la vidéo, découpée en 4 niveaux
    px0, px1, y = 0, LW, LH - 7
    d.rectangle((px0, y - 7, px1, y + 7), fill=(255, 255, 255, 200))
    d.rectangle((px0, y - 7, px0 + (px1 - px0) * i / n, y + 7), fill=(*TIER_COLOR[lvl], 255))
    for kk in range(1, 4):
        xx = px0 + (px1 - px0) * kk / 4
        d.line((xx, y - 7, xx, y + 7), fill=INK, width=4)
    return im


RX0, RX1 = 1260, 1880  # colonne de droite


def _choice(label: str, text: str, state: str, code: str | None = None) -> Image.Image:
    """state : normal / right / wrong."""
    w, h = RX1 - RX0, 118
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    fill = {"normal": (255, 255, 255, 245), "right": (*GREEN, 255), "wrong": (255, 255, 255, 70)}[state]
    d.rounded_rectangle((0, 0, w - 1, h - 1), 26, fill=fill, outline=INK if state != "wrong" else None, width=6)
    badge = {"normal": INK, "right": WHITE, "wrong": (120, 120, 140)}[state]
    d.ellipse((18, 18, h - 18, h - 18), fill=badge)
    text_center(d, (h / 2, h / 2 + 1), label, font(50, "Black"), fill=GREEN if state == "right" else WHITE)
    col = WHITE if state == "right" else (INK if state == "normal" else (190, 195, 215))
    tx = h + 10
    if code:
        fl = flag_img(code, 200, 140)
        fl = fl.crop(fl.getbbox())
        fl.thumbnail((104, 70), Image.LANCZOS)
        if state == "wrong":
            fl.putalpha(fl.getchannel("A").point(lambda a: a * 45 // 100))
        im.alpha_composite(fl, (tx, (h - fl.height) // 2))
        tx += fl.width + 22
    d.text((tx, h / 2), text, font=fit_font(text, w - tx - 30, 54, "ExtraBold", min_size=26), fill=col,
           anchor="lm")
    return shadowed(im, radius=8, offset=5) if state != "wrong" else im


def _choices_layer(q: dict, reveal: bool) -> Image.Image:
    lay = Image.new("RGBA", (LW, LH), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    text_center(d, ((RX0 + RX1) / 2, 200), "Which country is", font(60, "Black"), stroke=7)
    text_center(d, ((RX0 + RX1) / 2, 268), "in RED?", font(72, "Black"), fill=(255, 60, 60), stroke=7)
    for j, opt in enumerate(q["options"]):
        st = "normal" if not reveal else ("right" if j == q["correct"] else "wrong")
        lay.alpha_composite(_choice("ABCD"[j], opt, st, q["codes"][j]), (RX0 - 8, 330 + j * 138))
    return lay


def _fact_layer(q: dict) -> Image.Image:
    w, h = RX1 - RX0, 150
    card = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(card)
    d.rounded_rectangle((0, 0, w - 1, h - 1), 28, fill=(255, 255, 255, 245))
    fl = flag_img(q["code"], 300, 200)
    fl = fl.crop(fl.getbbox())
    fl.thumbnail((170, 112), Image.LANCZOS)
    card.alpha_composite(fl, (20, (h - fl.height) // 2))
    tx = 215
    cap = f"Capital: {q['capital']}"
    pop = f"Population: {_pop(q['population'])}"
    d.text((tx, 52), cap, font=fit_font(cap, w - tx - 20, 40, "ExtraBold", min_size=24), fill=INK, anchor="lm")
    d.text((tx, 104), pop, font=fit_font(pop, w - tx - 20, 36, "Bold", min_size=22), fill=(70, 70, 110), anchor="lm")
    lay = Image.new("RGBA", (LW, LH), (0, 0, 0, 0))
    lay.alpha_composite(shadowed(card, radius=10, offset=6), (RX0 - 10, 878 - 10))
    return lay


def _timer(im: Image.Image, t: float, dur: float) -> None:
    d = ImageDraw.Draw(im)
    left = max(0.0, 1 - t / dur)
    x0, x1, y = RX0 + 110, RX1 - 10, 940
    d.rounded_rectangle((x0, y - 14, x1, y + 14), 14, fill=(255, 255, 255, 50))
    col = GREEN if left > 0.5 else (YELLOW if left > 0.25 else RED)
    if left > 0:
        d.rounded_rectangle((x0, y - 14, x0 + (x1 - x0) * left, y + 14), 14, fill=(*col, 255))
    cx = RX0 + 50
    d.ellipse((cx - 46, y - 46, cx + 46, y + 46), fill=(*col, 255), outline=WHITE, width=5)
    text_center(d, (cx, y + 2), str(max(1, math.ceil(dur - t))), font(50, "Black"))


@lru_cache(maxsize=1)
def photo_credits() -> dict:
    p = PHOTOS / "credits.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def has_photo(code: str) -> bool:
    return code in photo_credits() and (PHOTOS / f"{code}.jpg").exists()


def _photo_overlay(q: dict) -> Image.Image:
    lay = Image.new("RGBA", (LW, LH), (0, 0, 0, 0))
    # dégradé sombre en bas pour la légende
    grad = Image.new("L", (1, 360))
    grad.putdata([int(200 * (k / 359) ** 1.6) for k in range(360)])
    lay.paste((0, 0, 0, 255), (0, LH - 360, LW, LH), grad.resize((LW, 360)))
    d = ImageDraw.Draw(lay)
    fl = flag_img(q["code"], 300, 200)
    fl = fl.crop(fl.getbbox())
    fl.thumbnail((190, 126), Image.LANCZOS)
    lay.alpha_composite(shadowed(fl, radius=8, offset=5), (60, LH - 60 - fl.height - 10))
    x = 60 + fl.width + 40
    name = q["answer"].upper()
    d.text((x, LH - 150), name, font=fit_font(name, LW - x - 420, 104, "Black", min_size=50), fill=WHITE,
           anchor="ls", stroke_width=5, stroke_fill=INK)
    c = photo_credits()[q["code"]]
    d.text((x + 4, LH - 92), c["subject"], font=font(44, "Bold"), fill=(255, 222, 0), anchor="ls",
           stroke_width=3, stroke_fill=INK)
    cred = f"Photo: {c['author'] or 'Wikimedia Commons'} · {c['license'] or 'free licence'} · Wikimedia Commons"
    d.text((LW - 30, LH - 30), cred, font=fit_font(cred, 900, 22, "Bold", min_size=14), fill=(235, 235, 235),
           anchor="rs")
    return lay


def _cover_box(im: Image.Image, aspect: float) -> tuple:
    if im.width / im.height > aspect:
        w = im.height * aspect
        return ((im.width - w) / 2, 0, (im.width + w) / 2, im.height)
    h = im.width / aspect
    return (0, (im.height - h) / 2, im.width, (im.height + h) / 2)


def _photo_frames(q: dict, n: int):
    """Générateur des n images de la photo (zoom lent 1.00 → 1.07)."""
    im = Image.open(PHOTOS / f"{q['code']}.jpg").convert("RGB")
    if im.width / im.height < 1.45:  # photo portrait ou carrée : posée sur un fond flou de la même photo
        bg = im.resize((LW // 4, LH // 4), Image.BILINEAR, box=_cover_box(im, LW / LH))
        bg = bg.filter(ImageFilter.GaussianBlur(14)).resize((LW, LH), Image.BILINEAR)
        bg = Image.blend(bg, Image.new("RGB", (LW, LH), (0, 0, 0)), 0.35).convert("RGBA")
        k = (LH - 80) / im.height
        fg = im.resize((round(im.width * k), LH - 80), Image.LANCZOS).convert("RGBA")
        bg.alpha_composite(shadowed(fg, radius=18, offset=10), ((LW - fg.width) // 2 - 18, 22))
        im = bg.convert("RGB")
    s0 = max(LW / im.width, LH / im.height) * 1.07
    big = im.resize((round(im.width * s0), round(im.height * s0)), Image.LANCZOS)
    ov = _photo_overlay(q)
    for k in range(n):
        z = 1.07 - 0.07 * (1 - k / max(1, n - 1))  # de 1.00 à 1.07 (zoom avant)
        cw, ch = LW * 1.07 / z, LH * 1.07 / z
        cw, ch = min(cw, big.width), min(ch, big.height)
        x0, y0 = (big.width - cw) / 2, (big.height - ch) / 2
        fr = big.resize((LW, LH), Image.BILINEAR, box=(x0, y0, x0 + cw, y0 + ch)).convert("RGBA")
        fr.alpha_composite(ov)
        yield fr


def render_q(job) -> str:
    q, i, n, out, done = job
    think = THINK[q["level"]]
    base_r = _base(q, i, n, TARGET, done)
    base_g = _base(q, i, n, GREEN, done)
    ch = _choices_layer(q, False)
    think_bg = base_r.copy()
    think_bg.alpha_composite(ch)
    rev = base_g.copy()
    rev.alpha_composite(_choices_layer(q, True))
    rev.alpha_composite(_fact_layer(q))
    rev_b = rev.convert("RGB").tobytes()
    nt, nr = int(think * FPS), int(REVEAL * FPS)
    npf = int(PHOTO * FPS) if has_photo(q["code"]) else 0
    photo = _photo_frames(q, npf) if npf else None
    rev_rgb = rev.convert("RGB")
    cache = {}

    def frame(k):
        if k >= nt + nr:
            fr = next(photo).convert("RGB")
            j = k - nt - nr
            if j < 8:
                fr = Image.blend(rev_rgb, fr, (j + 1) / 8)
            return fr.tobytes()
        if k < nt:
            t = k / FPS
            if t < 0.4:  # les réponses arrivent
                im = base_r.copy()
                paste_center(im, ch, LW / 2, LH / 2, 0.92 + 0.08 * ease_out_back(t / 0.4))
            else:
                im = think_bg.copy()
            _timer(im, t, think)
            return im.convert("RGB").tobytes()
        j = k - nt
        if j < 8:
            if j not in cache:
                im = rev.copy()
                im = Image.blend(think_bg.convert("RGB"), im.convert("RGB"), (j + 1) / 8)
                cache[j] = im.tobytes()
            return cache[j]
        return rev_b

    _encode(frame, nt + nr + npf, Path(out))
    return out


def render_card(job) -> str:
    lines, dur, accent, out = job
    _encode(lambda k: card_frame(lines, k / FPS, accent).convert("RGB").tobytes(), int(dur * FPS), Path(out))
    return out


def thumbnail(out: Path, code: str = "PE") -> Path:
    W, H = 1280, 720
    mp, view = draw_map(code, "medium", W, H, TARGET)
    im = mp.convert("RGBA")
    shade = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(shade).rectangle((0, 0, W, 170), fill=(226, 32, 40, 255))
    ImageDraw.Draw(shade).rectangle((0, 170, W, 180), fill=(150, 10, 20, 255))
    im.alpha_composite(shade)
    d = ImageDraw.Draw(im)
    f = font(92, "Black")
    a, b = "GUESS THE COUNTRY ", "ON THE MAP"
    x = (W - f.getlength(a + b)) / 2
    if x < 20:
        f = fit_font(a + b, W - 40, 92)
        x = (W - f.getlength(a + b)) / 2
    d.text((x, 88), a, font=f, fill=WHITE, anchor="lm", stroke_width=6, stroke_fill=(90, 0, 0))
    d.text((x + f.getlength(a), 88), b, font=f, fill=(255, 222, 0), anchor="lm", stroke_width=6,
           stroke_fill=(90, 0, 0))
    q = Image.new("RGBA", (260, 260), (0, 0, 0, 0))
    qd = ImageDraw.Draw(q)
    qd.ellipse((6, 6, 254, 254), fill=(255, 222, 0, 255), outline=WHITE, width=10)
    text_center(qd, (130, 134), "?", font(190, "Black"), fill=INK)
    im.alpha_composite(shadowed(q), (W - 330, 250))
    f2 = font(50, "Black")
    x = 40
    for lab, tr in (("EASY", "easy"), ("→", None), ("IMPOSSIBLE", "impossible")):
        w = f2.getlength(lab)
        if tr:
            d.rounded_rectangle((x, 630, x + w + 44, 692), 28, fill=(*TIER_COLOR[tr], 255), outline=WHITE, width=4)
            d.text((x + 22 + w / 2, 662), lab, font=f2, fill=WHITE, anchor="mm")
            x += w + 44 + 10
        else:
            d.text((x + 25, 660), lab, font=f2, fill=WHITE, anchor="mm", stroke_width=4, stroke_fill=INK)
            x += 60
    im.convert("RGB").save(out, quality=92)
    return out


def make(out_dir: Path, seed: int = 16) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    seg = out_dir / "seg"
    seg.mkdir(exist_ok=True)
    qs = build_questions(seed)
    n = len(qs)
    order, events, chapters, t = [], [], [], 0.0
    intro = [("GUESS THE COUNTRY", 120, WHITE), ("ON THE MAP", 150, YELLOW), ("60 countries · Easy → Impossible", 64, WHITE)]
    order.append(("card", (intro, 3.5, ACCENT, str(seg / "intro.mp4"))))
    events.append((0.0, "whoosh"))
    t += 3.5
    lvl_prev = None
    for i, q in enumerate(qs):
        if q["level"] != lvl_prev:
            li = LEVELS.index(q["level"])
            if li:
                sub = {"medium": "Getting harder…", "hard": "Smaller countries, closer neighbours",
                       "impossible": "Only 1% get these right"}[q["level"]]
                lines = [(f"LEVEL {li + 1}", 140, WHITE), (q["level"].upper(), 130, TIER_COLOR[q["level"]]),
                         (sub, 60, WHITE)]
                order.append(("card", (lines, 3.5, TIER_COLOR[q["level"]], str(seg / f"lvl{li}.mp4"))))
                events.append((t, "whoosh"))
                t += 3.5
            chapters.append((0.0 if not chapters else t, f"Level {li + 1}: {q['level'].capitalize()}"))
            lvl_prev = q["level"]
        think = THINK[q["level"]]
        order.append(("q", (q, i, n, str(seg / f"q{i:02d}.mp4"), tuple(x["code"] for x in qs[:i]))))
        events.append((t, "whoosh"))
        for s in range(int(think)):
            events.append((t + s, "tick2" if s >= think - 3 else "tick"))
        events.append((t + think, "ding"))
        t += think + REVEAL
        if has_photo(q["code"]):
            events.append((t, "whoosh"))
            t += PHOTO
    outro = [("HOW MANY DID", 120, WHITE), ("YOU GET?", 150, YELLOW), ("Comment your score! Subscribe for more", 56, WHITE)]
    order.append(("card", (outro, 6.0, ACCENT, str(seg / "outro.mp4"))))
    events.append((t, "whoosh"))
    t += 6.0
    with ProcessPoolExecutor() as ex:
        futs = [ex.submit(render_q if k == "q" else render_card, j) for k, j in order]
        parts = [f.result() for f in futs]

    from .qc import loudness

    lst = out_dir / "list.txt"
    lst.write_text("".join(f"file '{Path(p).resolve()}'\n" for p in parts))
    silent = out_dir / "video_silent.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
                    str(silent)], check=True)
    wav = out_dir / "audio.wav"
    _wav(soundtrack(events, t, seed), wav)
    gain = -14.0 - (loudness(wav) or -14.0) + 3.5  # le limiteur mange ~3,5 dB sur ces pistes (mesuré le 15/12)
    video = out_dir / "map.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(silent), "-i", str(wav), "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-af", f"volume={gain:.2f}dB,alimiter=limit=0.89:level=disabled", "-c:a", "aac",
                    "-b:a", "192k", "-ar", "48000", "-shortest", "-movflags", "+faststart", str(video)], check=True)
    thumbnail(out_dir / "thumb.jpg")
    title = "Guess the Country on the Map 🌍 | 60 Countries: Easy, Medium, Hard, Impossible"
    desc = ("Can you name the country highlighted in red? 60 countries on the map in 4 levels, from easy to "
            "impossible. Only 1% get all of level 4 right. Comment your score 👇\n\n"
            + "\n".join(f"{_ts(s)} {nm}" for s, nm in chapters)
            + "\n\nSubscribe for a new geography quiz every day!\n\n"
              "Maps drawn from Natural Earth (public domain). Flags: public domain. "
              "Photos: Wikimedia Commons under free licences, author and licence shown on screen.\n\n"
              "#geographyquiz #guessthecountry #mapquiz #quiz")
    (out_dir / "youtube.txt").write_text(f"TITLE\n{title}\n\nDESCRIPTION\n{desc}\n\nTAGS\n"
                                         "guess the country on the map, map quiz, geography quiz, country quiz, "
                                         "guess the country, world map quiz, geography challenge, quiz, trivia, "
                                         "easy medium hard impossible\n", encoding="utf-8")
    print(f"[map] {video} ({t / 60:.1f} min)")
    return {"path": video, "duration": t, "title": title, "description": desc, "chapters": chapters}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(OUT / "map"))
    ap.add_argument("--seed", type=int, default=16)
    a = ap.parse_args()
    make(Path(a.out), a.seed)


def _banner_and_pills(im: Image.Image, pills_right: bool = True) -> None:
    W, H = im.size
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, W, 170), fill=(226, 32, 40, 255))
    d.rectangle((0, 170, W, 180), fill=(150, 10, 20, 255))
    a, b = "GUESS THE COUNTRY ", "ON THE MAP"
    f = fit_font(a + b, W - 40, 92)
    x = (W - f.getlength(a + b)) / 2
    d.text((x, 88), a, font=f, fill=WHITE, anchor="lm", stroke_width=6, stroke_fill=(90, 0, 0))
    d.text((x + f.getlength(a), 88), b, font=f, fill=(255, 222, 0), anchor="lm", stroke_width=6,
           stroke_fill=(90, 0, 0))
    f2 = font(46, "Black")
    labs = (("EASY", "easy"), ("→", None), ("IMPOSSIBLE", "impossible"))
    total = sum(f2.getlength(l) + (54 if t else 50) for l, t in labs)
    x = W - 30 - total if pills_right else 40
    for lab, tr in labs:
        w = f2.getlength(lab)
        if tr:
            d.rounded_rectangle((x, 636, x + w + 44, 694), 28, fill=(*TIER_COLOR[tr], 255), outline=WHITE, width=4)
            d.text((x + 22 + w / 2, 665), lab, font=f2, fill=WHITE, anchor="mm")
            x += w + 54
        else:
            d.text((x + 25, 663), lab, font=f2, fill=WHITE, anchor="mm", stroke_width=4, stroke_fill=INK)
            x += 50


def thumbnail_art(out: Path, art: Path, code: str = "PE") -> Path:
    """Miniature avec un personnage de tableau célèbre (domaine public) qui réfléchit, posé dans l'océan."""
    W, H = 1280, 720
    mp, _ = draw_map(code, "medium", W, H - 180, TARGET, fx=0.66, fy=0.5)
    im = Image.new("RGBA", (W, H), (*SEA, 255))
    im.paste(mp, (0, 180))
    fig = Image.open(art).convert("RGBA")
    k = 560 / fig.height
    fig = fig.resize((round(fig.width * k), 560), Image.LANCZOS)
    im.alpha_composite(shadowed(fig, radius=12, offset=8), (-30, H - fig.height + 10))
    # bulle de pensée « ? »
    bub = Image.new("RGBA", (230, 230), (0, 0, 0, 0))
    bd = ImageDraw.Draw(bub)
    bd.ellipse((10, 10, 220, 220), fill=(255, 222, 0, 255), outline=INK, width=8)
    text_center(bd, (115, 120), "?", font(170, "Black"), fill=INK)
    im.alpha_composite(shadowed(bub), (fig.width - 120, 200))
    d = ImageDraw.Draw(im)
    for r, (cx, cy) in ((26, (fig.width - 130, 430)), (16, (fig.width - 165, 475))):
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(255, 222, 0, 255), outline=INK, width=5)
    _banner_and_pills(im, pills_right=True)
    im.convert("RGB").save(out, quality=92)
    return out


def thumbnail_iq(out: Path, code: str = "PE") -> Path:
    """Miniature « Low IQ → Chad » : 4 têtes dessinées maison (style mème, dessins originaux) sous les 4 niveaux."""
    W, H = 1280, 720
    mp, _ = draw_map(code, "medium", W, H - 180, TARGET, fx=0.5, fy=0.28)
    im = Image.new("RGBA", (W, H), (*SEA, 255))
    im.paste(mp, (0, 180))
    art = DATA.parent / "assets" / "art"
    labs = [("LOW IQ", "easy", "low"), ("NORMAL", "medium", "avg"), ("BIG BRAIN", "hard", "smart"),
            ("CHAD", "impossible", "chad")]
    size, gap = 270, 40
    x0 = (W - (4 * size + 3 * gap)) // 2
    f = font(40, "Black")
    for i, (lab, tr, n) in enumerate(labs):
        h = Image.open(art / f"iq_{n}.png").convert("RGBA")
        h = h.crop(h.getbbox())
        h = h.resize((round(h.width * size / h.height), size), Image.LANCZOS)
        x = x0 + i * (size + gap)
        im.alpha_composite(shadowed(h, radius=8, offset=5), (round(x + (size - h.width) / 2) - 8, H - size - 12))
        d = ImageDraw.Draw(im)
        w = f.getlength(lab) + 36
        cx = x + size / 2
        d.rounded_rectangle((cx - w / 2, H - size - 50, cx + w / 2, H - size), 24, fill=(*TIER_COLOR[tr], 255),
                            outline=WHITE, width=4)
        d.text((cx, H - size - 24), lab, font=f, fill=WHITE, anchor="mm")
        if i < 3:
            d.text((x + size + gap / 2, H - size / 2), "→", font=font(60, "Black"), fill=WHITE, anchor="mm",
                   stroke_width=5, stroke_fill=INK)
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, W, 170), fill=(226, 32, 40, 255))
    d.rectangle((0, 170, W, 180), fill=(150, 10, 20, 255))
    a, b = "GUESS THE COUNTRY ", "ON THE MAP"
    f = fit_font(a + b, W - 40, 92)
    x = (W - f.getlength(a + b)) / 2
    d.text((x, 88), a, font=f, fill=WHITE, anchor="lm", stroke_width=6, stroke_fill=(90, 0, 0))
    d.text((x + f.getlength(a), 88), b, font=f, fill=(255, 222, 0), anchor="lm", stroke_width=6, stroke_fill=(90, 0, 0))
    im.convert("RGB").save(out, quality=92)
    return out
