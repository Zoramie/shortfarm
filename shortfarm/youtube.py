"""Publication (YouTube Data API v3) et collecte des statistiques (Data API + YouTube Analytics API v2)."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from . import ledger
from .config import env

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]


def credentials():
    from google.oauth2.credentials import Credentials

    return Credentials(
        token=None,
        refresh_token=env("YT_REFRESH_TOKEN"),
        token_uri="https://oauth2.googleapis.com/token",
        client_id=env("YT_CLIENT_ID"),
        client_secret=env("YT_CLIENT_SECRET"),
        scopes=SCOPES,
    )


def upload(short: dict, cfg: dict) -> str:
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    ch = cfg["channel"]
    yt = build("youtube", "v3", credentials=credentials(), cache_discovery=False)
    body = {
        "snippet": {
            "title": short["meta"]["title"],
            "description": short["meta"]["description"],
            "tags": short["meta"]["tags"],
            "categoryId": str(ch["category_id"]),
            "defaultLanguage": ch["language"],
            "defaultAudioLanguage": ch["language"],
        },
        "status": {
            "privacyStatus": ch["privacy"],
            "selfDeclaredMadeForKids": bool(ch["made_for_kids"]),
            # présentatrice IA (visage + voix réalistes) : à déclarer, sinon risque de sanction YouTube
            "containsSyntheticMedia": bool(short.get("synthetic") or ch.get("contains_synthetic_media", False)),
        },
    }
    media = MediaFileUpload(str(short["path"]), mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True)
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    vid = resp["id"]
    now = datetime.now(timezone.utc)
    ledger.update_video(short["run_id"], youtube_id=vid, status="published",
                        published_at=now.isoformat(timespec="seconds"), publish_slot=f"{now.hour:02d}h UTC")
    from . import gitsync

    gitsync.push_ledger(f"ledger: {short.get('quiz_type', 'short')} {vid}")  # tout de suite, avant la miniature
    if short.get("thumb"):
        import time

        # Juste après l'envoi, YouTube répond souvent 404 « video not found » le temps de l'indexer :
        # on réessaie quelques fois (12/12 : miniature perdue sur la longue EQQklaDO15k).
        for attempt in range(6):
            try:
                yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(short["thumb"]))).execute()
                print("[upload] miniature posée")
                break
            except Exception as e:  # 404 = pas encore indexée ; 403 = chaîne non vérifiée par téléphone
                if "404" in str(e) and attempt < 5:
                    time.sleep(20 * (attempt + 1))
                    continue
                print(f"[upload] miniature refusée : {e}")
                break
    print(f"[upload] https://youtube.com/{'watch?v=' if short.get('quiz_type') == 'long' else 'shorts/'}{vid}")
    return vid


def fetch_stats(days_back: int = 60) -> int:
    """Ajoute une ligne de stats par vidéo publiée (vues, likes, commentaires, rétention...)."""
    from googleapiclient.discovery import build

    creds = credentials()
    ids = [v["youtube_id"] for v in ledger.videos() if v.get("youtube_id")]
    if not ids:
        print("[stats] aucune vidéo publiée")
        return 0
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    yta = build("youtubeAnalytics", "v2", credentials=creds, cache_discovery=False)

    basic = {}
    for i in range(0, len(ids), 50):
        r = yt.videos().list(part="statistics", id=",".join(ids[i:i + 50])).execute()
        for it in r.get("items", []):
            basic[it["id"]] = it["statistics"]

    adv = {}
    start = (date.today() - timedelta(days=days_back)).isoformat()
    for i in range(0, len(ids), 200):
        try:
            r = yta.reports().query(
                ids="channel==MINE", startDate=start, endDate=date.today().isoformat(),
                metrics="views,averageViewDuration,averageViewPercentage,subscribersGained,shares",
                dimensions="video", filters="video==" + ",".join(ids[i:i + 200]), maxResults=200,
            ).execute()
            for row in r.get("rows", []):
                adv[row[0]] = row[1:]
            print(f"[stats] Analytics : {len(r.get('rows', []))} vidéo(s) avec rétention")
        except Exception as e:
            print(f"[stats] Analytics indisponible pour ce lot : {e}")

    if not adv:  # diagnostic : la chaîne a-t-elle des données Analytics, tous jours confondus ?
        try:
            r = yta.reports().query(ids="channel==MINE", startDate=start, endDate=date.today().isoformat(),
                                    metrics="views,averageViewPercentage", dimensions="day").execute()
            print(f"[stats] Analytics par jour : {r.get('rows', [])[-5:]}")
        except Exception as e:
            print(f"[stats] Analytics par jour indisponible : {e}")

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for vid in ids:
        b, a = basic.get(vid, {}), adv.get(vid)
        ledger.log_stat({
            "fetched_at": now, "youtube_id": vid,
            "views": b.get("viewCount", 0), "likes": b.get("likeCount", 0), "comments": b.get("commentCount", 0),
            "avg_view_duration_s": a[1] if a else "", "avg_view_pct": a[2] if a else "",
            "subs_gained": a[3] if a else "", "shares": a[4] if a else "",
        })
    print(f"[stats] {len(ids)} vidéos mises à jour")
    return len(ids)
