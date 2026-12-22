from datetime import datetime, timezone
from unittest import mock

from shortfarm import cadence

CFG = {"cadence": {"ramp": [[0, 5]], "max_per_day": 5, "slots_utc": [14, 17, 20, 23, 2], "slot_grace_hours": 3}}


def at(h, m=0, d=12):
    return datetime(2026, 12, d, h, m, tzinfo=timezone.utc)


def run(now, published):
    rows = [{"published_at": t.isoformat(), "quiz_type": "flag"} for t in published]
    with mock.patch.object(cadence.ledger, "videos", return_value=rows):
        return cadence.shorts_allowed(CFG, now)[0]


def test_slot_open_and_served():
    assert run(at(14, 10), [at(11)])
    assert not run(at(14, 40), [at(14, 12)])


def test_between_slots_and_missed_slot():
    assert not run(at(13, 30), [at(11)])
    assert not run(at(12), [])  # 12h : aucun créneau dans les 3 h (le 2h est trop vieux)


def test_slot_after_midnight():
    assert run(at(2, 20, d=13), [at(23, 5)])


def test_daily_cap():
    pubs = [at(2, 5), at(14, 5), at(17, 5), at(20, 5), at(23, 30, d=11)]
    assert not run(at(23, 10), pubs)
