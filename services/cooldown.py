from __future__ import annotations

from datetime import timedelta

from ..db import col, db, now, transactional


def seconds_to_midnight(t) -> int:
    nxt = (t + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return int((nxt - t).total_seconds()) + 1


@transactional
async def _use(tx, ref, cooldown, limit, t):
    snap = await ref.get(transaction=tx)
    d = snap.to_dict() if snap.exists else {}
    day = t.strftime("%Y%m%d")
    count = d.get("count", 0) if d.get("day") == day else 0
    last = d.get("last_at")
    if last and cooldown and (t - last).total_seconds() < cooldown:
        return False, "cooldown", int(cooldown - (t - last).total_seconds()) + 1
    if limit and count >= limit:
        return False, "limit", seconds_to_midnight(t)
    tx.set(ref, {"last_at": t, "day": day, "count": count + 1})
    return True, "", 0


async def use_action(key: str, cooldown: int = 0, limit: int | None = None) -> tuple[bool, str, int]:
    """Atomically consume a cooldown slot. key e.g. 'u123_rob'. Returns (ok, reason, retry_after_s)."""
    return await _use(db().transaction(), col("user_actions").document(key), cooldown, limit, now())


async def peek_action(key: str, cooldown: int = 0, limit: int | None = None) -> dict:
    s = await col("user_actions").document(key).get()
    d = s.to_dict() if s.exists else {}
    t = now()
    day = t.strftime("%Y%m%d")
    count = d.get("count", 0) if d.get("day") == day else 0
    last = d.get("last_at")
    cd = max(0, int(cooldown - (t - last).total_seconds())) if (last and cooldown) else 0
    return {"cooldown_left": cd, "used_today": count, "limit": limit,
            "limit_reached": bool(limit and count >= limit)}
