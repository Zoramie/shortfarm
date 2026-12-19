from shortfarm import niche


def test_parsers():
    assert niche._age_days("3w ago") == 21
    assert niche._age_days("1 year ago") == 365
    assert niche._num("1.2 thousand views") == 1200
    assert niche._num("1,125,939 views") == 1125939
    assert niche._iso_secs("PT2M5S") == 125
    assert niche._secs("1:02:03") == 3723


def test_formats_and_score():
    assert niche._fmt_family("Guess the Country by Emoji") == "emoji"
    assert niche._fmt_family("Guess 100 Flags in 5 Seconds") == "flags"
    rows = [{"id": str(i), "kind": "short", "title": "Flag quiz", "views": 1000 * (i + 1), "subs": 1000,
             "baseline": 1000, "age_days": 10, "likes": 10, "comments": 1} for i in range(5)]
    niche.score(rows)
    assert rows[-1]["outlier"] == 5.0 and rows[-1]["viral"] > rows[0]["viral"]
    assert "Shorts" in niche.report(rows)


def test_beat_plan():
    from shortfarm import beat

    segs = beat.plan(7)
    total = segs[-1].t0 + segs[-1].dur
    assert 80 < total < 120  # Short long : 1 min 20 - 2 min
    plays = [s for s in segs if s.kind == "play"]
    assert len(plays) == 10 and all(len(s.codes) == 8 for s in plays)
    assert len(set(plays[-1].codes)) == 8  # niveau Impossible : 8 drapeaux différents
