"""Journal des vidéos produites/publiées et de leurs stats (CSV versionnés dans le dépôt)."""
from __future__ import annotations

import csv
from pathlib import Path

from .config import DATA

VIDEOS = DATA / "videos.csv"
STATS = DATA / "stats.csv"

VIDEO_FIELDS = [
    "run_id", "created_at", "status", "youtube_id", "lang", "quiz_type", "n_questions",
    "sec_per_question", "hook_style", "hook", "title", "description", "tags", "duration_s",
    "quiz_hash", "answers", "tts_engine", "publish_slot", "published_at", "file", "title_style", "music", "part",
    "hook_design",
]
STAT_FIELDS = [
    "fetched_at", "youtube_id", "views", "likes", "comments", "avg_view_duration_s",
    "avg_view_pct", "subs_gained", "shares",
]


def _read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _append(path: Path, fields: list[str], row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        if new:
            w.writeheader()
        w.writerow(row)


def videos() -> list[dict]:
    return _read(VIDEOS)


def deleted_ids() -> set[str]:
    """Vidéos supprimées de YouTube (data/deleted.txt, un ID par ligne) : hors rotation et hors titres déjà pris."""
    p = VIDEOS.parent / "deleted.txt"
    return {x.split("#")[0].strip() for x in p.read_text(encoding="utf-8").splitlines()} - {""} if p.exists() else set()


def stats() -> list[dict]:
    return _read(STATS)


def log_video(row: dict) -> None:
    rows = videos()
    if rows and list(rows[0].keys()) != VIDEO_FIELDS:  # nouvelles colonnes : on réécrit l'en-tête
        _rewrite(rows + [row])
    else:
        _append(VIDEOS, VIDEO_FIELDS, row)


def _rewrite(rows: list[dict]) -> None:
    with open(VIDEOS, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=VIDEO_FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def update_video(run_id: str, **changes) -> None:
    rows = videos()
    for r in rows:
        if r["run_id"] == run_id:
            r.update({k: str(v) for k, v in changes.items()})
    with open(VIDEOS, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=VIDEO_FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def log_stat(row: dict) -> None:
    _append(STATS, STAT_FIELDS, row)


def latest_stats() -> dict[str, dict]:
    """Dernière mesure par vidéo."""
    out: dict[str, dict] = {}
    for r in stats():
        out[r["youtube_id"]] = r
    return out
