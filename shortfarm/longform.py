"""Compilation longue hebdomadaire (16:9) : plusieurs manches de quiz enchaînées, avec chapitres.

Pourquoi : le RPM des vidéos longues est ~10-50x celui des Shorts, et leurs heures de visionnage
comptent pour le Programme Partenaire (4 000 h). Lancée automatiquement après un Short publié
(`python -m shortfarm publish`) quand la dernière compilation date de plus de `every_days` jours.
"""
from __future__ import annotations

import json
import os
import random
import subprocess
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from . import ledger
from .config import OUT, ROOT
from .metadata import TOPIC
from .quiz import build_quiz, hard_tier_plan

ROUND_NAME = {
    "flag": "Flags", "flag_zoom": "Zoomed Flags", "shape": "Country Shapes", "capital": "Capitals",
    "higher_lower": "Higher or Lower", "odd_one_out": "Odd One Out", "real_flag": "Real or Fake Flag",
    "missing_letters": "Missing Letters", "first_two_letters": "First Letters", "bigger_country": "Bigger Country",
}
ROUNDS = ["flag", "capital", "odd_one_out", "higher_lower", "flag_zoom", "real_flag", "capital", "flag"]
LONG_TYPE = "long"


# Une longue par jour (décision Nils 12/12) : on alterne des thèmes pour que deux jours de suite ne se ressemblent
# pas (politique « inauthentic content » de YouTube : pas de gabarit répété à l'identique).
POOL = ["flag", "capital", "odd_one_out", "missing_letters", "flag_zoom", "bigger_country", "first_two_letters"]
THEMES = {
    "ultimate": {"rounds": POOL, "n": 8, "boss": "real_flag",
                 "titles": ["Ultimate Geography Quiz: {n} Questions (Easy → Impossible) 🌍",
                            "Only 1% Can Get {n}/{n} – Ultimate Geography Quiz 🌍",
                            "{n} Geography Questions: How Smart Are You? 🧠🌍"],
                 "what": "flags, capitals, countries and more"},
    "flags": {"rounds": ["flag", "flag_zoom", "odd_one_out", "flag"], "n": 7, "boss": "real_flag",
              "titles": ["Guess the Flag: {n} Flags from Easy to Impossible 🚩",
                         "Flag Quiz Marathon: Can You Name {n} Flags? 🚩",
                         "{n} Flags Only Experts Can Guess 🚩🌍"],
              "what": "flags, zoomed flags, odd one out and real-or-fake flags"},
    "countries": {"rounds": ["capital", "missing_letters", "first_two_letters", "bigger_country", "capital"], "n": 8,
                  "boss": None,
                  "titles": ["Capitals & Countries Quiz: {n} Questions (Easy → Impossible) 🏛️",
                             "Can You Get {n}/{n}? Capital Cities & Countries Quiz 🌍",
                             "{n} Questions About Countries Most People Get Wrong 🌍"],
                  "what": "capital cities, country names and country sizes"},
    "speed": {"rounds": POOL, "n": 8, "boss": "real_flag", "sec": 4.0, "per_round": 14,
              "titles": ["Speed Geography Quiz: {n} Questions, 4 Seconds Each ⏱️",
                         "Fast Geography Quiz: Can You Keep Up? {n} Questions ⏱️🌍",
                         "{n} Quick-Fire Geography Questions ⏱️"],
              "what": "fast questions on flags, capitals and countries"},
}


# 13/12 (objectif Nils : 3 000 h de visionnage) : format calqué sur les longues quiz géo qui cartonnent en 2026
# (« Guess the 100 Flags » 4,2 M vues, « World Flags Quiz | Can You Guess All 44? (Easy to Impossible) » 4,9 M) :
# un seul type de question tenu du début à la fin (la promesse du titre), 4 niveaux qui montent jusqu'à
# « Impossible » (on reste pour voir le dernier niveau), 100 questions, compteur 37/100 toujours visible.
LEVELS = [("Easy", "easy"), ("Medium", "medium"), ("Hard", "hard"), ("Impossible", "impossible")]
THEMES["flags100"] = {
    "levels": LEVELS, "qtype": "flag", "per_round": 25, "sec": 5.0,
    "titles": ["Guess 100 Flags in 5 Seconds 🚩 | Easy, Medium, Hard, Impossible"],
    "hook": "{n} FLAGS · CAN YOU GET THEM ALL?",
    "thumb": ("GUESS", "{n} FLAGS"),
    "what": "guess the flag of 100 countries, from easy to impossible",
    "intro": ("Guess the flag! {n} flags of the world in 4 levels: Easy, Medium, Hard and Impossible. "
              "You have 5 seconds for each flag. Keep count of your score and comment it below 👇"),
    "tags": ["flag quiz", "guess the flag", "flags of the world", "guess the country by flag", "world flags quiz",
             "100 flags", "geography quiz", "country flags", "flag challenge", "easy medium hard impossible",
             "quiz", "trivia"],
    "hashtags": "#flagquiz #guesstheflag #geography #quiz",
}


