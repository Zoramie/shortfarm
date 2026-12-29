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


def test_longues_quatre_jours_par_semaine(monkeypatch):
    """23/12 (choix Nils) : longue le lundi, mercredi, vendredi et dimanche, à partir de midi à Paris."""
    from datetime import datetime, timezone

    from shortfarm import cadence

    cfg = {"longform": {"enabled": True, "every_days": 1, "weekdays": [1, 3, 5, 7], "from_hour_utc": 11}}
    pub = [{"quiz_type": "long", "published_at": "2026-12-23T11:15:00+00:00"}]
    monkeypatch.setattr(cadence.ledger, "videos", lambda: pub)

    def due(day, hour):
        return cadence.long_due(cfg, datetime(2026, 12, day, hour, 30, tzinfo=timezone.utc))

    assert not due(23, 20)  # mercredi, déjà publiée
    assert not due(24, 12)  # jeudi
    assert not due(25, 0) and due(25, 11)  # vendredi : pas à minuit, mais à midi
    assert not due(26, 12) and due(27, 11)


def test_longue_quotidienne_ne_glisse_pas(monkeypatch):
    """26/12 : une longue sortie tard la veille (16 h UTC) ne repousse plus celle du jour après midi à Paris."""
    from datetime import datetime, timezone

    from shortfarm import cadence

    cfg = {"longform": {"enabled": True, "every_days": 1, "weekdays": [1, 2, 3, 4, 5, 6, 7], "from_hour_utc": 11}}
    pub = [{"quiz_type": "long", "published_at": "2026-12-25T16:07:00+00:00"}]
    monkeypatch.setattr(cadence.ledger, "videos", lambda: pub)

    def due(day, hour):
        return cadence.long_due(cfg, datetime(2026, 12, day, hour, 5, tzinfo=timezone.utc))

    assert not due(25, 20)  # déjà publiée ce jour-là
    assert not due(26, 10)  # pas avant 11 h UTC
    assert due(26, 11)  # avant le correctif : due seulement à 15 h UTC
    pub.append({"quiz_type": "long", "published_at": "2026-12-26T11:20:00+00:00"})
    assert not due(26, 23) and due(27, 11)
