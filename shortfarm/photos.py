"""Télécharge les photos de révélation des longues (Wikimedia Commons, licences libres) avec leurs crédits.

Lancé sur GitHub Actions (.github/workflows/photos.yml) : le conteneur de dev ne joint pas Wikimedia.
Pour chaque pays de data/photo_subjects.json : image principale de l'article Wikipedia (en), redimensionnée
à 1920 px de large, auteur + licence lus dans les métadonnées Commons -> assets/photos/{CODE}.jpg et
assets/photos/credits.json. Les pays déjà présents ne sont pas retéléchargés.
Usage : python -m shortfarm.photos
"""
from __future__ import annotations

import io
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from PIL import Image

from .config import DATA, ROOT

ASSETS = ROOT / "assets"

UA = {"User-Agent": "QuizPhotoFetcher/1.0 (GitHub Actions; educational quiz videos)"}
OUT = ASSETS / "photos"


def _get(url: str, tries: int = 5) -> bytes:
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code != 429 or k == tries - 1:
                raise
            time.sleep(5 * (k + 1))  # limite de débit Wikimedia : on attend et on réessaie
    raise RuntimeError("unreachable")


def _json(url: str) -> dict:
    return json.loads(_get(url))


def _strip(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html or "")).strip()


def fetch(code: str, title: str) -> dict | None:
    q = ("https://en.wikipedia.org/w/api.php?action=query&format=json&redirects=1&prop=pageimages"
         "&piprop=name&titles=" + urllib.parse.quote(title))
    page = next(iter(_json(q)["query"]["pages"].values()))
    fname = page.get("pageimage")
    if not fname or fname.lower().endswith((".svg", ".gif", ".png")):
        return None
    q = ("https://commons.wikimedia.org/w/api.php?action=query&format=json&prop=imageinfo"
         "&iiprop=url|extmetadata&iiurlwidth=1920&iiurlheight=1920&titles=" + urllib.parse.quote("File:" + fname))
    info = next(iter(_json(q)["query"]["pages"].values())).get("imageinfo", [{}])[0]
    meta = info.get("extmetadata", {})
    lic = _strip(meta.get("LicenseShortName", {}).get("value", ""))
    if not lic or not info.get("thumburl"):
        return None  # pas de licence lisible = on ne l'utilise pas
    im = Image.open(io.BytesIO(_get(info["thumburl"]))).convert("RGB")
    if max(im.width, im.height) < 900:  # trop petite pour du plein écran (les portraits sont posés sur fond flou)
        return None
    if im.width > 1920 or im.height > 1920:
        k = 1920 / max(im.width, im.height)
        im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
    im.save(OUT / f"{code}.jpg", quality=86)
    return {"subject": page.get("title", title), "file": fname, "page": info.get("descriptionurl", ""),
            "author": _strip(meta.get("Artist", {}).get("value", ""))[:80], "license": lic,
            "w": im.width, "h": im.height}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    subjects = {k: v for k, v in json.loads((DATA / "photo_subjects.json").read_text(encoding="utf-8")).items()
                if not k.startswith("_")}
    cpath = OUT / "credits.json"
    credits = json.loads(cpath.read_text(encoding="utf-8")) if cpath.exists() else {}
    credits = {k: v for k, v in credits.items() if v.get("license")}  # anciennes entrées sans licence : refaites
    for code, title in subjects.items():
        if code in credits and (OUT / f"{code}.jpg").exists():
            continue
        try:
            c = fetch(code, title)
        except Exception as e:  # une photo manquante ne bloque pas les autres
            print(f"[photos] {code} {title}: {e}")
            c = None
        if c:
            credits[code] = c
            print(f"[photos] {code} OK {c['file']} ({c['license']})")
        else:
            print(f"[photos] {code} {title}: pas d'image utilisable")
        time.sleep(1.5)
    cpath.write_text(json.dumps(credits, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
