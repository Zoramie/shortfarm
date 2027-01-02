"""Longue « Guess the Country by Emoji » (16:9) : 60 énigmes en 4 niveaux (Easy → Impossible).

Pourquoi (analyse large des quiz longs du 16/12, Recherches.md du coffre) : en 2026 le quiz emoji est le format
de quiz long le plus vu hors personnalités (« Guess the Word by Emojis » 7,2 M / 5,2 M / 3,8 M, « Guess the Country
by Emoji » 12,9 M chez Guessr) ; on le marie à notre niche géo. Easy/Medium = 3 emojis-symboles du pays,
Hard/Impossible = rébus (« J + 🍳 » = Japan, « 🙅 + 🛣️ » = Norway). Énigmes écrites à la main dans
data/emoji_countries.json ; emojis Noto Color Emoji (police système, licence OFL).
Usage : python -m shortfarm.emojiquiz [--out DIR]
"""
from __future__ import annotations

import argparse
import json
import math
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .atoz import FPS, YELLOW, _encode, _pill, _ts, _wav, card_frame, soundtrack
from .config import DATA, OUT
from .render import (GREEN, INK, RED, TIER_COLOR, WHITE, ease_out_back, fit_font, flag_img, font, paste_center,
                     shadowed, text_center)
from .render169 import LH, LW, background169

EMOJI_FONT = "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"
LEVELS = ["easy", "medium", "hard", "impossible"]
THINK = {"easy": 7.0, "medium": 8.0, "hard": 9.0, "impossible": 10.0}
REVEAL = 4.0
ACCENT = (255, 196, 0)


def puzzles() -> list[dict]:
    return json.loads((DATA / "emoji_countries.json").read_text(encoding="utf-8"))["puzzles"]


