"""Combien de Shorts publier aujourd'hui (montée en charge progressive, sous le quota API)."""
from __future__ import annotations

from datetime import datetime, timezone

from . import ledger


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
    now = datetime.now(timezone.utc)
    today = now.date().isoformat()
    done = sum(1 for v in ledger.videos() if (v.get("published_at") or "").startswith(today))
    limit = daily_limit(cfg, now)
    active = active_slots(cfg, limit)
    past = [s for s in cfg["cadence"]["slots_utc"] if s <= now.hour]
    slot = max(past) if past else None
    if done >= limit:
        return False, f"{done}/{limit} Shorts déjà publiés aujourd'hui"
    if slot not in active:
        return False, f"créneau {slot}h UTC inactif aujourd'hui (actifs : {active})"
    return True, f"{done}/{limit} publiés, créneau {slot}h UTC actif"
