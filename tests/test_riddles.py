"""Énigmes illustrées : chaque série est complète, réponses réparties, une série ne sort qu'une fois."""
from collections import Counter

from PIL import Image

from shortfarm import ledger, longform, riddles
from shortfarm.quiz import build_quiz


def test_series_completes():
    for name in riddles.set_names():
        sc = riddles.scenes(name)
        assert Counter(s["tier"] for s in sc) == {"easy": 4, "medium": 4, "hard": 4, "impossible": 4}
        assert max(Counter(s["answer"] for s in sc).values()) <= len(sc) // 2  # pas toujours la même lettre
        assert len({s["slug"] for s in sc}) == len(sc)
        for s in sc:
            assert Image.open(riddles.IMAGES / name / f"{s['slug']}.jpg").size == (1920, 1080)
            assert s["answer"] in "ABC"[:len(s["labels"])]
            assert s["hint"] and s["clue"] and s["question"].endswith("?")
            assert all(0 < v < 1 for m in s["marks"] + s["labels"] for v in m)


def test_quiz_dans_l_ordre():
    q = build_quiz("riddle:set1", 4, "en", 3, tier="hard", avoid_recent=False)["questions"]
    want = [s for s in riddles.scenes("set1") if s["tier"] == "hard"]
    assert [x["prompt"] for x in q] == [s["question"] for s in want]
    assert [x["options"][x["answer"]] for x in q] == [s["answer"] for s in want]


def test_une_serie_ne_sort_qu_une_fois(monkeypatch):
    def rows(*themes):
        return [{"quiz_type": "long", "published_at": "x", "youtube_id": str(i), "hook_style": f"theme:{t}"}
                for i, t in enumerate(themes)]

    monkeypatch.setattr(ledger, "deleted_ids", lambda: set())
    monkeypatch.setattr(riddles, "set_names", lambda: ["set1"])
    rot = ["iq24", "riddles", "logos100"]
    monkeypatch.setattr(ledger, "videos", lambda: rows("iq24"))
    assert longform.next_rotation_theme(rot) == "riddles-set1"
    monkeypatch.setattr(ledger, "videos", lambda: rows("iq24", "riddles-set1"))
    assert longform.next_rotation_theme(rot) == "logos100"
    monkeypatch.setattr(ledger, "videos", lambda: rows("riddles-set1", "iq24"))
    assert longform.next_rotation_theme(rot) == "logos100"
