"""Énigmes de logique dessinées par le code (26/12) : longue « IQ Test », hors géographie.

Relevé du 26/12 sur 743 chaînes de quiz : chez les chaînes de 60 vidéos ou moins, les tests de QI et énigmes
visuelles percent bien plus que la géographie. Chaque énigme est construite à partir de sa solution, la réponse
est donc toujours juste ; tests/test_iq.py recompte les figures par une autre méthode.

Une question = un dessin (carte de gauche) + 4 réponses, en texte ou en images (`tiles`), + une explication courte.
"""
from __future__ import annotations

import json
import math
import random
from functools import lru_cache

from PIL import Image, ImageDraw

from .render import GREEN, INK, WHITE, font

COLORS = {"red": (230, 57, 70), "blue": (29, 110, 230), "green": (20, 160, 100), "orange": (245, 140, 0),
          "purple": (130, 60, 220)}
SHAPES = ["circle", "square", "triangle", "star", "diamond", "hexagon"]
# ordre des énigmes par niveau : la première est lisible d'un coup d'œil, deux voisines ne se ressemblent jamais
PLAN = {
    "easy": ["sequence", "series", "matrix", "equation", "squares", "mirror"],
    "medium": ["matrix", "triangles", "series", "mirror", "cubes", "equation"],
    "hard": ["cubes", "matrix", "triangles", "series", "mirror", "sequence"],
    "impossible": ["mirror", "series", "triangles", "matrix", "equation", "cubes"],
}
LEVEL = {"easy": 0, "medium": 1, "hard": 2, "impossible": 3}
SS = 2  # dessin 2 fois plus grand puis réduit : bords lisses


# ---------- génération ----------

def _near(ans: int, rnd: random.Random, steps=(1, 2, 3, 4)) -> list[int]:
    c = [ans + s * d for d in steps for s in (-1, 1) if ans + s * d > 0]
    rnd.shuffle(c)
    return c[:3]


def _series(lv: int, rnd: random.Random):
    if lv == 0:
        a, k = rnd.randint(2, 9), rnd.randint(3, 7)
        s, why = [a + i * k for i in range(6)], f"Add {k} each time"
    elif lv == 1:
        if rnd.random() < 0.5:
            a = rnd.choice([2, 3, 5])
            s, why = [a * 2 ** i for i in range(6)], "Double it each time"
        else:
            a = rnd.randint(1, 6)
            s = [a]
            for i in range(1, 6):
                s.append(s[-1] + i + 1)
            why = "Add 2, then 3, then 4, then 5, then 6"
    elif lv == 2:
        if rnd.random() < 0.5:
            a, b = rnd.randint(1, 3), rnd.randint(3, 5)
            s = [a, b]
            while len(s) < 6:
                s.append(s[-1] + s[-2])
            why = "Each number is the sum of the two before it"
        else:
            k = rnd.randint(1, 4)
            s, why = [i * i + k for i in range(2, 8)], f"Square numbers plus {k}: 2×2+{k}, 3×3+{k}, 4×4+{k}…"
    else:
        if rnd.random() < 0.5:
            a, k = rnd.randint(2, 5), rnd.randint(1, 3)
            s = [a]
            for _ in range(5):
                s.append(s[-1] * 2 + k)
            why = f"Double it, then add {k}"
        else:
            a, b, p, m = rnd.randint(2, 6), rnd.randint(20, 30), rnd.randint(3, 6), rnd.randint(2, 4)
            s, why = [a, b, a + p, b - m, a + 2 * p, b - 2 * m], f"Two series mixed: one goes +{p}, the other −{m}"
    ans = s[-1]
    return {"what": "series", "seq": s[:-1]}, ans, _near(ans, rnd, (1, 2, 4, 6)), why


def _tile(shape: str, color: str, n: int = 1, fill: bool = True, rot: int = 0) -> dict:
    return {"shape": shape, "color": color, "n": n, "fill": fill, "rot": rot}


