"""Retire la déclaration « contenu modifié ou synthétique » de vidéos déjà publiées (18/12, demande de Nils).

La seule partie générée de ces longues est une phrase d'accroche lue par une voix de synthèse générique (pas la voix
d'une personne réelle, pas de scène réaliste) : elle n'entre pas dans les cas où YouTube exige la déclaration.
Usage : python -m shortfarm.synthetic_off ID1 ID2 ...  (lancé par .github/workflows/video-fix.yml)
"""
from __future__ import annotations

import sys

from .youtube import credentials


def main(ids: list[str]) -> None:
    from googleapiclient.discovery import build

    yt = build("youtube", "v3", credentials=credentials(), cache_discovery=False)
    for it in yt.videos().list(part="status", id=",".join(ids)).execute().get("items", []):
        st = it["status"]
        keep = {k: st[k] for k in ("privacyStatus", "embeddable", "license", "publicStatsViewable",
                                   "selfDeclaredMadeForKids", "publishAt") if k in st}
        keep["containsSyntheticMedia"] = False
        yt.videos().update(part="status", body={"id": it["id"], "status": keep}).execute()
        print(f"[synthetic] {it['id']}: avant {st.get('containsSyntheticMedia')} -> False")


if __name__ == "__main__":
    main([a for a in sys.argv[1:] if a])
