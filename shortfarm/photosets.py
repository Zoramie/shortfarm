"""Quiz photo par collection (26/12) : voitures classiques, vieux objets… une collection = une longue.

Relevé du 26/12 : de toutes petites chaînes percent avec ces sujets (« 20 Classic 70s Cars » : 77 000 vues en 3 jours
avec 66 abonnés ; « 50 Old Items » : 1,7 M). Une collection = data/photo_sets/{set}.json (nom, article Wikipedia,
recherche Commons, niveau, info) + assets/photosets/{set}/{slug}.jpg + credits.json.

Lancé sur GitHub Actions (.github/workflows/photo-sets.yml), Wikimedia limitant le conteneur de dev :
1. entrée sans "pick" : image de l'article + résultats Commons -> planche numérotée cand/{set}-{k}.jpg à relire ;
2. entrée avec "pick" (numéro du candidat ou nom de fichier Commons) : photo en 1600 px + auteur + licence.
"skip": true écarte une entrée. Les planches ne vont jamais dans main.
Usage : python -m shortfarm.photosets [collection…]
"""
from __future__ import annotations

import io
import json
import re
import sys
import time
import urllib.parse
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw

from .animals import slug
from .config import DATA, ROOT
from .photos import _get, _json, _strip

SRC, OUT = DATA / "photo_sets", ROOT / "assets" / "photosets"
N_CAND = 7


@lru_cache(maxsize=8)
def items(name: str) -> list[dict]:
    """Entrées dont la photo choisie est là, avec leur crédit."""
    cp = OUT / name / "credits.json"
    cr = json.loads(cp.read_text(encoding="utf-8")) if cp.exists() else {}
    return [{**a, "slug": slug(a["name"]), "credit": cr[slug(a["name"])]}
            for a in json.loads((SRC / f"{name}.json").read_text(encoding="utf-8"))
            if slug(a["name"]) in cr and (OUT / name / f"{slug(a['name'])}.jpg").exists() and not a.get("skip")]


def _info(params: str, width: int, wiki: str = "commons.wikimedia.org") -> list[dict]:
    q = (f"https://{wiki}/w/api.php?action=query&format=json&prop=imageinfo"
         f"&iiprop=url|size|extmetadata&iiurlwidth={width}&{params}")
    for k in range(3):  # bridée, l'API répond parfois 200 avec une erreur au lieu de 429 (26/12 : planches vides)
        r = _json(q)
        if "error" not in r:
            break
        time.sleep(10 * (k + 1))
    else:
        raise RuntimeError(r["error"].get("code"))
    pages = (r.get("query") or {}).get("pages", {})
    out = []
    for p in sorted(pages.values(), key=lambda p: p.get("index", 0)):
        i = (p.get("imageinfo") or [{}])[0]
        m = i.get("extmetadata", {})
        lic = _strip(m.get("LicenseShortName", {}).get("value", ""))
        if lic and i.get("thumburl"):  # pas de licence lisible = on ne l'utilise pas
            out.append({"file": p["title"].removeprefix("File:"), "thumb": i["thumburl"], "w": i["width"],
                        "h": i["height"], "license": lic, "page": i.get("descriptionurl", ""),
                        "author": _strip(m.get("Artist", {}).get("value", ""))[:60]})
    return out


def candidates(a: dict) -> list[dict]:
    """Photos de l'article Wikipedia puis des catégories Commons, celles dont le nom ressemble le plus à "q" d'abord.
    Pas de recherche Commons : le 26/12, son moteur répondait « too busy » pendant 20 minutes."""
    found = _info("redirects=1&generator=images&gimlimit=80&titles=" + urllib.parse.quote(a["wiki"]), 330,
                  "en.wikipedia.org")
    for cat in dict.fromkeys([a.get("cat", a["q"]), a["name"]]):
        time.sleep(2)
        found += _info("generator=categorymembers&gcmtype=file&gcmlimit=40&gcmtitle="
                       + urllib.parse.quote("Category:" + cat), 330)
    words = {w for w in a["q"].lower().split() if len(w) > 1}

    m = re.search(r"\b(19\d)\d\b", a["q"])  # la bonne décennie d'abord (années 60 comme 70)
    decade = m.group(1) if m else "197"

    def score(c: dict) -> int:
        f = c["file"].lower()
        year = 2 if re.search(rf"\b{decade}\d\b", f) else -2 if re.search(r"\b(19\d\d|20[01]\d)\b", f[:12]) else 0
        return sum(w in f for w in words) + year + (1 if c["w"] > c["h"] else 0)

    seen, out = set(), []
    for c in sorted(found, key=score, reverse=True):
        ok = c["file"].lower().endswith((".jpg", ".jpeg", ".png")) and min(c["w"], c["h"]) >= 700
        if ok and c["file"] not in seen and 0.6 < c["w"] / c["h"] < 2.3:
            seen.add(c["file"])
            out.append(c)
    return out[:N_CAND]