def _matrix(lv: int, rnd: random.Random):
    """Grille 3 x 3 : chaque attribut suit une règle de ligne et de colonne ; la dernière case manque."""
    sh, co = rnd.sample(SHAPES, 3), rnd.sample(list(COLORS), 3)

    def cell(r, c):
        if lv == 0:    # forme par ligne, couleur par colonne
            return _tile(sh[r], co[c])
        if lv == 1:    # forme par ligne, nombre par colonne
            return _tile(sh[r], co[r], c + 1)
        if lv == 2:    # chaque forme et chaque couleur une fois par ligne et par colonne
            return _tile(sh[(r + c) % 3], co[(r - c) % 3])
        return _tile(sh[(r + c) % 3], co[(r - c) % 3], c + 1, fill=r != 1)

    grid = [[cell(r, c) for c in range(3)] for r in range(3)]
    ans = grid[2][2]
    wrong = []
    alts = [dict(ans, shape=sh[k]) for k in range(3)] + [dict(ans, color=co[k]) for k in range(3)]
    if lv in (1, 3):
        alts += [dict(ans, n=k) for k in (1, 2)]
    if lv == 3:
        alts += [dict(ans, fill=not ans["fill"])]
    rnd.shuffle(alts)
    for a in alts:
        if a != ans and a not in wrong:
            wrong.append(a)
    why = ["Rows keep the shape, columns keep the color", "Rows keep the shape, columns count 1, 2, 3",
           "Every row and column has each shape and each color once",
           "Each shape and color once per row · columns count 1, 2, 3"][lv]
    return {"what": "matrix", "grid": grid}, ans, wrong[:3], why


def _sequence(lv: int, rnd: random.Random):
    """Une aiguille tourne d'un angle constant (et un point tourne dans l'autre sens à partir de Hard)."""
    step = rnd.choice([45, 90]) if lv == 0 else rnd.choice([135, 225])
    start, d0 = rnd.randrange(0, 360, 45), rnd.randrange(0, 360, 45)
    dstep = 0 if lv < 2 else -rnd.choice([45, 90])
    col = rnd.choice(list(COLORS))

    def dial(k):
        return {"dial": (start + k * step) % 360, "dot": None if lv < 2 else (d0 + k * dstep) % 360, "color": col}

    ans = dial(4)
    pool = [dict(ans, dial=(ans["dial"] + d) % 360) for d in (45, 90, 180, 270)]
    if lv >= 2:
        pool += [dict(ans, dot=(ans["dot"] + d) % 360) for d in (90, 180)]
    rnd.shuffle(pool)
    why = f"The hand turns {step}° clockwise each time" + ("" if lv < 2 else f", the dot goes back {-dstep}°")
    return {"what": "sequence", "dials": [dial(k) for k in range(4)]}, ans, pool[:3], why


def _triangles(lv: int, rnd: random.Random):
    rays, rows = {0: (3, 1), 1: rnd.choice([(3, 2), (4, 1)]), 2: rnd.choice([(4, 2), (3, 3)]),
                  3: rnd.choice([(4, 3), (5, 2)])}[lv]
    ans = rows * math.comb(rays, 2)
    return ({"what": "triangles", "rays": rays, "rows": rows}, ans, _near(ans, rnd, (1, 2, 3)),
            f"{math.comb(rays, 2)} triangles for each of the {rows} base lines" if rows > 1
            else " + ".join(map(str, range(rays - 1, 0, -1))) + f" = {ans}, from the smallest to the biggest")


def _squares(lv: int, rnd: random.Random):
    n = 2 if lv == 0 else 3 if lv == 1 else 4
    parts = [(n - k + 1) ** 2 for k in range(1, n + 1)]
    ans = sum(parts)
    return ({"what": "squares", "n": n}, ans, _near(ans, rnd, (1, 2, 4)),
            " + ".join(str(p) for p in parts) + f" = {ans} squares of every size")


