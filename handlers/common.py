from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

from aiogram import Bot
from aiogram.types import CallbackQuery, Chat, Message, User

from ..services.wallet import get_user_doc, resolve_username, touch_user


_BG: set = set()


def spawn(coro) -> asyncio.Task:
    """create_task that keeps a strong reference (bare tasks can be garbage-collected mid-run) and logs crashes."""
    t = asyncio.create_task(coro)
    _BG.add(t)

    def _done(task: asyncio.Task) -> None:
        _BG.discard(task)
        if not task.cancelled() and task.exception():
            logging.getLogger("kawaii.tasks").error("background task crashed", exc_info=task.exception())
    t.add_done_callback(_done)
    return t


@dataclass
class Target:
    id: int
    name: str
    is_bot: bool = False


@dataclass
class Ctx:
    bot: Bot
    user: User
    chat: Chat
    page: int = 0


def is_group(chat: Chat) -> bool:
    return chat.type in ("group", "supergroup")


async def resolve_target(message: Message, args: list[str]) -> tuple[Target | None, list[str]]:
    """Target from reply, text_mention entity, @username or numeric id. Returns (target, remaining args)."""
    r = message.reply_to_message
    if r and r.from_user and not r.sender_chat:
        u = r.from_user
        if not u.is_bot:
            await touch_user(u)
        return Target(u.id, u.first_name, u.is_bot), args
    for e in message.entities or []:
        if e.type == "text_mention" and e.user:
            await touch_user(e.user)
            return Target(e.user.id, e.user.first_name, e.user.is_bot), [a for a in args if a != (message.text or "")[e.offset:e.offset + e.length]]
    if args:
        a = args[0]
        rest = args[1:]
        if a.startswith("@"):
            uid = await resolve_username(a)
            if uid:
                d = await get_user_doc(uid)
                return Target(uid, (d or {}).get("first_name", "Player")), rest
        elif a.isdigit() and len(a) >= 5:
            d = await get_user_doc(int(a))
            if d:
                return Target(int(a), d.get("first_name", "Player")), rest
    return None, args


def cmd_args(text: str | None) -> list[str]:
    return (text or "").split()[1:]


async def owner_only_cb(query: CallbackQuery, owner_uid: int) -> bool:
    """Personal menus only respond to the person who opened them."""
    if query.from_user.id != owner_uid:
        await query.answer("🌸 ᴛʜɪꜱ ᴍᴇɴᴜ ʙᴇʟᴏɴɢꜱ ᴛᴏ ꜱᴏᴍᴇᴏɴᴇ ᴇʟꜱᴇ - ᴏᴘᴇɴ ʏᴏᴜʀ ᴏᴡɴ!", show_alert=True)
        return False
    return True


ANON_ID = 1087968824  # Telegram's "GroupAnonymousBot" (admins posting anonymously)


def why_missing(message: Message, args: list[str], usage: str) -> str:
    """Specific reason a target couldn't be resolved (shown instead of a generic usage line)."""
    from ..ui import esc, fmt
    r = message.reply_to_message
    if r and (r.sender_chat or (r.from_user and r.from_user.id == ANON_ID)):
        return fmt("🕶️ That message was sent anonymously (anonymous admin or channel), so Telegram hides who sent it. "
                   "Ask them to turn off <b>Remain Anonymous</b> in admin settings, or reply to a normal message.")
    if args and args[0].startswith("@"):
        return fmt("🔎 I haven't met {u} yet. They must send one message in this group (or /start me) first - "
                   "or just reply to one of their messages.", u=esc(args[0]))
    return usage
