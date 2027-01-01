"""Compilation longue hebdomadaire (16:9) : plusieurs manches de quiz enchaînées, avec chapitres.

Pourquoi : le RPM des vidéos longues est ~10-50x celui des Shorts, et leurs heures de visionnage
comptent pour le Programme Partenaire (4 000 h). Lancée automatiquement après un Short publié
(`python -m shortfarm publish`) quand la dernière compilation date de plus de `every_days` jours.
"""
from __future__ import annotations

import json
import math
import os
import random
import shutil
import subprocess
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from . import carquiz, ledger, riddles
from .config import OUT, ROOT
from .metadata import TOPIC
from .quiz import build_quiz, hard_tier_plan

ROUND_NAME = {
    "animal": "Animals", "logo": "Logos", "flag": "Flags", "flag_zoom": "Zoomed Flags", "shape": "Country Shapes", "capital": "Capitals",
    "higher_lower": "Higher or Lower", "odd_one_out": "Odd One Out", "real_flag": "Real or Fake Flag",
    "missing_letters": "Missing Letters", "first_two_letters": "First Letters", "bigger_country": "Bigger Country",
    "no_vowels": "Countries",
    "math": "Math",
    "odd_char": "Odd One Out", "iq": "Puzzles",
    "set:cars70": "Cars", "set:cars60": "Cars", "set:cars50": "Cars", "set:cars80": "Cars", "set:olditems": "Old Items", "set:tools": "Old Tools",
    "flag_capital": "Flag → Capital", "capital_flag": "Capital → Flag",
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
    "levels": LEVELS, "decor": {"file": "classroom_flags.jpg"}, "qtype": "flag", "per_round": 25, "sec": 5.0,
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


# 15/12 (pivot Nils : focus sur les quiz longs) : même structure gagnante (un seul jeu, 100 questions, 4 niveaux
# jusqu'à Impossible) déclinée en plusieurs thèmes qui marchent en 2026, pour ne pas publier tous les jours la même
# vidéo (« Guess 100 Flags » à l'identique = gabarit répété, risque « inauthentic content » + 196 drapeaux seulement).
# Benchmark (recherche YouTube 2026, 4-20 min) : « Guess the Country Without Vowels » 1,4 M et 1,7 M vues,
# capitales Easy → Impossible, « World Flags Quiz (Easy to Impossible) » 4,9 M.
THEMES["flags100"]["titles"] = [
    "Guess 100 Flags in {s} Seconds 🚩 | Easy, Medium, Hard, Impossible",
    "Guess the Flag in {s} Seconds 🚩 | 100 Flags | Easy, Medium, Hard, Impossible",
    "Flag Quiz: Can You Guess All {n} Flags? 🚩 (Easy to Impossible)",
    "Guess the Country by Its Flag 🚩 | {n} Flags from Easy to Impossible",
]
THEMES["flags100"]["hero"] = ("GUESS THE", "FLAG")
THEMES["novowels100"] = {
    "levels": LEVELS, "qtype": "no_vowels", "per_round": 25, "sec": 6.0, "level_sec": [5.0, 6.0, 7.0, 8.0],
    "titles": ["Guess the Country Without Vowels 🌍 | {n} Countries, Easy to Impossible",
               "Can You Name {n} Countries Without Vowels? 🌍 Easy → Impossible",
               "Guess the Country by Its Consonants 🌍 | {n} Questions, Easy, Medium, Hard, Impossible"],
    "hook": "{n} COUNTRIES · NO VOWELS!",
    "hero": ("GUESS THE", "COUNTRY"),
    "what": "guess 100 countries with their vowels removed, from easy to impossible",
    "intro": ("Guess the country without vowels! {n} countries in 4 levels: Easy, Medium, Hard and Impossible. "
              "The timer gets longer as the levels get harder. Keep count of your score and comment it below 👇"),
    "tags": ["guess the country", "country quiz", "without vowels", "no vowels quiz", "geography quiz",
             "countries of the world", "word quiz", "easy medium hard impossible", "quiz", "trivia",
             "guess the country without vowels", "100 countries"],
    "hashtags": "#geographyquiz #guessthecountry #quiz #trivia",
}
THEMES["capitals100"] = {
    "levels": LEVELS, "decor": {"file": "classroom_capitals.jpg"}, "qtype": "capital", "per_round": 25, "sec": 6.0,
    "titles": ["Guess 100 Capital Cities in {s} Seconds 🏛️ | Easy, Medium, Hard, Impossible",
               "Capital Cities Quiz: Can You Get All {n}? 🏛️ (Easy to Impossible)",
               "Guess the Capital City 🏛️ | {n} Countries from Easy to Impossible"],
    "hook": "{n} CAPITALS · CAN YOU GET THEM ALL?",
    "hero": ("GUESS THE", "CAPITAL"),
    "what": "guess the capital city of 100 countries, from easy to impossible",
    "intro": ("Guess the capital city! {n} countries in 4 levels: Easy, Medium, Hard and Impossible. "
              "You have {s} seconds for each one. Keep count of your score and comment it below 👇"),
    "tags": ["capital cities quiz", "guess the capital", "capitals of the world", "world capitals quiz",
             "geography quiz", "100 capitals", "countries and capitals", "easy medium hard impossible", "quiz",
             "trivia"],
    "hashtags": "#capitalcities #geographyquiz #quiz #trivia",
}
# 15/12 (Nils : plusieurs sujets, qualité pro, jamais d'emoji) : 1er thème hors géo = calcul mental Easy → Impossible
# (benchmark 2026 : Quiz Blitz 7,7 M, 3,1 M en 2026, 923 k en 8 jours en déc.). Réponses calculées = exactes.
THEMES["math100"] = {
    "levels": LEVELS, "decor": {"file": "math_desk.jpg", "dim": 0.9, "ink": [22, 30, 70]}, "qtype": "math", "per_round": 25, "sec": 6.0, "level_sec": [4.0, 5.0, 6.0, 8.0],
    "facts": False,
    "titles": ["Math Quiz: {n} Questions 🧮 | Easy, Medium, Hard, Impossible",
               "Can You Solve All {n}? 🧮 Mental Math Quiz from Easy to Impossible",
               "Mental Math Challenge 🧮 | {n} Questions, Easy → Impossible"],
    "hook": "{n} MATH QUESTIONS · NO CALCULATOR!",
    "hero": ("CAN YOU", "SOLVE IT?"),
    "what": "solve 100 mental math questions, from easy to impossible",
    "intro": ("Mental math quiz! {n} questions in 4 levels: Easy, Medium, Hard and Impossible. "
              "No calculator! The timer gets longer as the questions get harder. "
              "Keep count of your score and comment it below 👇"),
    "credits": "Every answer has been checked, so keep an honest score!",
    "sources": "Every answer checked",
    "tags": ["math quiz", "mental math", "math challenge", "maths quiz", "brain test", "quiz",
             "easy medium hard impossible", "trivia", "general knowledge", "math games", "100 questions"],
    "hashtags": "#mathquiz #mentalmath #quiz #braintest",
}
# 17/12 : analyse de niche (fil « Analyser la niche comme BlowUp AI », 1 393 longues) : puzzles visuels et « find
# the odd number » montent (1,9 M de vues médianes pour les puzzles), capitales/monuments/formes = sujets morts.
THEMES["odd80"] = {
    "levels": LEVELS, "qtype": "odd_char", "per_round": 20, "sec": 6.0, "level_sec": [5.0, 7.0, 9.0, 11.0],
    "facts": False,
    # 17/12 : « {n} puzzles » et pas « {n} levels » (la vidéo affiche « Level 1/4 » : deux nombres de niveaux = confus)
    "titles": ["Find the Odd One Out 🔍 | {n} Puzzles, Easy to Impossible",
               "Can You Find the Odd Letter? 🔍 Only 1% Solve All {n}",
               "Find the Odd Number & Letter 🔍 | 99% Fail Level 4"],
    "hook": "{n} PUZZLES · FIND THE ODD ONE OUT!",
    "teaser": "ONLY 1% CAN FIND IT",
    "hero": ("FIND THE", "ODD ONE OUT"),
    "what": "find the one different letter or number hidden in the grid, from easy to impossible",
    "intro": ("Find the odd one out! {n} levels in 4 stages: Easy, Medium, Hard and Impossible. "
              "One letter or number is different in each grid: spot it before the timer runs out. "
              "Keep count of your score and comment it below 👇"),
    "credits": "Exactly one character is different in each grid.",
    "sources": "Exactly one odd character per grid",
    "tags": ["find the odd one out", "odd one out", "find the odd letter", "find the odd number", "visual puzzle",
             "brain test", "spot the difference", "eye test", "puzzle quiz", "easy medium hard impossible", "quiz"],
    "hashtags": "#oddoneout #puzzle #braintest #quiz",
}
# 18/12 (Nils) : « How Smart Are You? Flags & Capitals », pour des gens malins, dynamique, qualité pro, sans
# bruitages gadgets. Un type de question différent par niveau, du plus simple au plus dur : drapeau → pays,
# pays → capitale, drapeau seul → capitale, capitale → lequel des 4 drapeaux (sosies, sans les noms).
THEMES["smart80"] = {
    "levels": [("Easy", "easy"), ("Medium", "medium"), ("Hard", "hard"), ("Genius", "impossible")],
    "qtype": "flag", "qtypes": ["flag", "capital", "flag_capital", "capital_flag"], "decor": {"file": "classroom_flags.jpg"},
    "per_round": 20, "sec": 6.0, "level_sec": [5.0, 6.0, 7.0, 8.0], "reveal": 3.0,
    "tier_labels": {"impossible": "GENIUS"},
    "titles": ["How Smart Are You? 🧠 Flags & Capitals Quiz | {n} Questions, Easy to Genius",
               "How Smart Are You? 🧠 {n} Flags & Capitals Questions | Only Geniuses Finish",
               "Flags & Capitals: How Smart Are You? 🧠 {n} Questions from Easy to Genius"],
    "hook": "HOW SMART ARE YOU? · {n} QUESTIONS",
    "teaser": "ONLY GENIUSES GET THIS ONE",
    "hero": ("HOW SMART", "ARE YOU?"), "thumb_level": 2,
    "verdict": [("0–30", "BEGINNER"), ("31–50", "SMART"), ("51–65", "EXPERT"), ("66–80", "GENIUS 🧠")],
    "what": "flags and capitals in 4 levels, from easy to genius",
    "intro": ("How smart are you? {n} flags & capitals questions in 4 levels: Easy, Medium, Hard and Genius. "
              "Level 1: name the country from its flag. Level 2: name the capital. Level 3: name the capital from "
              "the flag alone. Level 4: pick the right flag for the capital, with no names. "
              "Count your points and comment your score 👇"),
    "credits": "Data: Natural Earth (public domain), mledoze/countries (ODbL), public-domain flags.",
    "sources": "Natural Earth · mledoze/countries (ODbL) · public-domain flags",
    "tags": ["how smart are you", "flags and capitals quiz", "geography quiz", "flag quiz", "capital cities quiz",
             "guess the flag", "guess the capital", "countries quiz", "easy medium hard genius", "quiz", "trivia",
             "general knowledge", "iq test"],
    "hashtags": "#geographyquiz #flags #capitals #quiz",
}
# 18/12 (Nils : élargir au-delà de la géo, quiz visuels grand public pour un public jeune et américain, sur le
# modèle 100 Flags). Benchmark (Recherches.md) : Quiz Blitz « Guess 120 Animals in 3 Seconds | Easy, Medium, Hard,
# Impossible » 27 M vues, « 100 Sea Animals » 6,5 M, QuizMelt « 150 Animals » 652 k en 2026. Vraies photos
# Wikimedia (licences libres, auteur crédité à l'écran), 4 réponses, la famille de l'animal dans les pièges.
THEMES["animals100"] = {
    "levels": LEVELS, "qtype": "animal", "per_round": 25, "sec": 5.0, "level_sec": [4.0, 4.0, 5.0, 5.0],
    "reveal": 3.0, "decor": {"file": "explorer_animals.jpg"},
    "titles": ["Guess 100 Animals in 5 Seconds 🦁 | Easy, Medium, Hard, Impossible",
               "Guess the Animal in 5 Seconds 🦁 | 100 Animals | Easy, Medium, Hard, Impossible",
               "Animal Quiz: Can You Name All {n} Animals? 🐾 (Easy to Impossible)",
               "Guess the Animal 🦁 | {n} Animals from Easy to Impossible"],
    "hook": "{n} ANIMALS · CAN YOU NAME THEM ALL?",
    "teaser": "ONLY 1% KNOW THIS ANIMAL",
    "thumb": ("GUESS", "{n} ANIMALS"),
    "hero": ("GUESS THE", "ANIMAL"),
    "what": "guess 100 animals from their photo, from easy to impossible",
    "intro": ("Guess the animal! {n} real animal photos in 4 levels: Easy, Medium, Hard and Impossible. "
              "Say the name before the timer ends, keep count of your score and comment it below 👇"),
    "credits": "Photos: Wikimedia Commons, free licenses (author and license shown on screen under each photo).",
    "tags": ["animal quiz", "guess the animal", "animals quiz", "guess 100 animals", "animal trivia",
             "easy medium hard impossible", "quiz", "trivia", "wild animals", "animal names", "kids quiz",
             "nature quiz"],
    "hashtags": "#animalquiz #guesstheanimal #animals #quiz",
}

# 18/12 (choix Nils : « Oui, faire les logos »). Benchmark du 18/12 : « Guess the Logo in 3 Seconds! 100 Logos Quiz
# Easy → Impossible » 1,66 M vues en 4 mois, « Guess the Logo in 5 Seconds! 100 Famous Logos » 1,16 M en 3 mois.
# Seulement des SYMBOLES sans le nom de la marque écrit (sinon le jeu est donné), fichiers Commons (Wikidata).
THEMES["logos100"] = {
    "levels": LEVELS, "qtype": "logo", "per_round": 25, "sec": 4.0, "level_sec": [3.0, 4.0, 4.0, 5.0],
    "reveal": 3.0, "decor": {"file": "design_studio_logos.jpg"},
    "titles": ["Guess the Logo in 3 Seconds 🔍 | 100 Famous Logos | Easy, Medium, Hard, Impossible",
               "Guess 100 Logos in 3 Seconds 🔍 | Easy, Medium, Hard, Impossible",
               "Logo Quiz: Can You Name All {n} Logos? 🧠 (Easy to Impossible)",
               "Guess 100 Logos Without the Name 👀 | Easy to Impossible"],
    "hook": "{n} LOGOS · NO NAMES · CAN YOU GET THEM ALL?",
    "teaser": "ONLY 1% KNOW THIS LOGO",
    "thumb": ("GUESS", "{n} LOGOS"),
    "hero": ("GUESS THE", "LOGO"),
    "what": "guess 100 famous brand logos without their name, from easy to impossible",
    "intro": ("Guess the logo! {n} famous logos without their name, in 4 levels: Easy, Medium, Hard and Impossible. "
              "Say the brand before the timer ends, keep count of your score and comment it below 👇"),
    "credits": ("Logos: Wikimedia Commons files (public domain or free licenses). All trademarks belong to their "
                "owners; this quiz is not affiliated with or endorsed by any brand."),
    "tags": ["logo quiz", "guess the logo", "logos quiz", "guess 100 logos", "brand quiz", "guess the brand",
             "easy medium hard impossible", "quiz", "trivia", "car logos", "app logos", "logo challenge"],
    "hashtags": "#logoquiz #guessthelogo #brands #quiz",
}

# 23/12 (Nils : « pourquoi nos longues ne font pas de vues ? ») : relevé de 1 522 longues de 122 chaînes de quiz de moins
# de 1 000 abonnés. Les maths percent le plus (39 % dépassent 1 000 vues, 19 % pour les drapeaux) et une chaîne de
# 638 abonnés a fait 173 k et 92 k vues avec 40 calculs en 10 min, score visé dans le titre et calcul évident en
# miniature. Même format ici : 10 calculs par niveau, plus de temps pour réfléchir.
THEMES["math40"] = {
    **THEMES["math100"], "per_round": 10, "split": [1, 1, 1, 1], "sec": 9.0, "level_sec": [6.0, 8.0, 10.0, 12.0],
    "easy_sec_max": None,
    "titles": ["Can You Get {n}/{n}? 🧮 Mental Math Quiz | Easy, Medium, Hard, Impossible",
               "Can You Pass This Math Quiz? 🧮 {n} Questions from Easy to Impossible",
               "Math Challenge: Can You Score {n}/{n}? 🧮 Easy to Impossible"],
    "hook": "{n} MATH QUESTIONS · CAN YOU GET {n}/{n}?",
    "what": "solve 40 mental math questions, from easy to impossible",
    "tags": ["math quiz", "mental math", "math challenge", "maths quiz", "can you pass this math quiz",
             "mental math test", "brain test", "math quiz easy to impossible", "quiz", "trivia", "40 questions"],
}
# 01/01 (Nils : « réduire les comptes à rebours pour la deuxième, c'est trop long ») : sur cars70, 95 % des gens sont
# encore là à 16 s et 64 % à 26 s, pendant le compte à rebours de la 2e question (vieux objets : même chute). Les
# premières questions vont donc vite, la 2e surtout, puis le rythme normal revient. Une ligne par question :
# (compte à rebours, réponse) ou (compte à rebours, réponse, dont photo seule).
OPENING_PHOTOS = [(6.0, 3.5), (4.0, 3.5), (5.0, 4.0), (6.0, 4.5), (7.0, 5.0)]
OPENING_TWO_STEP = [(7.0, 3.0, 3.5), (5.5, 3.0, 2.5), (6.5, 3.5, 3.0), (7.0, 4.0, 3.5)]


def apply_opening(questions: list[dict], opening: list[tuple]) -> None:
    for q, (sec, reveal, *solo) in zip(questions, opening):
        q.update(sec=sec, reveal_sec=reveal, **({"solo_sec": solo[0]} if solo else {}))


# 26/12 (Nils : longues = priorité, une par jour) : sorti de la géographie, voir iq.py
THEMES["cars70"] = {
    "levels": LEVELS, "qtype": "set:cars70", "opening": OPENING_PHOTOS, "per_round": 8, "split": [1, 1, 1, 1], "sec": 9.0,
    "level_sec": [8.0, 9.0, 10.0, 12.0], "easy_sec_max": None, "reveal": 6.0, "easy_reveal": 5.0, "facts": False,
    "decor": {"file": "retro_garage.jpg"},
    "titles": ["Only True Car Lovers Can Name All {n} Classic 70s Cars 🚗 | Easy to Impossible",
               "Can You Name These {n} Classic Cars of the 1970s? 🚗 Easy to Impossible",
               "Guess the Classic Car 🚗 | {n} Cars from the 1970s, Easy to Impossible"],
    "hook": "{n} CLASSIC 70s CARS · CAN YOU NAME THEM ALL?",
    "teaser": "ONLY REAL CAR LOVERS KNOW THIS ONE",
    "hero": ("NAME THIS", "70s CAR!"), "thumb_photo": ("NAME THIS", "70s CAR!", "99% CAN'T"),
    "what": "name 32 classic cars of the 1970s from their photo, from easy to impossible",
    "intro": ("Name the classic car! {n} real photos of cars from the 1970s in 4 levels: Easy, Medium, Hard and "
              "Impossible, with a story behind every car. Did your family own one of them? Tell us below, with your score 👇"),
    "credits": "Photos: Wikimedia Commons, free licenses (author and license shown on screen under each photo).",
    "tags": ["classic cars", "classic car quiz", "guess the car", "1970s cars", "70s cars", "muscle cars",
             "car quiz", "name the car", "vintage cars", "american classic cars", "quiz", "trivia"],
    "hashtags": "#classiccars #carquiz #70s #quiz",
}
# 29/12 : « 70s Cars » est la première longue poussée par l'accueil YouTube (2 400 affichages en 24 h) : on décline
for _d in (50, 60, 80):
    THEMES[f"cars{_d}"] = {
        **THEMES["cars70"], "qtype": f"set:cars{_d}",
        "titles": [f"Can You Name All {{n}} Classic {_d}s Cars? 🚗 | Easy to Impossible",
                   f"Only True Car Lovers Can Name These {{n}} Classic Cars of the 19{_d}s 🚗",
                   f"Guess the Classic Car 🚗 | {{n}} Cars from the 19{_d}s, Easy to Impossible"],
        "hook": f"{{n}} CLASSIC {_d}s CARS · CAN YOU NAME THEM ALL?",
        "hero": ("NAME THIS", f"{_d}s CAR!"), "thumb_photo": ("NAME THIS", f"{_d}s CAR!", "99% CAN'T"),
        "what": f"name 32 classic cars of the 19{_d}s from their photo, from easy to impossible",
        "intro": (f"Name the classic car! {{n}} real photos of cars from the 19{_d}s in 4 levels: Easy, Medium, Hard "
                  "and Impossible, with a story behind every car. Which one would you drive today? "
                  "Tell us below, with your score 👇"),
        "tags": ["classic cars", "classic car quiz", "guess the car", f"19{_d}s cars", f"{_d}s cars", "car quiz",
                 "name the car", "vintage cars", "american classic cars", "old cars", "quiz", "trivia"],
        "hashtags": f"#classiccars #carquiz #{_d}s #quiz",
    }
THEMES["olditems40"] = {
    "levels": LEVELS, "qtype": "set:olditems", "opening": OPENING_PHOTOS, "per_round": 10, "split": [1, 1, 1, 1], "sec": 7.0,
    "level_sec": [6.0, 7.0, 8.0, 9.0], "easy_sec_max": None, "reveal": 5.5, "easy_reveal": 4.5, "facts": False,
    "decor": {"file": "grandma_attic.jpg"},
    "titles": ["Can You Identify These {n} Old Items? 🕰️ Easy to Impossible",
               "Only People Born Before 1970 Know All {n} Old Items 🕰️",
               "What Is This Old Thing? 🕰️ {n} Forgotten Items, Easy to Impossible"],
    "hook": "{n} OLD ITEMS · DO YOU REMEMBER THEM?",
    "teaser": "ALMOST NOBODY KNOWS WHAT THIS IS",
    "hero": ("WHAT IS", "THIS?"), "thumb_photo": ("WHAT IS", "THIS?", "BORN BEFORE 1970?"),
    "what": "identify 40 old items from their photo, from easy to impossible",
    "intro": ("What is this old thing? {n} real photos of items from the past in 4 levels: Easy, Medium, Hard and "
              "Impossible, with a short story for each one. Which ones did you have at home? "
              "Tell us below, with your score 👇"),
    "credits": "Photos: Wikimedia Commons, free licenses (author and license shown on screen under each photo).",
    "tags": ["old items quiz", "identify old items", "vintage items", "antiques quiz", "nostalgia quiz",
             "old things", "guess the object", "do you remember", "seniors quiz", "memory quiz", "quiz", "trivia"],
    "hashtags": "#nostalgia #vintage #antiques #quiz",
}
# 31/12 : même public que les voitures anciennes et les vieux objets (accueil YouTube), décor du garage réutilisé
THEMES["tools32"] = {
    **THEMES["olditems40"], "qtype": "set:tools", "decor": {"file": "retro_garage.jpg"}, "per_round": 8,
    "level_sec": [8.0, 9.0, 10.0, 12.0], "sec": 9.0, "reveal": 6.0, "easy_reveal": 5.0,
    "titles": ["Can You Name These {n} Old Tools? 🔧 | Easy to Impossible",
               "Only Real Handymen Can Name All {n} Old Tools 🔧",
               "What Is This Old Tool? 🔧 {n} Forgotten Tools, Easy to Impossible"],
    "hook": "{n} OLD TOOLS · CAN YOU NAME THEM ALL?",
    "teaser": "ALMOST NOBODY KNOWS THIS TOOL",
    "hero": ("NAME THIS", "OLD TOOL!"), "thumb_photo": ("NAME THIS", "OLD TOOL!", "99% CAN'T"),
    "what": "name 32 old tools from their photo, from easy to impossible",
    "intro": ("Name the old tool! {n} real photos of tools from the farm, the forge and the workshop in 4 levels: Easy, "
              "Medium, Hard and Impossible, with a short story for each one. Which ones have you used? "
              "Tell us below, with your score 👇"),
    "tags": ["old tools quiz", "name the tool", "antique tools", "vintage tools", "what is this tool", "tool quiz",
             "woodworking tools", "farm tools", "guess the tool", "handyman quiz", "quiz", "trivia"],
    "hashtags": "#oldtools #vintagetools #antiques #quiz",
}
THEMES["iq24"] = {
    "levels": [("Easy", "easy"), ("Medium", "medium"), ("Hard", "hard"), ("Genius", "impossible")],
    "qtype": "iq", "per_round": 6, "split": [1, 1, 1, 1], "sec": 15.0, "level_sec": [10.0, 14.0, 18.0, 22.0],
    "easy_sec_max": None, "reveal": 5.5, "easy_reveal": 4.0, "facts": False,
    "decor": {"file": "logic_study.jpg"}, "tier_labels": {"impossible": "GENIUS"},
    "titles": ["Only 1% Can Solve All {n} Puzzles 🧠 | IQ Test, Easy to Genius",
               "Can You Pass This IQ Test? 🧠 {n} Logic Puzzles, Easy to Genius",
               "How Smart Is Your Brain? 🧠 {n} Visual Puzzles Only a Genius Can Finish"],
    "hook": "{n} PUZZLES · HOW SMART IS YOUR BRAIN?",
    "teaser": "ONLY 1% CAN SOLVE THIS",
    "hero": ("CAN YOU", "SOLVE IT?"),
    "verdict": [("0–8", "WARMING UP"), ("9–15", "SHARP"), ("16–20", "BRILLIANT"), ("21–24", "GENIUS 🧠")],
    "what": "solve 24 logic puzzles, from easy to genius",
    "intro": ("Test your brain! {n} visual logic puzzles in 4 levels: Easy, Medium, Hard and Genius. Number series, "
              "missing tiles, hidden cubes, triangles to count... Every answer is explained. "
              "Count your points and comment your score 👇"),
    "credits": "A brain game for fun, not a medical or official IQ test.",
    "sources": "For fun, not an official IQ test",
    "tags": ["iq test", "logic puzzles", "brain test", "visual puzzles", "brain teasers", "only 1% can solve",
             "how smart are you", "puzzle quiz", "logic test", "genius test", "quiz", "riddles", "matrix puzzle"],
    "hashtags": "#iqtest #puzzle #braintest #quiz",
}



def _riddle_theme(name: str) -> dict:
    return {
        "levels": [("Rookie", "easy"), ("Detective", "medium"), ("Inspector", "hard"), ("Sherlock", "impossible")],
        "qtype": f"riddle:{name}", "per_round": 4, "split": [1, 1, 1, 1], "sec": 20.0,
        "level_sec": [16.0, 20.0, 24.0, 27.0], "easy_sec_max": None, "reveal": 8.0, "easy_reveal": 7.0, "facts": False,
        "decor": {"file": "logic_study.jpg", "dim": 0.6},
        "tier_labels": {"easy": "ROOKIE", "medium": "DETECTIVE", "hard": "INSPECTOR", "impossible": "SHERLOCK"},
        "titles": ["Who Is the Thief? 🔍 {n} Detective Riddles Only 1% Can Solve",
                   "{n} Detective Riddles to Test Your Eyes 🔍 Can You Find Who Did It?",
                   "Who Did It? 🔍 {n} Picture Riddles, Easy to Impossible",
                   "Can You Catch All {n} Culprits? 🔍 Detective Riddles, Easy to Impossible"],
        "hook": "{n} RIDDLES · CAN YOU CATCH THEM ALL?",
        "hero": ("WHO IS", "THE THIEF?"),
        "outro_title": "WHAT KIND OF DETECTIVE ARE YOU?",
        "verdict": [("0–5", "ROOKIE"), ("6–10", "DETECTIVE"), ("11–14", "INSPECTOR"), ("15–16", "SHERLOCK")],
        "what": "find the culprit in {n} picture riddles, from easy to impossible",
        "intro": ("Who did it? {n} detective riddles in 4 levels. In every picture, three suspects and one hidden clue. "
                  "A hint appears at half time, then the clue is revealed. How many culprits did you catch? "
                  "Comment your score 👇"),
        "credits": "Original illustrations made for this channel.",
        "sources": "Original illustrations",
        "tags": ["riddles", "detective riddles", "who is the thief", "who is the killer", "picture riddles",
                 "mystery riddles", "brain teasers", "riddles with answers", "crime riddles", "test your brain", "quiz",
                 "only 1% can solve"],
        "hashtags": "#riddles #detective #brainteaser #quiz",
    }


for _name in riddles.set_names():
    THEMES[riddles.theme_of(_name)] = _riddle_theme(_name)
    ROUND_NAME[f"{riddles.PREFIX}{_name}"] = "Riddles"

ROTATION = ["flags100", "math40", "logos100", "animals100", "smart80"]  # 23/12 : math40 remplace math100


def _cars24_theme(name: str) -> dict:
    """01/01 (plan qualité, OK Nils) : 24 voitures en deux temps, photo seule puis 4 réponses (carquiz.py)."""
    dec = carquiz.load(name)["decades"]
    return {
        **{k: v for k, v in THEMES["cars70"].items() if k not in ("split", "teaser", "thumb_photo")},
        "qtype": f"{carquiz.PREFIX}{name}", "opening": OPENING_TWO_STEP, "per_round": 6,
        # courbe de cars70 (118 spectateurs) : 95 % encore là à 16 s, 64 % à 26 s, pendant le compte à rebours de la
        # 2e question. Le 1er niveau va donc vite (12 s par voiture), ceux qui passent 2 min restent jusqu'au bout.
        "solo": [4.0, 6.0, 7.0, 8.0], "level_sec": [8.0, 12.0, 15.0, 17.0], "level_reveal": [4.0, 6.0, 7.0, 8.0], "points": carquiz.POINTS, "sources": "Photos: Wikimedia Commons, free licenses",
        "titles": [f"Name These {{n}} Classic Cars from the {dec} 🚗 Most People Fail",
                   f"{{n}} Classic Cars from the {dec}: Can You Name Them From One Photo? 🚗",
                   f"Classic Car Quiz 🚗 Can You Name All {{n}} Cars from the {dec}?"],
        "hook": f"{{n}} CLASSIC CARS · {dec}", "hero": ("NAME THIS", "CLASSIC CAR!"),
        "outro_title": "HOW GOOD ARE YOU?", "score_line": "Your score out of {n} points:",
        "verdict": [("60-72", "CAR LEGEND"), ("42-59", "TRUE CAR LOVER"), ("20-41", "WEEKEND DRIVER"),
                    ("0-19", "BACK SEAT")],
        "what": f"name classic cars of the {dec} from one photo",
        "intro": (f"Can you name the car from the photo alone? {{n}} classic cars from the {dec}, from easy to "
                  "impossible.\n\nHow to play:\n• Name it from the photo alone: 3 points\n"
                  "• Need the four choices: 1 point\n\nTell us your score out of 72, and the car you would "
                  "take home 👇"),
        "tags": ["classic cars", "classic car quiz", "guess the car", "name the car", "car quiz", "60s cars", "70s cars",
                 "muscle cars", "vintage cars", "old cars", "american classic cars", "quiz", "trivia"],
        "hashtags": "#classiccars #carquiz #quiz",
    }


for _name in carquiz.set_names():
    THEMES[carquiz.theme_of(_name)] = _cars24_theme(_name)
    ROUND_NAME[f"{carquiz.PREFIX}{_name}"] = "Cars"
SERIES = {"riddles": riddles, "cars24": carquiz}  # thèmes à séries : chacune ne sort qu'une fois


def next_rotation_theme(rotation: list[str]) -> str:
    """Thème suivant le dernier thème publié dans la rotation (premier de la liste sinon)."""
    # « riddles » = la prochaine série d'énigmes jamais publiée ; plus de série : le thème est sauté
    rotation = [t for t in rotation if t in THEMES or (t in SERIES and SERIES[t].next_theme())] or ROTATION
    gone = ledger.deleted_ids()
    last = [v.get("hook_style", "").removeprefix("theme:") for v in ledger.videos()
            if v.get("quiz_type") == LONG_TYPE and v.get("published_at") and v.get("youtube_id") not in gone]
    last = [next((s for s in SERIES if t.startswith(f"{s}-")), t) for t in last]
    last = [t for t in last if t in rotation]
    pick = rotation[(rotation.index(last[-1]) + 1) % len(rotation)] if last else rotation[0]
    return SERIES[pick].next_theme() if pick in SERIES else pick


def pick_title(th: dict, rnd: random.Random, **fmt) -> str:
    """Premier titre de la liste encore jamais utilisé (deux vidéos au même titre se font concurrence).

    22/12 : l'ordre compte. La formule « Guess 100 X in N Seconds | Easy, Medium, Hard, Impossible » a les meilleurs
    taux de clics (drapeaux 4,7 et 4,6 % contre 3,2 % reformulé), donc elle et ses variantes passent en premier.
    """
    gone = ledger.deleted_ids()
    prev = {v.get("title", "") for v in ledger.videos()
            if v.get("quiz_type") == LONG_TYPE and v.get("youtube_id") not in gone}
    titles = [t.format(**fmt) for t in th["titles"]]
    fresh = [t for t in titles if t not in prev] or titles
    return fresh[0] if any(t not in prev for t in titles) else rnd.choice(fresh)


def pick_theme(rnd: random.Random) -> str:
    """Thème différent des 2 dernières longues publiées."""
    recent = [v.get("hook_style", "") for v in ledger.videos() if v.get("quiz_type") == LONG_TYPE][-2:]
    old = [t for t in THEMES if "levels" not in THEMES[t]]
    choices = [t for t in old if f"theme:{t}" not in recent] or old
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
    from .cadence import long_due

    return long_due(cfg)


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


def _thumbnail_grid(codes: list[str], headline: list[str], out: Path, tiles: list[Image.Image] | None = None) -> Path:
    """Miniature façon leaders du genre (13/12) : bandeau rouge « GUESS 100 FLAGS » (blanc + jaune) au-dessus
    d'une grille de drapeaux connus sur fond bleu vif, pastille EASY → IMPOSSIBLE. Lisible en tout petit.
    `tiles` : 15 images déjà prêtes (208 x 128 max) à la place des drapeaux, par exemple des logos."""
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
    for k, c in enumerate((tiles or picks)[: cols * rows]):
        x, y = x0 + (k % cols) * (fw + gx), 176 + (k // cols) * (fh + gy)
        card = Image.new("RGBA", (fw + 12, fh + 12), (0, 0, 0, 0))
        ImageDraw.Draw(card).rounded_rectangle((0, 0, fw + 11, fh + 11), 16, fill=(255, 255, 255, 255))
        fl = c if tiles else flag_img(c, fw - 4, fh - 4)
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


def _thumbnail_hero(questions: list[dict], headline: list[str], out: Path) -> Path:
    """Miniature au code des leaders du genre (15/12, 8 miniatures du benchmark 2026) : bandeau rouge
    « GUESS THE » + mot-clé jaune, fond bleu à rayons, UNE grande énigme à gauche (drapeau ou nom à trous)
    et 3 réponses A/B/C à droite. L'énigme vient du niveau 1 de la vidéo (pas de promesse trompeuse)."""
    import math

    from .quiz import countries
    from .render import flag_img, fit_font, font, shadowed

    W, H = 1280, 720
    im = Image.new("RGBA", (W, H), (18, 110, 235, 255))
    rays = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    rd = ImageDraw.Draw(rays)
    cx, cy = W / 2, H * 0.62
    for k in range(24):  # rayons alternés depuis le centre
        if k % 2:
            continue
        a0, a1 = 2 * math.pi * k / 24, 2 * math.pi * (k + 1) / 24
        rd.polygon([(cx, cy), (cx + 1600 * math.cos(a0), cy + 1600 * math.sin(a0)),
                    (cx + 1600 * math.cos(a1), cy + 1600 * math.sin(a1))], fill=(255, 255, 255, 26))
    im.alpha_composite(rays)
    known = [c["cca2"] for c in countries()[:40]]

    def score(q):
        v = q.get("visual", {})
        k = known.index(q["answer_code"]) if q.get("answer_code") in known else 60
        if v.get("kind") == "word":
            k += 0 if 5 <= len(v.get("text", "").replace(" ", "")) <= 9 else 30
        return k + (0 if 4 <= k else 8)  # ni le plus évident, ni un inconnu

    best = sorted(questions, key=score)[:5]  # un des 5 meilleurs candidats, différent d'une vidéo à l'autre
    q = best[sum(ord(ch) for x in questions for ch in x.get("answer_code", "")) % len(best)]
    v = q["visual"]
    # énigme à gauche
    open_q = bool(v.get("open"))  # question ouverte (sans voyelles) : pas de A/B/C, l'énigme en grand
    card_w, card_h = (1180, 330) if open_q else (700, 470)
    if v.get("kind") == "oddgrid":
        card_w, card_h = 1180, 520
    card = Image.new("RGBA", (card_w, card_h), (0, 0, 0, 0))
    cd = ImageDraw.Draw(card)
    cd.rounded_rectangle((0, 0, card_w - 1, card_h - 1), 36, fill=(255, 255, 255, 255))
    if v.get("kind") == "oddgrid":  # grille « trouve l'intrus » en grand (niveau 1, sans la réponse)
        from .render169 import oddgrid_img

        card = oddgrid_img(v, False, card_w, card_h, pop=True)
    elif v.get("kind") == "photo":  # vraie photo (animaux) plein cadre dans la carte
        from .render169 import photo_card

        card = photo_card(v["file"], card_w, card_h, radius=36, border=10, shadow=False)
    elif v.get("kind") == "logo":  # logo-symbole entier sur la carte blanche
        from .render169 import logo_card

        card = logo_card(v["file"], card_w, card_h, radius=36, shadow=False, pad=0.12)
    elif v.get("kind") == "word":
        text = v["text"].replace("  ", " ")
        f = fit_font(text, card_w - 80, 210 if open_q else 150, min_size=60)
        cd.text((card_w / 2, card_h / 2), text, font=f, fill=(20, 22, 40), anchor="mm")
    else:
        lab = v.get("label") if q["type"] == "capital" else None
        fl = flag_img(v["code"], card_w - 60, card_h - (150 if lab else 60), radius=16, border=4)
        card.alpha_composite(fl, (int((card_w - fl.width) / 2), int(((card_h - (90 if lab else 0)) - fl.height) / 2)))
        if lab:
            f = fit_font(lab.upper(), card_w - 60, 76, min_size=40)
            cd.text((card_w / 2, card_h - 62), lab.upper(), font=f, fill=(20, 22, 40), anchor="mm")
    im.alpha_composite(shadowed(card, radius=14, offset=8), (int((W - card_w) / 2) - 14 if open_q else 40 - 14,
                                                            (275 if open_q and card_h < 400 else 182) - 14))
    # 3 réponses : la bonne + 2 fausses, la bonne jamais en premier (on veut faire réfléchir)
    opts = list(q.get("options") or [])
    ans = opts[q["answer"]] if opts else ""
    wrong = [o for i, o in enumerate(opts) if i != q["answer"]][:2]
    three = [wrong[0], ans, wrong[1]] if len(wrong) == 2 and (len(ans) % 2) else (wrong + [ans])[:3]
    if open_q:
        three = []
    d = ImageDraw.Draw(im)
    for i, txt in enumerate(three):
        y = 220 + i * 150
        pill = Image.new("RGBA", (470, 118), (0, 0, 0, 0))
        pd = ImageDraw.Draw(pill)
        pd.rounded_rectangle((0, 0, 469, 117), 59, fill=(255, 255, 255, 255))
        pd.ellipse((10, 10, 108, 108), fill=(226, 32, 40, 255))
        pd.text((59, 61), "ABC"[i], font=font(68, "Black"), fill=(255, 255, 255), anchor="mm")
        f = fit_font(txt.upper(), 330, 62, min_size=30)
        pd.text((128, 61), txt.upper(), font=f, fill=(20, 22, 40), anchor="lm")
        im.alpha_composite(shadowed(pill, radius=10, offset=6), (780 - 10, y - 10))
    # bandeau titre (comme _thumbnail_grid)
    d.rectangle((0, 0, W, 150), fill=(226, 32, 40, 255))
    d.rectangle((0, 150, W, 160), fill=(150, 10, 20, 255))
    white, yellow = headline[0], headline[1]
    f = font(128, "Black")
    while f.size > 60 and f.getlength(white + " " + yellow) > W - 70:
        f = font(f.size - 4, "Black")
    tw = f.getlength(white + " ")
    x = (W - tw - f.getlength(yellow)) / 2
    d.text((x, 78), white, font=f, fill=(255, 255, 255), anchor="lm", stroke_width=6, stroke_fill=(90, 0, 0))
    d.text((x + tw, 78), yellow, font=f, fill=(255, 222, 0), anchor="lm", stroke_width=6, stroke_fill=(90, 0, 0))
    im.convert("RGB").save(out, quality=92)
    return out


def _people(n: int) -> str:
    if n >= 1e9:
        return f"{n / 1e9:.1f}".rstrip("0").rstrip(".") + " billion"
    if n >= 1e6:
        return f"{n / 1e6:.1f}".rstrip("0").rstrip(".") + " million"
    return f"{n:,}"


def country_fact(q: dict) -> str:
    """Info affichée sous la réponse, tirée des données du pays (année des chiffres toujours affichée)."""
    from .quiz import countries

    if q.get("animal_fact"):
        return q["animal_fact"]
    c = next((x for x in countries() if x["cca2"] == q.get("answer_code")), None)
    if not c:
        return ""
    parts = []
    if q.get("type") in ("flag_capital", "capital_flag"):  # la réponse ne dit pas le pays : on le nomme
        parts.append(c["name"])
    if q.get("type") not in ("capital", "flag_capital", "capital_flag") and c.get("capital"):
        parts.append(f"Capital: {c['capital']}")
    if c.get("population"):
        parts.append(f"Population: {_people(int(c['population']))} ({c['pop_year']})")
    if q.get("type") in ("capital", "flag_capital") and c.get("area_km2"):
        parts.append(f"Area: {int(c['area_km2']):,} km²")
    if c.get("subregion") or c.get("region"):
        parts.append(c.get("subregion") or c["region"])
    return " · ".join(parts)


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
                  hooks: list[str] | None = None, label: str | None = None, avoid_recent: bool = True,
                  quizzes_out: list | None = None, secs: list[float] | None = None, facts: bool = False,
                  sources: str | None = None, tier_labels: dict | None = None,
                  reveals: list[float] | None = None, last_end: float | None = None,
                  opening: list[tuple] | None = None):
    """Construit et rend chaque manche (en parallèle). Renvoie (fichiers, chapitres, codes pays, durée)."""
    jobs, seen = [], set()
    for i, qtype in enumerate(rounds):
        tier = tiers[i] if tiers else (hard_tier_plan(sizes[i]) if renderer == "landscape" else None)
        try:  # éviter qu'un même pays soit la bonne réponse deux fois dans la vidéo
            quiz = build_quiz(qtype, sizes[i], lang, seed + i, tier=tier, exclude=seen, avoid_recent=avoid_recent)
        except (ValueError, IndexError, RuntimeError):
            quiz = build_quiz(qtype, sizes[i], lang, seed + i, tier=tier, avoid_recent=avoid_recent)
        seen.update(q.get("answer_code", "") for q in quiz["questions"])
        if quizzes_out is not None:
            quizzes_out.append(quiz)
        nm = names or [ROUND_NAME.get(q, TOPIC.get(q, TOPIC["mixed"])[0]) for q in rounds]
        name, nxt = nm[i], (nm[i + 1] if i + 1 < len(rounds) else "")
        quiz["round"] = {"i": i, "n": len(rounds), "name": name, "next": nxt,
                         "q_offset": sum(sizes[:i]), "q_total": sum(sizes)}
        if label:
            quiz["round"]["label"] = label
        if sources:
            quiz["sources"] = sources
        if facts:
            for q in quiz["questions"]:
                q["fact"] = country_fact(q)
        for q in quiz["questions"]:
            if tier_labels and q["tier"] in tier_labels:
                q["tier_label"] = tier_labels[q["tier"]]
        if opening and i == 0:
            apply_opening(quiz["questions"], opening)
        rcfg = json.loads(json.dumps(cfg))
        rcfg["render"]["energy"] = min(3, round(3 * i / max(1, len(rounds) - 1)))  # la musique monte de niveau en niveau
        if secs:  # timer propre au niveau (15/12 : plus de temps quand la question devient dure)
            rcfg["render"]["sec_per_question"] = float(secs[i])
        if reveals:  # 18/12 : réponse plus courte au niveau Easy (rétention : on arrive plus vite au difficile)
            rcfg["render"]["reveal_seconds"] = float(reveals[i])
        if last_end and i == len(rounds) - 1:  # 25/12 : conclusion assez longue pour l'écran de fin YouTube (5 s mini)
            rcfg["render"]["end_seconds"] = float(last_end)
        rd = work / f"r{i:02d}"
        rd.mkdir(exist_ok=True)
        jobs.append((quiz, hooks[i] if hooks else f"Round {i + 1}: {name}", rcfg, seed + i, rd, renderer))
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


def host_clip(theme: str, kind: str, rnd: random.Random) -> Path | None:
    """Clip de la présentatrice (assets/host/<kind>_<thème>_<n>.mp4), ou None s'il n'y en a pas pour ce thème."""
    clips = sorted((ROOT / "assets" / "host").glob(f"{kind}_{theme}_*.mp4"))
    return rnd.choice(clips) if clips else None


def _probe_stream(path: Path, kind: str, entries: str) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", kind, "-show_entries", f"stream={entries}",
                          "-of", "json", str(path)], capture_output=True, text=True, check=True).stdout
    return (json.loads(out).get("streams") or [{}])[0]