def _equation(lv: int, rnd: random.Random):
    a, b, c = rnd.sample(range(2, 10), 3)
    sh, co = rnd.sample(SHAPES, 3), rnd.sample(list(COLORS), 3)
    lines = [[[0, 0, 0], ["+", "+"], 3 * a], [[0, 1, 1], ["+", "+"], a + 2 * b]]
    if lv == 0:
        last, ans, why = [[0, 1], ["+"]], a + b, f"{a} + {b} = {a + b}"
    elif lv == 1:
        lines.append([[1, 2], ["+"], b + c])
        last, ans, why = [[0, 1, 2], ["+", "+"]], a + b + c, f"{a} + {b} + {c} = {a + b + c}"
    else:  # le piège : multiplication avant l'addition
        lines.append([[2, 2, 1], ["+", "+"], 2 * c + b])
        last, ans = [[0, 1, 2], ["+", "×"]], a + b * c
        why = f"Multiply first: {a} + {b} × {c} = {a} + {b * c} = {ans}"
    trap = [(a + b) * c] if lv >= 2 and (a + b) * c != ans else []
    wrong = trap + [x for x in _near(ans, rnd, (1, 2, 3)) if x not in trap]
    return ({"what": "equation", "shapes": sh, "colors": co, "lines": lines, "last": last, "vals": [a, b, c]},
            ans, wrong[:3], why)


def _cubes(lv: int, rnd: random.Random):
    """Pile de cubes : les hauteurs baissent vers l'avant, le sommet de chaque colonne reste donc visible."""
    w, dp, top = {0: (2, 2, 2), 1: (3, 2, 3), 2: (3, 3, 3), 3: (4, 3, 4)}[lv]
    while True:
        h = [[0] * dp for _ in range(w)]
        for x in range(w):
            for y in range(dp):
                cap = min([top] + ([h[x - 1][y]] if x else []) + ([h[x][y - 1]] if y else []))
                h[x][y] = top if x == y == 0 else rnd.randint(max(0, cap - 1), cap)
        ans = sum(map(sum, h))
        if ans >= w * dp + lv:
            break
    layers = [sum(1 for col in h for v in col if v > z) for z in range(top)]
    return ({"what": "cubes", "h": h}, ans, _near(ans, rnd, (1, 2, 3)),
            "Layer by layer, bottom to top: " + " + ".join(map(str, layers)) + f" = {ans}")


# pièces chirales : aucune rotation ne donne leur reflet
PIECES = [[(0, 0), (0, 1), (0, 2), (1, 2)], [(0, 0), (1, 0), (0, 1), (1, 1), (0, 2)],
          [(0, 0), (0, 1), (0, 2), (1, 1), (0, 3)], [(1, 0), (0, 1), (1, 1), (1, 2), (2, 2)],
          [(0, 0), (1, 0), (1, 1), (1, 2), (1, 3)], [(0, 0), (0, 1), (1, 1), (1, 2), (1, 3)]]


def turn(cells, k: int, mirror: bool = False) -> list[tuple[int, int]]:
    c = [(-x, y) if mirror else (x, y) for x, y in cells]
    for _ in range(k % 4):
        c = [(-y, x) for x, y in c]
    mx, my = min(x for x, _ in c), min(y for _, y in c)
    return sorted((x - mx, y - my) for x, y in c)


def _mirror(lv: int, rnd: random.Random):
    p = PIECES[rnd.choice([(1,), (4, 5), (0, 2), (3,)][lv])]  # une pièce différente à chaque niveau
    col = rnd.choice(list(COLORS))
    ks = rnd.sample(range(4), 4)
    mk = lambda k, m: {"cells": [list(c) for c in turn(p, k, m)], "color": col}  # noqa: E731
    return ({"what": "piece", "piece": mk(0, False)}, mk(ks[0], True), [mk(k, False) for k in ks[1:]],
            "It is a mirror image. The other three are only rotated")


MAKERS = {"series": _series, "matrix": _matrix, "sequence": _sequence, "triangles": _triangles, "squares": _squares,
          "equation": _equation, "cubes": _cubes, "mirror": _mirror}
PROMPT = {"series": "What number comes next?", "matrix": "Which tile is missing?",
          "sequence": "What comes next?", "triangles": "How many triangles?", "squares": "How many squares?",
          "equation": "Solve the last line!", "cubes": "How many cubes? (hidden ones count too)",
          "mirror": "Which one is NOT the same shape?"}


