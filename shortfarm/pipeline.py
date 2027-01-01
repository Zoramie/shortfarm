"""Orchestration : stratégie -> quiz -> voix + sons -> rendu -> métadonnées -> journal."""
from __future__ import annotations

import json
import random
import time
from datetime import datetime, timezone
from pathlib import Path

from . import audio, ledger, strategy
from .config import OUT, ROOT
from .metadata import make_hook, make_metadata
from .quiz import build_quiz
from .render import Renderer, timeline
from .tts import SR, speak


def make_short(cfg: dict, overrides: dict | None = None, seed: int | None = None) -> dict:
    seed = seed if seed is not None else int(time.time())
    rnd = random.Random(seed)
    pick = strategy.choose(cfg, seed)
    pick.update({k: v for k, v in (overrides or {}).items() if v is not None})
    # formats courts (ex. real_flag) : nb de questions et durée imposés par la config
    fixed = cfg["strategy"].get("fixed_params", {}).get(pick["quiz_type"], {})
    for k, v in fixed.items():
        if (overrides or {}).get(k) is None:
            pick[k] = v
    cfg = json.loads(json.dumps(cfg))  # copie
    cfg["render"]["sec_per_question"] = float(pick["sec_per_question"])
    hook_design = str(pick.get("hook_design", "classic"))
    if hook_design == "punch":
        cfg["render"].update(cfg.get("hook", {}).get("punch", {}), hook_design="punch")
    lang = cfg["channel"]["language"]

    run_id = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + f"-{seed % 10000:04d}"
    work = OUT / run_id
    work.mkdir(parents=True, exist_ok=True)

    quiz = build_quiz(pick["quiz_type"], int(pick["n_questions"]), lang, seed, mixed=pick["quiz_type"] == "mixed")
    hook = make_hook(pick["hook_style"], len(quiz["questions"]), cfg["render"]["sec_per_question"], rnd,
                     design=hook_design)

    # série « Part N » par format (l'écran final annonce la partie suivante)
    episode = sum(1 for v in ledger.videos() if v.get("quiz_type") == quiz["type"] and v.get("published_at")) + 1
    quiz["part"] = episode
    if quiz["type"] == "cars":
        quiz["sources"] = "Photos: Wikimedia Commons, free licenses"
    music = str(pick.get("music", "file"))
    video, total = render_quiz(quiz, hook, cfg, seed, work, music=music)

    title_style = str(pick.get("title_style", "challenge"))
    meta = make_metadata(quiz, hook, cfg, episode, rnd, title_style)
    (work / "quiz.json").write_text(json.dumps({"pick": pick, "quiz": quiz, "meta": meta}, indent=1,
                                               ensure_ascii=False), encoding="utf-8")
    row = {
        "run_id": run_id, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": "rendered", "lang": lang, "quiz_type": quiz["type"], "n_questions": len(quiz["questions"]),
        "sec_per_question": cfg["render"]["sec_per_question"], "hook_style": pick["hook_style"], "hook": hook,
        "title": meta["title"], "description": meta["description"], "tags": "|".join(meta["tags"]),
        "duration_s": round(total, 2), "quiz_hash": quiz["hash"],
        "answers": "|".join(q["answer_code"] for q in quiz["questions"]),
        "tts_engine": cfg["tts"]["engine"], "file": str(video.relative_to(ROOT)),
        "title_style": title_style, "music": music, "part": episode, "hook_design": hook_design,
    }
    ledger.log_video(row)
    print(f"[make] {video} ({total:.1f}s) — {meta['title']} — choix: {pick}")
    return {**row, "path": Path(video), "meta": meta}


def render_quiz(quiz: dict, hook: str, cfg: dict, seed: int, work: Path, name: str = "short.mp4",
                music: str = "file", renderer=None) -> tuple[Path, float]:
    """Voix + sons + rendu d'un quiz déjà construit (réutilisé par la compilation longue)."""
    # Voix : question + réponse pour chaque item
    cache = ROOT / ".cache" / "tts"
    voices = []
    for q in quiz["questions"]:
        vq, va = speak(q["voice_q"], cfg, cache), speak(q["voice_a"], cfg, cache)
        voices.append((vq, va))
    lens = [((len(a) / SR) if a is not None else 0, (len(b) / SR) if b is not None else 0) for a, b in voices]
    segs, total = timeline(quiz, cfg, lens)

    mix = audio.Mixer(total)
    if cfg["render"].get("sound") == "pro":  # 18/12 : longues sans bruitages gadgets (voir audio.pro_bed)
        for seg, (vq, va) in zip(segs, voices):
            mix.add(vq, seg.start + 0.15, 1.0, is_voice=True)
            mix.add(audio.reveal_chime(), seg.start + seg.q_len, 1.0)
            mix.add(va, seg.start + seg.q_len + 0.12, 1.0, is_voice=True)
        mix.buf += float(cfg["render"].get("music_volume", 0.5)) * audio.pro_bed(
            len(mix.buf) / audio.SR, seed, int(cfg["render"].get("energy", 0)))[: len(mix.buf)]
        wav = mix.write(work / "audio.wav", total)
        video = work / name
        (renderer or Renderer)(quiz, cfg, hook, segs, total).render(wav, video)
        return video, total
    if cfg["render"].get("hook_design") == "punch":
        mix.add(audio.impact(), 0.0, 1.0)
    for seg, (vq, va) in zip(segs, voices):
        mix.add(audio.whoosh(), seg.start, 0.8)
        mix.add(vq, seg.start + 0.15, 1.0, is_voice=True)
        n_ticks = int(seg.q_len)
        for k in range(n_ticks):
            at = seg.start + seg.q_len - (n_ticks - k)
            mix.add(audio.tick(strong=k >= n_ticks - 3), at)
        reveal = seg.start + seg.q_len
        mix.add(audio.ding(), reveal, 0.9)
        mix.add(va, reveal + 0.12, 1.0, is_voice=True)
    mix.add(audio.jingle(), segs[-1].start, 0.8)
    mix.add_music(ROOT / cfg["music"]["dir"], cfg["music"]["volume"], seed, mode=music)
    wav = mix.write(work / "audio.wav", total)

    video = work / name
    (renderer or Renderer)(quiz, cfg, hook, segs, total).render(wav, video)

    return video, total
