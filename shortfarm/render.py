"""Rendu vidéo d'un quiz : images générées avec Pillow, encodées par FFmpeg (1080x1920, 30 i/s)."""
from __future__ import annotations

import math
import subprocess
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .config import DATA, ROOT
from .i18n import T
from .quiz import shapes

W, H, FPS = 1080, 1920, 30
FONT = ROOT / "assets" / "fonts" / "Montserrat.ttf"

# Zones sûres Shorts : l'interface YouTube couvre le bas (~380 px) et la droite (~130 px).
TOP, BOTTOM = 210, 1480

TYPE_ACCENT = {
    "flag": (255, 196, 0), "flag_zoom": (255, 120, 60), "shape": (0, 214, 170),
    "capital": (90, 170, 255), "higher_lower": (255, 80, 140), "odd_one_out": (170, 120, 255),
    "real_flag": (255, 70, 70), "mixed": (255, 196, 0), "missing_letters": (0, 200, 255),
    "first_two_letters": (120, 220, 90), "no_vowels": (0, 200, 255), "bigger_country": (255, 150, 30),
    "cars": (255, 196, 0),
}
TIER_COLOR = {"easy": (46, 204, 113), "medium": (241, 196, 15), "hard": (231, 76, 60), "impossible": (155, 89, 182)}
GREEN, RED, WHITE, INK = (46, 204, 113), (231, 76, 60), (255, 255, 255), (20, 22, 40)


# ---------- utilitaires ----------
@lru_cache(maxsize=64)
def font(size: int, weight: str = "Black") -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(str(FONT), size)
    try:
        f.set_variation_by_name(weight)
    except Exception:
        pass
    return f


def ease_out_back(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    c1, c3 = 1.70158, 2.70158
    return 1 + c3 * (x - 1) ** 3 + c1 * (x - 1) ** 2


def ease_out(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return 1 - (1 - x) ** 3


def fit_font(text: str, max_w: int, size: int, weight: str = "Black", min_size: int = 30) -> ImageFont.FreeTypeFont:
    while size > min_size and font(size, weight).getlength(text) > max_w:
        size -= 2
    return font(size, weight)


def wrap(text: str, max_w: int, size: int, weight: str = "Black", max_lines: int = 2):
    """Coupe en lignes puis réduit la taille jusqu'à ce que tout rentre."""
    while size >= 30:
        f = font(size, weight)
        words, lines, cur = text.split(), [], ""
        for w in words:
            trial = (cur + " " + w).strip()
            if f.getlength(trial) <= max_w:
                cur = trial
            else:
                lines.append(cur)
                cur = w
        lines.append(cur)
        if len(lines) <= max_lines and all(f.getlength(line) <= max_w for line in lines):
            return lines, f
        size -= 3
    return [text], font(30, weight)


def text_center(d: ImageDraw.ImageDraw, xy, text, f, fill=WHITE, stroke=0, stroke_fill=INK):
    d.text(xy, text, font=f, fill=fill, anchor="mm", stroke_width=stroke, stroke_fill=stroke_fill)


def shadowed(img: Image.Image, radius: int = 18, offset: int = 10, opacity: int = 130) -> Image.Image:
    pad = radius * 3
    base = Image.new("RGBA", (img.width + 2 * pad, img.height + 2 * pad), (0, 0, 0, 0))
    alpha = img.split()[-1]
    sh = Image.new("RGBA", img.size, (0, 0, 0, opacity))
    sh.putalpha(alpha.point(lambda a: a * opacity // 255))
    base.paste(sh, (pad, pad + offset), sh)
    base = base.filter(ImageFilter.GaussianBlur(radius))
    base.alpha_composite(img, (pad, pad))
    return base


def paste_center(canvas: Image.Image, img: Image.Image, cx: float, cy: float, scale: float = 1.0, alpha: float = 1.0):
    if scale <= 0.01 or alpha <= 0.01:
        return
    if abs(scale - 1) > 1e-3:
        img = img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))), Image.BILINEAR)
    if alpha < 0.999:
        a = img.split()[-1].point(lambda v: int(v * alpha))
        img = img.copy()
        img.putalpha(a)
    canvas.alpha_composite(img, (int(cx - img.width / 2), int(cy - img.height / 2)))


