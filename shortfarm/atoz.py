"""Longue « Name a Country & an Animal from A to Z » (16:9) : pour chaque lettre, le spectateur cherche un pays
(manche 1) puis un animal (manche 2) qui commence par cette lettre, puis on révèle de bonnes réponses.

Pourquoi : la version du 15/12 (pays puis capitales) a 5,1 % de clics, parmi nos meilleurs taux (analyse du 22/12), et
« Name a COUNTRY from A to Z » fait 1 à 3 M de vues chez les leaders. Refaite le 22/12 : animaux en photo à la place des
capitales (sujet mort), décors photo, son « pro » sans bruitages, gros textes (72 % du temps des longues est vu sur télé).
Usage : python -m shortfarm.atoz [--out DIR] [--seed N] [--think 6] [--reveal 4.5] [--letters AQX]
"""
from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import unicodedata
import wave
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from .audio import pro_bed, reveal_chime
from . import ledger
from .config import OUT, ROOT
from .i18n import country_name
from .quiz import countries
from .render import GREEN, INK, RED, WHITE, ease_out_back, fit_font, flag_img, font, paste_center, shadowed, text_center
from .render169 import LH, LW, bg169, photo_card
from .tts import SR

FPS = 30
LETTERS = [chr(c) for c in range(ord("A"), ord("Z") + 1)]
YELLOW, ORANGE = (255, 214, 0), (255, 170, 40)
ROUNDS = [
    {"key": "country", "name": "Countries", "prompt": "Name a COUNTRY that starts with", "accent": YELLOW,
     "decor": {"file": "classroom_flags.jpg", "dim": 0.88}},
    {"key": "animal", "name": "Animals", "prompt": "Name an ANIMAL that starts with", "accent": ORANGE,
     "decor": {"file": "explorer_animals.jpg", "dim": 0.88}},
]
# réponses évidentes sans photo utilisable : citées en toutes lettres sous les photos
ALSO_ANIMALS = {"U": ["Umbrellabird", "Uakari"], "J": ["Jaguar", "Jackrabbit", "Jay"], "X": ["Xerus", "Xantus's Hummingbird"],
                "N": ["Narwhal", "Nyala"], "Y": ["Yellowjacket"], "Q": ["Quetzal"], "I": ["Indri", "Ibis"]}
OPEN_S, ROUND_S, OUTRO_S = 3.6, 3.5, 9.0
SLOT = "atoz-animals"  # nom dans longform.next et dans le registre (hook_style theme:atoz-animals)
TITLE = "Name a COUNTRY & an ANIMAL from A to Z 🌍🦁 | 6 Seconds per Letter"


def _initial(s: str) -> str:
    return unicodedata.normalize("NFD", s)[0].upper()


@lru_cache(maxsize=1)
def _zoo() -> list[dict]:
    from .animals import available

    order = {"easy": 0, "medium": 1, "hard": 2, "impossible": 3}
    return sorted(available(atoz=True), key=lambda a: order[a["tier"]])


def answers(key: str, letter: str) -> list[dict]:
    """Bonnes réponses, les plus connues d'abord. Pays : tous ceux de data/countries.json ; animaux : ceux dont on a la photo."""
    if key == "country":  # déjà triés du plus connu au moins connu
        names = [(country_name(c, "en"), c["cca2"]) for c in countries()]
        return [{"text": n, "flag": code} for n, code in names if _initial(n) == letter]
    out = []
    for a in _zoo():
        label = a.get("label") or a["name"]
        if _initial(label) == letter:
            out.append({"text": label, "photo": a["slug"], "credit": a["credit"]})
    return out


# ---------- dessin ----------
def _pill(text: str, f, fill, color=INK, pad=34, h=66) -> Image.Image:
    w = int(f.getlength(text)) + 2 * pad
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, w - 1, h - 1), h // 2, fill=fill)
    text_center(d, (w / 2, h / 2 + 1), text, f, fill=color)
    return im


def _panel(im: Image.Image, box, radius: int = 40, alpha: int = 170):
    lay = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(lay).rounded_rectangle(box, radius, fill=(12, 14, 30, alpha))
    im.alpha_composite(lay)


