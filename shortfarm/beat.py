"""« Say the Country on Beat » : Short long (≈ 1 min 30) au format défi rythmique, niveaux 1 → 5.

Format repéré par l'analyse de niche (shortfarm/niche.py, 17/12/2026) : les « Say the Word on Beat Challenge »
(grille d'images, un rythme, on dit le mot sur chaque temps, niveaux Easy → Insane) font 10-30 M de vues en
Shorts de 1-3 min, jusqu'à x5 000 la normale de leur chaîne. Notre version : des DRAPEAUX, une musique générée
par le code (aucun droit d'auteur : un Short de plus d'une minute avec une revendication Content ID est bloqué).

Chaque niveau : carte « LEVEL n » (4 temps), puis 2 manches de 16 temps : grille visible (4 temps de décompte),
le cadre jaune saute d'un drapeau à l'autre sur chaque temps (8 temps, on dit le pays), puis les noms
s'affichent (4 temps). Le tempo monte (96 → 144 BPM) et les drapeaux se compliquent (jusqu'aux sosies).

Usage : python -m shortfarm.beat --out beat.mp4 [--seed 7] [--levels 5] [--sheet planche.jpg]
"""
from __future__ import annotations

import argparse
import json
import math
import random
import subprocess
import tempfile
import wave
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from .config import DATA
from .render import FPS, H, TIER_COLOR, W, WHITE, background, ease_out_back, fit_font, flag_img, font, text_center

SR = 48000
GOLD = (255, 214, 0)
# niveau : nom, couleur, BPM, nb de drapeaux différents, tranche de « obscurité » (data/countries.json)
LEVELS = [
    ("EASY", TIER_COLOR["easy"], 96, 2, (0, 40)),
    ("MEDIUM", TIER_COLOR["medium"], 108, 4, (0, 60)),
    ("HARD", (255, 140, 0), 120, 6, (40, 110)),
    ("INSANE", TIER_COLOR["hard"], 132, 8, (60, 160)),
    ("IMPOSSIBLE", TIER_COLOR["impossible"], 144, 8, None),  # sosies
]
LOOKALIKES = [["ID", "MC", "PL"], ["TD", "RO", "AD", "MD"], ["NL", "LU", "PY", "HR"], ["IE", "CI", "IT", "MX"],
              ["AU", "NZ"], ["SN", "ML", "GN", "CM"], ["NO", "IS", "DK", "FI", "SE"], ["VE", "CO", "EC"],
              ["SI", "SK", "RU", "RS"], ["LB", "CY"]]
PATTERNS = {2: "AABBABAB", 4: "ABCDABCD", 6: "ABCDEFAB", 8: "ABCDEFGH"}
# grille 2 x 4 dans la zone sûre des Shorts (l'interface couvre la droite ~130 px et le bas ~380 px)
GX, GY, CW, CH = 50, 500, 440, 240
FLAG_W, FLAG_H = 360, 160


@dataclass
class Seg:
    kind: str            # intro | card | count | play | reveal | outro
    level: int
    beats: int
    bpm: int
    codes: list = field(default_factory=list)
    t0: float = 0.0

    @property
    def beat_s(self) -> float:
        return 60 / self.bpm

    @property
    def dur(self) -> float:
        return self.beats * self.beat_s


def _countries():
    return {c["cca2"]: c for c in json.load(open(DATA / "countries.json", encoding="utf-8"))}


def plan(seed: int, n_levels: int = 5, rounds: int = 2) -> list[Seg]:
    rnd = random.Random(seed)
    cs = _countries()
    used: set[str] = set()
    segs: list[Seg] = []
    for li, (_, _, bpm, n, rng) in enumerate(LEVELS[:n_levels]):
        segs.append(Seg("intro" if li == 0 else "card", li, 4, bpm))
        for _ in range(rounds):
            if rng is None:
                groups = rnd.sample(LOOKALIKES, len(LOOKALIKES))
                pool = [c for g in groups for c in g if c not in used and c in cs][:n]
            else:
                pool = [c for c, v in cs.items() if rng[0] <= v["obscurity"] < rng[1] and c not in used]
                pool = rnd.sample(pool, n)
            used.update(pool)
            letters = PATTERNS[n]
            codes = [pool[ord(ch) - 65] for ch in letters]
            if n < 8:  # on mélange un peu le motif sans casser les répétitions
                k = rnd.randint(0, 3)
                codes = codes[k:] + codes[:k]
            segs += [Seg("count", li, 4, bpm, codes), Seg("play", li, 8, bpm, codes), Seg("reveal", li, 4, bpm, codes)]
    segs.append(Seg("outro", n_levels - 1, 8, LEVELS[n_levels - 1][2]))
    t = 0.0
    for s in segs:
        s.t0 = t
        t += s.dur
    return segs


