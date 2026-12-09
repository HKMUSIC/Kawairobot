"""Passive group-chat reader: rolling in-memory log (last messages + audio files) for context. Lost on restart."""
from __future__ import annotations

import logging
import time
from collections import defaultdict, deque

from aiogram import BaseMiddleware

from . import gaali, groups

log = logging.getLogger("kawaii.chatlog")
GROUPS = {"group", "supergroup"}
LOG: dict[int, deque] = defaultdict(lambda: deque(maxlen=60))
SONGS: deque = deque(maxlen=300)


def add(m) -> str | None:
    u = m.from_user
    if not u or u.is_bot or m.via_bot:
        return None
    txt = (m.text or m.caption or "").strip()
    if txt.startswith("/"):
        return None
    if m.audio:
        a = m.audio
        title = a.title or (a.file_name or "").rsplit(".", 1)[0] or "unknown"
        SONGS.append({"key": a.file_unique_id, "title": title, "artist": a.performer or "", "chat_id": m.chat.id,
                      "chat": m.chat.title or str(m.chat.id), "by": u.first_name or "", "ts": time.time()})
        txt = txt or f"[song bheja: {title}]"
    elif not txt:
        txt = "[photo]" if m.photo else "[sticker]" if m.sticker else "[voice]" if m.voice else ""
    if txt:
        LOG[m.chat.id].append((u.first_name or "user", txt[:200]))
        return txt
    return None


def context(chat_id: int, n: int = 35) -> str:
    rows = list(LOG.get(chat_id, ()))[:-1][-n:]      # last row is the message being answered
    if not rows:
        return ""
    return ("\nRecent group chat, oldest first (you silently read it; use it to answer questions about what was said, "
            "do not repeat it unless asked):\n" + "\n".join(f"{a}: {t}" for a, t in rows))


class LogMiddleware(BaseMiddleware):
    async def __call__(self, handler, event, data):
        try:
            if event.chat.type in GROUPS and (await groups.get_gs(event.chat.id)).get("chatbot"):
                txt = add(event)
                if txt:
                    await gaali.learn(txt)
        except Exception:  # noqa: BLE001  logging must never break a handler
            log.debug("chatlog failed", exc_info=True)
        return await handler(event, data)
        
