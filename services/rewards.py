from __future__ import annotations

from ..db import col, db, now, transactional
from .settings import get_settings
from .wallet import AlreadyDone, lref, read_balance, stage


@transactional
async def _game_tx(tx, uid, amount, cap, key, game, group_id, day):
    led = await lref(key).get(transaction=tx)
    if led.exists:
        raise AlreadyDone()
    cref = col("daily_caps").document(f"{uid}_{day}")
    cs = await cref.get(transaction=tx)
    used = (cs.to_dict() or {}).get("amount", 0) if cs.exists else 0
    grant = max(0, min(amount, cap - used))
    if grant <= 0:
        return 0
    bal = await read_balance(tx, uid)
    tx.set(cref, {"user_id": uid, "day": day, "amount": used + grant})
    stage(tx, uid, bal, grant, f"game_{game}", txid=key, group_id=group_id, meta={"game": game, "requested": amount})
    return grant


async def reward_game(uid: int, amount: int, game: str, key: str, group_id: int | None = None) -> int:
    """Pay a game reward exactly once per key, honouring the owner's per-user daily cap.
    Returns Yen actually granted (0 if capped / already paid / amount<=0)."""
    if amount <= 0:
        return 0
    s = await get_settings()
    t = now()
    try:
        return await _game_tx(db().transaction(), uid, int(amount), int(s["game_reward_cap_daily"]),
                              f"game_{key}_{uid}", game, group_id, t.strftime("%Y%m%d"))
    except AlreadyDone:
        return 0
