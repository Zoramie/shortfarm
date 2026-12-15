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


def allowed_now(cfg: dict, now: datetime | None = None) -> tuple[bool, str]:
    """Décide si ce run publie.

    Les cron GitHub arrivent en retard : le ticker teste toutes les ~20 min. Règle : on publie dès
    qu'un créneau fixe (slots_utc) est passé depuis moins de slot_grace_hours et qu'aucun Short n'a
    été publié depuis ce créneau. Garde-fou : au plus `limit` Shorts sur 24 h glissantes.
    """
    now = now or datetime.now(timezone.utc)
    limit = daily_limit(cfg, now)
    quiet = cfg["cadence"].get("quiet_hours_utc", [])
    if now.hour in quiet:
        return False, f"heure creuse ({now.hour}h UTC)"
    # seuls les Shorts comptent : les vidéos longues (YouTube, TikTok) ont leur propre rythme
    times = sorted(datetime.fromisoformat(v["published_at"]) for v in ledger.videos()
                   if v.get("published_at") and v.get("quiz_type") not in NON_SHORT_TYPES)
    last24 = [t for t in times if (now - t).total_seconds() < 86400]
    if len(last24) >= limit:
        return False, f"{len(last24)}/{limit} Shorts publiés sur les dernières 24 h"
    slot = current_slot(cfg, now)
    if slot is None:
        return False, "pas de créneau en cours"
    if times and times[-1] >= slot:
        return False, f"créneau {slot:%H}h UTC déjà servi"
    return True, f"créneau {slot:%H}h UTC, {len(last24)}/{limit} sur 24 h, on publie"