def _sheet(rows: list[tuple[str, list[dict]]], path: Path) -> None:
    w, h = 300, 210
    im = Image.new("RGB", (w * N_CAND, (h + 26) * len(rows)), "white")
    d = ImageDraw.Draw(im)
    for r, (name, cands) in enumerate(rows):
        d.text((6, r * (h + 26) + 6), name, fill="black")
        for k, c in enumerate(cands):
            try:
                t = Image.open(io.BytesIO(_get(c["thumb"]))).convert("RGB")
            except Exception as e:  # noqa: BLE001 - une vignette manquante ne bloque pas la planche
                print(f"[photosets] vignette {c['file']}: {e}")
                continue
            t.thumbnail((w - 6, h))
            im.paste(t, (k * w, r * (h + 26) + 24))
            d.text((k * w + 6, r * (h + 26) + 28), str(k), fill="yellow", stroke_width=3, stroke_fill="black",
                   font_size=30)
            time.sleep(0.3)
    im.save(path, quality=80)


def _download(name: str, a: dict, fname: str) -> dict:
    c = _info("titles=" + urllib.parse.quote("File:" + fname), 1920)[0]
    im = Image.open(io.BytesIO(_get(c["thumb"]))).convert("RGB")
    k = min(1.0, 1600 / max(im.size))
    im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
    im.save(OUT / name / f"{slug(a['name'])}.jpg", quality=88)
    return {"name": a["name"], "w": im.width, "h": im.height,
            **{x: c[x] for x in ("file", "page", "author", "license")}}


def run(name: str) -> None:
    d = OUT / name
    (OUT / "cand").mkdir(parents=True, exist_ok=True)
    d.mkdir(exist_ok=True)
    cp, kp = d / "credits.json", OUT / "cand" / f"{name}.json"
    credits = json.loads(cp.read_text(encoding="utf-8")) if cp.exists() else {}
    cands = json.loads(kp.read_text(encoding="utf-8")) if kp.exists() else {}
    fresh = []
    for a in json.loads((SRC / f"{name}.json").read_text(encoding="utf-8")):
        s, pick = slug(a["name"]), a.get("pick")
        if a.get("skip"):
            continue
        try:
            if pick is None:
                if s not in cands or cands[s]["q"] != a["q"] or len(cands[s]["files"]) < 3:
                    cs = candidates(a)
                    cands[s] = {"q": a["q"], "files": [c["file"] for c in cs]}
                    fresh.append((a["name"], cs))
                    time.sleep(4)
                continue
            fname = cands[s]["files"][pick] if isinstance(pick, int) else pick
            if credits.get(s, {}).get("file") != fname or not (d / f"{s}.jpg").exists():
                credits[s] = _download(name, a, fname)
                time.sleep(3)
        except Exception as e:  # noqa: BLE001 - une photo manquante ne bloque pas les autres
            print(f"[photosets] {name} {a['name']}: {e}")
    # textes d'abord : si le temps imparti s'arrête pendant les planches, rien du reste n'est perdu
    kp.write_text(json.dumps(cands, ensure_ascii=False, indent=1), encoding="utf-8")
    cp.write_text(json.dumps(credits, ensure_ascii=False, indent=1), encoding="utf-8")
    for k in range(0, len(fresh), 10):
        _sheet(fresh[k:k + 10], OUT / "cand" / f"{name}-{k // 10}.jpg")
    print(f"[photosets] {name} : {len(credits)} photos, {len(fresh)} entrées à relire")


if __name__ == "__main__":
    for stem in sys.argv[1:] or sorted(f.stem for f in SRC.glob("*.json")):
        run(stem)
