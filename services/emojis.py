"""Owner-taught premium (custom) emoji. Works because the bot owner has Telegram Premium (Bot API 9.4+)."""
from __future__ import annotations

import logging
import random
import re
import time

from aiogram.exceptions import TelegramBadRequest

from ..db import col

log = logging.getLogger("kawaii.emoji")
LINK_RE = re.compile(r"t\.me/(addemoji|addstickers)/([A-Za-z0-9_]+)", re.I)
VS = "\ufe0f"
MAX_PER_MSG = 3
_map: dict[str, list[str]] | None = None
_rx: re.Pattern | None = None
_off_until = 0.0


def _doc():
    return col("owner_settings").document("kawaii_emoji")


async def load() -> None:
    global _map, _rx
    if _map is not None:
        return
    _map = {}
    for i in ((await _doc().get()).to_dict() or {}).get("items", []):
        _map.setdefault(i["e"], []).append(i["id"])
    keys = sorted(_map, key=len, reverse=True)
    _rx = re.compile("(" + "|".join(re.escape(k) for k in keys) + ")" + VS + "?") if keys else None


async def add(pairs: list[tuple[str, str]]) -> int:
    """pairs = (emoji char, custom_emoji_id). Returns how many were new."""
    global _map
    items = ((await _doc().get()).to_dict() or {}).get("items", [])
    have = {i["id"] for i in items}
    new = [{"e": e.replace(VS, ""), "id": i} for e, i in pairs if e and i not in have]
    await _doc().set({"items": (items + new)[-1500:]}, merge=True)
    _map = None
    return len(new)


def deco(text: str) -> str:
    if not _rx or time.time() < _off_until:
        return text
    n = 0

    def rep(mo: re.Match) -> str:
        nonlocal n
        if n >= MAX_PER_MSG:
            return mo.group(0)
        n += 1
        return f'<tg-emoji emoji-id="{random.choice(_map[mo.group(1)])}">{mo.group(1)}</tg-emoji>'

    return _rx.sub(rep, text)


async def reply(m, text: str, **kw):
    """m.reply with premium emoji; if Telegram refuses them, resend plain and pause for 10 min."""
    global _off_until
    try:
        await load()
    except Exception:  # noqa: BLE001
        log.debug("emoji load failed", exc_info=True)
    out = deco(text)
    if out != text:
        try:
            return await m.reply(out, **kw)
        except TelegramBadRequest as e:
            _off_until = time.time() + 600
            log.warning("custom emoji refused (owner Premium?): %s", e)
    return await m.reply(text, **kw)
  