def _base(r: int, li: int) -> Image.Image:
    """Décor + bandeau + frise A → Z (lettres faites en couleur)."""
    rd = ROUNDS[r]
    im = bg169(rd["accent"], 0, rd["decor"])
    f = font(40, "ExtraBold")
    p = _pill(f"ROUND {r + 1}/{len(ROUNDS)} · {rd['name'].upper()}", f, (*rd["accent"], 255))
    im.alpha_composite(p, (50, 36))
    p2 = _pill(f"LETTER {li + 1}/26", f, (255, 255, 255, 240))
    im.alpha_composite(p2, (LW - 50 - p2.width, 36))
    _panel(im, (60, 976, LW - 60, 1062), 43)
    d = ImageDraw.Draw(im)
    gap, rr = 68, 27
    x0 = LW / 2 - 25 * gap / 2
    fl = font(32, "Black")
    for k, L in enumerate(LETTERS):
        x, y = x0 + k * gap, 1019
        if k < li:
            d.ellipse((x - rr, y - rr, x + rr, y + rr), fill=(*rd["accent"], 255))
            text_center(d, (x, y + 1), L, fl, fill=INK)
        elif k == li:
            d.ellipse((x - rr - 7, y - rr - 7, x + rr + 7, y + rr + 7), fill=WHITE)
            text_center(d, (x, y + 1), L, fl, fill=INK)
        else:
            text_center(d, (x, y + 1), L, fl, fill=(255, 255, 255, 190))
    return im


@lru_cache(maxsize=8)
def _letter_disc(letter: str, size: int, accent) -> Image.Image:
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((0, 0, size - 1, size - 1), fill=(*accent, 255), outline=WHITE, width=max(6, size // 40))
    text_center(d, (size / 2, size / 2 + size * 0.02), letter, font(int(size * 0.66), "Black"), fill=INK)
    return shadowed(im)


def think_base(r: int, li: int) -> Image.Image:
    """Partie fixe de l'écran de réflexion (dessinée une fois par lettre)."""
    rd = ROUNDS[r]
    im = _base(r, li)
    txt = rd["prompt"] + "…"
    f = fit_font(txt, LW - 260, 84)
    w = f.getlength(txt)
    _panel(im, (LW / 2 - w / 2 - 50, 130, LW / 2 + w / 2 + 50, 256), 50)
    text_center(ImageDraw.Draw(im), (LW / 2, 194), txt, f, stroke=6)
    return im


def think_frame(base: Image.Image, r: int, letter: str, t: float, dur: float) -> Image.Image:
    im = base.copy()
    d = ImageDraw.Draw(im)
    s = 1.0 + 0.02 * math.sin(t * 5)
    paste_center(im, _letter_disc(letter, 520, ROUNDS[r]["accent"]), LW / 2, 550, ease_out_back(t / 0.35) * s)
    left = max(0.0, 1 - t / dur)
    x0, x1, y = LW / 2 - 560, LW / 2 + 560, 892
    d.rounded_rectangle((x0, y - 20, x1, y + 20), 20, fill=(20, 22, 40), outline=WHITE, width=4)
    col = GREEN if left > 0.5 else (YELLOW if left > 0.25 else RED)
    if left > 0.03:
        d.rounded_rectangle((x0 + 5, y - 15, x0 + 5 + (x1 - x0 - 10) * left, y + 15), 15, fill=(*col, 255))
    secs = max(1, math.ceil(dur - t))
    d.ellipse((LW / 2 - 54, y - 54, LW / 2 + 54, y + 54), fill=(*col, 255), outline=WHITE, width=6)
    text_center(d, (LW / 2, y + 2), str(secs), font(64, "Black"), fill=INK if col == YELLOW else WHITE)
    return im


def _country_tile(a: dict, w: int, h: int) -> Image.Image:
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, w - 1, h - 1), 30, fill=(255, 255, 255, 250))
    fl = flag_img(a["flag"], 400, 260, radius=18, border=6)
    fl = fl.crop(fl.getbbox())
    fl.thumbnail((int(h * 1.45), h - 30), Image.LANCZOS)
    im.alpha_composite(fl, (22, (h - fl.height) // 2))
    tx = 22 + int(h * 1.45) + 26
    room = w - tx - 24
    f = fit_font(a["text"], room, 68, min_size=30)
    if f.size < 50 and " " in a["text"]:  # nom long (Dominican Republic) : deux lignes, lisibles de loin
        words = a["text"].split()
        cut = min(range(1, len(words)), key=lambda k: abs(len(" ".join(words[:k])) - len(" ".join(words[k:]))))
        two = [" ".join(words[:cut]), " ".join(words[cut:])]
        f = fit_font(max(two, key=len), room, 56, min_size=30)
        for i, line in enumerate(two):
            d.text((tx, h / 2 + (i - 0.5) * f.size * 1.05), line, font=f, fill=INK, anchor="lm")
    else:
        d.text((tx, h / 2), a["text"], font=f, fill=INK, anchor="lm")
    return im


def _animal_tile(a: dict, w: int, h: int) -> Image.Image:
    lab = 78
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, w - 1, h - 1), 30, fill=(255, 255, 255, 250))
    im.alpha_composite(photo_card(a["photo"], w, h - lab, radius=30, border=8, shadow=False), (0, 0))
    text_center(d, (w / 2, h - lab / 2 - 12), a["text"], fit_font(a["text"], w - 40, 50, min_size=28), fill=INK)
    c = a["credit"]
    author = re.split(r"\s*\(?https?:", (c.get("author") or "unknown").strip())[0]
    cr = f"{author[:34]} · {c.get('license', '')} · Wikimedia"
    d.text((w / 2, h - 13), cr, font=fit_font(cr, w - 40, 16, "Bold", min_size=11), fill=(95, 98, 120), anchor="mm")
    return im


