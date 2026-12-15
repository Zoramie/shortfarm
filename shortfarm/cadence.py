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


def long_due(cfg: dict, now: datetime | None = None) -> bool:
    """La longue du jour est-elle due ? (ne dépend que du registre : utilisable par le ticker sans Pillow)"""
    now = now or datetime.now(timezone.utc)
    lf = cfg.get("longform", {})
    if not lf.get("enabled"):
        return False
    videos = ledger.videos()
    longs = [v for v in videos if v.get("quiz_type") == "long" and v.get("published_at")]
    if not longs:
        return sum(1 for v in videos if v.get("published_at")) >= lf.get("min_shorts", 10)
    # une longue refusée par le QC n'est pas retentée avant 6 h (sinon le ticker la referait toutes les 20 min)
    tries = [datetime.fromisoformat(v["created_at"]) for v in videos
             if v.get("quiz_type") == "long" and not v.get("published_at") and v.get("created_at")]
    if tries and (now - max(tries)).total_seconds() < 6 * 3600:
        return False
    last = max(datetime.fromisoformat(v["published_at"]) for v in longs)
    return (now - last).total_seconds() > lf.get("every_days", 7) * 86400 - 3600


def allowed_now(cfg: dict, now: datetime | None = None) -> tuple[bool, str]:
    """Faut-il lancer un run de publication ? Oui si un Short est dû, ou si la longue du jour est due.

    15/12 : la longue ne dépend plus d'un Short. Avant, un créneau de Short sauté = pas de longue ce jour-là.
    """
    ok, why = short_allowed(cfg, now)
    if not ok and long_due(cfg, now) and "heure creuse" not in why:
        return True, f"{why} ; la longue du jour est due, on la publie seule"
    return ok, why


def short_allowed(cfg: dict, now: datetime | None = None) -> tuple[bool, str]:
    """Décide si ce run publie un Short.

    Les cron GitHub arrivent en retard : le ticker teste toutes les ~20 min. Règle : on publie dès
    qu'un créneau fixe (slots_utc) est passé depuis moins de slot_grace_hours et qu'aucun Short n'a
    été publié depuis ce créneau. Garde-fou : au plus `limit` Shorts sur `cap_window_hours` glissantes
    (15/12 : 20 h et non 24 h ; avec 2 créneaux fixes, un Short publié en retard la veille bloquait le créneau
    suivant, ex. 14 h UTC sauté le 15/12).
    """
    now = now or datetime.now(timezone.utc)
    limit = daily_limit(cfg, now)
    quiet = cfg["cadence"].get("quiet_hours_utc", [])
    if now.hour in quiet:
        return False, f"heure creuse ({now.hour}h UTC)"
    # seuls les Shorts comptent : les vidéos longues (YouTube, TikTok) ont leur propre rythme
    times = sorted(datetime.fromisoformat(v["published_at"]) for v in ledger.videos()
                   if v.get("published_at") and v.get("quiz_type") not in NON_SHORT_TYPES)
    window = float(cfg["cadence"].get("cap_window_hours", 24)) * 3600
    last24 = [t for t in times if (now - t).total_seconds() < window]
    if len(last24) >= limit:
        return False, f"{len(last24)}/{limit} Shorts publiés sur les dernières {window / 3600:g} h"
    slot = current_slot(cfg, now)
    if slot is None:
        return False, "pas de créneau en cours"
    if times and times[-1] >= slot:
        return False, f"créneau {slot:%H}h UTC déjà servi"
    return True, f"créneau {slot:%H}h UTC, {len(last24)}/{limit} sur {window / 3600:g} h, on publie"
