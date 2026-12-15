"""Longue « Name a Country from A to Z » (16:9) : pour chaque lettre, le spectateur cherche un pays (puis une
capitale) qui commence par cette lettre, puis on révèle toutes les bonnes réponses avec leur drapeau.

Pourquoi (benchmark 13 et 15/12, Recherches.md du coffre) : « Name a COUNTRY from A to Z » fait 3 M / 1,5 M / 1,1 M
vues en 2026 ; progression visible (A → Z) qui retient jusqu'au bout ; lettres pièges (aucun pays en W ou X).
Usage : python -m shortfarm.atoz [--out DIR] [--seed N] [--think 6] [--reveal 5]
"""
from __future__ import annotations

import argparse
import math
import subprocess
import unicodedata
import wave
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from .audio import ding, synth_loop, tick, whoosh
from .config import OUT
from .i18n import country_name
from .quiz import countries
from .render import GREEN, INK, RED, WHITE, ease_out_back, fit_font, flag_img, font, paste_center, shadowed, text_center
from .render169 import LH, LW, background169
from .tts import SR

FPS = 30
LETTERS = [chr(c) for c in range(ord("A"), ord("Z") + 1)]
YELLOW, BLUE = (255, 214, 0), (40, 140, 255)
ROUNDS = [
    {"key": "country", "name": "Countries", "prompt": "Name a COUNTRY that starts with", "accent": YELLOW},
    {"key": "capital", "name": "Capital Cities", "prompt": "Name a CAPITAL CITY that starts with",
     "accent": (90, 200, 255)},
]


def _initial(s: str) -> str:
    return unicodedata.normalize("NFD", s)[0].upper()


def answers(key: str, letter: str) -> list[tuple[str, str, str]]:
    """(texte, code drapeau, sous-titre) des bonnes réponses, les plus connues d'abord."""
    out = []
    for c in countries():  # déjà triés du plus connu au moins connu
        name = country_name(c, "en")
        if key == "country" and _initial(name) == letter:
            out.append((name, c["cca2"], ""))
        elif key == "capital" and c["capital"] and _initial(c["capital"]) == letter:
            out.append((c["capital"], c["cca2"], name))
    return out


# ---------- dessin ----------
def _pill(text: str, f, fill, color=INK, pad=34, h=66) -> Image.Image:
    w = int(f.getlength(text)) + 2 * pad
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, w - 1, h - 1), h // 2, fill=fill)
    text_center(d, (w / 2, h / 2 + 1), text, f, fill=color)
    return im


def _base(r: int, li: int) -> Image.Image:
    """Fond + bandeau + frise A → Z (lettres faites en couleur)."""
    rd = ROUNDS[r]
    im = background169(rd["accent"]).crop((0, 160, LW, 160 + LH)).copy()
    f = font(38, "ExtraBold")
    p = _pill(f"ROUND {r + 1}/{len(ROUNDS)} · {rd['name'].upper()}", f, (*rd["accent"], 255))
    im.alpha_composite(p, (60, 46))
    p2 = _pill(f"LETTER {li + 1}/26", f, (255, 255, 255, 235))
    im.alpha_composite(p2, (60 + _pill(f"ROUND {r + 1}/{len(ROUNDS)} · {rd['name'].upper()}", f, WHITE).width + 20, 46))
    d = ImageDraw.Draw(im)
    gap, rr = 66, 24
    x0 = LW / 2 - 25 * gap / 2
    fl = font(28, "Black")
    for k, L in enumerate(LETTERS):
        x, y = x0 + k * gap, 1022
        if k < li:
            d.ellipse((x - rr, y - rr, x + rr, y + rr), fill=(*rd["accent"], 255))
            text_center(d, (x, y + 1), L, fl, fill=INK)
        elif k == li:
            d.ellipse((x - rr - 5, y - rr - 5, x + rr + 5, y + rr + 5), fill=WHITE)
            text_center(d, (x, y + 1), L, fl, fill=INK)
        else:
            d.ellipse((x - rr, y - rr, x + rr, y + rr), outline=(255, 255, 255, 110), width=3)
            text_center(d, (x, y + 1), L, fl, fill=(255, 255, 255, 150))
    return im


