"""CLI : python -m shortfarm {make,publish,stats,report,export,long-preview}"""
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
        s.add_argument("--design", dest="hook_design", choices=["classic", "punch"], help="accroche (A/B du 17/12)")
        s.add_argument("--seed", type=int)
        s.add_argument("--count", type=int, default=1)
        s.add_argument("--config")
        s.add_argument("--respect-cadence", action="store_true",
                       help="ne publie que si le quota du jour (cadence.ramp) n'est pas atteint")
    st = sub.add_parser("stats", help="récupérer les statistiques YouTube")
    st.add_argument("--config")
    rp = sub.add_parser("report", help="résumé des performances par variable")
    rp.add_argument("--config")
    ex = sub.add_parser("export", help="table de performance (1 ligne par Short) en CSV")
    ex.add_argument("--config")
    ex.add_argument("--out", help="fichier de sortie (défaut : stdout)")
    lp = sub.add_parser("long-preview", help="rendu de test de la compilation longue + contrôle qualité")
    lp.add_argument("--questions", type=int, default=2, help="questions par manche (défaut 2 = rendu rapide)")
    lp.add_argument("--seed", type=int, default=12345)
    lp.add_argument("--theme", help="forcer un thème (flags100, novowels100, capitals100…) ; défaut = config")
    lp.add_argument("--config")
    tp = sub.add_parser("tiktok-long", help="fabriquer une vidéo longue TikTok (verticale, > 1 min) + QC")
    tp.add_argument("--seed", type=int)
    tp.add_argument("--preview", action="store_true", help="rendu de test (registre non modifié)")
    tp.add_argument("--config")
    a = p.parse_args()
    cfg = load_config(a.config)

    if a.cmd in ("make", "publish"):
        from .pipeline import make_short

        if a.cmd == "publish":  # run mis en file d'attente = ancien commit : on relit le dernier registre
            from . import gitsync

            gitsync.pull_latest()

        if a.cmd == "publish" and a.respect_cadence:
            from .cadence import allowed_now

            ok, why = allowed_now(cfg)
            print(f"[cadence] {why}")
            if not ok:
                return
        if a.cmd == "publish" and a.quiz_type == "long":
            # publication immédiate de la longue du jour (dispatch de publish.yml avec quiz_type=long) :
            # pas de Short en plus (quota API), le QC reste bloquant
            from . import longform
            from .youtube import upload

            upload(longform.make_long(cfg), cfg)
            return
        ov = {k: getattr(a, k) for k in ("quiz_type", "n_questions", "sec_per_question", "hook_style", "hook_design")}
        count = a.count
        if a.cmd == "publish" and not a.quiz_type:
            # le run peut venir du ticker pour la longue / le TikTok long seulement : pas de Short hors créneau
            from .cadence import shorts_allowed

            ok_short, why = shorts_allowed(cfg)
            if not ok_short:
                print(f"[cadence] pas de Short sur ce run : {why}")
                count = 0
        for i in range(count):
            short = make_short(cfg, ov, None if a.seed is None else a.seed + i)
            if a.cmd == "publish":
                from .youtube import upload
                from . import buffer

                short["youtube_id"] = upload(short, cfg) or ""
                buffer.post(short, cfg)  # republication TikTok via Buffer (si BUFFER_API_KEY)
        if a.cmd == "publish":  # le ticker lance publish sans --respect-cadence : on vérifie ici
            from . import longform

            if longform.due(cfg):
                from .youtube import upload

                try:
                    upload(longform.make_long(cfg), cfg)
                except Exception as e:  # la compilation est un bonus : ne casse jamais le run
                    print(f"[long] échec : {e}")
            from . import tiktok

            if tiktok.due(cfg):  # 1 TikTok long (> 1 min) par jour, via Buffer
                from . import buffer

                try:
                    buffer.post(tiktok.make_tiktok_long(cfg), cfg)
                except Exception as e:  # bonus : ne casse jamais le run
                    print(f"[tiktok-long] échec : {e}")
    elif a.cmd == "stats":
        from .youtube import fetch_stats

        fetch_stats()
        print(strategy.report(cfg))
    elif a.cmd == "export":
        from .export import to_csv

        txt = to_csv()
        if a.out:
            open(a.out, "w", encoding="utf-8").write(txt)
        else:
            print(txt, end="")
    elif a.cmd == "long-preview":
        import sys

        from .longform import make_long

        if a.theme:
            cfg["longform"]["theme"] = a.theme
        res = make_long(cfg, seed=a.seed, questions=a.questions, preview=True)
        print(f"[long-preview] {res['path']}")
        sys.exit(0 if res["qc"]["ok"] else 1)
    elif a.cmd == "tiktok-long":
        import sys

        from .tiktok import make_tiktok_long

        res = make_tiktok_long(cfg, seed=a.seed, preview=a.preview)
        print(f"[tiktok-long] {res['path']}\n{res['caption']}")
        sys.exit(0 if res["qc"]["ok"] else 1)
    elif a.cmd == "report":
        print(strategy.report(cfg))


if __name__ == "__main__":
    main()
