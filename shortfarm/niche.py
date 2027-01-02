"""Analyse de niche façon BlowUp AI / vidIQ Outliers / OutlierKit, gratuite.

1. Découverte (sans quota) : pages de recherche YouTube, longues et Shorts, triées par vues (année + mois).
2. Enrichissement (YouTube Data API, ~2-3 unités par chaîne) : vues, date exacte, durée, likes, commentaires,
   abonnés, et 50 dernières vidéos de chaque chaîne pour sa ligne de base.
3. Métriques par vidéo :
   - outlier  = vues / médiane des dernières vidéos DU MÊME TYPE (Short ou longue) de la chaîne, hors elle-même
                (plancher 1 000) : x10 = le sujet a fait 10 fois la normale de la chaîne ;
   - vph      = vues par heure depuis la publication (vitesse) ;
   - vps      = vues / abonnés (le contenu porte plus loin que l'audience) ;
   - engagement = (likes + commentaires) / vues ;
   - score viral 0-100 = 40 outlier (log, x100 = max) + 30 rang de vitesse + 20 vues/abonné (log, x100 = max)
                         + 10 fraîcheur (< 30 j = 10, < 90 j = 5).
4. Agrégats : formats (familles de quiz) et leur élan récent, motifs de titres (gain d'outlier avec/sans),
   durées des Shorts (≤ 20 s … 2-3 min) et des longues, top outliers. Sorties : CSV + rapport Markdown.

Usage : python -m shortfarm.niche [--out data/niche] [--no-api] [--sheet planche.jpg]
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import statistics
import time
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SP = {  # filtres de recherche YouTube (tri par vues)
    ("long", "year"): "CAMSBAgFEAE=", ("long", "month"): "CAMSBAgEEAE=",
    ("short", "year"): "CAMSBAgFEAk=", ("short", "month"): "CAMSBAgEEAk=",
    ("short", "relevance"): "EgIQCQ==",  # le tri par vues renvoie peu de Shorts : on ajoute la pertinence
}
HEADERS = {"User-Agent": "Mozilla/5.0", "Accept-Language": "en-US,en;q=0.9"}

# Familles de quiz (première correspondance gagne) : sert à voir quels FORMATS montent.
FORMATS = [
    ("emoji", r"emoji"),
    ("flags", r"\bflags?\b"),
    ("map / country", r"\bmap\b|countr|continent|a to z"),
    ("capitals", r"capital"),
    ("logos / brands", r"logo|brand"),
    ("movies / TV / anime", r"movie|film|cartoon|series|anime|disney|marvel|netflix|scene"),
    ("songs / music", r"song|music|singer|lyrics"),
    ("words / alphabet", r"\bword|alphabet|\babc\b|letter|spell"),
    ("gaming", r"video game|guess the game|gamer|minecraft|pokemon|pokémon|fortnite|roblox|mario|gta|zelda|brawl"),
    ("celebrities", r"celebrit|famous people|youtuber|footballer|player"),
    ("food", r"food|fruit|candy|snack|drink"),
    ("animals", r"animal|dog|cat\b|bird|fish"),
    ("math / logic", r"math|number|logic|iq\b"),
    ("riddles / brain", r"riddle|brain|spot the|difference|illusion"),
    ("would you rather / pick", r"would you rather|choose|pick one|this or that|mystery"),
    ("odd one out", r"odd one out"),
    ("general knowledge", r"general knowledge|trivia|quiz|questions|test"),
]
# Motifs de titres testés (BlowUp-like « title patterns »).
PATTERNS = {
    "nombre (100, 50…)": r"\b\d{2,3}\b",
    "Easy → Impossible": r"easy|medium|hard|impossible|levels?",
    "en X secondes": r"\d+\s*sec",
    "pourcentage (Only 1 %, 99 %)": r"\d+\s*%",
    "génie / IQ": r"genius|iq\b|smart",
    "« Can you … ? »": r"\bcan you\b",
    "« Guess the … »": r"\bguess (the|\d)",
    "« by … » (by emoji, by map…)": r"\bby (its |their |the )?\w+",
    "question (?)": r"\?",
    "emoji dans le titre": r"[\U0001F300-\U0001FAFF\u2600-\u27BF]",
    "mot en MAJUSCULES": r"\b[A-Z]{4,}\b",
    "séparateur « / » ou barre": r"\||/",
}
SHORT_BUCKETS = [(0, 20, "≤ 20 s"), (21, 40, "21-40 s"), (41, 60, "41-60 s"), (61, 90, "61-90 s"),
                 (91, 120, "91-120 s"), (121, 180, "2-3 min")]
LONG_BUCKETS = [(0, 300, "< 5 min"), (301, 600, "5-10 min"), (601, 900, "10-15 min"),
                (901, 1500, "15-25 min"), (1501, 10 ** 6, "> 25 min")]


# ---------- découverte (pages de recherche, sans quota) ----------

def _get(url: str) -> str:
    req = urllib.request.Request(url, headers=HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            return r.read().decode("utf-8", "replace")
    except Exception as e:  # noqa: BLE001 - réseau capricieux : on continue
        print(f"[niche] échec {url[:90]} : {e}")
        return ""


def _initial_data(html: str) -> dict:
    m = re.search(r"var ytInitialData = (\{.*?\});</script>", html)
    return json.loads(m.group(1)) if m else {}


def _walk(o, key, out):
    if isinstance(o, dict):
        if key in o:
            out.append(o[key])
        for v in o.values():
            _walk(v, key, out)
    elif isinstance(o, list):
        for v in o:
            _walk(v, key, out)
    return out


def _num(t: str) -> float:
    m = re.search(r"([\d.,]+)\s*(thousand|million|billion|[KMB]?)", t or "")
    if not m:
        return 0.0
    mult = {"": 1, "K": 1e3, "M": 1e6, "B": 1e9, "thousand": 1e3, "million": 1e6, "billion": 1e9}[m.group(2)]
    return float(m.group(1).replace(",", "")) * mult


def _age_days(t: str) -> float | None:
    """« 3 weeks ago », « 3w ago », « 2mo ago », « 1y ago »… -> jours."""
    m = re.search(r"(\d+)\s*(mi|mo|[smhdwy])", t or "")
    if not m:
        return None
    return int(m.group(1)) * {"s": 1 / 86400, "mi": 1 / 1440, "m": 1 / 1440, "h": 1 / 24, "d": 1, "w": 7,
                              "mo": 30.4, "y": 365}[m.group(2)]


def _secs(t: str) -> int | None:
    if not t:
        return None
    s = 0
    for p in t.split(":"):
        s = s * 60 + int(p)
    return s


def search_page(query: str, kind: str, window: str) -> list[dict]:
    url = ("https://www.youtube.com/results?search_query=" + urllib.parse.quote(query)
           + "&sp=" + urllib.parse.quote(SP[(kind, window)]))
    d = _initial_data(_get(url))
    out = []
    for v in _walk(d, "videoRenderer", []):  # longues, et Shorts quand on trie par vues (durée incluse)
        try:
            url = v.get("navigationEndpoint", {}).get("commandMetadata", {}).get("webCommandMetadata", {}).get("url", "")
            out.append({"id": v["videoId"], "kind": "short" if url.startswith("/shorts/") else "long",
                        "title": "".join(r["text"] for r in v["title"]["runs"]),
                        "views": _num(v.get("viewCountText", {}).get("simpleText", "")),
                        "age_days": _age_days(v.get("publishedTimeText", {}).get("simpleText", "")),
                        "duration_s": _secs(v.get("lengthText", {}).get("simpleText", "")),
                        "channel": v["ownerText"]["runs"][0]["text"],
                        "channel_url": v["ownerText"]["runs"][0]["navigationEndpoint"]["browseEndpoint"]
                        .get("canonicalBaseUrl", "")})
        except (KeyError, IndexError, ValueError):
            pass
    for v in _walk(d, "shortsLockupViewModel", []):  # étagère Shorts (sans chaîne ni durée)
        vid = (v.get("entityId") or "").replace("shorts-shelf-item-", "")
        m = re.match(r"(.*), ([\d.,]+[KMB]?) views?, (.*?) - play Short", v.get("accessibilityText", ""))
        if vid and m:
            out.append({"id": vid, "kind": "short", "title": m.group(1), "views": _num(m.group(2)),
                        "age_days": _age_days(m.group(3)), "duration_s": None, "channel": "", "channel_url": ""})
    return out


def discover(cfg: dict) -> dict[str, dict]:
    found: dict[str, dict] = {}
    for niche, queries in cfg["niches"].items():
        for q in queries:
            for kind in ("long", "short"):
                for window in cfg.get("search_windows", ["year"]) + (["relevance"] if kind == "short" else []):
                    for v in search_page(q, kind, window):
                        v.setdefault("niche", niche)
                        v.setdefault("query", q)
                        found.setdefault(v["id"], v)
                    time.sleep(0.4)
    print(f"[niche] découverte : {len(found)} vidéos ({sum(v['kind'] == 'short' for v in found.values())} Shorts)")
    return found


# ---------- enrichissement par l'API (exact, peu coûteux) ----------

def _iso_secs(d: str) -> int:
    m = re.match(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", d or "")
    if not m:
        return 0
    dd, h, mi, s = (int(x or 0) for x in m.groups())
    return dd * 86400 + h * 3600 + mi * 60 + s


def _videos(yt, ids: list[str]) -> dict[str, dict]:
    out = {}
    for i in range(0, len(ids), 50):
        r = yt.videos().list(part="snippet,statistics,contentDetails", id=",".join(ids[i:i + 50])).execute()
        for it in r.get("items", []):
            st, sn = it.get("statistics", {}), it["snippet"]
            if sn.get("liveBroadcastContent", "none") != "none":  # direct ou à venir : pas comparable
                continue
            out[it["id"]] = {"title": sn["title"], "channel": sn["channelTitle"], "channel_id": sn["channelId"],
                             "published": sn["publishedAt"], "duration_s": _iso_secs(it.get("contentDetails", {}).get("duration", "")),
                             "views": int(st.get("viewCount", 0)), "likes": int(st.get("likeCount", 0)),
                             "comments": int(st.get("commentCount", 0))}
    return out


def _is_short(v: dict, from_shorts_search: bool = False) -> bool:
    # Un Short fait ≤ 3 min (depuis le 15/10/2024, ≤ 60 s avant) ; l'API ne donne pas le format vertical.
    if from_shorts_search:
        return True
    limit = 180 if v.get("published", "") >= "2024-10-15" else 60
    return 0 < v.get("duration_s", 0) <= limit


def enrich_api(found: dict[str, dict], max_channels: int, search_budget: int, cfg: dict) -> None:
    from googleapiclient.discovery import build

    from .youtube import credentials

    yt = build("youtube", "v3", credentials=credentials(), cache_discovery=False)
    if not found and search_budget:  # scraping bloqué sur le runner : on cherche par l'API (100 unités/requête)
        qs = [q for qq in cfg["niches"].values() for q in qq][:search_budget]
        for q in qs:
            r = yt.search().list(part="id", q=q, type="video", order="viewCount", maxResults=50,
                                 publishedAfter=f"{datetime.now(timezone.utc).year}-01-01T00:00:00Z").execute()
            for it in r.get("items", []):
                found.setdefault(it["id"]["videoId"], {"id": it["id"]["videoId"], "kind": "", "query": q,
                                                         "niche": next(n for n, l in cfg["niches"].items() if q in l)})
    info = _videos(yt, list(found))
    for vid, v in list(found.items()):
        if vid not in info:
            del found[vid]
            continue
        from_shorts = v.get("kind") == "short"
        v.update(info[vid])
        v["kind"] = "short" if _is_short(v, from_shorts) else "long"

    # chaînes : abonnés + playlist des envois
    ch_ids = sorted({v["channel_id"] for v in found.values()},
                    key=lambda c: -max(v["views"] for v in found.values() if v["channel_id"] == c))[:max_channels]
    chans = {}
    for i in range(0, len(ch_ids), 50):
        r = yt.channels().list(part="statistics,contentDetails", id=",".join(ch_ids[i:i + 50])).execute()
        for it in r.get("items", []):
            chans[it["id"]] = {"subs": int(it["statistics"].get("subscriberCount", 0) or 0),
                               "uploads": it["contentDetails"]["relatedPlaylists"]["uploads"]}
    # ligne de base : 50 dernières vidéos de chaque chaîne, séparées Shorts / longues
    base_ids: dict[str, list[str]] = {}
    for cid, c in chans.items():
        try:
            r = yt.playlistItems().list(part="contentDetails", playlistId=c["uploads"], maxResults=50).execute()
            base_ids[cid] = [it["contentDetails"]["videoId"] for it in r.get("items", [])]
        except Exception as e:  # noqa: BLE001 - playlist masquée
            print(f"[niche] envois illisibles pour {cid} : {e}")
    all_base = sorted({x for l in base_ids.values() for x in l})
    base = _videos(yt, all_base)
    for cid, c in chans.items():
        c["recent"] = [(x, base[x]["views"], "short" if _is_short(base[x]) else "long")
                       for x in base_ids.get(cid, []) if x in base]
    for v in found.values():
        c = chans.get(v["channel_id"])
        v["subs"] = c["subs"] if c else None
        if c:
            same = [views for x, views, k in c["recent"] if k == v["kind"] and x != v["id"]]
            v["baseline"] = statistics.median(same) if len(same) >= 3 else None
            v["baseline_n"] = len(same)
    print(f"[niche] API : {len(found)} vidéos, {len(chans)} chaînes, {len(all_base)} vidéos de référence "
          f"(≈ {math.ceil(len(found) / 50) + math.ceil(len(chans) / 50) + len(base_ids) + math.ceil(len(all_base) / 50)}"
          " unités)")


def enrich_scrape(found: dict[str, dict], max_channels: int) -> None:
    """Repli sans API (test local) : ligne de base = médiane de l'onglet Vidéos ou Shorts de la chaîne."""
    cache: dict[str, tuple] = {}
    for v in found.values():
        if v["kind"] == "short" and not v["channel_url"]:
            try:
                o = json.loads(_get("https://www.youtube.com/oembed?format=json&url=https://www.youtube.com/shorts/"
                                    + v["id"]) or "{}")
                v["channel"] = o.get("author_name", "")
                v["channel_url"] = o.get("author_url", "").replace("https://www.youtube.com", "")
            except ValueError:
                pass
        v["channel_id"] = v["channel_url"]
        key = v["channel_url"] + ("/shorts" if v["kind"] == "short" else "/videos")
        if not v["channel_url"] or (len(cache) >= max_channels and key not in cache):
            continue
        if key not in cache:
            d = _initial_data(_get("https://www.youtube.com" + key))
            if v["kind"] == "short":
                views = [_num(x.get("accessibilityText", "").rsplit(",", 1)[-1])
                         for x in _walk(d, "shortsLockupViewModel", [])]
            else:
                views = [_num(p["text"]["content"]) for part in _walk(d, "metadataParts", []) for p in part
                         if isinstance(p, dict) and "views" in p.get("accessibilityLabel", "")]
            subs = re.findall(r"([\d.,]+[KMB]?) subscribers", json.dumps(d))
            cache[key] = (views, _num(subs[0]) if subs else None)
        views, subs = cache[key]
        v["subs"] = subs
        others = list(views)
        if v["views"] in others:
            others.remove(v["views"])
        v["baseline"] = statistics.median(others) if len(others) >= 3 else None
        v["baseline_n"] = len(others)


