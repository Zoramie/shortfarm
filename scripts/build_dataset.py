"""Construit le jeu de données des pays (une fois, puis versionné dans data/).

Sources ouvertes :
- mledoze/countries (ODbL) : noms, capitales, régions, superficie
- Natural Earth 1:50m (domaine public) : population, PIB, contours
- hampusborgos/country-flags (domaine public) : drapeaux SVG -> PNG

Usage : python scripts/build_dataset.py
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
FLAGS = DATA / "flags"

COUNTRIES_URL = "https://raw.githubusercontent.com/mledoze/countries/master/countries.json"
NE_URL = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_50m_admin_0_countries.geojson"
FLAG_URL = "https://raw.githubusercontent.com/hampusborgos/country-flags/main/svg/{code}.svg"


def ring_area(ring):
    a = 0.0
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        a += x1 * y2 - x2 * y1
    return abs(a) / 2


def centroid(ring):
    xs = [p[0] for p in ring]
    ys = [p[1] for p in ring]
    return sum(xs) / len(xs), sum(ys) / len(ys)


def simplify(ring, tol):
    """Douglas-Peucker léger pour garder des fichiers petits."""
    if len(ring) < 8:
        return ring

    def dp(pts):
        if len(pts) < 3:
            return pts
        (x1, y1), (x2, y2) = pts[0], pts[-1]
        dx, dy = x2 - x1, y2 - y1
        norm = math.hypot(dx, dy) or 1e-9
        idx, dmax = 0, 0.0
        for i in range(1, len(pts) - 1):
            x0, y0 = pts[i]
            d = abs(dy * x0 - dx * y0 + x2 * y1 - y2 * x1) / norm
            if d > dmax:
                idx, dmax = i, d
        if dmax > tol:
            return dp(pts[: idx + 1])[:-1] + dp(pts[idx:])
        return [pts[0], pts[-1]]

    out = dp(ring)
    return out if len(out) >= 4 else ring


def shape_for(geom):
    polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
    rings = [p[0] for p in polys]
    lons = [x for r in rings for x, _ in r]
    if max(lons) > 170 and min(lons) < -170:  # traverse l'antiméridien (Russie, Fidji...)
        rings = [[(x + 360 if x < 0 else x, y) for x, y in r] for r in rings]
    rings = [[tuple(p) for p in r] for r in rings]
    main = max(rings, key=ring_area)
    amain = ring_area(main)
    cx, cy = centroid(main)
    keep = []
    for r in rings:
        a = ring_area(r)
        rx, ry = centroid(r)
        if r is main or (a >= 0.01 * amain and math.hypot(rx - cx, ry - cy) < 25):
            keep.append(r)
    span = max(max(p[0] for p in r) for r in keep) - min(min(p[0] for p in r) for r in keep)
    tol = max(span / 400, 0.005)
    return [[[round(x, 3), round(y, 3)] for x, y in simplify(r, tol)] for r in keep]


def main():
    import cairosvg

    FLAGS.mkdir(parents=True, exist_ok=True)
    print("Téléchargement des données...")
    countries = requests.get(COUNTRIES_URL, timeout=60).json()
    ne = requests.get(NE_URL, timeout=120).json()

    ne_by = {}
    for f in ne["features"]:
        p = f["properties"]
        for key in (p.get("ISO_A3"), p.get("ADM0_A3"), p.get("ISO_A3_EH")):
            if key and key != "-99":
                ne_by.setdefault(key, f)

    out, shapes = [], {}
    for c in countries:
        if not c.get("independent") and c["cca3"] not in ("TWN", "PSE", "XKX"):
            continue
        f = ne_by.get(c["cca3"])
        props = f["properties"] if f else {}
        code = c["cca2"].lower()
        flag_png = FLAGS / f"{code}.png"
        if not flag_png.exists():
            r = requests.get(FLAG_URL.format(code=code), timeout=30)
            if r.status_code != 200:
                print("  pas de drapeau pour", code, file=sys.stderr)
                continue
            cairosvg.svg2png(bytestring=r.content, write_to=str(flag_png), output_width=900)
        if f:
            shapes[c["cca2"]] = shape_for(f["geometry"])
        out.append({
            "cca2": c["cca2"],
            "cca3": c["cca3"],
            "name": c["name"]["common"],
            "names": {k: c.get("translations", {}).get(k, {}).get("common", c["name"]["common"])
                      for k in ("fra", "spa", "por", "deu")},
            "capital": (c.get("capital") or [""])[0],
            "region": c.get("region", ""),
            "subregion": c.get("subregion", ""),
            "area_km2": c.get("area") or 0,
            "population": int(props.get("POP_EST") or 0),
            "pop_year": int(props.get("POP_YEAR") or 0),
            "gdp_musd": int(props.get("GDP_MD") or 0),
            "label_rank": int(props.get("LABELRANK") or 6),
            "un_member": bool(c.get("unMember")),
            "landlocked": bool(c.get("landlocked")),
            "has_shape": c["cca2"] in shapes,
        })

    # Score de notoriété (0 = très connu) -> difficulté des questions.
    by_pop = sorted(out, key=lambda x: -x["population"])
    pop_rank = {c["cca2"]: i for i, c in enumerate(by_pop)}
    by_gdp = sorted(out, key=lambda x: -x["gdp_musd"])
    gdp_rank = {c["cca2"]: i for i, c in enumerate(by_gdp)}
    for c in out:
        c["obscurity"] = round(0.45 * pop_rank[c["cca2"]] + 0.35 * gdp_rank[c["cca2"]] + 8 * c["label_rank"], 1)

    out.sort(key=lambda c: c["obscurity"])
    (DATA / "countries.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    (DATA / "shapes.json").write_text(json.dumps(shapes, separators=(",", ":")), encoding="utf-8")
    print(f"{len(out)} pays, {len(shapes)} contours, drapeaux dans {FLAGS}")


if __name__ == "__main__":
    main()