def pick_theme(rnd: random.Random) -> str:
    """Thème différent des 2 dernières longues publiées."""
    recent = [v.get("hook_style", "") for v in ledger.videos() if v.get("quiz_type") == LONG_TYPE][-2:]
    choices = [t for t in THEMES if f"theme:{t}" not in recent and "levels" not in THEMES[t]] or list(THEMES)
    return rnd.choice(choices)


def plan_rounds(theme: str, rnd: random.Random) -> list[str]:
    th = THEMES[theme]
    base = list(th["rounds"])
    out = []
    while len(out) < th["n"] - (1 if th["boss"] else 0):
        rnd.shuffle(base)
        for q in base:
            if not out or q != out[-1]:
                out.append(q)
    out = out[: th["n"] - (1 if th["boss"] else 0)]
    if th["boss"]:
        out.insert(len(out) - 2, th["boss"])  # manche « vrai ou faux » vers la fin, avant les 2 dernières
    return out


def _ts(sec: float) -> str:
    sec = int(sec)
    return f"{sec // 60}:{sec % 60:02d}" if sec < 3600 else f"{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def due(cfg: dict) -> bool:
    lf = cfg.get("longform", {})
    if not lf.get("enabled"):
        return False
    longs = [v for v in ledger.videos() if v.get("quiz_type") == LONG_TYPE and v.get("published_at")]
    if not longs:
        return sum(1 for v in ledger.videos() if v.get("published_at")) >= lf.get("min_shorts", 10)
    last = max(datetime.fromisoformat(v["published_at"]) for v in longs)
    return (datetime.now(timezone.utc) - last).total_seconds() > lf.get("every_days", 7) * 86400 - 3600


def _thumbnail(codes: list[str], n: int, out: Path) -> Path:
    """Miniature 1280x720 lisible en petit : gros chiffre à gauche, 3 drapeaux en éventail à droite."""
    from .render import TIER_COLOR, flag_img, font, shadowed
    from .render169 import background169

    W, H = 1280, 720
    im = background169((255, 196, 0)).crop((0, 200, 1920, 1280)).resize((W, H)).convert("RGBA")
    d = ImageDraw.Draw(im)
    picks = [c for c in dict.fromkeys(codes) if c][:3]
    for k, (c, ang, x, y) in enumerate(zip(picks, (10, -7, 4), (1040, 950, 1030), (170, 360, 550))):
        fl = flag_img(c, 380, 230).rotate(ang, resample=Image.BICUBIC, expand=True)
        im.alpha_composite(fl, (int(x - fl.width / 2), int(y - fl.height / 2)))
    q = Image.new("RGBA", (170, 170), (0, 0, 0, 0))
    qd = ImageDraw.Draw(q)
    qd.ellipse((0, 0, 169, 169), fill=(231, 76, 60, 255), outline=(255, 255, 255, 255), width=9)
    qd.text((85, 90), "?", font=font(130), fill=(255, 255, 255), anchor="mm")
    q = shadowed(q)
    im.alpha_composite(q, (1265 - q.width + 40, 690 - q.height + 40))
    d.text((60, 250), str(n), font=font(260), fill=(255, 214, 0), anchor="lm", stroke_width=12,
           stroke_fill=(20, 22, 40))
    d.text((70, 430), "QUESTIONS", font=font(96), fill=(255, 255, 255), anchor="lm", stroke_width=8,
           stroke_fill=(20, 22, 40))
    x = 70
    for label, tier in (("EASY", "easy"), ("→", None), ("IMPOSSIBLE", "impossible")):
        f = font(56)
        w = int(f.getlength(label))
        if tier:
            d.rounded_rectangle((x - 18, 520, x + w + 18, 610), 30, fill=(*TIER_COLOR[tier], 255))
        d.text((x, 566), label, font=f, fill=(255, 255, 255), anchor="lm")
        x += w + 46
    im.convert("RGB").save(out, quality=90)
    return out


