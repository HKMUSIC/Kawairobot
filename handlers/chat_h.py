"""Kawaii girlfriend-style chat (Groq).

* Owner types  `kawai on`  /  `kawai off`  in a group to switch the chat on or off (saved, survives restarts).
  Nobody else can. In private chats she always talks.
* Triggers (groups): kawai, kawaii, kawa, ai, "hi kawai", @botusername, or a reply to one of her messages.
* Normal talk = one short Hinglish line (+ a sticker now and then). Maths / "google type" questions come back as a
  Rich Message card.
* Owner (OWNER_TELEGRAM_ID) is called "boss". Anyone asking who the owner is gets @aiused / Gojo.
* Owner can teach stickers: reply to a sticker with  `kawai sticker add`  (sticker ids are per-bot, so the ones from
  your old bot may not work here - this fixes it).
"""
from __future__ import annotations

import logging
import random
import re
import time

from aiogram import Bot, F, Router
from aiogram.enums import ChatAction
from aiogram.exceptions import TelegramAPIError
from aiogram.types import Message

from .. import rich
from ..config import get_config
from ..db import ArrayUnion, col
from ..fonts import sc
from ..richfmt import Rich, doc, esc, footer, h, p, quote, table, ul
from ..services import chatbot as C
from ..services import groups

log = logging.getLogger("kawaii.chat")
router = Router(name="chat")

GROUPS = {"group", "supergroup"}
STICKER_CHANCE = 0.22                 # chance of a sticker after a chat reply
STICKER_GAP = 40                      # ...and at least this many seconds apart per chat
_last_sticker: dict[int, float] = {}
_last_msg: dict[int, float] = {}      # per-user flood guard
_stickers: dict = {"ids": None}


def _is_owner(m: Message) -> bool:
    return bool(m.from_user and m.from_user.id == get_config().owner_id)


# ------------------------------------------------------------------ stickers
async def _sticker_ids() -> list[str]:
    if _stickers["ids"] is None:
        ids = list(C.DEFAULT_STICKERS)
        try:
            snap = await col("owner_settings").document("kawaii_stickers").get()
            ids += (snap.to_dict() or {}).get("ids", []) if snap.exists else []
        except Exception:  # noqa: BLE001  stickers are decoration
            log.exception("sticker list load failed")
        _stickers["ids"] = list(dict.fromkeys(ids))
    return _stickers["ids"]


async def _send_sticker(m: Message) -> None:
    ids = await _sticker_ids()
    for _ in range(3):
        if not ids:
            return
        sid = random.choice(ids)
        try:
            await m.reply_sticker(sid)
            return
        except TelegramAPIError as e:      # file ids from another bot are rejected - drop them, try another
            log.warning("sticker %s… rejected (%s)", sid[:12], e)
            if sid in ids:
                ids.remove(sid)


# ------------------------------------------------------------------ owner: on / off
def _toggle_msg(m: Message) -> bool:
    return bool(m.text and C.TOGGLE_RE.match(m.text) and m.chat.type in GROUPS)


@router.message(_toggle_msg)
async def toggle(m: Message):
    if not _is_owner(m):
        return await m.reply(sc("Sirf boss hi mujhe on/off kar sakte hain 😌"))
    on = C.TOGGLE_RE.match(m.text).group(1).lower() == "on"
    await groups.patch_gs(m.chat.id, {"chatbot": on})
    if on and not C.configured():
        return await m.reply(sc("On to ho gayi boss, par GROQ_API_KEY set nahi hai - tab tak chup rahungi 🥺"))
    await m.reply(sc("Aa gayi boss, ab sabse baat karungi 💫" if on else "Theek hai boss, main chup ho gayi 🤐"))


def _sticker_add_msg(m: Message) -> bool:
    return bool(m.text and C.STICKER_ADD_RE.match(m.text))


@router.message(_sticker_add_msg)
async def sticker_add(m: Message):
    if not _is_owner(m):
        return
    st = m.reply_to_message.sticker if m.reply_to_message else None
    if not st:
        return await m.reply(sc("Kisi sticker par reply karke likho: kawai sticker add"))
    await col("owner_settings").document("kawaii_stickers").set({"ids": ArrayUnion([st.file_id])}, merge=True)
    ids = await _sticker_ids()
    if st.file_id not in ids:
        ids.append(st.file_id)
    await m.reply(sc(f"Sticker yaad kar liya boss 💗 ({len(ids)} total)"))


