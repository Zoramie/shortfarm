"""Accroche, titre, description, tags. Gabarits variés par défaut ; Claude les réécrit si une clé est fournie."""
from __future__ import annotations

import json
import random
import re

from .config import env

HOOKS = {
    "percent": ["Only {p}% get {n}/{n}", "{p}% of people fail this", "Only {p}% can finish this"],
    "challenge": ["Can you get {n}/{n}?", "Bet you can't get {n}/{n}", "Beat my score: {n}/{n}"],
    "speed": ["{n} questions, {s} seconds each", "You have {s} seconds. Go!", "Answer before the timer!"],
    "levels": ["Easy to IMPOSSIBLE", "It gets harder every question", "Level {n} is impossible"],
}

TOPIC = {
    "flag": ("Flag Quiz", ["flags", "flag quiz", "guess the flag"]),
    "flag_zoom": ("Zoomed Flag Quiz", ["flags", "zoom quiz", "guess the flag"]),
    "shape": ("Country Shape Quiz", ["maps", "geography", "guess the country"]),
    "capital": ("Capital Cities Quiz", ["capitals", "capital cities", "geography quiz"]),
    "higher_lower": ("Higher or Lower: Countries", ["higher or lower", "countries", "population"]),
    "odd_one_out": ("Odd One Out: Countries", ["odd one out", "flags", "continents"]),
    "mixed": ("Geography Quiz", ["geography", "trivia", "general knowledge"]),
}

TITLE_TEMPLATES = [
    "{topic}: Can You Get {n}/{n}? 🌍",
    "{topic} – Only Geniuses Get {n}/{n} 🧠",
    "{topic} (Easy → Impossible) 🌎",
    "Guess Them All in {s} Seconds! {topic} ⏱️",
    "{topic} #{k} – How Many Can You Get?",
]


def make_hook(style: str, n: int, s: float, rnd: random.Random) -> str:
    tpl = rnd.choice(HOOKS.get(style, HOOKS["challenge"]))
    return tpl.format(n=n, s=int(round(s)), p=rnd.choice([2, 3, 4, 5, 7]))


def make_metadata(quiz: dict, hook: str, cfg: dict, episode: int, rnd: random.Random) -> dict:
    n = len(quiz["questions"])
    s = cfg["render"]["sec_per_question"]
    topic, tags = TOPIC.get(quiz["type"], TOPIC["mixed"])
    title = rnd.choice(TITLE_TEMPLATES).format(topic=topic, n=n, s=int(round(s)), k=episode)
    answers_hint = ", ".join(sorted({q["tier"] for q in quiz["questions"]}))
    desc = (f"{hook}! {n} questions from easy to impossible ({answers_hint}). "
            f"Comment your score below 👇\n\n"
            f"Data: Natural Earth (public domain), mledoze/countries (ODbL), public-domain flags.\n\n"
            f"#shorts #quiz #geography")
    meta = {"title": title[:95], "description": desc,
            "tags": list(dict.fromkeys(tags + cfg["channel"]["default_tags"]))}
    if cfg.get("llm", {}).get("enabled") and env("ANTHROPIC_API_KEY", required=False):
        try:
            meta.update(_llm_polish(quiz, hook, meta, cfg))
        except Exception as e:  # le LLM est un bonus : on ne casse jamais la publication
            print(f"[metadata] LLM ignoré : {e}")
    return meta


def _llm_polish(quiz: dict, hook: str, meta: dict, cfg: dict) -> dict:
    import anthropic

    from . import strategy

    qs = [{"tier": q["tier"], "type": q["type"], "answer": q["options"][q["answer"]]} for q in quiz["questions"]]
    prompt = (
        "You write metadata for a YouTube Shorts geography quiz channel (language: "
        f"{quiz['lang']}). Questions (do NOT reveal answers in title): {json.dumps(qs)}\n"
        f"On-screen hook: {hook}\nDraft: {json.dumps(meta)}\n"
        f"Channel performance so far:\n{strategy.report(cfg)}\n\n"
        "Return JSON only: {\"title\": <=70 chars, curiosity-driven, honest, 1 emoji max>, "
        "\"description\": 2 short lines + the data credits line unchanged + 3 hashtags incl. #shorts, "
        "\"tags\": 6-10 tags}"
    )
    client = anthropic.Anthropic(api_key=env("ANTHROPIC_API_KEY"))
    msg = client.messages.create(model=cfg["llm"]["model"], max_tokens=600,
                                 messages=[{"role": "user", "content": prompt}])
    text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
    data = json.loads(re.search(r"\{.*\}", text, re.S).group(0))
    out = {}
    if 10 <= len(data.get("title", "")) <= 100:
        out["title"] = data["title"]
    if data.get("description"):
        out["description"] = data["description"][:4900]
    if isinstance(data.get("tags"), list):
        out["tags"] = [str(t)[:30] for t in data["tags"]][:15]
    return out
