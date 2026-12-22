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


def _make_long(rows, cfg_next="atoz-animals", ok=True):
    from pathlib import Path
    from unittest import mock

    from shortfarm import longform
    from shortfarm.config import ROOT, load_config

    cfg = load_config()
    cfg["longform"]["next"] = cfg_next
    logged = []
    res = {"path": ROOT / "out" / "x" / "atoz.mp4", "thumb": Path("t.jpg"), "duration": 562.1,
           "qc": {"ok": ok, "errors": []}, "meta": {"title": atoz.TITLE, "description": "d", "tags": ["a"]}}
    with mock.patch.object(atoz.ledger, "videos", return_value=rows), \
            mock.patch.object(atoz.ledger, "log_video", side_effect=logged.append), \
            mock.patch.object(atoz, "make", return_value=res), \
            mock.patch.object(longform, "next_rotation_theme", side_effect=StopIteration("rotation")):
        try:
            return longform.make_long(cfg), logged
        except StopIteration:
            return "rotation", logged
        except RuntimeError:
            return "refusée", logged


def test_special_long_replaces_rotation_once():
    out, logged = _make_long([])
    assert out["quiz_type"] == "long" and out["meta"]["title"] == atoz.TITLE and not out["synthetic"]
    assert logged[0]["hook_style"] == "theme:atoz-animals"
    assert _make_long(logged)[0] == "rotation"  # jamais publiée deux fois
    assert _make_long([], cfg_next="")[0] == "rotation"


def test_special_long_blocked_by_qc():
    out, logged = _make_long([], ok=False)
    assert out == "refusée" and logged[0]["status"] == "qc_failed"
