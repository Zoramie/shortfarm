"""Logos de marques pour la longue « Guess 100 Logos » (18/12, Nils : quiz visuels grand public, Easy → Impossible).

Lancé sur GitHub Actions (.github/workflows/logo-images.yml) : depuis le conteneur de dev, les API Wikimedia
refusent les requêtes. Pour chaque marque de data/logos.json : fichiers logo/icône déclarés sur Wikidata
(P154 logo, P2910 icône, P8972 petit logo), hébergés sur Commons (donc libres ou sous le seuil d'originalité),
rendus en PNG transparent 800 px par Commons -> assets/logos/cand/{slug}__{i}.png + assets/logos/candidates.json.

Relecture à la main (planche) : on ne garde que les SYMBOLES sans le nom de la marque écrit dedans, sinon le jeu
est donné. Le choix se note dans data/logos.json : "pick": "<fichier Commons>" (ou "skip": true). Au passage
suivant, le logo choisi est copié en assets/logos/{slug}.png avec son crédit (assets/logos/credits.json).
Usage : python -m shortfarm.logos
"""
from __future__ import annotations

import io
import json
import re
import time
import urllib.parse

from PIL import Image

from .config import DATA, ROOT
from .photos import _get, _json, _strip

OUT = ROOT / "assets" / "logos"
CAND = OUT / "cand"
PROPS = ("P154", "P2910", "P8972")


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower().replace("&", "and")).strip("-")


def logos() -> list[dict]:
    return json.loads((DATA / "logos.json").read_text(encoding="utf-8"))


def credits() -> dict:
    p = OUT / "credits.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def available() -> list[dict]:
    """Marques dont le logo-symbole a été choisi à la relecture et téléchargé, avec son crédit."""
    cr = credits()
    return [{**b, "slug": slug(b["name"]), "credit": cr[slug(b["name"])]} for b in logos()
            if b.get("pick") and not b.get("skip") and slug(b["name"]) in cr
            and (OUT / f"{slug(b['name'])}.png").exists()]


def credit_line(c: dict) -> str:
    return f"Logo: Wikimedia Commons · {c.get('license', '')} · ™ its owner"


def _files(wiki: str) -> list[str]:
    q = ("https://en.wikipedia.org/w/api.php?action=query&format=json&redirects=1&prop=pageprops"
         "&ppprop=wikibase_item&titles=" + urllib.parse.quote(wiki))
    qid = next(iter(_json(q)["query"]["pages"].values())).get("pageprops", {}).get("wikibase_item")
    if not qid:
        return []
    ent = _json("https://www.wikidata.org/wiki/Special:EntityData/" + qid + ".json")["entities"]
    claims = next(iter(ent.values())).get("claims", {})
    out = []
    for p in PROPS:
        for c in claims.get(p, []):
            v = c.get("mainsnak", {}).get("datavalue", {}).get("value")
            if isinstance(v, str) and v not in out:
                out.append(v)
    return out


def _render(fname: str, path, width: int = 800) -> dict | None:
    q = ("https://commons.wikimedia.org/w/api.php?action=query&format=json&prop=imageinfo"
         f"&iiprop=url|extmetadata&iiurlwidth={width}&titles=" + urllib.parse.quote("File:" + fname))
    info = next(iter(_json(q)["query"]["pages"].values())).get("imageinfo", [{}])[0]
    meta = info.get("extmetadata", {})
    url = info.get("thumburl") or info.get("url")
    if not url:
        return None
    im = Image.open(io.BytesIO(_get(url))).convert("RGBA")
    k = min(1.0, width / max(im.width, im.height))
    if k < 1:
        im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
    im.save(path)
    return {"file": fname, "page": info.get("descriptionurl", ""),
            "license": _strip(meta.get("LicenseShortName", {}).get("value", "")) or "see Commons",
            "w": im.width, "h": im.height}


def main() -> None:
    CAND.mkdir(parents=True, exist_ok=True)
    cpath, kpath = OUT / "credits.json", OUT / "candidates.json"
    cr = credits()
    cand = json.loads(kpath.read_text(encoding="utf-8")) if kpath.exists() else {}
    t_end = time.time() + 17 * 60
    for b in logos():
        if time.time() > t_end:
            print("[logos] budget de temps atteint : relancer le workflow pour la suite")
            break
        s = slug(b["name"])
        try:
            if b.get("pick") and not b.get("skip"):
                if cr.get(s, {}).get("file") != b["pick"] or not (OUT / f"{s}.png").exists():
                    c = _render(b["pick"], OUT / f"{s}.png", 1000)
                    if c:
                        cr[s] = {"name": b["name"], **c}
                        print(f"[logos] {b['name']} choisi : {b['pick']}")
                        time.sleep(1.0)
                continue
            if s in cand or b.get("skip"):
                continue
            files, got = _files(b["wiki"]), []
            for i, f in enumerate(files[:4]):
                c = _render(f, CAND / f"{s}__{i}.png", 600)
                if c:
                    got.append({"i": i, **c})
                time.sleep(0.8)
            cand[s] = got
            print(f"[logos] {b['name']}: {len(got)} candidat(s)")
        except Exception as e:  # un logo manquant ne bloque pas les autres
            print(f"[logos] {b['name']}: {e}")
        kpath.write_text(json.dumps(cand, ensure_ascii=False, indent=1), encoding="utf-8")
        (OUT / "credits.json").write_text(json.dumps(cr, ensure_ascii=False, indent=1), encoding="utf-8")
        time.sleep(0.8)
    kpath.write_text(json.dumps(cand, ensure_ascii=False, indent=1), encoding="utf-8")
    (OUT / "credits.json").write_text(json.dumps(cr, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