def make_iq(tier: str, rnd: random.Random, used: set[str]) -> dict:
    """Question au format de quiz.make_question. Le type d'énigme suit PLAN, dans l'ordre du niveau."""
    done = sum(1 for u in used if u.startswith(f"iq:{tier}:"))
    kind = PLAN[tier][done % len(PLAN[tier])]
    for _ in range(60):
        spec, ans, wrong, why = MAKERS[kind](LEVEL[tier], rnd)
        key = f"iq:{tier}:{json.dumps(spec, sort_keys=True)}"
        if key not in used and len(wrong) == 3:
            break
    opts = [ans, *wrong]
    rnd.shuffle(opts)
    idx = opts.index(ans)
    visual = {"kind": "iq", **spec}
    if isinstance(ans, dict):
        visual["tiles"] = opts
        labels = list("ABCD")
    else:
        labels = [str(o) for o in opts]
    return {"type": "iq", "tier": tier, "ids": [key], "answer_code": "", "prompt": PROMPT[kind],
            "voice_q": PROMPT[kind], "voice_a": labels[idx], "visual": visual, "options": labels, "answer": idx,
            "note": "", "fact": why, "iq_kind": kind}


# ---------- dessin ----------

def _poly(shape: str, cx, cy, r, rot=0):
    n, off = {"triangle": (3, -90), "square": (4, -45), "diamond": (4, -90), "hexagon": (6, 0)}.get(shape, (5, -90))
    if shape == "star":
        return [(cx + (r if k % 2 == 0 else r * 0.45) * math.cos(math.radians(-90 + 36 * k + rot)),
                 cy + (r if k % 2 == 0 else r * 0.45) * math.sin(math.radians(-90 + 36 * k + rot))) for k in range(10)]
    r = r * (1.1 if shape == "square" else 1.0)
    return [(cx + r * math.cos(math.radians(off + 360 * k / n + rot)),
             cy + r * math.sin(math.radians(off + 360 * k / n + rot))) for k in range(n)]


def _shape(d, shape, color, cx, cy, r, fill=True):
    col = COLORS[color]
    w = max(4, int(r * 0.17))
    if shape == "circle":
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=col if fill else None, outline=col, width=w)
        return
    pts = _poly(shape, cx, cy, r)
    if fill:
        d.polygon(pts, fill=col)
    else:
        d.line(pts + pts[:2], fill=col, width=w, joint="curve")


def _draw_tile(d, t: dict, cx, cy, s):
    """Contenu d'une case (forme, cadran ou pièce) centré en cx, cy dans un carré de côté s."""
    if "cells" in t:
        cells = t["cells"]
        w, h = max(x for x, _ in cells) + 1, max(y for _, y in cells) + 1
        u = min(s * 0.8 / max(w, h), s * 0.25)
        x0, y0 = cx - w * u / 2, cy - h * u / 2
        for x, y in cells:
            d.rounded_rectangle((x0 + x * u + 2, y0 + y * u + 2, x0 + (x + 1) * u - 2, y0 + (y + 1) * u - 2),
                                u * 0.12, fill=COLORS[t["color"]])
    elif "dial" in t:
        r = s * 0.42
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(238, 242, 252), outline=INK, width=max(4, int(s * 0.03)))
        a = math.radians(t["dial"] - 90)
        tip = (cx + r * 0.82 * math.cos(a), cy + r * 0.82 * math.sin(a))
        b = r * 0.2
        d.polygon([tip, (cx + b * math.cos(a + 1.571), cy + b * math.sin(a + 1.571)),
                   (cx + b * math.cos(a - 1.571), cy + b * math.sin(a - 1.571))], fill=COLORS[t["color"]])
        d.ellipse((cx - b, cy - b, cx + b, cy + b), fill=COLORS[t["color"]])
        if t.get("dot") is not None:
            a = math.radians(t["dot"] - 90)
            x, y, q = cx + r * math.cos(a), cy + r * math.sin(a), s * 0.075
            d.ellipse((x - q, y - q, x + q, y + q), fill=INK, outline=WHITE, width=max(2, int(s * 0.012)))
    else:
        n = t["n"]
        r = s * (0.36 if n == 1 else 0.2 if n == 2 else 0.17)
        for x, y in {1: [(0, 0)], 2: [(-0.23, 0), (0.23, 0)], 3: [(-0.22, 0.18), (0.22, 0.18), (0, -0.2)]}[n]:
            _shape(d, t["shape"], t["color"], cx + x * s, cy + y * s, r, t["fill"])


def _text(d, xy, s, size, fill=INK, anchor="mm"):
    d.text(xy, s, font=font(int(size), "Black"), fill=fill, anchor=anchor)


