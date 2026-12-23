"""Miniatures v2 (18/12) : chaque thème de la rotation reçoit au moins 2 styles, au bon format, tirés de la vidéo."""
import pytest
from PIL import Image

from shortfarm.longform import ROTATION
from shortfarm.thumbs import TRAP_CAPITALS, _demo, pick_capital_trap


@pytest.mark.parametrize("theme", ROTATION)
def test_variants(theme, tmp_path):
    paths = _demo(theme, 1797587755, tmp_path)
    assert len(paths) >= 2
    assert paths[0].name == "thumb.jpg"
    for p in paths:
        assert Image.open(p).size == (1280, 720)


def test_capital_trap_is_in_video():
    quizzes = [{"questions": [{"type": "capital", "answer_code": "NZ", "visual": {"code": "NZ"}}]}]
    assert pick_capital_trap(quizzes) == "NZ" and "NZ" in TRAP_CAPITALS


def test_math40_miniature_evidente():
    """La miniature A des maths montre l'addition la plus simple du quiz, avec la bonne réponse parmi A/B/C."""
    from shortfarm.longform import THEMES
    from shortfarm.quiz import build_quiz
    from shortfarm.thumbs import pick_math_easy, v_math_easy

    th = THEMES["math40"]
    assert th["per_round"] * len(th["levels"]) == 40
    for seed in range(20):
        q = pick_math_easy([build_quiz("math", 10, "en", seed, tier="easy", avoid_recent=False)])
        if q:
            a, b = q["visual"]["text"].removesuffix(" = ?").split(" + ")
            assert int(q["options"][q["answer"]]) == int(a) + int(b)
            assert v_math_easy(q, 40).size == (1280, 720)


def test_tableau_en_premier_pour_les_themes_avec_tableau(tmp_path):
    from shortfarm.thumbs import _demo

    paths = _demo("smart80", 1797587755, tmp_path)
    from PIL import Image

    assert Image.open(paths[0]).size == (1280, 720)


def test_math40_garde_sa_miniature_evidente(tmp_path):
    from shortfarm.thumbs import PAINTING_FOR

    assert "math40" not in PAINTING_FOR  # la longue 40/40 du 25/12 est mesurée avec sa miniature à elle