def _media_duration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return float(out.strip())


def concat(parts: list[Path], video: Path, intro: Path | None = None, intro_lu: float = 1.0,
           outro: Path | None = None) -> Path:
    """Assemble les manches (vidéo copiée) et règle le volume du quiz à -14 LUFS + limiteur.

    intro / outro : clips placés en tête / en fin (présentatrice, ouverture, écran de score). Ils sont réencodés
    aux réglages des manches (taille, i/s, base de temps, audio) pour que la concaténation reste une simple copie,
    et leur volume est réglé à `intro_lu` LU du quiz (+1 pour une voix seule, -1 pour un fond musical).
    """
    from .qc import loudness

    lst = video.parent / "list.txt"
    lst.write_text("".join(f"file '{p.resolve()}'\n" for p in parts))
    raw = video.parent / "concat.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
                    str(raw)], check=True)
    gain = -14.0 - (loudness(raw) or -14.0)
    audio = ["-af", f"volume={gain:.2f}dB,alimiter=limit=0.85:level=disabled", "-c:a", "aac", "-b:a", "192k",
             "-ar", "48000", "-ac", "2"]
    if not intro and not outro:
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-c:v", "copy", *audio,
                        "-movflags", "+faststart", str(video)], check=True)
        raw.unlink()
        return video
    quiz = video.parent / "quiz.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-c:v", "copy", *audio, str(quiz)], check=True)
    raw.unlink()
    target = min(-12.0, (loudness(quiz) or -15.0) + intro_lu)  # le limiteur laisse le quiz un peu sous -14
    v = _probe_stream(parts[0], "v:0", "width,height,r_frame_rate,time_base")
    num, den = (int(x) for x in v.get("r_frame_rate", "30/1").split("/"))
    timescale = int(v.get("time_base", "1/15360").split("/")[1])

    def fit(src: Path, dst: Path) -> Path:
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(src),
                        "-vf", f"scale={v.get('width', 1920)}:{v.get('height', 1080)}:out_range=tv,fps={num}/{den},"
                               "format=yuv420p", "-color_range", "tv",
                        "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-video_track_timescale", str(timescale),
                        "-af", f"loudnorm=I={target:.1f}:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "192k",
                        "-ar", "48000", "-ac", "2", str(dst)], check=True)
        return dst

    seq = ([fit(intro, video.parent / "intro.mp4")] if intro else []) + [quiz] + \
          ([fit(outro, video.parent / "outro_fit.mp4")] if outro else [])
    lst.write_text("".join(f"file '{p.resolve()}'\n" for p in seq))
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
                    "-movflags", "+faststart", str(video)], check=True)
    quiz.unlink()
    return video