def _letter_disc(letter: str, size: int, accent) -> Image.Image:
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((0, 0, size - 1, size - 1), fill=(*accent, 255), outline=WHITE, width=max(6, size // 40))
    text_center(d, (size / 2, size / 2 + size * 0.02), letter, font(int(size * 0.62), "Black"), fill=INK)
    return shadowed(im)


def think_frame(base: Image.Image, r: int, letter: str, t: float, dur: float) -> Image.Image:
    rd = ROUNDS[r]
    im = base.copy()
    d = ImageDraw.Draw(im)
    text_center(d, (LW / 2, 190), rd["prompt"] + "…", fit_font(rd["prompt"] + "…", LW - 200, 72), stroke=7)
    s = 1.0 + 0.03 * math.sin(t * 5)
    paste_center(im, _letter_disc(letter, 440, rd["accent"]), LW / 2, 540, ease_out_back(t / 0.4) * s)
    # minuteur
    left = max(0.0, 1 - t / dur)
    x0, x1, y = LW / 2 - 420, LW / 2 + 420, 860
    d.rounded_rectangle((x0, y - 14, x1, y + 14), 14, fill=(255, 255, 255, 50))
    col = GREEN if left > 0.5 else (YELLOW if left > 0.25 else RED)
    if left > 0:
        d.rounded_rectangle((x0, y - 14, x0 + (x1 - x0) * left, y + 14), 14, fill=(*col, 255))
    secs = max(1, math.ceil(dur - t))
    d.ellipse((LW / 2 - 46, y - 46, LW / 2 + 46, y + 46), fill=(*col, 255), outline=WHITE, width=5)
    text_center(d, (LW / 2, y + 2), str(secs), font(50, "Black"))
    return im


def reveal_layer(r: int, letter: str) -> Image.Image:
    """Toutes les bonnes réponses (8 au plus, les plus connues) avec drapeau, ou le piège « aucune »."""
    rd = ROUNDS[r]
    lay = Image.new("RGBA", (LW, LH), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    ans = answers(rd["key"], letter)
    disc = _letter_disc(letter, 260, rd["accent"])
    lay.alpha_composite(disc, (210 - disc.width // 2, 520 - disc.height // 2))
    if not ans:
        what = "COUNTRY" if rd["key"] == "country" else "CAPITAL CITY"
        t1 = f"NO {what} STARTS WITH {letter}!"
        text_center(d, (1150, 450), t1, fit_font(t1, 1300, 92), fill=(255, 90, 90), stroke=8)
        text_center(d, (1150, 600), "Did you fall for the trap?", font(64, "Black"), fill=WHITE, stroke=6)
        return lay
    head = f"{len(ans)} correct answer{'s' if len(ans) > 1 else ''}"
    text_center(d, (1150, 175), head, font(56, "Black"), fill=(*rd["accent"], 255), stroke=6)
    shown = ans[:8]
    cols = 1 if len(shown) <= 4 else 2
    rows = math.ceil(len(shown) / cols)
    cw, ch = (1220 if cols == 1 else 640), 150
    x0 = 1150 - (cols * cw + (cols - 1) * 30) / 2
    y0 = 545 - (rows * ch + (rows - 1) * 18) / 2
    for k, (txt, code, sub) in enumerate(shown):
        cx, cy = x0 + (k // rows) * (cw + 30), y0 + (k % rows) * (ch + 18)
        d.rounded_rectangle((cx, cy, cx + cw, cy + ch), 28, fill=(255, 255, 255, 240))
        fl = flag_img(code, 340, 220, radius=18, border=6)
        fl = fl.crop(fl.getbbox())
        fl.thumbnail((172, 116), Image.LANCZOS)
        lay.alpha_composite(fl, (int(cx + 20), int(cy + (ch - fl.height) / 2)))
        tx = cx + 205
        if sub:
            f = fit_font(txt, cw - 235, 54, min_size=28)
            d.text((tx, cy + ch / 2 - 18), txt, font=f, fill=INK, anchor="lm")
            d.text((tx, cy + ch / 2 + 34), sub, font=fit_font(sub, cw - 235, 32, "Bold", min_size=20),
                   fill=(90, 90, 120), anchor="lm")
        else:
            d.text((tx, cy + ch / 2), txt, font=fit_font(txt, cw - 235, 58, min_size=28), fill=INK, anchor="lm")
    if len(ans) > len(shown):
        more = f"+ {len(ans) - len(shown)} more: " + ", ".join(a[0] for a in ans[8:13]) + ("…" if len(ans) > 13 else "")
        text_center(d, (1150, 944), more, fit_font(more, 1300, 36, "Bold", min_size=22), fill=WHITE, stroke=4)
    return lay


def card_frame(lines: list[tuple[str, int, tuple]], t: float, accent=YELLOW) -> Image.Image:
    im = background169(accent).crop((0, 160, LW, 160 + LH)).copy()
    d = ImageDraw.Draw(im)
    y = LH / 2 - sum(s * 1.25 for _, s, _ in lines) / 2
    for k, (txt, size, col) in enumerate(lines):
        f = fit_font(txt, LW - 220, size)
        layer = Image.new("RGBA", (LW, int(size * 1.4)), (0, 0, 0, 0))
        text_center(ImageDraw.Draw(layer), (LW / 2, size * 0.7), txt, f, fill=col, stroke=8)
        paste_center(im, layer, LW / 2, y + size * 0.62, ease_out_back((t - 0.12 * k) / 0.4))
        y += size * 1.25
    return im


# ---------- segments ----------
def _encode(frames, n: int, out: Path):
    p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{LW}x{LH}",
                          "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                          "-pix_fmt", "yuv420p", str(out)], stdin=subprocess.PIPE)
    for k in range(n):
        p.stdin.write(frames(k))
    p.stdin.close()
    p.wait()


def render_letter(job) -> str:
    r, li, think, reveal, out = job
    letter = LETTERS[li]
    base = _base(r, li)
    rev = base.copy()
    rev.alpha_composite(reveal_layer(r, letter))
    rev_static = rev.convert("RGB").tobytes()
    nt, nr = int(think * FPS), int(reveal * FPS)
    cache = {}

    def frame(k):
        if k < nt:
            return think_frame(base, r, letter, k / FPS, think).convert("RGB").tobytes()
        j = k - nt
        if j < 9:  # petite entrée de la révélation
            if j not in cache:
                im = base.copy()
                lay = reveal_layer(r, letter)
                paste_center(im, lay, LW / 2, LH / 2, 0.85 + 0.15 * ease_out_back(j / 9))
                cache[j] = im.convert("RGB").tobytes()
            return cache[j]
        return rev_static

    _encode(frame, nt + nr, Path(out))
    return out


def render_card(job) -> str:
    lines, dur, accent, out = job
    _encode(lambda k: card_frame(lines, k / FPS, accent).convert("RGB").tobytes(), int(dur * FPS), Path(out))
    return out


# ---------- audio ----------
def soundtrack(events: list[tuple[float, str]], total: float, seed: int) -> np.ndarray:
    n = int(total * SR) + SR
    out = np.zeros(n, dtype=np.float32)
    loop = synth_loop(seed)
    music = np.tile(loop, n // len(loop) + 1)[:n] * 0.22
    out += music
    for t, kind in events:
        clip = {"tick": tick(), "tick2": tick(True), "ding": ding(), "whoosh": whoosh()}[kind]
        p = int(t * SR)
        out[p:p + len(clip)] += clip[: max(0, n - p)]
    return np.clip(out, -1, 1)


def _wav(a: np.ndarray, path: Path):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((a * 32767).astype(np.int16).tobytes())


def _ts(s: float) -> str:
    s = int(s)
    return f"{s // 60}:{s % 60:02d}"


def thumbnail(out: Path) -> Path:
    W, H = 1280, 720
    im = Image.new("RGBA", (W, H), (20, 120, 230, 255))
    rays = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    rd = ImageDraw.Draw(rays)
    for k in range(24):
        a0, a1 = k * 15, k * 15 + 7
        pts = [(W / 2, 450)] + [(W / 2 + 1600 * math.cos(math.radians(a)), 450 + 1600 * math.sin(math.radians(a)))
                               for a in (a0, a1)]
        rd.polygon(pts, fill=(255, 255, 255, 26))
    im.alpha_composite(rays)
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, W, 150), fill=(226, 32, 40, 255))
    d.rectangle((0, 150, W, 160), fill=(150, 10, 20, 255))
    f = font(108, "Black")
    a, b = "NAME A ", "COUNTRY"
    x = (W - f.getlength(a + b)) / 2
    d.text((x, 78), a, font=f, fill=WHITE, anchor="lm", stroke_width=6, stroke_fill=(90, 0, 0))
    d.text((x + f.getlength(a), 78), b, font=f, fill=(255, 222, 0), anchor="lm", stroke_width=6, stroke_fill=(90, 0, 0))
    big = font(300, "Black")
    for txt, cx, col in (("A", 290, (255, 222, 0)), ("to", W / 2, WHITE), ("Z", W - 290, (255, 222, 0))):
        ff = big if txt != "to" else font(150, "Black")
        d.text((cx, 450), txt, font=ff, fill=col, anchor="mm", stroke_width=14, stroke_fill=INK)
    for code, cx, ang in (("ar", 290, -8), ("zw", W - 290, 8)):
        fl = flag_img(code.upper(), 190, 120).rotate(ang, resample=Image.BICUBIC, expand=True)
        im.alpha_composite(shadowed(fl), (int(cx - fl.width / 2 - 54), int(615 - fl.height / 2 - 54)))
    im.convert("RGB").save(out, quality=92)
    return out


def make(out_dir: Path, seed: int = 26, think: float = 6.0, reveal: float = 5.0) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    seg = out_dir / "seg"
    seg.mkdir(exist_ok=True)
    jobs, order, events, chapters, t = [], [], [], [], 0.0
    intro = [("NAME A COUNTRY", 120, WHITE), ("FROM A TO Z", 150, YELLOW), ("Can you finish all 26 letters?", 64, WHITE)]
    order.append(("card", ([*intro], 3.5, YELLOW, str(seg / "intro.mp4"))))
    events.append((0.0, "whoosh"))
    t += 3.5
    for r, rd in enumerate(ROUNDS):
        if r:
            lines = [(f"ROUND {r + 1}", 140, WHITE), (rd["name"].upper() + " A TO Z", 110, rd["accent"]),
                     ("Harder! Ready?", 64, WHITE)]
            order.append(("card", (lines, 3.5, rd["accent"], str(seg / f"round{r}.mp4"))))
            events.append((t, "whoosh"))
            t += 3.5
        chapters.append((0.0 if not r else t, f"Round {r + 1}: {rd['name']} A to M"))
        for li in range(26):
            if li == 13:
                chapters.append((t, f"Round {r + 1}: {rd['name']} N to Z"))
            order.append(("letter", (r, li, think, reveal, str(seg / f"r{r}_{li:02d}.mp4"))))
            events.append((t, "whoosh"))
            for s in range(int(think)):
                events.append((t + s, "tick2" if s >= think - 3 else "tick"))
            events.append((t + think, "ding"))
            t += think + reveal
    outro = [("HOW MANY LETTERS", 110, WHITE), ("DID YOU GET?", 130, YELLOW), ("Comment your score! Subscribe for more", 56, WHITE)]
    order.append(("card", (outro, 6.0, YELLOW, str(seg / "outro.mp4"))))
    events.append((t, "whoosh"))
    t += 6.0
    with ProcessPoolExecutor() as ex:
        futs = [ex.submit(render_letter if k == "letter" else render_card, j) for k, j in order]
        parts = [f.result() for f in futs]
    lst = out_dir / "list.txt"
    lst.write_text("".join(f"file '{Path(p).resolve()}'\n" for p in parts))
    silent = out_dir / "video_silent.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
                    str(silent)], check=True)
    wav = out_dir / "audio.wav"
    _wav(soundtrack(events, t, seed), wav)
    video = out_dir / "atoz.mp4"
    from .qc import loudness

    gain = -14.0 - (loudness(wav) or -14.0)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(silent), "-i", str(wav), "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-af", f"volume={gain:.2f}dB,alimiter=limit=0.89:level=disabled", "-c:a", "aac", "-b:a", "192k", "-ar",
                    "48000", "-shortest", "-movflags", "+faststart", str(video)], check=True)
    thumbnail(out_dir / "thumb.jpg")
    title = "Name a Country from A to Z 🌍 | Countries & Capitals Alphabet Quiz"
    desc = ("Can you name a country for every letter from A to Z? Then a capital city for every letter! "
            "You have 6 seconds per letter. Watch out for the trap letters 😏 Comment how many letters you got 👇\n\n"
            + "\n".join(f"{_ts(s)} {n}" for s, n in chapters)
            + "\n\nSubscribe for a new geography quiz every day!\n\n"
              "Data: Natural Earth (public domain), mledoze/countries (ODbL), public-domain flags.\n\n"
              "#geographyquiz #countries #quiz #atoz")
    (out_dir / "youtube.txt").write_text(f"TITLE\n{title}\n\nDESCRIPTION\n{desc}\n\nTAGS\n"
                                         "name a country a to z, country alphabet quiz, geography quiz, countries quiz, "
                                         "capital cities quiz, a to z challenge, guess the country, flag quiz, trivia, "
                                         "general knowledge\n", encoding="utf-8")
    print(f"[atoz] {video} ({t / 60:.1f} min)")
    return {"path": video, "duration": t, "title": title, "description": desc}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(OUT / "atoz"))
    ap.add_argument("--seed", type=int, default=26)
    ap.add_argument("--think", type=float, default=6.0)
    ap.add_argument("--reveal", type=float, default=5.0)
    a = ap.parse_args()
    make(Path(a.out), a.seed, a.think, a.reveal)
