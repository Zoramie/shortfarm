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


# nom : (métriques, dimension, filtre en plus, tri, nb max de lignes)
REACH = {
    "suggested_by": ("views,averageViewDuration", "insightTrafficSourceDetail",
                     ";insightTrafficSourceType==RELATED_VIDEO", "-views", 25),
    "device": ("views,averageViewDuration", "deviceType", "", "-views", 10),
    "country": ("views,averageViewDuration", "country", "", "-views", 10),
    "day": ("views,averageViewDuration", "day", "", "day", 60),
    "impressions_day": ("videoThumbnailImpressions,videoThumbnailImpressionsClickRate", "day", "", "day", 60),
}


def main() -> None:
    from googleapiclient.discovery import build

    yta = build("youtubeAnalytics", "v2", credentials=credentials(), cache_discovery=False)
    longs = [v for v in ledger.videos() if v.get("quiz_type") == "long" and v.get("youtube_id")]
    today = date.today().isoformat()
    curve, src, reach = [], [], []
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
            base = {"youtube_id": vid, "theme": v.get("hook_style", ""), "published_at": v.get("published_at", "")[:16]}
            for kind, q in REACH.items():  # 23/12 : d'où viennent (ou pas) les vues, vidéo par vidéo
                try:
                    r2 = yta.reports().query(ids="channel==MINE", startDate="2026-12-01", endDate=today,
                                             metrics=q[0], dimensions=q[1], sort=q[3] or None,
                                             filters=f"video=={vid}{q[2]}", maxResults=q[4]).execute()
                    reach += [{**base, "kind": kind, "key": row[0], "a": row[1],
                               "b": row[2] if len(row) > 2 else ""} for row in r2.get("rows", [])]
                except Exception as e:
                    print(f"[retention] {vid} {kind}: {str(e)[:160]}")
            print(f"[retention] {vid} {v.get('hook_style')}: {len(r.get('rows', []))} sources")
        except Exception as e:
            print(f"[retention] {vid}: {e}")
    for name, rows in (("retention_long.csv", curve), ("retention_sources.csv", src), ("reach_long.csv", reach)):
        if rows:
            with open(DATA / name, "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=list(rows[0]))
                w.writeheader()
                w.writerows(rows)
    print(f"[retention] {len(curve)} points de courbe, {len(src)} lignes de sources")


if __name__ == "__main__":
    main()
