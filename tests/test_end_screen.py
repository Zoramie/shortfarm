"""25/12 : la conclusion des longues laisse la place à l'écran de fin YouTube posé dans Studio."""
import json

from shortfarm import longform
from shortfarm.config import load_config


def _ends(monkeypatch, tmp_path, last_end):
    seen = []

    class Pool:
        def __init__(self, *_):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def map(self, _fn, jobs):
            for j in jobs:
                seen.append(j[2]["render"]["end_seconds"])
                yield tmp_path / "x.mp4", 1.0

    monkeypatch.setattr(longform, "ProcessPoolExecutor", Pool)
    cfg = json.loads(json.dumps(load_config()))
    cfg["render"]["end_seconds"] = 4.0
    longform.render_rounds(["flag", "flag"], [2, 2], cfg, 3, "en", tmp_path, avoid_recent=False, last_end=last_end)
    return seen


def test_only_last_round_gets_long_end(monkeypatch, tmp_path):
    assert _ends(monkeypatch, tmp_path, 8.0) == [4.0, 8.0]


def test_end_unchanged_without_last_end(monkeypatch, tmp_path):
    assert _ends(monkeypatch, tmp_path, None) == [4.0, 4.0]
