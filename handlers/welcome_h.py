from __future__ import annotations

import logging
import os
from pathlib import Path

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, ChatMemberUpdated, FSInputFile, Message

from ..services import groups, moderation as mod
from ..services.welcome import (DEFAULT_GOODBYE, DEFAULT_WELCOME, get_cfg, patch_cfg, render, send_with_media)
from ..services.wallet import touch_user
from .. import rich
from ..fonts import sc
from ..richfmt import Rich, doc, footer, h, quote, table, tbtn, with_fallback
from ..ui import btn, esc, fmt, kb, reply
from .common import cmd_args, is_group
from .mod_h import _gate

router = Router(name="welcome")
log = logging.getLogger("kawaii.welcome")

# Circle video sent when the bot is added to a group. File lives in <repo>/assets/intro_circle.mp4.
# WELCOME_VIDEO_NOTE=<file_id> overrides it, WELCOME_VIDEO_NOTE=off disables it.
_VIDEO = Path(__file__).resolve().parents[2] / "assets" / "intro_circle.mp4"
_note = {"file_id": None}


async def _send_intro_circle(bot, chat_id: int) -> None:
    setting = (os.getenv("WELCOME_VIDEO_NOTE") or "").strip()
    if setting.lower() in {"off", "false", "0", "no"}:
        return
    src = _note["file_id"] or setting or (FSInputFile(_VIDEO) if _VIDEO.exists() else None)
    if not src:
        return
    try:
        msg = await bot.send_video_note(chat_id, src, length=480)
        if msg.video_note:
            _note["file_id"] = msg.video_note.file_id  # next groups reuse it without re-uploading
    except Exception as e:  # noqa: BLE001  decoration only - never block the welcome card
        log.warning("intro circle video failed: %s", e)


# (panel, title, description, button label, who) - the group-add card shows one row per entry with its own button
_QUICK = [("arcade", "🎮 Games", "Quizzes, mafia, bingo, chess…", "▶ Play", "success"),
          ("lb", "🏆 Ranks", "Richest, most active, top groups", "🏆 Open", "primary"),
          ("settings", "⚙️ Settings", "Admins: welcome, anti-spam, locks", "⚙️ Open", "primary"),
          ("help", "📖 Help", "Every command in one place", "📖 Open", "primary")]


def _quick_classic(username: str):
    """Classic keyboard - only used when Rich Messages are unavailable."""
    rows = [[btn(f"{t}", f"wl:{k}") for k, t, *_ in _QUICK[i:i + 2]] for i in range(0, len(_QUICK), 2)]
    rows.append([btn("💬 Start me in DM", url=f"https://t.me/{username}?start=hi", style="success")])
    return kb(*rows)


def _quick_card(username: str) -> Rich:
    trows = [[sc(t), sc(d), tbtn(sc(lbl), data=f"wl:{k}", style=st)] for k, t, d, lbl, st in _QUICK]
    card = doc(
        h(sc("🌸 Thanks for adding KAWAII!"), 2),
        quote(sc("Make me an admin (delete messages, restrict members) to unlock moderation.")),
        table(trows, bordered=False, striped=True, aligns=[None, None, "center"]),
        footer(sc("Let's play! 💗")))
    return with_fallback(card, _quick_classic(username))


@router.my_chat_member()
async def on_my_status(ev: ChatMemberUpdated):
    if ev.chat.type in ("group", "supergroup"):
        if ev.new_chat_member.status in ("member", "administrator"):
            await groups.touch_group(ev.chat, joined=True)
            await _send_intro_circle(ev.bot, ev.chat.id)
            me = await ev.bot.me()
            dm = kb([btn("💬 Start me in DM", url=f"https://t.me/{me.username}?start=hi", style="success")])
            await rich.send(ev.bot, ev.chat.id, _quick_card(me.username), dm)


@router.callback_query(F.data.startswith("wl:"))
async def cb_quick(q: CallbackQuery, bot):
    """Buttons on the group-add card are for everybody: each press opens that panel as a NEW message for the presser."""
    from .common import Ctx
    from .panels import PANELS, settings_panel
    name = q.data.split(":", 1)[1]
    if name not in {k for k, *_ in _QUICK} or not q.message:
        return await q.answer()
    chat = q.message.chat
    await touch_user(q.from_user)
    if name == "settings":
        if not await mod.can(bot, chat.id, q.from_user.id, "welcome"):
            return await q.answer(fmt("🚫 Only group admins can open settings."), show_alert=True)
        text, markup = await settings_panel(Ctx(bot, q.from_user, chat))
    else:
        text, markup = await PANELS[name](Ctx(bot, q.from_user, chat))
    await q.answer()
    await reply(q.message, text, markup)


@router.message(F.new_chat_members)
async def on_join(m: Message, bot):
    cfg = await get_cfg(m.chat.id)
    await groups.touch_group(m.chat)
    for u in m.new_chat_members:
        if u.is_bot:
            continue
        await touch_user(u)
        await groups.touch_member(m.chat.id, u.id)
        if not cfg["enabled"]:
            continue
        custom = bool(cfg["text"])
        text = await render(bot, m.chat, u, cfg["text"] or DEFAULT_WELCOME, custom)
        await send_with_media(bot, m.chat.id, text, cfg["media"])


