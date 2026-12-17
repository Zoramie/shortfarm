"""Table de performance propre : une ligne par Short publié (variables + métriques).

Sert aux fils d'analyse et à la feuille Google Sheets. Lecture seule des CSV du dépôt.
"""
from __future__ import annotations

import csv
import io
from datetime import datetime, timezone

from . import ledger

FIELDS = [
    "youtube_id", "url", "published_at", "publish_hour_utc", "age_h", "quiz_type", "n_questions",
    "sec_per_question", "hook_style", "hook_design", "duration_s", "title", "views", "views_24h", "views_48h",
    "likes", "comments", "like_rate_pct", "avg_view_pct", "avg_view_duration_s", "subs_gained",
    "shares", "n_snapshots", "last_fetch",
]


def _t(s: str) -> datetime:
    return datetime.fromisoformat(s)


def _views_at(snaps: list[dict], pub: datetime, hours: float) -> str:
    """Vues à `hours` h après publication (interpolation linéaire entre deux relevés)."""
    pts = sorted(((_t(s["fetched_at"]) - pub).total_seconds() / 3600, int(s["views"] or 0)) for s in snaps)
    if not pts or pts[-1][0] < hours:
        return ""
    prev = (0.0, 0)
    for h, v in pts:
        if h >= hours:
            if h == prev[0]:
                return str(v)
            return str(round(prev[1] + (v - prev[1]) * (hours - prev[0]) / (h - prev[0])))
        prev = (h, v)
    return ""


def rows() -> list[dict]:
    now = datetime.now(timezone.utc)
    by_vid: dict[str, list[dict]] = {}
    for s in ledger.stats():
        by_vid.setdefault(s["youtube_id"], []).append(s)
    out = []
    for v in ledger.videos():
        vid, pa = v.get("youtube_id"), v.get("published_at")
        if not vid or not pa:
            continue
        pub = _t(pa)
        snaps = by_vid.get(vid, [])
        last = snaps[-1] if snaps else {}
        ret = next((s for s in reversed(snaps) if s.get("avg_view_pct")), {})
        views = int(last.get("views") or 0)
        likes = int(last.get("likes") or 0)
        out.append({
            "youtube_id": vid, "url": f"https://youtube.com/shorts/{vid}", "published_at": pa,
            "publish_hour_utc": pub.hour, "age_h": round((now - pub).total_seconds() / 3600, 1),
            "quiz_type": v.get("quiz_type"), "n_questions": v.get("n_questions"),
            "sec_per_question": v.get("sec_per_question"), "hook_style": v.get("hook_style"), "hook_design": v.get("hook_design") or "classic",
            "duration_s": v.get("duration_s"), "title": v.get("title"), "views": views,
            "views_24h": _views_at(snaps, pub, 24), "views_48h": _views_at(snaps, pub, 48),
            "likes": likes, "comments": last.get("comments", ""),
            "like_rate_pct": round(100 * likes / views, 2) if views else "",
            "avg_view_pct": ret.get("avg_view_pct", ""), "avg_view_duration_s": ret.get("avg_view_duration_s", ""),
            "subs_gained": ret.get("subs_gained", ""), "shares": ret.get("shares", ""),
            "n_snapshots": len(snaps), "last_fetch": last.get("fetched_at", ""),
        })
    return out


def to_csv() -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=FIELDS)
    w.writeheader()
    w.writerows(rows())
    return buf.getvalue()
