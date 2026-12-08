"""CLI : python -m shortfarm {make,publish,stats,report}"""
from __future__ import annotations

import argparse

from . import strategy
from .config import load_config


def main() -> None:
    p = argparse.ArgumentParser(prog="shortfarm")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("make", "publish"):
        s = sub.add_parser(name, help="fabriquer un Short" + (" et le publier" if name == "publish" else ""))
        s.add_argument("--type", dest="quiz_type")
        s.add_argument("--questions", dest="n_questions", type=int)
        s.add_argument("--seconds", dest="sec_per_question", type=float)
        s.add_argument("--hook", dest="hook_style")
        s.add_argument("--seed", type=int)
        s.add_argument("--count", type=int, default=1)
        s.add_argument("--config")
    st = sub.add_parser("stats", help="récupérer les statistiques YouTube")
    st.add_argument("--config")
    rp = sub.add_parser("report", help="résumé des performances par variable")
    rp.add_argument("--config")
    a = p.parse_args()
    cfg = load_config(a.config)

    if a.cmd in ("make", "publish"):
        from .pipeline import make_short

        ov = {k: getattr(a, k) for k in ("quiz_type", "n_questions", "sec_per_question", "hook_style")}
        for i in range(a.count):
            short = make_short(cfg, ov, None if a.seed is None else a.seed + i)
            if a.cmd == "publish":
                from .youtube import upload

                upload(short, cfg)
    elif a.cmd == "stats":
        from .youtube import fetch_stats

        fetch_stats()
        print(strategy.report(cfg))
    elif a.cmd == "report":
        print(strategy.report(cfg))


if __name__ == "__main__":
    main()
