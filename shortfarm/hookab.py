"""Bilan du test A/B de l'accroche (17/12) : classic vs punch.

La métrique d'accroche de YouTube (« Ont continué de regarder » / Stayed to watch) n'existe pas dans l'API :
on la relève dans Studio (page Statistiques de chaque Short) et on l'ajoute à data/hook_studio.csv
(youtube_id, fetched_at, stayed_pct). Le script compare les médianes par bras, avec le % moyen regardé
de l'API (data/stats.csv) en second critère. Ne compter que les Shorts de plus de 48 h.
Relevé groupé (22/12) : Studio > Statistiques > Contenus > « Mode avancé », métrique « Ont continué de regarder »,
50 vidéos d'un coup. Associer par identifiant de vidéo, jamais par nombre de vues. Ce fichier nourrit aussi le
choix des formats (strategy.scored_videos) : le mettre à jour une fois par semaine.

    python -m shortfarm.hookab
"""
from __future__ import annotations

import csv
import statistics

from . import ledger
from .config import DATA

STUDIO = DATA / "hook_studio.csv"


def studio() -> dict[str, float]:
    if not STUDIO.exists():
        return {}
    out = {}
    with open(STUDIO, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            try:
                out[r["youtube_id"]] = float(r["stayed_pct"].replace(",", "."))
            except (KeyError, ValueError):
                pass
    return out


def report() -> str:
    st, sw = ledger.latest_stats(), studio()
    arms: dict[str, dict[str, list[float]]] = {}
    for v in ledger.videos():
        if v.get("quiz_type") in ("long", "tiktok_long") or not v.get("youtube_id"):
            continue
        arm = v.get("hook_design") or "classic (avant test)"
        a = arms.setdefault(arm, {"stayed": [], "pct": [], "views": []})
        yid = v["youtube_id"]
        if yid in sw:
            a["stayed"].append(sw[yid])
        s = st.get(yid, {})
        if s.get("avg_view_pct"):
            a["pct"].append(float(s["avg_view_pct"]))
        if s.get("views"):
            a["views"].append(float(s["views"]))

    def med(x):
        return f"{statistics.median(x):.1f} (n={len(x)})" if x else "—"

    lines = ["bras | ont continué de regarder % | % moyen regardé | vues"]
    for arm, a in sorted(arms.items()):
        lines.append(f"{arm} | {med(a['stayed'])} | {med(a['pct'])} | {med(a['views'])}")
    lines.append("Décision quand chaque bras a >= 10 Shorts mesurés : garder le bras dont la médiane « ont continué »"
                 " est la plus haute si l'écart dépasse 3 points ; sinon garder punch et tester une autre variable.")
    return "\n".join(lines)


if __name__ == "__main__":
    print(report())