@lru_cache(maxsize=256)
def emoji_img(e: str, size: int) -> Image.Image:
    f = ImageFont.truetype(EMOJI_FONT, 109)
    im = Image.new("RGBA", (220, 160), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((10, 10), e, font=f, embedded_color=True)
    im = im.crop(im.getbbox())
    s = size / max(im.size)
    return im.resize((max(1, int(im.width * s)), max(1, int(im.height * s))), Image.LANCZOS)


def clue_strip(tokens: list[str], size: int) -> Image.Image:
    """Les emojis, lettres (tuiles blanches) et « + » côte à côte."""
    parts = []
    for t in tokens:
        if t == "+":
            im = Image.new("RGBA", (int(size * 0.5), size), (0, 0, 0, 0))
            text_center(ImageDraw.Draw(im), (im.width / 2, size / 2), "+", font(int(size * 0.6), "Black"), stroke=8)
        elif t.startswith("T:"):
            txt = t[2:]
            f = font(int(size * 0.62), "Black")
            w = max(int(size * 0.8), int(f.getlength(txt)) + int(size * 0.3))
            im = Image.new("RGBA", (w, int(size * 0.9)), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            d.rounded_rectangle((0, 0, w - 1, im.height - 1), int(size * 0.14), fill=WHITE)
            text_center(d, (w / 2, im.height / 2 + 2), txt, f, fill=INK)
            im = shadowed(im, radius=10, offset=6)
        else:
            im = emoji_img(t, size)
        parts.append(im)
    gap = int(size * 0.18)
    W = sum(p.width for p in parts) + gap * (len(parts) - 1)
    H = max(p.height for p in parts)
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    x = 0
    for p in parts:
        out.alpha_composite(p, (x, (H - p.height) // 2))
        x += p.width + gap
    return out


def _base(q: dict, i: int, n: int) -> Image.Image:
    lvl = q["level"]
    im = background169(ACCENT).crop((0, 160, LW, 160 + LH)).copy()
    f = font(38, "ExtraBold")
    li = LEVELS.index(lvl)
    a = _pill(f"LEVEL {li + 1}/4 · {lvl.upper()}", f, (*TIER_COLOR[lvl], 255), color=WHITE)
    im.alpha_composite(a, (60, 46))
    b = _pill(f"QUESTION {i + 1}/{n}", f, (255, 255, 255, 235))
    im.alpha_composite(b, (60 + a.width + 20, 46))
    d = ImageDraw.Draw(im)
    # barre de progression sur toute la vidéo, découpée en 4 niveaux
    x0, x1, y = 160, LW - 160, 1030
    d.rounded_rectangle((x0, y - 9, x1, y + 9), 9, fill=(255, 255, 255, 45))
    d.rounded_rectangle((x0, y - 9, x0 + (x1 - x0) * i / n, y + 9), 9, fill=(*TIER_COLOR[lvl], 255))
    for k in range(1, 4):
        xx = x0 + (x1 - x0) * k / 4
        d.line((xx, y - 16, xx, y + 16), fill=WHITE, width=4)
    return im


def think_frame(base, q, t, dur) -> Image.Image:
    im = base.copy()
    d = ImageDraw.Draw(im)
    text_center(d, (LW / 2, 200), "Guess the COUNTRY!", font(78, "Black"), stroke=7)
    strip = clue_strip(q["clue"], 250 if len(q["clue"]) <= 3 else 210)
    s = min(1.0, (LW - 200) / strip.width)
    paste_center(im, shadowed(strip, radius=14, offset=8), LW / 2, 530,
                 s * ease_out_back(t / 0.4) * (1 + 0.025 * math.sin(t * 4)))
    left = max(0.0, 1 - t / dur)
    x0, x1, y = LW / 2 - 420, LW / 2 + 420, 860
    d.rounded_rectangle((x0, y - 14, x1, y + 14), 14, fill=(255, 255, 255, 50))
    col = GREEN if left > 0.5 else (YELLOW if left > 0.25 else RED)
    if left > 0:
        d.rounded_rectangle((x0, y - 14, x0 + (x1 - x0) * left, y + 14), 14, fill=(*col, 255))
    d.ellipse((LW / 2 - 46, y - 46, LW / 2 + 46, y + 46), fill=(*col, 255), outline=WHITE, width=5)
    text_center(d, (LW / 2, y + 2), str(max(1, math.ceil(dur - t))), font(50, "Black"))
    return im


def reveal_layer(q) -> Image.Image:
    lay = Image.new("RGBA", (LW, LH), (0, 0, 0, 0))
    strip = clue_strip(q["clue"], 150)
    paste_center(lay, strip, LW / 2, 240, min(1.0, 1400 / strip.width))
    card = Image.new("RGBA", (1180, 420), (0, 0, 0, 0))
    d = ImageDraw.Draw(card)
    d.rounded_rectangle((0, 0, 1179, 419), 48, fill=(255, 255, 255, 245), outline=(*GREEN, 255), width=10)
    fl = flag_img(q["code"], 520, 340)
    fl = fl.crop(fl.getbbox())
    fl.thumbnail((380, 250), Image.LANCZOS)
    card.alpha_composite(fl, (60, (420 - fl.height) // 2))
    tx = 500
    d.text((tx, 175 if q["why"] else 210), q["answer"], font=fit_font(q["answer"], 640, 110), fill=INK, anchor="lm")
    if q["why"]:
        d.text((tx, 285), q["why"], font=fit_font(q["why"], 640, 54, "Bold", min_size=28), fill=(70, 70, 110),
               anchor="lm")
    paste_center(lay, shadowed(card), LW / 2, 640)
    return lay


def render_q(job) -> str:
    q, i, n, out = job
    think = THINK[q["level"]]
    base = _base(q, i, n)
    lay = reveal_layer(q)
    rev = base.copy()
    rev.alpha_composite(lay)
    rev_b = rev.convert("RGB").tobytes()
    nt, nr = int(think * FPS), int(REVEAL * FPS)
    cache = {}

    def frame(k):
        if k < nt:
            return think_frame(base, q, k / FPS, think).convert("RGB").tobytes()
        j = k - nt
        if j < 10:
            if j not in cache:
                im = base.copy()
                paste_center(im, lay, LW / 2, LH / 2, 0.8 + 0.2 * ease_out_back(j / 10))
                cache[j] = im.convert("RGB").tobytes()
            return cache[j]
        return rev_b

    _encode(frame, nt + nr, Path(out))
    return out


def render_card(job) -> str:
    lines, dur, accent, out = job
    _encode(lambda k: card_frame(lines, k / FPS, accent).convert("RGB").tobytes(), int(dur * FPS), Path(out))
    return out


def thumbnail(out: Path) -> Path:
    W, H = 1280, 720
    im = Image.new("RGBA", (W, H), (20, 120, 230, 255))
    rays = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    rd = ImageDraw.Draw(rays)
    for k in range(24):
        pts = [(W / 2, 440)] + [(W / 2 + 1600 * math.cos(math.radians(a)), 440 + 1600 * math.sin(math.radians(a)))
                               for a in (k * 15, k * 15 + 7)]
        rd.polygon(pts, fill=(255, 255, 255, 26))
    im.alpha_composite(rays)
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, W, 150), fill=(226, 32, 40, 255))
    d.rectangle((0, 150, W, 160), fill=(150, 10, 20, 255))
    f = font(104, "Black")
    a, b = "GUESS THE ", "COUNTRY"
    x = (W - f.getlength(a + b)) / 2
    d.text((x, 78), a, font=f, fill=WHITE, anchor="lm", stroke_width=6, stroke_fill=(90, 0, 0))
    d.text((x + f.getlength(a), 78), b, font=f, fill=(255, 222, 0), anchor="lm", stroke_width=6, stroke_fill=(90, 0, 0))
    strip = clue_strip(["🧊", "+", "🏝️"], 270)
    q = Image.new("RGBA", (170, 270), (0, 0, 0, 0))
    text_center(ImageDraw.Draw(q), (85, 135), "= ?", font(130, "Black"), fill=(255, 222, 0), stroke=10)
    row = Image.new("RGBA", (strip.width + 60 + 330, 290), (0, 0, 0, 0))
    row.alpha_composite(strip, (0, (290 - strip.height) // 2))
    eq = Image.new("RGBA", (330, 290), (0, 0, 0, 0))
    text_center(ImageDraw.Draw(eq), (165, 145), "= ?", font(150, "Black"), fill=(255, 222, 0), stroke=12)
    row.alpha_composite(eq, (strip.width + 60, 0))
    paste_center(im, shadowed(row), W / 2, 445, min(1.0, (W - 80) / row.width))
    d = ImageDraw.Draw(im)
    f2 = font(50, "Black")
    x = (W - (f2.getlength("EASY") + f2.getlength("IMPOSSIBLE") + 44 * 2 + 70)) / 2
    for lab, tr in (("EASY", "easy"), ("→", None), ("IMPOSSIBLE", "impossible")):
        w = f2.getlength(lab)
        if tr:
            d.rounded_rectangle((x, 640, x + w + 44, 702), 28, fill=(*TIER_COLOR[tr], 255), outline=WHITE, width=4)
            d.text((x + 22 + w / 2, 672), lab, font=f2, fill=WHITE, anchor="mm")
            x += w + 44 + 10
        else:
            d.text((x + 25, 670), lab, font=f2, fill=WHITE, anchor="mm", stroke_width=4, stroke_fill=INK)
            x += 60
    im.convert("RGB").save(out, quality=92)
    return out


def make(out_dir: Path, seed: int = 7) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    seg = out_dir / "seg"
    seg.mkdir(exist_ok=True)
    qs = puzzles()
    n = len(qs)
    order, events, chapters, t = [], [], [], 0.0
    intro = [("GUESS THE COUNTRY", 120, WHITE), ("BY EMOJI", 150, YELLOW), ("60 puzzles · Easy → Impossible", 64, WHITE)]
    order.append(("card", (intro, 3.5, ACCENT, str(seg / "intro.mp4"))))
    events.append((0.0, "whoosh"))
    t += 3.5
    lvl_prev = None
    for i, q in enumerate(qs):
        if q["level"] != lvl_prev:
            li = LEVELS.index(q["level"])
            if li:
                sub = {"medium": "Getting harder…", "hard": "Now it's wordplay! Say the emojis out loud",
                       "impossible": "Only geniuses get these"}[q["level"]]
                lines = [(f"LEVEL {li + 1}", 140, WHITE), (q["level"].upper(), 130, TIER_COLOR[q["level"]]),
                         (sub, 60, WHITE)]
                order.append(("card", (lines, 3.5, TIER_COLOR[q["level"]], str(seg / f"lvl{li}.mp4"))))
                events.append((t, "whoosh"))
                t += 3.5
            chapters.append((0.0 if not chapters else t, f"Level {li + 1}: {q['level'].capitalize()}"))
            lvl_prev = q["level"]
        think = THINK[q["level"]]
        order.append(("q", (q, i, n, str(seg / f"q{i:02d}.mp4"))))
        events.append((t, "whoosh"))
        for s in range(int(think)):
            events.append((t + s, "tick2" if s >= think - 3 else "tick"))
        events.append((t + think, "ding"))
        t += think + REVEAL
    outro = [("HOW MANY DID", 120, WHITE), ("YOU GET?", 150, YELLOW), ("Comment your score! Subscribe for more", 56, WHITE)]
    order.append(("card", (outro, 6.0, ACCENT, str(seg / "outro.mp4"))))
    events.append((t, "whoosh"))
    t += 6.0
    with ProcessPoolExecutor() as ex:
        futs = [ex.submit(render_q if k == "q" else render_card, j) for k, j in order]
        parts = [f.result() for f in futs]
    import subprocess

    from .qc import loudness

    lst = out_dir / "list.txt"
    lst.write_text("".join(f"file '{Path(p).resolve()}'\n" for p in parts))
    silent = out_dir / "video_silent.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
                    str(silent)], check=True)
    wav = out_dir / "audio.wav"
    _wav(soundtrack(events, t, seed), wav)
    gain = -14.0 - (loudness(wav) or -14.0) + 3.5  # le limiteur mange ~3,5 dB sur ces pistes (mesuré le 15/12)
    video = out_dir / "emoji.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(silent), "-i", str(wav), "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-af", f"volume={gain:.2f}dB,alimiter=limit=0.89:level=disabled", "-c:a", "aac",
                    "-b:a", "192k", "-ar", "48000", "-shortest", "-movflags", "+faststart", str(video)], check=True)
    thumbnail(out_dir / "thumb.jpg")
    title = "Guess the Country by Emoji 🌍🤔 | 60 Puzzles: Easy, Medium, Hard, Impossible"
    desc = ("Can you guess the country from the emojis? 60 emoji puzzles in 4 levels, from easy to impossible. "
            "Levels 3 and 4 are wordplay: ice + island = Iceland! Comment your score 👇\n\n"
            + "\n".join(f"{_ts(s)} {nm}" for s, nm in chapters)
            + "\n\nSubscribe for a new geography quiz every day!\n\n"
              "Emoji: Noto Color Emoji (Google, SIL Open Font License). Flags: public domain.\n\n"
              "#emojiquiz #geographyquiz #guessthecountry #quiz")
    (out_dir / "youtube.txt").write_text(f"TITLE\n{title}\n\nDESCRIPTION\n{desc}\n\nTAGS\n"
                                         "guess the country by emoji, emoji quiz, emoji challenge, guess the emoji, "
                                         "geography quiz, country quiz, emoji puzzle, brain teaser, quiz, trivia, "
                                         "easy medium hard impossible\n", encoding="utf-8")
    print(f"[emoji] {video} ({t / 60:.1f} min)")
    return {"path": video, "duration": t, "title": title, "description": desc}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(OUT / "emoji"))
    a = ap.parse_args()
    make(Path(a.out))
