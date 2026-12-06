from __future__ import annotations

import time

from ..data.content import DEFAULT_SETTINGS
from ..db import col, now

_cache: dict = {"t": 0.0, "d": None}
_DOC = "global"


async def get_settings() -> dict:
    if _cache["d"] is not None and time.time() - _cache["t"] < 15:
        return _cache["d"]
    snap = await col("owner_settings").document(_DOC).get(timeout=15)
    stored = snap.to_dict() if snap.exists else {}
    data = {**DEFAULT_SETTINGS, **stored}
    _cache.update(t=time.time(), d=data)
    return data


async def set_setting(key: str, value, owner_id: int | None = None) -> None:
    await col("owner_settings").document(_DOC).set(
        {key: value, "updated_at": now(), "updated_by": owner_id}, merge=True)
    _cache["d"] = None


def invalidate() -> None:
    _cache["d"] = None
