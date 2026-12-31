"""15/12 puis 31/12 : Shorts à 2/jour, rotation des thèmes de la longue, quiz « sans voyelles »."""
import random
from datetime import datetime, timezone
from unittest import mock

from shortfarm import cadence, longform
from shortfarm.config import load_config
from shortfarm.quiz import build_quiz


def at(h, m=0, d=15):
    return datetime(2026, 12, d, h, m, tzinfo=timezone.utc)


def test_two_shorts_per_day_from_config():
    """31/12 : 2 Shorts/jour, à 8 h et 20 h UTC ; la longue ne compte pas."""
    cfg = load_config()
    rows = [{"published_at": at(8, 5).isoformat(), "quiz_type": "flag"},
            {"published_at": at(11, 10).isoformat(), "quiz_type": "long"}]
    published = []
    for h in range(9, 9 + 48):   # deux jours, une vérification par heure
        t = at(h % 24, 20, d=15 + h // 24)
        with mock.patch.object(cadence.ledger, "videos", return_value=rows):
            if cadence.shorts_allowed(cfg, t)[0]:
                published.append(t)
                rows.append({"published_at": t.isoformat(), "quiz_type": "flag"})
    assert [(t.day, t.hour) for t in published] == [(15, 20), (16, 8), (16, 20), (17, 8)]


def test_switch_from_four_to_two_shorts():
    """Jour du passage : 3 Shorts déjà sortis (2, 8, 14 h UTC), celui de 20 h saute, reprise le lendemain à 8 h."""
    cfg = load_config()
    rows = [{"published_at": at(h, 5).isoformat(), "quiz_type": "flag"} for h in (2, 8, 14)]
    with mock.patch.object(cadence.ledger, "videos", return_value=rows):
        assert not cadence.shorts_allowed(cfg, at(20, 20))[0]
        assert cadence.shorts_allowed(cfg, at(8, 20, d=16))[0]


def long_row(theme, title="t"):
    return {"quiz_type": "long", "published_at": "2026-12-14T14:00:00+00:00", "hook_style": f"theme:{theme}",
            "title": title}


def test_rotation_follows_last_theme():
    rot = ["flags100", "novowels100", "capitals100"]
    with mock.patch.object(longform.ledger, "videos", return_value=[long_row("ultimate")]):
        assert longform.next_rotation_theme(rot) == "flags100"
    with mock.patch.object(longform.ledger, "videos", return_value=[long_row("flags100")]):
        assert longform.next_rotation_theme(rot) == "novowels100"
    with mock.patch.object(longform.ledger, "videos", return_value=[long_row("capitals100")]):
        assert longform.next_rotation_theme(rot) == "flags100"


def test_title_never_repeats_previous():
    th = longform.THEMES["flags100"]
    first = th["titles"][0].format(n=100, s="5")
    with mock.patch.object(longform.ledger, "videos", return_value=[long_row("flags100", first)]):
        for k in range(10):
            assert longform.pick_title(th, random.Random(k), n=100, s="5") != first


def test_no_vowels_quiz():
    with mock.patch("shortfarm.quiz.ledger.videos", return_value=[]):
        quiz = build_quiz("no_vowels", 25, "en", 3, tier="easy", avoid_recent=False)
    for q in quiz["questions"]:
        text = q["visual"]["text"]
        assert not set(text) & set("AEIOU")
        assert q["options"][q["answer"]].upper().replace(" ", "") == q["visual"]["full"].replace(" ", "")


def test_long_due_even_without_short_slot():
    """15/12 : créneau Short sauté (3/2 sur 24 h) -> le ticker lance quand même la longue du jour."""
    cfg = load_config()
    cfg["longform"].pop("weekdays", None)  # les jours fixes ont leur propre test (test_cadence.py)
    rows = [{"published_at": at(8, 10).isoformat(), "quiz_type": "flag"},
            {"published_at": at(3, 10).isoformat(), "quiz_type": "flag"},
            {"published_at": at(2, 0).isoformat(), "quiz_type": "flag"},
            {"published_at": at(1, 0).isoformat(), "quiz_type": "flag"},
            {"published_at": at(3, 15, d=14).isoformat(), "quiz_type": "long"}]
    with mock.patch.object(cadence.ledger, "videos", return_value=rows), \
            mock.patch.object(cadence, "tiktok_long_due", return_value=False):
        assert not cadence.shorts_allowed(cfg, at(20, 0))[0]
        ok, why = cadence.allowed_now(cfg, at(20, 0))
        assert ok and "longue" in why
        assert not cadence.allowed_now(cfg, at(2, 0, d=15))[0]  # longue d'hier il y a < 23 h


def test_long_qc_failed_waits_6h():
    """Longue refusée par le QC : pas de nouveau rendu avant 6 h (sinon un rendu toutes les 20 min)."""
    cfg = load_config()
    cfg["longform"].pop("weekdays", None)  # les jours fixes ont leur propre test (test_cadence.py)
    rows = [{"published_at": at(3, 15, d=13).isoformat(), "quiz_type": "long"},
            {"created_at": at(18, 0).isoformat(), "status": "qc_failed", "quiz_type": "long"}]
    with mock.patch.object(cadence.ledger, "videos", return_value=rows):
        assert not cadence.long_due(cfg, at(20, 0))
        assert cadence.long_due(cfg, at(0, 30, d=16))


def test_shorts_cap_window_20h():
    """Short de 20 h publié en retard la veille (22 h 50) : le créneau de 20 h du lendemain reste servi."""
    cfg = load_config()
    rows = [{"published_at": at(22, 50, d=14).isoformat(), "quiz_type": "flag"},
            {"published_at": at(8, 30).isoformat(), "quiz_type": "flag"}]
    with mock.patch.object(cadence.ledger, "videos", return_value=rows):
        assert cadence.shorts_allowed(cfg, at(20, 10))[0]


def test_host_intro_only_for_themes_with_a_clip():
    import random

    from shortfarm import longform

    rnd = random.Random(1)
    clip = longform.host_clip("novowels100", "intro", rnd)
    assert clip is not None and clip.exists()
    assert longform.host_clip("flags100", "intro", rnd) is None


def test_math_answers_are_exact_and_options_unique():
    import random

    from shortfarm.quiz import make_question

    rnd = random.Random(7)
    for tier in ("easy", "medium", "hard", "impossible"):
        for _ in range(200):
            q = make_question("math", tier, rnd, set(), "en")
            expr = q["visual"]["text"].removesuffix(" = ?")
            py = (expr.replace("×", "*").replace("÷", "//").replace("−", "-").replace("²", "**2")
                  .replace("³", "**3"))
            if "% of " in py:
                p, n = py.split("% of ")
                val = int(p) * int(n) / 100
            elif py.startswith("√"):
                val = int(py[1:]) ** 0.5
            else:
                val = eval(py)  # noqa: S307 - expression générée par le code, chiffres et opérateurs seulement
            ans = q["options"][q["answer"]]
            assert float(ans) == val, (expr, ans)
            assert len(set(q["options"])) == 4 and all(int(o) > 0 for o in q["options"])


def test_country_fact_shows_data_year():
    from shortfarm.longform import country_fact

    fact = country_fact({"type": "flag", "answer_code": "FR"})
    assert "Capital: Paris" in fact and "Population:" in fact and "(20" in fact


def test_odd_grid_has_exactly_one_odd_character():
    import random

    from shortfarm.quiz import make_question

    rnd = random.Random(3)
    for tier in ("easy", "medium", "hard", "impossible"):
        for _ in range(100):
            v = make_question("odd_char", tier, rnd, set(), "en")["visual"]
            assert v["common"] != v["odd"]
            assert 0 <= v["r"] < v["rows"] and 0 <= v["c"] < v["cols"]
            assert {v["common"], v["odd"]} != {"I", "l"}


def test_hook_design_alternates():
    """17/12 : A/B de l'accroche en alternance stricte (classic / punch)."""
    from shortfarm import strategy

    cfg = load_config()
    cfg["strategy"]["hook_designs"] = ["classic", "punch"]  # le test est clos (29/12), on vérifie le mécanisme
    base = [{"quiz_type": "flag", "published_at": "2026-12-16T14:00:00+00:00"}]
    with mock.patch.object(strategy.ledger, "videos", return_value=base), \
            mock.patch.object(strategy, "scored_videos", return_value=[]):
        assert strategy.choose(cfg, 1)["hook_design"] == "punch"  # 1re vidéo du test = nouvelle version
    rows = base + [{"quiz_type": "capital", "hook_design": "punch"}, {"quiz_type": "long"}]
    with mock.patch.object(strategy.ledger, "videos", return_value=rows), \
            mock.patch.object(strategy, "scored_videos", return_value=[]):
        assert strategy.choose(cfg, 2)["hook_design"] == "classic"


def test_hook_design_after_ab_is_punch():
    """29/12 : bilan A/B -> punch pour tous les Shorts."""
    from shortfarm import strategy

    cfg = load_config()
    rows = [{"quiz_type": "capital", "hook_design": "punch"}]
    with mock.patch.object(strategy.ledger, "videos", return_value=rows), \
            mock.patch.object(strategy, "scored_videos", return_value=[]):
        assert strategy.choose(cfg, 1)["hook_design"] == "punch"


def test_punch_hooks_are_short():
    from shortfarm.metadata import HOOKS_PUNCH, make_hook

    for style in HOOKS_PUNCH:
        for seed in range(20):
            h = make_hook(style, 5, 3.0, random.Random(seed), design="punch")
            assert len(h.split()) <= 6 and len(h) <= 20, h


def test_smart80_question_types():
    import random

    from shortfarm.quiz import _giveaway, countries, make_question

    rnd = random.Random(3)
    q = make_question("flag_capital", "hard", rnd, set(), "en")
    assert q["visual"]["kind"] == "flag" and q["options"][q["answer"]]
    c = next(x for x in countries() if x["cca2"] == q["answer_code"])
    assert q["options"][q["answer"]] == c["capital"] and not _giveaway(c)
    q = make_question("capital_flag", "impossible", rnd, set(), "en")
    v = q["visual"]
    assert v["kind"] == "grid" and v["hide"] and len(set(v["codes"])) == 4
    assert v["codes"][q["answer"]] == q["answer_code"]


def test_animal_questions():
    """animals100 : 25 animaux par niveau avec photo et crédit, 4 réponses distinctes, la bonne dedans."""
    from shortfarm.animals import available
    from shortfarm.quiz import build_quiz

    zoo = available()
    for tier in ("easy", "medium", "hard", "impossible"):
        assert sum(a["tier"] == tier for a in zoo) >= 25
        quiz = build_quiz("animal", 25, "en", 7, tier=tier, avoid_recent=False)
        names = [q["options"][q["answer"]] for q in quiz["questions"]]
        assert len(set(names)) == 25
        for q in quiz["questions"]:
            assert len(set(q["options"])) == 4 and q["visual"]["credit"].startswith("Photo:")


def test_logo_questions():
    """logos100 : les 100 logos choisis (symboles sans nom) suffisent pour 15/25/30/30, 4 réponses distinctes."""
    from shortfarm.logos import available
    from shortfarm.quiz import build_quiz

    brands = available()
    assert len(brands) >= 100
    seen: set = set()
    for tier, n in (("easy", 15), ("medium", 25), ("hard", 30), ("impossible", 30)):
        quiz = build_quiz("logo", n, "en", 3, tier=tier, exclude=seen, avoid_recent=False)
        codes = [q["answer_code"] for q in quiz["questions"]]
        assert len(set(codes)) == n and not set(codes) & seen
        seen.update(codes)
        for q in quiz["questions"]:
            assert len(set(q["options"])) == 4 and q["visual"]["kind"] == "logo" and q["animal_fact"]


def test_logo_snap_keeps_whole_symbol():
    from PIL import Image, ImageDraw

    from shortfarm.logos import _snap

    im = Image.new("RGBA", (400, 100), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, 99, 99), fill="black")     # symbole, jusqu'à x=99
    d.rectangle((130, 0, 399, 99), fill="black")  # nom écrit
    assert _snap(im, [0, 0, 0.22, 1])[2] == 100   # fraction trop courte (88) : repoussée au vide
    assert _snap(im, [0, 0, 0.27, 1])[2] == 108   # déjà dans le vide : inchangée


def test_animals_skip_farm_and_have_facts():
    from shortfarm.animals import TOO_EASY, available, fun_fact
    from shortfarm.quiz import build_quiz

    quiz = build_quiz("animal", 15, "en", 3, tier="easy", avoid_recent=False)
    assert not {q["options"][q["answer"]] for q in quiz["questions"]} & TOO_EASY
    assert all(" · " not in fun_fact(a) for a in available())
