"""Compilation longue hebdomadaire (16:9) : plusieurs manches de quiz enchaînées, avec chapitres.

Pourquoi : le RPM des vidéos longues est ~10-50x celui des Shorts, et leurs heures de visionnage
comptent pour le Programme Partenaire (4 000 h). Lancée automatiquement après un Short publié
(`python -m shortfarm publish`) quand la dernière compilation date de plus de `every_days` jours.
"""
from __future__ import annotations

import json
import random
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from . import ledger
from .config import OUT, ROOT
from .metadata import TOPIC, make_hook
from .quiz import build_quiz

ROUNDS = ["flag", "capital", "odd_one_out", "higher_lower", "flag_zoom", "real_flag", "capital", "flag"]
LONG_TYPE = "long"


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


def _landscape(src: Path, out: Path) -> None:
    """Vertical 1080x1920 -> 1920x1080 : fond flouté + vidéo centrée (rendu habituel des compilations)."""
    vf = ("[0:v]split[a][b];[a]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,"
          "boxblur=30:3,eq=brightness=-0.08[bg];[b]scale=-2:1080[fg];[bg][fg]overlay=(W-w)/2:0")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-filter_complex", vf, "-c:v", "libx264",
                    "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", "-c:a", "copy",
                    "-movflags", "+faststart", str(out)], check=True)


def _thumbnail(codes: list[str], n: int, out: Path) -> Path:
    from .config import DATA
    from .render import font

    FLAGS_DIR = DATA / "flags"

    W, H = 1280, 720
    im = Image.new("RGB", (W, H), (18, 22, 40))
    flags = [Image.open(FLAGS_DIR / f"{c.lower()}.png").convert("RGB") for c in codes[:12]
             if (FLAGS_DIR / f"{c.lower()}.png").exists()]
    for i, fl in enumerate(flags):
        fl = fl.resize((320, 200))
        im.paste(fl, ((i % 4) * 320, (i // 4) * 240))
    im = im.filter(ImageFilter.GaussianBlur(3))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 230, W, 520], fill=(0, 0, 0))
    d.text((W / 2, 320), f"{n} QUESTIONS", font=font(110), fill=(255, 214, 0), anchor="mm")
    d.text((W / 2, 440), "EASY → IMPOSSIBLE", font=font(70), fill=(255, 255, 255), anchor="mm")
    im.save(out, quality=92)
    return out


def make_long(cfg: dict, seed: int | None = None) -> dict:
    from .pipeline import render_quiz

    seed = seed if seed is not None else int(time.time())
    rnd = random.Random(seed)
    lf = cfg.get("longform", {})
    n_q = int(lf.get("questions_per_round", 10))
    cfg = json.loads(json.dumps(cfg))
    cfg["render"]["sec_per_question"] = float(lf.get("sec_per_question", 5.0))
    lang = cfg["channel"]["language"]
    run_id = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + "-long"
    work = OUT / run_id
    work.mkdir(parents=True, exist_ok=True)

    parts, chapters, codes, t = [], [], [], 0.0
    rounds = lf.get("rounds", ROUNDS)
    for i, qtype in enumerate(rounds):
        nq = 4 if qtype == "real_flag" else n_q
        quiz = build_quiz(qtype, nq, lang, seed + i)
        hook = make_hook("levels", nq, cfg["render"]["sec_per_question"], rnd)
        rd = work / f"r{i:02d}"
        rd.mkdir(exist_ok=True)
        vert, dur = render_quiz(quiz, hook, cfg, seed + i, rd, "vertical.mp4")
        land = rd / "round.mp4"
        _landscape(vert, land)
        vert.unlink(missing_ok=True)
        parts.append(land)
        chapters.append((t, f"Round {i + 1}: {TOPIC.get(qtype, TOPIC['mixed'])[0]}"))
        codes += [q.get("answer_code", "") for q in quiz["questions"]]
        t += dur
        print(f"[long] manche {i + 1}/{len(rounds)} {qtype} ({dur:.0f}s)")

    lst = work / "list.txt"
    lst.write_text("".join(f"file '{p.resolve()}'\n" for p in parts))
    video = work / "long.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
                    "-movflags", "+faststart", str(video)], check=True)
    n_total = sum(4 if q == "real_flag" else n_q for q in rounds)
    week = sum(1 for v in ledger.videos() if v.get("quiz_type") == LONG_TYPE) + 1
    title = rnd.choice([
        f"Ultimate Geography Quiz: {n_total} Questions (Easy → Impossible) 🌍",
        f"Only 1% Can Get {n_total}/{n_total} – Ultimate Geography Quiz 🌍",
        f"{n_total} Geography Questions: How Smart Are You? 🧠🌍",
    ])
    desc = (f"{n_total} geography questions in {len(rounds)} rounds: flags, capitals, countries and more. "
            f"Pause the video if you need more time and comment your final score! 👇\n\n"
            + "\n".join(f"{_ts(s)} {name}" for s, name in chapters)
            + "\n\nSubscribe for a new quiz every day!\n\n"
              "Data: Natural Earth (public domain), mledoze/countries (ODbL), public-domain flags.\n\n"
              "#quiz #geography #trivia")
    tags = ["geography quiz", "flag quiz", "capital cities quiz", "trivia", "quiz", "general knowledge",
            "countries quiz", "guess the flag"]
    thumb = None
    try:
        thumb = _thumbnail([c for c in codes if c], n_total, work / "thumb.jpg")
    except Exception as e:
        print(f"[long] miniature ignorée : {e}")
    row = {"run_id": run_id, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "status": "rendered", "lang": lang, "quiz_type": LONG_TYPE, "n_questions": n_total,
           "sec_per_question": cfg["render"]["sec_per_question"], "hook_style": "levels", "hook": f"week {week}",
           "title": title, "description": desc, "tags": "|".join(tags), "duration_s": round(t, 2),
           "quiz_hash": f"long-{seed}", "answers": "", "tts_engine": cfg["tts"]["engine"],
           "file": str(video.relative_to(ROOT))}
    ledger.log_video(row)
    print(f"[long] {video} ({t / 60:.1f} min) — {title}")
    return {**row, "path": Path(video), "thumb": thumb,
            "meta": {"title": title, "description": desc, "tags": tags}}
