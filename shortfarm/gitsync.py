"""Synchronisation du registre avec origin/main pendant un run GitHub Actions.

Pourquoi (22/12) : un run de publish.yml mis en file d'attente par `concurrency` démarre sur le
commit qui l'a déclenché, pas sur le main du moment. Il ne voyait donc pas ce que le run précédent
venait de publier (vidéo longue publiée en double). Et un conflit sur videos.csv à l'étape
« Commit ledger » faisait perdre une vidéo déjà en ligne.

- pull_latest() : au début de `publish`, on se met sur le dernier main avant toute décision.
- push_ledger() : juste après chaque envoi YouTube, on commite et pousse le registre ; un conflit
  sur videos.csv est résolu ligne à ligne par run_id (aucune ligne perdue).
Hors GitHub Actions (tests, rendu local), ces fonctions ne font rien.
"""
from __future__ import annotations

import csv
import io
import os
import subprocess
import time

from .config import ROOT

LEDGER_FILES = ["data/videos.csv", "data/stats.csv", "data/tiktok.csv"]
BOT = ["-c", "user.name=shortfarm-bot", "-c", "user.email=shortfarm-bot@users.noreply.github.com"]


def enabled() -> bool:
    return os.environ.get("GITHUB_ACTIONS") == "true"


def _git(*args: str, check: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *BOT, *args], cwd=ROOT, capture_output=True, text=True, check=check)


def pull_latest() -> None:
    if not enabled():
        return
    r = _git("pull", "-q", "--rebase", "--autostash", "origin", "main")
    if r.returncode != 0:
        _git("rebase", "--abort")
        print(f"[git] mise à jour depuis main impossible : {r.stderr.strip()[:300]}")
    else:
        print("[git] registre à jour avec origin/main")


def merge_videos(upstream: str, mine: str, base: str = "") -> str:
    """Fusion à 3 voies de videos.csv par run_id : lignes d'upstream + mes changements par rapport à la base."""
    from .ledger import VIDEO_FIELDS

    up = list(csv.DictReader(io.StringIO(upstream)))
    my = list(csv.DictReader(io.StringIO(mine)))
    bs = {r["run_id"]: r for r in csv.DictReader(io.StringIO(base))} if base else {}
    idx = {r["run_id"]: r for r in up}
    for r in my:
        b = bs.get(r["run_id"], {})
        changed = {k: v for k, v in r.items() if k and v not in (None, "") and b.get(k) != v}
        if r["run_id"] in idx:
            idx[r["run_id"]].update(changed)
        else:
            up.append(r)
            idx[r["run_id"]] = r
    fields = list(dict.fromkeys(VIDEO_FIELDS + [k for r in up for k in r if k]))
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=fields, extrasaction="ignore", lineterminator="\r\n")
    w.writeheader()
    w.writerows(up)
    return out.getvalue()


def _resolve_conflicts() -> bool:
    files = _git("diff", "--name-only", "--diff-filter=U").stdout.split()
    for f in files:
        if f == "data/videos.csv":
            # pendant un rebase : :2 = main distant (+ déjà rejoué), :3 = mon commit
            up, mine, base = (_git("show", f":{k}:{f}").stdout for k in (2, 3, 1))
            (ROOT / f).write_text(merge_videos(up, mine, base), encoding="utf-8", newline="")
        else:  # fichiers en ajout seul : on garde les lignes des deux côtés
            up, mine = _git("show", f":2:{f}").stdout, _git("show", f":3:{f}").stdout
            seen = set(up.splitlines())
            extra = [ln for ln in mine.splitlines() if ln not in seen]
            (ROOT / f).write_text(up.rstrip("\n") + "\n" + "".join(x + "\n" for x in extra), encoding="utf-8")
        _git("add", f)
    r = subprocess.run(["git", *BOT, "-c", "core.editor=true", "rebase", "--continue"], cwd=ROOT,
                       capture_output=True, text=True)
    if r.returncode != 0:
        print(f"[git] rebase --continue : {(r.stdout + r.stderr).strip()[:300]}")
    return r.returncode == 0


def _rebasing() -> bool:
    gd = _git("rev-parse", "--git-dir").stdout.strip()
    return any((ROOT / gd / d).exists() for d in ("rebase-merge", "rebase-apply"))


def push_ledger(message: str) -> bool:
    if not enabled():
        return False
    _git("add", *[f for f in LEDGER_FILES if (ROOT / f).exists()])
    if _git("diff", "--cached", "--quiet").returncode != 0:
        _git("commit", "-q", "-m", message)
    for attempt in range(6):
        r = _git("pull", "-q", "--rebase", "--autostash", "origin", "main")
        if r.returncode != 0:
            for _ in range(5):  # un conflit par commit rejoué au plus
                if not _resolve_conflicts():
                    if not _git("diff", "--name-only", "--diff-filter=U").stdout.strip():
                        break
                else:
                    break
            if _rebasing():
                _git("rebase", "--abort")
                print(f"[git] rebase impossible (essai {attempt + 1}) : {r.stderr.strip()[:300]}")
                time.sleep(5 + 5 * attempt)
                continue
        if _git("push", "-q", "origin", "HEAD:main").returncode == 0:
            print(f"[git] registre poussé : {message}")
            return True
        time.sleep(5 + 5 * attempt)
    print("[git] ÉCHEC : registre non poussé (l'étape Commit ledger réessaiera)")
    return False