# ---------- son (généré, libre de droits) ----------

def _env(n, k):
    return np.exp(-np.linspace(0, k, n)).astype(np.float32)


def _kick():
    n = int(0.22 * SR)
    t = np.arange(n) / SR
    return (np.sin(2 * np.pi * (45 + 110 * np.exp(-t * 28)) * t) * _env(n, 5)).astype(np.float32)


def _noise(dur, k, seed, hp=True):
    n = int(dur * SR)
    x = np.random.default_rng(seed).standard_normal(n).astype(np.float32) * _env(n, k)
    return np.diff(x, prepend=0) if hp else x


def _tone(f, dur, k=6, square=0.0):
    n = int(dur * SR)
    t = np.arange(n) / SR
    s = np.sin(2 * np.pi * f * t)
    if square:
        s = (1 - square) * s + square * np.sign(s)
    return (s * _env(n, k)).astype(np.float32)


def soundtrack(segs: list[Seg], total: float) -> np.ndarray:
    out = np.zeros(int((total + 1) * SR), dtype=np.float32)

    def add(x, t, g):
        i = int(t * SR)
        j = min(len(out), i + len(x))
        if j > i:
            out[i:j] += x[: j - i] * g

    kick, clap, hat = _kick(), _noise(0.16, 7, 1), _noise(0.04, 9, 2)
    hz = lambda m: 440 * 2 ** ((m - 69) / 12)  # noqa: E731
    prog = [45, 41, 36, 43]  # la, fa, do, sol
    for s in segs:
        b = s.beat_s
        for i in range(s.beats):
            t = s.t0 + i * b
            bar_root = prog[int(t / (4 * b)) % 4]
            add(kick, t, 0.9)
            add(hat, t + b / 2, 0.35)
            if i % 2 == 1:
                add(clap, t, 0.45)
            add(_tone(hz(bar_root), b * 0.45, 5, 0.4), t + b / 2, 0.28)  # basse décalée
            if s.kind == "play":   # « blip » sur chaque drapeau : c'est le temps où l'on parle
                add(_tone(hz(bar_root + 36), 0.09, 7), t, 0.35)
            if s.kind == "count":  # décompte 3-2-1-GO
                add(_tone(hz(81 if i == 3 else 76), 0.12, 6), t, 0.3)
            if s.kind == "reveal" and i == 0:
                add(_tone(hz(88), 0.5, 4) + _tone(hz(93), 0.5, 4), t, 0.25)
            if s.kind == "card" and i == 0:  # montée vers le niveau suivant
                add(_noise(b * 4, 1.5, 3) * np.linspace(0, 1, int(b * 4 * SR), dtype=np.float32), t, 0.25)
    out = np.tanh(out * 2.5)  # compression douce : moins de crête, plus de volume perçu
    return out[: int(total * SR)]


def write_wav(x: np.ndarray, path: Path) -> None:
    pcm = (x / (np.max(np.abs(x)) or 1) * 0.89 * 32767).astype("<i2").tobytes()
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm)


# ---------- image ----------

def _cell(i):
    return GX + (i % 2) * CW + CW // 2, GY + (i // 2) * CH + CH // 2 - 20


