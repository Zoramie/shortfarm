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


GROUP = {"tech": "Tech", "car": "Car brand", "food": "Food & drinks", "retail": "Retail", "social": "App",
         "sport": "Sportswear", "games": "Gaming", "media": "Media"}


def fact(b: dict) -> str:
    """Info sous la réponse : secteur + année de création (Wikidata P571)."""
    kp = OUT / "candidates.json"
    years = json.loads(kp.read_text(encoding="utf-8")).get("_years", {}) if kp.exists() else {}
    y = b.get("founded") or years.get(slug(b["name"]), "")
    return GROUP.get(b["group"], b["group"].title()) + (f" · founded {y}" if y else "")


def credit_line(c: dict) -> str:
    return f"Logo: Wikimedia Commons · {c.get('license', '')} · ™ its owner"


def _files(wiki: str) -> tuple[list[str], str]:
    q = ("https://en.wikipedia.org/w/api.php?action=query&format=json&redirects=1&prop=pageprops"
         "&ppprop=wikibase_item&titles=" + urllib.parse.quote(wiki))
    qid = next(iter(_json(q)["query"]["pages"].values())).get("pageprops", {}).get("wikibase_item")
    if not qid:
        return [], ""
    ent = _json("https://www.wikidata.org/wiki/Special:EntityData/" + qid + ".json")["entities"]
    claims = next(iter(ent.values())).get("claims", {})
    out = []
    for p in PROPS:
        for c in claims.get(p, []):
            v = c.get("mainsnak", {}).get("datavalue", {}).get("value")
            if isinstance(v, str) and v not in out:
                out.append(v)
    year = ""  # P571 = date de création (pour l'info sous la réponse)
    for c in claims.get("P571", [])[:1]:
        t = c.get("mainsnak", {}).get("datavalue", {}).get("value", {}).get("time", "")
        year = t[1:5] if len(t) > 5 else ""
    return out, year


def _infos(fnames: list[str], width: int) -> dict:
    """Une seule requête Commons pour tous les fichiers d'une marque (la limite de débit compte les requêtes)."""
    q = ("https://commons.wikimedia.org/w/api.php?action=query&format=json&prop=imageinfo"
         f"&iiprop=url|extmetadata&iiurlwidth={width}&titles="
         + urllib.parse.quote("|".join("File:" + f for f in fnames)))
    pages = _json(q)["query"]["pages"].values()
    out = {}
    for p in pages:
        info = p.get("imageinfo", [{}])[0]
        out[p.get("title", "").removeprefix("File:").replace(" ", "_")] = info
    return out


CROP_V = 2  # version du recadrage : à changer pour refaire les logos recadrés


def _snap(im: Image.Image, crop: list[float], reach: float = 0.12) -> tuple[int, int, int, int]:
    """Recadrage repoussé jusqu'au premier vide (22/12) : les fractions données à la main tranchaient des symboles
    (Asics, Lexus, PayPal, Airbnb… publiés coupés). Sans vide à moins de `reach`, on garde la fraction."""
    flat = Image.new("RGBA", im.size, "white")
    flat.alpha_composite(im)
    ink = flat.convert("L").point(lambda v: 255 if v < 240 else 0)
    w, h = im.size
    box = [round(crop[0] * w), round(crop[1] * h), round(crop[2] * w), round(crop[3] * h)]
    base = list(box)
    for side, step, size in ((0, -1, w), (1, -1, h), (2, 1, w), (3, 1, h)):
        if box[side] in (0, size):
            continue
        for k in range(int(reach * size)):
            p = base[side] + step * k
            if not 0 < p < size:
                break
            lo = p if step > 0 else p - 1
            strip = (lo, base[1], lo + 1, base[3]) if side in (0, 2) else (base[0], lo, base[2], lo + 1)
            if not ink.crop(strip).getbbox():
                box[side] = p
                break
    return tuple(box)


def _render(fname: str, path, width: int = 800, info: dict | None = None, crop=None) -> dict | None:
    info = info if info is not None else _infos([fname], width).get(fname.replace(" ", "_"), {})
    meta = info.get("extmetadata", {})
    url = info.get("thumburl") or info.get("url")
    if not url:
        return None
    im = Image.open(io.BytesIO(_get(url))).convert("RGBA")
    k = min(1.0, width / max(im.width, im.height))
    if k < 1:
        im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
    if crop:  # "crop": [g, h, d, b] en fractions : on garde le symbole, sans le nom écrit à côté
        im = im.crop(_snap(im, crop))
        bb = im.getbbox()
        im = im.crop(bb) if bb else im
    im.save(path)
    return {"crop": crop, "crop_v": CROP_V, "file": fname, "page": info.get("descriptionurl", ""),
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
                if s not in cand.get("_years", {}) and not b.get("founded"):
                    year = _files(b["wiki"])[1]
                    cand.setdefault("_years", {})[s] = year
                if cr.get(s, {}).get("file") != b["pick"] or cr[s].get("crop") != b.get("crop") \
                        or (b.get("crop") and cr[s].get("crop_v") != CROP_V) \
                        or not (OUT / f"{s}.png").exists():
                    c = _render(b["pick"], OUT / f"{s}.png", 1400 if b.get("crop") else 1000, crop=b.get("crop"))
                    if c:
                        cr[s] = {"name": b["name"], **c}
                        print(f"[logos] {b['name']} choisi : {b['pick']}")
                        time.sleep(1.0)
                continue
            if b.get("skip"):
                continue
            have = {c["file"] for c in cand.get(s, [])}
            extra = [f for f in b.get("extra", []) if f not in have and f not in cand.get("_missing", [])]
            if s in cand and cand[s] and not extra:
                continue
            if extra:  # fichiers Commons proposés à la main (symbole seul) : candidats 10, 11…
                infos, n0 = _infos(extra, 600), 10 + len([c for c in cand.get(s, []) if c["i"] >= 10])
                for j, f in enumerate(extra):
                    c = _render(f, CAND / f"{s}__{n0 + j}.png", 600, infos.get(f.replace(" ", "_"), {}))
                    if c:
                        cand.setdefault(s, []).append({"i": n0 + j, **c})
                    else:
                        cand.setdefault("_missing", []).append(f)
                print(f"[logos] {b['name']}: fichiers proposés {extra}")
                if s in cand and any(c["i"] < 10 for c in cand[s]):
                    continue
            (files, year), got = _files(b["wiki"]), []
            infos = _infos(files[:4], 600) if files else {}
            for i, f in enumerate(files[:4]):
                c = _render(f, CAND / f"{s}__{i}.png", 600, infos.get(f.replace(" ", "_"), {}))
                if c:
                    got.append({"i": i, **c})
            cand[s] = got
            if year:
                cand.setdefault("_years", {})[s] = year
            print(f"[logos] {b['name']}: {len(got)} candidat(s)")
        except Exception as e:  # un logo manquant ne bloque pas les autres
            print(f"[logos] {b['name']}: {e}")
        kpath.write_text(json.dumps(cand, ensure_ascii=False, indent=1), encoding="utf-8")
        (OUT / "credits.json").write_text(json.dumps(cr, ensure_ascii=False, indent=1), encoding="utf-8")
        time.sleep(0.5)
    kpath.write_text(json.dumps(cand, ensure_ascii=False, indent=1), encoding="utf-8")
    (OUT / "credits.json").write_text(json.dumps(cr, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
