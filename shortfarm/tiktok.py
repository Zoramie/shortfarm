"""Format long TikTok (vertical, 75-100 s) : « Easy → Impossible » en 4 paliers.

Pourquoi : le programme Creator Rewards ne paie que les vidéos de plus d'1 minute, originales.
Une suite de questions identiques ressemble à du « texte animé en boucle » ; ici chaque palier change
de type de visuel (drapeau, capitale, forme/zoom, vrai-ou-faux…), la difficulté monte, une barre de
progression globale et un point « score ? » à chaque palier rythment la vidéo, et le dernier palier est le boss.
Données marché (fil équipe contenu, 12/12) : les défis à twist et à progression visible battent les quiz numérotés.
"""
from __future__ import annotations

import json
import random
import time
from datetime import datetime, timezone
from pathlib import Path

from . import ledger
from .config import OUT, ROOT
from .longform import ROUND_NAME, concat, render_rounds

TIKTOK_TYPE = "tiktok_long"
# Un type de visuel par palier, tiré au sort parmi ces choix : chaque vidéo a une recette différente.
LADDER = [
    ("easy", ["flag", "capital"]),
    ("medium", ["capital", "missing_letters", "shape", "bigger_country"]),
    ("hard", ["flag_zoom", "shape", "odd_one_out", "missing_letters"]),
    ("impossible", ["real_flag", "flag_zoom", "flag"]),
]
TIER_WORD = {"easy": "Easy", "medium": "Medium", "hard": "Hard", "impossible": "Impossible"}
HOOKS = ["Only 1% reach level 4 😳", "Can you beat all 4 levels?", "Easy → Impossible. How far can you go?",
         "Level 4 is IMPOSSIBLE 🤯", "Most people quit at level 3"]


def make_tiktok_long(cfg: dict, seed: int | None = None, preview: bool = False,
                     per_level: int | None = None) -> dict:
    from .qc import check

    seed = seed if seed is not None else int(time.time())
    rnd = random.Random(seed)
    tk = cfg.get("tiktok_long", {})
    n = int(per_level or tk.get("questions_per_level", 4))
    cfg = json.loads(json.dumps(cfg))
    cfg["render"].update(sec_per_question=float(tk.get("sec_per_question", 3.8)), loop_fade=0.0,
                         end_seconds=float(tk.get("level_end_seconds", 2.6)), hook_seconds=1.6)
    lang = cfg["channel"]["language"]
    run_id = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + ("-tkpreview" if preview else "-tiktok")
    work = OUT / run_id
    work.mkdir(parents=True, exist_ok=True)

    tiers = [t for t, _ in LADDER]
    rounds = [rnd.choice(choices) for _, choices in LADDER]
    sizes = [min(n, 3) if q == "real_flag" else n for q in rounds]
    names = [f"{TIER_WORD[t]} · {ROUND_NAME.get(q, q)}" for t, q in zip(tiers, rounds)]
    hook = rnd.choice(HOOKS)
    hooks = [hook] + [f"Level {i + 1}: {TIER_WORD[t]}" for i, t in enumerate(tiers)][1:]
    parts, chapters, codes, t = render_rounds(rounds, sizes, cfg, seed, lang, work, renderer="vertical",
                                              tiers=tiers, names=names, hooks=hooks)
    video = concat(parts, work / "tiktok.mp4")
    total = sum(sizes)
    caption = rnd.choice([
        f"{total} geography questions, 4 levels: Easy → Impossible. What level did you reach? 🌍",
        f"Level 4 is impossible 😳 {total} questions — comment your score!",
        f"How far can you go? {total} questions from easy to impossible 🧠",
    ]) + " #geography #quiz #flags #trivia #geographyquiz"
    rep = check(video, None, None, expected_s=t, min_minutes=0, size=(1080, 1920),
                min_seconds_hard=61 if not preview else 0)
    print(f"[qc] {'OK' if rep['ok'] else 'ÉCHEC'} {rep['info']} erreurs={rep['errors']} alertes={rep['warnings']}")
    row = {"run_id": run_id, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "status": "rendered" if rep["ok"] else "qc_failed", "lang": lang, "quiz_type": TIKTOK_TYPE,
           "n_questions": total, "sec_per_question": cfg["render"]["sec_per_question"], "hook_style": "levels",
           "hook": hook, "title": caption, "description": "|".join(rounds), "tags": "", "duration_s": round(t, 2),
           "quiz_hash": f"tiktok-{seed}", "answers": "", "tts_engine": cfg["tts"]["engine"],
           "file": str(video.relative_to(ROOT))}
    if not preview:
        ledger.log_video(row)
    print(f"[tiktok] {video} ({t:.0f} s) — {' / '.join(names)}")
    if not rep["ok"] and not preview:
        raise RuntimeError(f"contrôle qualité refusé : {rep['errors']}")
    return {**row, "path": Path(video), "qc": rep, "caption": caption}


def due(cfg: dict, hours: float = 22.0) -> bool:
    """Au plus 1 TikTok long par ~24 h (essais réussis ou ratés, lus dans data/tiktok.csv), clé Buffer requise."""
    import csv
    import os

    from .buffer import LOG

    if not cfg.get("tiktok_long", {}).get("enabled") or not os.environ.get("BUFFER_API_KEY", "").strip():
        return False
    if not LOG.exists():
        return True
    now = datetime.now(timezone.utc)
    with LOG.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r.get("quiz_type") == TIKTOK_TYPE and r.get("posted_at"):
                try:
                    if (now - datetime.fromisoformat(r["posted_at"])).total_seconds() < hours * 3600:
                        return False
                except ValueError:
                    continue
    return True
