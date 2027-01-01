"""Génération de quiz à partir des données ouvertes : chaque vidéo a des questions uniques."""
from __future__ import annotations

import hashlib
import json
import math
import random
from functools import lru_cache

from PIL import Image

from . import ledger
from .config import DATA
from .i18n import T, country_name

EXCLUDED = {"PSE", "XKX", "TWN", "ESH"}

QUIZ_TYPES = ["flag", "shape", "capital", "higher_lower", "odd_one_out", "flag_zoom"]

# Bornes de rang d'obscurité par niveau (0 = pays le plus connu).
TIERS = {
    "easy": (0, 45),
    "medium": (35, 95),
    "hard": (80, 150),
    "impossible": (140, 400),
}


@lru_cache(maxsize=1)
def countries() -> list[dict]:
    data = json.loads((DATA / "countries.json").read_text(encoding="utf-8"))
    # On écarte les territoires contestés : pas de polémique, pas de signalements.
    data = [c for c in data if c["cca3"] not in EXCLUDED]
    return sorted(data, key=lambda c: c["obscurity"])


@lru_cache(maxsize=1)
def shapes() -> dict:
    return json.loads((DATA / "shapes.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=256)
def flag_signature(code: str) -> tuple:
    im = Image.open(DATA / "flags" / f"{code.lower()}.png").convert("RGB").resize((6, 4))
    return tuple(im.tobytes())


def _flag_distance(a: str, b: str) -> float:
    sa, sb = flag_signature(a), flag_signature(b)
    return sum((x - y) ** 2 for x, y in zip(sa, sb)) ** 0.5


def tier_plan(n: int) -> list[str]:
    """Difficulté croissante, dernière question « impossible »."""
    plan = []
    for i in range(n - 1):
        f = i / max(1, n - 2)
        plan.append("easy" if f < 0.34 else "medium" if f < 0.7 else "hard")
    plan.append("impossible")
    return plan


def _pool(tier: str, exclude: set[str], need_shape: bool = False) -> list[dict]:
    lo, hi = TIERS[tier]
    cs = countries()[lo:hi]
    return [c for c in cs if c["cca2"] not in exclude and (c["has_shape"] or not need_shape)]


def _recent_answers(qtype: str, lookback: int = 40) -> set[str]:
    used: set[str] = set()
    for v in ledger.videos()[-lookback:]:
        if v.get("quiz_type") == qtype and v.get("answers"):
            used.update(v["answers"].split("|"))
    return used


def _distractors(ans: dict, k: int, tier: str, rnd: random.Random, by: str = "region") -> list[dict]:
    cands = [c for c in countries() if c["cca2"] != ans["cca2"]]
    if by == "flag":
        cands.sort(key=lambda c: _flag_distance(ans["cca2"], c["cca2"]))
        top = cands[: {"easy": 40, "medium": 14, "hard": 8, "impossible": 5}[tier]]
        if tier == "easy":
            top = [c for c in top if c["obscurity"] < countries()[90]["obscurity"]] or top
        return rnd.sample(top, k)
    same = [c for c in cands if c["subregion"] == ans["subregion"]]
    region = [c for c in cands if c["region"] == ans["region"]]
    if tier in ("hard", "impossible") and len(same) >= k:
        return rnd.sample(same, k)
    pool = region if len(region) >= k and tier != "easy" else cands[:120]
    return rnd.sample(pool, k)


US_BRANDS = ("AMC Buick Cadillac Checker Chevrolet Chrysler DeSoto Dodge Edsel Ford Hudson Imperial International Jeep "
             "Lincoln Mercury Nash Oldsmobile Packard Plymouth Pontiac Rambler Shelby Studebaker Willys Kaiser").split()


def _american(car: dict) -> bool:
    return car["name"].split()[0] in US_BRANDS


def _mc(ans_label: str, wrong: list[str], rnd: random.Random) -> tuple[list[str], int]:
    opts = wrong + [ans_label]
    rnd.shuffle(opts)
    return opts, opts.index(ans_label)


def _fmt_num(n: float) -> str:
    if n >= 1e9:
        return f"{n / 1e9:.1f}B"
    if n >= 1e6:
        return f"{n / 1e6:.1f}M"
    if n >= 1e3:
        return f"{n / 1e3:.0f}K"
    return f"{n:.0f}"


def math_question(tier: str, rnd: random.Random) -> tuple[str, int]:
    """Calcul mental (15/12, 1er thème hors géo) : réponse entière calculée par le code, donc exacte.
    Niveaux calqués sur les quiz de maths Easy → Impossible qui font des millions de vues en 2026."""
    r = rnd.randint
    if tier == "easy":
        k = rnd.choice("+-x")
        if k == "+":
            a, b = r(3, 20), r(3, 20)
            return f"{a} + {b}", a + b
        if k == "-":
            a = r(10, 30)
            b = r(2, a - 1)
            return f"{a} − {b}", a - b
        a, b = r(2, 9), r(2, 9)
        return f"{a} × {b}", a * b
    if tier == "medium":
        k = rnd.choice(["+", "-", "x", "/", "sq"])
        if k == "+":
            a, b = r(21, 89), r(11, 79)
            return f"{a} + {b}", a + b
        if k == "-":
            a = r(40, 99)
            b = r(11, a - 5)
            return f"{a} − {b}", a - b
        if k == "x":
            a, b = r(6, 12), r(6, 12)
            return f"{a} × {b}", a * b
        if k == "/":
            b, q = r(3, 12), r(3, 12)
            return f"{b * q} ÷ {b}", q
        a = r(11, 15)
        return f"{a}²", a * a
    if tier == "hard":
        k = rnd.choice(["x", "ops", "pct", "sqrt", "-"])
        if k == "x":
            a, b = r(13, 49), r(3, 9)
            return f"{a} × {b}", a * b
        if k == "ops":
            a, b, c = r(2, 20), r(2, 9), r(2, 9)
            return f"{a} + {b} × {c}", a + b * c
        if k == "pct":
            p = rnd.choice([10, 20, 25, 50])
            n = r(2, 30) * (100 // math.gcd(p, 100))
            return f"{p}% of {n}", p * n // 100
        if k == "sqrt":
            a = r(11, 20)
            return f"√{a * a}", a
        a, b = r(150, 999), r(25, 99)
        return f"{a} − {b}", a - b
    k = rnd.choice(["x", "pct", "paren", "cube", "/"])
    if k == "x":
        a, b = r(13, 39), r(13, 39)
        return f"{a} × {b}", a * b
    if k == "pct":
        p = rnd.choice([12, 15, 35, 45, 75])
        n = r(2, 20) * (100 // math.gcd(p, 100))
        return f"{p}% of {n}", p * n // 100
    if k == "paren":
        a, b, c = r(3, 19), r(3, 19), r(3, 9)
        d = r(2, min(30, (a + b) * c - 12))  # résultat toujours positif (sinon les 4 réponses étaient identiques)
        return f"({a} + {b}) × {c} − {d}", (a + b) * c - d
    if k == "cube":
        a = rnd.choice([4, 5, 6, 7, 8, 9, 11, 12])  # pas 10³ : trop évident pour « Impossible »
        return f"{a}³", a ** 3
    b, q = r(3, 9), r(21, 99)
    return f"{b * q} ÷ {b}", q


def _math_distractors(ans: int, rnd: random.Random) -> list[int]:
    """3 fausses réponses plausibles : erreurs de calcul typiques (±1, ±2, ±10, chiffres inversés)."""
    cands = {ans + d for d in (-10, -2, -1, 1, 2, 10)}
    if ans >= 10 and str(ans)[::-1] != str(ans) and not str(ans).endswith("0"):
        cands.add(int(str(ans)[::-1]))
    cands = sorted(c for c in cands if c > 0 and c != ans)
    rnd.shuffle(cands)
    return cands[:3]


# 17/12 : « Find the Odd One Out » (analyse de niche : puzzles visuels et « odd number » parmi les longues qui
# montent). Une grille de caractères identiques, un seul différent. Paires choisies pour rester distinctes dans
# la police de la chaîne (Montserrat) : pas de I / l, identiques à l'écran.
ODD_PAIRS = {
    "easy": [("X", "Y"), ("A", "V"), ("O", "C"), ("1", "7"), ("M", "W"), ("T", "L"), ("3", "8")],
    "medium": [("E", "F"), ("P", "R"), ("M", "N"), ("V", "Y"), ("C", "G"), ("5", "6"), ("U", "V")],
    "hard": [("O", "Q"), ("6", "9"), ("8", "B"), ("5", "S"), ("2", "Z"), ("E", "F"), ("C", "G")],
    "impossible": [("O", "0"), ("8", "B"), ("O", "Q"), ("5", "S"), ("6", "9"), ("C", "G"), ("D", "O")],
}
ODD_GRID = {"easy": (6, 4), "medium": (9, 5), "hard": (12, 6), "impossible": (15, 8)}


def odd_question(tier: str, rnd: random.Random) -> dict:
    common, odd = rnd.choice(ODD_PAIRS[tier])
    if rnd.random() < 0.5:  # on cherche tantôt l'un, tantôt l'autre
        common, odd = odd, common
    cols, rows = ODD_GRID[tier]
    r, c = rnd.randrange(rows), rnd.randrange(cols)
    return {"common": common, "odd": odd, "cols": cols, "rows": rows, "r": r, "c": c}


def _giveaway(c: dict) -> bool:
    """Capitale qui donne le pays (Luxembourg, Mexico City, Kuwait City, Tunis…) : question sans intérêt."""
    a, b = c["capital"].lower().replace(" city", ""), c["name"].lower()
    return a[:5] == b[:5] or c["cca2"] in ("DZ", "BR")


def make_question(qtype: str, tier: str, rnd: random.Random, used: set[str], lang: str) -> dict:
    tr = T(lang)
    name = lambda c: country_name(c, lang)  # noqa: E731

    if qtype in ("flag", "shape", "flag_zoom"):
        pool = _pool(tier, used, need_shape=qtype == "shape")
        ans = rnd.choice(pool)
        wrong = _distractors(ans, 3, tier, rnd, by="flag" if qtype != "shape" else "region")
        opts, idx = _mc(name(ans), [name(c) for c in wrong], rnd)
        key = {"flag": "q_flag", "shape": "q_shape", "flag_zoom": "q_zoom"}[qtype]
        return {
            "type": qtype, "tier": tier, "ids": [ans["cca2"]], "answer_code": ans["cca2"],
            "prompt": tr[key], "voice_q": tr[key + "_voice"], "voice_a": tr["a_country"].format(name(ans)),
            "visual": {"kind": "shape" if qtype == "shape" else qtype, "code": ans["cca2"],
                       "zoom_seed": rnd.random()},
            "options": opts, "answer": idx, "note": "",
        }

    if qtype == "animal":  # 18/12 : « Guess 100 Animals » (vraies photos Wikimedia, Easy → Impossible)
        from .animals import TOO_EASY, available, credit_line, fun_fact

        zoo = available()
        order = ["easy", "medium", "hard", "impossible"]
        # une vache ou un canard en question 2, juste après « only 1 % know this animal », fait partir (22/12)
        free = [a for a in zoo if a["slug"] not in used and a["name"] not in TOO_EASY]
        d0 = min(abs(order.index(a["tier"]) - order.index(tier)) for a in free)  # niveau voisin si le sien est vide
        ans = rnd.choice([a for a in free if abs(order.index(a["tier"]) - order.index(tier)) == d0])
        near = lambda a: abs(order.index(a["tier"]) - order.index(ans["tier"]))  # noqa: E731
        same = [a for a in zoo if a["group"] == ans["group"] and a["slug"] != ans["slug"]]
        rnd.shuffle(same)
        same.sort(key=near)  # même famille (gros félins, oiseaux…) et difficulté voisine : pas de réponse évidente
        rest = [a for a in zoo if a not in same and a["slug"] != ans["slug"]]
        rnd.shuffle(rest)
        rest.sort(key=near)
        wrong = (same[:3] + rest)[:3]
        opts, idx = _mc(ans["name"], [a["name"] for a in wrong], rnd)
        return {
            "type": "animal", "tier": tier, "ids": [ans["slug"]], "answer_code": ans["slug"],
            "prompt": tr["q_animal"], "voice_q": tr["q_animal"], "voice_a": ans["name"],
            "visual": {"kind": "photo", "file": ans["slug"], "credit": credit_line(ans["credit"])},
            "options": opts, "answer": idx, "note": "", "animal_fact": fun_fact(ans),
        }

    if qtype == "logo":  # 18/12 : « Guess 100 Logos » (symboles sans le nom écrit, Easy → Impossible)
        from .logos import available, credit_line, fact

        brands = available()
        order = ["easy", "medium", "hard", "impossible"]
        free = [b for b in brands if b["slug"] not in used]
        d0 = min(abs(order.index(b["tier"]) - order.index(tier)) for b in free)  # niveau voisin si le sien est vide
        ans = rnd.choice([b for b in free if abs(order.index(b["tier"]) - order.index(tier)) == d0])
        near = lambda b: abs(order.index(b["tier"]) - order.index(ans["tier"]))  # noqa: E731
        same = [b for b in brands if b["group"] == ans["group"] and b["slug"] != ans["slug"]]
        rnd.shuffle(same)
        same.sort(key=near)  # même secteur (autos, fast-food…) et notoriété voisine : pas de réponse évidente
        rest = [b for b in brands if b not in same and b["slug"] != ans["slug"]]
        rnd.shuffle(rest)
        rest.sort(key=near)
        wrong = (same[:3] + rest)[:3]
        opts, idx = _mc(ans["name"], [b["name"] for b in wrong], rnd)
        return {
            "type": "logo", "tier": tier, "ids": [ans["slug"]], "answer_code": ans["slug"],
            "prompt": tr["q_logo"], "voice_q": tr["q_logo"], "voice_a": ans["name"],
            "visual": {"kind": "logo", "file": ans["slug"], "credit": credit_line(ans["credit"])},
            "options": opts, "answer": idx, "note": "", "animal_fact": fact(ans),
        }

    if qtype == "cars":  # 01/01 : Short « voiture », même public que les longues voitures
        from .animals import credit_line
        from .photosets import items

        order = ["easy", "medium", "hard", "impossible"]
        every = [(s, a) for s in ("cars50", "cars60", "cars70", "cars80") for a in items(s)
                 if 1.3 <= a["credit"]["w"] / a["credit"]["h"] <= 2.1 and len(a["name"]) <= 20]
        free = [(s, a) for s, a in every if a["slug"] not in used]
        d0 = min(abs(order.index(a["tier"]) - order.index(tier)) for _, a in free)
        col, ans = rnd.choice([x for x in free if abs(order.index(x[1]["tier"]) - order.index(tier)) == d0])
        # même décennie, même origine (une Pontiac entre une Mini et un Combi ne fait hésiter personne), notoriété voisine
        rest = [a for s, a in every if s == col and a["slug"] != ans["slug"] and _american(a) == _american(ans)]
        rnd.shuffle(rest)
        rest.sort(key=lambda a: abs(order.index(a["tier"]) - order.index(ans["tier"])))
        opts, idx = _mc(ans["name"], [a["name"] for a in rest[:3]], rnd)
        return {
            "type": "cars", "tier": tier, "ids": [ans["slug"]], "answer_code": ans["slug"],
            "prompt": tr["q_cars"].format(col[4:]), "voice_q": "Name this car!", "voice_a": ans["name"],
            "visual": {"kind": "photo", "file": f"{col}/{ans['slug']}", "credit": credit_line(ans["credit"])},
            "options": opts, "answer": idx, "note": "",
        }

    if qtype.startswith("set:"):  # 26/12 : quiz photo par collection (voitures classiques, vieux objets)
        from .animals import credit_line
        from .photosets import items

        name = qtype.removeprefix("set:")
        pool = items(name)
        order = ["easy", "medium", "hard", "impossible"]
        free = [a for a in pool if a["slug"] not in used]
        d0 = min(abs(order.index(a["tier"]) - order.index(tier)) for a in free)
        ans = rnd.choice([a for a in free if abs(order.index(a["tier"]) - order.index(tier)) == d0])
        rest = [a for a in pool if a["slug"] != ans["slug"]]
        rnd.shuffle(rest)
        rest.sort(key=lambda a: abs(order.index(a["tier"]) - order.index(ans["tier"])))  # notoriété voisine
        opts, idx = _mc(ans["name"], [a["name"] for a in rest[:3]], rnd)
        ask = ans.get("ask", tr.get(f"q_set_{name}", tr["q_set"]))
        return {
            "type": "photoset", "tier": tier, "ids": [ans["slug"]], "answer_code": ans["slug"],
            "prompt": ask, "voice_q": ask, "voice_a": ans["name"],
            "visual": {"kind": "photo", "file": f"{name}/{ans['slug']}", "credit": credit_line(ans["credit"])},
            "options": opts, "answer": idx, "note": "", "fact": ans["fact"],
        }

    if qtype.startswith("cars2:"):  # 01/01 : voitures en deux temps (photo seule, puis 4 réponses)
        from .carquiz import make_car

        return make_car(qtype.removeprefix("cars2:"), tier, rnd, used)

    if qtype.startswith("riddle:"):  # 26/12 : énigmes « Who is the thief? » en scènes dessinées
        from .riddles import PREFIX, make_riddle

        return make_riddle(qtype.removeprefix(PREFIX), tier, used)

    if qtype == "iq":  # 26/12 : énigmes de logique dessinées par le code
        from .iq import make_iq

        return make_iq(tier, rnd, used)

    if qtype == "odd_char":
        for _ in range(50):
            g = odd_question(tier, rnd)
            key = f"{g['common']}{g['odd']}{g['r']}.{g['c']}"
            if key not in used:
                break
        return {
            "type": qtype, "tier": tier, "ids": [key], "answer_code": "",
            "prompt": tr["q_odd"], "voice_q": tr["q_odd"], "voice_a": "",
            "visual": {"kind": "oddgrid", "open": True, **g},
            "options": [], "answer": 0, "note": "",
            "fact": f"The odd one: {g['odd']} among the {g['common']}s · row {g['r'] + 1}, column {g['c'] + 1}",
        }

    if qtype == "math":
        for _ in range(50):
            expr, ans = math_question(tier, rnd)
            if expr not in used:
                break
        opts, idx = _mc(str(ans), [str(x) for x in _math_distractors(ans, rnd)], rnd)
        return {
            "type": qtype, "tier": tier, "ids": [expr], "answer_code": "",
            "prompt": tr["q_math"], "voice_q": f"{expr}?", "voice_a": tr["a_plain"].format(ans),
            "visual": {"kind": "word", "text": f"{expr} = ?", "full": f"{expr} = {ans}", "code": "", "big": True},
            "options": opts, "answer": idx, "note": "",
        }

    if qtype == "real_flag":
        from .fakeflag import pick_mode

        pool = _pool(tier, used)
        for _ in range(30):
            ans = rnd.choice(pool)
            seed = round(rnd.random(), 4)
            mode = pick_mode(ans["cca2"], tier, seed)
            if mode:
                break
        real = rnd.randrange(2)
        return {
            "type": qtype, "tier": tier, "ids": [ans["cca2"]], "answer_code": ans["cca2"],
            "prompt": tr["q_real"].format(name(ans)), "voice_q": tr["q_real"].format(name(ans)),
            "voice_a": tr["a_plain"].format(tr["opt_ab"][real]),
            "visual": {"kind": "duel", "code": ans["cca2"], "mode": mode, "seed": seed, "real": real},
            "options": list(tr["opt_ab"]), "answer": real, "note": "",
        }

    if qtype == "capital":
        pool = [c for c in _pool(tier, used) if c["capital"]]
        ans = rnd.choice(pool)
        wrong = [c for c in _distractors(ans, 6, tier, rnd) if c["capital"] and c["capital"] != ans["capital"]][:3]
        opts, idx = _mc(ans["capital"], [c["capital"] for c in wrong], rnd)
        return {
            "type": qtype, "tier": tier, "ids": [ans["cca2"]], "answer_code": ans["cca2"],
            "prompt": tr["q_capital"].format(name(ans)),
            "voice_q": tr["q_capital_voice"].format(name(ans)),
            "voice_a": tr["a_plain"].format(ans["capital"]),
            "visual": {"kind": "flag_label", "code": ans["cca2"], "label": name(ans)},
            "options": opts, "answer": idx, "note": "",
        }

    if qtype == "flag_capital":  # 18/12 (« How Smart Are You? ») : le drapeau seul, sans le nom, il faut la capitale
        pool = [c for c in _pool(tier, used) if c["capital"] and not _giveaway(c)]
        ans = rnd.choice(pool)
        wrong = [c for c in _distractors(ans, 6, tier, rnd) if c["capital"] and c["capital"] != ans["capital"]][:3]
        opts, idx = _mc(ans["capital"], [c["capital"] for c in wrong], rnd)
        return {
            "type": qtype, "tier": tier, "ids": [ans["cca2"]], "answer_code": ans["cca2"],
            "prompt": tr["q_flag_capital"], "voice_q": tr["q_flag_capital"],
            "voice_a": tr["a_plain"].format(ans["capital"]),
            "visual": {"kind": "flag", "code": ans["cca2"]},
            "options": opts, "answer": idx, "note": "",
        }

    if qtype == "capital_flag":  # la capitale, puis 4 drapeaux qui se ressemblent, sans les noms
        pool = [c for c in _pool(tier, used) if c["capital"] and not _giveaway(c)]
        ans = rnd.choice(pool)
        wrong = _distractors(ans, 3, tier, rnd, by="flag")
        group = wrong + [ans]
        rnd.shuffle(group)
        return {
            "type": qtype, "tier": tier, "ids": [ans["cca2"]], "answer_code": ans["cca2"],
            "prompt": tr["q_capital_flag"].format(ans["capital"]),
            "voice_q": tr["q_capital_flag"].format(ans["capital"]),
            "voice_a": tr["a_country"].format(name(ans)),
            "visual": {"kind": "grid", "codes": [c["cca2"] for c in group], "hide": True},
            "options": [name(c) for c in group], "answer": group.index(ans), "note": "",
        }

    if qtype in ("missing_letters", "first_two_letters", "no_vowels"):
        pool = [c for c in _pool(tier, used) if 4 <= len(name(c).replace(" ", "")) <= 14]
        if qtype == "first_two_letters":  # 01/01 : seulement les pays dont 3 autres commencent par les 2 mêmes lettres
            n2 = [name(c).upper()[:2] for c in countries()]
            pool = [c for c in pool if n2.count(name(c).upper()[:2]) >= 4] or pool
        ans = rnd.choice(pool)
        nm = name(ans).upper()
        letters = [i for i, ch in enumerate(nm) if ch.isalpha()]
        if qtype == "first_two_letters":
            shown = set(letters[:2])
        elif qtype == "no_vowels":  # 15/12 : « Guess the Country Without Vowels » (1,4-1,7 M vues en 2026)
            shown = {i for i in letters if nm[i] not in "AEIOU"}
        else:  # on cache 30 % (facile) -> 60 % (impossible) des lettres, jamais la 1re
            hide_frac = {"easy": 0.3, "medium": 0.4, "hard": 0.5, "impossible": 0.6}[tier]
            k = max(1, round(len(letters) * hide_frac))
            hidden = set(rnd.sample(letters[1:], min(k, len(letters) - 1)))
            shown = set(letters) - hidden
        puzzle = " ".join(ch if (i in shown or not ch.isalpha()) else "_" for i, ch in enumerate(nm)).replace("   ", "  ")
        same_len = [c for c in countries() if c["cca2"] != ans["cca2"] and abs(len(name(c)) - len(nm)) <= 2
                    and (qtype != "first_two_letters" or name(c).upper()[:1] == nm[:1])]
        if qtype == "first_two_letters":  # mêmes 2 premières lettres si possible : la longueur et le continent départagent
            same2 = [c for c in countries() if c["cca2"] != ans["cca2"] and name(c).upper()[:2] == nm[:2]]
            if len(same2) < 3:
                same_len = same2 + [c for c in same_len if c not in same2]
            else:  # les plus proches en longueur, sinon le nombre de tirets donne la réponse
                rnd.shuffle(same2)
                same_len = sorted(same2, key=lambda c: abs(len(name(c)) - len(nm)))
        wrong = (same_len[:3] if qtype == "first_two_letters" and len(same_len) >= 3 else
                 rnd.sample(same_len, 3) if len(same_len) >= 3 else _distractors(ans, 3, tier, rnd))
        opts, idx = _mc(name(ans), [name(c) for c in wrong], rnd)
        key = {"missing_letters": "q_missing", "first_two_letters": "q_first2", "no_vowels": "q_novowels"}[qtype]
        return {
            "type": qtype, "tier": tier, "ids": [ans["cca2"]], "answer_code": ans["cca2"],
            "prompt": tr[key], "voice_q": tr[key], "voice_a": tr["a_country"].format(name(ans)),
            "visual": {"kind": "word", "text": puzzle, "full": " ".join(nm), "code": ans["cca2"],
                       "hint": tr["region_" + ans["region"]] if qtype == "first_two_letters" else "",
                       "open": qtype == "no_vowels"},
            "options": opts, "answer": idx, "note": "",
        }

    if qtype in ("higher_lower", "bigger_country"):
        metric = "area_km2" if qtype == "bigger_country" else rnd.choice(["population", "area_km2"])
        pool = _pool(tier, used)
        for _ in range(200):
            a, b = rnd.sample(pool, 2)
            va, vb = a[metric], b[metric]
            if min(va, vb) <= 0:
                continue
            ratio = max(va, vb) / min(va, vb)
            lo, hi = {"easy": (3, 1e9), "medium": (1.6, 6), "hard": (1.15, 2.2), "impossible": (1.0, 1.3)}[tier]
            if lo <= ratio <= hi:
                break
        idx = 0 if a[metric] > b[metric] else 1
        unit = " km²" if metric == "area_km2" else ""
        q = tr["q_more_people"] if metric == "population" else tr["q_bigger"]
        win = a if idx == 0 else b
        return {
            "type": qtype, "tier": tier, "ids": sorted([a["cca2"], b["cca2"]]), "answer_code": win["cca2"],
            "prompt": q, "voice_q": q, "voice_a": tr["a_plain"].format(name(win)),
            "visual": {"kind": "pair", "codes": [a["cca2"], b["cca2"]],
                       "values": [_fmt_num(a[metric]) + unit, _fmt_num(b[metric]) + unit]},
            "options": [name(a), name(b)], "answer": idx,
            "note": tr["src_pop"] if metric == "population" else tr["src_area"],
        }

    if qtype == "odd_one_out":
        regions = ["Europe", "Africa", "Asia", "Americas", "Oceania"]
        for _ in range(100):
            reg = rnd.choice(regions)
            pool = _pool(tier if tier != "impossible" else "hard", used)
            inside = [c for c in pool if c["region"] == reg]
            outside = [c for c in pool if c["region"] != reg]
            if len(inside) >= 3 and outside:
                break
        three = rnd.sample(inside, 3)
        odd = rnd.choice(outside)
        group = three + [odd]
        rnd.shuffle(group)
        idx = group.index(odd)
        return {
            "type": qtype, "tier": tier, "ids": sorted(c["cca2"] for c in group), "answer_code": odd["cca2"],
            "prompt": tr["q_odd"].format(tr["region_" + reg]),
            "voice_q": tr["q_odd"].format(tr["region_" + reg]),
            "voice_a": tr["a_odd"].format(name(odd), tr["region_" + odd["region"]]),
            "visual": {"kind": "grid", "codes": [c["cca2"] for c in group]},
            "options": [name(c) for c in group], "answer": idx, "note": "",
        }

    raise ValueError(qtype)


def quiz_hash(questions: list[dict]) -> str:
    key = "|".join(f"{q['type']}:{','.join(q['ids'])}" for q in questions)
    return hashlib.sha1(key.encode()).hexdigest()[:16]


def hard_tier_plan(n: int) -> list[str]:
    """Vidéos longues (« pas trop facile ») : 1 facile pour démarrer, puis surtout difficile, 2 impossibles à la fin."""
    if n <= 4:
        return ["medium", "hard", "hard", "impossible"][-n:]
    k_imp, rest = 2, n - 3
    k_med = max(1, round(rest * 0.4))
    return ["easy"] + ["medium"] * k_med + ["hard"] * (rest - k_med) + ["impossible"] * k_imp


def build_quiz(qtype: str, n_questions: int, lang: str, seed: int, mixed: bool = False,
               tier: str | list[str] | None = None, exclude: set[str] | None = None,
               avoid_recent: bool = True) -> dict:
    """Construit un quiz unique. `mixed` = types variés dans la même vidéo.

    avoid_recent=False : ne pas écarter les réponses des derniers Shorts (longue « 100 drapeaux », qui a besoin
    de tout le vivier de pays faciles).
    """
    rnd = random.Random(seed)
    seen_hashes = {v.get("quiz_hash") for v in ledger.videos()}
    for attempt in range(20):
        used = (set(_recent_answers(qtype)) if avoid_recent else set()) | set(exclude or ())
        questions = []
        plan = tier if isinstance(tier, list) else ([tier] * n_questions if tier else tier_plan(n_questions))
        for tr in plan:
            t = rnd.choice(QUIZ_TYPES) if mixed else qtype
            q = make_question(t, tr, rnd, used, lang)
            used.update(q["ids"])
            questions.append(q)
        h = quiz_hash(questions)
        if h not in seen_hashes:
            return {"type": "mixed" if mixed else qtype, "lang": lang, "seed": seed,
                    "questions": questions, "hash": h}
        rnd = random.Random(seed + attempt + 1)
    raise RuntimeError("Impossible de générer un quiz inédit")