def _encode_frames(frames: Path, out: Path, fps: int, seconds: float, cfg: dict, work: Path, seed: int,
                   energy: int = 3, voice: Path | None = None, voice_at: float = 0.15) -> None:
    """Images JPEG + son → MP4 (yuv420p plage TV, sinon le QC refuse). Son pro = fond musical seul (18/12).

    voice : phrase parlée posée à `voice_at` s sur le fond, musique baissée dessous (accroche des longues, 18/12).
    """
    if cfg["render"].get("sound") == "pro":
        import wave

        import numpy as np

        from . import audio

        a = audio.pro_bed(seconds, seed, energy)
        n = int(0.4 * audio.SR)
        a[-n:] *= np.linspace(1, 0, n, dtype=np.float32)
        if voice is not None:
            from .tts import decode

            v = decode(voice)
            v = v / (np.max(np.abs(v)) or 1.0) * 0.95
            i0 = int(voice_at * audio.SR)
            v = v[: max(0, len(a) - i0)]
            duck = np.ones_like(a)
            r = int(0.12 * audio.SR)  # la musique descend à 25 % sous la voix, fondus de 0,12 s
            lo, hi = max(0, i0 - r), min(len(a), i0 + len(v) + r)
            duck[lo:hi] = 0.25
            duck[lo:i0] = np.linspace(1, 0.25, i0 - lo, dtype=np.float32)
            duck[i0 + len(v):hi] = np.linspace(0.25, 1, hi - i0 - len(v), dtype=np.float32)
            a = a / (np.max(np.abs(a)) or 1.0) * 0.5 * duck
            a[i0:i0 + len(v)] += v
            a = np.clip(a, -1, 1)
        wav = work / f"{out.stem}.wav"
        with wave.open(str(wav), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(audio.SR)
            w.writeframes((a * 0.9 * 32767).astype("<i2").tobytes())
        a_in, mix = ["-i", str(wav)], "[1:a]anull[a]"
    else:
        sfx = ROOT / "assets" / "sfx" / "transition.mp3"
        tick = "aevalsrc='0.5*sin(2*PI*1800*t)*exp(-70*mod(t\\,0.5))':s=48000:d=%.2f" % seconds
        a_in = ["-f", "lavfi", "-i", tick] + (["-i", str(sfx)] if sfx.exists() else [])
        mix = ("[1:a]volume=0.6[t];[2:a]atrim=0:%.2f,apad[s];[t][s]amix=inputs=2:duration=first:normalize=0[a]"
               % seconds if sfx.exists() else "[1:a]volume=0.6[a]")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-framerate", str(fps), "-i", str(frames / "%04d.jpg"), *a_in,
                    "-filter_complex", mix, "-map", "0:v", "-map", "[a]", "-t", f"{seconds:.2f}",
                    "-vf", "scale=in_range=pc:out_range=tv,format=yuv420p", "-color_range", "tv",
                    "-c:v", "libx264", "-preset", "medium", "-crf", "18",
                    "-c:a", "aac", "-ar", "48000", "-ac", "2", str(out)], check=True)
    shutil.rmtree(frames, ignore_errors=True)


