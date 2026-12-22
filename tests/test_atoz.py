"""A to Z (22/12) : chaque lettre a un animal en photo, seuls W et X n'ont pas de pays."""
from PIL import Image

from shortfarm import atoz
from shortfarm.animals import available


def test_every_letter_has_answers():
    assert [L for L in atoz.LETTERS if not atoz.answers("country", L)] == ["W", "X"]
    for L in atoz.LETTERS:
        a = atoz.answers("animal", L)
        assert a, L
        assert len({x["text"] for x in a}) == len(a), L


def test_tiles_stay_between_header_and_alphabet():
    for r in (0, 1):
        for L in "ACDFOXZ":
            _, tiles = atoz.reveal_parts(r, L)
            for im, x, y in tiles:  # 72 px de marge d'ombre autour de chaque tuile
                assert y - im.height / 2 + 36 >= 205 and y + im.height / 2 - 36 <= 976


def test_alphabet_animals_stay_out_of_animals100():
    assert not any(a.get("atoz") for a in available())


def test_thumbnails(tmp_path):
    for p in atoz.thumbnails(tmp_path):
        assert Image.open(p).size == (1280, 720)