def reveal_parts(r: int, letter: str) -> tuple[Image.Image, list[tuple[Image.Image, float, float]]]:
    """(calque fixe : titre + lettre, tuiles avec leur centre) : les tuiles entrent l'une après l'autre."""
    rd = ROUNDS[r]
    lay = Image.new("RGBA", (LW, LH), (0, 0, 0, 0))
    ans = answers(rd["key"], letter)
    disc = _letter_disc(letter, 280, rd["accent"])
    lay.alpha_composite(disc, (215 - disc.width // 2, 540 - disc.height // 2))
    cx = 1130
    if not ans:
        if rd["key"] != "country":
            raise ValueError(f"aucun animal en photo pour {letter}")
        _panel(lay, (430, 340, LW - 70, 730), 50, 205)
        d = ImageDraw.Draw(lay)
        t1 = f"NO COUNTRY STARTS WITH {letter}!"
        text_center(d, (cx, 465), t1, fit_font(t1, 1330, 100), fill=(255, 110, 100), stroke=6)
        text_center(d, (cx, 615), "Did you fall for the trap?", font(72, "Black"), fill=WHITE, stroke=5)
        return lay, []
    if rd["key"] == "country":
        # pas de total annoncé : selon les listes, Taïwan, le Kosovo ou la Palestine comptent ou non
        head = "Did you say one of these?" if len(ans) > 1 else "Only 1 correct answer!"
        shown = ans[:8]
        cols = 1 if len(shown) <= 4 else 2
        w, h, gx, gy = (1100 if cols == 1 else 690), 158, 28, 20
        make = _country_tile
    else:
        head = "Did you say one of these?" if len(ans) > 1 else "Did you get it?"
        shown = ans[:6]
        cols = {1: 1, 2: 2, 4: 2}.get(len(shown), 3)
        w, h = {1: (900, 660), 2: (690, 560), 3: (460, 430)}[cols]
        if len(shown) > cols:
            w, h = (540, 336) if cols == 2 else (460, 336)
        gx, gy = 24, 24
        make = _animal_tile
    f = font(66, "Black")
    hw = f.getlength(head)
    _panel(lay, (cx - hw / 2 - 44, 116, cx + hw / 2 + 44, 210), 46)
    d = ImageDraw.Draw(lay)
    text_center(d, (cx, 164), head, f, fill=(*rd["accent"], 255), stroke=4)
    rows = math.ceil(len(shown) / cols)
    y0 = 584 - (rows * h + (rows - 1) * gy) / 2
    tiles = []
    for k, a in enumerate(shown):
        if rd["key"] == "country":  # par colonnes
            col, row = k // rows, k % rows
            n_row = cols
        else:  # par lignes, dernière ligne centrée
            row, col = divmod(k, cols)
            n_row = min(cols, len(shown) - row * cols)
        x0 = cx - (n_row * w + (n_row - 1) * gx) / 2
        tiles.append((shadowed(make(a, w, h), radius=12, offset=8), x0 + col * (w + gx) + w / 2,
                      y0 + row * (h + gy) + h / 2))
    have = {a["text"] for a in shown}
    if rd["key"] == "country":
        extra = [a["text"] for a in ans[8:]]
    else:
        extra = [n for n in ALSO_ANIMALS.get(letter, []) if n not in have] + [a["text"] for a in ans[6:]]
    if extra:
        more = "Also: " + ", ".join(extra[:5]) + ("…" if len(extra) > 5 else "")
        fm = fit_font(more, 1380, 34, "Bold", min_size=22)
        _panel(lay, (cx - fm.getlength(more) / 2 - 24, 938, cx + fm.getlength(more) / 2 + 24, 974), 18, 190)
        text_center(ImageDraw.Draw(lay), (cx, 956), more, fm, fill=WHITE)
    return lay, tiles


def card_frame(lines: list[tuple[str, int, tuple]], t: float, r: int = 0) -> Image.Image:
    im = bg169(ROUNDS[r]["accent"], 0, {**ROUNDS[r]["decor"], "dim": 0.6})
    y = LH / 2 - sum(s * 1.3 for _, s, _ in lines) / 2
    for k, (txt, size, col) in enumerate(lines):
        f = fit_font(txt, LW - 220, size)
        layer = Image.new("RGBA", (LW, int(size * 1.4)), (0, 0, 0, 0))
        text_center(ImageDraw.Draw(layer), (LW / 2, size * 0.7), txt, f, fill=col, stroke=8)
        paste_center(im, layer, LW / 2, y + size * 0.65, 1.0 if t < 0.05 and k == 0 else ease_out_back((t - 0.1 * k) / 0.35))
        y += size * 1.3
    return im


def open_frame(t: float) -> Image.Image:
    """Ouverture : la lettre piège tout de suite, réponse promise plus loin (lisible dès l'image 0)."""
    im = bg169(YELLOW, 0, {**ROUNDS[0]["decor"], "dim": 0.6})
    d = ImageDraw.Draw(im)
    text_center(d, (LW / 2, 150), "Is there a COUNTRY that starts with…", font(84, "Black"), stroke=8)
    paste_center(im, _letter_disc("X", 520, YELLOW), LW / 2, 520, 1.0 + 0.10 * math.exp(-t * 5) + 0.015 * math.sin(t * 6))
    if t > 0.9:
        lay = Image.new("RGBA", (LW, 200), (0, 0, 0, 0))
        text_center(ImageDraw.Draw(lay), (LW / 2, 100), "Can you get there from A?", font(96, "Black"), fill=YELLOW, stroke=8)
        paste_center(im, lay, LW / 2, 920, ease_out_back((t - 0.9) / 0.35))
    return im


def outro_frame(t: float, best: int) -> Image.Image:
    im = bg169(ORANGE, 0, {**ROUNDS[1]["decor"], "dim": 0.6})
    d = ImageDraw.Draw(im)
    text_center(d, (LW / 2, 130), "HOW MANY LETTERS DID YOU GET?", font(92, "Black"), stroke=8)
    text_center(d, (LW / 2, 235), f"Your score out of {best}:", font(60, "ExtraBold"), fill=YELLOW, stroke=5)
    cols = [(46, 204, 113), (241, 196, 15), (231, 76, 60), (155, 89, 182)]
    rows = [("0-19", "Warming up"), ("20-34", "Smart"), ("35-44", "Expert"), (f"45-{best}", "A to Z genius")]
    for i, (rng, lab) in enumerate(rows):
        a = min(1.0, max(0.0, (t - 0.3 - 0.35 * i) / 0.3))
        if a <= 0:
            continue
        row = Image.new("RGBA", (1100, 128), (0, 0, 0, 0))
        rd = ImageDraw.Draw(row)
        rd.rounded_rectangle((0, 0, 1099, 127), 64, fill=(255, 255, 255, 250))
        rd.rounded_rectangle((0, 0, 330, 127), 64, fill=(*cols[i], 255))
        text_center(rd, (165, 66), rng, font(62, "Black"))
        text_center(rd, (715, 66), lab, font(70, "Black"), fill=INK)
        paste_center(im, shadowed(row, radius=10, offset=6), LW / 2, 380 + i * 148, 0.9 + 0.1 * a, a)
    if t > 2.0:
        text_center(d, (LW / 2, 985), "Comment your score  ·  Subscribe for a new quiz every day", font(52, "ExtraBold"), stroke=5)
    return im


# ---------- segments ----------
def _encode(frames, n: int, out: Path):
    p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{LW}x{LH}",
                          "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                          "-threads", "1", "-pix_fmt", "yuv420p", str(out)], stdin=subprocess.PIPE)
    for k in range(n):
        p.stdin.write(frames(k))
    p.stdin.close()
    if p.wait():
        raise RuntimeError(f"encodage raté : {out}")


def render_letter(job) -> str:
    r, li, think, reveal, out = job
    letter = LETTERS[li]
    tb = think_base(r, li)
    base = _base(r, li)
    lay, tiles = reveal_parts(r, letter)
    base.alpha_composite(lay)
    nt, nr = round(think * FPS), round(reveal * FPS)
    settle = int((0.07 * len(tiles) + 0.35) * FPS)  # fin des entrées : ensuite l'image ne bouge plus

    def reveal_bytes(j: int) -> bytes:
        im = base.copy()
        for k, (tile, x, y) in enumerate(tiles):
            paste_center(im, tile, x, y, 1.0 if j >= settle else ease_out_back((j / FPS - 0.07 * k) / 0.3))
        return im.convert("RGB").tobytes()

    static = reveal_bytes(settle)

    def frame(k):
        if k < nt:
            return think_frame(tb, r, letter, k / FPS, think).convert("RGB").tobytes()
        return static if k - nt >= settle else reveal_bytes(k - nt)

    _encode(frame, nt + nr, Path(out))
    return out


def render_card(job) -> str:
    kind, arg, dur, out = job
    fn = {"open": lambda t: open_frame(t), "outro": lambda t: outro_frame(t, arg),
          "round": lambda t: card_frame(arg, t, 1)}[kind]
    _encode(lambda k: fn(k / FPS).convert("RGB").tobytes(), round(dur * FPS), Path(out))
    return out


# ---------- audio ----------
def soundtrack(chimes: list[float], sections: list[float], total: float, seed: int) -> np.ndarray:
    """Fond « pro » qui monte d'un cran à chaque section (fondus de 0,6 s) + un accord doux à chaque révélation."""
    n = int(total * SR) + SR
    out = np.zeros(n, dtype=np.float32)
    x = int(0.6 * SR)
    for e, start in enumerate(sections):
        end = sections[e + 1] if e + 1 < len(sections) else n / SR
        i0 = int(start * SR)
        bed = pro_bed(end - start + 0.6, seed, e)
        bed = bed / (float(np.sqrt(np.mean(bed**2))) or 1.0) * 0.12  # même volume perçu d'une section à l'autre
        if e:
            bed[:x] *= np.linspace(0, 1, x, dtype=np.float32)
        if e + 1 < len(sections):
            bed[-x:] *= np.linspace(1, 0, x, dtype=np.float32)
        m = min(len(bed), n - i0)
        out[i0:i0 + m] += bed[:m]
    clip = reveal_chime() * 0.9
    for t in chimes:
        p = int(t * SR)
        out[p:p + len(clip)] += clip[: max(0, n - p)]
    f = int(1.5 * SR)
    end = int(total * SR)
    out[end - f:end] *= np.linspace(1, 0, f, dtype=np.float32)
    return np.clip(out[:end], -1, 1)


def _wav(a: np.ndarray, path: Path):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((a * 32767).astype(np.int16).tobytes())


def _ts(s: float) -> str:
    s = int(s)
    return f"{s // 60}:{s % 60:02d}"


# ---------- miniatures ----------
def thumbnails(out_dir: Path) -> list[Path]:
    """A : trois lettres, de la facile à la piège (A trouvé, Q ?, X ?). B : grand « A to Z », pays + animal."""
    from .thumbs import background, banner, outlined, sticker

    def base(white, yellow):
        im = background((60, 170, 255), (10, 60, 170))
        banner(im, white, yellow)
        return im

    def _flag(w, h):
        fl = flag_img("AR", 2 * w, 2 * h, radius=30, border=14)
        fl = fl.crop(fl.getbbox())
        fl.thumbnail((w, h), Image.LANCZOS)
        return fl

    a = base("NAME A", "COUNTRY")
    d = ImageDraw.Draw(a)
    for k, (L, col) in enumerate((("A", (46, 204, 113)), ("Q", YELLOW), ("X", (235, 60, 60)))):
        x = 225 + k * 415
        disc = Image.new("RGBA", (330, 330), (0, 0, 0, 0))
        dd = ImageDraw.Draw(disc)
        dd.ellipse((0, 0, 329, 329), fill=(*col, 255), outline=WHITE, width=10)
        text_center(dd, (165, 170), L, font(230, "Black"), fill=INK if L != "X" else WHITE)
        a.alpha_composite(shadowed(disc), (x - 165 - 54, 170 - 54))
        if k == 0:
            fl = _flag(230, 140)
            a.alpha_composite(fl, (x - fl.width // 2, 590 - fl.height // 2))
        else:
            outlined(d, (x, 595), "?", font(190, "Black"), WHITE, stroke=14)
    b = base("COUNTRY &", "ANIMAL")
    d = ImageDraw.Draw(b)
    for L, x, art in (("A", 250, _flag(330, 210)),
                      ("Z", 1030, photo_card("zebra", 330, 220, radius=26, border=8, shadow=False))):
        outlined(d, (x, 330), L, font(330, "Black"), YELLOW, stroke=16)
        b.alpha_composite(shadowed(art, radius=12, offset=8), (x - art.width // 2 - 36, 575 - art.height // 2 - 36))
    outlined(d, (640, 390), "to", font(170, "Black"), WHITE, stroke=14)
    sticker(b, ["6 SECONDS", "PER LETTER"], 640, 600, angle=-4, size=46)
    paths = []
    for name, im in (("thumb.jpg", a), ("thumb_b.jpg", b)):
        im.convert("RGB").save(out_dir / name, quality=92)
        paths.append(out_dir / name)
    return paths


def make(out_dir: Path, seed: int = 27, think: float = 6.0, reveal: float = 4.5, letters: str = "") -> dict:
    """letters = rendu d'essai limité à quelques lettres."""
    from .qc import check, loudness

    out_dir.mkdir(parents=True, exist_ok=True)
    seg = out_dir / "seg"
    seg.mkdir(exist_ok=True)
    todo = [LETTERS.index(c) for c in letters.upper()] or list(range(26))
    best = sum(bool(answers(rd["key"], LETTERS[li])) for rd in ROUNDS for li in range(26))
    jobs, chimes, sections, chapters = [], [], [0.0], []
    jobs.append((render_card, ("open", None, OPEN_S, str(seg / "open.mp4"))))
    t = OPEN_S
    for r, rd in enumerate(ROUNDS):
        if r:
            lines = [("ROUND 2", 150, WHITE), ("ANIMALS A TO Z", 130, rd["accent"]), ("Keep counting your score!", 76, WHITE)]
            sections.append(t)
            chapters.append((t, f"Round {r + 1}: {rd['name']} A to M"))
            jobs.append((render_card, ("round", lines, ROUND_S, str(seg / "round2.mp4"))))
            t += ROUND_S
        else:
            chapters.append((0.0, f"Round 1: {rd['name']} A to M"))
        for li in todo:
            if li == 13:
                chapters.append((t, f"Round {r + 1}: {rd['name']} N to Z"))
                sections.append(t)
            jobs.append((render_letter, (r, li, think, reveal, str(seg / f"r{r}_{li:02d}.mp4"))))
            chimes.append(t + think)
            t += think + reveal
    jobs.append((render_card, ("outro", best, OUTRO_S, str(seg / "outro.mp4"))))
    t += OUTRO_S
    with ProcessPoolExecutor() as ex:
        parts = [f.result() for f in [ex.submit(fn, j) for fn, j in jobs]]
    lst = out_dir / "list.txt"
    lst.write_text("".join(f"file '{Path(p).resolve()}'\n" for p in parts))
    silent, wav, video = out_dir / "video_silent.mp4", out_dir / "audio.wav", out_dir / "atoz.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
                    str(silent)], check=True)
    _wav(soundtrack(chimes, sections, t, seed), wav)
    gain = -14.0 - (loudness(wav) or -14.0)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(silent), "-i", str(wav), "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-af", f"volume={gain:.2f}dB,alimiter=limit=0.89:level=disabled", "-c:a", "aac",
                    "-b:a", "192k", "-ar", "48000", "-shortest", "-movflags", "+faststart", str(video)], check=True)
    thumb = thumbnails(out_dir)[0]
    desc = (f"Can you name a country for every letter from A to Z? Then an animal for every letter! You have "
            f"{think:g} seconds per letter. Play with your family, keep your score out of {best} and comment it below 👇\n"
            "Watch out: some letters are a trap 😏\n\n"
            + "\n".join(f"{_ts(s)} {n}" for s, n in chapters)
            + "\n\nSubscribe for a new quiz every day!\n\n"
              "Animal photos: Wikimedia Commons, author and license shown on screen. Flags: public domain. "
              "Country data: mledoze/countries (ODbL).\n\n#geographyquiz #animals #quiz #atoz")
    tags = ["name a country a to z", "country alphabet quiz", "name an animal a to z", "animal alphabet quiz",
            "a to z challenge", "geography quiz", "countries quiz", "animal quiz", "family quiz", "trivia"]
    (out_dir / "youtube.txt").write_text(f"TITLE\n{TITLE}\n\nDESCRIPTION\n{desc}\n\nTAGS\n{', '.join(tags)}\n",
                                         encoding="utf-8")
    rep = check(video, {"title": TITLE, "description": desc, "tags": tags} if not letters else None, thumb,
                expected_s=t, min_minutes=0 if letters else 8.0)
    (out_dir / "qc.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(f"[atoz] {video} ({t / 60:.1f} min) QC {'OK' if rep['ok'] else 'ÉCHEC'} {rep['info']} "
          f"erreurs={rep['errors']} alertes={rep['warnings']}")
    return {"path": video, "duration": t, "thumb": thumb, "qc": rep,
            "meta": {"title": TITLE, "description": desc, "tags": tags}}


# ---------- publication (longform.make_long quand longform.next = SLOT) ----------
def already_tried() -> bool:
    """Déjà rendue pour la publication, réussie ou non : on ne la publie jamais deux fois."""
    return any(v.get("hook_style") == f"theme:{SLOT}" for v in ledger.videos())


def make_production(cfg: dict) -> dict:
    """Rendu complet + ligne du registre, au même format que longform.make_long (QC bloquant)."""
    now = datetime.now(timezone.utc)
    run_id = now.strftime("%Y%m%d-%H%M%S") + "-long"
    res = make(OUT / run_id)
    meta, rep = res["meta"], res["qc"]
    row = {"run_id": run_id, "created_at": now.isoformat(timespec="seconds"),
           "status": "rendered" if rep["ok"] else "qc_failed", "lang": cfg["channel"]["language"], "quiz_type": "long",
           "n_questions": 52, "sec_per_question": 6.0, "hook_style": f"theme:{SLOT}", "hook": "long atoz",
           "title": meta["title"], "description": meta["description"], "tags": "|".join(meta["tags"]),
           "duration_s": round(res["duration"], 2), "quiz_hash": f"long-{SLOT}", "answers": "",
           "tts_engine": cfg["tts"]["engine"], "file": str(res["path"].relative_to(ROOT))}
    ledger.log_video(row)
    if not rep["ok"]:
        raise RuntimeError(f"contrôle qualité refusé, A to Z non publiée : {rep['errors']}")
    return {**row, "path": res["path"], "thumb": res["thumb"], "qc": rep, "meta": meta, "synthetic": False}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(OUT / "atoz"))
    ap.add_argument("--seed", type=int, default=27)
    ap.add_argument("--think", type=float, default=6.0)
    ap.add_argument("--reveal", type=float, default=4.5)
    ap.add_argument("--letters", default="", help="essai rapide, ex. AQX")
    a = ap.parse_args()
    make(Path(a.out), a.seed, a.think, a.reveal, a.letters)
