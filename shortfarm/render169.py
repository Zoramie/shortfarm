"""Rendu natif 16:9 (1920x1080) pour la compilation longue.

Avant : chaque manche était le Short vertical posé au centre d'un fond flouté (2/3 de l'écran perdus,
texte minuscule sur TV/ordi). Ici la mise en page est pensée pour le paysage : visuel à gauche,
question + 4 réponses à droite, bandeau de manche en haut, écran de fin de manche avec score.
Réutilise tout le dessin du rendu Short (drapeaux, formes, icônes, animations) ; seules les positions changent.
"""
from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from .config import ROOT
from .iq import iq_img, opt_img
from .render import (GREEN, INK, RED, TIER_COLOR, TOP, W, WHITE, Renderer, Seg, check_icon, ease_out, ease_out_back,
                     fake_flag_img, fit_font, flag_img, font, paste_center, shadowed, shape_img, text_center, wrap,
                     zoom_crop)

LW, LH = 1920, 1080
TOPB = 46                  # haut du bandeau
LX = 560                   # centre du panneau visuel (gauche)
RX0, RX1 = 1070, 1840      # panneau question/réponses (droite)


# 17/12 (comparaison avec le leader Quiz Blitz, 174 k vues en 6 j) : caractères gros, gras et en couleur qui
# remplissent la carte, au lieu de petits caractères noirs perdus dans le blanc.
ODD_INK = [(230, 57, 70), (29, 110, 230), (245, 130, 0), (130, 60, 220), (0, 150, 110), (220, 40, 140)]
# fond de la carte « calcul » : une couleur vive différente à chaque question (texte blanc lisible sur toutes)
BIG_COLORS = [(38, 99, 235), (219, 39, 119), (124, 58, 237), (234, 88, 12), (13, 128, 122)]


@lru_cache(maxsize=8)
def _oddgrid(common: str, odd: str, cols: int, rows: int, r: int, c: int, revealed: bool, w: int, h: int,
             shadow: bool, pop: bool = False):
    card = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(card)
    d.rounded_rectangle((0, 0, w - 1, h - 1), 40, fill=(255, 255, 255, 245))
    pad = 30
    cw, ch = (w - 2 * pad) / cols, (h - 2 * pad) / rows
    ink = ODD_INK[(ord(common) + ord(odd)) % len(ODD_INK)]
    edge = tuple(int(x * 0.55) for x in ink)
    f = font(int(min(cw * 1.05, ch * 0.92)), "Black")
    sw = max(2, int(f.size / 28))
    for i in range(rows):
        for j in range(cols):
            x, y = pad + (j + 0.5) * cw, pad + (i + 0.5) * ch
            is_odd = (i, j) == (r, c)
            if is_odd and revealed:
                rad = min(cw, ch) * 0.55
                d.ellipse((x - rad, y - rad, x + rad, y + rad), fill=(46, 204, 113, 255))
            if is_odd and revealed:
                fill, stroke = (255, 255, 255), (20, 110, 60)
            elif is_odd and pop:  # miniature seulement : l'intrus saute aux yeux (code des leaders)
                fill, stroke = (255, 210, 0), (150, 90, 0)
            else:
                fill, stroke = ink, edge
            d.text((x, y + f.size * 0.03), odd if is_odd else common, font=f, anchor="mm", fill=fill,
                   stroke_width=sw, stroke_fill=stroke)
    return shadowed(card) if shadow else card


def oddgrid_img(v: dict, revealed: bool, w: int = 1700, h: int = 650, shadow: bool = False,
                pop: bool = False) -> Image.Image:
    """Grille « trouve l'intrus » (thème odd80) : dessinée une fois par question puis réutilisée (cache)."""
    return _oddgrid(v["common"], v["odd"], v["cols"], v["rows"], v["r"], v["c"], revealed, w, h, shadow, pop)


def photo_path(name: str) -> Path:
    """Photo d'un animal (« lion ») ou d'une collection (« cars70/opel-gt », photosets.py)."""
    return ROOT / "assets" / ("photosets" if "/" in name else "animals") / f"{name}.jpg"