def _thumbnail_grid(codes: list[str], headline: list[str], out: Path) -> Path:
    """Miniature façon leaders du genre (13/12) : bandeau rouge « GUESS 100 FLAGS » (blanc + jaune) au-dessus
    d'une grille de drapeaux connus sur fond bleu vif, pastille EASY → IMPOSSIBLE. Lisible en tout petit."""
    from .quiz import countries
    from .render import TIER_COLOR, flag_img, font, shadowed

    W, H = 1280, 720
    im = Image.new("RGBA", (W, H), (20, 120, 230, 255))
    deco = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dd = ImageDraw.Draw(deco)
    for k in range(-H, W, 90):  # rayures diagonales discrètes
        dd.line((k, H, k + H, 0), fill=(255, 255, 255, 22), width=30)
    im.alpha_composite(deco)
    halo = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(halo).ellipse((140, 120, 1140, 760), fill=(90, 190, 255, 150))
    im.alpha_composite(halo.filter(ImageFilter.GaussianBlur(120)))
    # drapeaux les plus connus d'abord (ceux qu'on reconnaît dans la miniature), complétés au besoin
    known = [c["cca2"] for c in countries()[:40]]
    picks = [c for c in sorted(dict.fromkeys(codes), key=lambda c: known.index(c) if c in known else 99) if c][:15]
    picks += [c for c in known if c not in picks][: 15 - len(picks)]
    cols, rows, fw, fh, gx, gy = 5, 3, 212, 132, 26, 20
    x0 = (W - cols * fw - (cols - 1) * gx) / 2
    for k, c in enumerate(picks[: cols * rows]):
        x, y = x0 + (k % cols) * (fw + gx), 176 + (k // cols) * (fh + gy)
        card = Image.new("RGBA", (fw + 12, fh + 12), (0, 0, 0, 0))
        ImageDraw.Draw(card).rounded_rectangle((0, 0, fw + 11, fh + 11), 16, fill=(255, 255, 255, 255))
        fl = flag_img(c, fw - 4, fh - 4)
        card.alpha_composite(fl, (int((fw + 12 - fl.width) / 2), int((fh + 12 - fl.height) / 2)))
        im.alpha_composite(shadowed(card, radius=12, offset=6), (int(x - 36 - 6), int(y - 36 - 6)))
    # bandeau titre
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, W, 140), fill=(226, 32, 40, 255))
    d.rectangle((0, 140, W, 150), fill=(150, 10, 20, 255))
    white, yellow = headline[0], headline[1]
    f = font(118, "Black")
    while f.size > 60 and f.getlength(white + " " + yellow) > W - 80:
        f = font(f.size - 4, "Black")
    tw = f.getlength(white + " ")
    x = (W - tw - f.getlength(yellow)) / 2
    d.text((x, 74), white, font=f, fill=(255, 255, 255), anchor="lm", stroke_width=6, stroke_fill=(90, 0, 0))
    d.text((x + tw, 74), yellow, font=f, fill=(255, 222, 0), anchor="lm", stroke_width=6, stroke_fill=(90, 0, 0))
    # pastille de progression en bas
    f2 = font(50, "Black")
    labels = [("EASY", "easy"), ("→", None), ("IMPOSSIBLE", "impossible")]
    total = sum(f2.getlength(l) + (60 if tr else 24) for l, tr in labels)
    x = (W - total) / 2
    for lab, tr in labels:
        w = f2.getlength(lab)
        if tr:
            d.rounded_rectangle((x, 644, x + w + 44, 706), 28, fill=(*TIER_COLOR[tr], 255), outline=(255, 255, 255),
                                width=4)
            d.text((x + 22 + w / 2, 676), lab, font=f2, fill=(255, 255, 255), anchor="mm")
            x += w + 60
        else:
            d.text((x + w / 2, 674), lab, font=f2, fill=(255, 255, 255), anchor="mm", stroke_width=4,
                   stroke_fill=(20, 22, 40))
            x += w + 24
    im.convert("RGB").save(out, quality=92)
    return out


