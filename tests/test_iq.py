"""Énigmes de logique (iq.py) : la réponse est recomptée par une autre méthode que celle du générateur."""
import itertools

from shortfarm.iq import PIECES, PLAN, iq_img, opt_img, turn
from shortfarm.quiz import build_quiz


def recount(v: dict) -> int | None:
    if v["what"] == "cubes":
        return sum(1 for col in v["h"] for top in col for _ in range(top))
    if v["what"] == "squares":  # tous les couples de coins opposés d'un carré
        n = v["n"]
        return sum(1 for x, y, k in itertools.product(range(n), range(n), range(1, n + 1)) if x + k <= n and y + k <= n)
    if v["what"] == "triangles":  # 3 droites parmi rayons (même sommet) et bases (parallèles) : 2 rayons + 1 base
        lines = [("ray", i) for i in range(v["rays"])] + [("row", j) for j in range(v["rows"])]
        return sum(1 for t in itertools.combinations(lines, 3) if [k for k, _ in t].count("ray") == 2)
    if v["what"] == "equation":
        val = lambda ids, ops: eval("".join(str(v["vals"][i]) + (o.replace("×", "*") if o else "")  # noqa: E731, S307
                                            for i, o in itertools.zip_longest(ids, ops)))
        for ids, ops, res in v["lines"]:
            assert val(ids, ops) == res
        return val(*v["last"])
    return None


def quizzes(seeds=range(12)):
    for seed, tier in itertools.product(seeds, PLAN):
        yield tier, build_quiz("iq", 6, "en", seed, tier=tier, avoid_recent=False)["questions"]


def test_answers_are_right_and_unique():
    for tier, qs in quizzes():
        assert [q["iq_kind"] for q in qs] == PLAN[tier]
        for q in qs:
            v = q["visual"]
            assert len(q["options"]) == 4 and q["fact"]
            if v.get("tiles"):
                assert len({str(t) for t in v["tiles"]}) == 4
            else:
                assert len(set(q["options"])) == 4 and all(int(o) > 0 for o in q["options"])
            n = recount(v)
            if n is not None:
                assert q["options"][q["answer"]] == str(n), q


def test_mirror_piece_is_the_only_one_not_a_rotation():
    for p in PIECES:  # pièce chirale : son reflet n'est jamais une de ses rotations
        assert not {tuple(turn(p, k)) for k in range(4)} & {tuple(turn(p, k, True)) for k in range(4)}
    for _, qs in quizzes(range(6)):
        for q in (q for q in qs if q["iq_kind"] == "mirror"):
            rots = [sorted(map(list, turn(q["visual"]["piece"]["cells"], k))) for k in range(4)]
            assert [sorted(t["cells"]) not in rots for t in q["visual"]["tiles"]].index(True) == q["answer"]
            assert sum(sorted(t["cells"]) not in rots for t in q["visual"]["tiles"]) == 1


def test_drawings_render():
    for _, qs in quizzes(range(1)):
        for q in qs:
            assert iq_img(q["visual"]).size == (900, 620)
            for t in q["visual"].get("tiles", []):
                assert opt_img(t, 372, 268).size == (372, 268)
