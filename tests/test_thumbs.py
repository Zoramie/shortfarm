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