def _render_round(job) -> tuple[Path, float]:
    from .pipeline import render_quiz
    from .render169 import LandscapeRenderer

    quiz, hook, cfg, seed, rd, kind = job
    if kind == "vertical":
        from .render169 import RoundsVerticalRenderer as R
    else:
        R = LandscapeRenderer
    return render_quiz(quiz, hook, cfg, seed, rd, "round.mp4", renderer=R)


def render_rounds(rounds: list[str], sizes: list[int], cfg: dict, seed: int, lang: str, work: Path,
                  renderer: str = "landscape", tiers: list[str] | None = None, names: list[str] | None = None,
                  hooks: list[str] | None = None, label: str | None = None, avoid_recent: bool = True):
    """Construit et rend chaque manche (en parallèle). Renvoie (fichiers, chapitres, codes pays, durée)."""
    jobs, seen = [], set()
    for i, qtype in enumerate(rounds):
        tier = tiers[i] if tiers else (hard_tier_plan(sizes[i]) if renderer == "landscape" else None)
        try:  # éviter qu'un même pays soit la bonne réponse deux fois dans la vidéo
            quiz = build_quiz(qtype, sizes[i], lang, seed + i, tier=tier, exclude=seen, avoid_recent=avoid_recent)
        except (ValueError, IndexError, RuntimeError):
            quiz = build_quiz(qtype, sizes[i], lang, seed + i, tier=tier, avoid_recent=avoid_recent)
        seen.update(q.get("answer_code", "") for q in quiz["questions"])
        nm = names or [ROUND_NAME.get(q, TOPIC.get(q, TOPIC["mixed"])[0]) for q in rounds]
        name, nxt = nm[i], (nm[i + 1] if i + 1 < len(rounds) else "")
        quiz["round"] = {"i": i, "n": len(rounds), "name": name, "next": nxt,
                         "q_offset": sum(sizes[:i]), "q_total": sum(sizes)}
        if label:
            quiz["round"]["label"] = label
        rd = work / f"r{i:02d}"
        rd.mkdir(exist_ok=True)
        jobs.append((quiz, hooks[i] if hooks else f"Round {i + 1}: {name}", cfg, seed + i, rd, renderer))
    # manches indépendantes : rendues en parallèle (le rendu image par image est mono-cœur)
    workers = max(1, min(len(jobs), (os.cpu_count() or 2)))
    with ProcessPoolExecutor(workers) as ex:
        results = list(ex.map(_render_round, jobs))
    parts, chapters, codes, t = [], [], [], 0.0
    for (quiz, hook, *_), (vid, dur) in zip(jobs, results):
        parts.append(vid)
        chapters.append((t, hook))
        codes += [q.get("answer_code", "") for q in quiz["questions"]]
        t += dur
        print(f"[long] {hook} ({dur:.0f}s)")
    return parts, chapters, codes, t


def concat(parts: list[Path], video: Path) -> Path:
    """Assemble les manches (vidéo copiée) et règle le volume de l'ensemble à -14 LUFS + limiteur."""
    from .qc import loudness

    lst = video.parent / "list.txt"
    lst.write_text("".join(f"file '{p.resolve()}'\n" for p in parts))
    raw = video.parent / "concat.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
                    str(raw)], check=True)
    gain = -14.0 - (loudness(raw) or -14.0)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-c:v", "copy", "-af",
                    f"volume={gain:.2f}dB,alimiter=limit=0.85:level=disabled", "-c:a", "aac", "-b:a", "192k",
                    "-ar", "48000", "-movflags", "+faststart", str(video)], check=True)
    raw.unlink()
    return video