# ---------- métriques et rapport ----------

def _fmt_family(title: str) -> str:
    t = title.lower()
    for name, rx in FORMATS:
        if re.search(rx, t):
            return name
    return "autre"


def score(rows: list[dict]) -> None:
    now = datetime.now(timezone.utc)
    for v in rows:
        if v.get("published"):
            age_h = max((now - datetime.fromisoformat(v["published"].replace("Z", "+00:00"))).total_seconds() / 3600, 1)
        else:
            age_h = max((v.get("age_days") or 365) * 24, 1)
        v["age_days"] = round(age_h / 24, 1)
        v["vph"] = round(v["views"] / age_h, 1)
        b = v.get("baseline")
        v["outlier"] = round(v["views"] / max(b, 1000), 1) if b is not None else None
        v["vps"] = round(v["views"] / max(v["subs"], 100), 2) if v.get("subs") else None
        v["engagement"] = (round((v.get("likes", 0) + v.get("comments", 0)) / v["views"], 4)
                           if v.get("likes") is not None and v["views"] else None)
        v["format"] = _fmt_family(v["title"])
    for kind in ("short", "long"):  # rang de vitesse dans son type
        grp = sorted((v for v in rows if v["kind"] == kind), key=lambda v: v["vph"])
        for i, v in enumerate(grp):
            v["vph_rank"] = (i + 1) / len(grp)
    for v in rows:
        o = min(max(math.log10(v["outlier"]) / 2, 0), 1) if v["outlier"] else 0
        p = min(max(math.log10(v["vps"]) / 2, 0), 1) if v["vps"] else 0
        fresh = 1 if v["age_days"] < 30 else 0.5 if v["age_days"] < 90 else 0
        v["viral"] = round(40 * o + 30 * v.get("vph_rank", 0) + 20 * p + 10 * fresh)


