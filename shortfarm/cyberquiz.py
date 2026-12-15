"""Longue « Cyberpunk Quiz » (16:9, anglais) : 60 questions en 4 niveaux Easy → Impossible.

Niveaux 1-2 : deviner un film / jeu / série / anime cyberpunk à partir d'emojis (réponse ouverte, 6 s).
Niveaux 3-4 : culture Cyberpunk 2077, Edgerunners et classiques du genre en QCM A/B/C/D (10 s).
Visuels 100 % générés par le code (ville néon, grille, emojis Noto sous licence OFL) : aucune image de jeu ni affiche.

Pourquoi (benchmark du 15/12, Recherches.md du coffre) : les quiz « fan » Cyberpunk 2077 en texte seul plafonnent à
1-30 k vues ; les gros succès pop culture / gaming sont « Guess the … by Emoji » (9 M) et « Easy → Impossible » à
nombre rond. On combine les deux et on élargit au genre (Matrix, Blade Runner, Akira…) pour toucher plus de monde.
Usage : python -m shortfarm.cyberquiz [--out DIR] [--intro clip.mp4] [--outro clip.mp4] [--preview]
Intro/outro de Maya (ElevenLabs, voix WwCnx4CdUkpmrh5ic6qJ + heygen-avatar6-turbo) : project-files
shortfarm/longues/cyberpunk/maya/ (trop lourds pour le dépôt).
"""
from __future__ import annotations

import argparse
import math
import random
import subprocess
import wave
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .audio import ding, synth_loop, tick, whoosh
from .config import OUT
from .render import ease_out_back, fit_font, font, paste_center, text_center, wrap
from .tts import SR

LW, LH, FPS = 1920, 1080, 30
EMOJI_FONT = "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"
WHITE, INK = (255, 255, 255), (8, 4, 20)
CYAN, MAGENTA, YELLOW, RED, GREEN = (0, 235, 255), (255, 46, 200), (255, 226, 0), (255, 56, 86), (60, 255, 150)

