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
import urllib.parse
import urllib.request

from PIL import Image

from .config import DATA, ROOT

ASSETS = ROOT / "assets"

UA = {"User-Agent": "QuizPhotoFetcher/1.0 (GitHub Actions; educational quiz videos)"}
OUT = ASSETS / "photos"


def _get(url: str) -> bytes:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def _json(url: str) -> dict:
    return json.loads(_get(url))


def _strip(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html or "")).strip()


def fetch(code: str, title: str) -> dict | None:
    s = _json("https://en.wikipedia.org/api/rest_v1/page/summary/" + urllib.parse.quote(title.replace(" ", "_")))
    src = (s.get("originalimage") or {}).get("source")
    if not src:
        return None
    fname = urllib.parse.unquote(src.split("/")[-1])
    if fname.lower().endswith((".svg", ".gif")):
        return None
    q = ("https://commons.wikimedia.org/w/api.php?action=query&format=json&prop=imageinfo"
         "&iiprop=url|extmetadata&iiurlwidth=1920&titles=" + urllib.parse.quote("File:" + fname))
    pages = _json(q)["query"]["pages"]
    info = next(iter(pages.values())).get("imageinfo", [{}])[0]
    meta = info.get("extmetadata", {})
    url = info.get("thumburl") or info.get("url") or src
    im = Image.open(io.BytesIO(_get(url))).convert("RGB")
    if im.width < 900:
        return None
    if im.width > 1920:
        im = im.resize((1920, round(im.height * 1920 / im.width)), Image.LANCZOS)
    im.save(OUT / f"{code}.jpg", quality=86)
    return {"subject": s.get("title", title), "file": fname, "page": info.get("descriptionurl", ""),
            "author": _strip(meta.get("Artist", {}).get("value", ""))[:80],
            "license": _strip(meta.get("LicenseShortName", {}).get("value", "")),
            "w": im.width, "h": im.height}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    subjects = {k: v for k, v in json.loads((DATA / "photo_subjects.json").read_text(encoding="utf-8")).items()
                if not k.startswith("_")}
    cpath = OUT / "credits.json"
    credits = json.loads(cpath.read_text(encoding="utf-8")) if cpath.exists() else {}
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
        time.sleep(0.5)
    cpath.write_text(json.dumps(credits, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
