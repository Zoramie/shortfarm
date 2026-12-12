"""Publication sur TikTok via l'API Buffer (Shorts republiés, et toute vidéo verticale : `post(dict(path=..., caption=..., run_id=...), cfg)`) (https://developers.buffer.com).

Activé seulement si la variable d'environnement BUFFER_API_KEY est présente et `tiktok.enabled` est vrai.
Étapes : upload du MP4 (protocole tus, une seule requête < 100 Mo) -> attente « ready » -> createPost.
Chaque essai est journalisé dans data/tiktok.csv (run_id, youtube_id, buffer_post_id, statut).
Ne lève jamais d'exception : TikTok est un bonus, il ne doit pas casser la publication YouTube.
"""
from __future__ import annotations

import base64
import csv
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from .config import DATA

API = "https://api.buffer.com"
UPLOAD = "https://uploads.buffer.com/uploads"
LOG = DATA / "tiktok.csv"
LOG_FIELDS = ["posted_at", "run_id", "youtube_id", "quiz_type", "title", "asset_id", "buffer_post_id", "status", "error"]


def _b64(s: str) -> str:
    return base64.b64encode(s.encode()).decode()


def _gql(key: str, query: str, variables: dict) -> dict:
    import requests

    r = requests.post(API, json={"query": query, "variables": variables},
                      headers={"Authorization": f"Bearer {key}"}, timeout=60)
    r.raise_for_status()
    body = r.json()
    if body.get("errors"):
        raise RuntimeError(body["errors"][0].get("message", str(body["errors"])))
    return body["data"]


def _upload(key: str, org: str, path: Path) -> str:
    import requests

    data = path.read_bytes()
    r = requests.post(UPLOAD, data=data, timeout=300, headers={
        "Authorization": f"Bearer {key}",
        "Tus-Resumable": "1.0.0",
        "Content-Type": "application/offset+octet-stream",
        "Upload-Length": str(len(data)),
        "Upload-Metadata": f"filename {_b64(path.name)},organizationId {_b64(org)}",
    })
    if r.status_code not in (200, 201):
        raise RuntimeError(f"upload {r.status_code}: {r.text[:300]}")
    body = r.json()
    return body["id"] if body.get("status", "").lower() != "ready" else body["id"] + "|ready"


def _wait_ready(key: str, org: str, asset_id: str, max_wait: float = 300) -> None:
    # assets renvoie une connexion GraphQL : on lit edges.node
    q = ("query($org: OrganizationId!, $ids: [AssetId!]!) { assets(input: {organizationId: $org, ids: $ids}) "
         "{ edges { node { id status } } } }")
    delay, waited = 5.0, 0.0
    while waited < max_wait:
        try:
            conn = _gql(key, q, {"org": org, "ids": [asset_id]}).get("assets") or {}
            assets = [e["node"] for e in conn.get("edges") or []]
        except Exception as e:  # schéma inattendu : on laisse le temps au traitement puis on publie
            print(f"[tiktok] état de l'asset illisible ({e}), attente fixe de 45 s")
            time.sleep(45)
            return
        st = (assets[0].get("status") if assets else "") or ""
        if st.lower() == "ready":
            return
        if st.lower() == "failed":
            raise RuntimeError("asset failed")
        time.sleep(delay)
        waited += delay
        delay = min(delay * 2, 60)


def caption(short: dict, cfg: dict) -> str:
    """Légende TikTok pensée pour la recherche TikTok : mots-clés en 1re ligne, 4-5 hashtags de niche, pas de #fyp."""
    if short.get("caption"):  # légende déjà prête (ex. TikTok long)
        return str(short["caption"])[:2000]
    from .metadata import TOPIC
    meta = short.get("meta") or {}
    title = meta.get("title") or short.get("title") or ""
    qtype = (short.get("quiz") or {}).get("type") or short.get("quiz_type") or "mixed"
    topic, kws = TOPIC.get(qtype, TOPIC["mixed"])
    keywords = " • ".join(dict.fromkeys([topic.lower(), *kws[:2], "geography quiz"]))
    niche = ["#" + k.replace(" ", "") for k in kws[:2]]
    base = cfg.get("tiktok", {}).get("hashtags", "#geographyquiz #quiz #geography")
    tags = " ".join(dict.fromkeys(niche + base.split()))
    return f"{title}\n{keywords}\nComment your score 👇 Follow for a new quiz every day!\n{tags}"[:2000]


def _log(row: dict) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    new = not LOG.exists()
    with open(LOG, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=LOG_FIELDS, extrasaction="ignore")
        if new:
            w.writeheader()
        w.writerow(row)


def post(short: dict, cfg: dict) -> str | None:
    tcfg = cfg.get("tiktok") or {}
    key = os.environ.get("BUFFER_API_KEY", "").strip()
    if not key or not tcfg.get("enabled"):
        return None
    if tcfg.get("skip_silent", True) and str(short.get("music", "")).lower() == "none" and not short.get("caption"):
        return None  # décision équipe 12/12 : jamais de vidéo muette sur TikTok (bras music=none = YouTube seulement)
    org, channel = tcfg.get("organization_id"), tcfg.get("channel_id")
    row = {"posted_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "run_id": short.get("run_id", ""), "youtube_id": short.get("youtube_id", ""),
           "quiz_type": short.get("quiz_type", ""), "title": (short.get("meta") or {}).get("title", "")}
    try:
        path = Path(short["path"])
        asset = _upload(key, org, path)
        ready = asset.endswith("|ready")
        asset = asset.removesuffix("|ready")
        row["asset_id"] = asset
        if not ready:
            _wait_ready(key, org, asset)
        m = """mutation($input: CreatePostInput!) { createPost(input: $input) {
                 ... on PostActionSuccess { post { id } }
                 ... on MutationError { message } } }"""
        inp = {"text": caption(short, cfg), "channelId": channel, "schedulingType": "automatic",
               "mode": tcfg.get("mode", "shareNow"),
               "assets": [{"video": {"id": asset, "metadata": {"thumbnailOffset": int(tcfg.get("thumbnail_ms", 1500))}}}]}
        res = _gql(key, m, {"input": inp})["createPost"]
        if res.get("message"):
            raise RuntimeError(res["message"])
        row.update(buffer_post_id=res["post"]["id"], status="sent")
        print(f"[tiktok] envoyé à Buffer : post {row['buffer_post_id']}")
        return row["buffer_post_id"]
    except Exception as e:
        row.update(status="failed", error=str(e)[:300])
        print(f"[tiktok] échec ignoré : {e}")
        return None
    finally:
        _log(row)