def _med(xs):
    xs = [x for x in xs if x is not None]
    return statistics.median(xs) if xs else None


def _f(x, unit=""):
    if x is None:
        return "—"
    if x >= 1e6:
        return f"{x / 1e6:.1f} M{unit}"
    if x >= 1e3:
        return f"{x / 1e3:.0f} k{unit}"
    return f"{x:.1f}{unit}" if isinstance(x, float) and x < 100 else f"{x:.0f}{unit}"


def _table(head, lines):
    return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(map(str, l)) + " |"
                                                                       for l in lines]


def report(rows: list[dict]) -> str:
    out = [f"# Analyse de niche — quiz YouTube ({datetime.now(timezone.utc):%d/%m/%Y})", "",
           f"{len(rows)} vidéos ({sum(r['kind'] == 'short' for r in rows)} Shorts, "
           f"{sum(r['kind'] == 'long' for r in rows)} longues), {len({r.get('channel_id') for r in rows})} chaînes. "
           "Outlier = vues / médiane des dernières vidéos du même type de la chaîne. Score viral 0-100 = outlier "
           "40 + vitesse 30 + vues/abonné 20 + fraîcheur 10.", ""]
    for kind, label, buckets in (("short", "Shorts", SHORT_BUCKETS), ("long", "Longues", LONG_BUCKETS)):
        grp = [r for r in rows if r["kind"] == kind]
        if not grp:
            continue
        out += [f"## {label}", "", "### Top 15 par score viral", ""]
        top = sorted(grp, key=lambda r: -r["viral"])[:15]
        out += _table(["score", "outlier", "vues", "vues/h", "durée", "âge (j)", "format", "chaîne", "titre"],
                      [[r["viral"], f"x{r['outlier']}" if r["outlier"] else "—", _f(r["views"]), _f(r["vph"]),
                        f"{r.get('duration_s') or '—'} s", r["age_days"], r["format"], r.get("channel", "")[:22],
                        f"[{r['title'][:60].replace('|', '/')}](https://youtu.be/{r['id']})"] for r in top]) + [""]
        out += ["### Formats (familles de quiz)", "",
                "Élan = médiane outlier des vidéos de moins de 60 jours ÷ celle des plus anciennes "
                "(> 1 = le format monte).", ""]
        fams = defaultdict(list)
        for r in grp:
            fams[r["format"]].append(r)
        lines = []
        for f, l in fams.items():
            if len(l) < 3:
                continue
            new = _med(r["outlier"] for r in l if r["age_days"] < 60)
            old = _med(r["outlier"] for r in l if r["age_days"] >= 60)
            lines.append([f, len(l), _f(_med(r["outlier"] for r in l)), f"{sum((r['outlier'] or 0) >= 3 for r in l) * 100 // len(l)} %",
                          _f(_med(r["vph"] for r in l)), _f(_med(r["views"] for r in l)),
                          f"{new / old:.1f}" if new and old else "—", _med(r["viral"] for r in l)])
        out += _table(["format", "n", "outlier médian", "≥ x3", "vues/h méd.", "vues méd.", "élan", "score méd."],
                      sorted(lines, key=lambda l: -(l[7] or 0))) + [""]
        out += ["### Sujets (requêtes)", "", "Une ligne par requête : ce que donne le sujet chez tous les créateurs "
                "(récent = publié il y a moins de 90 jours).", ""]
        qs = defaultdict(list)
        for r in grp:
            qs[r.get("query", "")].append(r)
        lines = []
        for q, l in qs.items():
            if len(l) < 4:
                continue
            rec = [r for r in l if r["age_days"] < 90]
            lines.append([q, len(l), _f(_med(r["views"] for r in l)), _f(_med(r["outlier"] for r in l)),
                          _f(_med(r["vph"] for r in l)), f"{len(rec)}", _f(_med(r["views"] for r in rec)),
                          _med(r["viral"] for r in l)])
        out += _table(["sujet", "n", "vues méd.", "outlier méd.", "vues/h méd.", "récents", "vues méd. récents",
                       "score méd."], sorted(lines, key=lambda l: -(l[7] or 0))) + [""]
        out += ["### Durées", ""]
        lines = []
        for lo, hi, name in buckets:
            l = [r for r in grp if r.get("duration_s") and lo <= r["duration_s"] <= hi]
            if l:
                lines.append([name, len(l), _f(_med(r["outlier"] for r in l)), _f(_med(r["vph"] for r in l)),
                              _f(_med(r["views"] for r in l)), _med(r["viral"] for r in l)])
        out += _table(["durée", "n", "outlier médian", "vues/h méd.", "vues méd.", "score méd."], lines) + [""]
        out += ["### Motifs de titres", "", "Gain = outlier médian avec le motif ÷ sans (> 1 = le motif aide).", ""]
        lines = []
        for name, rx in PATTERNS.items():
            flags = re.IGNORECASE if name not in ("mot en MAJUSCULES",) else 0
            yes = [r["outlier"] for r in grp if r["outlier"] and re.search(rx, r["title"], flags)]
            no = [r["outlier"] for r in grp if r["outlier"] and not re.search(rx, r["title"], flags)]
            if len(yes) >= 5 and len(no) >= 5:
                lines.append([name, len(yes), _f(_med(yes)), _f(_med(no)), f"{_med(yes) / _med(no):.2f}"])
        out += _table(["motif", "n avec", "outlier avec", "outlier sans", "gain"],
                      sorted(lines, key=lambda l: -float(l[4]))) + [""]
    return "\n".join(out)


