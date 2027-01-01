"""Quiz voitures en deux temps : données complètes, réponses proches, textes qui tiennent (01/01)."""
import random
import re

import pytest

from shortfarm import carquiz, ledger, longform
from shortfarm.photosets import items
from shortfarm.quiz import build_quiz

TIERS = ("easy", "medium", "hard", "impossible")


@pytest.mark.parametrize("name", carquiz.set_names())
def test_set(name):
    cs = carquiz.cars(name)
    assert len({c["photo"] for c in cs}) == len(cs) == 24
    assert all(sum(c["tier"] == t for c in cs) == 6 for t in TIERS)
    assert sum(bool(c.get("open")) for c in cs) == 4 and sum(bool(c.get("thumb")) for c in cs) == 1
    for c in cs:
        col, slug = c["photo"].split("/")
        src = next(a for a in items(col) if a["slug"] == slug)
        opts = [c["answer"], *c["wrong"]]
        assert len(set(opts)) == 4
        years = {re.match(r"(19\d\d) ", o).group(1) for o in opts}
        assert len(years) == 1, c["answer"]  # l'année n'élimine aucune réponse
        assert years.pop() in src["credit"]["file"], c["answer"]  # année de la photo, pas supposée
        assert all(0 <= v <= 1 for b in c.get("hide", []) for v in b)


@pytest.mark.parametrize("name", carquiz.set_names())
def test_quiz(name):
    seen = set()
    for t in TIERS:
        q = build_quiz(f"{carquiz.PREFIX}{name}", 6, "en", 3, tier=t, exclude=seen, avoid_recent=False)["questions"]
        assert all(x["options"][x["answer"]] in {c["answer"] for c in carquiz.cars(name)} for x in q)
        seen |= {x["answer_code"] for x in q}
    assert len(seen) == 24
    assert carquiz.make_car(name, "easy", random.Random(1), set())["open"]  # la 1re question est une des vedettes


def test_rotation(monkeypatch):
    def rows(*themes):
        return [{"quiz_type": "long", "hook_style": f"theme:{t}", "published_at": "x", "youtube_id": t} for t in themes]

    monkeypatch.setattr(ledger, "deleted_ids", lambda: set())
    monkeypatch.setattr(carquiz, "set_names", lambda: ["set1"])
    rot = ["logos100", "cars24", "flags100"]
    monkeypatch.setattr(ledger, "videos", lambda: rows("logos100"))
    assert longform.next_rotation_theme(rot) == "cars24-set1"
    monkeypatch.setattr(ledger, "videos", lambda: rows("logos100", "cars24-set1"))
    assert longform.next_rotation_theme(rot) == "flags100"
    monkeypatch.setattr(ledger, "videos", lambda: rows("cars24-set1", "logos100"))
    assert longform.next_rotation_theme(rot) == "flags100"  # série épuisée : thème sauté
