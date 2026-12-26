"""Combien de Shorts publier aujourd'hui (montée en charge progressive, sous le quota API)."""
from __future__ import annotations

from datetime import datetime, timezone

from . import ledger

NON_SHORT_TYPES = {"long", "tiktok_long"}


def daily_limit(cfg: dict, now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    published = [v for v in ledger.videos() if v.get("published_at")]
    if not published:
        days = 0
    else:
        first = min(datetime.fromisoformat(v["published_at"]) for v in published)
        days = (now - first).days
    limit = 1
    for start_day, n in cfg["cadence"]["ramp"]:
        if days >= start_day:
            limit = n
    return min(limit, cfg["cadence"]["max_per_day"])


def active_slots(cfg: dict, limit: int) -> list[int]:
    """Répartit `limit` publications de façon régulière sur les créneaux disponibles."""
    slots = sorted(cfg["cadence"]["slots_utc"])
    if limit >= len(slots):
        return slots
    if limit == 1:
        return [slots[len(slots) // 2]]
    return sorted({slots[round(i * (len(slots) - 1) / (limit - 1))] for i in range(limit)})


def current_slot(cfg: dict, now: datetime) -> datetime | None:
    """Créneau fixe le plus récent (<= now) encore dans la fenêtre de tolérance, sinon None."""
    from datetime import timedelta
    grace = float(cfg["cadence"].get("slot_grace_hours", 3))
    best = None
    for h in cfg["cadence"].get("slots_utc", []):
        for d in (0, 1):
            t = (now - timedelta(days=d)).replace(hour=int(h) % 24, minute=0, second=0, microsecond=0)
            if t <= now and (now - t).total_seconds() <= grace * 3600 and (best is None or t > best):
                best = t
    return best


def shorts_allowed(cfg: dict, now: datetime | None = None) -> tuple[bool, str]:
    """Décide si ce run publie un Short.

    Les cron GitHub arrivent en retard : le ticker teste toutes les ~20 min. Règle : on publie dès
    qu'un créneau fixe (slots_utc) est passé depuis moins de slot_grace_hours et qu'aucun Short n'a
    été publié depuis ce créneau. Garde-fou : au plus `limit` Shorts sur `cap_window_hours` h glissantes
    (config : 20 h ; avec 2 créneaux fixes, un Short publié en retard la veille ne bloque plus le suivant).
    """
    now = now or datetime.now(timezone.utc)
    limit = daily_limit(cfg, now)
    quiet = cfg["cadence"].get("quiet_hours_utc", [])
    if now.hour in quiet:
        return False, f"heure creuse ({now.hour}h UTC)"
    # seuls les Shorts comptent : les vidéos longues (YouTube, TikTok) ont leur propre rythme
    times = sorted(datetime.fromisoformat(v["published_at"]) for v in ledger.videos()
                   if v.get("published_at") and v.get("quiz_type") not in NON_SHORT_TYPES)
    window = float(cfg["cadence"].get("cap_window_hours", 24))
    last24 = [t for t in times if (now - t).total_seconds() < window * 3600]
    if len(last24) >= limit:
        return False, f"{len(last24)}/{limit} Shorts publiés sur les dernières {window:g} h"
    slot = current_slot(cfg, now)
    if slot is None:
        return False, "pas de créneau en cours"
    if times and times[-1] >= slot:
        return False, f"créneau {slot:%H}h UTC déjà servi"
    return True, f"créneau {slot:%H}h UTC, {len(last24)}/{limit} sur {window:g} h, on publie"


def long_due(cfg: dict, now: datetime | None = None) -> bool:
    """Longue YouTube due (rythme longform.every_days), indépendamment des Shorts. Léger : utilisé par le ticker."""
    now = now or datetime.now(timezone.utc)
    lf = cfg.get("longform", {})
    if not lf.get("enabled"):
        return False
    # 23/12 (choix Nils : 4 longues par semaine) : jours fixes, jamais avant l'heure habituelle (midi à Paris), sinon
    # une longue partirait à minuit UTC après un jour sans vidéo
    days = lf.get("weekdays")
    if days and (now.isoweekday() not in days or now.hour < int(lf.get("from_hour_utc", 0))):
        return False
    vids = ledger.videos()
    # longue refusée par le QC (qc_failed) : pas de nouvel essai avant 6 h, sinon le ticker relance
    # un rendu de ~20 min toutes les 20 min
    retry = float(lf.get("qc_retry_hours", 6))
    for v in vids:
        if v.get("quiz_type") == "long" and v.get("status") == "qc_failed" and v.get("created_at"):
            try:
                if (now - datetime.fromisoformat(v["created_at"])).total_seconds() < retry * 3600:
                    return False
            except ValueError:
                continue
    longs = [datetime.fromisoformat(v["published_at"]) for v in vids
             if v.get("quiz_type") == "long" and v.get("published_at")]
    if not longs:
        return sum(1 for v in vids if v.get("published_at")) >= lf.get("min_shorts", 10)
    every = float(lf.get("every_days", 7))
    if days:
        # 26/12 : jours fixes = au plus une longue par jour (UTC), dès from_hour_utc. Avant, la règle
        # « every_days x 24 h - 1 h depuis la dernière » faisait glisser l'horaire : une longue sortie à 16 h
        # la veille n'était due qu'à 15 h le lendemain au lieu de midi (Paris).
        if any(t.astimezone(timezone.utc).date() == now.date() for t in longs):
            return False
        if every <= 1:
            return True
        return (now.date() - max(longs).astimezone(timezone.utc).date()).days >= every
    return (now - max(longs)).total_seconds() > every * 86400 - 3600


def tiktok_long_due(cfg: dict, now: datetime | None = None, hours: float = 22.0) -> bool:
    """TikTok long dû : aucun essai tiktok_long dans data/tiktok.csv depuis `hours` h."""
    import csv

    from .config import DATA

    now = now or datetime.now(timezone.utc)
    if not cfg.get("tiktok_long", {}).get("enabled"):
        return False
    log = DATA / "tiktok.csv"
    if not log.exists():
        return True
    with log.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r.get("quiz_type") == "tiktok_long" and r.get("posted_at"):
                try:
                    if (now - datetime.fromisoformat(r["posted_at"])).total_seconds() < hours * 3600:
                        return False
                except ValueError:
                    continue
    return True


def allowed_now(cfg: dict, now: datetime | None = None) -> tuple[bool, str]:
    """Le ticker lance publish.yml s'il y a quelque chose à faire : un Short à son créneau, OU la longue
    du jour, OU le TikTok long. 15/12 : un créneau Short sauté ne doit plus bloquer la vidéo qui rapporte."""
    ok, why = shorts_allowed(cfg, now)
    if ok:
        return ok, why
    extra = [name for name, due in (("longue YouTube", long_due(cfg, now)),
                                     ("TikTok long", tiktok_long_due(cfg, now))) if due]
    if extra:
        return True, f"pas de Short ({why}) mais {' + '.join(extra)} à publier"
    return False, why
