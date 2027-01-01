"""Miniatures v2 des vidéos longues (18/12, demande de Nils : « elles ne sont pas belles et ça ne clique pas »).

Doctrine complète : docs/miniatures.md. En bref, chaque longue reçoit 3 miniatures de styles différents :
  A « piège »   : une énigme où la réponse évidente est fausse (Sydney / Canberra, 6 + 4 × 5), autocollant « 99% »
  B « sosies »  : 4 choix qui se ressemblent (drapeaux, grille géante), la question en gros
  C « échelle » : la promesse de niveau (EASY → GENIUS), pour ceux qui veulent se mesurer
A est envoyée avec la vidéo ; B et C servent au test A/B natif de Studio (« Tests A/B »), que l'agent
miniatures lance dans Chrome après la publication. L'énigme montrée est toujours tirée de la vidéo.

Usage :
  python -m shortfarm.thumbs regen --video aeESL8anVHs --out out/thumbs   # régénère A/B/C d'une longue publiée
  python -m shortfarm.thumbs demo --theme smart80 --seed 1797587755 --out out/thumbs  # idem, par thème + graine
  python -m shortfarm.thumbs feed out/thumbs/*.jpg --out feed.jpg [--vs ID ID ...]       # vue « fil YouTube »
"""
from __future__ import annotations

import argparse
import math
import random
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from .render import fit_font, flag_img, font, shadowed

W, H = 1280, 720
INK = (16, 18, 34)
RED = (230, 30, 40)
YELLOW = (255, 214, 0)
WHITE = (255, 255, 255)

# Capitales piégées : la ville que tout le monde cite n'est PAS la capitale (le doute fait cliquer).
TRAP_CAPITALS = {
    "AU": ["Sydney", "Melbourne"], "TR": ["Istanbul", "Izmir"], "CA": ["Toronto", "Vancouver"],
    "BR": ["Rio de Janeiro", "São Paulo"], "CH": ["Zurich", "Geneva"], "NZ": ["Auckland", "Christchurch"],
    "MA": ["Casablanca", "Marrakesh"], "NG": ["Lagos", "Kano"], "VN": ["Ho Chi Minh City", "Da Nang"],
    "PK": ["Karachi", "Lahore"], "US": ["New York", "Los Angeles"], "IN": ["Mumbai", "Kolkata"],
    "CN": ["Shanghai", "Hong Kong"], "TZ": ["Dar es Salaam", "Arusha"], "MM": ["Yangon", "Mandalay"],
    "KZ": ["Almaty", "Shymkent"], "CI": ["Abidjan", "Bouaké"], "AE": ["Dubai", "Sharjah"],
    "EC": ["Guayaquil", "Cuenca"], "CM": ["Douala", "Garoua"], "BZ": ["Belize City", "San Ignacio"],
}
# Drapeaux sosies : « lequel est l'Indonésie ? » (Monaco, Pologne, Singapour lui ressemblent).
TRAP_FLAGS = {
    "ID": ["MC", "PL", "SG"], "TD": ["RO", "AD", "MD"], "IE": ["CI", "IT", "IN"], "NL": ["LU", "FR", "RU"],
    "AU": ["NZ", "GB", "FJ"], "SN": ["ML", "GN", "CM"], "CO": ["EC", "VE", "RO"], "NO": ["IS", "DK", "FI"],
    "SI": ["SK", "RU", "RS"], "BE": ["DE", "TD", "RO"],
}


# ---------- briques graphiques ----------

def background(c1: tuple, c2: tuple, cx: float = 0.5, cy: float = 0.6, rays: bool = True) -> Image.Image:
    """Dégradé radial saturé + rayons + vignette : jamais d'aplat vide."""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    r = np.sqrt(((xx - cx * W) / W) ** 2 + ((yy - cy * H) / H) ** 2)
    t = np.clip(r / 0.85, 0, 1)[..., None]
    img = (np.array(c1, np.float32) * (1 - t) + np.array(c2, np.float32) * t)
    if rays:
        ang = np.arctan2(yy - cy * H, xx - cx * W)
        img += ((np.floor(ang / (math.pi / 12)) % 2) * 14)[..., None]
    img *= (1 - 0.35 * np.clip(r - 0.45, 0, 1))[..., None]  # vignette
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).convert("RGBA")


def outlined(d: ImageDraw.ImageDraw, xy, text, f, fill, stroke=10, stroke_fill=INK, anchor="mm"):
    d.text(xy, text, font=f, fill=fill, anchor=anchor, stroke_width=stroke, stroke_fill=stroke_fill)


def banner(im: Image.Image, white: str, yellow: str, color=RED, h: int = 150):
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, W, h), fill=(*color, 255))
    d.rectangle((0, h, W, h + 10), fill=(120, 0, 10, 255))
    f = font(150, "Black")
    gap = " " if white else ""
    while f.size > 60 and f.getlength(white + gap + yellow) > W - 60:
        f = font(f.size - 4, "Black")
    tw = f.getlength(white + gap)
    x = (W - tw - f.getlength(yellow)) / 2
    outlined(d, (x, h / 2 + 4), white, f, WHITE, 8, (80, 0, 0), "lm")
    outlined(d, (x + tw, h / 2 + 4), yellow, f, YELLOW, 8, (80, 0, 0), "lm")


def sticker(im: Image.Image, lines: list[str], cx: int, cy: int, angle: float = -8, fill=YELLOW, ink=INK,
            size: int = 62):
    f = font(size, "Black")
    tw = max(f.getlength(t) for t in lines)
    lh = int(size * 1.05)
    s = Image.new("RGBA", (int(tw + 70), lh * len(lines) + 46), (0, 0, 0, 0))
    sd = ImageDraw.Draw(s)
    sd.rounded_rectangle((0, 0, s.width - 1, s.height - 1), 26, fill=(*fill, 255), outline=(*ink, 255), width=8)
    for i, t in enumerate(lines):
        sd.text((s.width / 2, 23 + lh * i + lh / 2), t, font=f, fill=ink, anchor="mm")
    s = shadowed(s.rotate(angle, resample=Image.BICUBIC, expand=True), radius=10, offset=8, opacity=150)
    im.alpha_composite(s, (int(cx - s.width / 2), int(cy - s.height / 2)))


def arrow(im: Image.Image, p0, p1, color=RED, width: int = 34):
    """Grosse flèche (contour blanc) : guide l'œil vers le piège."""
    lay = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    a = math.atan2(p1[1] - p0[1], p1[0] - p0[0])
    head = width * 2.2
    base = (p1[0] - head * math.cos(a), p1[1] - head * math.sin(a))
    left = (base[0] + head * 0.8 * math.cos(a + math.pi / 2), base[1] + head * 0.8 * math.sin(a + math.pi / 2))
    right = (base[0] + head * 0.8 * math.cos(a - math.pi / 2), base[1] + head * 0.8 * math.sin(a - math.pi / 2))
    for col, grow in ((WHITE, 12), (color, 0)):
        d.line((p0, base), fill=(*col, 255), width=width + grow)
        d.ellipse((p0[0] - (width + grow) / 2, p0[1] - (width + grow) / 2, p0[0] + (width + grow) / 2,
                   p0[1] + (width + grow) / 2), fill=(*col, 255))
        k = grow / 1.2
        d.polygon([(p1[0] + k * math.cos(a), p1[1] + k * math.sin(a)),
                   (left[0] + k * math.cos(a + math.pi / 2), left[1] + k * math.sin(a + math.pi / 2)),
                   (right[0] + k * math.cos(a - math.pi / 2), right[1] + k * math.sin(a - math.pi / 2))],
                  fill=(*col, 255))
    im.alpha_composite(shadowed(lay, radius=8, offset=6, opacity=110), (-24, -24))


