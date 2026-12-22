"""22/12 : la récompense des Shorts suit « ont continué de regarder », et les titres éprouvés passent en premier."""
import random
from unittest import mock

from shortfarm import longform, strategy


def _score(views: dict, stayed: dict) -> dict:
    vids = [{"youtube_id": k, "quiz_type": "capital", "published_at": "2026-12-01T00:00:00+00:00"} for k in views]
    stats = {k: {"views": str(v)} for k, v in views.items()}
    with mock.patch.object(strategy.ledger, "videos", return_value=vids), \
            mock.patch.object(strategy.ledger, "latest_stats", return_value=stats), \
            mock.patch.object(strategy.hookab, "studio", return_value=stayed):
        return {r["youtube_id"]: r["_reward"] for r in strategy.scored_videos(24)}


def test_stay_rate_beats_view_noise():
    r = _score({"a": 1150, "b": 880, "c": 1000}, {"a": 47.0, "b": 58.0, "c": 51.0})
    assert r["b"] > r["c"] > r["a"]


def test_dead_short_is_punished_and_missing_stay_is_neutral():
    r = _score({"dead": 4, "ok": 1000, "nostay": 1000}, {"ok": 51.0})
    assert r["dead"] < r["nostay"] == r["ok"]


def test_proven_title_first():
    th = longform.THEMES["logos100"]
    used = [{"quiz_type": "long", "youtube_id": "x", "title": th["titles"][0].format(n=100, s="3")}]
    for seed in range(5):
        with mock.patch.object(longform.ledger, "videos", return_value=[]):
            assert longform.pick_title(th, random.Random(seed), n=100, s="3") == th["titles"][0]
        with mock.patch.object(longform.ledger, "videos", return_value=used):
            assert longform.pick_title(th, random.Random(seed), n=100, s="3") == th["titles"][1]
