"""Courbes de rétention des longues (YouTube Analytics : audienceWatchRatio par tranche de 1 % de la vidéo).

18/12, Nils : « la plupart des longues ont 40 s de rétention » -> comprendre où et pourquoi les gens partent.
Écrit data/retention_long.csv (une ligne par vidéo et par point de la courbe) et data/retention_sources.csv
(vues et durée moyenne par source de trafic). Lancé sur Actions (.github/workflows/retention.yml, secrets YouTube).
Usage : python -m shortfarm.retention
"""
from __future__ import annotations

import csv
from datetime import date

from . import ledger
from .config import DATA
from .youtube import credentials


def main() -> None:
    from googleapiclient.discovery import build

    yta = build("youtubeAnalytics", "v2", credentials=credentials(), cache_discovery=False)
    longs = [v for v in ledger.videos() if v.get("quiz_type") == "long" and v.get("youtube_id")]
    today = date.today().isoformat()
    curve, src = [], []
    for v in longs:
        vid = v["youtube_id"]
        try:
            r = yta.reports().query(ids="channel==MINE", startDate="2026-12-01", endDate=today,
                                    metrics="audienceWatchRatio,relativeRetentionPerformance",
                                    dimensions="elapsedVideoTimeRatio", filters=f"video=={vid}").execute()
            for row in r.get("rows", []):
                curve.append({"youtube_id": vid, "theme": v.get("hook_style", ""), "duration_s": v.get("duration_s"),
                              "ratio": row[0], "t_s": round(float(row[0]) * float(v.get("duration_s") or 0), 1),
                              "watch_ratio": row[1], "relative_perf": row[2]})
            r = yta.reports().query(ids="channel==MINE", startDate="2026-12-01", endDate=today,
                                    metrics="views,averageViewDuration,averageViewPercentage",
                                    dimensions="insightTrafficSourceType", filters=f"video=={vid}").execute()
            for row in r.get("rows", []):
                src.append({"youtube_id": vid, "theme": v.get("hook_style", ""), "source": row[0], "views": row[1],
                            "avg_view_s": row[2], "avg_view_pct": row[3]})
            print(f"[retention] {vid} {v.get('hook_style')}: {len(r.get('rows', []))} sources")
        except Exception as e:
            print(f"[retention] {vid}: {e}")
    for name, rows in (("retention_long.csv", curve), ("retention_sources.csv", src)):
        if rows:
            with open(DATA / name, "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=list(rows[0]))
                w.writeheader()
                w.writerows(rows)
    print(f"[retention] {len(curve)} points de courbe, {len(src)} lignes de sources")


if __name__ == "__main__":
    main()