# ---------- questions (vérifiées le 15/12/2026, voir Recherches.md du coffre) ----------
# (emojis, catégorie affichée, réponse, sous-titre de la révélation)
EASY = [
    ("💊 🕶️ 💻 🐇", "MOVIE", "The Matrix", "Movie · 1999"),
    ("👁️ 🤖", "MOVIE", "I, Robot", "Movie · 2004  (Eye + Robot)"),
    ("⌚ 🐶", "VIDEO GAME", "Watch Dogs", "Video game · 2014"),
    ("🤖 🕶️ 🏍️ ⏳", "MOVIE", "The Terminator", "Movie · 1984"),
    ("👻 🐚", "ANIME", "Ghost in the Shell", "Anime film · 1995"),
    ("🌃 🦾 🎸 🔥", "VIDEO GAME", "Cyberpunk 2077", "Video game · 2020"),
    ("💻 🏍️ 💡 🥏", "MOVIE", "Tron", "Movie · 1982"),
    ("🎮 🥽 🥚 🏁", "MOVIE", "Ready Player One", "Movie · 2018"),
    ("🤖 👮 🏙️", "MOVIE", "RoboCop", "Movie · 1987"),
    ("🗡️ 🏃 🦄 🌧️", "MOVIE", "Blade Runner", "Movie · 1982"),
    ("⬛ 🪞 📱", "TV SERIES", "Black Mirror", "TV series · 2011"),
    ("🧠 💾 🔴 🪐", "MOVIE", "Total Recall", "Movie · 1990  (memories of Mars)"),
    ("🏍️ 🔴 💥 🏙️", "ANIME", "Akira", "Anime film · 1988"),
    ("👧 🦾 ⚔️ 👼", "MOVIE", "Alita: Battle Angel", "Movie · 2019"),
    ("🔮 👁️ 👮 🚔", "MOVIE", "Minority Report", "Movie · 2002  (crimes stopped before they happen)"),
]
MEDIUM = [
    ("👻 🗽", "GAME EXPANSION", "Phantom Liberty", "Cyberpunk 2077 expansion · 2023"),
    ("⬅️ 🌍 🤠 🤖", "TV SERIES", "Westworld", "TV series · 2016  (West + World)"),
    ("5️⃣ 🔥 💧 💨 🌍", "MOVIE", "The Fifth Element", "Movie · 1997"),
    ("❤️ 💀 🤖", "TV SERIES", "Love, Death & Robots", "TV series · 2019"),
    ("🪞 🔪 🏃‍♀️ 🏙️", "VIDEO GAME", "Mirror's Edge", "Video game · 2008"),
    ("🤖 ➡️ 🧑 🚗 🏭", "VIDEO GAME", "Detroit: Become Human", "Video game · 2018  (androids in Motor City)"),
    ("2️⃣ 🤖 ⚖️ 📅", "MOVIE", "Terminator 2: Judgment Day", "Movie · 1991"),
    ("👨 📱 ❤️ 🗣️", "MOVIE", "Her", "Movie · 2013  (in love with an AI)"),
    ("👩‍💻 👨‍💻 🛼 💾", "MOVIE", "Hackers", "Movie · 1995"),
    ("🤖 👩 🔒 🧪", "MOVIE", "Ex Machina", "Movie · 2014"),
    ("🌍 😷 ➡️ 🛰️ 💎", "MOVIE", "Elysium", "Movie · 2013  (the rich live on a space station)"),
    ("⚖️ 👮 🏢 💊", "MOVIE", "Dredd", "Movie · 2012"),
    ("👨 🧠 💾 🐬", "MOVIE", "Johnny Mnemonic", "Movie · 1995  (data stored in his brain)"),
    ("🎩 🤖 💻 🎭", "TV SERIES", "Mr. Robot", "TV series · 2015"),
    ("🧠 💾 🔄 🧍", "TV SERIES", "Altered Carbon", "TV series · 2018  (minds swapped between bodies)"),
]
# (question, bonne réponse, [3 mauvaises], petite anecdote de révélation)
HARD = [
    ("In Cyberpunk 2077, what is the name of the city?", "Night City",
     ["Neo-Tokyo", "Mega-City One", "Los Santos"], "Night City is set in the Free State of Northern California."),
    ("Who plays Johnny Silverhand in Cyberpunk 2077?", "Keanu Reeves",
     ["Tom Hardy", "Ryan Gosling", "Idris Elba"], "Keanu also starred in Johnny Mnemonic (1995)."),
    ("Which studio developed Cyberpunk 2077?", "CD Projekt Red",
     ["Rockstar Games", "Bethesda", "Ubisoft"], "The same Polish studio made The Witcher 3."),
    ("What is the name of Johnny Silverhand's rock band?", "Samurai",
     ["Ronin", "Shogun", "Katana"], "Samurai's songs play on the radio all over Night City."),
    ("Which megacorporation's tower did Johnny blow up with a nuke?", "Arasaka",
     ["Militech", "Biotechnica", "Kang Tao"], "Arasaka Tower stands again in Night City by 2077."),
    ("What is the name of the chip that holds Johnny inside V's head?", "The Relic",
     ["The Shard", "The Core", "The Engram"], "The Relic slowly overwrites V's mind with Johnny's."),
    ("Who is V's best friend in the prologue of Cyberpunk 2077?", "Jackie Welles",
     ["Panam Palmer", "Judy Alvarez", "Goro Takemura"], "Jackie dreams of making it to the big leagues."),
    ("Who created the Cyberpunk tabletop role-playing game?", "Mike Pondsmith",
     ["Gary Gygax", "William Gibson", "Philip K. Dick"], "The first edition came out in 1988."),
    ("Who wrote the 1984 novel \"Neuromancer\"?", "William Gibson",
     ["Philip K. Dick", "Isaac Asimov", "Neal Stephenson"], "It won the Hugo, the Nebula and the Philip K. Dick Award."),
    ("Blade Runner is based on which Philip K. Dick novel?", "Do Androids Dream of Electric Sheep?",
     ["Ubik", "A Scanner Darkly", "The Man in the High Castle"], "The novel was published in 1968."),
    ("In Blade Runner, what are the artificial humans called?", "Replicants",
     ["Synths", "Hosts", "Cylons"], "Hosts are from Westworld, Cylons from Battlestar Galactica."),
    ("In which year is the original Blade Runner (1982) set?", "2019",
     ["2049", "2077", "1999"], "Akira (1988) is set in 2019 too!"),
    ("Which studio animated Cyberpunk: Edgerunners (2022)?", "Studio Trigger",
     ["Studio Ghibli", "MAPPA", "Madhouse"], "Trigger is also behind Kill la Kill."),
    ("What is the name of the main character of Cyberpunk: Edgerunners?", "David Martinez",
     ["Jackie Welles", "Viktor Vektor", "Adam Smasher"], "His jacket can be found in Cyberpunk 2077."),
    ("Who plays Solomon Reed in Phantom Liberty?", "Idris Elba",
     ["Keanu Reeves", "Michael B. Jordan", "John Boyega"], "Reed is an FIA sleeper agent."),
]
IMPOSSIBLE = [
    ("Which Arasaka cyborg killed Johnny Silverhand in 2023?", "Adam Smasher",
     ["Goro Takemura", "Dexter DeShawn", "Royce"], "Smasher is more machine than man."),
    ("In 2077, who kills Saburo Arasaka in front of V?", "Yorinobu Arasaka",
     ["Hanako Arasaka", "Goro Takemura", "Adam Smasher"], "Yorinobu is Saburo's own son."),
    ("In which year did Johnny Silverhand nuke Arasaka Tower?", "2023",
     ["2013", "2020", "2045"], "54 years before the game."),
    ("In Cyberpunk 2077, what is the AI that runs a taxi company?", "Delamain",
     ["SHODAN", "Skynet", "HAL 9000"], "SHODAN, Skynet and HAL are AIs from System Shock, Terminator and 2001."),
    ("Which netrunner was forced by Arasaka to create Soulkiller?", "Alt Cunningham",
     ["Rache Bartmoss", "Spider Murphy", "Lucy"], "Alt was Johnny Silverhand's girlfriend."),
    ("In which Night City district is Phantom Liberty set?", "Dogtown",
     ["Kabuki", "Japantown", "Heywood"], "Dogtown is a walled-off part of Pacifica."),
    ("Which tabletop edition is set 57 years before the game?", "Cyberpunk 2020",
     ["Cyberpunk RED", "Cyberpunk 2013", "Cyberpunk V3.0"], "2077 - 57 = 2020. Cyberpunk RED is set in 2045."),
    ("Which megabuilding is V's apartment in?", "Megabuilding H10",
     ["Megabuilding H8", "Megabuilding H4", "Megabuilding H11"], "H10 is in Little China, Watson."),
    ("Who first used the word \"cyberpunk\", in a short story?", "Bruce Bethke",
     ["William Gibson", "Bruce Sterling", "Philip K. Dick"], "His story \"Cyberpunk\" was published in 1983."),
    ("Which word did William Gibson coin before Neuromancer?", "Cyberspace",
     ["Metaverse", "Internet", "Avatar"], "First used in his 1982 story \"Burning Chrome\"."),
    ("Which 1992 novel gave us the word \"metaverse\"?", "Snow Crash",
     ["Neuromancer", "Ready Player One", "Altered Carbon"], "Written by Neal Stephenson."),
    ("Who directed the anime Ghost in the Shell (1995)?", "Mamoru Oshii",
     ["Katsuhiro Otomo", "Hayao Miyazaki", "Satoshi Kon"], "Otomo directed Akira."),
    ("What is the Major's full name in Ghost in the Shell?", "Motoko Kusanagi",
     ["Rei Ayanami", "Makoto Niijima", "Motoko Aramaki"], "She leads the cyber unit Section 9."),
    ("In The Matrix, what is the name of Morpheus's ship?", "Nebuchadnezzar",
     ["Logos", "Mjolnir", "Zion"], "Logos and Mjolnir are other ships; Zion is the last human city."),
    ("In Blade Runner, which test exposes replicants?", "Voight-Kampff",
     ["Turing", "Rorschach", "Baxter-Holt"], "It measures emotional reactions through the eyes."),
]
LEVELS = [
    {"name": "EASY", "accent": CYAN, "kind": "emoji", "qs": EASY, "think": 6.0, "reveal": 3.0,
     "card": "Guess the movie, game or show from the emojis"},
    {"name": "MEDIUM", "accent": YELLOW, "kind": "emoji", "qs": MEDIUM, "think": 6.0, "reveal": 3.0,
     "card": "Harder emojis. Still with us?"},
    {"name": "HARD", "accent": MAGENTA, "kind": "mcq", "qs": HARD, "think": 10.0, "reveal": 4.0,
     "card": "Trivia time: Cyberpunk 2077 & classics"},
    {"name": "IMPOSSIBLE", "accent": RED, "kind": "mcq", "qs": IMPOSSIBLE, "think": 10.0, "reveal": 4.0,
     "card": "Only true netrunners survive this"},
]
TOTAL_Q = sum(len(lv["qs"]) for lv in LEVELS)


