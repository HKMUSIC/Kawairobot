from __future__ import annotations

import logging
import re
import time
from collections import defaultdict, deque
from datetime import timedelta

from aiogram import BaseMiddleware
from aiogram.exceptions import TelegramAPIError
from aiogram.types import CallbackQuery, Message

from .config import get_config
from .db import now
from .fonts import sc
from .services import groups, moderation as mod
from .services.settings import get_settings
from .services.wallet import touch_user

log = logging.getLogger(__name__)
_URL = re.compile(r"(https?://|www\.|t\.me/|telegram\.me/)", re.I)


class MaintenanceMiddleware(BaseMiddleware):
    async def __call__(self, handler, event, data):
        user = getattr(event, "from_user", None)
        if user and user.id != get_config().owner_id and (await get_settings())["maintenance"]:
            text = sc("🛠️ KAWAII is under maintenance. Please try again soon!")
            if isinstance(event, CallbackQuery):
                await event.answer(text, show_alert=True)
            elif isinstance(event, Message) and (event.text or "").startswith("/"):
                await event.answer(text)
            return
        return await handler(event, data)


class ThrottleMiddleware(BaseMiddleware):
    """Drops rapid repeats: 1 command / 0.8s per user, and identical button taps within 1.2s."""

    def __init__(self):
        self.last: dict = {}

    async def __call__(self, handler, event, data):
        user = getattr(event, "from_user", None)
        if not user:
            return await handler(event, data)
        t = time.monotonic()
        if isinstance(event, CallbackQuery):
            key, gap = (user.id, event.data, "cb"), 1.2
        elif isinstance(event, Message) and (event.text or "").startswith("/"):
            key, gap = (user.id, "cmd"), 0.8
        else:
            return await handler(event, data)
        if t - self.last.get(key, 0) < gap:
            if isinstance(event, CallbackQuery):
                await event.answer()
            return
        self.last[key] = t
        if len(self.last) > 20000:
            self.last = {k: v for k, v in self.last.items() if t - v < 5}
        return await handler(event, data)


class TrackerMiddleware(BaseMiddleware):
    async def __call__(self, handler, event, data):
        try:
            user = getattr(event, "from_user", None)
            if user and not user.is_bot:
                await touch_user(user)
            chat = event.chat if isinstance(event, Message) else (event.message.chat if isinstance(event, CallbackQuery) and event.message else None)
            if chat and chat.type in ("group", "supergroup") and user:
                await groups.touch_group(chat)
                await groups.touch_member(chat.id, user.id)
        except Exception:
            log.exception("tracker failed")
        return await handler(event, data)


class ProtectionMiddleware(BaseMiddleware):
    """Anti-spam / anti-link / word filters for group messages from non-admins."""

    def __init__(self):
        self.hist: dict = defaultdict(deque)

    async def __call__(self, handler, event: Message, data):
        if event.chat.type not in ("group", "supergroup") or not event.from_user or event.sender_chat:
            return await handler(event, data)
        bot = data["bot"]
        gs = await groups.get_gs(event.chat.id)
        text = (event.text or event.caption or "")
        violation = None
        if gs["filters"] and any(w in text.lower() for w in gs["filters"]):
            violation = "filter"
        elif gs["antilink"]["enabled"] and (_URL.search(text) or any(e.type in ("url", "text_link") for e in (event.entities or event.caption_entities or []))):
            violation = "link"
        elif gs["antispam"]["enabled"]:
            q = self.hist[(event.chat.id, event.from_user.id)]
            t = time.monotonic()
            q.append(t)
            while q and t - q[0] > gs["antispam"]["window"]:
                q.popleft()
            if len(q) > gs["antispam"]["limit"]:
                violation = "spam"
        if violation and not await mod.is_chat_admin(bot, event.chat.id, event.from_user.id, cached=True) \
                and not await mod.is_mod(event.chat.id, event.from_user.id, "warn"):
            try:
                await event.delete()
                if violation == "spam" and await mod.bot_can(bot, event.chat.id, "can_restrict_members"):
                    await bot.restrict_chat_member(event.chat.id, event.from_user.id, permissions=mod.MUTED,
                                                   until_date=now() + timedelta(minutes=gs["antispam"]["mute_minutes"]))
                    self.hist[(event.chat.id, event.from_user.id)].clear()
                    await mod.log_action(event.chat.id, (await bot.get_me()).id, event.from_user.id, "antispam-mute")
                    await bot.send_message(event.chat.id, sc("🚫 Spam detected - user muted temporarily."))
                elif violation == "link":
                    await bot.send_message(event.chat.id, sc("🔗 Links are not allowed in this group."))
            except TelegramAPIError:
                pass
            return
        return await handler(event, data)