# ---------- ressources visuelles ----------
@lru_cache(maxsize=1)
def background(accent: tuple) -> Image.Image:
    """Fond haut de 2300 px (on fait défiler une fenêtre de 1920 px)."""
    bh = 2300
    top, bot = (18, 16, 48), (52, 24, 92)
    grad = Image.new("RGB", (1, bh))
    for y in range(bh):
        f = y / bh
        grad.putpixel((0, y), tuple(int(top[i] + (bot[i] - top[i]) * f) for i in range(3)))
    bg = grad.resize((W, bh)).convert("RGBA")
    blobs = Image.new("RGBA", (W, bh), (0, 0, 0, 0))
    d = ImageDraw.Draw(blobs)
    for (x, y, r, c, a) in [(150, 300, 380, accent, 70), (950, 900, 460, (90, 60, 255), 80),
                            (200, 1600, 420, (255, 60, 140), 60), (900, 2050, 380, accent, 60)]:
        d.ellipse((x - r, y - r, x + r, y + r), fill=(*c, a))
    blobs = blobs.filter(ImageFilter.GaussianBlur(140))
    bg.alpha_composite(blobs)
    # motif de points discret
    dots = Image.new("RGBA", (W, bh), (0, 0, 0, 0))
    dd = ImageDraw.Draw(dots)
    for yy in range(0, bh, 54):
        for xx in range(0, W, 54):
            dd.ellipse((xx, yy, xx + 4, yy + 4), fill=(255, 255, 255, 18))
    bg.alpha_composite(dots)
    return bg


def bg_frame(accent: tuple, t: float) -> Image.Image:
    bg = background(accent)
    off = int((math.sin(t * 0.35) * 0.5 + 0.5) * (bg.height - H))
    return bg.crop((0, off, W, off + H)).copy()


@lru_cache(maxsize=256)
def flag_img(code: str, max_w: int, max_h: int, radius: int = 22, border: int = 6) -> Image.Image:
    return frame_img(Image.open(DATA / "flags" / f"{code.lower()}.png").convert("RGBA"), max_w, max_h, radius, border)


@lru_cache(maxsize=32)
def fake_flag_img(code: str, mode: str, seed: float, max_w: int, max_h: int) -> Image.Image:
    from .fakeflag import fake_image

    return frame_img(fake_image(code, mode, seed), max_w, max_h)


def frame_img(im: Image.Image, max_w: int, max_h: int, radius: int = 22, border: int = 6) -> Image.Image:
    s = min(max_w / im.width, max_h / im.height)
    im = im.resize((int(im.width * s), int(im.height * s)), Image.LANCZOS)
    framed = Image.new("RGBA", (im.width + 2 * border, im.height + 2 * border), (0, 0, 0, 0))
    ImageDraw.Draw(framed).rounded_rectangle((0, 0, framed.width - 1, framed.height - 1), radius + border, fill=WHITE)
    mask = Image.new("L", im.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, im.width - 1, im.height - 1), radius, fill=255)
    framed.paste(im, (border, border), mask)
    return shadowed(framed)


@lru_cache(maxsize=64)
def zoom_crop(code: str, zoom: float, seed: float, max_w: int, max_h: int) -> Image.Image:
    im = Image.open(DATA / "flags" / f"{code.lower()}.png").convert("RGBA")
    s = min(max_w / im.width, max_h / im.height)
    im = im.resize((int(im.width * s), int(im.height * s)), Image.LANCZOS)
    cw, ch = im.width / zoom, im.height / zoom
    cx = cw / 2 + (im.width - cw) * (0.2 + 0.6 * seed)
    cy = ch / 2 + (im.height - ch) * (0.2 + 0.6 * ((seed * 7.3) % 1))
    crop = im.crop((int(cx - cw / 2), int(cy - ch / 2), int(cx + cw / 2), int(cy + ch / 2))).resize(im.size, Image.LANCZOS)
    mask = Image.new("L", crop.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, crop.width - 1, crop.height - 1), 26, fill=255)
    out = Image.new("RGBA", crop.size, (0, 0, 0, 0))
    out.paste(crop, (0, 0), mask)
    ImageDraw.Draw(out).rounded_rectangle((0, 0, out.width - 1, out.height - 1), 26, outline=WHITE, width=6)
    return shadowed(out)


