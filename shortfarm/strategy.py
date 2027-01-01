"""Boucle d'auto-amélioration : choisit les paramètres du prochain Short d'après les performances passées.

Bandit epsilon-greedy factorisé : chaque variable (type de quiz, nb de questions, durée par question,
style d'accroche) est choisie indépendamment, en exploitant la meilleure valeur observée la plupart du
temps et en explorant le reste du temps. Récompense : voir scored_videos (taux « ont continué de
regarder » relevé dans Studio, vues relatives, et un peu de commentaires et d'abonnés).
"""
from __future__ import annotations

import math
import random
import statistics
from datetime import datetime, timezone

from . import hookab, ledger

DIMENSIONS = {
    "quiz_type": "quiz_types",
    "n_questions": "n_questions",
    "sec_per_question": "sec_per_question",
    "hook_style": "hook_styles",
    "title_style": "title_styles",
    "music": "music_modes",
    "hook_design": "hook_designs",
}


def _age_hours(iso: str) -> float:
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return 0
    return (datetime.now(timezone.utc) - dt).total_seconds() / 3600


def _f(x) -> float | None:
    try:
        return float(x) if x not in (None, "") else None
    except ValueError:
        return None


def scored_videos(min_age_hours: float) -> list[dict]:
    """Note chaque vidéo assez ancienne, flops compris (un Short à 4 vues doit être puni).

    22/12 (analyse de 57 Shorts) : depuis le 15/12 tous les Shorts plafonnent vers 1 000 vues, quel que soit
    le format, donc les vues ne servent plus qu'à punir les Shorts morts. Le signal qui distingue les formats
    est « Ont continué de regarder » (data/hook_studio.csv, relevé dans Studio). Un Short sans relevé est neutre
    sur ce critère. Le % moyen regardé n'est plus utilisé : il suit surtout la durée du Short (rho -0,84).
    Commentaires et abonnés (0 à 3 par Short) ne pèsent presque rien, sinon leur bruit domine.
    """
    st = ledger.latest_stats()
    stayed = hookab.studio()
    rows = []
    for v in ledger.videos():
        if v.get("quiz_type") in ("long", "tiktok_long"):  # vidéos longues n'entre pas dans le bandit des Shorts
            continue
        s = st.get(v.get("youtube_id") or "")
        if not s or _age_hours(v.get("published_at") or "") < min_age_hours:
            continue
        views = _f(s.get("views")) or 0.0
        rows.append({**v, "_views": views, "_stay": stayed.get(v["youtube_id"]),
                     "_cpv": (_f(s.get("comments")) or 0) / max(views, 1),
                     "_spv": (_f(s.get("subs_gained")) or 0) / max(views, 1)})
    if not rows:
        return []
    med_lv = statistics.median(math.log1p(r["_views"]) for r in rows) or 1
    stays = [r["_stay"] for r in rows if r["_stay"]]
    med_stay = statistics.median(stays) if stays else None
    med_cpv = statistics.median(r["_cpv"] for r in rows) or 1e-3
    med_spv = statistics.median(r["_spv"] for r in rows) or 5e-4
    for r in rows:
        v_term = math.log1p(r["_views"]) / med_lv
        c_term = min(r["_cpv"] / med_cpv, 3)
        s_term = min(r["_spv"] / med_spv, 3)
        stay_term = r["_stay"] / med_stay if med_stay and r["_stay"] else 1.0
        r["_reward"] = 0.6 * stay_term + 0.36 * v_term + 0.02 * c_term + 0.02 * s_term
    return rows


def choose(cfg: dict, seed: int | None = None) -> dict:
    s = cfg["strategy"]
    rnd = random.Random(seed)
    rows = scored_videos(s.get("min_age_hours", 48))
    types = [v.get("quiz_type") for v in ledger.videos() if v.get("quiz_type") not in ("long", "tiktok_long")]
    every_other = s.get("every_other")  # 01/01 : un Short sur deux dans ce format (test « voiture »)
    last10 = [t for t in types if t != every_other][-10:]
    recent_types = last10[-2:]
    max_share = s.get("max_type_share", 0.4)
    pick: dict = {"explored": []}

    shorts = [v for v in ledger.videos() if v.get("quiz_type") not in ("long", "tiktok_long")]
    for dim, key in DIMENSIONS.items():
        if key not in s:
            continue
        options = list(s[key])
        if dim in s.get("alternate", []):  # test A/B : alternance stricte, à partir de la 1re vidéo qui porte la variable
            done = [v for v in shorts if v.get(dim)]
            last = done[-1].get(dim) if done else None
            pick[dim] = options[(options.index(last) + 1) % len(options)] if last in options else options[-1]
            continue
        if dim == "quiz_type":  # jamais 3 fois le même format d'affilée (anti « gabarit »)
            if len(recent_types) == 2 and recent_types[0] == recent_types[1] and len(options) > 1:
                options = [o for o in options if str(o) != recent_types[0]]
            if every_other and (not types or types[-1] != every_other):
                pick[dim] = every_other
                continue
            # aucun format ne dépasse max_type_share des 10 dernières vidéos : rotation garantie
            capped = [o for o in options if last10.count(str(o)) < max_share * 10]
            options = capped or options
        means = {}
        for o in options:
            rs = [r["_reward"] for r in rows if str(r.get(dim)) == str(o)]
            if len(rs) >= s.get("min_samples", 3):
                means[o] = statistics.mean(rs)
        untested = [o for o in options if o not in means]
        if untested and (not means or rnd.random() < 0.6):
            pick[dim] = rnd.choice(untested)
            pick["explored"].append(dim)
        elif means and rnd.random() > s.get("epsilon", 0.25):
            pick[dim] = max(means, key=means.get)
        else:
            pick[dim] = rnd.choice(options)
            pick["explored"].append(dim)
    return pick


def report(cfg: dict) -> str:
    """Résumé lisible des performances par variable (utilisé dans les logs et le rapport hebdo)."""
    rows = scored_videos(cfg["strategy"].get("min_age_hours", 48))
    if not rows:
        return "Pas encore assez de données (il faut des vidéos de plus de 24 h)."
    lines = [f"{len(rows)} vidéos mesurées."]
    for dim in [*DIMENSIONS, "publish_slot"]:
        groups: dict[str, list[float]] = {}
        for r in rows:
            groups.setdefault(str(r.get(dim)), []).append(r["_reward"])
        ranked = sorted(groups.items(), key=lambda kv: -statistics.mean(kv[1]))
        lines.append(f"- {dim} : " + ", ".join(f"{k} ({statistics.mean(v):.2f}, n={len(v)})" for k, v in ranked))
    return "\n".join(lines)
