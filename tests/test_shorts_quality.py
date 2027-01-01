"""Défauts relevés sur les Shorts (plan qualité 01/01) : réponses cohérentes, textes et cadres entiers."""
import random

from shortfarm import ledger, strategy
from shortfarm.config import load_config
from shortfarm.quiz import build_quiz, make_question


def test_two_letters_options_all_match():
    rnd = random.Random(4)
    for tier in ("easy", "medium", "hard", "impossible"):
        for _ in range(40):
            q = make_question("first_two_letters", tier, rnd, set(), "en")
            shown = q["visual"]["full"].replace(" ", "")[:2]
            assert {o.upper()[:2] for o in q["options"]} == {shown}


def test_cars_short():
    q = build_quiz("cars", 5, "en", 7)
    assert len({x["answer_code"] for x in q["questions"]}) == 5
    assert all(len(set(x["options"])) == 4 and x["visual"]["credit"] for x in q["questions"])


def test_one_short_out_of_two_is_cars(monkeypatch):
    cfg, rows = load_config(), []
    monkeypatch.setattr(ledger, "videos", lambda: rows)
    monkeypatch.setattr(strategy, "scored_videos", lambda *_: [])
    for k in range(20):
        rows.append({"quiz_type": strategy.choose(cfg, k)["quiz_type"]})
    got = [r["quiz_type"] for r in rows]
    assert got[::2] == ["cars"] * 10
    assert set(got[1::2]) <= {"first_two_letters", "flag_zoom", "bigger_country", "real_flag"}
