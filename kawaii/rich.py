"""Rich Message transport (Bot API 10.1+): send / edit / draft, with a safe fallback.

The methods are declared here instead of relying on a specific aiogram release, so this works with any
aiogram 3.x that can send arbitrary methods. If Telegram (or a local Bot API server) rejects rich
messages, the call silently degrades to a normal HTML message and the bot keeps working.
"""
from __future__ import annotations

import asyncio
import logging
import random
import re
from typing import Any

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramNotFound
from aiogram.methods import TelegramMethod
from aiogram.types import InlineKeyboardMarkup, Message, ReplyParameters

from .config import get_config
from .icons import glyph
from .richfmt import Rich, doc, esc, h, keyboard_to_html, legacy_to_rich, p, thinking, to_legacy

log = logging.getLogger(__name__)
_state = {"ok": True, "warned": False}


class SendRichMessage(TelegramMethod[Message]):
    __returning__ = Message
    __api_method__ = "sendRichMessage"

    chat_id: int | str
    rich_message: dict[str, Any]
    message_thread_id: int | None = None
    disable_notification: bool | None = None
    message_effect_id: str | None = None
    reply_parameters: ReplyParameters | None = None
    reply_markup: InlineKeyboardMarkup | None = None


class EditRichText(TelegramMethod[Message | bool]):
    __returning__ = Message | bool
    __api_method__ = "editMessageText"

    rich_message: dict[str, Any]
    chat_id: int | str | None = None
    message_id: int | None = None
    inline_message_id: str | None = None
    reply_markup: InlineKeyboardMarkup | None = None


class SendRichMessageDraft(TelegramMethod[bool]):
    __returning__ = bool
    __api_method__ = "sendRichMessageDraft"

    chat_id: int
    draft_id: int
    rich_message: dict[str, Any]
    message_thread_id: int | None = None


def enabled() -> bool:
    return _state["ok"] and get_config().rich_messages


def _failed(err: Exception, hard: bool) -> None:
    """hard=True means the method itself is unknown to this server -> stop trying for the whole run."""
    if hard:
        _state["ok"] = False
    if not _state["warned"] or hard:
        _state["warned"] = True
        log.warning("Rich message rejected (%s) - falling back to classic messages%s", err,
                    " for the rest of this run" if hard else " for this message")


def _hard(e: Exception) -> bool:
    return isinstance(e, TelegramNotFound) or "method" in str(e).lower() and "not" in str(e).lower()


_BTN = re.compile(r"(<tg-button\b.*?</tg-button>)", re.S)


def _glyphize(html: str) -> str:
    """ICON_STYLE=glyph swaps emoji for symbols in the text - but button labels keep their real emoji icons
    (unless BUTTON_ICONS=follow)."""
    if get_config().button_icons == "follow":
        return glyph(html)
    return "".join(x if x.startswith("<tg-button") else glyph(x) for x in _BTN.split(str(html)))


def _payload(html: str, media: list[dict] | None = None) -> dict:
    text = _glyphize(html) if get_config().icon_style == "glyph" else str(html)
    d: dict[str, Any] = {"html": text}
    if media:
        d["media"] = media
    return d


def _embed(html: str, markup: InlineKeyboardMarkup | None) -> tuple[str, InlineKeyboardMarkup | None]:
    """Put the keyboard's buttons INSIDE the rich card (as <tg-button-row>s) instead of under the message.

    Returns (html, reply_markup_to_send). When the keyboard can't be embedded (too many rows/buttons, unsupported button
    type) or INLINE_BUTTONS=off, the normal keyboard is kept untouched.
    """
    if markup is None or not get_config().inline_buttons:
        return html, markup
    rows = keyboard_to_html(markup, used_rows=str(html).count("<tg-button-row"))
    if rows is None:
        return html, markup
    return Rich(str(html) + rows), None


def as_html(text: str) -> Rich:
    return text if isinstance(text, Rich) else legacy_to_rich(text)