def _qmark(d, cx, cy, s, sol=None):
    """Case « ? » ; à la réponse, la solution prend sa place, en vert (nombre) ou sur fond vert clair (dessin)."""
    if sol is not None:
        d.rounded_rectangle((cx - s / 2, cy - s / 2, cx + s / 2, cy + s / 2), s * 0.14, outline=GREEN,
                            width=max(4, int(s * 0.04)), fill=(222, 250, 232) if isinstance(sol, dict) else GREEN)
        if isinstance(sol, dict):
            _draw_tile(d, sol, cx, cy, s * 0.95)
        else:
            _text(d, (cx, cy), sol, s * {1: 0.68, 2: 0.55}.get(len(sol), 0.4), WHITE)
        return
    d.rounded_rectangle((cx - s / 2, cy - s / 2, cx + s / 2, cy + s / 2), s * 0.14, fill=(255, 222, 0))
    _text(d, (cx, cy + s * 0.02), "?", s * 0.68)


@lru_cache(maxsize=64)
def _card(spec: str, w: int, h: int) -> Image.Image:
    v = json.loads(spec)
    W, H = w * SS, h * SS
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, W - 1, H - 1), 40 * SS, fill=(255, 255, 255, 250))
    k, sol = v["what"], v.get("solution")
    if k == "series":
        seq = v["seq"]
        cols, s = 3, H * 0.4
        for i in range(6):
            cx, cy = W * (0.5 + (i % cols - 1) * 0.31), H * (0.27 + (i // cols) * 0.46)
            if i == 5:
                _qmark(d, cx, cy, s * 0.92, sol)
            else:
                d.rounded_rectangle((cx - s / 2, cy - s / 2, cx + s / 2, cy + s / 2), s * 0.14,
                                    fill=(29, 78, 216) if i % 2 == 0 else (99, 60, 220))
                _text(d, (cx, cy), str(seq[i]), s * (0.5 if seq[i] < 100 else 0.38), WHITE)
    elif k == "matrix":
        s = H * 0.3
        for r in range(3):
            for c in range(3):
                cx, cy = W / 2 + (c - 1) * s * 1.05, H / 2 + (r - 1) * s * 1.05
                if r == c == 2:
                    _qmark(d, cx, cy, s, sol)
                    continue
                d.rounded_rectangle((cx - s / 2, cy - s / 2, cx + s / 2, cy + s / 2), s * 0.1, fill=(238, 242, 252))
                _draw_tile(d, v["grid"][r][c], cx, cy, s)
    elif k == "sequence":
        s = H * 0.43
        for i in range(5):
            row = 0 if i < 3 else 1
            cx = W * (0.5 + (i - 1) * 0.31) if row == 0 else W * (0.5 + (i - 3.5) * 0.31)
            cy = H * (0.27 + row * 0.46)
            _qmark(d, cx, cy, s * 0.84, sol) if i == 4 else _draw_tile(d, v["dials"][i], cx, cy, s)
    elif k == "triangles":
        ax, ay, x0, x1, yb = W / 2, H * 0.07, W * 0.14, W * 0.86, H * 0.92
        lw = 9 * SS
        rays, rows = v["rays"], v["rows"]
        for j in range(rows):
            f = 1 - j * (0.62 / rows if rows > 2 else 0.34)
            y = ay + (yb - ay) * f
            d.line((ax + (x0 - ax) * f, y, ax + (x1 - ax) * f, y), fill=(29, 78, 216), width=lw)
        for i in range(rays):
            x = x0 + (x1 - x0) * i / (rays - 1)
            d.line((ax, ay, x, yb), fill=(29, 78, 216), width=lw)
        for x, y in ((ax, ay), (x0, yb), (x1, yb)):
            d.ellipse((x - lw / 2, y - lw / 2, x + lw / 2, y + lw / 2), fill=(29, 78, 216))
    elif k == "squares":
        n, s = v["n"], H * 0.84
        x0, y0, u, lw = W / 2 - s / 2, H / 2 - s / 2, s / v["n"], 9 * SS
        for i in range(n + 1):
            d.line((x0 - lw / 2, y0 + i * u, x0 + s + lw / 2, y0 + i * u), fill=(29, 78, 216), width=lw)
            d.line((x0 + i * u, y0 - lw / 2, x0 + i * u, y0 + s + lw / 2), fill=(29, 78, 216), width=lw)
    elif k == "equation":
        rows = [(ln[0], ln[1], str(ln[2])) for ln in v["lines"]] + [(v["last"][0], v["last"][1], "?")]
        rh = H * 0.92 / len(rows)
        u = min(rh * 0.78, W * 0.125)
        for j, (ids, ops, res) in enumerate(rows):
            cy = H * 0.04 + rh * (j + 0.5)
            if res == "?":
                d.rounded_rectangle((W * 0.03, cy - rh * 0.47, W * 0.97, cy + rh * 0.47), 24 * SS, fill=(238, 242, 252))
            x = W / 2 - (len(ids) * 2 * u * 0.92 + u * 1.3) / 2 + u * 0.5
            for i, sid in enumerate(ids):
                _shape(d, v["shapes"][sid], v["colors"][sid], x, cy, u * 0.46)
                x += u * 0.92
                _text(d, (x, cy), ops[i] if i < len(ops) else "=", u * 0.66)
                x += u * 0.92
            if res == "?":
                _qmark(d, x + u * 0.1, cy, u * 0.95, sol)
            else:
                _text(d, (x + u * 0.1, cy), res, u * 0.8)
    elif k == "cubes":
        hh = v["h"]
        w_, dp, top = len(hh), len(hh[0]), max(map(max, hh))
        u = min(W * 0.84 / ((w_ + dp) * 0.866), H * 0.84 / ((w_ + dp) / 2 + top))
        iso = lambda x, y, z: ((x - y) * 0.866 * u, (x + y) * 0.5 * u - z * u)  # noqa: E731
        ys = [iso(x + dx, y + dy, z)[1] for x in range(w_) for y in range(dp) for z in (0, hh[x][y])
              for dx in (0, 1) for dy in (0, 1) if hh[x][y]]
        xs = [iso(x + dx, y + dy, 0)[0] for x in range(w_) for y in range(dp) for dx in (0, 1) for dy in (0, 1)
              if hh[x][y]]
        ox, oy = W / 2 - (min(xs) + max(xs)) / 2, H / 2 - (min(ys) + max(ys)) / 2
        for x in range(w_):
            for y in range(dp):
                for z in range(hh[x][y]):
                    P = lambda a, b, c: (ox + iso(a, b, c)[0], oy + iso(a, b, c)[1])  # noqa: E731, B023
                    for pts, col in (([P(x, y, z + 1), P(x + 1, y, z + 1), P(x + 1, y + 1, z + 1), P(x, y + 1, z + 1)],
                                      (255, 196, 61)),
                                     ([P(x, y + 1, z + 1), P(x + 1, y + 1, z + 1), P(x + 1, y + 1, z), P(x, y + 1, z)],
                                      (245, 140, 0)),
                                     ([P(x + 1, y, z + 1), P(x + 1, y + 1, z + 1), P(x + 1, y + 1, z), P(x + 1, y, z)],
                                      (200, 95, 0))):
                        d.polygon(pts, fill=col)
                        d.line(pts + pts[:2], fill=(60, 30, 0), width=5 * SS, joint="curve")
    elif k == "piece":
        _draw_tile(d, v["piece"], W / 2, H / 2, H * 0.95)
    return im.resize((w, h), Image.LANCZOS)


def iq_img(v: dict, w: int = 900, h: int = 620, solution=None) -> Image.Image:
    spec = {k: x for k, x in v.items() if k not in ("kind", "tiles")}
    if solution is not None:
        spec["solution"] = solution
    return _card(json.dumps(spec, sort_keys=True), w, h)


@lru_cache(maxsize=64)
def _opt(spec: str, w: int, h: int, fill: tuple) -> Image.Image:
    im = Image.new("RGBA", (w * SS, h * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, w * SS - 1, h * SS - 1), 28 * SS, fill=fill)
    _draw_tile(d, json.loads(spec), w * SS / 2, h * SS / 2, h * SS * 0.92)
    return im.resize((w, h), Image.LANCZOS)


def opt_img(tile: dict, w: int, h: int, fill: tuple = (255, 255, 255, 250)) -> Image.Image:
    return _opt(json.dumps(tile, sort_keys=True), w, h, fill)
