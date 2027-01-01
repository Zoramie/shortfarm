"""Début des longues à photos : la 2e question est la plus courte (01/01, demande Nils)."""
import pytest

from shortfarm import longform
from shortfarm.render import timeline

CFG = {"render": {"sec_per_question": 8.0, "reveal_seconds": 6.0, "end_seconds": 4.0}}


@pytest.mark.parametrize("theme", ["cars50", "tools32", "olditems40", "cars24-set1"])
def test_second_question_is_short(theme):
    th = longform.THEMES[theme]
    qs = [{"type": "photo"} for _ in range(th["per_round"])]
    longform.apply_opening(qs, th["opening"])
    segs, _ = timeline({"questions": qs}, CFG, [(0, 0)] * len(qs))
    lens = [s.q_len for s in segs[:-1]]
    assert lens[1] == min(lens) <= 5.5
    assert segs[2].start <= 19.0  # la 3e question commence moins de 19 s après le début du quiz
    assert lens[-1] == 8.0  # puis le rythme normal revient
    assert all(0 < q["solo_sec"] < q["sec"] for q in qs if "solo_sec" in q)