class Painter:
    def __init__(self, n_levels: int):
        self.n = n_levels
        self.cs = _countries()
        self.bgs = {li: background(LEVELS[li][1]).crop((0, 190, W, 190 + H)).convert("RGB") for li in range(n_levels)}
        self.cache: dict = {}

    def header(self, d, li, sub="SAY THE COUNTRY ON BEAT"):
        name, col, bpm, *_ = LEVELS[li]
        text_center(d, (W // 2 - 40, 262), sub, font(46, "Black"), fill=WHITE, stroke=6)
        text_center(d, (W // 2 - 40, 345), f"LEVEL {li + 1}/{self.n} · {name}", fit_font(
            f"LEVEL {li + 1}/{self.n} · {name}", 860, 76), fill=col, stroke=8)
        text_center(d, (W // 2 - 40, 425), f"{bpm} BPM", font(34, "Bold"), fill=(220, 220, 240), stroke=4)

    def grid(self, s: Seg, names: bool) -> Image.Image:
        key = (s.level, tuple(s.codes), names)
        if key not in self.cache:
            im = self.bgs[s.level].copy()
            d = ImageDraw.Draw(im)
            self.header(d, s.level)
            for i, c in enumerate(s.codes):
                cx, cy = _cell(i)
                f = flag_img(c, FLAG_W, FLAG_H)
                im.paste(f, (cx - f.width // 2, cy - f.height // 2), f)
                if names:
                    nm = self.cs[c]["name"]
                    text_center(d, (cx, cy + 108), nm, fit_font(nm, CW - 40, 40), fill=WHITE, stroke=6)
            self.cache[key] = im
        return self.cache[key]

    def frame(self, s: Seg, t: float) -> Image.Image:
        b = s.beat_s
        i = min(int(t / b), s.beats - 1)
        ph = (t - i * b) / b
        if s.kind in ("intro", "card"):
            im = self.bgs[s.level].copy()
            d = ImageDraw.Draw(im)
            name, col, bpm, *_ = LEVELS[s.level]
            if s.kind == "intro":
                text_center(d, (W // 2 - 40, 520), "CAN YOU SAY", font(96), fill=WHITE, stroke=10)
                text_center(d, (W // 2 - 40, 640), "THE COUNTRY", font(96), fill=GOLD, stroke=10)
                text_center(d, (W // 2 - 40, 760), "ON BEAT?", font(96), fill=WHITE, stroke=10)
                text_center(d, (W // 2 - 40, 900), "LEVEL 1 → 5 · EASY TO IMPOSSIBLE", font(44, "Bold"),
                            fill=(230, 230, 255), stroke=5)
                y0 = 1010
            else:
                y0 = 640
            sc = ease_out_back(min(t / 0.35, 1))
            f = fit_font(f"LEVEL {s.level + 1}", 800, int(150 * max(sc, 0.05)))
            text_center(d, (W // 2 - 40, y0 + 80), f"LEVEL {s.level + 1}", f, fill=col, stroke=12)
            text_center(d, (W // 2 - 40, y0 + 230), name, font(80), fill=WHITE, stroke=10)
            text_center(d, (W // 2 - 40, y0 + 330), f"{bpm} BPM", font(46, "Bold"), fill=(220, 220, 240), stroke=5)
            return im
        if s.kind == "outro":
            im = self.bgs[s.level].copy()
            d = ImageDraw.Draw(im)
            text_center(d, (W // 2 - 40, 620), "WHAT LEVEL", font(100), fill=WHITE, stroke=10)
            text_center(d, (W // 2 - 40, 740), "DID YOU REACH?", font(100), fill=GOLD, stroke=10)
            text_center(d, (W // 2 - 40, 900), "Comment your level 👇".replace(" 👇", ""), font(56, "Bold"),
                        fill=WHITE, stroke=6)
            pulse = 1 + 0.06 * math.sin(t * 2 * math.pi * 2)
            f = font(int(84 * pulse))
            d.rounded_rectangle((W // 2 - 40 - 300, 1060, W // 2 - 40 + 300, 1200), 40, fill=(230, 30, 50))
            text_center(d, (W // 2 - 40, 1130), "FOLLOW", f, fill=WHITE)
            return im
        im = self.grid(s, names=(s.kind == "reveal")).copy()
        d = ImageDraw.Draw(im)
        if s.kind == "count":
            txt = ["3", "2", "1", "GO!"][i]
            text_center(d, (W // 2 - 40, GY + 4 * CH + 20), txt, font(int(90 + 40 * (1 - ph))), fill=GOLD, stroke=10)
        elif s.kind == "play":
            cx, cy = _cell(i)
            pop = 1 + 0.12 * (1 - ease_out_back(min(ph / 0.25, 1))) + 0.04
            f = flag_img(s.codes[i], FLAG_W, FLAG_H)
            fw, fh = int(f.width * pop), int(f.height * pop)
            d.rounded_rectangle((cx - fw // 2 - 14, cy - fh // 2 - 14, cx + fw // 2 + 14, cy + fh // 2 + 14), 34,
                                outline=GOLD, width=12)
            fp = f.resize((fw, fh))
            im.paste(fp, (cx - fw // 2, cy - fh // 2), fp)
            # rangée de points : où en est la manche
            for k in range(8):
                x = W // 2 - 40 + (k - 3.5) * 52
                d.ellipse((x - 13, GY + 4 * CH + 10, x + 13, GY + 4 * CH + 36), fill=GOLD if k <= i else (90, 90, 120))
        return im


def render(out: Path, seed: int = 7, n_levels: int = 5, sheet: Path | None = None) -> float:
    segs = plan(seed, n_levels)
    total = segs[-1].t0 + segs[-1].dur
    p = Painter(n_levels)
    with tempfile.TemporaryDirectory() as td:
        wav = Path(td) / "a.wav"
        write_wav(soundtrack(segs, total), wav)
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
               "-r", str(FPS), "-i", "-", "-i", str(wav), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
               "-pix_fmt", "yuv420p", "-af", "lowpass=f=12000,volume=2.5dB,alimiter=limit=0.89:level=false",
               "-c:a", "aac", "-b:a", "192k",
               "-ar", "48000", "-shortest", str(out)]
        enc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        si = 0
        stills = []
        for fi in range(int(total * FPS)):
            t = fi / FPS
            while si + 1 < len(segs) and t >= segs[si + 1].t0:
                si += 1
            s = segs[si]
            im = p.frame(s, t - s.t0)
            enc.stdin.write(im.tobytes())
            if sheet and s.kind in ("intro", "play", "reveal", "outro") and abs((t - s.t0) - s.dur / 2) < 0.5 / FPS:
                stills.append(im.resize((270, 480)))
        enc.stdin.close()
        enc.wait()
    if sheet and stills:
        stills = stills[:: max(1, len(stills) // 12)][:12]
        sh = Image.new("RGB", (270 * 6, 480 * math.ceil(len(stills) / 6)), "black")
        for k, im in enumerate(stills):
            sh.paste(im, ((k % 6) * 270, (k // 6) * 480))
        sh.save(sheet, quality=85)
    return total


TITLE = "Can You Say the Country on Beat? Level 1 → 5 (Easy to Impossible)"
DESCRIPTION = ("Say each country out loud on the beat! 🌍🥁 The tempo speeds up and the flags get harder at every "
               "level, up to look-alike flags at Level 5. What level did you reach? Comment below 👇\n\n"
               "#shorts #flagquiz #geography #sayitonbeat #quiz")
TAGS = ["say the country on beat", "say it on beat", "flag quiz", "geography quiz", "guess the flag",
        "easy to impossible", "quiz", "shorts"]
REQUEST = DATA / "beat_request.json"
LOG = DATA / "beat.csv"


def publish_request() -> str | None:
    """Publie la demande data/beat_request.json une seule fois (journal data/beat.csv). Renvoie l'id YouTube."""
    import csv
    from datetime import datetime, timezone

    from . import ledger, youtube
    from .config import load_config

    req = json.loads(REQUEST.read_text(encoding="utf-8"))
    done = list(csv.DictReader(open(LOG, encoding="utf-8"))) if LOG.exists() else []
    if any(r["request_id"] == req["id"] for r in done):
        print(f"[beat] demande {req['id']} déjà publiée")
        return None
    out = DATA.parent / "out" / f"beat-{req['id']}.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    total = render(out, req.get("seed", 7), req.get("levels", 5))
    run_id = "beat-" + req["id"]
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    meta = {"title": req.get("title", TITLE), "description": req.get("description", DESCRIPTION),
            "tags": req.get("tags", TAGS)}
    ledger.log_video({"run_id": run_id, "created_at": now, "status": "rendered", "lang": "en", "quiz_type": "beat",
                      "n_questions": 10 * 8, "title": meta["title"], "description": meta["description"],
                      "tags": "|".join(meta["tags"]), "duration_s": round(total, 1), "music": "beat",
                      "file": str(out)})
    vid = youtube.upload({"run_id": run_id, "path": out, "meta": meta, "quiz_type": "beat"}, load_config())
    new = not LOG.exists()
    with open(LOG, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["request_id", "youtube_id", "published_at", "seed", "duration_s", "title"])
        if new:
            w.writeheader()
        w.writerow({"request_id": req["id"], "youtube_id": vid, "published_at": now, "seed": req.get("seed", 7),
                    "duration_s": round(total, 1), "title": meta["title"]})
    return vid


def main(argv=None):
    ap = argparse.ArgumentParser(description="Short « Say the Country on Beat »")
    ap.add_argument("--out", default="beat.mp4")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--levels", type=int, default=5)
    ap.add_argument("--sheet")
    ap.add_argument("--publish-request", action="store_true", help="rendre et publier data/beat_request.json")
    a = ap.parse_args(argv)
    if a.publish_request:
        publish_request()
        return
    total = render(Path(a.out), a.seed, a.levels, Path(a.sheet) if a.sheet else None)
    print(f"[beat] {a.out} : {total:.1f} s")


if __name__ == "__main__":
    main()