# ------------------------------------------------------------------ gate: should she answer this message?
async def _wants(m: Message, bot: Bot, *, text: bool) -> bool:
    if not m.from_user or m.from_user.is_bot or m.via_bot:
        return False
    if m.chat.type == "private":
        return True
    if m.chat.type not in GROUPS or not (await groups.get_gs(m.chat.id)).get("chatbot"):
        return False
    r = m.reply_to_message
    if r and r.from_user and r.from_user.id == bot.id:
        return True
    return text and C.triggered(m.text or "", (await bot.me()).username or "")


async def _text_gate(m: Message, bot: Bot) -> bool:
    t = m.text or ""
    return bool(t) and not t.startswith("/") and await _wants(m, bot, text=True)


async def _sticker_gate(m: Message, bot: Bot) -> bool:
    return bool(m.sticker) and await _wants(m, bot, text=False)


# ------------------------------------------------------------------ rendering
def _bold(s: str) -> str:
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", esc(s))


def math_card(expr: str, result: str) -> Rich:
    return doc(h(sc("🧮 Calculation"), 3),
               table([[esc(expr), f"<b>{esc(result)}</b>"]], header=[sc("Question"), sc("Answer")], bordered=True),
               footer(sc("Kawaii 💗")))


def info_card(body: str) -> Rich:
    lines = [ln.strip() for ln in body.splitlines() if ln.strip()]
    title = re.sub(r"^[#*\s]+|[*\s]+$", "", lines[0]) if lines else "Answer"
    blocks = [h(esc(title), 3)]
    bullets: list[str] = []
    first = True

    def flush():
        if bullets:
            blocks.append(ul(bullets[:]))
            bullets.clear()
    for ln in lines[1:]:
        if re.match(r"^[-•*]\s+", ln):
            bullets.append(_bold(re.sub(r"^[-•*]\s+", "", ln)))
            continue
        flush()
        blocks.append(quote(_bold(ln)) if first else p(_bold(ln)))
        first = False
    flush()
    blocks.append(footer(sc("Kawaii 💗")))
    return doc(*blocks)


# ------------------------------------------------------------------ handlers
@router.message(F.text, _text_gate)
async def chat(m: Message, bot: Bot):
    if not C.configured():
        return
    uid = m.from_user.id
    t = time.monotonic()
    if t - _last_msg.get(uid, 0) < 2.0:          # flood guard
        return
    _last_msg[uid] = t
    me = (await bot.me()).username or ""
    text = C.strip_trigger(m.text, me) or "hi"

    math = C.try_math(text)
    if math:
        return await rich.send(bot, m.chat.id, math_card(*math), reply_to=m.message_id,
                               thread=m.message_thread_id if m.is_topic_message else None)
    try:
        await bot.send_chat_action(m.chat.id, ChatAction.TYPING)
        kind, out = await C.ask(m.chat.id, uid, text, name=m.from_user.first_name or "", is_owner=_is_owner(m))
    except Exception as e:  # noqa: BLE001
        log.exception("groq failed")
        if _is_owner(m):                       # the owner sees the real reason, everyone else a cute line
            return await m.reply("⚠️ " + esc(f"{type(e).__name__}: {e}")[:300])
        return await m.reply(sc("Thoda hang ho gayi… phir bolna 🥺"))
    if kind == "info":
        return await rich.send(bot, m.chat.id, info_card(out), reply_to=m.message_id,
                               thread=m.message_thread_id if m.is_topic_message else None)
    await m.reply(esc(out))
    now = time.monotonic()
    if random.random() < STICKER_CHANCE and now - _last_sticker.get(m.chat.id, 0) > STICKER_GAP:
        _last_sticker[m.chat.id] = now
        await _send_sticker(m)


@router.message(F.sticker, _sticker_gate)
async def sticker(m: Message, bot: Bot):
    await _send_sticker(m)
  
