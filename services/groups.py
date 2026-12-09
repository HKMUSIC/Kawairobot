"""Group registry + per-group settings (cached)."""
from __future__ import annotations

import copy
import time

from aiogram.types import Chat

from ..db import col, now

GROUP_DEFAULTS = {
    "antispam": {"enabled": False, "limit": 6, "window": 8, "mute_minutes": 10},
    "antilink": {"enabled": False},
    "chatbot": False,
    "rage": False,
    "filters": [], "locks": [], "rules": "", "warn_limit": 3, "warn_action": "mute",
    "quiz": {"enabled": False, "interval_min": None, "duration_min": None, "difficulty": None,
             "reward": None, "bonus": None, "overlap": False, "fixed_times": [], "tz_offset_min": 0},
}

_cache: dict[int, tuple[float, dict]] = {}
_seen_groups: set[int] = set()
_seen_members: set[tuple[int, int]] = set()


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


async def get_gs(gid: int, fresh: bool = False) -> dict:
    hit = _cache.get(gid)
    if hit and not fresh and time.time() - hit[0] < 30:
        return hit[1]
    snap = await col("group_settings").document(str(gid)).get()
    data = _merge(GROUP_DEFAULTS, snap.to_dict() if snap.exists else {})
    _cache[gid] = (time.time(), data)
    return data


async def patch_gs(gid: int, patch: dict) -> None:
    await col("group_settings").document(str(gid)).set({**patch, "group_id": gid, "updated_at": now()}, merge=True)
    _cache.pop(gid, None)


async def touch_group(chat: Chat, joined: bool = False) -> None:
    if joined or chat.id not in _seen_groups:
        data = {"group_id": chat.id, "title": chat.title, "type": chat.type, "username": chat.username,
                "last_seen": now(), "active": True}
        if joined:
            data["added_at"] = now()
        await col("groups").document(str(chat.id)).set(data, merge=True)
        _seen_groups.add(chat.id)


async def touch_member(gid: int, uid: int) -> None:
    if (gid, uid) not in _seen_members:
        await col("user_group_stats").document(f"{gid}_{uid}").set(
            {"group_id": gid, "user_id": uid, "last_seen": now()}, merge=True)
        _seen_members.add((gid, uid))
        
