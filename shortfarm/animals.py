"""Photos des animaux pour la longue « Guess 100 Animals » (18/12, Nils : quiz visuels grand public, Easy → Impossible).

Lancé sur GitHub Actions (.github/workflows/animal-photos.yml) : depuis le conteneur de dev, l'API Wikimedia
refuse les requêtes (limite de débit). Pour chaque animal de data/animals.json : image principale de l'article
Wikipedia (en), choisie par les rédacteurs, en JPEG d'au moins 900 px, auteur + licence lus dans les métadonnées
Commons -> assets/animals/{slug}.jpg + assets/animals/credits.json. Les animaux déjà présents ne sont pas
retéléchargés. Une photo refusée à la relecture se met dans data/animals.json sous "file" (nom Commons imposé).
Usage : python -m shortfarm.animals
"""
from __future__ import annotations

import io
import json
import re
import time
import urllib.parse
from functools import lru_cache

from PIL import Image

from .config import DATA, ROOT
from .photos import _get, _json, _strip

OUT = ROOT / "assets" / "animals"


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def animals() -> list[dict]:
    return json.loads((DATA / "animals.json").read_text(encoding="utf-8"))


def credits() -> dict:
    p = OUT / "credits.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def available(atoz: bool = False) -> list[dict]:
    """Animaux dont la photo est là (téléchargée et relue), avec son crédit.

    "atoz" dans animals.json = animal ajouté pour l'alphabet (shortfarm/atoz.py), jamais posé dans animals100."""
    cr = credits()
    return [{**a, "slug": slug(a["name"]), "credit": cr[slug(a["name"])]} for a in animals()
            if slug(a["name"]) in cr and (OUT / f"{slug(a['name'])}.jpg").exists() and not a.get("skip")
            and (atoz or not a.get("atoz"))]


# Animaux de la ferme : gardés comme mauvaises réponses, jamais comme question (22/12, rétention : 101 % -> 52 % de
# spectateurs entre 8 et 31 s sur la première « Guess 100 Animals », pendant loup / vache / rhinocéros).
TOO_EASY = {"Cow", "Pig", "Sheep", "Goat", "Horse", "Rabbit", "Duck"}


@lru_cache(maxsize=1)
def _facts() -> dict:
    p = DATA / "animal_facts.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def fun_fact(a: dict) -> str:
    """Info surprenante montrée avec la réponse ; à défaut, famille et région."""
    return _facts().get(a["name"]) or f"{a['cls']} · {a['region']}"


def credit_line(c: dict) -> str:
    author = re.sub(r"\s+", " ", c.get("author") or "unknown").strip()
    return f"Photo: {author[:40]} · {c.get('license', '')} · Wikimedia Commons"


def _fetch(a: dict) -> dict | None:
    fname = a.get("file")
    if not fname:
        q = ("https://en.wikipedia.org/w/api.php?action=query&format=json&redirects=1&prop=pageimages"
             "&piprop=name&titles=" + urllib.parse.quote(a["wiki"]))
        fname = next(iter(_json(q)["query"]["pages"].values())).get("pageimage")
    if not fname or fname.lower().endswith((".svg", ".gif", ".png", ".tif", ".tiff")):
        return None
    q = ("https://commons.wikimedia.org/w/api.php?action=query&format=json&prop=imageinfo"
         "&iiprop=url|extmetadata&iiurlwidth=1600&titles=" + urllib.parse.quote("File:" + fname))
    info = next(iter(_json(q)["query"]["pages"].values())).get("imageinfo", [{}])[0]
    meta = info.get("extmetadata", {})
    lic = _strip(meta.get("LicenseShortName", {}).get("value", ""))
    if not lic or not info.get("thumburl"):
        return None  # pas de licence lisible = on ne l'utilise pas
    im = Image.open(io.BytesIO(_get(info["thumburl"]))).convert("RGB")
    if min(im.width, im.height) < 700:
        return None
    k = min(1.0, 1600 / max(im.width, im.height))
    im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
    im.save(OUT / f"{slug(a['name'])}.jpg", quality=88)
    return {"name": a["name"], "file": fname, "page": info.get("descriptionurl", ""),
            "author": _strip(meta.get("Artist", {}).get("value", ""))[:60], "license": lic,
            "w": im.width, "h": im.height}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    cpath = OUT / "credits.json"
    credits = json.loads(cpath.read_text(encoding="utf-8")) if cpath.exists() else {}
    t_end = time.time() + 17 * 60  # budget par passage : on enregistre ce qui est fait, le passage suivant reprend
    for a in animals():
        if time.time() > t_end:
            print("[animals] budget de temps atteint : relancer le workflow pour la suite")
            break
        s = slug(a["name"])
        done = s in credits and (OUT / f"{s}.jpg").exists()
        if done and credits[s].get("file") == (a.get("file") or credits[s]["file"]):
            continue
        try:
            c = _fetch(a)
        except Exception as e:  # une photo manquante ne bloque pas les autres
            print(f"[animals] {a['name']}: {e}")
            c = None
        if c:
            credits[s] = c
            print(f"[animals] {a['name']} OK {c['file']} ({c['license']})")
            cpath.write_text(json.dumps(credits, ensure_ascii=False, indent=1), encoding="utf-8")
        else:
            print(f"[animals] {a['name']}: pas d'image utilisable")
        time.sleep(1.2)
    cpath.write_text(json.dumps(credits, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
