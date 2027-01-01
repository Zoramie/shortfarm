"""Quiz voitures en deux temps (01/01, plan qualité validé par Nils) : photo seule, puis 4 réponses.

Format relevé chez deux chaînes qui percent (85 abonnés -> 103 000 vues en 9 jours) : 20 voitures, chacune d'abord
seule et entière à l'écran (trouvée sans aide = 3 points), puis avec 4 réponses de la même époque, année comprise
(1 point). Voitures et fausses réponses sont choisies à la main : on doit hésiter.

Une série = data/car_rounds/<série>.json, photos prises dans assets/photosets/. Par voiture : photo, answer, wrong (3),
hide = zones [x, y, l, h] en fractions de la photo où le nom se lit (floutées jusqu'à la réponse), open = montrée à
l'ouverture, thumb = les 4 marques de la miniature, thumb_box = haut et bas de la voiture sur la photo, zoom = [x, y, largeur] :
on part d'un détail et on recule jusqu'à la voiture entière (une par niveau, pour casser la répétition). Une série ne sert qu'une fois : « cars24 » prend dans la rotation
la prochaine série jamais publiée, et sort tout seul de la rotation quand il n'y en a plus (comme riddles.py).
"""
from __future__ import annotations

import json
import random
from functools import lru_cache

from . import ledger
from .config import DATA

SETS = DATA / "car_rounds"
PREFIX = "cars2:"
POINTS = 3  # trouvée sur la photo seule ; 1 point avec les réponses


@lru_cache(maxsize=None)
def load(name: str) -> dict:
    return json.loads((SETS / f"{name}.json").read_text(encoding="utf-8"))


def cars(name: str) -> list[dict]:
    return load(name)["cars"]


def set_names() -> list[str]:
    return sorted(p.stem for p in SETS.glob("*.json"))


def theme_of(name: str) -> str:
    return f"cars24-{name}"


def next_theme() -> str | None:
    """Thème de la première série jamais publiée, None quand il n'en reste plus."""
    done = {v.get("hook_style", "").removeprefix("theme:") for v in ledger.videos() if v.get("published_at")}
    return next((theme_of(n) for n in set_names() if theme_of(n) not in done), None)


def make_car(name: str, tier: str, rnd: random.Random, used: set[str]) -> dict:
    """Voiture suivante de la série dans ce niveau (ordre du fichier : la plus belle ouvre la vidéo)."""
    from .animals import credit_line
    from .photosets import items

    c = next(c for c in cars(name) if c["tier"] == tier and c["photo"] not in used)
    col, slug = c["photo"].split("/")
    src = next(a for a in items(col) if a["slug"] == slug)
    opts = [*c["wrong"], c["answer"]]
    rnd.shuffle(opts)
    return {
        "type": "photoset", "tier": tier, "ids": [c["photo"]], "answer_code": c["photo"], "prompt": "Name this car!",
        "voice_q": "Name this car!", "voice_a": c["answer"], "two_step": True,
        "visual": {"kind": "photo", "file": c["photo"], "credit": credit_line(src["credit"]), "hide": c.get("hide", [])},
        "options": opts, "answer": opts.index(c["answer"]), "note": "", "fact": src["fact"],
        "open": c.get("open", False), "thumb": c.get("thumb"), "thumb_box": c.get("thumb_box"), "zoom": c.get("zoom"),
    }