@lru_cache(maxsize=64)
def shape_img(code: str, max_w: int, max_h: int, color: tuple) -> Image.Image:
    rings = shapes()[code]
    lat0 = sum(p[1] for r in rings for p in r) / sum(len(r) for r in rings)
    k = math.cos(math.radians(lat0))
    pts = [[(x * k, -y) for x, y in r] for r in rings]
    xs = [p[0] for r in pts for p in r]
    ys = [p[1] for r in pts for p in r]
    minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
    ss = 3  # super-échantillonnage pour l'anticrénelage
    s = min(max_w / (maxx - minx or 1), max_h / (maxy - miny or 1))
    w, h = int((maxx - minx) * s) + 20, int((maxy - miny) * s) + 20
    big = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    for r in pts:
        poly = [((x - minx) * s * ss + 10 * ss, (y - miny) * s * ss + 10 * ss) for x, y in r]
        if len(poly) >= 3:
            d.polygon(poly, fill=(*color, 255), outline=WHITE, width=3 * ss)
    img = big.resize((w, h), Image.LANCZOS)
    # petits pays : un cercle de repère pour qu'ils restent visibles
    if w < 60 or h < 60:
        ring = Image.new("RGBA", (160, 160), (0, 0, 0, 0))
        ImageDraw.Draw(ring).ellipse((4, 4, 155, 155), outline=WHITE, width=6)
        ring.alpha_composite(img, ((160 - w) // 2, (160 - h) // 2))
        img = ring
    return shadowed(img, radius=14, offset=8)


def check_icon(size: int, color=GREEN) -> Image.Image:
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((0, 0, size - 1, size - 1), fill=color)
    w = max(4, size // 9)
    d.line([(size * 0.27, size * 0.53), (size * 0.44, size * 0.69), (size * 0.74, size * 0.34)], fill=WHITE, width=w,
           joint="curve")
    return im


def cross_icon(size: int) -> Image.Image:
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((0, 0, size - 1, size - 1), fill=RED)
    w, a, b = max(4, size // 9), size * 0.32, size * 0.68
    d.line([(a, a), (b, b)], fill=WHITE, width=w)
    d.line([(a, b), (b, a)], fill=WHITE, width=w)
    return im


# ---------- timeline ----------
@dataclass
class Seg:
    kind: str      # question | end
    start: float
    q_len: float   # durée de la phase question
    a_len: float   # durée de la phase réponse
    idx: int = 0

    @property
    def end(self) -> float:
        return self.start + self.q_len + self.a_len


def timeline(quiz: dict, cfg: dict, voice_lens: list[tuple[float, float]]) -> tuple[list[Seg], float]:
    r = cfg["render"]
    segs, t = [], 0.0
    for i, q in enumerate(quiz["questions"]):
        vq, va = voice_lens[i]
        base = r["sec_per_question"] + (0.6 if q["type"] in ("odd_one_out", "higher_lower") else 0)
        if i == 0 and r.get("q1_seconds"):  # accroche « punch » : 1re réponse avant 3 s (récompense rapide)
            base = float(r["q1_seconds"]) + (0.4 if q["type"] in ("odd_one_out", "higher_lower") else 0)
        # rythme propre à une question (longues : les premières vont plus vite, voir longform « opening »)
        q_len = max(float(q.get("sec") or base), vq + 1.3)
        a_len = max(float(q.get("reveal_sec") or r["reveal_seconds"]), va + 0.35)
        segs.append(Seg("question", t, q_len, a_len, i))
        t += q_len + a_len
    segs.append(Seg("end", t, r["end_seconds"], 0))
    return segs, t + r["end_seconds"]


# ---------- dessin ----------
class Renderer:
    SIZE = (W, H)

    def __init__(self, quiz: dict, cfg: dict, hook: str, segs: list[Seg], total: float):
        self.q, self.cfg, self.hook, self.segs, self.total = quiz, cfg, hook, segs, total
        self.tr = T(quiz["lang"])
        self.accent = TYPE_ACCENT.get(quiz["type"], (255, 196, 0))
        self.n = len(quiz["questions"])
        self._first: Image.Image | None = None

    # -- éléments communs --
    def header(self, d: ImageDraw.ImageDraw, i: int, q: dict):
        label = self.tr["question_n"].format(i + 1, self.n)
        f = font(40, "ExtraBold")
        w = int(f.getlength(label)) + 60
        x0 = 70
        d.rounded_rectangle((x0, TOP, x0 + w, TOP + 70), 35, fill=(255, 255, 255, 235))
        text_center(d, (x0 + w / 2, TOP + 36), label, f, fill=INK)
        tier = self.tr["tier_" + q["tier"]]
        tw = int(f.getlength(tier)) + 60
        x1 = W - 130 - tw
        d.rounded_rectangle((x1, TOP, x1 + tw, TOP + 70), 35, fill=(*TIER_COLOR[q["tier"]], 255))
        text_center(d, (x1 + tw / 2, TOP + 36), tier, f)
        # points de progression
        gap = 34
        sx = W / 2 - (self.n - 1) * gap / 2 - 30
        for k in range(self.n):
            c = (*self.accent, 255) if k < i else ((255, 255, 255, 255) if k == i else (255, 255, 255, 70))
            r = 9 if k == i else 7
            cx = sx + k * gap
            d.ellipse((cx - r, TOP + 100 - r, cx + r, TOP + 100 + r), fill=c)

    def prompt(self, d, text: str, y: int = 400):
        lines, f = wrap(text, W - 220, 70)
        lh = f.size * 1.12
        y0 = y - (len(lines) - 1) * lh / 2
        for k, line in enumerate(lines):
            text_center(d, (W / 2 - 30, y0 + k * lh), line, f, stroke=6)

    def timer(self, canvas: Image.Image, frac_left: float, secs_left: float):
        d = ImageDraw.Draw(canvas)
        y, x0, x1 = 1045, 90, W - 150
        d.rounded_rectangle((x0, y - 14, x1, y + 14), 14, fill=(255, 255, 255, 50))
        col = RED if secs_left <= 1.0 else self.accent
        xe = x0 + (x1 - x0) * max(0.0, frac_left)
        if xe > x0 + 28:
            d.rounded_rectangle((x0, y - 14, xe, y + 14), 14, fill=(*col, 255))
        n = max(1, math.ceil(secs_left))
        pulse = 1 + 0.12 * max(0.0, 1 - ((secs_left % 1) / 0.25)) if secs_left > 0 else 1
        r = int(46 * pulse)
        cx = W / 2 - 30
        d.ellipse((cx - r, y - r, cx + r, y + r), fill=(*col, 255), outline=WHITE, width=5)
        text_center(d, (cx, y + 2), str(n), font(int(50 * pulse), "Black"))

    def options(self, canvas: Image.Image, q: dict, t_in: float, revealed: float | None):
        opts = q["options"]
        bw, bh, gx, gy = 440, 150, 30, 30
        x0 = (W - 60 - (2 * bw + gx)) / 2
        y0 = 1110
        for k, label in enumerate(opts):
            col, row = k % 2, k // 2
            appear = ease_out_back((t_in - 0.12 - 0.07 * k) / 0.3)
            if appear <= 0:
                continue
            bx = x0 + col * (bw + gx)
            by = y0 + row * (bh + gy) + (1 - min(1, appear)) * 80
            layer = Image.new("RGBA", (bw + 40, bh + 40), (0, 0, 0, 0))
            ld = ImageDraw.Draw(layer)
            fill, txt = (255, 255, 255, 240), INK
            if revealed is not None:
                if k == q["answer"]:
                    fill, txt = (*GREEN, 255), WHITE
                else:
                    fill, txt = (255, 255, 255, 90), (60, 60, 80)
            ld.rounded_rectangle((20, 20, 20 + bw, 20 + bh), 32, fill=fill)
            letter = "ABCD"[k]
            ld.ellipse((40, 20 + bh / 2 - 30, 100, 20 + bh / 2 + 30), fill=(*self.accent, 255) if revealed is None else (255, 255, 255, 200))
            text_center(ld, (70, 20 + bh / 2 + 1), letter, font(34, "Black"), fill=INK)
            # place réelle entre la pastille et le bord : 318 px (avant, « Mozambique » touchait le bord)
            tw = bw - 122
            lines, f = wrap(label, tw, 46, "ExtraBold")
            while f.size > 24 and max(f.getlength(x) for x in lines) > tw:
                f = font(f.size - 2, "ExtraBold")
            lh = f.size * 1.1
            for j, line in enumerate(lines):
                text_center(ld, (110 + tw / 2, 20 + bh / 2 + (j - (len(lines) - 1) / 2) * lh), line, f, fill=txt)
            scale = 1.0
            if revealed is not None and k == q["answer"]:
                scale = 1 + 0.08 * math.sin(min(1, revealed / 0.35) * math.pi)
                layer.alpha_composite(check_icon(64), (bw - 30, 0))
            paste_center(canvas, layer, bx + bw / 2, by + bh / 2, scale * min(1.0, 0.85 + 0.15 * appear),
                         alpha=min(1, max(0, appear)))

    # -- visuels par type --
    def visual(self, canvas: Image.Image, q: dict, t_in: float, frac: float, revealed: float | None):
        v = q["visual"]
        cy = 760
        pop = ease_out_back(t_in / 0.32)
        if v["kind"] in ("flag", "flag_label"):
            labelled = v["kind"] == "flag_label"
            img = flag_img(v["code"], 700 if labelled else 760, 330 if labelled else 420)
            paste_center(canvas, img, W / 2 - 30, cy - (50 if labelled else 0), pop)
            if labelled:
                d = ImageDraw.Draw(canvas)
                f = fit_font(v["label"], W - 260, 64)
                text_center(d, (W / 2 - 30, cy + 175), v["label"], f, fill=(*self.accent, 255), stroke=6)
        elif v["kind"] == "flag_zoom":
            if revealed is None:
                zoom = 4.2 - 2.6 * ease_out(frac)
                zoom = round(zoom * 10) / 10
                img = zoom_crop(v["code"], zoom, round(v["zoom_seed"], 3), 760, 440)
            else:
                img = flag_img(v["code"], 760, 440)
            paste_center(canvas, img, W / 2 - 30, cy, pop if revealed is None else 1 + 0.05 * math.sin(min(1, revealed / 0.3) * math.pi))
        elif v["kind"] == "photo":  # voiture entière, jamais recadrée
            from .render169 import photo_fit

            k = 1.0 if revealed is None else 1 + 0.04 * math.sin(min(1, revealed / 0.3) * math.pi)
            img = photo_fit(v["file"], (), 470)
            if img.width > 860:
                img = img.resize((860, round(img.height * 860 / img.width)), Image.LANCZOS)
            paste_center(canvas, img, W / 2 - 30, 722, pop * k)
            text_center(ImageDraw.Draw(canvas), (W / 2 - 30, 722 + img.height / 2 + 20), v.get("credit", ""),
                        font(20, "SemiBold"), fill=(225, 225, 235), stroke=2)
        elif v["kind"] == "shape":
            col = GREEN if revealed is not None else self.accent
            img = shape_img(v["code"], 700, 460, col)
            paste_center(canvas, img, W / 2 - 30, cy, pop)
        elif v["kind"] == "pair":
            self.pair(canvas, q, t_in, revealed)
        elif v["kind"] == "grid":
            self.grid(canvas, q, t_in, revealed)
        elif v["kind"] == "duel":
            self.duel(canvas, q, t_in, revealed)
        elif v["kind"] == "word":
            self.word(canvas, v, pop, revealed)

    def word(self, canvas, v, pop, revealed):
        """Nom du pays à trous (missing_letters / first_two_letters) ; à la réponse : nom complet + drapeau."""
        text = v["full"] if revealed is not None else v["text"]
        f = fit_font(text, W - 300, 110, min_size=44)
        card = Image.new("RGBA", (W - 200, 300), (0, 0, 0, 0))
        cd = ImageDraw.Draw(card)
        cd.rounded_rectangle((0, 0, W - 201, 299), 40, fill=(255, 255, 255, 240))
        text_center(cd, ((W - 200) / 2, 150 if not v.get("hint") else 125), text, f,
                    fill=GREEN if revealed is not None else INK)
        if v.get("hint") and revealed is None:
            text_center(cd, ((W - 200) / 2, 240), v["hint"].upper(), font(44, "ExtraBold"), fill=(*self.accent, 255))
        paste_center(canvas, shadowed(card), W / 2 - 30, 700, pop)
        if revealed is not None:
            img = flag_img(v["code"], 260, 160)
            paste_center(canvas, img, W / 2 - 30, 920, ease_out_back(min(1, revealed / 0.3)))

    def duel(self, canvas, q, t_in, revealed):
        """Deux drapeaux empilés : un vrai, un faux. Réponse A (haut) ou B (bas)."""
        d = ImageDraw.Draw(canvas)
        v = q["visual"]
        ys = [810, 1230]
        for k in range(2):
            pop = ease_out_back((t_in - 0.12 * k) / 0.32)
            is_real = k == v["real"]
            img = flag_img(v["code"], 700, 340) if is_real else fake_flag_img(v["code"], v["mode"], v["seed"], 700, 340)
            sc, alpha = pop, 1.0
            if revealed is not None:
                if is_real:
                    sc *= 1 + 0.07 * math.sin(min(1, revealed / 0.35) * math.pi)
                else:
                    alpha = 0.45
            cx = W / 2 - 30
            paste_center(canvas, img, cx, ys[k], sc, alpha=alpha)
            lx, ly = cx - img.width / 2 + 40, ys[k] - img.height / 2 + 40
            d.ellipse((lx - 50, ly - 50, lx + 50, ly + 50), fill=(*self.accent, 255), outline=WHITE, width=6)
            text_center(d, (lx, ly + 2), q["options"][k], font(56, "Black"), fill=INK)
            if revealed is not None:
                tag = self.tr["real"] if is_real else self.tr["fake"]
                col = GREEN if is_real else RED
                layer = Image.new("RGBA", (420, 130), (0, 0, 0, 0))
                ld = ImageDraw.Draw(layer)
                ld.rounded_rectangle((10, 10, 410, 120), 30, fill=(*col, 235), outline=WHITE, width=6)
                text_center(ld, (210, 66), tag, font(72, "Black"))
                layer = layer.rotate(-8 if is_real else 8, resample=Image.BICUBIC, expand=True)
                paste_center(canvas, layer, cx, ys[k], ease_out_back(revealed / 0.3))

    def pair(self, canvas, q, t_in, revealed):
        d = ImageDraw.Draw(canvas)
        v = q["visual"]
        xs = [W / 2 - 30 - 230, W / 2 - 30 + 230]
        for k, code in enumerate(v["codes"]):
            pop = ease_out_back((t_in - 0.1 * k) / 0.32)
            img = flag_img(code, 380, 260)
            sc = pop
            if revealed is not None and k == q["answer"]:
                sc *= 1 + 0.07 * math.sin(min(1, revealed / 0.35) * math.pi)
            paste_center(canvas, img, xs[k], 700, sc, alpha=1 if revealed is None or k == q["answer"] else 0.45)
            lines, f = wrap(q["options"][k], 400, 50, "ExtraBold")
            for j, line in enumerate(lines):
                text_center(d, (xs[k], 900 + j * 56), line, f, stroke=5)
            if revealed is not None:
                col = GREEN if k == q["answer"] else (200, 200, 210)
                text_center(d, (xs[k], 1040), v["values"][k], font(64, "Black"), fill=col, stroke=6)
                if k == q["answer"]:
                    canvas.alpha_composite(check_icon(90), (int(xs[k] - 45), 1100))
        # VS
        d.ellipse((W / 2 - 30 - 58, 700 - 58, W / 2 - 30 + 58, 700 + 58), fill=(*self.accent, 255), outline=WHITE, width=6)
        text_center(d, (W / 2 - 30, 702), "VS", font(46, "Black"), fill=INK)
        if revealed is not None and q.get("note"):
            text_center(d, (W / 2 - 30, 1240), q["note"], font(28, "Medium"), fill=(220, 220, 235))

    def grid(self, canvas, q, t_in, revealed):
        d = ImageDraw.Draw(canvas)
        v = q["visual"]
        cell_w, cell_h = 420, 330
        x0, y0 = W / 2 - 30 - cell_w / 2 - 15, 700
        for k, code in enumerate(v["codes"]):
            cx = x0 + (k % 2) * (cell_w + 30)
            cyy = y0 + (k // 2) * (cell_h + 40)
            pop = ease_out_back((t_in - 0.08 * k) / 0.3)
            dim = revealed is not None and k != q["answer"]
            sc = pop
            if revealed is not None and k == q["answer"]:
                sc *= 1 + 0.08 * math.sin(min(1, revealed / 0.35) * math.pi)
            paste_center(canvas, flag_img(code, 330, 200), cx, cyy, sc, alpha=0.4 if dim else 1)
            lines, f = wrap(q["options"][k], 400, 42, "ExtraBold")
            for j, line in enumerate(lines):
                text_center(d, (cx, cyy + 140 + j * 46), line, f, fill=(255, 255, 255) if not dim else (150, 150, 170), stroke=5)
            text_center(d, (cx - 175, cyy - 110), "ABCD"[k], font(40, "Black"), fill=(*self.accent, 255), stroke=5)
            if revealed is not None and k == q["answer"]:
                canvas.alpha_composite(check_icon(84), (int(cx + 120), int(cyy - 140)))

    # -- écrans --
    def question_frame(self, seg: Seg, t: float) -> Image.Image:
        q = self.q["questions"][seg.idx]
        canvas = bg_frame(self.accent, t)
        d = ImageDraw.Draw(canvas)
        t_in = t - seg.start
        revealed = None if t_in < seg.q_len else t_in - seg.q_len
        frac = min(1.0, t_in / seg.q_len)
        # 1re question : tout est déjà affiché dès l'image 0 (pas d'animation d'entrée, pas de carte d'accroche)
        t_anim = t_in + (2.0 if seg.idx == 0 else 0.0)
        # 18/12 (Nils) : seule l'ouverture change entre classic et punch ; après hook_seconds, vidéo identique.
        hk = self.cfg["render"]["hook_seconds"]
        punch = self.cfg["render"].get("hook_design") == "punch" and seg.idx == 0 and t < hk + 0.25
        if seg.idx == 0 and t < hk and not punch:
            self.hook_banner(canvas, t)
        elif not (punch and t < hk):
            self.header(d, seg.idx, q)
        if not (punch and t_in < self.PUNCH_ZOOM_S * 0.7):  # image 0 punch : un seul objet géant + le défi
            self.prompt(d, q["prompt"], y=400 + 32 * (1 - ease_out((t - hk) / 0.25)) if punch else 400)
        self.visual(canvas, q, t_anim, frac, revealed)
        if q["visual"]["kind"] not in ("pair", "grid", "duel"):
            self.options(canvas, q, t_anim, revealed)
        if revealed is None:
            if q["visual"]["kind"] in ("pair", "grid", "duel"):
                self.timer_small(canvas, 1 - frac, seg.q_len - t_in)
            else:
                self.timer(canvas, 1 - frac, seg.q_len - t_in)
        if punch:
            canvas = self.punch_in(canvas, t_in)
            if t < hk:
                self.hook_stamp(canvas, t_in)
        return canvas

    # -- accroche « punch » (17/12, doctrine Hook : voir le coffre, Projet/Hook et 3 premières secondes) --
    HOT = ("%", "IMPOSSIBLE", "INSANE", "FAIL", "SECOND", "ONLY", "NOBODY", "GENIUS")

    def hook_stamp(self, canvas: Image.Image, t_in: float):
        """Défi en très gros sur une ligne, lisible dès l'image 0 (pas d'entrée depuis le vide) + échelle de difficulté."""
        text = self.hook.upper()
        f = fit_font(text, W - 320, 74, min_size=54)
        words = text.split()
        widths = [f.getlength(w_ + " ") for w_ in words]
        bw, bh = int(sum(widths) - f.getlength(" ")) + 90, int(f.size * 1.12) + 40
        layer = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        ld.rounded_rectangle((0, 0, bw - 1, bh - 1), 36, fill=WHITE, outline=(*self.accent, 255), width=8)
        x = 45
        for w_, wd in zip(words, widths):
            hot = any(c.isdigit() for c in w_) or any(h in w_ for h in self.HOT)
            ld.text((x, bh / 2 + 2), w_, font=f, fill=RED if hot else INK, anchor="lm")
            x += wd
        sc = 1.0 + 0.07 * (1 - ease_out(t_in / 0.22)) + 0.012 * math.sin(t_in * 9)
        paste_center(canvas, shadowed(layer.rotate(-2, resample=Image.BICUBIC, expand=True)), W / 2 - 30,
                     TOP + 45, sc)
        self.ladder(canvas, TOP + 127, t_in)

    def ladder(self, canvas: Image.Image, y: float, t_in: float):
        """Promesse de progression : une case par question, couleur de son niveau (facile -> impossible)."""
        d = ImageDraw.Draw(canvas)
        n, gap = self.n, 14
        cw = min(120, (W - 520 - gap * (n - 1)) / n)
        last = self.q["questions"][-1].get("tier", "hard")
        lf = font(30, "Black")
        bars = n * cw + (n - 1) * gap
        x0 = W / 2 - 30 - (bars + 22 + lf.getlength(self.tr["tier_" + last])) / 2  # cases + mot centrés ensemble
        for k, qq in enumerate(self.q["questions"]):
            col = TIER_COLOR.get(qq.get("tier", "easy"), WHITE)
            xa = x0 + k * (cw + gap)
            on = k == 0 and int(t_in * 4) % 2 == 0
            d.rounded_rectangle((xa, y - 14, xa + cw, y + 14), 14, fill=(*col, 255 if k == 0 else 150),
                                outline=WHITE if on else None, width=4)
        d.text((x0 + n * cw + (n - 1) * gap + 22, y + 2), self.tr["tier_" + last], font=lf, anchor="lm",
               fill=(*TIER_COLOR.get(last, WHITE), 255), stroke_width=4, stroke_fill=INK)

    PUNCH_ZOOM_S = 0.5

    def punch_in(self, canvas: Image.Image, t_in: float) -> Image.Image:
        """Image 0 : caméra serrée sur le visuel (drapeau, carte…) qui recule en 0,5 s jusqu'au cadrage normal.
        L'image 0 montre donc un seul objet géant + le défi, puis tout le quiz apparaît en mouvement."""
        # le cadre entier reste visible à l'image 0 : carte de lettres 880 px, photo 860 px, drapeau 760 px
        kind = self.q["questions"][0]["visual"]["kind"]
        z = 1.0 + {"word": 0.14, "photo": 0.16}.get(kind, 0.32) * (1 - ease_out(t_in / self.PUNCH_ZOOM_S))
        if z <= 1.001:
            return canvas
        cw, ch = int(W / z), int(H / z)
        ax, ay = W / 2 - 30, 760  # centre du visuel principal
        x0 = int(min(max(ax - cw / 2, 0), W - cw))
        y0 = int(min(max(ay - ch / 2, 0), H - ch))
        return canvas.crop((x0, y0, x0 + cw, y0 + ch)).resize((W, H), Image.BILINEAR)

    def timer_small(self, canvas, frac_left, secs_left):
        d = ImageDraw.Draw(canvas)
        y, x0, x1 = 515, 140, W - 200
        d.rounded_rectangle((x0, y - 10, x1, y + 10), 10, fill=(255, 255, 255, 50))
        col = RED if secs_left <= 1.0 else self.accent
        xe = x0 + (x1 - x0) * max(0.0, frac_left)
        if xe > x0 + 20:
            d.rounded_rectangle((x0, y - 10, xe, y + 10), 10, fill=(*col, 255))

    def hook_banner(self, canvas: Image.Image, t: float):
        """Accroche en bandeau à la place de l'en-tête : la question reste visible derrière."""
        f = fit_font(self.hook.upper(), W - 300, 64, min_size=36)
        layer = Image.new("RGBA", (W - 200, 120), (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        ld.rounded_rectangle((0, 0, W - 201, 119), 36, fill=(*self.accent, 255))
        text_center(ld, ((W - 200) / 2, 60), self.hook.upper(), f, fill=INK)
        paste_center(canvas, layer.rotate(-1.5, resample=Image.BICUBIC, expand=True), W / 2 - 30, TOP + 60,
                     1 + 0.03 * math.sin(t * 8))

    def hook_overlay(self, canvas: Image.Image, t: float):
        hk = self.cfg["render"]["hook_seconds"]
        a = min(1.0, (hk - t) / 0.25)
        sc = ease_out_back(t / 0.3)
        lines, f = wrap(self.hook.upper(), W - 200, 92, max_lines=3)
        lh = f.size * 1.1
        layer = Image.new("RGBA", (W, int(lh * len(lines) + 120)), (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        ld.rounded_rectangle((50, 10, W - 110, layer.height - 10), 40, fill=(*self.accent, 255))
        for k, line in enumerate(lines):
            text_center(ld, (W / 2 - 30, 60 + lh / 2 + k * lh - 4), line, f, fill=INK)
        layer = layer.rotate(-2.5, resample=Image.BICUBIC, expand=True)
        paste_center(canvas, layer, W / 2, 400, sc, alpha=a)

    def end_frame(self, seg: Seg, t: float) -> Image.Image:
        canvas = bg_frame(self.accent, t)
        d = ImageDraw.Draw(canvas)
        te = t - seg.start
        p = ease_out_back(te / 0.35)
        lines, f = wrap(self.tr["end_1"], W - 220, 96, max_lines=2)
        for k, line in enumerate(lines):
            layer = Image.new("RGBA", (W, 140), (0, 0, 0, 0))
            text_center(ImageDraw.Draw(layer), (W / 2, 70), line, f, stroke=8)
            paste_center(canvas, layer, W / 2 - 30, 560 + k * 110, p)
        score = f"?/{self.n}"
        paste_center(canvas, self._pill(score, 150), W / 2 - 30, 860, ease_out_back((te - 0.15) / 0.35))
        lines, f = wrap(self.tr["end_2"], W - 260, 70, max_lines=2)
        for k, line in enumerate(lines):
            text_center(d, (W / 2 - 30, 1080 + k * 80), line, f, fill=(*self.accent, 255), stroke=6)
        # bandeau « abonne-toi » (il faut 1 000 abonnés pour monétiser)
        fl = ease_out_back((te - 0.35) / 0.35)
        if fl > 0:
            cta = self.tr["next_part"].format(self.q["part"] + 1) if self.q.get("part") else self.tr["follow"]
            lines, f = wrap(cta, W - 300, 58, max_lines=2)
            bh = int(f.size * 1.15 * len(lines) + 70)
            layer = Image.new("RGBA", (W - 200, bh), (0, 0, 0, 0))
            ld = ImageDraw.Draw(layer)
            ld.rounded_rectangle((0, 0, W - 201, bh - 1), 36, fill=(*RED, 255), outline=WHITE, width=6)
            for k, line in enumerate(lines):
                text_center(ld, ((W - 200) / 2, 35 + f.size * 0.58 + k * f.size * 1.15), line, f)
            pulse = 1 + 0.04 * math.sin(te * 6)
            paste_center(canvas, shadowed(layer), W / 2 - 30, 1290, fl * pulse)
        text_center(d, (W / 2 - 30, 1440), self.q.get("sources") or self.tr["sources"], font(24, "Medium"), fill=(200, 200, 220))
        # boucle : fondu vers la première image
        lf = self.cfg["render"]["loop_fade"]
        if self.total - t < lf and self._first is not None:
            k = 1 - (self.total - t) / lf
            canvas = Image.blend(canvas, self._first, max(0.0, min(1.0, k)))
        return canvas

    def _pill(self, text: str, size: int) -> Image.Image:
        f = font(size, "Black")
        w = int(f.getlength(text)) + 120
        im = Image.new("RGBA", (w, size + 80), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((0, 0, w - 1, size + 79), 50, fill=WHITE)
        text_center(d, (w / 2, (size + 80) / 2), text, f, fill=INK)
        return shadowed(im)

    def frame(self, t: float) -> Image.Image:
        for seg in self.segs:
            if seg.kind == "question" and seg.start <= t < seg.end:
                return self.question_frame(seg, t)
        return self.end_frame(self.segs[-1], t)

    def render(self, wav: Path, out: Path) -> Path:
        self._first = self.question_frame(self.segs[0], 0.0).convert("RGBA")
        nframes = int(round(self.total * FPS))
        cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{self.SIZE[0]}x{self.SIZE[1]}", "-r", str(FPS),
               "-i", "-", "-i", str(wav), "-map", "0:v", "-map", "1:a",
               "-c:v", "libx264", "-preset", self.cfg["render"].get("preset", "medium"), "-crf", "19",
               "-pix_fmt", "yuv420p", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "192k",
               "-ar", "48000", "-shortest", "-movflags", "+faststart", str(out)]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        try:
            for i in range(nframes):
                proc.stdin.write(self.frame(i / FPS).convert("RGB").tobytes())
        finally:
            proc.stdin.close()
            proc.wait()
        if proc.returncode != 0:
            raise RuntimeError("FFmpeg a échoué")
        return out