def make_outro(th: dict, cfg: dict, work: Path, n_total: int, seconds: float = 8.0) -> Path | None:
    """Écran final « How smart are you? » : barème du score (18/12). Pas de chiffre inventé, juste le barème."""
    from .render import fit_font, font, shadowed
    from .render169 import LW, LH, bg169

    verdict = th.get("verdict")
    if not verdict:
        return None
    fps = int(cfg["render"].get("fps", 30))
    frames = work / "outro_frames"
    frames.mkdir(exist_ok=True)
    colors = [(46, 204, 113), (241, 196, 15), (231, 76, 60), (155, 89, 182)]
    for k in range(int(seconds * fps)):
        t = k / fps
        im = bg169((255, 196, 0), t, cfg["render"].get("decor")).convert("RGBA")
        d = ImageDraw.Draw(im)
        title = th.get("outro_title", "HOW SMART ARE YOU?")
        f = fit_font(title, LW - 200, 96)
        d.text((LW / 2, 150), title, font=f, fill=(255, 255, 255), anchor="mm",
               stroke_width=6, stroke_fill=(20, 22, 40))
        d.text((LW / 2, 245), th.get("score_line", "Your score out of {n}:").format(n=n_total), font=font(52, "ExtraBold"), fill=(255, 222, 0),
               anchor="mm", stroke_width=4, stroke_fill=(20, 22, 40))
        for i, (rng, label) in enumerate(verdict):
            a = min(1.0, max(0.0, (t - 0.25 - 0.3 * i) / 0.3))
            if a <= 0:
                continue
            row = Image.new("RGBA", (1100, 128), (0, 0, 0, 0))
            rd = ImageDraw.Draw(row)
            rd.rounded_rectangle((0, 0, 1099, 127), 64, fill=(255, 255, 255, 245))
            rd.rounded_rectangle((0, 0, 330, 127), 64, fill=(*colors[i % 4], 255))
            rd.text((165, 66), rng, font=font(62, "Black"), fill=(255, 255, 255), anchor="mm")
            lab = label.replace(" 🧠", "")
            rd.text((715, 66), lab, font=fit_font(lab, 700, 70), fill=(20, 22, 40), anchor="mm")
            row = shadowed(row, radius=10, offset=6)
            if a < 1:
                row.putalpha(row.getchannel("A").point(lambda v: int(v * a)))
            # 25/12 : x 690-1560 seulement, les bords restent libres pour l'écran de fin YouTube (vidéo à gauche, abonnement à droite)
            row = row.resize((880, round(row.height * 880 / row.width)), Image.LANCZOS)
            im.alpha_composite(row, (1125 - row.width // 2, int(350 + i * 140 - 10 + 30 * (1 - a))))
        if t > 1.8:
            d.text((LW / 2, LH - 120), "Comment your score below  ·  Subscribe for the next quiz",
                   font=font(44, "ExtraBold"), fill=(255, 255, 255), anchor="mm", stroke_width=4,
                   stroke_fill=(20, 22, 40))
        im.convert("RGB").save(frames / f"{k:04d}.jpg", quality=92)
    out = work / "outro.mp4"
    _encode_frames(frames, out, fps, seconds, cfg, work, seed=11, energy=1)
    return out


def make_teaser(quiz: dict, cfg: dict, work: Path, sec: float, top_text: str, seconds: float = 3.6,
                voice: Path | None = None) -> Path | None:
    """Ouverture « cold open » (17/12, règle Nils : les 10 premières secondes doivent dire pourquoi on est là).

    Avant le niveau 1, on montre 3,6 s une énigme du dernier niveau, sans la réponse : « ONLY 1% CAN SOLVE THIS »
    en haut, « IT'S IN LEVEL 4 · CAN YOU GET THERE? » en bas, tic-tac + whoosh. Le spectateur sait tout de suite ce
    qu'il va faire et a une raison de rester jusqu'au bout (il retrouvera cette énigme au niveau 4).
    """
    from .render import Seg, fit_font, font, shadowed, wrap
    from .render169 import LW, LH, LandscapeRenderer

    qs = quiz["questions"]
    if not qs:
        return None
    if voice is not None:  # 18/12 (Nils) : voix d'accroche ElevenLabs, l'image reste le temps de la phrase
        seconds = max(seconds, _media_duration(voice) + 0.15 + 0.45)
    q_idx = len(qs) // 2
    if qs[q_idx].get("type") == "math":  # « 10³ = ? » sous « only 1% » n'est pas crédible : la multiplication la plus dure
        mult = [k for k, q in enumerate(qs) if q["visual"].get("text", "").count(" ") == 4 and "×" in q["visual"]["text"]]
        q_idx = max(mult, key=lambda k: int(qs[k]["options"][qs[k]["answer"]]), default=q_idx)
    r = LandscapeRenderer(quiz, cfg, "", [], 0.0)
    scene = qs[q_idx]["visual"]["kind"] == "scene"
    if scene:  # énigme illustrée : la question elle-même sert d'accroche
        q_idx, top_text = 0, qs[0]["prompt"]
    elif r.full_width(qs[q_idx]):  # consigne sur 2 lignes = cachée par le bandeau rouge : question à consigne courte
        q_idx = min(range(len(qs)), key=lambda k: (len(wrap(qs[k]["prompt"], LW - 300, 66)[0]), abs(k - q_idx)))
    seg = Seg("question", 0.0, sec, 3.5, q_idx)
    t_f = max(cfg["render"].get("hook_seconds", 1.8) + 0.1, sec * 0.35)
    base = r.question_frame(seg, t_f).convert("RGBA")
    # on retire l'en-tête (pastilles niveau/question) et le bas (minuteur, points) : place aux 2 bandeaux
    from .render169 import bg169

    bg = bg169(r.accent, t_f, cfg["render"].get("decor")).convert("RGBA")
    base.paste(bg.crop((0, 0, LW, 165)), (0, 0))
    # 22/12 : on n'efface que le minuteur. Avant, tout était coupé à 900 px : la réponse D (jusqu'à 958) et les
    # drapeaux du bas de « How Smart » (jusqu'à 935) étaient tranchés en deux dès la 1re seconde.
    if scene:
        base.paste(bg.crop((0, 1016, LW, LH)), (0, 1016))
    elif r.full_width(qs[q_idx]):
        base.paste(bg.crop((0, 946, LW, LH)), (0, 946))
    else:
        base.paste(bg.crop((0, 884, 1050, LH)), (0, 884))
        base.paste(bg.crop((1050, 962, LW, LH)), (1050, 962))
    lvl = (quiz.get("round") or {}).get("n", 4)

    def banner(text, fill, ink, size):
        f = fit_font(text, LW - 260, size, min_size=48)
        lay = Image.new("RGBA", (int(f.getlength(text)) + 110, size + 52), (0, 0, 0, 0))
        ld = ImageDraw.Draw(lay)
        ld.rounded_rectangle((0, 0, lay.width - 1, lay.height - 1), 34, fill=fill, outline=(255, 255, 255, 255), width=5)
        ld.text((lay.width / 2, lay.height / 2 + 2), text, font=f, fill=ink, anchor="mm")
        return shadowed(lay, radius=12, offset=6)

    top = banner(top_text, (226, 32, 40, 255), (255, 255, 255), 84)
    bottom = banner(f"IT'S IN LEVEL {lvl} · CAN YOU GET THERE?", (255, 222, 0, 255), (20, 22, 40), 44)
    fps = int(cfg["render"].get("fps", 30))
    n = int(seconds * fps)
    frames = work / "teaser_frames"
    frames.mkdir(exist_ok=True)
    for k in range(n):
        t = k / fps
        im = base.copy()
        for lay, y, t0 in ((top, 86, 0.0), (bottom, LH - 52, 0.45)):
            a = min(1.0, max(0.0, (t - t0) / 0.3))
            if a <= 0:
                continue
            sc = (0.6 + 0.4 * a) * (1 + 0.015 * math.sin(t * 7)) if lay is top else 0.85 + 0.15 * a
            L = lay.resize((max(1, int(lay.width * sc)), max(1, int(lay.height * sc))), Image.BICUBIC)
            im.alpha_composite(L, (int(LW / 2 - L.width / 2), int(y - L.height / 2)))
        im.convert("RGB").save(frames / f"{k:04d}.jpg", quality=92)
    out = work / "teaser.mp4"
    _encode_frames(frames, out, fps, seconds, cfg, work, seed=7, voice=voice)
    shutil.rmtree(frames, ignore_errors=True)
    return out


def make_lineup(quizzes: list[dict], cfg: dict, work: Path, n_total: int, each: float = 0.85,
                rules: float = 3.0) -> Path | None:
    """Ouverture du quiz voitures (01/01) : 4 belles voitures qui défilent, puis la règle des points en une image."""
    from .carquiz import POINTS
    from .render import ease_out, ease_out_back, fit_font, font, paste_center, shadowed
    from .render169 import LH, LW, _tupled, photo_backdrop, photo_fit

    qs = [q for z in quizzes for q in z["questions"]]
    show = ([q for q in qs if q.get("open")] + [q for q in qs if not q.get("open")])[:4]
    if len(show) < 4:
        return None
    ink, yellow = (16, 18, 34), (255, 214, 0)

    def plate(text, size, fill, color, max_w=LW - 220):
        f = fit_font(text, max_w, size)
        lay = Image.new("RGBA", (int(f.getlength(text)) + 110, int(size * 1.5)), (0, 0, 0, 0))
        ld = ImageDraw.Draw(lay)
        ld.rounded_rectangle((0, 0, lay.width - 1, lay.height - 1), 36, fill=(*fill, 255), outline=(255, 255, 255, 255),
                             width=5)
        ld.text((lay.width / 2, lay.height / 2 + 3), text, font=f, fill=color, anchor="mm")
        return shadowed(lay, radius=12, offset=6)

    def pic(q, h):
        return photo_fit(q["visual"]["file"], _tupled(q["visual"].get("hide")), h)

    title = plate(f"CAN YOU NAME THESE {n_total} CARS?", 96, (226, 32, 40), (255, 255, 255))
    full = [(photo_backdrop(q["visual"]["file"]).copy(), pic(q, LH).copy()) for q in show]
    small = [pic(q, 400).copy() for q in show]
    lines = [plate(f"JUST THE PHOTO = {POINTS} POINTS", 92, yellow, ink), plate("WITH 4 CHOICES = 1 POINT", 72, (255, 255, 255), ink)]
    fps = int(cfg["render"].get("fps", 30))
    frames = work / "teaser_frames"
    frames.mkdir(exist_ok=True)
    seconds = 4 * each + rules
    for k in range(int(seconds * fps)):
        t = k / fps
        if t < 4 * each:
            i = min(3, int(t / each))
            back, car = full[i]
            im = back.copy()
            x = (LW - car.width) // 2
            # la première voiture est déjà en place à l'image 0, les suivantes arrivent de la droite
            dx = 0 if i == 0 else int((1 - ease_out(min(1.0, (t - i * each) / 0.25))) * LW)
            if dx:
                prev = full[i - 1][1]
                im.paste(prev, ((LW - prev.width) // 2 - (LW - dx), (LH - prev.height) // 2))
            im.paste(car, (x + dx, (LH - car.height) // 2))
            paste_center(im, title, LW / 2, 120)
        else:
            te = t - 4 * each
            im = full[3][0].copy()
            for j, s in enumerate(small):  # 4 voitures entières aux quatre coins, la règle au centre
                paste_center(im, s, LW * (0.27, 0.73)[j % 2], (250, 830)[j // 2])
            for j, lay in enumerate(lines):
                paste_center(im, lay, LW / 2, (478, 606)[j], ease_out_back((te - 0.1 - 0.45 * j) / 0.3))
        im.convert("RGB").save(frames / f"{k:04d}.jpg", quality=92)
    out = work / "teaser.mp4"
    _encode_frames(frames, out, fps, seconds, cfg, work, seed=7)
    return out


def make_long(cfg: dict, seed: int | None = None, questions: int | None = None, preview: bool = False) -> dict:
    """Rend la compilation en 16:9 natif, puis la passe au contrôle qualité (qc.py).

    preview=True : rendu de test (pas d'écriture dans le registre), utilisé par le workflow QC des PR.
    Si le contrôle qualité échoue en production, on lève une erreur : la vidéo n'est pas publiée.
    """
    lf = cfg.get("longform", {})
    if not preview and lf.get("next"):  # vidéo spéciale validée par Nils : prend une seule fois la place de la rotation
        from . import atoz

        if lf["next"] != atoz.SLOT:
            print(f"[long] longform.next inconnu ({lf['next']}) : rotation normale")
        elif not atoz.already_tried():
            return atoz.make_production(cfg)
    seed = seed if seed is not None else int(time.time())
    rnd = random.Random(seed)
    theme = lf.get("theme") or pick_theme(rnd)
    if theme == "rotation":  # 15/12 : un thème « 100 questions » différent chaque jour
        theme = next_rotation_theme(lf.get("rotation") or ROTATION)
    th = THEMES[theme]
    n_q = int(questions or th.get("per_round") or lf.get("questions_per_round", 10))
    cfg = json.loads(json.dumps(cfg))
    cfg["render"].update(sec_per_question=float(th.get("sec") or lf.get("sec_per_question", 5.0)), loop_fade=0.0,
                         end_seconds=float(lf.get("round_end_seconds", 4.0)), hook_seconds=1.8)
    if th.get("solo"):  # 01/01 : voiture seule à l'écran avant les 4 réponses (compris dans level_sec)
        cfg["render"]["solo_seconds"] = [float(x) for x in th["solo"]]
    if "levels" in th:  # 15/12 (standards des leaders) : la réponse reste ~3,5 s au lieu de 1,3 s, avec une info
        cfg["render"]["reveal_seconds"] = float(th.get("reveal") or lf.get("reveal_seconds", 3.5))
    cfg["render"]["sound"] = lf.get("sound", "pro")  # 18/12 (Nils) : plus de bruitages gadgets dans les longues
    # 18/12 (Nils) : un vrai décor photo par sujet de quiz (assets/decor/). Règle : un décor est généré en très
    # haute qualité (ElevenLabs, Seedream) seulement quand on crée un nouveau sujet qui ne peut réutiliser aucun
    # décor existant ; les vidéos suivantes du même sujet le réutilisent automatiquement.
    if th.get("decor") and lf.get("decor", True):
        cfg["render"]["decor"] = th["decor"]
    elif "levels" in th:
        print(f"[long] thème {theme} sans décor : fond par défaut (générer un décor pour ce sujet)")
    lang = cfg["channel"]["language"]
    run_id = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + ("-preview" if preview else "-long")
    work = OUT / run_id
    work.mkdir(parents=True, exist_ok=True)

    quizzes: list[dict] = []
    if "levels" in th:  # format « niveaux » : un seul type de question, difficulté imposée par niveau
        rounds = list(th.get("qtypes") or [th["qtype"]] * len(th["levels"]))
        sizes = [n_q] * len(rounds)
        reveals, secs = th.get("level_reveal"), th.get("level_sec")
        # 18/12 (rétention, data/retention_long.csv) : sur Guess 100 Flags, 36 % des spectateurs sont partis à 30 s,
        # 52 % à 1 min et 66 % à 2 min, tous pendant le niveau Easy (25 drapeaux faciles x 8 s ≈ 3,5 min), alors que
        # 90 % des vues viennent des vidéos suggérées des leaders : ces gens veulent du défi. Easy raccourci (60 %
        # des questions, réponse 2 s), les questions retirées vont aux niveaux Hard / Impossible ; total inchangé.
        split = th.get("split") or lf.get("level_split", [0.6, 1.0, 1.2, 1.2])
        if split and len(split) == len(rounds) and n_q >= 10:  # pas sur les aperçus rapides (2 questions)
            raw = [n_q * f for f in split]
            sizes = [max(4, round(x)) for x in raw]
            sizes[-1] += n_q * len(rounds) - sum(sizes)
            er = th.get("easy_reveal", lf.get("easy_reveal", 2.0))
            base = float(cfg["render"].get("reveal_seconds", 3.5))
            reveals = [min(base, float(er))] + [base] * (len(rounds) - 1) if er else None
            cap = th.get("easy_sec_max", lf.get("easy_sec_max", 4.0))  # timer Easy plafonné (les leaders : « in 3 seconds »)
            if cap:
                secs = [float(x) for x in (th.get("level_sec") or [cfg["render"]["sec_per_question"]] * len(rounds))]
                secs[0] = min(secs[0], float(cap))
        n_total = sum(sizes)
        names = [name for name, _ in th["levels"]]
        hooks = [th["hook"].format(n=n_total)] + [f"Level {k + 1}: {nm}" for k, nm in enumerate(names)][1:]
        print(f"[long] thème {theme} : {len(rounds)} niveaux, {sizes} questions, réponse {reveals or 'standard'}")
        parts, chapters, codes, t = render_rounds(rounds, sizes, cfg, seed, lang, work,
                                                  tiers=[tr for _, tr in th["levels"]], names=names, hooks=hooks,
                                                  label="LEVEL", avoid_recent=False, quizzes_out=quizzes,
                                                  secs=secs, facts=th.get("facts", True),
                                                  sources=th.get("sources"), tier_labels=th.get("tier_labels"),
                                                  reveals=reveals, opening=th.get("opening"),
                                                  last_end=None if th.get("verdict") else lf.get("final_end_seconds", 8.0))
        # chapitres lisibles et cherchables (« Level 1 – Easy Flags (1-25) »)
        chapters = [(s0, f"Level {k + 1} – {names[k]} {ROUND_NAME[rounds[k]]} ({sum(sizes[:k]) + 1}-{sum(sizes[:k + 1])})")
                    for k, (s0, _) in enumerate(chapters)]
    else:
        rounds = plan_rounds(theme, rnd)
        print(f"[long] thème {theme} : {rounds}")
        sizes = [min(4, n_q) if q == "real_flag" else n_q for q in rounds]
        parts, chapters, codes, t = render_rounds(rounds, sizes, cfg, seed, lang, work)
        n_total = sum(sizes)
    # 15/12 (Nils) : la présentatrice Maya ouvre la vidéo quand un clip existe pour ce thème (test : un seul clip,
    # « sans voyelles », rien de plus à générer). Visage et voix synthétiques : déclarés à YouTube à l'envoi.
    intro_clip = host_clip(theme, "intro", rnd) if lf.get("host", True) else None
    teaser = None
    # 18/12 (Nils) : une phrase en anglais dite par une voix ElevenLabs (Elodie) ouvre les longues à niveaux.
    # Une seule phrase pour l'instant : « Only geniuses make it to level four. Can you? » (toutes ont 4 niveaux).
    hook_voice = ROOT / "assets" / "voice" / th.get("hook_voice", "hook_genius.mp3")
    if not lf.get("hook_voice", False) or len(th.get("levels", [])) != 4 or not hook_voice.exists():
        hook_voice = None
    if not intro_clip and "levels" in th and quizzes and lf.get("teaser", True):
        try:  # 17/12 : ouverture sur une énigme du dernier niveau (pourquoi rester), voir make_teaser
            last_sec = float((th.get("level_sec") or [th.get("sec", 5.0)])[-1])
            if th.get("solo"):
                teaser = make_lineup(quizzes, cfg, work, n_total)
            else:
                teaser = make_teaser(quizzes[-1], cfg, work, last_sec,
                                     th.get("teaser", "ONLY 1% GET THIS ONE RIGHT"), voice=hook_voice)
        except Exception as e:
            print(f"[long] ouverture ignorée : {e}")
    outro = None
    if th.get("verdict"):
        try:
            outro = make_outro(th, cfg, work, n_total * th.get("points", 1))
        except Exception as e:
            print(f"[long] écran de score ignoré : {e}")
    video = concat(parts, work / "long.mp4", intro=intro_clip or teaser,
                   intro_lu=1.0 if intro_clip or (teaser and hook_voice) else -1.0,
                   outro=outro)
    if outro:
        t += _media_duration(work / "outro_fit.mp4")
    if intro_clip or teaser:
        d = _media_duration(work / "intro.mp4")
        chapters = [(s0 + d, name) for s0, name in chapters]
        # clip présentatrice = chapitre « Intro » ; ouverture de 3,6 s = rattachée au niveau 1 (chapitre >= 10 s)
        chapters = ([(0.0, "Intro")] + chapters) if intro_clip else ([(0.0, chapters[0][1])] + chapters[1:])
        t += d
        print(f"[long] ouverture : {(intro_clip or teaser).name} ({d:.1f}s)")
    week = sum(1 for v in ledger.videos() if v.get("quiz_type") == LONG_TYPE) + 1
    sec = cfg["render"]["sec_per_question"]
    title = pick_title(th, rnd, n=n_total, s=f"{sec:g}")
    intro = (th["intro"].format(n=n_total, s=f"{sec:g}") if th.get("intro") else
             f"{n_total} geography questions in {len(rounds)} rounds: {th['what']}. "
             f"Pause the video if you need more time and comment your final score! 👇")
    if intro_clip:
        intro += "\nYour host Maya is an AI-generated presenter."
    desc = (intro + "\n\n"
            + "\n".join(f"{_ts(s)} {name}" for s, name in chapters)
            + "\n\nSubscribe for the next quiz!\n\n"
            + th.get("credits", "Data: Natural Earth (public domain), mledoze/countries (ODbL), public-domain flags.")
            + "\n\n"
            + th.get("hashtags", "#quiz #geography #trivia"))
    tags = th.get("tags") or ["geography quiz", "flag quiz", "capital cities quiz", "trivia", "quiz",
                              "general knowledge", "countries quiz", "guess the flag"]
    thumb = None
    try:
        if lf.get("thumbs_v2", True) and quizzes:
            # 18/12 (Nils : « nos miniatures ne cliquent pas ») : 3 styles par longue, A envoyée, B et C pour le
            # test A/B de Studio (docs/miniatures.md). Si aucun style ne convient, on retombe sur l'ancien.
            from .thumbs import make_variants

            try:
                thumb = make_variants(theme, th, quizzes, n_total, work)[0]
            except Exception as e:
                print(f"[long] miniatures v2 ignorées : {e}")
        if thumb is None and th.get("hero") and quizzes:
            # grille « intrus » : on montre un niveau 2 (le niveau 1 est trop évident pour donner envie de cliquer)
            lvl = th.get("thumb_level", 1 if th.get("qtype") == "odd_char" else 0)
            src = quizzes[min(lvl, len(quizzes) - 1)]
            thumb = _thumbnail_hero(src["questions"], list(th["hero"]), work / "thumb.jpg")
        elif thumb is None and th.get("thumb"):
            thumb = _thumbnail_grid([c for c in codes if c], [x.format(n=n_total) for x in th["thumb"]],
                                    work / "thumb.jpg")
        elif thumb is None:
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
    return {**row, "path": Path(video), "thumb": thumb, "qc": rep, "meta": meta,
            "synthetic": bool(intro_clip or (teaser and hook_voice))}
