"""Énigmes visuelles « Who is the thief? » pour les longues (26/12).

Étude du 26/12 (743 chaînes de quiz) : c'est le format qui perce le plus souvent chez les petites chaînes (11 sur 13
ont une longue à 50 k vues ou plus). Une scène dessinée plein écran, trois suspects A / B / C, un indice caché, un
coup de pouce à mi-temps, puis la loupe sur l'indice.

Une série = data/riddles/<série>.json + assets/riddles/<série>/<slug>.jpg (1920x1080). Les étiquettes et les repères
sont en fractions de l'image : labels = centre des pastilles A, B, C ; marks = ellipses (x, y, rx, ry) sur l'indice.
Une série ne sert qu'une fois : quand toutes sont publiées, le thème sort tout seul de la rotation.
"""
from __future__ import annotations

import json
from functools import lru_cache

from . import ledger
from .config import DATA, ROOT

SETS = DATA / "riddles"
IMAGES = ROOT / "assets" / "riddles"
PREFIX = "riddle:"


@lru_cache(maxsize=None)
def scenes(name: str) -> list[dict]:
    return json.loads((SETS / f"{name}.json").read_text(encoding="utf-8"))["scenes"]


def set_names() -> list[str]:
    return sorted(p.stem for p in SETS.glob("*.json"))


def theme_of(name: str) -> str:
    return f"riddles-{name}"


def next_theme() -> str | None:
    """Thème de la première série jamais publiée, None quand il n'en reste plus."""
    done = {v.get("hook_style", "").removeprefix("theme:") for v in ledger.videos() if v.get("published_at")}
    return next((theme_of(n) for n in set_names() if theme_of(n) not in done), None)


def make_riddle(name: str, tier: str, used: set[str]) -> dict:
    """Scène suivante de la série dans ce niveau (ordre du fichier : les réponses A / B / C y sont réparties)."""
    s = next(s for s in scenes(name) if s["tier"] == tier and f"{name}/{s['slug']}" not in used)
    key = f"{name}/{s['slug']}"
    letters = "ABC"[:len(s["labels"])]
    return {
        "type": "riddle", "tier": tier, "ids": [key], "answer_code": key, "prompt": s["question"],
        "voice_q": s["question"], "voice_a": s["answer"],
        "visual": {"kind": "scene", "file": key, "labels": s["labels"], "marks": s["marks"], "hint": s["hint"],
                   "lens": s.get("lens", True)},
        "options": list(letters), "answer": letters.index(s["answer"]), "note": "", "fact": s["clue"],
    }
