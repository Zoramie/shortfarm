"""Accroche, titre, description, tags. Gabarits variés par défaut ; Claude les réécrit si une clé est fournie."""
from __future__ import annotations

import json
import random
import re

from .config import env

HOOKS = {
    "percent": ["Only {p}% get {n}/{n}", "{f}% of people fail this", "Only {p}% can finish this"],
    "challenge": ["Can you get {n}/{n}?", "Bet you can't get {n}/{n}", "Beat my score: {n}/{n}"],
    "speed": ["{n} questions, {s} seconds each", "You have {s} seconds. Go!", "Answer before the timer!"],
    "levels": ["Easy to IMPOSSIBLE", "It gets harder every question", "Level {n} is impossible"],
}

# Accroches « punch » (17/12) : 6 mots max, à la 2e personne, un chiffre ou un mot fort mis en rouge.
HOOKS_PUNCH = {
    "percent": ["ONLY {p}% GET {n}/{n}", "{f}% FAIL #{n}", "ONLY {p}% FINISH"],
    "challenge": ["CAN YOU GET {n}/{n}?", "NOBODY GETS {n}/{n}", "{n}/{n} = GENIUS"],
    "speed": ["{s} SECONDS EACH", "BEAT THE TIMER", "{s} SECONDS. GO!"],
    "levels": ["#{n} IS IMPOSSIBLE", "EASY TO INSANE", "LEVEL {n} = {p}%"],
}

TOPIC = {
    "flag": ("Flag Quiz", ["flags", "flag quiz", "guess the flag"]),
    "flag_zoom": ("Zoomed Flag Quiz", ["flags", "zoom quiz", "guess the flag"]),
    "shape": ("Country Shape Quiz", ["maps", "geography", "guess the country"]),
    "capital": ("Capital Cities Quiz", ["capitals", "capital cities", "geography quiz"]),
    "higher_lower": ("Higher or Lower: Countries", ["higher or lower", "countries", "population"]),
    "odd_one_out": ("Odd One Out: Countries", ["odd one out", "flags", "continents"]),
    "real_flag": ("Spot the Real Flag", ["fake flag", "real or fake", "flag quiz"]),
    "missing_letters": ("Missing Letters Quiz", ["missing letters", "guess the country", "word quiz"]),
    "first_two_letters": ("First Letters Quiz", ["guess the country", "first letters", "word quiz"]),
    "bigger_country": ("Which Country Is Bigger?", ["bigger country", "country size", "higher or lower"]),
    "cars": ("Classic Car Quiz", ["classic cars", "guess the car", "car quiz", "vintage cars"]),
    "mixed": ("Geography Quiz", ["geography", "trivia", "general knowledge"]),
}

# Pas de numérotation (« #4 ») : les Shorts géo qui cartonnent promettent un défi chiffré.
TITLES = {
    "flag": ["Only {p}% Can Name All {n} Flags 🌍", "Can You Guess All {n} Flags? 🌍🔥 (99% Fail!)",
             "Guess the Country by Its Flag (Easy → Impossible) 🌎", "{f}% Fail This Flag Quiz 😳"],
    "flag_zoom": ["Guess the Flag Before It Zooms Out 🔍", "Only {p}% Recognise These Zoomed Flags 🔍",
                  "Can You Guess All {n} Zoomed Flags? (99% Fail!)"],
    "shape": ["Only {p}% Know These Countries by Shape 🗺️", "Guess the Country by Its Shape (Easy → Impossible) 🌎",
              "Can You Name All {n} Countries by Shape? 🗺️🔥"],
    "capital": ["Capital Cities Quiz (Easy → Impossible) 🌎", "Only {p}% Know All {n} Capitals 🧠",
                "Can You Name All {n} Capitals? 🌍🔥 (99% Fail!)", "{f}% Fail This Capital Quiz 😳"],
    "higher_lower": ["Which Country Has More People? Only {p}% Get {n}/{n}", "Higher or Lower: {f}% Fail This 🌍",
                     "Bigger or Smaller? Can You Get {n}/{n}? 🌍"],
    "odd_one_out": ["Odd One Out: Countries – Only Geniuses Get {n}/{n} 🧠", "Spot the Odd Country Out! {f}% Fail 🌍",
                    "Which Country Doesn't Belong? (99% Fail!)"],
    "real_flag": ["One of These Flags Is FAKE 👀", "Spot the Real Flag! Only {p}% Get {n}/{n} 🌍",
                  "Real or Fake Flag? 99% Fail the Last One 😳", "Which Flag Is Real? 👀🌍"],
    "missing_letters": ["Guess the Country by the Missing Letters 🌍", "Only {p}% Can Fill In All {n} Countries 🧠",
                        "Missing Letters: Can You Get {n}/{n}? 🔤"],
    "first_two_letters": ["Guess the Country From 2 Letters 🌍", "Only {p}% Can Get {n}/{n} From 2 Letters 🧠"],
    "bigger_country": ["Which Country Is Bigger? {f}% Fail 🌍", "Bigger or Smaller? Only {p}% Get {n}/{n} 🗺️",
                       "Which Country Is Bigger? (99% Fail the Last One!)"],
    "cars": ["Name This Classic Car 🚗 Only {p}% Get {n}/{n}", "Can You Name All {n} Classic Cars? 🚗",
             "{f}% Fail the Last Classic Car 🚗"],
    "mixed": ["Geography Quiz (Easy → Impossible) 🌎", "Only {p}% Get {n}/{n} 🌍"],
}

