"""Permission checks (always against live Telegram data) + moderation log + warnings."""
from __future__ import annotations

import re
import time

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import ChatMemberAdministrator, ChatMemberOwner, ChatPermissions

from ..db import col, db, now, transactional

MOD_PERMS = {"ban", "mute", "warn", "purge", "filter", "lock", "welcome"}
_admin_cache: dict[tuple[int, int], tuple[float, bool]] = {}


async def is_chat_admin(bot: Bot, gid: int, uid: int, cached: bool = False) -> bool:
    if cached:
        hit = _admin_cache.get((gid, uid))
        if hit and time.time() - hit[0] < 30:
            return hit[1]
    try:
        m = await bot.get_chat_member(gid, uid)
        ok = isinstance(m, (ChatMemberOwner, ChatMemberAdministrator))
    except TelegramAPIError:
        ok = False
    _admin_cache[(gid, uid)] = (time.time(), ok)
    return ok


async def is_mod(gid: int, uid: int, perm: str) -> bool:
    s = await col("group_admins").document(f"{gid}_{uid}").get()
    return bool(s.exists and perm in s.to_dict().get("perms", []))


async def can(bot: Bot, gid: int, uid: int, perm: str) -> bool:
    """Telegram admins pass; explicitly authorised moderators pass only for their granted perms."""
    return await is_chat_admin(bot, gid, uid) or await is_mod(gid, uid, perm)


async def bot_member(bot: Bot, gid: int):
    me = await bot.get_me()
    m = await bot.get_chat_member(gid, me.id)
    return m if isinstance(m, ChatMemberAdministrator) else None


async def bot_can(bot: Bot, gid: int, right: str) -> bool:
    try:
        m = await bot_member(bot, gid)
    except TelegramAPIError:
        return False
    return bool(m and getattr(m, right, False))


async def log_action(gid: int, actor: int, target: int | None, action: str, reason: str = "", **extra) -> None:
    await col("moderation_logs").document().set(
        {"group_id": gid, "actor_id": actor, "target_id": target, "action": action, "reason": reason,
         "created_at": now(), **extra})


_DUR = re.compile(r"^(\d+)([smhdw])$")
_UNIT = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}


def parse_short_duration(tok: str) -> int | None:
    m = _DUR.match(tok.lower())
    return int(m.group(1)) * _UNIT[m.group(2)] if m else None


MUTED = ChatPermissions(can_send_messages=False, can_send_audios=False, can_send_documents=False,
                        can_send_photos=False, can_send_videos=False, can_send_video_notes=False,
                        can_send_voice_notes=False, can_send_polls=False, can_send_other_messages=False,
                        can_add_web_page_previews=False)


@transactional
async def _warn_tx(tx, gid, uid, by, reason):
    ref = col("warnings").document(f"{gid}_{uid}")
    s = await ref.get(transaction=tx)
    d = s.to_dict() if s.exists else {}
    reasons = (d.get("reasons", []) + [{"by": by, "reason": reason, "at": now()}])[-10:]
    count = d.get("count", 0) + 1
    tx.set(ref, {"group_id": gid, "user_id": uid, "count": count, "reasons": reasons, "updated_at": now()})
    return count


async def add_warning(gid: int, uid: int, by: int, reason: str) -> int:
    return await _warn_tx(db().transaction(), gid, uid, by, reason)


async def get_warnings(gid: int, uid: int) -> dict:
    s = await col("warnings").document(f"{gid}_{uid}").get()
    return s.to_dict() if s.exists else {"count": 0, "reasons": []}


async def reset_warnings(gid: int, uid: int) -> None:
    await col("warnings").document(f"{gid}_{uid}").delete()


# ---- lock types -> permission flags
LOCKS = {
    "messages": ["can_send_messages"],
    "media": ["can_send_photos", "can_send_videos", "can_send_audios", "can_send_documents",
              "can_send_video_notes", "can_send_voice_notes"],
    "stickers": ["can_send_other_messages"],
    "polls": ["can_send_polls"],
    "links": ["can_add_web_page_previews"],
    "invite": ["can_invite_users"],
    "pin": ["can_pin_messages"],
    "info": ["can_change_info"],
}


async def set_lock(bot: Bot, gid: int, kind: str, locked: bool) -> None:
    chat = await bot.get_chat(gid)
    cur = (chat.permissions or ChatPermissions()).model_dump()
    for flag in LOCKS[kind]:
        cur[flag] = not locked
    await bot.set_chat_permissions(gid, ChatPermissions(**{k: v for k, v in cur.items() if v is not None}),
                                   use_independent_chat_permissions=True)