@router.message(F.left_chat_member)
async def on_leave(m: Message, bot):
    u = m.left_chat_member
    if u.is_bot:
        return
    cfg = await get_cfg(m.chat.id)
    if cfg["goodbye_enabled"]:
        text = await render(bot, m.chat, u, cfg["goodbye_text"] or DEFAULT_GOODBYE, bool(cfg["goodbye_text"]))
        await rich.send_text(bot, m.chat.id, text)


@router.message(Command("welcome"))
async def cmd_welcome(m: Message, bot):
    if not await _gate(m, bot, "welcome"):
        return
    a = cmd_args(m.text)
    cfg = await get_cfg(m.chat.id)
    if a and a[0].lower() in ("on", "off"):
        await patch_cfg(m.chat.id, enabled=a[0].lower() == "on")
        return await reply(m, fmt("👋 Welcome messages are now {s}.", s=a[0].lower()))
    if a and a[0].lower() == "reset":
        await patch_cfg(m.chat.id, text=None)
        return await reply(m, fmt("✅ Welcome text reset to default."))
    # preview (renders exactly what newcomers will see)
    text = await render(bot, m.chat, m.from_user, cfg["text"] or DEFAULT_WELCOME, bool(cfg["text"]))
    await reply(m, fmt("👋 Welcome: {s} · media: {md}\nVariables: {v}\nUse /setwelcome, /setmedia, /removemedia, /welcome on|off|reset\n\n👀 <b>Preview</b>",
                       s="ON" if cfg["enabled"] else "OFF", md=cfg["media"]["type"] if cfg["media"] else "none",
                       v="{first_name} {username} {user_id} {group} {member_count}"))
    await send_with_media(bot, m.chat.id, text, cfg["media"])


@router.message(Command("setwelcome"))
async def cmd_setwelcome(m: Message, bot):
    if not await _gate(m, bot, "welcome"):
        return
    raw = (m.text or "").split(maxsplit=1)
    text = raw[1] if len(raw) > 1 else (m.reply_to_message.text if m.reply_to_message and m.reply_to_message.text else "")
    if not text.strip():
        return await reply(m, fmt("Usage: /setwelcome Welcome {first_name} to {group}! (variables: {first_name} {username} {user_id} {group} {member_count})"))
    await patch_cfg(m.chat.id, text=text[:2000])
    await mod.log_action(m.chat.id, m.from_user.id, None, "setwelcome")
    await reply(m, fmt("✅ Welcome text saved. Use /welcome to preview."))


@router.message(Command("goodbye"))
async def cmd_goodbye(m: Message, bot):
    if not await _gate(m, bot, "welcome"):
        return
    raw = (m.text or "").split(maxsplit=1)
    arg = raw[1].strip() if len(raw) > 1 else ""
    if arg.lower() in ("on", "off"):
        await patch_cfg(m.chat.id, goodbye_enabled=arg.lower() == "on")
        return await reply(m, fmt("🥀 Goodbye messages are now {s}.", s=arg.lower()))
    if arg:
        await patch_cfg(m.chat.id, goodbye_text=arg[:2000], goodbye_enabled=True)
        return await reply(m, fmt("✅ Goodbye text saved and enabled."))
    cfg = await get_cfg(m.chat.id)
    await reply(m, fmt("🥀 Goodbye: {s}\nUsage: /goodbye on|off or /goodbye Bye {first_name}!", s="ON" if cfg["goodbye_enabled"] else "OFF"))


def _extract_media(msg: Message | None) -> dict | None:
    if not msg:
        return None
    if msg.photo:
        return {"type": "photo", "file_id": msg.photo[-1].file_id, "unique_id": msg.photo[-1].file_unique_id}
    if msg.animation:  # check before document: GIFs also carry a document object
        return {"type": "animation", "file_id": msg.animation.file_id, "unique_id": msg.animation.file_unique_id}
    if msg.video:
        return {"type": "video", "file_id": msg.video.file_id, "unique_id": msg.video.file_unique_id}
    if msg.document:
        return {"type": "document", "file_id": msg.document.file_id, "unique_id": msg.document.file_unique_id}
    return None


@router.message(Command("setmedia"))
async def cmd_setmedia(m: Message, bot):
    if not await _gate(m, bot, "welcome"):
        return
    media = _extract_media(m.reply_to_message)
    if not media:
        return await reply(m, fmt("🖼️ Send a photo, video, GIF or document in the group, then reply to it with /setmedia."))
    await patch_cfg(m.chat.id, media={**media, "set_by": m.from_user.id})  # Telegram file_id only - nothing is uploaded anywhere
    await mod.log_action(m.chat.id, m.from_user.id, None, "setmedia", media["type"])
    await reply(m, fmt("✅ Welcome media saved ({t}). Use /welcome to preview.", t=media["type"]))


@router.message(Command("removemedia"))
async def cmd_removemedia(m: Message, bot):
    if not await _gate(m, bot, "welcome"):
        return
    await patch_cfg(m.chat.id, media=None)
    await mod.log_action(m.chat.id, m.from_user.id, None, "removemedia")
    await reply(m, fmt("🗑️ Welcome media removed."))
