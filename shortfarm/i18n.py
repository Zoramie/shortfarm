"""Textes affichés et lus. Ajouter une langue = ajouter un bloc ici + `channel.language` dans la config."""
from __future__ import annotations

STRINGS = {
    "en": {
        "q_animal": "Guess the animal!", "q_cars": "Name this {}s car!", "q_set": "What is this?", "q_set_cars70": "Name this car!", "q_set_cars60": "Name this car!", "q_set_cars50": "Name this car!", "q_set_cars80": "Name this car!", "q_set_tools": "Name this tool!", "q_logo": "Guess the logo!", "q_flag": "Guess the country!", "q_flag_voice": "Which country is this flag?",
        "q_shape": "Guess the country by its shape!", "q_shape_voice": "Which country has this shape?",
        "q_zoom": "Zoomed flag: which country?", "q_zoom_voice": "Can you guess this zoomed flag?",
        "q_capital": "What is the capital of {}?", "q_flag_capital": "What is the capital of this country?",
        "q_capital_flag": "{} is the capital of which country?", "q_capital_voice": "What is the capital of {}?",
        "q_more_people": "Which has MORE people?", "q_bigger": "Which country is BIGGER?",
        "q_odd": "Which one is NOT in {}?",
        "q_missing": "Guess the country by the missing letters!", "q_first2": "Which country starts like this?",
        "q_novowels": "Guess the country without vowels!",
        "q_math": "Solve it!",
        "q_odd": "Find the odd one out!",
        "next_part": "PART {} TOMORROW – FOLLOW!",
        "q_real": "Which is the REAL flag of {}?", "opt_ab": ("A", "B"), "fake": "FAKE", "real": "REAL",
        "follow": "FOLLOW for a new quiz every day!",
        "a_country": "It's {}!", "a_plain": "{}!", "a_odd": "{} is in {}!",
        "region_Europe": "Europe", "region_Africa": "Africa", "region_Asia": "Asia",
        "region_Americas": "the Americas", "region_Oceania": "Oceania", "region_Antarctic": "Antarctica",
        "tier_easy": "EASY", "tier_medium": "MEDIUM", "tier_hard": "HARD", "tier_impossible": "IMPOSSIBLE",
        "question_n": "QUESTION {}/{}",
        "end_1": "How many did you get?", "end_2": "Comment your score!",
        "src_pop": "Population: Natural Earth estimates (2019)", "src_area": "Area: mledoze/countries",
        "sources": "Data: Natural Earth · mledoze/countries · public-domain flags",
    },
    "fr": {
        "q_animal": "Devine l'animal !", "q_cars": "Quelle est cette voiture ?", "q_set": "Qu'est-ce que c'est ?", "q_set_cars70": "Quelle est cette voiture ?", "q_set_cars60": "Quelle est cette voiture ?", "q_set_cars50": "Quelle est cette voiture ?", "q_set_cars80": "Quelle est cette voiture ?", "q_set_tools": "Quel est cet outil ?", "q_logo": "Devine le logo !", "q_flag": "Devine le pays !", "q_flag_voice": "Quel pays a ce drapeau ?",
        "q_shape": "Devine le pays par sa forme !", "q_shape_voice": "Quel pays a cette forme ?",
        "q_zoom": "Drapeau zoomé : quel pays ?", "q_zoom_voice": "Devine ce drapeau zoomé !",
        "q_capital": "Quelle est la capitale : {} ?", "q_flag_capital": "Quelle est la capitale de ce pays ?",
        "q_capital_flag": "{} est la capitale de quel pays ?", "q_capital_voice": "Quelle est la capitale de ce pays : {} ?",
        "q_more_people": "Lequel a le PLUS d'habitants ?", "q_bigger": "Lequel est le PLUS GRAND ?",
        "q_odd": "Lequel n'est PAS en {} ?",
        "q_missing": "Devine le pays, il manque des lettres !", "q_first2": "Quel pays commence comme ça ?",
        "q_novowels": "Devine le pays sans les voyelles !",
        "q_math": "Calcule !",
        "q_odd": "Trouve l'intrus !",
        "next_part": "PARTIE {} DEMAIN – ABONNE-TOI !",
        "q_real": "Quel est le VRAI drapeau : {} ?", "opt_ab": ("A", "B"), "fake": "FAUX", "real": "VRAI",
        "follow": "ABONNE-TOI : un nouveau quiz chaque jour !",
        "a_country": "C'est {} !", "a_plain": "{} !", "a_odd": "{} est en {} !",
        "region_Europe": "Europe", "region_Africa": "Afrique", "region_Asia": "Asie",
        "region_Americas": "Amérique", "region_Oceania": "Océanie", "region_Antarctic": "Antarctique",
        "tier_easy": "FACILE", "tier_medium": "MOYEN", "tier_hard": "DIFFICILE", "tier_impossible": "IMPOSSIBLE",
        "question_n": "QUESTION {}/{}",
        "end_1": "Combien as-tu eu ?", "end_2": "Mets ton score en commentaire !",
        "src_pop": "Population : estimations Natural Earth (2019)", "src_area": "Superficie : mledoze/countries",
        "sources": "Données : Natural Earth · mledoze/countries · drapeaux domaine public",
    },
}

LANG_KEY = {"fr": "fra", "es": "spa", "pt": "por", "de": "deu"}


def T(lang: str) -> dict:
    return STRINGS.get(lang, STRINGS["en"])


def country_name(c: dict, lang: str) -> str:
    k = LANG_KEY.get(lang)
    return c.get("names", {}).get(k, c["name"]) if k else c["name"]