COLS = ["id", "kind", "niche", "query", "format", "title", "channel", "channel_id", "subs", "views", "likes",
        "comments", "duration_s", "age_days", "published", "baseline", "baseline_n", "outlier", "vph", "vps",
        "engagement", "viral"]


def contact_sheet(rows: list[dict], path: str, n: int = 24) -> None:
    """Planche des miniatures des meilleurs outliers (patterns visuels à regarder)."""
    from io import BytesIO

    from PIL import Image, ImageDraw

    top = sorted(rows, key=lambda r: -r["viral"])[:n]
    w, h, cols = 320, 180, 4
    sheet = Image.new("RGB", (cols * w, math.ceil(len(top) / cols) * (h + 22)), "white")
    dr = ImageDraw.Draw(sheet)
    for i, r in enumerate(top):
        try:
            data = urllib.request.urlopen(urllib.request.Request(
                f"https://i.ytimg.com/vi/{r['id']}/hqdefault.jpg", headers=HEADERS), timeout=20).read()
            im = Image.open(BytesIO(data)).convert("RGB").resize((w, h))
        except Exception:  # noqa: BLE001
            continue
        x, y = (i % cols) * w, (i // cols) * (h + 22)
        sheet.paste(im, (x, y))
        dr.text((x + 4, y + h + 4), f"{r['viral']} | x{r['outlier']} | {r['kind']} | {r['title'][:38]}", fill="black")
    sheet.save(path, quality=85)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--config", default=str(ROOT / "config" / "niche.yaml"))
    ap.add_argument("--out", default=str(ROOT / "data" / "niche"))
    ap.add_argument("--no-api", action="store_true", help="sans YouTube Data API (repli scraping, test local)")
    ap.add_argument("--sheet", help="chemin d'une planche JPG des miniatures du top")
    ap.add_argument("--only", help="ne balayer que cette famille (geo, pop…)")
    a = ap.parse_args(argv)
    cfg = yaml.safe_load(open(a.config, encoding="utf-8"))
    if a.only:
        cfg["niches"] = {a.only: cfg["niches"][a.only]}
    found = discover(cfg)
    if a.no_api:
        enrich_scrape(found, cfg.get("max_channels", 200))
    else:
        enrich_api(found, cfg.get("max_channels", 200), cfg.get("search_api_budget", 0), cfg)
    rows = [v for v in found.values() if v.get("views")]
    score(rows)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "videos.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLS, extrasaction="ignore")
        w.writeheader()
        for r in sorted(rows, key=lambda r: -r["viral"]):
            w.writerow(r)
    md = report(rows)
    (out / "report.md").write_text(md, encoding="utf-8")
    print(md)
    if a.sheet:
        contact_sheet(rows, a.sheet)


if __name__ == "__main__":
    main()