# ----------------------------------------------------------------------------- send / edit
async def send(bot: Bot, chat_id: int, html: str, markup: InlineKeyboardMarkup | None = None, *,
               legacy: str | None = None, effect: str | None = None, reply_to: int | None = None,
               thread: int | None = None, media: list[dict] | None = None, silent: bool = False,
               legacy_markup: InlineKeyboardMarkup | None = None) -> Message:
    """legacy_markup: keyboard for the classic fallback when the rich HTML already carries its own <tg-button>s."""
    rp = ReplyParameters(message_id=reply_to, allow_sending_without_reply=True) if reply_to else None
    if legacy_markup is None:
        legacy_markup = getattr(html, "fallback", None)
    if enabled():
        rich_html, rich_markup = _embed(html, markup)
        try:
            return await bot(SendRichMessage(chat_id=chat_id, rich_message=_payload(rich_html, media), reply_markup=rich_markup,
                                             message_effect_id=effect, message_thread_id=thread,
                                             reply_parameters=rp, disable_notification=silent or None))
        except (TelegramBadRequest, TelegramNotFound) as e:
            if effect and "effect" in str(e).lower():
                return await send(bot, chat_id, html, markup, legacy=legacy, effect=None, reply_to=reply_to,
                                  thread=thread, media=media, silent=silent, legacy_markup=legacy_markup)
            _failed(e, _hard(e))
    kw: dict = dict(reply_markup=legacy_markup if legacy_markup is not None else markup,
                    message_thread_id=thread, reply_parameters=rp)
    try:
        return await bot.send_message(chat_id, legacy or to_legacy(html), message_effect_id=effect, **kw)
    except TelegramBadRequest as e:
        if effect and "effect" in str(e).lower():
            return await bot.send_message(chat_id, legacy or to_legacy(html), **kw)
        raise


async def edit(bot: Bot, html: str, markup: InlineKeyboardMarkup | None = None, *, chat_id: int | None = None,
               message_id: int | None = None, inline_message_id: str | None = None,
               legacy: str | None = None, legacy_markup: InlineKeyboardMarkup | None = None) -> Message | bool | None:
    """Returns None when Telegram says 'message is not modified' (that is not an error for us)."""
    if legacy_markup is None:
        legacy_markup = getattr(html, "fallback", None)
    if enabled():
        rich_html, rich_markup = _embed(html, markup)
        try:
            return await bot(EditRichText(rich_message=_payload(rich_html), chat_id=chat_id, message_id=message_id,
                                          inline_message_id=inline_message_id, reply_markup=rich_markup))
        except (TelegramBadRequest, TelegramNotFound) as e:
            if "not modified" in str(e).lower():
                return None
            if "can't be edited" in str(e).lower() or "message to edit not found" in str(e).lower():
                raise
            _failed(e, _hard(e))
    try:
        return await bot.edit_message_text(legacy or to_legacy(html), chat_id=chat_id, message_id=message_id,
                                           inline_message_id=inline_message_id,
                                           reply_markup=legacy_markup if legacy_markup is not None else markup)
    except TelegramBadRequest as e:
        if "not modified" in str(e).lower():
            return None
        raise


async def draft(bot: Bot, chat_id: int, draft_id: int, html: str) -> bool:
    """Animated preview (private chats only, lives ~30s). Never raises - drafts are decoration."""
    if not enabled() or chat_id < 0:
        return False
    try:
        return bool(await bot(SendRichMessageDraft(chat_id=chat_id, draft_id=draft_id, rich_message=_payload(html))))
    except Exception as e:  # noqa: BLE001
        log.debug("draft failed: %s", e)
        return False


async def typewriter(bot: Bot, chat_id: int, steps: list[str], *, delay: float = 0.55, loader: str | None = None) -> bool:
    """Stream the message block by block. Returns False when drafts are unavailable (caller just sends the final)."""
    did = random.randint(1, 2**31 - 1)
    shown = ""
    if loader:
        if not await draft(bot, chat_id, did, thinking(loader)):
            return False
        await asyncio.sleep(delay + 0.3)
    for i, block in enumerate(steps):
        shown += block
        ok = await draft(bot, chat_id, did, shown)
        if not ok and i == 0 and not loader:
            return False
        await asyncio.sleep(delay)
    return True


# ----------------------------------------------------------------------------- convenience
async def send_text(bot: Bot, chat_id: int, text: str, markup: InlineKeyboardMarkup | None = None, **kw) -> Message:
    """Send either a Rich HTML string or classic text (converted)."""
    legacy = None if isinstance(text, Rich) else text
    return await send(bot, chat_id, as_html(text), markup, legacy=legacy, **kw)


async def edit_text(bot: Bot, text: str, markup: InlineKeyboardMarkup | None = None, **kw):
    legacy = None if isinstance(text, Rich) else text
    return await edit(bot, as_html(text), markup, legacy=legacy, **kw)


def notice(title: str, body: str = "") -> Rich:
    """Small one-card message used for errors / confirmations."""
    return doc(h(title, 3), p(body) if body else "")


__all__ = ["send", "edit", "draft", "typewriter", "send_text", "edit_text", "notice", "enabled", "esc"]