# ---------- dessin néon ----------
@lru_cache(maxsize=8)
def city_bg(accent: tuple, w: int = LW, h: int = LH) -> Image.Image:
    """Ville néon générée : dégradé, soleil rayé, immeubles aux fenêtres allumées, grille au sol, scanlines."""
    rnd = random.Random(2077)
    hor = int(h * 0.70)
    y = np.linspace(0, 1, h, dtype=np.float32)[:, None]
    top, mid = np.array([10, 3, 30], np.float32), np.array([70, 14, 92], np.float32)
    col = top + (mid - top) * np.clip(y / (hor / h), 0, 1) ** 1.6
    col = np.where(y > hor / h, np.array([12, 4, 28], np.float32), col)
    arr = np.broadcast_to(col[:, None, :], (h, w, 3)).astype(np.uint8)
    im = Image.fromarray(arr.copy()).convert("RGBA")
    # halo magenta sur l'horizon (derrière la ville)
    cx = w // 2
    yy = np.arange(h, dtype=np.float32)[:, None]
    xx = np.arange(w, dtype=np.float32)[None, :]
    g = np.exp(-(((yy - hor) / (h * 0.16)) ** 2) - (((xx - cx) / (w * 0.45)) ** 2)) * (yy <= hor)
    ga = np.zeros((h, w, 4), np.uint8)
    ga[..., 0], ga[..., 1], ga[..., 2] = 255, 50, 170
    ga[..., 3] = (g * 150).astype(np.uint8)
    im.alpha_composite(Image.fromarray(ga, "RGBA"))
    # immeubles
    city = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cd = ImageDraw.Draw(city)
    for layer, (shade, hmin, hmax) in enumerate((((26, 10, 52), 0.18, 0.42), ((14, 6, 30), 0.10, 0.30))):
        x = -20
        while x < w:
            bw = rnd.randint(int(w * 0.035), int(w * 0.08))
            bh = int(h * rnd.uniform(hmin, hmax))
            cd.rectangle((x, hor - bh, x + bw, hor), fill=(*shade, 255))
            if layer == 1:
                for wy in range(hor - bh + 14, hor - 8, 16):
                    for wx in range(x + 8, x + bw - 8, 14):
                        if rnd.random() < 0.22:
                            wc = rnd.choice([CYAN, MAGENTA, YELLOW, (255, 255, 255)])
                            cd.rectangle((wx, wy, wx + 6, wy + 8), fill=(*wc, rnd.randint(120, 230)))
                if rnd.random() < 0.3:
                    cd.rectangle((x + 4, hor - bh - 3, x + bw - 4, hor - bh), fill=(*accent, 255))
            x += bw + rnd.randint(0, 10)
    im.alpha_composite(city)
    # grille au sol (avec halo)
    grid = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grid)
    for k in range(-22, 23):
        gd.line((cx + k * 40, hor, cx + k * 260, h), fill=(*accent, 200), width=3)
    for k in range(1, 14):
        yy = hor + (h - hor) * (k / 13) ** 2.2
        gd.line((0, yy, w, yy), fill=(*accent, 200), width=3)
    gd.line((0, hor, w, hor), fill=(*accent, 255), width=4)
    glow = grid.resize((w // 4, h // 4)).filter(ImageFilter.GaussianBlur(4)).resize((w, h))
    im.alpha_composite(glow)
    im.alpha_composite(grid)
    # voile sombre pour la lisibilité + scanlines
    veil = Image.new("RGBA", (w, h), (6, 2, 18, 90))
    im.alpha_composite(veil)
    sl = np.zeros((h, w, 4), np.uint8)
    sl[::4, :, 3] = 38
    im.alpha_composite(Image.fromarray(sl, "RGBA"))
    return im


def neon_text(text: str, f: ImageFont.FreeTypeFont, color: tuple, glow: int = 14) -> Image.Image:
    """Texte néon : halo flou de la couleur + cœur clair avec contour coloré."""
    pad = glow * 3
    tw = int(f.getlength(text)) + 2 * pad
    asc, desc = f.getmetrics()
    th = asc + desc + 2 * pad
    lay = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    d.text((tw / 2, th / 2), text, font=f, fill=(*color, 255), anchor="mm", stroke_width=max(2, glow // 3),
           stroke_fill=(*color, 255))
    halo = lay.filter(ImageFilter.GaussianBlur(glow))
    out = Image.new("RGBA", lay.size, (0, 0, 0, 0))
    out.alpha_composite(halo)
    out.alpha_composite(halo)
    core = tuple(int(255 * 0.75 + c * 0.25) for c in color)
    ImageDraw.Draw(out).text((tw / 2, th / 2), text, font=f, fill=(*core, 255), anchor="mm",
                             stroke_width=max(2, glow // 4), stroke_fill=(*color, 255))
    return out


@lru_cache(maxsize=4)
def _efont(size: int = 109) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(EMOJI_FONT, size)


def emoji_row(seq: str, height: int, gap: int = 46) -> Image.Image:
    """Emojis couleur (Noto, rendus à 109 px puis mis à l'échelle)."""
    tiles = []
    for e in seq.split():
        f = _efont()
        w = int(f.getlength(e)) + 20
        t = Image.new("RGBA", (w, 140), (0, 0, 0, 0))
        ImageDraw.Draw(t).text((10, 8), e, font=f, embedded_color=True)
        t = t.crop(t.getbbox())
        s = height / t.height
        tiles.append(t.resize((max(1, int(t.width * s)), height), Image.LANCZOS))
    W = sum(t.width for t in tiles) + gap * (len(tiles) - 1)
    row = Image.new("RGBA", (W, height), (0, 0, 0, 0))
    x = 0
    for t in tiles:
        row.alpha_composite(t, (x, 0))
        x += t.width + gap
    return row


def panel(w: int, h: int, accent: tuple, fill=(10, 4, 28, 200), r: int = 34, width: int = 5) -> Image.Image:
    pad = 30
    im = Image.new("RGBA", (w + 2 * pad, h + 2 * pad), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((pad, pad, pad + w, pad + h), r, outline=(*accent, 255), width=width + 6)
    im = im.filter(ImageFilter.GaussianBlur(10))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((pad, pad, pad + w, pad + h), r, fill=fill, outline=(*accent, 255), width=width)
    return im


def pill(text: str, f, fill, color=INK, pad: int = 30, h: int = 62) -> Image.Image:
    w = int(f.getlength(text)) + 2 * pad
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, w - 1, h - 1), h // 2, fill=fill)
    text_center(d, (w / 2, h / 2 + 1), text, f, fill=color)
    return im


def header(im: Image.Image, li: int, qi: int, gidx: int) -> None:
    lv = LEVELS[li]
    f = font(34, "ExtraBold")
    p1 = pill(f"LEVEL {li + 1} · {lv['name']}", f, (*lv["accent"], 255))
    im.alpha_composite(p1, (56, 40))
    p2 = pill(f"{qi + 1}/{len(lv['qs'])}", f, (255, 255, 255, 235))
    im.alpha_composite(p2, (56 + p1.width + 16, 40))
    p3 = pill(f"QUESTION {gidx + 1}/{TOTAL_Q}", font(30, "ExtraBold"), (10, 4, 28, 220), WHITE, h=56)
    im.alpha_composite(p3, (LW - 56 - p3.width, 43))
    # barre de progression globale
    d = ImageDraw.Draw(im)
    d.rectangle((0, LH - 10, LW, LH), fill=(255, 255, 255, 40))
    d.rectangle((0, LH - 10, int(LW * (gidx + 1) / TOTAL_Q), LH), fill=(*lv["accent"], 255))


def timer(im: Image.Image, t: float, dur: float, y: int, accent) -> None:
    d = ImageDraw.Draw(im)
    left = max(0.0, 1 - t / dur)
    x0, x1 = LW / 2 - 460, LW / 2 + 460
    d.rounded_rectangle((x0, y - 13, x1, y + 13), 13, fill=(255, 255, 255, 45))
    col = accent if left > 0.5 else (YELLOW if left > 0.25 else RED)
    if left > 0:
        d.rounded_rectangle((x0, y - 13, x0 + (x1 - x0) * left, y + 13), 13, fill=(*col, 255))
    secs = max(1, math.ceil(dur - t))
    d.ellipse((LW / 2 - 46, y - 46, LW / 2 + 46, y + 46), fill=(10, 4, 28, 255), outline=(*col, 255), width=6)
    text_center(d, (LW / 2, y + 2), str(secs), font(50, "Black"), fill=WHITE)


def check_badge(size: int) -> Image.Image:
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((0, 0, size - 1, size - 1), fill=(*GREEN, 255))
    w = max(6, size // 9)
    d.line((size * 0.27, size * 0.53, size * 0.44, size * 0.70, size * 0.75, size * 0.33), fill=INK, width=w,
           joint="curve")
    return im


# ---------- écrans ----------
def emoji_layers(li: int, qi: int, gidx: int):
    """(base sans contenu, calque question, calque révélation)."""
    lv = LEVELS[li]
    emo, cat, ans, sub = lv["qs"][qi]
    base = city_bg(lv["accent"]).copy()
    header(base, li, qi, gidx)
    q = Image.new("RGBA", (LW, LH), (0, 0, 0, 0))
    paste_center(q, neon_text(f"GUESS THE {cat}", fit_font(f"GUESS THE {cat}", 1500, 86), lv["accent"]),
                 LW / 2, 200)
    row = emoji_row(emo, 190)
    if row.width > 1500:
        row = row.resize((1500, int(row.height * 1500 / row.width)), Image.LANCZOS)
    pn = panel(row.width + 140, row.height + 110, lv["accent"])
    paste_center(q, pn, LW / 2, 520)
    paste_center(q, row, LW / 2, 520)
    rv = Image.new("RGBA", (LW, LH), (0, 0, 0, 0))
    small = row.resize((int(row.width * 0.62), int(row.height * 0.62)), Image.LANCZOS)
    pn2 = panel(small.width + 100, small.height + 70, lv["accent"])
    paste_center(rv, pn2, LW / 2, 330)
    paste_center(rv, small, LW / 2, 330)
    ftxt = fit_font(ans, 1500, 120)
    at = neon_text(ans, ftxt, GREEN, glow=16)
    paste_center(rv, at, LW / 2, 640)
    cb = check_badge(96)
    rv.alpha_composite(cb, (int(LW / 2 - ftxt.getlength(ans) / 2 - 140), 640 - 48))
    text_center(ImageDraw.Draw(rv), (LW / 2, 790), sub, fit_font(sub, 1500, 50, "Bold"), fill=WHITE, stroke=5)
    return base, q, rv


def _mcq_opts(li: int, qi: int) -> tuple[list[str], int]:
    q, good, bad, _ = LEVELS[li]["qs"][qi]
    opts = [good, *bad]
    random.Random(f"{li}-{qi}-cyber").shuffle(opts)
    return opts, opts.index(good)


def mcq_layers(li: int, qi: int, gidx: int):
    lv = LEVELS[li]
    q, good, bad, fact = lv["qs"][qi]
    opts, ci = _mcq_opts(li, qi)
    base = city_bg(lv["accent"]).copy()
    header(base, li, qi, gidx)

    def draw(reveal: bool) -> Image.Image:
        lay = Image.new("RGBA", (LW, LH), (0, 0, 0, 0))
        lines, f = wrap(q, 1640, 70, "Black", max_lines=2)
        y0 = 235 - (len(lines) - 1) * 44
        for k, ln in enumerate(lines):
            text_center(ImageDraw.Draw(lay), (LW / 2, y0 + k * 88), ln, f, fill=WHITE, stroke=7)
        bw, bh = 800, 138
        for k, opt in enumerate(opts):
            cx = LW / 2 + (-1 if k % 2 == 0 else 1) * (bw / 2 + 24)
            cy = 500 + (k // 2) * (bh + 40)
            good_k = reveal and k == ci
            acc = GREEN if good_k else lv["accent"]
            fill = (20, 90, 55, 235) if good_k else ((10, 4, 28, 150) if reveal else (10, 4, 28, 215))
            pn = panel(bw, bh, acc, fill=fill, r=30, width=4)
            if reveal and not good_k:
                pn.putalpha(pn.getchannel("A").point(lambda a: a * 0.45))
            paste_center(lay, pn, cx, cy)
            d = ImageDraw.Draw(lay)
            lx = cx - bw / 2 + 62
            d.ellipse((lx - 38, cy - 38, lx + 38, cy + 38), fill=(*acc, 255 if (not reveal or good_k) else 110))
            text_center(d, (lx, cy + 2), "ABCD"[k], font(46, "Black"), fill=INK)
            col = WHITE if (not reveal or good_k) else (170, 160, 190)
            fo = fit_font(opt, bw - 150, 52, "ExtraBold", min_size=40)
            if fo.getlength(opt) <= bw - 150:
                d.text((lx + 62, cy), opt, font=fo, fill=col, anchor="lm")
            else:  # option longue (titre de roman) : deux lignes
                lines2, f2 = wrap(opt, bw - 170, 44, "ExtraBold", max_lines=2)
                for m, ln in enumerate(lines2):
                    d.text((lx + 62, cy + (m - (len(lines2) - 1) / 2) * 50), ln, font=f2, fill=col, anchor="lm")
            if good_k:
                lay.alpha_composite(check_badge(70), (int(cx + bw / 2 - 95), int(cy - 35)))
        if reveal:
            text_center(ImageDraw.Draw(lay), (LW / 2, 905), fact, fit_font(fact, 1700, 46, "Bold", min_size=26),
                        fill=YELLOW, stroke=5)
        return lay

    return base, draw(False), draw(True)


def _encode(frames, n: int, out: Path):
    p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{LW}x{LH}",
                          "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                          "-pix_fmt", "yuv420p", str(out)], stdin=subprocess.PIPE)
    for k in range(n):
        p.stdin.write(frames(k))
    p.stdin.close()
    p.wait()


def render_question(job) -> str:
    li, qi, gidx, out = job
    lv = LEVELS[li]
    base, ql, rl = (emoji_layers if lv["kind"] == "emoji" else mcq_layers)(li, qi, gidx)
    think, reveal = lv["think"], lv["reveal"]
    nt, nr = int(think * FPS), int(reveal * FPS)
    ty = 880 if lv["kind"] == "emoji" else 905
    qstatic = base.copy()
    qstatic.alpha_composite(ql)
    rstatic = base.copy()
    rstatic.alpha_composite(rl)
    rbytes = rstatic.convert("RGB").tobytes()
    cache = {}

    def frame(k):
        if k < nt:
            t = k / FPS
            if k < 12:
                im = base.copy()
                paste_center(im, ql, LW / 2, LH / 2, 0.9 + 0.1 * ease_out_back(k / 12), alpha=min(1, k / 6 + 0.2))
            else:
                im = qstatic.copy()
            timer(im, t, think, ty, lv["accent"])
            return im.convert("RGB").tobytes()
        j = k - nt
        if j < 9:
            if j not in cache:
                im = base.copy()
                paste_center(im, rl, LW / 2, LH / 2, 0.88 + 0.12 * ease_out_back(j / 9))
                cache[j] = im.convert("RGB").tobytes()
            return cache[j]
        return rbytes

    _encode(frame, nt + nr, Path(out))
    return out


def card_frame(lines: list[tuple[str, int, tuple]], t: float, accent) -> Image.Image:
    im = city_bg(accent).copy()
    y = LH / 2 - sum(s * 1.3 for _, s, _ in lines) / 2
    for k, (txt, size, col) in enumerate(lines):
        if col == WHITE:  # petite ligne blanche : texte net à contour sombre (le halo blanc la rend illisible)
            f = fit_font(txt, LW - 240, size)
            lay = Image.new("RGBA", (int(f.getlength(txt)) + 40, int(size * 1.5)), (0, 0, 0, 0))
            text_center(ImageDraw.Draw(lay), (lay.width / 2, lay.height / 2), txt, f, fill=WHITE, stroke=7)
        else:
            lay = neon_text(txt, fit_font(txt, LW - 240, size), col, glow=max(8, size // 8))
        paste_center(im, lay, LW / 2, y + size * 0.65, ease_out_back((t - 0.12 * k) / 0.4))
        y += size * 1.3
    # léger scintillement du néon pour éviter un plan figé
    if int(t * 10) % 17 == 3:
        im.alpha_composite(Image.new("RGBA", im.size, (0, 0, 0, 40)))
    return im


def render_card(job) -> str:
    lines, dur, accent, out = job
    cache = {}

    def frame(k):
        t = k / FPS
        key = min(k, 20) if int(t * 10) % 17 != 3 else -1
        if key not in cache:
            cache[key] = card_frame(lines, t if key != -1 else 9, accent).convert("RGB").tobytes()
        return cache[key]

    _encode(frame, int(dur * FPS), Path(out))
    return out


# ---------- audio ----------
def soundtrack(events: list[tuple[float, str]], total: float, seed: int, mute: list[tuple[float, float]]) -> np.ndarray:
    n = int(total * SR) + SR
    out = np.zeros(n, dtype=np.float32)
    loop = synth_loop(seed)
    music = np.tile(loop, n // len(loop) + 1)[:n] * 0.22
    for a, b in mute:  # sous la voix de Maya : la musique baisse
        music[int(a * SR):int(b * SR)] *= 0.25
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


def _probe_dur(p: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True, check=True)
    return float(r.stdout.strip())


def _norm_clip(src: Path, out: Path) -> tuple[Path, float]:
    """Clip de Maya mis au format du reste (1920x1080, 30 i/s, h264) ; son extrait à part."""
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-vf",
                    f"scale={LW}:{LH}:force_original_aspect_ratio=decrease,pad={LW}:{LH}:(ow-iw)/2:(oh-ih)/2,fps={FPS}",
                    "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", str(out)],
                   check=True)
    return out, _probe_dur(out)


def _clip_audio(src: Path) -> np.ndarray:
    from .tts import decode

    try:
        return decode(src)
    except Exception:
        return np.zeros(1, np.float32)


def thumbnail(out: Path) -> Path:
    W, H = 1280, 720
    im = city_bg(MAGENTA, W, H).copy()
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, W, 150), fill=(226, 32, 40, 255))
    d.rectangle((0, 150, W, 160), fill=(150, 10, 20, 255))
    f = font(104, "Black")
    a, b = "CYBERPUNK ", "QUIZ"
    x = (W - f.getlength(a + b)) / 2
    d.text((x, 78), a, font=f, fill=WHITE, anchor="lm", stroke_width=6, stroke_fill=(90, 0, 0))
    d.text((x + f.getlength(a), 78), b, font=f, fill=(255, 222, 0), anchor="lm", stroke_width=6, stroke_fill=(90, 0, 0))
    row = emoji_row("💊 🕶️ 💻 🐇", 150, gap=30)
    q = neon_text("?", font(170, "Black"), YELLOW, glow=12)
    pn = panel(row.width + q.width + 40, row.height + 90, CYAN)
    paste_center(im, pn, W / 2, 385)
    paste_center(im, row, W / 2 - q.width / 2, 385)
    paste_center(im, q, W / 2 + row.width / 2 + 10, 380)
    p = pill("EASY → IMPOSSIBLE", font(50, "Black"), (*CYAN, 255), INK, pad=34, h=84)
    im.alpha_composite(p, (60, 590))
    tag = neon_text("99% FAIL", font(78, "Black"), RED, glow=10).rotate(6, expand=True, resample=Image.BICUBIC)
    im.alpha_composite(tag, (W - tag.width - 10, 560))
    im.convert("RGB").save(out, quality=92)
    return out


def preview(out_dir: Path) -> Path:
    """Planche des écrans clés (question + révélation de chaque niveau) sans rendre la vidéo."""
    out_dir.mkdir(parents=True, exist_ok=True)
    tiles, g = [], 0
    for li, lv in enumerate(LEVELS):
        qi = 3 if li < 2 else 1
        base, ql, rl = (emoji_layers if lv["kind"] == "emoji" else mcq_layers)(li, qi, g + qi)
        a = base.copy()
        a.alpha_composite(ql)
        timer(a, 2.2, lv["think"], 880 if lv["kind"] == "emoji" else 905, lv["accent"])
        b = base.copy()
        b.alpha_composite(rl)
        tiles += [a.convert("RGB").resize((960, 540)), b.convert("RGB").resize((960, 540))]
        g += len(lv["qs"])
    sheet = Image.new("RGB", (1920, 540 * 4))
    for k, t in enumerate(tiles):
        sheet.paste(t, ((k % 2) * 960, (k // 2) * 540))
    p = out_dir / "preview.jpg"
    sheet.save(p, quality=85)
    return p


def make(out_dir: Path, seed: int = 2077, intro: Path | None = None, outro: Path | None = None) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    seg = out_dir / "seg"
    seg.mkdir(exist_ok=True)
    order, events, chapters, mute, voice = [], [], [], [], []
    t = 0.0
    if intro:
        clip, d = _norm_clip(Path(intro), seg / "maya_intro.mp4")
        order.append(("clip", str(clip)))
        voice.append((t, Path(intro)))
        mute.append((t, t + d))
        t += d
    title_card = [("CYBERPUNK QUIZ", 150, MAGENTA), (f"{TOTAL_Q} QUESTIONS", 96, CYAN),
                  ("Easy → Impossible · Comment your score!", 56, WHITE)]
    order.append(("card", (title_card, 4.0, MAGENTA, str(seg / "title.mp4"))))
    events.append((t, "whoosh"))
    t += 4.0
    g = 0
    for li, lv in enumerate(LEVELS):
        chapters.append((0.0 if not chapters else t, f"Level {li + 1}: {lv['name'].title()}"))
        lines = [(f"LEVEL {li + 1}", 130, WHITE), (lv["name"], 150, lv["accent"]), (lv["card"], 56, WHITE)]
        order.append(("card", (lines, 3.5, lv["accent"], str(seg / f"level{li}.mp4"))))
        events.append((t, "whoosh"))
        t += 3.5
        for qi in range(len(lv["qs"])):
            order.append(("q", (li, qi, g, str(seg / f"l{li}_{qi:02d}.mp4"))))
            th = lv["think"]
            for s in range(int(th)):
                events.append((t + s, "tick2" if s >= th - 3 else "tick"))
            events.append((t + th, "ding"))
            t += th + lv["reveal"]
            g += 1
    outro_card = [("HOW MANY DID YOU GET?", 110, YELLOW), ("Comment your score below", 70, WHITE),
                  ("Subscribe to Quiz Planet for a new quiz every day", 50, CYAN)]
    if not outro:  # Maya dit déjà tout ça dans son outro
        order.append(("card", (outro_card, 6.0, CYAN, str(seg / "end.mp4"))))
        events.append((t, "whoosh"))
        t += 6.0
    if outro:
        clip, d = _norm_clip(Path(outro), seg / "maya_outro.mp4")
        order.append(("clip", str(clip)))
        voice.append((t, Path(outro)))
        mute.append((t, t + d))
        t += d
    with ProcessPoolExecutor() as ex:
        futs = []
        for k, j in order:
            if k == "clip":
                futs.append(j)
            elif Path(j[-1]).exists() and Path(j[-1]).stat().st_size > 0:  # segment déjà rendu (relance)
                futs.append(j[-1])
            else:
                futs.append(ex.submit(render_question if k == "q" else render_card, j))
        parts = [f if isinstance(f, str) else f.result() for f in futs]
    lst = out_dir / "list.txt"
    lst.write_text("".join(f"file '{Path(p).resolve()}'\n" for p in parts))
    silent = out_dir / "video_silent.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
                    str(silent)], check=True)
    audio = soundtrack(events, t, seed, mute)
    bed = np.ones(len(audio), bool)
    for a, b in mute:
        bed[int(a * SR):int(b * SR)] = False
    bed_rms = float(np.sqrt(np.mean(audio[bed] ** 2))) if bed.any() else 0.1
    for at, src in voice:
        v = _clip_audio(src)
        act = np.abs(v) > 0.02
        v_rms = float(np.sqrt(np.mean(v[act] ** 2))) if act.any() else 1.0
        v = v * (1.25 * bed_rms / v_rms)  # voix à peine plus forte que le quiz (pas de saut de volume)
        p = int(at * SR)
        audio[p:p + len(v)] += v[: max(0, len(audio) - p)]
    wav = out_dir / "audio.wav"
    _wav(np.clip(audio, -1, 1), wav)
    from .qc import loudness

    for _ in range(3):  # gain vers -14 LUFS puis écrêtage doux (la voix et les dings crêtent haut)
        lufs = loudness(wav)
        if lufs is None or abs(lufs + 14) < 0.5:
            break
        audio = audio * 10 ** ((-14.0 - lufs) / 20)
        audio = np.where(np.abs(audio) > 0.8, np.sign(audio) * (0.8 + 0.19 * np.tanh((np.abs(audio) - 0.8) / 0.19)),
                         audio)
        _wav(audio, wav)
    video = out_dir / "cyberpunk-quiz.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(silent), "-i", str(wav), "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-c:a", "aac",
                    "-b:a", "192k", "-ar", "48000", "-shortest", "-movflags", "+faststart", str(video)], check=True)
    thumbnail(out_dir / "thumb.jpg")
    title = "CYBERPUNK QUIZ 🌃 60 Questions from Easy to Impossible | Movies, Games & Anime"
    desc = ("How well do you know the cyberpunk universe? Guess the movies, games and shows from emojis, then survive "
            "the Cyberpunk 2077, Edgerunners, Blade Runner and Matrix trivia. 60 questions, from Easy to Impossible. "
            "Only true netrunners reach the end 😏 Comment your score 👇\n\n"
            + "\n".join(f"{_ts(s)} {n}" for s, n in chapters)
            + "\n\nSubscribe to Quiz Planet for a new quiz every day!\n\n"
              "Unofficial fan quiz, not affiliated with CD Projekt Red or any studio. All visuals are original; "
              "emojis: Noto Emoji (Google, OFL).\n\n#cyberpunk2077 #quiz #cyberpunk #trivia #edgerunners")
    tags = ("cyberpunk quiz, cyberpunk 2077 quiz, cyberpunk trivia, guess the movie by emoji, emoji quiz, "
            "sci-fi quiz, video game quiz, edgerunners quiz, blade runner quiz, matrix quiz, gaming trivia, "
            "easy to impossible quiz, pop culture quiz")
    (out_dir / "youtube.txt").write_text(f"TITLE\n{title}\n\nDESCRIPTION\n{desc}\n\nTAGS\n{tags}\n", encoding="utf-8")
    print(f"[cyberquiz] {video} ({t / 60:.1f} min)")
    return {"path": video, "duration": t, "title": title, "description": desc, "tags": tags.split(", ")}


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