def ring(im: Image.Image, box, color=RED, width: int = 14):
    """Cercle « au feutre » autour d'un élément."""
    lay = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    x0, y0, x1, y1 = box
    for k, wv in ((0, width + 8), (1, width)):
        col = WHITE if k == 0 else color
        d.arc((x0 - 4, y0 - 2, x1 + 6, y1 + 4), 200, 560, fill=(*col, 255), width=wv)
    im.alpha_composite(lay)


def pill(txt: str, letter: str, w: int = 500, h: int = 128, hot: bool = False) -> Image.Image:
    p = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(p)
    d.rounded_rectangle((0, 0, w - 1, h - 1), h // 2, fill=(255, 255, 255, 255), outline=(*INK, 255), width=6)
    d.ellipse((10, 10, h - 10, h - 10), fill=(*(RED if not hot else (20, 160, 70)), 255))
    d.text((h / 2, h / 2 + 2), letter, font=font(int(h * 0.58), "Black"), fill=WHITE, anchor="mm")
    f = fit_font(txt.upper(), w - h - 30, int(h * 0.5), min_size=20)
    d.text((h + 8, h / 2 + 2), txt.upper(), font=f, fill=INK, anchor="lm")
    return shadowed(p, radius=10, offset=7, opacity=140)


def card(content: Image.Image, pad: int = 18, radius: int = 34) -> Image.Image:
    c = Image.new("RGBA", (content.width + 2 * pad, content.height + 2 * pad), (0, 0, 0, 0))
    ImageDraw.Draw(c).rounded_rectangle((0, 0, c.width - 1, c.height - 1), radius, fill=(255, 255, 255, 255),
                                        outline=(*INK, 255), width=6)
    c.alpha_composite(content, (pad, pad))
    return shadowed(c, radius=16, offset=10, opacity=150)


# ---------- choix de l'énigme (toujours tirée de la vidéo) ----------

def _all_q(quizzes: list[dict]) -> list[dict]:
    return [q for z in quizzes for q in z.get("questions", [])]


def _codes(quizzes: list[dict]) -> set[str]:
    out = set()
    for q in _all_q(quizzes):
        out.add(q.get("answer_code") or "")
        v = q.get("visual", {})
        out.update([v.get("code") or ""] + list(v.get("codes") or []))
    return out - {""}


def pick_capital_trap(quizzes: list[dict]) -> str | None:
    qs = _all_q(quizzes)
    asked = {q["answer_code"] for q in qs if q.get("type") in ("capital", "flag_capital", "capital_flag")}
    for code in TRAP_CAPITALS:  # ordre = piège le plus connu d'abord
        if code in asked:
            return code
    present = _codes(quizzes)
    return next((c for c in TRAP_CAPITALS if c in present), None)


def pick_flag_trap(quizzes: list[dict]) -> str | None:
    present = _codes(quizzes)
    cands = [c for c in TRAP_FLAGS if c in present]
    if not cands:
        return None
    k = sum(ord(ch) for q in _all_q(quizzes) for ch in q.get("answer_code", ""))  # varie d'une vidéo à l'autre
    return cands[k % min(len(cands), 4)]


def pick_math_trap(quizzes: list[dict]) -> dict | None:
    """Un calcul « a + b × c » (priorité des opérations) : la moitié des gens répond (a + b) × c."""
    for q in _all_q(quizzes):
        t = q.get("visual", {}).get("text", "")
        if " + " in t and " × " in t and "(" not in t:
            return q
    hard = [q for q in _all_q(quizzes) if q.get("tier") in ("hard", "impossible") and q.get("options")]
    return hard[0] if hard else None


# ---------- les 3 styles ----------

def pick_animal(quizzes: list[dict]) -> dict | None:
    """Un animal de niveau Hard (on hésite, mais on a envie de savoir), photo en paysage de préférence."""
    from .animals import available

    land = {a["slug"]: a["credit"].get("w", 1) / max(1, a["credit"].get("h", 1)) for a in available()}
    qs = [q for q in _all_q(quizzes) if q.get("type") == "animal"]
    hard = [q for q in qs if q.get("tier") == "hard" and land.get(q["answer_code"], 0) >= 1.25] or \
           [q for q in qs if q.get("tier") in ("hard", "medium")] or qs
    if not hard:
        return None
    k = sum(ord(ch) for q in qs for ch in q.get("answer_code", ""))
    return hard[k % len(hard)]


def v_photo(q: dict, headline: tuple[str, str, str]) -> Image.Image:
    """26/12 : photo d'une collection en grand sur toute la largeur + 3 noms (voitures classiques, vieux objets)."""
    from .render169 import photo_path

    im = _cover(Image.open(photo_path(q["visual"]["file"])).convert("RGB"), 0.5, 0.45, 1.0).convert("RGBA")
    banner(im, headline[0], headline[1])
    opts = list(q["options"])
    wrong = [o for i, o in enumerate(opts) if i != q["answer"]][:2]
    for i, t in enumerate([wrong[0], opts[q["answer"]], wrong[1]]):
        im.alpha_composite(pill(t, "ABC"[i], 430, 112), (-18 + i * 422, 580))
    sticker(im, [headline[2]], 960, 235, angle=6, size=46)
    return im


def v_car(q: dict, decade: str) -> Image.Image:
    """01/01 (plan qualité) : la voiture entière sur toute la largeur, fond sombre, 4 marques. Code des miniatures
    « NAME THIS 70s CAR! » qui font 100 000 vues et plus sur de toutes petites chaînes."""
    from .render169 import _tupled, photo_backdrop, photo_whole

    src = photo_whole(q["visual"]["file"], _tupled(q["visual"].get("hide")))
    top, bot = q.get("thumb_box") or (0.15, 0.85)
    full = src.height * W / src.width
    k = min(1.0, 450 / ((bot - top) * full))  # du toit au bas des roues entre le titre et les réponses
    ph = src.resize((round(W * k), round(full * k)), Image.LANCZOS)
    im = photo_backdrop(q["visual"]["file"]).resize((W, H)).copy()
    im.paste(ph, ((W - ph.width) // 2, 147 - round(top * ph.height)))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, W, 138), fill=(*INK, 255))
    d.rectangle((0, 606, W, H), fill=(*INK, 255))
    white, yellow = "NAME THIS", f"{decade} CAR!"
    f = font(132, "Black")
    while f.getlength(f"{white} {yellow}") > W - 50:
        f = font(f.size - 3, "Black")
    x = (W - f.getlength(f"{white} {yellow}")) / 2
    d.text((x, 72), white, font=f, fill=WHITE, anchor="lm")
    d.text((x + f.getlength(f"{white} "), 72), yellow, font=f, fill=YELLOW, anchor="lm")
    for i, brand in enumerate(q["thumb"]):
        x0 = 14 + i * 316
        d.rounded_rectangle((x0, 618, x0 + 304, 708), 20, fill=(*WHITE, 255))
        d.rounded_rectangle((x0, 618, x0 + 74, 708), 20, fill=(*RED, 255))
        d.text((x0 + 37, 665), "ABCD"[i], font=font(56, "Black"), fill=WHITE, anchor="mm")
        d.text((x0 + 189, 665), brand, font=fit_font(brand, 214, 54, min_size=26), fill=INK, anchor="mm")
    sticker(im, ["MOST FAIL"], 1120, 190, angle=7, size=46)
    return im


def v_animal(q: dict) -> Image.Image:
    """« WHAT ANIMAL IS THIS? » : une grande vraie photo, 3 réponses de la même famille (18/12, animals100)."""
    from .render169 import photo_card

    im = background((40, 170, 90), (8, 70, 40))
    banner(im, "WHAT ANIMAL", "IS THIS?")
    ph = photo_card(q["visual"]["file"], 640, 440, radius=26, border=0, shadow=False)
    im.alpha_composite(card(ph, pad=12), (14, 178))
    opts = list(q["options"])
    ans = opts[q["answer"]]
    wrong = [o for i, o in enumerate(opts) if i != q["answer"]][:2]
    three = [wrong[0], ans, wrong[1]]  # la bonne au milieu, jamais en premier
    for i, t in enumerate(three):
        im.alpha_composite(pill(t, "ABC"[i], 540, 128), (706, 182 + i * 146))
    sticker(im, ["ONLY 1% KNOW IT"], 1000, 666, angle=-4, size=40)
    return im


def pick_logo(quizzes: list[dict]) -> dict | None:
    """Un logo de niveau Hard (sinon Medium) : connu, mais on hésite (le clic vient de « je le connais… c'est quoi déjà ? »)."""
    qs = [q for q in _all_q(quizzes) if q.get("type") == "logo"]
    mid = [q for q in qs if q.get("tier") == "hard"] or [q for q in qs if q.get("tier") == "medium"] or qs
    if not mid:
        return None
    k = sum(ord(ch) for q in qs for ch in q.get("answer_code", ""))
    return mid[k % len(mid)]


def v_logo(q: dict) -> Image.Image:
    """« WHAT LOGO IS THIS? » : un grand logo-symbole sur carte blanche, 3 marques du même secteur (18/12, logos100)."""
    from .render169 import logo_card

    im = background((255, 170, 30), (200, 60, 10))
    banner(im, "WHAT LOGO", "IS THIS?")
    lg = logo_card(q["visual"]["file"], 640, 440, radius=26, shadow=False, pad=0.12)
    im.alpha_composite(card(lg, pad=12), (14, 178))
    opts = list(q["options"])
    ans = opts[q["answer"]]
    wrong = [o for i, o in enumerate(opts) if i != q["answer"]][:2]
    three = [wrong[0], ans, wrong[1]]  # la bonne au milieu, jamais en premier
    for i, t in enumerate(three):
        im.alpha_composite(pill(t, "ABC"[i], 540, 128), (706, 182 + i * 146))
    sticker(im, ["ONLY 1% KNOW IT"], 1000, 666, angle=-4, size=40)
    return im


def v_grid(theme: str, th: dict, quizzes: list[dict], n_total: int, work: Path) -> Image.Image:
    """Grille « GUESS 100 X » : 15 drapeaux ou logos connus (22/12).

    La grille de drapeaux du 13/12 garde le meilleur taux de clics sur gros volume (4,7 % pour 19 654 impressions) ;
    les énigmes v2 envoyées du 19 au 21/12 font 1,3 à 4,3 %. Les leaders « 100 Famous Logos » ont aussi une grille.
    """
    from .longform import _thumbnail_grid
    from .render169 import logo_card

    tiles = None
    if th.get("qtype") == "logo":
        files = list(dict.fromkeys(q["visual"]["file"] for q in _all_q(quizzes)))[:15]  # Easy d'abord : les plus connus
        if len(files) < 15:
            raise ValueError("pas assez de logos pour la grille")
        tiles = [logo_card(f, 208, 128, radius=12, shadow=False, pad=0.08) for f in files]
    p = _thumbnail_grid(sorted(_codes(quizzes)), [x.format(n=n_total) for x in th["thumb"]], work / "grid.jpg", tiles)
    with Image.open(p) as im:
        return im.convert("RGBA")


def v_capital_trap(code: str, hook=("99% GET", "THIS WRONG")) -> Image.Image:
    from .quiz import countries

    c = next(x for x in countries() if x["cca2"] == code)
    im = background((40, 150, 255), (8, 40, 140))
    banner(im, "WHAT'S THE", "CAPITAL?")
    fl = flag_img(code, 560, 330, radius=18, border=5)
    lab = Image.new("RGBA", (600, 470), (0, 0, 0, 0))
    lab.alpha_composite(fl, ((600 - fl.width) // 2, 10))
    f = fit_font(c["name"].upper(), 580, 92, min_size=50)
    outlined(ImageDraw.Draw(lab), (300, 420), c["name"].upper(), f, INK, 0)
    im.alpha_composite(card(lab, pad=10), (14, 172))
    wrong = TRAP_CAPITALS[code]
    opts = [wrong[0], c["capital"], wrong[1]]  # le piège en A, la bonne au milieu
    for i, t in enumerate(opts):
        im.alpha_composite(pill(t, "ABC"[i], 540, 128), (676, 178 + i * 146))
    ring(im, (690, 192, 1236, 340))
    sticker(im, [" ".join(hook)], 1000, 666, angle=-4, size=40)
    return im


def v_flag_lookalikes(code: str, theme_word: str = "") -> Image.Image:
    from .quiz import countries

    c = next(x for x in countries() if x["cca2"] == code)
    im = background((30, 60, 160), (8, 12, 50))
    nm = c["name"].upper()
    banner(im, "WHICH IS", nm + "?")
    group = [code] + TRAP_FLAGS[code]
    random.Random(code).shuffle(group)
    cw, ch = 600, 262
    for i, g in enumerate(group):
        x, y = 26 + (i % 2) * (cw + 28), 178 + (i // 2) * (ch + 8)
        fl = flag_img(g, cw - 20, ch - 16, radius=16, border=5)
        cell = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        cell.alpha_composite(fl, ((cw - fl.width) // 2, (ch - fl.height) // 2))
        im.alpha_composite(shadowed(cell, radius=12, offset=8, opacity=150), (x - 36, y - 36))
        b = Image.new("RGBA", (96, 96), (0, 0, 0, 0))
        bd = ImageDraw.Draw(b)
        bd.ellipse((0, 0, 95, 95), fill=(*YELLOW, 255), outline=(*INK, 255), width=6)
        bd.text((48, 50), "ABCD"[i], font=font(62, "Black"), fill=INK, anchor="mm")
        im.alpha_composite(b, (x + (cw - fl.width) // 2 - 34, y + (ch - fl.height) // 2 - 22))
    return im


def v_math_trap(q: dict) -> Image.Image:
    im = background((40, 200, 120), (6, 70, 60))
    banner(im, "MOST PEOPLE", "FAIL THIS")
    expr = q["visual"]["text"]
    board = Image.new("RGBA", (1180, 250), (0, 0, 0, 0))
    f = fit_font(expr, 1120, 200, min_size=90)
    outlined(ImageDraw.Draw(board), (590, 125), expr, f, INK, 0)
    im.alpha_composite(card(board, pad=8), (14, 166))
    ans = q["options"][q["answer"]]
    t = q["visual"]["text"].replace(" = ?", "")
    trap = None
    if " + " in t and " × " in t:  # (a + b) × c : l'erreur classique
        a, rest = t.split(" + ")
        b, cc = rest.split(" × ")
        trap = str((int(a) + int(b)) * int(cc))
    others = [o for i, o in enumerate(q["options"]) if i != q["answer"] and o != trap]
    opts = [trap or others.pop(0), others[0], ans]
    random.Random(expr).shuffle(opts)
    for i, o in enumerate(opts):
        x = 40 + i * 410
        im.alpha_composite(pill(o, "ABC"[i], 380, 140), (x - 30, 470))
    sticker(im, ["NO CALCULATOR!"], 1050, 190, angle=6, size=40)
    return im


def pick_math_easy(quizzes: list[dict]) -> dict | None:
    """L'addition la plus simple du quiz : on connaît la réponse avant même d'avoir cliqué."""
    adds = [q for q in _all_q(quizzes) if re.fullmatch(r"\d+ \+ \d+ = \?", q.get("visual", {}).get("text", ""))
            and q.get("options")]
    return min(adds, key=lambda q: int(q["options"][q["answer"]])) if adds else None


def v_math_easy(q: dict, n: int) -> Image.Image:
    """23/12 : chez les petites chaînes qui percent, la miniature montre un calcul évident en très grand (« 3 + 2 = ? »),
    pas un piège. Nos miniatures pièges cliquent moins (2,5 % contre 3,9 % avant)."""
    im = background((50, 90, 255), (20, 10, 110))
    banner(im, "CAN YOU GET", f"{n}/{n}?")
    expr = q["visual"]["text"]
    outlined(ImageDraw.Draw(im), (640, 318), expr, fit_font(expr, 1180, 330, min_size=120), WHITE, 16)
    ans = q["options"][q["answer"]]
    opts = [o for i, o in enumerate(q["options"]) if i != q["answer"]][:2] + [ans]
    random.Random(expr).shuffle(opts)
    for i, o in enumerate(opts):
        im.alpha_composite(pill(o, "ABC"[i], 380, 150), (10 + i * 410, 505))
    return im


def v_odd_giant(v: dict) -> Image.Image:
    """Grille géante : 5 x 3 caractères énormes multicolores, l'intrus dans le même style (il faut chercher)."""
    im = background((120, 70, 255), (40, 10, 120))
    banner(im, "FIND THE", "ODD ONE OUT")
    cols, rows = 7, 3
    rr, rc = 1, 4
    palette = [(255, 70, 90), (255, 170, 30), (40, 200, 110), (40, 160, 255), (255, 90, 200)]
    f = font(190, "Black")
    for r in range(rows):
        for c in range(cols):
            ch = v["odd"] if (r, c) == (rr, rc) else v["common"]
            col = palette[(r + c) % len(palette)]
            x, y = 100 + c * 180, 262 + r * 158
            g = Image.new("RGBA", (220, 220), (0, 0, 0, 0))
            outlined(ImageDraw.Draw(g), (110, 110), ch, f, col, 9, WHITE)
            im.alpha_composite(shadowed(g, radius=6, offset=6, opacity=120), (int(x - 110 - 18), int(y - 110 - 18)))
    sticker(im, ["CAN YOU SPOT IT?"], 640, 668, angle=-3, size=42)
    return im


def v_iq(quizzes: list[dict], n: int) -> Image.Image | None:
    """26/12 : une énigme lisible d'un coup d'œil en très grand (formes du niveau Easy) + 3 réponses, comme chez les
    petites chaînes qui percent avec les tests de QI."""
    from .iq import iq_img, opt_img

    q = next((x for x in _all_q(quizzes) if x.get("iq_kind") == "matrix"), None)
    if q is None:
        return None
    im = background((255, 150, 40), (120, 20, 120))
    banner(im, "ONLY 1%", f"GET {n}/{n}")
    im.alpha_composite(shadowed(iq_img(q["visual"], 600, 520)), (0, 140))
    tiles = [t for i, t in enumerate(q["visual"]["tiles"]) if i != q["answer"]][:2] + [q["visual"]["tiles"][q["answer"]]]
    random.Random(q["ids"][0]).shuffle(tiles)
    d = ImageDraw.Draw(im)
    for i, t in enumerate(tiles):
        y = 172 + i * 180
        im.alpha_composite(opt_img(t, 380, 166), (850, y))
        d.ellipse((722, y + 28, 832, y + 138), fill=(*RED, 255), outline=(*WHITE, 255), width=8)
        outlined(d, (777, y + 84), "ABC"[i], font(72, "Black"), WHITE, 0)
    return im


def v_lineup(headline=("WHO IS", "THE THIEF?")) -> Image.Image:
    """26/12 : énigmes. Trois visages de tableaux que tout le monde reconnaît, alignés comme des suspects A, B, C
    (règle de Nils du 24/12 : tableau viral adapté au thème du quiz)."""
    im = Image.new("RGBA", (W, H), (*INK, 255))
    d = ImageDraw.Draw(im)
    cw = W // 3
    for k, (name, box) in enumerate(LINEUP):
        src = Image.open(PAINTINGS / f"{name}.jpg").convert("RGB")
        x0, y0, w = (int(v * src.width) for v in box)
        h = round(w * (H - 150) / (cw - 8))
        im.paste(src.crop((x0, y0, x0 + w, y0 + h)).resize((cw - 8, H - 150), Image.LANCZOS), (k * cw + 4, 150))
    banner(im, *headline)
    for k in range(3):
        cx, cy = k * cw + 84, 636
        d.ellipse((cx - 68, cy - 68, cx + 68, cy + 68), fill=(*RED, 255), outline=(*WHITE, 255), width=9)
        outlined(d, (cx, cy + 2), "ABC"[k], font(86, "Black"), WHITE, 0)
    return im


def v_scene(name: str, headline: tuple[str, str]) -> Image.Image:
    """La scène d'une vraie énigme de la vidéo, avec sa question."""
    from .render169 import _letter
    from .riddles import IMAGES, scenes

    s = next(s for s in scenes(name) if s.get("thumb")) if any(s.get("thumb") for s in scenes(name)) else scenes(name)[0]
    src = Image.open(IMAGES / name / f"{s['slug']}.jpg").convert("RGB")
    im = Image.new("RGBA", (W, H), (*INK, 255))
    im.paste(src.resize((W, H), Image.LANCZOS).crop((0, 0, W, H - 150)), (0, 150))
    banner(im, *headline)
    for k, (x, y) in enumerate(s["labels"]):
        b = _letter("ABC"[k], RED)
        b = b.resize((b.width * 13 // 10, b.height * 13 // 10), Image.LANCZOS)
        y = min(0.72, y)
        im.alpha_composite(b, (int(x * W - b.width / 2), int(150 + y * H - b.height / 2)))
    return im


def v_word_trap(q: dict, headline=("GUESS THE", "COUNTRY"), tag="NO VOWELS!") -> Image.Image:
    """Mot à trous / sans voyelles en ÉNORME : on croit pouvoir le lire, on hésite."""
    im = background((255, 170, 30), (170, 40, 10))
    banner(im, headline[0], headline[1])
    text = q["visual"]["text"].replace("  ", " ")
    board = Image.new("RGBA", (1180, 330), (0, 0, 0, 0))
    f = fit_font(text, 1120, 230, min_size=90)
    outlined(ImageDraw.Draw(board), (590, 170), text, f, INK, 0)
    im.alpha_composite(card(board, pad=8), (14, 200))
    sticker(im, [tag], 300, 200, angle=-6, size=46)
    sticker(im, ["99% CAN'T READ IT"], 960, 650, angle=-4, size=44)
    return im


def pick_word(quizzes: list[dict]) -> dict | None:
    from .quiz import countries

    known = {c["cca2"]: i for i, c in enumerate(countries())}
    words = [q for q in _all_q(quizzes) if q.get("visual", {}).get("kind") == "word" and q.get("answer_code")
             and 6 <= len(q["visual"]["text"].replace(" ", "")) <= 9]
    words.sort(key=lambda q: known.get(q["answer_code"], 999))
    return words[3] if len(words) > 3 else (words[0] if words else None)


def v_ladder(headline: tuple[str, str], levels: list[str], n: int, teaser: Image.Image | None = None) -> Image.Image:
    """La promesse de niveau : escalier EASY → GENIUS, la dernière marche est le défi."""
    im = background((255, 70, 70), (90, 0, 40), cx=0.75, cy=0.9)
    d = ImageDraw.Draw(im)
    for i, (t, col) in enumerate(((headline[0], WHITE), (headline[1], YELLOW))):
        ft = fit_font(t, 590, 140, min_size=70)
        outlined(d, (36, 95 + i * 140), t, ft, col, 12, INK, "lm")
    sub = f"{n} QUESTIONS"
    outlined(d, (40, 340), sub, font(58, "Black"), WHITE, 8, INK, "lm")
    cols = [(40, 200, 90), (255, 200, 0), (255, 120, 20), (160, 60, 255)]
    sw, base = 150, 700
    for i, lv in enumerate(levels[:4]):
        h = 120 + i * 120
        x = 640 + i * sw
        step = Image.new("RGBA", (sw - 8, h), (0, 0, 0, 0))
        sd = ImageDraw.Draw(step)
        sd.rounded_rectangle((0, 0, sw - 9, h + 30), 16, fill=(*cols[i], 255), outline=(*INK, 255), width=6)
        lf = fit_font(lv.upper(), sw - 26, 34, min_size=18)
        sd.text(((sw - 8) / 2, 34), lv.upper(), font=lf, fill=WHITE, anchor="mm", stroke_width=4, stroke_fill=INK)
        im.alpha_composite(shadowed(step, radius=8, offset=6), (x - 24, base - h - 24))
    top_x, top_y = 640 + 3 * sw + (sw - 8) / 2, base - 4 * 120 - 10
    if teaser is not None:
        t = teaser.copy()
        t.thumbnail((430, 250))
        im.alpha_composite(card(t, pad=8, radius=20), (int(30 - 18), int(420 - 18)))
        arrow(im, (30 + t.width + 40, 540), (top_x - 95, top_y + 50), color=YELLOW, width=26)
    q = Image.new("RGBA", (130, 130), (0, 0, 0, 0))
    qd = ImageDraw.Draw(q)
    qd.ellipse((0, 0, 129, 129), fill=(*RED, 255), outline=(*WHITE, 255), width=8)
    qd.text((65, 70), "?", font=font(100, "Black"), fill=WHITE, anchor="mm")
    im.alpha_composite(shadowed(q, radius=10, offset=6), (int(top_x - 65 - 30), int(top_y - 130 - 30)))
    sticker(im, ["TOP 1%"], int(top_x - 150), int(top_y - 150), angle=8, size=44)
    return im


def _teaser_img(quizzes: list[dict]) -> Image.Image | None:
    """Petit aperçu de la question la plus dure (drapeau ou calcul) pour la miniature « échelle »."""
    for q in reversed(_all_q(quizzes)):
        v = q.get("visual", {})
        if v.get("code"):
            return flag_img(v["code"], 430, 250, radius=12, border=4)
        if v.get("kind") == "grid":
            return flag_img(v["codes"][0], 430, 250, radius=12, border=4)
        if v.get("kind") == "photo":
            from .render169 import photo_card

            return photo_card(v["file"], 430, 280, radius=14, border=5, shadow=False)
        if v.get("kind") == "logo":
            from .render169 import logo_card

            return logo_card(v["file"], 430, 280, radius=14, shadow=False)
        if v.get("kind") == "iq":
            from .iq import iq_img

            return iq_img(v, 430, 296)
        if v.get("kind") == "word" and v.get("text"):
            b = Image.new("RGBA", (430, 200), (255, 255, 255, 255))
            ImageDraw.Draw(b).text((215, 100), v["text"], font=fit_font(v["text"], 400, 90, min_size=40), fill=INK,
                                   anchor="mm")
            return b
    return None


# ---------- point d'entrée utilisé par longform ----------

def make_variants(theme: str, th: dict, quizzes: list[dict], n_total: int, work: Path) -> list[Path]:
    """Renvoie [A, B, C] (A = envoyée avec la vidéo). Lève si rien ne convient (longform garde alors l'ancien style)."""
    qtypes = set(th.get("qtypes") or [th.get("qtype")])
    out: list[tuple[str, Image.Image]] = []
    try:  # style D « tableau » en premier (choix de Nils, 23/12) quand un tableau va avec le sujet
        im = v_painting_for(theme, quizzes, n_total)
        if im is not None:
            out.append(("tableau", im))
    except Exception as e:  # noqa: BLE001 - une miniature ratée ne doit jamais bloquer la longue
        print(f"[miniature] tableau ignoré : {e}")
    if theme in ("flags100", "logos100"):
        try:
            out.append(("grille", v_grid(theme, th, quizzes, n_total, work)))
        except ValueError as e:
            print(f"[miniature] grille ignorée : {e}")
    if qtypes & {"capital", "flag_capital", "capital_flag"}:
        code = pick_capital_trap(quizzes)
        if code:
            out.append(("piege", v_capital_trap(code)))
    if qtypes & {"flag", "capital_flag", "flag_capital"} or theme.startswith("flags"):
        code = pick_flag_trap(quizzes)
        if code:
            out.append(("sosies", v_flag_lookalikes(code)))
    if "math" in qtypes:
        q = pick_math_easy(quizzes)
        if q:
            out.append(("evident", v_math_easy(q, n_total)))
        q = pick_math_trap(quizzes)
        if q:
            out.append(("piege", v_math_trap(q)))
    if qtypes & {"no_vowels", "missing_letters"}:
        q = pick_word(quizzes)
        if q:
            out.append(("mot", v_word_trap(q)))
    if "animal" in qtypes:
        q = pick_animal(quizzes)
        if q:
            out.append(("photo", v_animal(q)))
    star = next((q for q in _all_q(quizzes) if q.get("thumb")), None)
    if star:
        out.append(("voiture", v_car(star, re.search(r"19(\d)\d", star["options"][star["answer"]]).group(1) + "0s")))
    if th.get("thumb_photo"):
        # niveau Hard : on hésite, mais l'objet se reconnaît ; photo en paysage pour remplir l'image
        qs = [q for q in quizzes[min(2, len(quizzes) - 1)]["questions"] if q["type"] == "photoset"]
        if qs:
            short = min(qs, key=lambda q: max(map(len, q["options"])))  # noms courts = réponses lisibles
            out.append(("photo", v_photo(short, th["thumb_photo"])))
    if "logo" in qtypes:
        q = pick_logo(quizzes)
        if q:
            out.append(("logo", v_logo(q)))
    if any(str(t).startswith("riddle:") for t in qtypes):
        out.append(("suspects", v_lineup()))
        out.append(("scene", v_scene(th["qtype"].split(":")[1], ("WHICH ONE", "DID IT?"))))
    if "iq" in qtypes:
        im = v_iq(quizzes, n_total)
        if im is not None:
            out.append(("enigme", im))
    if "odd_char" in qtypes:
        lvl = quizzes[min(1, len(quizzes) - 1)]["questions"][0]["visual"]
        out.append(("geant", v_odd_giant(lvl)))
    if "levels" in th:
        hero = th.get("hero") or ("HOW SMART", "ARE YOU?")
        hl = ("HOW SMART", "ARE YOU?") if theme == "smart80" else tuple(hero)
        out.append(("echelle", v_ladder(hl, [nm for nm, _ in th["levels"]], n_total, _teaser_img(quizzes))))
    if not out:
        raise ValueError("aucun style v2 pour ce thème")
    paths = []
    for k, (name, im) in enumerate(out[:3]):
        p = work / ("thumb.jpg" if k == 0 else f"thumb_{'abc'[k]}.jpg")
        im.convert("RGB").save(p, quality=92)
        print(f"[miniature] {'ABC'[k]} = {name} → {p.name}")
        paths.append(p)
    return paths


# ---------- style D « tableau » (23/12, idée de Nils : un tableau célèbre illustre le sujet) ----------

PAINTINGS = Path(__file__).resolve().parent.parent / "assets" / "paintings"


def _cover(src: Image.Image, fx: float, fy: float, zoom: float, w: int = W, h: int = H) -> Image.Image:
    """Recadre le tableau en w×h autour du point (fx, fy) (0-1), zoom = combien on rapproche."""
    s = max(w / src.width, h / src.height) * zoom
    big = src.resize((int(src.width * s), int(src.height * s)), Image.LANCZOS)
    x = int(min(max(fx * big.width - w / 2, 0), big.width - w))
    y = int(min(max(fy * big.height - h / 2, 0), big.height - h))
    return big.crop((x, y, x + w, y + h))


def bubble(im: Image.Image, lines: list[str], box_xy, tail_to, size: int = 54, fill=WHITE, ink=INK):
    """Bulle de BD : le personnage du tableau « parle » au spectateur."""
    f = font(size, "Black")
    lh = int(size * 1.08)
    tw = max(f.getlength(t) for t in lines)
    bw, bh = int(tw + 70), lh * len(lines) + 44
    x, y = box_xy
    x, y = min(max(x, 16), W - bw - 16), min(max(y, 16), H - bh - 16)  # jamais coupée par le bord
    lay = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    cx = x + bw / 2
    base = [(cx - 34, y + bh - 10), (cx + 34, y + bh - 10)] if tail_to[1] > y + bh else \
        [(cx - 34, y + 10), (cx + 34, y + 10)]
    for col, g in ((ink, 8), (fill, 0)):
        d.polygon([(base[0][0] - g, base[0][1]), (base[1][0] + g, base[1][1]),
                   (tail_to[0], tail_to[1])], fill=(*col, 255))
        d.rounded_rectangle((x - g, y - g, x + bw + g, y + bh + g), 40, fill=(*col, 255))
    for i, t in enumerate(lines):
        d.text((cx, y + 22 + lh * i + lh / 2), t, font=f, fill=ink, anchor="mm")
    im.alpha_composite(shadowed(lay, radius=10, offset=8, opacity=140), (-24, -24))


def v_painting(name: str, focus: tuple[float, float], zoom: float, headline: tuple[str, str],
               say: list[str], say_at: tuple[int, int], mouth: tuple[int, int], side: str = "left",
               tag: str | None = None, prop=None, fx: str | None = None) -> Image.Image:
    """Le tableau plein cadre, le titre en gros du côté sombre, une bulle qui fait parler le personnage.
    prop = (image, (x, y), angle) : un élément du quiz tenu dans la scène (drapeau, mot…), ou une image seule :
    vrai élément de la vidéo (énigme, photo) posé sous le titre, côté gauche ;
    fx = retouche liée au thème : « chalk » (calculs dans le ciel), « neon » (cyberpunk), « oddstar »."""
    src = Image.open(PAINTINGS / f"{name}.jpg").convert("RGB")
    im = _cover(src, *focus, zoom)
    if fx == "neon":
        im = _neon(im)
    arr = np.asarray(im).astype(np.float32)
    arr = np.clip((arr - 128) * 1.12 + 128, 0, 255)  # un peu de contraste
    xx = np.linspace(0, 1, W, dtype=np.float32)
    if side == "right":
        xx = xx[::-1]
    shade = np.clip(1 - xx / 0.58, 0, 1) ** 1.3 * 0.78
    arr = arr * (1 - shade)[None, :, None] + np.array(INK, np.float32) * shade[None, :, None]
    im = Image.fromarray(arr.astype(np.uint8)).convert("RGBA")
    d = ImageDraw.Draw(im)
    x0 = 40 if side == "left" else W - 40
    anchor = "lm" if side == "left" else "rm"
    for i, (t, col) in enumerate(((headline[0], WHITE), (headline[1], YELLOW))):
        ft = fit_font(t, 600, 150, min_size=70)
        outlined(d, (x0, 110 + i * 150), t, ft, col, 12, INK, anchor)
    if fx == "chalk":
        _chalk(im, side)
    if fx == "oddstar":
        _odd_star(im)
    if isinstance(prop, tuple):
        pim, (px, py), ang = prop
        pim = pim.rotate(ang, expand=True, resample=Image.BICUBIC)
        im.alpha_composite(pim, (int(px), int(py)))
    elif prop is not None:
        im.alpha_composite(card(prop, pad=10), (12, 316))
    if say:
        bubble(im, say, say_at, mouth)
    if tag:
        sticker(im, [tag], 250 if side == "left" else W - 250, 610, angle=-6, size=46)
    return im


def _neon(im: Image.Image) -> Image.Image:
    """Étalonnage cyberpunk : ombres cyan, hautes lumières magenta, lignes de balayage."""
    a = np.asarray(im.convert("L")).astype(np.float32) / 255
    lo, hi = np.array([10, 30, 70], np.float32), np.array([255, 60, 200], np.float32)
    rgb = lo + (hi - lo) * a[..., None] ** 0.9
    rgb = rgb * 0.75 + np.asarray(im).astype(np.float32) * 0.25
    rgb[::4] *= 0.82
    return Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8))


def _chalk(im: Image.Image, side: str):
    """Calculs écrits à la craie dans le décor (thème maths), du côté opposé au titre."""
    lay = Image.new("RGBA", im.size, (0, 0, 0, 0))
    items = ["7 × 8", "√81", "12²", "÷", "+", "π", "3³", "x = ?", "%", "∑"]
    rnd = random.Random(7)
    x0 = 560 if side == "left" else 60
    for i, t in enumerate(items):
        f = font(rnd.randint(46, 84), "Bold")
        tl = Image.new("RGBA", (360, 140), (0, 0, 0, 0))
        ImageDraw.Draw(tl).text((10, 10), t, font=f, fill=(255, 255, 240, 150))
        tl = tl.rotate(rnd.uniform(-18, 18), expand=True, resample=Image.BICUBIC)
        lay.alpha_composite(tl, (x0 + rnd.randint(0, 560), rnd.randint(0, 520)))
    im.alpha_composite(lay.filter(ImageFilter.GaussianBlur(0.8)))


def _odd_star(im: Image.Image):
    """La Nuit étoilée : une étoile devient rouge, l'intrus à trouver."""
    a = np.asarray(im.convert("RGB")).astype(np.int16)
    yy, xx = np.mgrid[0:H, 0:W]
    cx, cy, r = 760, 112, 44
    m = ((xx - cx) ** 2 + (yy - cy) ** 2) < r * r
    bright = a[..., 0] + a[..., 1] > 330
    sel = m & bright
    a[sel] = np.array([235, 40, 40])
    im.paste(Image.fromarray(a.astype(np.uint8)).convert("RGBA"), (0, 0))


def prop_card(content: Image.Image, w: int) -> Image.Image:
    c = content.convert("RGBA")
    c = c.resize((w, int(c.height * w / c.width)), Image.LANCZOS)
    return card(c, pad=12, radius=26)


def word_tile(txt: str, w: int = 520, h: int = 200) -> Image.Image:
    t = Image.new("RGBA", (w, h), (255, 255, 255, 255))
    f = fit_font(txt, w - 40, 120, min_size=40)
    ImageDraw.Draw(t).text((w / 2, h / 2), txt, font=f, fill=INK, anchor="mm")
    return t


# Un tableau CONNU DE TOUS (demande de Nils 24/12 : « que des tableaux viraux ») par sujet : (fichier, point fort x/y, zoom, côté du titre, bulle x/y, bouche x/y).
# Les cadrages sont réglés à l'œil sur le fil simulé ; la bulle cache ce qui ne doit pas être montré (Liberté).
# visages alignés comme des suspects : (tableau, (x, y, largeur) en fraction de la largeur du tableau)
LINEUP = [("monalisa", (0.27, 0.12, 0.46)), ("pearl", (0.12, 0.10, 0.72)), ("scream", (0.30, 0.50, 0.46))]
PAINTING_FOR = {
    "flags100": ("liberty", (0.5, 0.0), 1.9, "left", (610, 420), (830, 335)),
    "capitals100": ("pearl", (0.5, 0.47), 1.0, "right", (70, 430), (470, 470)),
    "novowels100": ("pearl", (0.5, 0.47), 1.0, "right", (70, 430), (470, 470)),
    "math100": ("scream", (0.3, 0.6), 1.35, "left", (520, 470), (900, 330)),
    "logos100": ("monalisa", (0.3, 0.25), 1.7, "left", (470, 520), (860, 450)),
    "smart80": ("monalisa", (0.3, 0.25), 1.7, "left", (470, 520), (860, 450)),
    "animals100": ("ermine", (0.5, 0.62), 1.0, "right", (80, 420), (560, 420)),
    "odd80": ("starry", (0.6, 0.3), 1.0, "left", (560, 430), (760, 150)),
    "iq24": ("monalisa", (0.0, 0.27), 1.45, "left", (850, 575), (850, 495)),
    "cars70": ("monalisa", (0.0, 0.27), 1.45, "left", (900, 600), (870, 495)),
    "cars60": ("scream", (0.3, 0.6), 1.35, "left", (900, 600), (930, 400)),
    "cars80": ("monalisa", (0.0, 0.27), 1.45, "left", (900, 600), (870, 495)),
    "cars50": ("scream", (0.3, 0.6), 1.35, "left", (900, 600), (930, 400)),
    "cars24-set1": ("monalisa", (0.0, 0.27), 1.45, "left", (900, 600), (870, 495)),
    "tools32": ("monalisa", (0.0, 0.27), 1.45, "left", (900, 600), (870, 495)),
    "olditems40": ("scream", (0.3, 0.6), 1.35, "left", (980, 600), (930, 400)),
}


def v_painting_for(theme: str, quizzes: list[dict], n_total: int) -> Image.Image | None:
    """Style D pour un thème : la bulle reprend une vraie question de la vidéo quand il y en a une."""
    if theme not in PAINTING_FOR or not (PAINTINGS / f"{PAINTING_FOR[theme][0]}.jpg").exists():
        return None
    name, focus, zoom, side, at, mouth = PAINTING_FOR[theme]
    if theme == "math100":
        q = pick_math_trap(quizzes)
        say = [q["visual"]["text"]] if q else ["CAN YOU SOLVE IT?"]
        return v_painting(name, focus, zoom, ("MATH", "QUIZ"), say, at, mouth, side, "NO CALCULATOR!", fx="chalk")
    if theme == "capitals100":
        from .quiz import countries

        code = pick_capital_trap(quizzes)
        nm = next((x["name"] for x in countries() if x["cca2"] == code), None) if code else None
        say = ["CAPITAL OF", f"{nm.upper()}?"] if nm and len(nm) <= 14 else ["NAME THE", "CAPITAL!"]
        return v_painting(name, focus, zoom, (str(n_total), "CAPITALS"), say, at, mouth, side, "99% GET IT WRONG")
    if theme == "flags100":
        return v_painting(name, focus, zoom, (str(n_total), "FLAGS"), ["NAME THEM", "ALL!"], at, mouth, side,
                          "EASY → IMPOSSIBLE")
    if theme == "animals100":
        return v_painting(name, focus, zoom, (str(n_total), "ANIMALS"), ["GUESS THEM", "ALL!"], at, mouth, side)
    if theme == "logos100":
        return v_painting(name, focus, zoom, (str(n_total), "LOGOS"), ["NO BRAND", "NAMES!"], at, mouth, side,
                          f"ONLY 1% GET {n_total}/{n_total}")
    if theme == "odd80":
        return v_painting(name, focus, zoom, ("ODD ONE", "OUT"), ["FIND THE", "ODD STAR!"], at, mouth, side,
                          f"{n_total} PUZZLES", fx="oddstar")
    if theme == "novowels100":
        return v_painting(name, focus, zoom, ("NO", "VOWELS"), ["GUESS THE", "COUNTRY!"], at, mouth, side)
    if theme.startswith("cars24-"):  # même voiture que la miniature « voiture » : le test ne compare que le style
        from .render169 import _tupled, photo_whole

        q = next((q for q in _all_q(quizzes) if q.get("thumb")), _all_q(quizzes)[0])
        photo = _cover(photo_whole(q["visual"]["file"], _tupled(q["visual"].get("hide"))), 0.5, 0.6, 1.0, 590, 360)
        dec = re.search(r"19(\d)\d", q["options"][q["answer"]]).group(1)
        return v_painting(name, focus, zoom, ("NAME THIS", f"{dec}0s CAR!"), ["99% CAN'T"], at, mouth, side,
                          prop=photo.convert("RGBA"))
    if theme.startswith("cars") or theme in ("olditems40", "tools32"):  # le personnage sèche devant une vraie photo du niveau Hard
        from .render169 import photo_path

        # une photo marquée "thumb" (belle voiture américaine : le public vient de là) si elle est dans la vidéo
        from .photosets import items

        star = {a["slug"] for a in items("tools" if theme == "tools32" else "olditems" if theme == "olditems40" else theme) if a.get("thumb")}
        sets = [q for q in quizzes[min(2, len(quizzes) - 1)]["questions"] if q["type"] == "photoset"]
        q = next((q for q in sets + _all_q(quizzes) if q["answer_code"] in star), sets[0])
        photo = _cover(Image.open(photo_path(q["visual"]["file"])).convert("RGB"), 0.5, 0.5, 1.0, 590, 360)
        head, say = ((("NAME THIS", f"{theme[4:]}s CAR!"), ["99% CAN'T"]) if theme.startswith("cars") else
                     (("NAME THIS", "OLD TOOL!"), ["99% CAN'T"]) if theme == "tools32" else
                     (("WHAT IS", "THIS THING?"), ["NO IDEA!"]))
        return v_painting(name, focus, zoom, head, say, at, mouth, side, prop=photo.convert("RGBA"))
    if theme == "iq24":  # la Joconde pose la vraie énigme « quelle case manque ? » de la vidéo
        from .iq import iq_img

        q = next((x for x in _all_q(quizzes) if x.get("iq_kind") == "matrix"), None)
        return v_painting(name, focus, zoom, ("ONLY 1%", "SOLVE THIS"), ["WHICH TILE", "IS MISSING?"], at, mouth, side,
                          prop=iq_img(q["visual"], 480, 330) if q else None)
    return v_painting(name, focus, zoom, ("HOW SMART", "ARE YOU?"), ["ONLY 1%", f"GET {n_total}/{n_total}"],
                      at, mouth, side)


# ---------- outils de contrôle ----------

def feed(paths: list[Path], out: Path, vs: list[Path] | None = None, titles: list[str] | None = None) -> Path:
    """Fil YouTube simulé (mode sombre, vignettes 360 px de large, taille réelle sur téléphone/ordinateur) :
    nos miniatures au milieu des concurrents. C'est ici qu'on juge, pas en plein écran."""
    items = [(p, True) for p in paths] + [(p, False) for p in (vs or [])]
    random.Random(len(items)).shuffle(items)
    tw, th, gx, gy = 360, 202, 24, 70
    cols = 4
    rows = math.ceil(len(items) / cols)
    sheet = Image.new("RGB", (cols * (tw + gx) + gx, rows * (th + gy) + gy), (15, 15, 15))
    d = ImageDraw.Draw(sheet)
    for i, (p, ours) in enumerate(items):
        im = Image.open(p).convert("RGB")
        if im.height / im.width > 0.6:
            im = im.crop((0, int(im.height * 0.125), im.width, int(im.height * 0.875)))
        x, y = gx + (i % cols) * (tw + gx), gy // 2 + (i // cols) * (th + gy)
        sheet.paste(im.resize((tw, th), Image.LANCZOS), (x, y))
        d.text((x, y + th + 8), ("> NOUS : " if ours else "") + Path(p).stem[:34], font=font(16, "Bold"),
               fill=(255, 210, 0) if ours else (170, 170, 170))
    sheet.save(out, quality=90)
    return out


def _demo(theme: str, seed: int, out: Path) -> list[Path]:
    """Rejoue les questions d'une longue déjà publiée (même graine) et fabrique ses 3 miniatures."""
    from .longform import THEMES
    from .quiz import build_quiz

    th = THEMES[theme]
    rounds = list(th.get("qtypes") or [th["qtype"]] * len(th["levels"]))
    n_q = int(th.get("per_round") or 20)
    quizzes, seen = [], set()
    for i, qt in enumerate(rounds):
        tier = th["levels"][i][1]
        try:
            z = build_quiz(qt, n_q, "en", seed + i, tier=tier, exclude=seen, avoid_recent=False)
        except (ValueError, IndexError, RuntimeError):
            z = build_quiz(qt, n_q, "en", seed + i, tier=tier, avoid_recent=False)
        seen.update(q.get("answer_code", "") for q in z["questions"])
        quizzes.append(z)
    out.mkdir(parents=True, exist_ok=True)
    return make_variants(theme, th, quizzes, n_q * len(rounds), out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("demo")
    a.add_argument("--theme", required=True)
    a.add_argument("--seed", type=int, default=1)
    a.add_argument("--out", type=Path, default=Path("out/thumbs"))
    r = sub.add_parser("regen")
    r.add_argument("--video", required=True, help="identifiant YouTube d'une longue du registre data/videos.csv")
    r.add_argument("--out", type=Path, default=Path("out/thumbs"))
    b = sub.add_parser("feed")
    b.add_argument("paths", nargs="+", type=Path)
    b.add_argument("--out", type=Path, default=Path("out/feed.jpg"))
    b.add_argument("--vs", nargs="*", type=Path, default=[])
    args = ap.parse_args()
    if args.cmd == "demo":
        _demo(args.theme, args.seed, args.out / args.theme)
    elif args.cmd == "regen":
        from . import ledger

        row = next(v for v in ledger.videos() if v.get("youtube_id") == args.video)
        theme = row["hook_style"].split(":", 1)[1]
        seed = int(row["quiz_hash"].split("-", 1)[1])
        _demo(theme, seed, args.out / args.video)
    else:
        print(feed(args.paths, args.out, args.vs))
