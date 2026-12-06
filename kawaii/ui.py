from __future__ import annotations

import json
import os
import re
from html import escape

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from . import rich
from .config import get_config
from .fonts import sc
from .icons import glyph
from .richfmt import Rich  # noqa: F401  (re-exported for panels)

try:
    _ICONS: dict = json.loads(os.getenv("CUSTOM_EMOJI_JSON") or "{}")
except ValueError:
    _ICONS = {}


def esc(v) -> str:
    return escape(str(v), quote=False)


def mention(uid: int, name: str | None) -> str:
    """Clickable profile mention (works without a @username)."""
    return f'<a href="tg://user?id={int(uid)}">{esc(name or "Player")}</a>'


def n(x) -> str:
    return f"{int(x):,}"


def fmt(template: str, **vals) -> str:
    """Small-caps the static template, then drop values in untouched."""
    out = sc(template)
    for k, v in vals.items():
        out = out.replace("{" + k + "}", str(v))
    return out


def fmt_dur(seconds: float) -> str:
    s = max(0, int(seconds))
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    parts = [f"{d}d" if d else "", f"{h}h" if h else "", f"{m}m" if m else "", f"{s}s" if (s and not d and not h) else ""]
    return " ".join(p for p in parts if p) or "0s"


_DANGER = {"cancel", "ban", "stop", "delete", "remove", "dare", "maintenance"}
_SUCCESS = {"claim", "join", "start", "daily", "weekly", "buy", "shield", "revive", "send", "confirm", "accept", "bingo", "toggle", "work", "arcade"}
_PRIMARY = {"back", "home", "refresh", "menu", "next", "prev", "dashboard", "sections", "help", "wallet"}


def _auto_style(text: str, cb: str | None) -> str:
    """Every button gets a colour: meaning-based when obvious, otherwise alternating blue/green."""
    words = re.findall(r"[a-z]+", text.lower())
    ws = set(words)
    if ws & _DANGER and len(words) <= 2:
        return "danger"
    if ws & _PRIMARY:
        return "primary"
    if ws & _SUCCESS:
        return "success"
    return "primary" if (sum((cb or text).encode()) % 2 == 0) else "success"


def btn(text: str, cb: str | None = None, *, url: str | None = None, style: str | None = None,
        icon: str | None = None, raw: bool = False) -> InlineKeyboardButton:
    if cb is not None and len(cb.encode()) > 64:
        raise ValueError(f"callback_data too long: {cb}")
    kw: dict = {}
    cfg = get_config()
    if url and not style:
        style = "primary"
    if not style:
        style = _auto_style(text, cb)
    if style in ("primary", "success", "danger") and cfg.button_styles:
        kw["style"] = style  # Bot API 9.4: primary (blue) | success (green) | danger (red). Pass style="none" to opt out.
    if icon and icon in _ICONS:
        kw["icon_custom_emoji_id"] = _ICONS[icon]  # only if the bot is eligible; label keeps a normal emoji fallback
    if cfg.icon_style == "glyph":
        text = glyph(text)
    return InlineKeyboardButton(text=text if raw else sc(text), callback_data=cb, url=url, **kw)


def kb(*rows) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[list(r) for r in rows if r])


def nav(uid: int, back: str | None = None, refresh: str | None = None) -> list:
    row = []
    if back:
        row.append(btn("🔙 Back", f"nav:{back}:{uid}"))
    if refresh:
        row.append(btn("🔄 Refresh", f"nav:{refresh}:{uid}"))
    row.append(btn("🏠 Home", f"nav:home:{uid}", style="primary"))
    return row


def _thread(m: Message) -> int | None:
    return m.message_thread_id if getattr(m, "is_topic_message", False) else None


async def reply(m: Message, text, markup: InlineKeyboardMarkup | None = None, *, reply_markup=None,
                quote: bool = False, **_ignored) -> Message:
    """Drop-in for Message.answer(): classic text is upgraded to a Rich Message, Rich HTML is sent as is."""
    return await rich.send_text(m.bot, m.chat.id, text, markup or reply_markup,
                                thread=_thread(m), reply_to=m.message_id if quote else None)


async def show(event: Message | CallbackQuery, text, markup: InlineKeyboardMarkup | None = None) -> None:
    """Send (command) or edit (button) - both paths render the same rich payload."""
    if isinstance(event, CallbackQuery):
        msg = event.message
        try:
            await rich.edit_text(event.bot, text, markup, chat_id=msg.chat.id, message_id=msg.message_id)
        except TelegramBadRequest:
            await rich.send_text(event.bot, msg.chat.id, text, markup, thread=_thread(msg))
        await event.answer()
    else:
        await reply(event, text, markup)
