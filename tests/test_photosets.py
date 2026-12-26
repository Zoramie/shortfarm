"""Quiz photo par collection : données propres, questions sans doublon (26/12)."""
import json
import random

import pytest

from shortfarm import photosets
from shortfarm.animals import slug
from shortfarm.config import DATA
from shortfarm.quiz import make_question

SETS = sorted(p.stem for p in (DATA / "photo_sets").glob("*.json"))
TIERS = {"easy", "medium", "hard", "impossible"}


@pytest.mark.parametrize("name", SETS)
def test_data(name):
    data = json.loads((DATA / "photo_sets" / f"{name}.json").read_text(encoding="utf-8"))
    assert len({slug(a["name"]) for a in data}) == len(data)
    for a in data:
        assert a["tier"] in TIERS and a["wiki"] and a["q"]
        assert 10 < len(a["fact"]) <= 80, a["name"]  # tient sous la photo


@pytest.mark.parametrize("name", SETS)
def test_questions(name, monkeypatch):
    data = json.loads((DATA / "photo_sets" / f"{name}.json").read_text(encoding="utf-8"))
    pool = [{**a, "slug": slug(a["name"]), "credit": {"author": "X", "license": "CC0"}} for a in data]
    monkeypatch.setattr(photosets, "items", lambda _: pool)
    rnd, used = random.Random(3), set()
    for tier in ("easy", "medium", "hard", "impossible"):
        for _ in range(8):
            q = make_question(f"set:{name}", tier, rnd, used, "en")
            assert not used & set(q["ids"])
            used |= set(q["ids"])
            assert len(set(q["options"])) == 4
            assert slug(q["options"][q["answer"]]) == q["answer_code"]