@lru_cache(maxsize=8)
def photo_card(name: str, w: int, h: int, radius: int = 30, border: int = 8, shadow: bool = True) -> Image.Image:
    """Photo recadrée (cover) en carte arrondie à bord blanc et ombre portée."""
    im = Image.open(photo_path(name)).convert("RGB")
    iw, ih = w - 2 * border, h - 2 * border
    k = max(iw / im.width, ih / im.height)
    cov = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
    x0, y0 = (cov.width - iw) // 2, max(0, int((cov.height - ih) * 0.3))  # un peu vers le haut : la tête reste
    cov = cov.crop((x0, y0, x0 + iw, y0 + ih))
    if im.width / im.height < 1.2:  # photo en hauteur (girafe, pingouin) : entière, sur la même photo floutée
        bg = cov.resize((iw // 8, ih // 8)).filter(ImageFilter.GaussianBlur(4)).resize((iw, ih), Image.BICUBIC)
        k = ih / im.height
        fit = im.resize((round(im.width * k), ih), Image.LANCZOS)
        bg.paste(fit, ((iw - fit.width) // 2, 0))
        cov = bg
    im = cov
    card = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(card).rounded_rectangle((0, 0, w - 1, h - 1), radius, fill=(255, 255, 255, 255))
    m = Image.new("L", (iw, ih), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, iw - 1, ih - 1), radius - border, fill=255)
    card.paste(im, (border, border), m)
    return shadowed(card, radius=14, offset=8) if shadow else card


@lru_cache(maxsize=2)
def photo_full(name: str) -> Image.Image:
    """Photo plein écran pour la réponse (22/12) : cover si la photo est en paysage, sinon entière sur elle-même
    floutée. Bas assombri pour le nom et l'info."""
    im = Image.open(photo_path(name)).convert("RGB")
    k = max(LW / im.width, LH / im.height)
    cov = im.resize((math.ceil(im.width * k), math.ceil(im.height * k)), Image.LANCZOS)
    x0, y0 = (cov.width - LW) // 2, int((cov.height - LH) * 0.3)
    cov = cov.crop((x0, y0, x0 + LW, y0 + LH))
    if im.width / im.height < 1.25:
        bg = cov.resize((LW // 8, LH // 8)).filter(ImageFilter.GaussianBlur(5)).resize((LW, LH), Image.BICUBIC)
        fit = im.resize((round(im.width * LH / im.height), LH), Image.LANCZOS)
        bg.paste(fit, ((LW - fit.width) // 2, 0))
        cov = bg
    shade = Image.new("L", (1, LH), 0)
    for y in range(LH):
        shade.putpixel((0, y), int(215 * max(0.0, (y - 620) / (LH - 620))) if y > 620 else 0)
    return Image.composite(Image.new("RGB", (LW, LH), (8, 10, 24)), cov, shade.resize((LW, LH))).convert("RGBA")


def _tupled(hide) -> tuple:
    return tuple(tuple(b) for b in hide or ())


@lru_cache(maxsize=4)
def photo_whole(name: str, hide: tuple = ()) -> Image.Image:
    """Photo entière, jamais recadrée (01/01). `hide` : zones où le nom se lit, floutées tant qu'on cherche."""
    im = Image.open(photo_path(name)).convert("RGB")
    for x, y, w, h in hide:
        box = (int(x * im.width), int(y * im.height), int((x + w) * im.width), int((y + h) * im.height))
        part = im.crop(box)
        m = Image.new("L", part.size, 0)
        pad = max(3, min(part.size) // 8)
        ImageDraw.Draw(m).rounded_rectangle((pad, pad, part.width - pad, part.height - pad), pad * 2, fill=255)
        im.paste(part.filter(ImageFilter.GaussianBlur(max(7, part.height / 4))), box[:2],
                 m.filter(ImageFilter.GaussianBlur(pad / 2)))
    return im


@lru_cache(maxsize=2)
def photo_backdrop(name: str) -> Image.Image:
    """Fond : la même photo, floutée et assombrie. La voiture reste le seul sujet de l'écran."""
    im = photo_whole(name)
    k = max(LW / im.width, LH / im.height) / 10
    sm = im.resize((math.ceil(im.width * k), math.ceil(im.height * k)), Image.BILINEAR)
    sm = sm.crop(((sm.width - LW // 10) // 2, (sm.height - LH // 10) // 2,
                  (sm.width - LW // 10) // 2 + LW // 10, (sm.height - LH // 10) // 2 + LH // 10))
    sm = sm.filter(ImageFilter.GaussianBlur(5)).resize((LW, LH), Image.BICUBIC)
    return Image.blend(sm, Image.new("RGB", (LW, LH), (8, 10, 24)), 0.62).convert("RGBA")


@lru_cache(maxsize=6)
def photo_fit(name: str, hide: tuple, h: int) -> Image.Image:
    """Photo entière à la hauteur h (bord blanc en carte, sans bord en plein écran)."""
    im = photo_whole(name, hide)
    k = min(h / im.height, LW / im.width)
    im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
    if h >= LH:
        return im.convert("RGBA")
    card = Image.new("RGBA", (im.width + 16, im.height + 16), (0, 0, 0, 0))
    ImageDraw.Draw(card).rounded_rectangle((0, 0, card.width - 1, card.height - 1), 26, fill=(255, 255, 255, 255))
    m = Image.new("L", im.size, 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, im.width - 1, im.height - 1), 18, fill=255)
    card.paste(im, (8, 8), m)
    return card


@lru_cache(maxsize=8)
def logo_card(name: str, w: int, h: int, radius: int = 30, border: int = 0, shadow: bool = True,
              pad: float = 0.14) -> Image.Image:
    """Logo-symbole (PNG transparent Commons) centré entier sur une carte blanche arrondie à ombre portée."""
    lg = Image.open(ROOT / "assets" / "logos" / f"{name}.png").convert("RGBA")
    bb = lg.getbbox()  # on rogne le vide autour du symbole
    if bb:
        lg = lg.crop(bb)
    iw, ih = int(w * (1 - 2 * pad)), int(h * (1 - 2 * pad))
    k = min(iw / lg.width, ih / lg.height)
    lg = lg.resize((max(1, round(lg.width * k)), max(1, round(lg.height * k))), Image.LANCZOS)
    card = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(card).rounded_rectangle((0, 0, w - 1, h - 1), radius, fill=(255, 255, 255, 255))
    if border:
        ImageDraw.Draw(card).rounded_rectangle((0, 0, w - 1, h - 1), radius, outline=(225, 228, 236), width=border)
    card.alpha_composite(lg, ((w - lg.width) // 2, (h - lg.height) // 2))
    return shadowed(card, radius=14, offset=8) if shadow else card


@lru_cache(maxsize=4)
def background169(accent: tuple) -> Image.Image:
    bh = 1400
    top, bot = (18, 16, 48), (52, 24, 92)
    grad = Image.new("RGB", (1, bh))
    for y in range(bh):
        f = y / bh
        grad.putpixel((0, y), tuple(int(top[i] + (bot[i] - top[i]) * f) for i in range(3)))
    bg = grad.resize((LW, bh)).convert("RGBA")
    blobs = Image.new("RGBA", (LW, bh), (0, 0, 0, 0))
    d = ImageDraw.Draw(blobs)
    for (x, y, r, c, a) in [(250, 250, 420, accent, 70), (1500, 500, 520, (90, 60, 255), 80),
                            (900, 1150, 460, (255, 60, 140), 55), (1750, 1250, 380, accent, 55)]:
        d.ellipse((x - r, y - r, x + r, y + r), fill=(*c, a))
    bg.alpha_composite(blobs.filter(ImageFilter.GaussianBlur(160)))
    dots = Image.new("RGBA", (LW, bh), (0, 0, 0, 0))
    dd = ImageDraw.Draw(dots)
    for yy in range(0, bh, 54):
        for xx in range(0, LW, 54):
            dd.ellipse((xx, yy, xx + 4, yy + 4), fill=(255, 255, 255, 18))
    bg.alpha_composite(dots)
    return bg


@lru_cache(maxsize=2)
def decor169(name: str, dim: float) -> Image.Image:
    """Décor photo du thème (18/12, Nils : salle de géo, bureau de prof de maths…), 10 % plus grand que l'image
    pour pouvoir glisser lentement. Bords assombris (vignette) pour que les cartes et textes restent lisibles."""
    im = Image.open(ROOT / "assets" / "decor" / name).convert("RGB")
    W, H = int(LW * 1.1), int(LH * 1.1)
    im = im.resize((W, H), Image.LANCZOS) if im.size != (W, H) else im
    mask = Image.new("L", (W // 8, H // 8), 0)
    md = ImageDraw.Draw(mask)
    md.ellipse((-W // 40, -H // 40, W // 8 + W // 40, H // 8 + H // 40), fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(W // 60)).resize((W, H), Image.BICUBIC)
    dark = Image.new("RGB", (W, H), (0, 0, 0))
    vign = Image.composite(im, Image.blend(im, dark, 0.55), mask)
    return Image.blend(vign, dark, 1 - dim).convert("RGBA")


# 26/12 : énigmes illustrées (riddles.py). Cadre de la scène dans l'écran.
SW, SH = 1536, 864
SX, SY = (LW - SW) // 2, 146


def _marks(v: dict) -> tuple:
    return tuple(tuple(m) for m in v["marks"])


@lru_cache(maxsize=2)
def _scene_src(name: str) -> Image.Image:
    return Image.open(ROOT / "assets" / "riddles" / f"{name}.jpg").convert("RGB")


@lru_cache(maxsize=2)
def scene_img(name: str) -> Image.Image:
    return _scene_src(name).resize((SW, SH), Image.LANCZOS)


@lru_cache(maxsize=1)
def scene_mask() -> Image.Image:
    m = Image.new("L", (SW, SH), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, SW - 1, SH - 1), 20, fill=255)
    return m


@lru_cache(maxsize=2)
def scene_spot(name: str, marks: tuple) -> Image.Image:
    """Réponse : tout s'assombrit sauf l'indice."""
    im = scene_img(name)
    m = Image.new("L", (SW // 4, SH // 4), 0)
    d = ImageDraw.Draw(m)
    for x, y, rx, ry in marks:
        x, y, rx, ry = x * m.width, y * m.height, rx * m.width * 1.1, ry * m.height * 1.1
        d.ellipse((x - rx, y - ry, x + rx, y + ry), fill=255)
    m = m.filter(ImageFilter.GaussianBlur(3)).resize((SW, SH), Image.BICUBIC)
    return Image.composite(im, im.point(lambda p: int(p * 0.5)), m)


@lru_cache(maxsize=2)
def scene_lens(name: str, mark: tuple, size: int = 380) -> Image.Image:
    im = _scene_src(name)
    x, y, rx, ry = mark[0] * im.width, mark[1] * im.height, mark[2] * im.width, mark[3] * im.height
    r = max(rx, ry) * 1.05
    x, y = min(max(x, r), im.width - r), min(max(y, r), im.height - r)
    big = im.crop((int(x - r), int(y - r), int(x + r), int(y + r))).resize((size, size), Image.LANCZOS)
    m = Image.new("L", (size * 2, size * 2), 0)
    ImageDraw.Draw(m).ellipse((0, 0, size * 2 - 1, size * 2 - 1), fill=255)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(big, (0, 0), m.resize((size, size), Image.LANCZOS))
    ImageDraw.Draw(out).ellipse((3, 3, size - 4, size - 4), outline=(255, 214, 0), width=12)
    return shadowed(out)


@lru_cache(maxsize=16)
def _letter(ch: str, col: tuple) -> Image.Image:
    b = Image.new("RGBA", (176, 176), (0, 0, 0, 0))
    ImageDraw.Draw(b).ellipse((4, 4, 171, 171), fill=(*col, 255), outline=WHITE, width=12)
    text_center(ImageDraw.Draw(b), (88, 91), ch, font(104, "Black"))
    return shadowed(b.resize((88, 88), Image.LANCZOS))


def bg169(accent: tuple, t: float, decor: dict | None = None) -> Image.Image:
    if decor:  # 18/12 (Nils) : décor fixe. Le travelling lent avançait par sauts d'un pixel et repartait à chaque
        # question (décalage visible) : on cadre le centre de l'image, sans mouvement.
        bg = decor169(decor["file"], float(decor.get("dim", 1.0)))
        ox, oy = (bg.width - LW) // 2, (bg.height - LH) // 2
        return bg.crop((ox, oy, ox + LW, oy + LH)).copy()
    bg = background169(accent)
    off = int((math.sin(t * 0.3) * 0.5 + 0.5) * (bg.height - LH))
    return bg.crop((0, off, LW, off + LH)).copy()


class LandscapeRenderer(Renderer):
    SIZE = (LW, LH)

    @property
    def rnd(self) -> dict:
        return self.q.get("round") or {}

    # -- bandeau --
    def header(self, d, i, q):
        r = self.rnd
        f = font(38, "ExtraBold")
        left = (f"{r.get('label', 'ROUND')} {r['i'] + 1}/{r['n']} · {r['name'].upper()}" if r else "")
        x = 60
        if left:
            w = int(f.getlength(left)) + 60
            d.rounded_rectangle((x, TOPB, x + w, TOPB + 66), 33, fill=(*self.accent, 255))
            text_center(d, (x + w / 2, TOPB + 34), left, f, fill=INK)
            x += w + 20
        qn = f"QUESTION {r.get('q_offset', 0) + i + 1}/{r.get('q_total', self.n)}"
        w = int(f.getlength(qn)) + 60
        d.rounded_rectangle((x, TOPB, x + w, TOPB + 66), 33, fill=(255, 255, 255, 235))
        text_center(d, (x + w / 2, TOPB + 34), qn, f, fill=INK)
        tier = q.get("tier_label") or self.tr["tier_" + q["tier"]]
        tw = int(f.getlength(tier)) + 60
        d.rounded_rectangle((LW - 60 - tw, TOPB, LW - 60, TOPB + 66), 33, fill=(*TIER_COLOR[q["tier"]], 255))
        text_center(d, (LW - 60 - tw / 2, TOPB + 34), tier, f)
        # progression dans la manche
        gap = 30
        sx = LW / 2 - (self.n - 1) * gap / 2
        for k in range(self.n):
            c = (*self.accent, 255) if k < i else ((255, 255, 255, 255) if k == i else (255, 255, 255, 70))
            rr = 8 if k == i else 6
            d.ellipse((sx + k * gap - rr, 1046 - rr, sx + k * gap + rr, 1046 + rr), fill=c)

    def hook_banner(self, canvas, t):
        """Ouverture de manche : grand bandeau à la place de l'en-tête (la question reste lisible)."""
        text = self.hook.upper()
        f = fit_font(text, LW - 500, 70, min_size=44)
        layer = Image.new("RGBA", (int(f.getlength(text)) + 120, 112), (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        ld.rounded_rectangle((0, 0, layer.width - 1, 111), 40, fill=(*self.accent, 255), outline=WHITE, width=5)
        text_center(ld, (layer.width / 2, 58), text, f, fill=INK)
        paste_center(canvas, shadowed(layer.rotate(-1.5, resample=Image.BICUBIC, expand=True)), LW / 2, 80,
                     ease_out_back(t / 0.35) * (1 + 0.02 * math.sin(t * 8)))

    # -- question --
    def full_width(self, q) -> bool:
        v = q["visual"]
        return v["kind"] in ("pair", "grid", "duel", "scene") or bool(v.get("open") or v.get("big"))

    def prompt(self, d, text, y=None):
        q = self._cur
        if self.full_width(q):
            lines, f = wrap(text, LW - 300, 66)
            cx, y = LW / 2, 200
        else:
            lines, f = wrap(text, RX1 - RX0, 62)
            cx, y = (RX0 + RX1) / 2, 230
        lh = f.size * 1.12
        y0 = y - (len(lines) - 1) * lh / 2
        ink = (self.cfg["render"].get("decor") or {}).get("ink")  # décor clair (feuille) : texte à l'encre
        for k, line in enumerate(lines):
            if ink:
                text_center(d, (cx, y0 + k * lh), line, f, fill=tuple(ink), stroke=7, stroke_fill=(255, 250, 235))
            else:
                text_center(d, (cx, y0 + k * lh), line, f, stroke=6)

    def timer(self, canvas, frac_left, secs_left):
        d = ImageDraw.Draw(canvas)
        y, x0, x1 = 940, LX - 400, LX + 400
        d.rounded_rectangle((x0, y - 13, x1, y + 13), 13, fill=(255, 255, 255, 50))
        col = RED if secs_left <= 1.0 else self.accent
        xe = x0 + (x1 - x0) * max(0.0, frac_left)
        if xe > x0 + 26:
            d.rounded_rectangle((x0, y - 13, xe, y + 13), 13, fill=(*col, 255))
        n = max(1, math.ceil(secs_left))
        pulse = 1 + 0.12 * max(0.0, 1 - ((secs_left % 1) / 0.25)) if secs_left > 0 else 1
        r = int(44 * pulse)
        d.ellipse((LX - r, y - r, LX + r, y + r), fill=(*col, 255), outline=WHITE, width=5)
        text_center(d, (LX, y + 2), str(n), font(int(48 * pulse), "Black"))

    def timer_small(self, canvas, frac_left, secs_left):
        d = ImageDraw.Draw(canvas)
        y, x0, x1 = 985, 300, LW - 300
        d.rounded_rectangle((x0, y - 11, x1, y + 11), 11, fill=(255, 255, 255, 50))
        col = RED if secs_left <= 1.0 else self.accent
        xe = x0 + (x1 - x0) * max(0.0, frac_left)
        if xe > x0 + 22:
            d.rounded_rectangle((x0, y - 11, xe, y + 11), 11, fill=(*col, 255))
        n = max(1, math.ceil(secs_left))
        d.ellipse((x1 + 30, y - 34, x1 + 98, y + 34), fill=(*col, 255), outline=WHITE, width=4)
        text_center(d, (x1 + 64, y + 2), str(n), font(38, "Black"))

    def option_tiles(self, canvas, q, t_in, revealed):
        """Réponses en images (énigmes de logique) : 4 cases en 2 x 2 à droite."""
        w, h = 372, 268
        for k, tile in enumerate(q["visual"]["tiles"]):
            appear = ease_out_back((t_in - 0.12 - 0.07 * k) / 0.3)
            if appear <= 0:
                continue
            good = revealed is not None and k == q["answer"]
            b = opt_img(tile, w, h, (*GREEN, 90) if good else (255, 255, 255, 250)).copy()
            if good:
                base = Image.new("RGBA", b.size, (0, 0, 0, 0))
                ImageDraw.Draw(base).rounded_rectangle((0, 0, w - 1, h - 1), 28, fill=(222, 250, 232, 255),
                                                       outline=(*GREEN, 255), width=12)
                base.alpha_composite(b)
                b = base
            bd = ImageDraw.Draw(b)
            bd.ellipse((12, 12, 72, 72), fill=(*self.accent, 255) if not good else (*GREEN, 255))
            text_center(bd, (42, 43), "ABCD"[k], font(36, "Black"), fill=INK if not good else WHITE)
            if good:
                b.alpha_composite(check_icon(70), (w - 86, 14))
            sc = 1 + 0.05 * math.sin(min(1, revealed / 0.35) * math.pi) if good else min(1.0, appear)
            paste_center(canvas, b, RX0 + w / 2 + (k % 2) * (w + 26), 462 + (k // 2) * (h + 24), sc,
                         alpha=0.35 if revealed is not None and not good else min(1, max(0, appear)))

    def options(self, canvas, q, t_in, revealed):
        if q["visual"].get("tiles"):
            return self.option_tiles(canvas, q, t_in, revealed)
        bw, bh, gy = RX1 - RX0, 118, 22
        y0 = 420
        for k, label in enumerate(q["options"]):
            appear = ease_out_back((t_in - 0.12 - 0.07 * k) / 0.3)
            if appear <= 0:
                continue
            bx = RX0 + (1 - min(1, appear)) * 80
            by = y0 + k * (bh + gy)
            layer = Image.new("RGBA", (bw + 40, bh + 40), (0, 0, 0, 0))
            ld = ImageDraw.Draw(layer)
            fill, txt = (255, 255, 255, 240), INK
            if revealed is not None:
                fill, txt = ((*GREEN, 255), WHITE) if k == q["answer"] else ((255, 255, 255, 90), (60, 60, 80))
            ld.rounded_rectangle((20, 20, 20 + bw, 20 + bh), 30, fill=fill)
            ld.ellipse((44, 20 + bh / 2 - 32, 108, 20 + bh / 2 + 32),
                       fill=(*self.accent, 255) if revealed is None else (255, 255, 255, 200))
            text_center(ld, (76, 20 + bh / 2 + 1), "ABCD"[k], font(36, "Black"), fill=INK)
            lines, f = wrap(label, bw - 200, 50, "ExtraBold")
            lh = f.size * 1.1
            for j, line in enumerate(lines):
                ld.text((140, 20 + bh / 2 + (j - (len(lines) - 1) / 2) * lh), line, font=f, fill=txt, anchor="lm")
            scale = 1.0
            if revealed is not None and k == q["answer"]:
                scale = 1 + 0.05 * math.sin(min(1, revealed / 0.35) * math.pi)
                layer.alpha_composite(check_icon(70), (bw - 70, 20 + (bh - 70) // 2))
            paste_center(canvas, layer, bx + bw / 2, by + bh / 2, scale * min(1.0, 0.9 + 0.1 * appear),
                         alpha=min(1, max(0, appear)))

    def visual(self, canvas, q, t_in, frac, revealed):
        v = q["visual"]
        cy = 560
        pop = ease_out_back(t_in / 0.32)
        if v["kind"] in ("flag", "flag_label"):
            labelled = v["kind"] == "flag_label"
            img = flag_img(v["code"], 820, 420 if labelled else 520)
            paste_center(canvas, img, LX, cy - (50 if labelled else 0), pop)
            if labelled:
                f = fit_font(v["label"], 860, 72)
                text_center(ImageDraw.Draw(canvas), (LX, cy + 235), v["label"], f, fill=(*self.accent, 255), stroke=6)
        elif v["kind"] == "flag_zoom":
            if revealed is None:
                zoom = round((4.2 - 2.6 * ease_out(frac)) * 10) / 10
                img = zoom_crop(v["code"], zoom, round(v["zoom_seed"], 3), 820, 520)
                sc = pop
            else:
                img = flag_img(v["code"], 820, 520)
                sc = 1 + 0.05 * math.sin(min(1, revealed / 0.3) * math.pi)
            paste_center(canvas, img, LX, cy, sc)
        elif v["kind"] == "photo":  # 18/12 : vraie photo (animaux), crédit de l'auteur sous l'image
            sc = pop if revealed is None else 1 + 0.04 * math.sin(min(1, revealed / 0.3) * math.pi)
            paste_center(canvas, photo_card(v["file"], 960, 690), LX - 10, cy - 60, sc)
            text_center(ImageDraw.Draw(canvas), (LX, cy + 303), v.get("credit", ""), font(22, "SemiBold"),
                        fill=(235, 235, 240), stroke=3)
        elif v["kind"] == "logo":  # 18/12 : logo-symbole sur carte blanche, mention de marque sous la carte
            sc = pop if revealed is None else 1 + 0.04 * math.sin(min(1, revealed / 0.3) * math.pi)
            paste_center(canvas, logo_card(v["file"], 760, 560), LX, cy - 10, sc)
            text_center(ImageDraw.Draw(canvas), (LX, cy + 308), v.get("credit", ""), font(22, "SemiBold"),
                        fill=(235, 235, 240), stroke=3)
        elif v["kind"] == "iq":  # 26/12 : énigme de logique dessinée (iq.py)
            sol = None if revealed is None else v["tiles"][q["answer"]] if v.get("tiles") else q["options"][q["answer"]]
            paste_center(canvas, shadowed(iq_img(v, solution=sol)), LX, cy - 15, pop)
        elif v["kind"] == "shape":
            img = shape_img(v["code"], 800, 560, GREEN if revealed is not None else self.accent)
            paste_center(canvas, img, LX, cy, pop)
        elif v["kind"] == "word":
            if v.get("big"):
                self.word_big(canvas, q, t_in, pop, revealed)
            else:
                self.word(canvas, v, pop, revealed)
        elif v["kind"] == "oddgrid":
            paste_center(canvas, oddgrid_img(v, revealed is not None, shadow=True), LW / 2, 598, pop)
        elif v["kind"] == "pair":
            self.pair(canvas, q, t_in, revealed)
        elif v["kind"] == "grid":
            self.grid(canvas, q, t_in, revealed)
        elif v["kind"] == "duel":
            self.duel(canvas, q, t_in, revealed)

    def word(self, canvas, v, pop, revealed):
        if v.get("open"):
            return self.word_open(canvas, v, pop, revealed)
        text = v["full"] if revealed is not None else v["text"]
        cw, ch = 900, 300
        f = fit_font(text, cw - 80, 110, min_size=44)
        card = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        cd = ImageDraw.Draw(card)
        cd.rounded_rectangle((0, 0, cw - 1, ch - 1), 40, fill=(255, 255, 255, 240))
        text_center(cd, (cw / 2, 150 if not v.get("hint") else 125), text, f,
                    fill=GREEN if revealed is not None else INK)
        if v.get("hint") and revealed is None:
            text_center(cd, (cw / 2, 240), v["hint"].upper(), font(44, "ExtraBold"), fill=(*self.accent, 255))
        paste_center(canvas, shadowed(card), LX, 470, pop)
        if revealed is not None and v.get("code"):  # pas de drapeau pour un calcul (thème maths)
            paste_center(canvas, flag_img(v["code"], 300, 180), LX, 760, ease_out_back(min(1, revealed / 0.3)))

    def word_big(self, canvas, q, t_in, pop, revealed):
        """Calcul en très grand sur toute la largeur, couleur vive différente à chaque question, réponses en 2 x 2.

        23/12 : l'ancien écran (petite carte blanche à gauche, réponses à droite) laissait la moitié de l'image vide.
        Les longues de maths qui percent montrent le calcul en grand au centre et changent de couleur sans arrêt."""
        v = q["visual"]
        text = v["full"] if revealed is not None else v["text"]
        idx = self.q["questions"].index(q)
        cw, ch = 1640, 350
        card = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        cd = ImageDraw.Draw(card)
        cd.rounded_rectangle((0, 0, cw - 1, ch - 1), 54, outline=WHITE, width=10,
                             fill=(*(GREEN if revealed is not None else BIG_COLORS[idx % len(BIG_COLORS)]), 255))
        text_center(cd, (cw / 2, ch / 2 + 4), text, fit_font(text, cw - 140, 230, min_size=90))
        paste_center(canvas, shadowed(card), LW / 2, 450, pop)
        bw, bh = 800, 132
        for k, label in enumerate(q["options"]):
            appear = ease_out_back((t_in - 0.12 - 0.07 * k) / 0.3)
            if appear <= 0:
                continue
            good = revealed is not None and k == q["answer"]
            fill, txt = (255, 255, 255, 250), INK
            if revealed is not None:
                fill, txt = ((*GREEN, 255), WHITE) if good else ((255, 255, 255, 110), (60, 60, 80))
            b = Image.new("RGBA", (bw + 20, bh + 20), (0, 0, 0, 0))
            bd = ImageDraw.Draw(b)
            bd.rounded_rectangle((10, 10, 10 + bw, 10 + bh), bh // 2, fill=fill)
            bd.ellipse((22, 22, bh - 2, bh - 2), fill=(*RED, 255) if revealed is None else (255, 255, 255, 200))
            text_center(bd, (bh / 2 + 10, bh / 2 + 12), "ABCD"[k], font(58, "Black"),
                        fill=WHITE if revealed is None else INK)
            text_center(bd, (bw / 2 + 50, bh / 2 + 13), label, fit_font(label, bw - 280, 84, "Black"), fill=txt)
            if good:
                b.alpha_composite(check_icon(84), (bw - 100, 34))
            sc = 1 + 0.05 * math.sin(min(1, revealed / 0.35) * math.pi) if good else min(1.0, appear)
            paste_center(canvas, b, LW / 2 + (-420 if k % 2 == 0 else 420), 722 + (k // 2) * 152, sc,
                         alpha=min(1, max(0, appear)))

    def word_open(self, canvas, v, pop, revealed):
        """Question ouverte (15/12, « sans voyelles ») : pas de choix A/B/C/D qui donneraient la réponse, le nom à
        trous en très grand au centre (lisible sur une télé), puis nom complet + drapeau à la réponse."""
        text = v["full"] if revealed is not None else v["text"]
        cw, ch = 1500, 330
        f = fit_font(text, cw - 100, 170, min_size=60)
        card = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        cd = ImageDraw.Draw(card)
        cd.rounded_rectangle((0, 0, cw - 1, ch - 1), 44, fill=(255, 255, 255, 245))
        text_center(cd, (cw / 2, ch / 2 + 4), text, f, fill=GREEN if revealed is not None else INK)
        y = 540 if revealed is None else 450
        paste_center(canvas, shadowed(card), LW / 2, y, pop)
        if revealed is not None:
            paste_center(canvas, flag_img(v["code"], 420, 260), LW / 2, 790, ease_out_back(min(1, revealed / 0.3)))

    def pair(self, canvas, q, t_in, revealed):
        d = ImageDraw.Draw(canvas)
        v = q["visual"]
        xs, y = [LW / 2 - 460, LW / 2 + 460], 520
        for k, code in enumerate(v["codes"]):
            sc = ease_out_back((t_in - 0.1 * k) / 0.32)
            if revealed is not None and k == q["answer"]:
                sc *= 1 + 0.06 * math.sin(min(1, revealed / 0.35) * math.pi)
            paste_center(canvas, flag_img(code, 620, 360), xs[k], y, sc,
                         alpha=1 if revealed is None or k == q["answer"] else 0.45)
            lines, f = wrap(q["options"][k], 640, 58, "ExtraBold")
            for j, line in enumerate(lines):
                text_center(d, (xs[k], y + 250 + j * 64), line, f, stroke=5)
            if revealed is not None:
                col = GREEN if k == q["answer"] else (200, 200, 210)
                text_center(d, (xs[k], y + 370), v["values"][k], font(70, "Black"), fill=col, stroke=6)
                if k == q["answer"]:
                    canvas.alpha_composite(check_icon(96), (int(xs[k] + 230), int(y - 230)))
        d.ellipse((LW / 2 - 70, y - 70, LW / 2 + 70, y + 70), fill=(*self.accent, 255), outline=WHITE, width=6)
        text_center(d, (LW / 2, y + 2), "VS", font(56, "Black"), fill=INK)
        if revealed is not None and q.get("note"):
            text_center(d, (LW / 2, 1000), q["note"], font(30, "Medium"), fill=(220, 220, 235))

    def grid(self, canvas, q, t_in, revealed):
        d = ImageDraw.Draw(canvas)
        v = q["visual"]
        if v.get("hide"):  # 18/12 : 4 drapeaux sosies sans nom, en 2 x 2 et en grand (sinon trop petits pour juger)
            for k, code in enumerate(v["codes"]):
                cx, cy = LW / 2 + (-390 if k % 2 == 0 else 390), 425 + (k // 2) * 350
                dim = revealed is not None and k != q["answer"]
                sc = ease_out_back((t_in - 0.08 * k) / 0.3)
                if revealed is not None and k == q["answer"]:
                    sc *= 1 + 0.06 * math.sin(min(1, revealed / 0.35) * math.pi)
                paste_center(canvas, flag_img(code, 540, 320), cx, cy, sc, alpha=0.35 if dim else 1)
                bx = cx - 300
                d.ellipse((bx - 38, cy - 38, bx + 38, cy + 38), fill=(*self.accent, 255), outline=WHITE, width=5)
                text_center(d, (bx, cy + 1), "ABCD"[k], font(44, "Black"), fill=INK)
                if revealed is not None and k == q["answer"]:  # le nom du pays est dans l'info sous la réponse
                    canvas.alpha_composite(check_icon(84), (int(cx + 220), int(cy - 200)))
            return
        n = len(v["codes"])
        step = (LW - 240) / n
        for k, code in enumerate(v["codes"]):
            cx, cy = 120 + step * (k + 0.5), 540
            dim = revealed is not None and k != q["answer"]
            sc = ease_out_back((t_in - 0.08 * k) / 0.3)
            if revealed is not None and k == q["answer"]:
                sc *= 1 + 0.07 * math.sin(min(1, revealed / 0.35) * math.pi)
            paste_center(canvas, flag_img(code, int(step) - 60, 260), cx, cy, sc, alpha=0.4 if dim else 1)
            if not (v.get("hide") and revealed is None):  # drapeaux sans nom : les noms n'apparaissent qu'à la réponse
                lines, f = wrap(q["options"][k], int(step) - 40, 46, "ExtraBold")
                for j, line in enumerate(lines):
                    text_center(d, (cx, cy + 200 + j * 50), line, f, fill=WHITE if not dim else (150, 150, 170),
                                stroke=5)
            d.ellipse((cx - 32, cy - 220, cx + 32, cy - 156), fill=(*self.accent, 255), outline=WHITE, width=4)
            text_center(d, (cx, cy - 187), "ABCD"[k], font(36, "Black"), fill=INK)
            if revealed is not None and k == q["answer"]:
                canvas.alpha_composite(check_icon(84), (int(cx + step / 2 - 110), int(cy - 230)))

    def duel(self, canvas, q, t_in, revealed):
        d = ImageDraw.Draw(canvas)
        v = q["visual"]
        xs, y = [LW / 2 - 450, LW / 2 + 450], 560
        for k in range(2):
            is_real = k == v["real"]
            img = flag_img(v["code"], 760, 440) if is_real else fake_flag_img(v["code"], v["mode"], v["seed"], 760, 440)
            sc, alpha = ease_out_back((t_in - 0.12 * k) / 0.32), 1.0
            if revealed is not None:
                if is_real:
                    sc *= 1 + 0.06 * math.sin(min(1, revealed / 0.35) * math.pi)
                else:
                    alpha = 0.45
            paste_center(canvas, img, xs[k], y, sc, alpha=alpha)
            lx, ly = xs[k], y + img.height / 2 + 10
            d.ellipse((lx - 50, ly - 50, lx + 50, ly + 50), fill=(*self.accent, 255), outline=WHITE, width=6)
            text_center(d, (lx, ly + 2), q["options"][k], font(56, "Black"), fill=INK)
            if revealed is not None:
                tag, col = (self.tr["real"], GREEN) if is_real else (self.tr["fake"], RED)
                layer = Image.new("RGBA", (440, 140), (0, 0, 0, 0))
                ld = ImageDraw.Draw(layer)
                ld.rounded_rectangle((10, 10, 430, 130), 30, fill=(*col, 235), outline=WHITE, width=6)
                text_center(ld, (220, 72), tag, font(80, "Black"))
                layer = layer.rotate(-8 if is_real else 8, resample=Image.BICUBIC, expand=True)
                paste_center(canvas, layer, xs[k], y, ease_out_back(revealed / 0.3))

    def question_frame(self, seg: Seg, t: float) -> Image.Image:
        q = self.q["questions"][seg.idx]
        self._cur = q
        if q.get("two_step"):
            return self.two_step_frame(seg, q, t - seg.start)
        if q["visual"]["kind"] == "photo" and t - seg.start >= seg.q_len:
            return self.photo_reveal(seg, q, t - seg.start - seg.q_len)
        if q["visual"]["kind"] == "scene":
            return self.scene_frame(seg, q, t)
        canvas = bg169(self.accent, t, self.cfg["render"].get("decor"))
        d = ImageDraw.Draw(canvas)
        t_in = t - seg.start
        revealed = None if t_in < seg.q_len else t_in - seg.q_len
        frac = min(1.0, t_in / seg.q_len)
        if seg.idx == 0 and t < self.cfg["render"]["hook_seconds"]:
            self.hook_banner(canvas, t)
        else:
            self.header(d, seg.idx, q)
        self.prompt(d, q["prompt"])
        self.visual(canvas, q, t_in, frac, revealed)
        if not self.full_width(q):
            self.options(canvas, q, t_in, revealed)
        if revealed is None:
            (self.timer_small if self.full_width(q) else self.timer)(canvas, 1 - frac, seg.q_len - t_in)
        elif q.get("fact"):
            self.fact(canvas, q["fact"], revealed)
        return canvas

    # -- voitures en deux temps (carquiz.py) --
    def two_step_header(self, d, i, q, mid: str, fill, ink=INK):
        """Numéro à gauche, points en jeu au centre, niveau à droite : tout sur une ligne, hors de la voiture."""
        f = font(40, "ExtraBold")
        num = f"CAR {self.rnd.get('q_offset', 0) + i + 1}/{self.rnd.get('q_total', self.n)}"
        tier = self.tr["tier_" + q["tier"]]
        for text, col, c, side in ((num, WHITE, INK, 0), (mid, fill, ink, 1), (tier, TIER_COLOR[q["tier"]], WHITE, 2)):
            if not text:
                continue
            w = int(f.getlength(text)) + 64
            x = (60, (LW - w) / 2, LW - 60 - w)[side]
            d.rounded_rectangle((x, 34, x + w, 106), 36, fill=(*col[:3], 255), outline=(*INK, 255), width=4)
            text_center(d, (x + w / 2, 71), text, f, fill=c)

    def clock(self, d, cx, cy, secs_left, total):
        """Compte à rebours rond : un seul repère, loin de la voiture."""
        col = RED if secs_left <= 2.0 else self.accent
        r = 62
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(*INK, 235))
        d.arc((cx - r + 5, cy - r + 5, cx + r - 5, cy + r - 5), -90, -90 + 360 * max(0.0, secs_left / total),
              fill=(*col, 255), width=13)
        text_center(d, (cx, cy + 3), str(max(1, math.ceil(secs_left))), font(58, "Black"))

    def two_step_frame(self, seg, q, t_in):
        from .carquiz import POINTS

        name, hide = q["visual"]["file"], _tupled(q["visual"].get("hide"))
        solos = self.cfg["render"].get("solo_seconds") or [6.0]
        solo = float(q.get("solo_sec") or solos[min(self.rnd.get("i", 0), len(solos) - 1)])
        canvas = photo_backdrop(name).copy()
        d = ImageDraw.Draw(canvas)
        if t_in < solo:  # 1. la voiture seule, entière, plein écran
            full = photo_fit(name, hide, LH)
            z = q.get("zoom")
            if z:  # détail tenu 40 % du temps, puis recul jusqu'à la voiture entière (coordonnées réelles, sans saut)
                p = min(1.0, max(0.0, (t_in / solo - 0.4) / 0.4))
                p = p * p * (3 - 2 * p)
                src = photo_whole(name, hide)
                fw = z[2] ** (1 - p)
                x0 = min(max(0.0, z[0] * (1 - p) + 0.5 * p - fw / 2), 1 - fw) * src.width
                y0 = min(max(0.0, z[1] * (1 - p) + 0.5 * p - fw / 2), 1 - fw) * src.height
                full = src.resize(full.size, Image.BICUBIC, box=(x0, y0, x0 + fw * src.width, y0 + fw * src.height))
            dx = (1 - ease_out(min(1.0, t_in / 0.4))) * LW
            canvas.paste(full, (int((LW - full.width) / 2 + dx), (LH - full.height) // 2))
            self.two_step_header(d, seg.idx, q, f"{'ZOOM ROUND' if z else 'NAME IT NOW'}: {POINTS} POINTS", (255, 214, 0))
            self.clock(d, LW - 100, LH - 100, solo - t_in, solo)
            if seg.idx == 0 and self.rnd.get("i") and t_in < self.cfg["render"]["hook_seconds"]:
                self.hook_banner(canvas, t_in)
            return canvas
        h1, cy1 = 640, 452
        if t_in < seg.q_len:  # 2. elle rétrécit vers le haut, les 4 réponses arrivent dessous
            te = t_in - solo
            a = ease_out(min(1.0, te / 0.4))
            im = photo_fit(name, hide, h1)
            sc = 1 + (1 - a) * (LH / h1 - 1)
            paste_center(canvas, im, LW / 2, LH / 2 + (cy1 - LH / 2) * a, sc if a < 1 else 1.0)
            self.two_step_header(d, seg.idx, q, "WITH CHOICES: 1 POINT", WHITE)
            self.wide_options(canvas, q, te - 0.15, None)
            self.clock(d, LW - 150, cy1, seg.q_len - t_in, seg.q_len - solo)
            return canvas
        rev = t_in - seg.q_len  # 3. réponse : la voiture entière (nom visible), son nom en grand, une info
        im = photo_fit(name, (), 700)
        paste_center(canvas, im, LW / 2, 478, 1.0)
        self.two_step_header(d, seg.idx, q, "", WHITE)
        text = q["options"][q["answer"]].upper()
        f = fit_font(text, LW - 420, 88)
        lay = Image.new("RGBA", (int(f.getlength(text)) + 190, 130), (0, 0, 0, 0))
        ld = ImageDraw.Draw(lay)
        ld.rounded_rectangle((0, 0, lay.width - 1, 129), 44, fill=(*GREEN, 255), outline=WHITE, width=6)
        lay.alpha_composite(check_icon(70), (34, 30))
        text_center(ld, (lay.width / 2 + 42, 67), text, f)
        paste_center(canvas, shadowed(lay), LW / 2, 888, 0.8 + 0.2 * ease_out_back(min(1, rev / 0.3)))
        if q.get("fact") and rev > 0.35:
            text_center(d, (LW / 2, 1003), q["fact"], fit_font(q["fact"], LW - 200, 50, min_size=34), stroke=5)
        text_center(d, (LW / 2, 1056), q["visual"].get("credit", ""), font(20, "SemiBold"), fill=(215, 215, 225))
        return canvas

    def wide_options(self, canvas, q, t_in, revealed):
        """4 réponses larges en 2 x 2 sous la photo : « 1976 Oldsmobile Cutlass Supreme » tient sur une ligne."""
        w, h = 860, 108
        f = min((fit_font(x, w - h - 44, 50) for x in q["options"]), key=lambda x: x.size)  # même taille pour les 4
        for k, label in enumerate(q["options"]):
            appear = ease_out_back((t_in - 0.07 * k) / 0.3)
            if appear <= 0:
                continue
            b = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            bd = ImageDraw.Draw(b)
            bd.rounded_rectangle((0, 0, w - 1, h - 1), 34, fill=(255, 255, 255, 250), outline=(*INK, 255), width=4)
            bd.ellipse((14, 14, h - 14, h - 14), fill=(*self.accent, 255))
            text_center(bd, (h / 2, h / 2 + 2), "ABCD"[k], font(48, "Black"), fill=INK)
            bd.text((h + 12, h / 2 + 2), label, font=f, fill=INK, anchor="lm")
            paste_center(canvas, b, LW / 2 + (-1, 1)[k % 2] * (w / 2 + 14), 862 + (k // 2) * (h + 20),
                         min(1.0, appear), alpha=min(1, max(0, appear)))

    def scene_frame(self, seg, q, t):
        """Énigme illustrée (26/12) : scène en 1536 x 864, question au-dessus, minuteur et coup de pouce en dessous.
        Rien ne couvre jamais les pieds ni le sol, où se cachent souvent les indices."""
        v, r = q["visual"], self.rnd
        t_in = t - seg.start
        revealed = None if t_in < seg.q_len else t_in - seg.q_len
        canvas = bg169(self.accent, t, self.cfg["render"].get("decor")).convert("RGBA")
        d = ImageDraw.Draw(canvas)
        sc = scene_img(v["file"])
        if revealed is not None:
            a = ease_out(min(1, revealed / 0.4))
            sc = Image.blend(sc, scene_spot(v["file"], _marks(v)), a)
        d.rounded_rectangle((SX - 8, SY - 8, SX + SW + 8, SY + SH + 8), 26, fill=WHITE)
        canvas.paste(sc, (SX, SY), scene_mask())
        # bandeau : la question, puis la réponse et l'explication
        good = "ABC"[q["answer"]]
        text = q["prompt"] if revealed is None else f"{good}: {q['fact'].upper()}"
        f = fit_font(text, SW - 420, 68, min_size=40)
        w = max(900, int(f.getlength(text)) + 110)
        b = Image.new("RGBA", (w, 108), (0, 0, 0, 0))
        ImageDraw.Draw(b).rounded_rectangle((0, 0, w - 1, 107), 34, outline=WHITE, width=5,
                                            fill=(*(RED if revealed is None else GREEN), 255))
        text_center(ImageDraw.Draw(b), (w / 2, 56), text, f)
        paste_center(canvas, shadowed(b), LW / 2, 72,
                     ease_out_back(min(1, (t_in if revealed is None else revealed) / 0.3)))
        fn = font(40, "Black")
        num = f"{r.get('q_offset', 0) + seg.idx + 1}/{r.get('q_total', self.n)}"
        d.rounded_rectangle((24, 38, 184, 106), 34, fill=(255, 255, 255, 235))
        text_center(d, (104, 73), num, fn, fill=INK)
        tier = q.get("tier_label") or self.tr["tier_" + q["tier"]]
        ft = fit_font(tier, 190, 34, min_size=20)
        d.rounded_rectangle((LW - 234, 38, LW - 24, 106), 34, fill=(*TIER_COLOR[q["tier"]], 255))
        text_center(d, (LW - 129, 73), tier, ft)
        for k, (x, y) in enumerate(v["labels"]):
            s = ease_out_back((t_in - 0.25 - 0.12 * k) / 0.3)
            if s <= 0:
                continue
            ok = revealed is not None and k == q["answer"]
            if ok:
                s *= 1.25 + 0.05 * math.sin(revealed * 7)
            col = GREEN if ok else (RED if revealed is None else (120, 124, 140))
            paste_center(canvas, _letter("ABC"[k], col), SX + x * SW, SY + y * SH, s)
        if revealed is None:
            self.scene_timer(canvas, d, 1 - t_in / seg.q_len, seg.q_len - t_in, v["hint"])
        else:
            pulse = 1 + 0.05 * math.sin(revealed * 6)
            for m in _marks(v):
                k = ease_out_back(min(1, max(0, revealed - 0.2) / 0.35)) * pulse
                x, y, rx, ry = SX + m[0] * SW, SY + m[1] * SH, m[2] * SW * k, m[3] * SH * k
                if rx > 8 and ry > 8:
                    d.ellipse((x - rx - 5, y - ry - 5, x + rx + 5, y + ry + 5), outline=WHITE, width=16)
                    d.ellipse((x - rx, y - ry, x + rx, y + ry), outline=(255, 214, 0), width=9)
            z = ease_out_back(min(1, max(0, revealed - 1.0) / 0.4))
            if z > 0 and v.get("lens", True):  # loupe : le détail en grand, dans le coin opposé
                x, y, *_ = _marks(v)[0]
                paste_center(canvas, scene_lens(v["file"], _marks(v)[0]),
                             SX + (SW - 215 if x < 0.5 else 215), SY + (SH - 215 if y < 0.5 else 215), z)
        return canvas.convert("RGB")

    def scene_timer(self, canvas, d, frac, secs, hint):
        x0, x1, y = SX, SX + SW - 90, 1047
        col = RED if secs <= 3 else self.accent
        d.rounded_rectangle((x0, y - 25, x1, y + 25), 25, fill=(14, 16, 40, 235), outline=WHITE, width=3)
        xe = x0 + (x1 - x0) * max(0.0, frac)
        if xe > x0 + 50:
            d.rounded_rectangle((x0 + 3, y - 22, xe, y + 22), 22, fill=(*col, 255))
        if frac < 0.5:
            text_center(d, ((x0 + x1) / 2, y + 1), f"HINT: {hint}", fit_font(f"HINT: {hint}", 1100, 36), stroke=5)
        d.ellipse((x1 + 24, y - 32, x1 + 88, y + 32), fill=(*col, 255), outline=WHITE, width=4)
        text_center(d, (x1 + 56, y + 2), str(max(1, math.ceil(secs))), font(34, "Black"))

    def photo_reveal(self, seg, q, revealed):
        """Réponse = l'animal en plein écran, son nom en très grand et une info surprenante (22/12).

        Avant, la réponse gardait le même écran que la question (« Mammal · Worldwide » en bas) : rien à voir ni à
        apprendre pendant 2 à 3 s. Les leaders montrent la vraie image du sujet à la réponse."""
        canvas = photo_full(q["visual"]["file"]).copy()
        d = ImageDraw.Draw(canvas)
        self.header(d, seg.idx, q)
        name = q["options"][q["answer"]]
        f = fit_font(name.upper(), LW - 500, 120)
        w = int(f.getlength(name.upper()))
        lay = Image.new("RGBA", (w + 190, 170), (0, 0, 0, 0))
        ld = ImageDraw.Draw(lay)
        ld.rounded_rectangle((0, 0, lay.width - 1, 169), 50, fill=(*GREEN, 255), outline=WHITE, width=6)
        lay.alpha_composite(check_icon(84), (36, 43))
        text_center(ld, (w / 2 + 145, 88), name.upper(), f)
        paste_center(canvas, shadowed(lay), LW / 2, 800, 0.8 + 0.2 * ease_out_back(min(1, revealed / 0.3)))
        if q.get("fact"):
            text = q["fact"]
            text_center(d, (LW / 2, 948), text, fit_font(text, LW - 260, 58, min_size=34), stroke=5)
        d.text((LW - 40, 1010), q["visual"].get("credit", ""), font=font(20, "SemiBold"), fill=(225, 225, 230),
               anchor="rm", stroke_width=2, stroke_fill=(0, 0, 0))
        return canvas

    def fact(self, canvas, text, revealed):
        """Info sous la réponse (15/12, standards des leaders : la réponse reste 4-7 s avec une info à retenir)."""
        f = fit_font(text, LW - 360, 44, min_size=26)
        w = int(f.getlength(text)) + 90
        b = Image.new("RGBA", (w, 84), (0, 0, 0, 0))
        bd = ImageDraw.Draw(b)
        bd.rounded_rectangle((0, 0, w - 1, 83), 42, fill=(14, 16, 40, 225), outline=(*self.accent, 255), width=4)
        text_center(bd, (w / 2, 43), text, f, fill=(240, 240, 250))
        paste_center(canvas, b, LW / 2, 1008, 1.0, alpha=ease_out(min(1, max(0.0, (revealed - 0.25) / 0.35))))

    # -- fin de manche --
    def end_frame(self, seg: Seg, t: float) -> Image.Image:
        canvas = bg169(self.accent, t, self.cfg["render"].get("decor"))
        d = ImageDraw.Draw(canvas)
        te = t - seg.start
        r = self.rnd
        last = not r or r["i"] + 1 >= r["n"]
        title = (f"{r.get('label', 'ROUND')} {r['i'] + 1} COMPLETE!" if r and not last else self.tr["end_1"].upper())
        f = fit_font(title, LW - 300, 110)
        layer = Image.new("RGBA", (LW, 170), (0, 0, 0, 0))
        text_center(ImageDraw.Draw(layer), (LW / 2, 85), title, f, stroke=8)
        paste_center(canvas, layer, LW / 2, 250, ease_out_back(te / 0.35))
        total = r.get("q_total", self.n) if last else self.n
        if self.q["questions"][0].get("two_step"):
            from .carquiz import POINTS

            total = f"{total * POINTS} POINTS"
        # 25/12 : dernière conclusion = zones libres pour l'écran de fin YouTube, posé dans Studio
        # (vidéo suivante x 38-672, y 320-695 ; bouton d'abonnement x 1570-1890)
        cx = 1125 if last else LW / 2
        paste_center(canvas, self._pill(f"?/{total}", 170), cx, 500, ease_out_back((te - 0.15) / 0.35))
        text_center(d, (cx, 720), self.tr["end_2"], fit_font(self.tr["end_2"], 860 if last else LW - 400, 72),
                    fill=(*self.accent, 255), stroke=6)
        fl = ease_out_back((te - 0.35) / 0.35)
        if fl > 0:
            cta = f"NEXT: {r['next'].upper()}" if r and not last else "SUBSCRIBE FOR THE NEXT QUIZ"
            f2 = fit_font(cta, LW - 500, 64)
            w = int(f2.getlength(cta)) + 140
            b = Image.new("RGBA", (w, 130), (0, 0, 0, 0))
            bd = ImageDraw.Draw(b)
            bd.rounded_rectangle((0, 0, w - 1, 129), 40, fill=(*(RED if last else (40, 44, 80)), 255), outline=WHITE,
                                 width=6)
            text_center(bd, (w / 2, 66), cta, f2)
            paste_center(canvas, shadowed(b), LW / 2, 880, fl * (1 + 0.03 * math.sin(te * 6)))
        if last:
            text_center(d, (LW / 2, 1040), self.q.get("sources") or self.tr["sources"], font(24, "Medium"),
                        fill=(200, 200, 220))
        return canvas


class RoundsVerticalRenderer(Renderer):
    """Vertical 1080x1920 en manches (format long TikTok > 1 min) : compteur global, paliers, points de score."""

    @property
    def rnd(self) -> dict:
        return self.q.get("round") or {}

    def header(self, d, i, q):
        r = self.rnd
        f = font(38, "ExtraBold")
        label = f"Q {r.get('q_offset', 0) + i + 1}/{r.get('q_total', self.n)}"
        w = int(f.getlength(label)) + 56
        x0 = 70
        d.rounded_rectangle((x0, TOP, x0 + w, TOP + 70), 35, fill=(255, 255, 255, 235))
        text_center(d, (x0 + w / 2, TOP + 36), label, f, fill=INK)
        lv = f"LEVEL {r['i'] + 1}/{r['n']}" if r else self.tr["tier_" + q["tier"]]
        tw = int(f.getlength(lv)) + 56
        x1 = W - 130 - tw
        d.rounded_rectangle((x1, TOP, x1 + tw, TOP + 70), 35, fill=(*TIER_COLOR[q["tier"]], 255))
        text_center(d, (x1 + tw / 2, TOP + 36), lv, f)
        # barre de progression globale (toute la vidéo) : la progression se voit
        qt = r.get("q_total", self.n)
        done = (r.get("q_offset", 0) + i) / max(1, qt)
        x0b, x1b, yb = 80, W - 140, TOP + 100
        d.rounded_rectangle((x0b, yb - 7, x1b, yb + 7), 7, fill=(255, 255, 255, 60))
        if done > 0:
            d.rounded_rectangle((x0b, yb - 7, x0b + (x1b - x0b) * done, yb + 7), 7, fill=(*self.accent, 255))

    def end_frame(self, seg, t):
        r = self.rnd
        if not r or r["i"] + 1 >= r["n"]:
            return super().end_frame(seg, t)
        canvas = bg_frame_v(self.accent, t)
        d = ImageDraw.Draw(canvas)
        te = t - seg.start
        cx = W / 2 - 30
        f = fit_font(f"LEVEL {r['i'] + 1} DONE!", W - 260, 100)
        layer = Image.new("RGBA", (W, 150), (0, 0, 0, 0))
        text_center(ImageDraw.Draw(layer), (W / 2, 75), f"LEVEL {r['i'] + 1} DONE!", f, stroke=8)
        paste_center(canvas, layer, cx, 560, ease_out_back(te / 0.3))
        done = r["q_offset"] + self.n
        paste_center(canvas, self._pill(f"?/{done}", 150), cx, 800, ease_out_back((te - 0.12) / 0.3))
        text_center(d, (cx, 1000), self.tr["end_2"], fit_font(self.tr["end_2"], W - 260, 66),
                    fill=(*self.accent, 255), stroke=6)
        fl = ease_out_back((te - 0.3) / 0.3)
        if fl > 0:
            cta = f"NEXT: {r['next'].upper()}"
            f2 = fit_font(cta, W - 320, 58)
            w = int(f2.getlength(cta)) + 110
            b = Image.new("RGBA", (w, 120), (0, 0, 0, 0))
            bd = ImageDraw.Draw(b)
            bd.rounded_rectangle((0, 0, w - 1, 119), 36, fill=(40, 44, 80, 255), outline=WHITE, width=6)
            text_center(bd, (w / 2, 61), cta, f2)
            paste_center(canvas, shadowed(b), cx, 1200, fl * (1 + 0.03 * math.sin(te * 6)))
        return canvas


def bg_frame_v(accent, t):
    from .render import bg_frame

    return bg_frame(accent, t)
