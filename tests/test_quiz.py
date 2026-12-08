from shortfarm.quiz import QUIZ_TYPES, build_quiz, tier_plan


def test_every_type_builds_valid_questions():
    for t in QUIZ_TYPES:
        for seed in range(5):
            quiz = build_quiz(t, 8, "en", seed)
            assert len(quiz["questions"]) == 8
            for q in quiz["questions"]:
                assert 0 <= q["answer"] < len(q["options"])
                assert len(set(q["options"])) == len(q["options"]), q


def test_difficulty_increases_and_ends_impossible():
    plan = tier_plan(8)
    assert plan[0] == "easy" and plan[-1] == "impossible"


def test_no_repeated_answer_within_a_video():
    quiz = build_quiz("flag", 10, "en", 3)
    answers = [q["answer_code"] for q in quiz["questions"]]
    assert len(answers) == len(set(answers))


def test_french_strings():
    quiz = build_quiz("capital", 6, "fr", 1)
    assert "capitale" in quiz["questions"][0]["prompt"].lower()