SERIES = {
    "flag": "Guess the Flag", "flag_zoom": "Guess the Zoomed Flag", "capital": "Guess the Capital",
    "odd_one_out": "Odd One Out", "real_flag": "Spot the FAKE Flag", "missing_letters": "Guess the Country by Missing Letters",
    "first_two_letters": "Guess the Country From 2 Letters", "bigger_country": "Which Country Is Bigger?",
    "cars": "Name the Classic Car", "shape": "Guess the Country Shape", "higher_lower": "Higher or Lower",
}


def make_hook(style: str, n: int, s: float, rnd: random.Random, design: str = "classic") -> str:
    bank = HOOKS_PUNCH if design == "punch" else HOOKS
    tpl = rnd.choice(bank.get(style, bank["challenge"]))
    return tpl.format(n=n, s=int(round(s)), p=rnd.choice([2, 3, 4, 5, 7]), f=rnd.choice([93, 95, 97, 98]))


def make_metadata(quiz: dict, hook: str, cfg: dict, episode: int, rnd: random.Random,
                  title_style: str = "challenge") -> dict:
    n = len(quiz["questions"])
    s = cfg["render"]["sec_per_question"]
    topic, tags = TOPIC.get(quiz["type"], TOPIC["mixed"])
    if title_style == "part":  # série : « Guess the Country by Missing Letters – Part 3 | Can You Get 5/5? »
        title = f"{SERIES.get(quiz['type'], topic)} – Part {episode} | " + rnd.choice(
            ["Can You Get {n}/{n}?", "Only {p}% Get {n}/{n}", "{f}% Fail the Last One"]).format(
            n=n, p=rnd.choice([1, 2, 3, 5]), f=rnd.choice([95, 97, 98, 99]))
    else:
        title = rnd.choice(TITLES.get(quiz["type"], TITLES["mixed"])).format(
            topic=topic, n=n, s=int(round(s)), p=rnd.choice([1, 2, 3, 5]), f=rnd.choice([95, 97, 98, 99]))
    hook_txt = hook if hook.rstrip()[-1:] in "!?." else hook + "!"
    desc = (f"{hook_txt} {n} questions, from easy to impossible. "
            f"Comment your score below 👇 Follow for a new quiz every day!\n\n"
            f"Data: Natural Earth (public domain), mledoze/countries (ODbL), public-domain flags.\n\n"
            f"#shorts #quiz #geography")
    base_tags = cfg["channel"]["default_tags"]
    if quiz["type"] == "cars":
        desc = (desc.split("Data: ")[0] + "Photos: Wikimedia Commons, free licenses (author and license shown on screen).\n\n"
                "#shorts #classiccars #carquiz")
        base_tags = [t for t in base_tags if t != "geography"]
    meta = {"title": title[:95], "description": desc, "tags": list(dict.fromkeys(tags + base_tags))}
    if cfg.get("llm", {}).get("enabled") and env("ANTHROPIC_API_KEY", required=False):
        try:
            keep = meta["title"]
            meta.update(_llm_polish(quiz, hook, meta, cfg))
            if title_style == "part":  # le titre de série fait partie du test A/B : on le garde tel quel
                meta["title"] = keep
        except Exception as e:  # le LLM est un bonus : on ne casse jamais la publication
            print(f"[metadata] LLM ignoré : {e}")
    return meta


def _llm_polish(quiz: dict, hook: str, meta: dict, cfg: dict) -> dict:
    import anthropic

    from . import strategy

    qs = [{"tier": q["tier"], "type": q["type"], "answer": q["options"][q["answer"]]} for q in quiz["questions"]]
    prompt = (
        "You write metadata for a YouTube Shorts quiz channel (language: "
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