def make_long(cfg: dict, seed: int | None = None, questions: int | None = None, preview: bool = False) -> dict:
    """Rend la compilation en 16:9 natif, puis la passe au contrôle qualité (qc.py).

    preview=True : rendu de test (pas d'écriture dans le registre), utilisé par le workflow QC des PR.
    Si le contrôle qualité échoue en production, on lève une erreur : la vidéo n'est pas publiée.
    """
    seed = seed if seed is not None else int(time.time())
    rnd = random.Random(seed)
    lf = cfg.get("longform", {})
    theme = lf.get("theme") or pick_theme(rnd)
    th = THEMES[theme]
    n_q = int(questions or th.get("per_round") or lf.get("questions_per_round", 10))
    cfg = json.loads(json.dumps(cfg))
    cfg["render"].update(sec_per_question=float(th.get("sec") or lf.get("sec_per_question", 5.0)), loop_fade=0.0,
                         end_seconds=float(lf.get("round_end_seconds", 4.0)), hook_seconds=1.8)
    lang = cfg["channel"]["language"]
    run_id = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + ("-preview" if preview else "-long")
    work = OUT / run_id
    work.mkdir(parents=True, exist_ok=True)

    if "levels" in th:  # format « niveaux » : un seul type de question, difficulté imposée par niveau
        rounds = [th["qtype"]] * len(th["levels"])
        sizes = [n_q] * len(rounds)
        n_total = sum(sizes)
        names = [name for name, _ in th["levels"]]
        hooks = [th["hook"].format(n=n_total)] + [f"Level {k + 1}: {nm}" for k, nm in enumerate(names)][1:]
        print(f"[long] thème {theme} : {len(rounds)} niveaux x {n_q}")
        parts, chapters, codes, t = render_rounds(rounds, sizes, cfg, seed, lang, work,
                                                  tiers=[tr for _, tr in th["levels"]], names=names, hooks=hooks,
                                                  label="LEVEL", avoid_recent=False)
        # chapitres lisibles et cherchables (« Level 1 – Easy Flags (1-25) »)
        chapters = [(s0, f"Level {k + 1} – {names[k]} {ROUND_NAME[rounds[k]]} ({sum(sizes[:k]) + 1}-{sum(sizes[:k + 1])})")
                    for k, (s0, _) in enumerate(chapters)]
    else:
        rounds = plan_rounds(theme, rnd)
        print(f"[long] thème {theme} : {rounds}")
        sizes = [min(4, n_q) if q == "real_flag" else n_q for q in rounds]
        parts, chapters, codes, t = render_rounds(rounds, sizes, cfg, seed, lang, work)
        n_total = sum(sizes)
    video = concat(parts, work / "long.mp4")
    week = sum(1 for v in ledger.videos() if v.get("quiz_type") == LONG_TYPE) + 1
    title = rnd.choice(th["titles"]).format(n=n_total)
    intro = (th["intro"].format(n=n_total) if th.get("intro") else
             f"{n_total} geography questions in {len(rounds)} rounds: {th['what']}. "
             f"Pause the video if you need more time and comment your final score! 👇")
    desc = (intro + "\n\n"
            + "\n".join(f"{_ts(s)} {name}" for s, name in chapters)
            + "\n\nSubscribe for a new quiz every day!\n\n"
              "Data: Natural Earth (public domain), mledoze/countries (ODbL), public-domain flags.\n\n"
            + th.get("hashtags", "#quiz #geography #trivia"))
    tags = th.get("tags") or ["geography quiz", "flag quiz", "capital cities quiz", "trivia", "quiz",
                              "general knowledge", "countries quiz", "guess the flag"]
    thumb = None
    try:
        if th.get("thumb"):
            thumb = _thumbnail_grid([c for c in codes if c], [x.format(n=n_total) for x in th["thumb"]],
                                    work / "thumb.jpg")
        else:
            thumb = _thumbnail([c for c in codes if c], n_total, work / "thumb.jpg")
    except Exception as e:
        print(f"[long] miniature ignorée : {e}")
    from .qc import check

    meta = {"title": title, "description": desc, "tags": tags}
    rep = check(video, meta, thumb, expected_s=t, min_minutes=0 if preview else 8.0)
    print(f"[qc] {'OK' if rep['ok'] else 'ÉCHEC'} {rep['info']} erreurs={rep['errors']} alertes={rep['warnings']}")
    row = {"run_id": run_id, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "status": "rendered" if rep["ok"] else "qc_failed", "lang": lang, "quiz_type": LONG_TYPE,
           "n_questions": n_total, "sec_per_question": cfg["render"]["sec_per_question"], "hook_style": f"theme:{theme}",
           "hook": f"long {week}", "title": title, "description": desc, "tags": "|".join(tags),
           "duration_s": round(t, 2), "quiz_hash": f"long-{seed}", "answers": "", "tts_engine": cfg["tts"]["engine"],
           "file": str(video.relative_to(ROOT))}
    if not preview:
        ledger.log_video(row)
    print(f"[long] {video} ({t / 60:.1f} min) — {title}")
    if not rep["ok"] and not preview:
        raise RuntimeError(f"contrôle qualité refusé, compilation non publiée : {rep['errors']}")
    return {**row, "path": Path(video), "thumb": thumb, "qc": rep, "meta": meta}
