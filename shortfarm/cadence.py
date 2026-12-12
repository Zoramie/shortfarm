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


def allowed_now(cfg: dict) -> tuple[bool, str]:
    """Décide si ce run planifié publie.

    Les cron GitHub arrivent souvent avec plusieurs heures de retard : on ne se fie
    donc pas à l'heure du run. Règle : au plus `limit` Shorts sur 24 h glissantes,
    espacés d'au moins min_gap_factor x (24 h / limit).
    """
    now = datetime.now(timezone.utc)
    limit = daily_limit(cfg, now)
    quiet = cfg["cadence"].get("quiet_hours_utc", [])
    if now.hour in quiet:
        return False, f"heure creuse ({now.hour}h UTC)"
    # seuls les Shorts comptent : les vidéos longues (YouTube, TikTok) ont leur propre rythme hebdo/quotidien
    times = sorted(datetime.fromisoformat(v["published_at"]) for v in ledger.videos()
                   if v.get("published_at") and v.get("quiz_type") not in NON_SHORT_TYPES)
    last24 = [t for t in times if (now - t).total_seconds() < 86400]
    if len(last24) >= limit:
        return False, f"{len(last24)}/{limit} Shorts publiés sur les dernières 24 h"
    gap_h = cfg["cadence"].get("min_gap_factor", 0.5) * 24 / limit
    if times and (now - times[-1]).total_seconds() < gap_h * 3600:
        since = (now - times[-1]).total_seconds() / 3600
        return False, f"dernier Short il y a {since:.1f} h (< {gap_h:.1f} h)"
    return True, f"{len(last24)}/{limit} sur 24 h, on publie"
