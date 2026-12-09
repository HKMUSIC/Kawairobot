"""Kawaii girlfriend-style chat (Groq).

* Owner types  `kawai on`  /  `kawai off`  in a group to switch the chat on or off (saved, survives restarts).
  Nobody else can. In private chats she always talks.
* Triggers (groups): kawai, kawaii, kawa, ai, "hi kawai", @botusername, or a reply to one of her messages.
* Normal talk = one short Hinglish line (+ a sticker now and then). Maths / "google type" questions come back as a
  Rich Message card.
* Owner (OWNER_TELEGRAM_ID) is called "boss". Anyone asking who the owner is gets @aiused / Gojo.
* Owner types `kawai rage on` / `kawai rage off` (groups and private) for RAGE MODE: she drops the sweet girlfriend act, talks
  to everyone with "tu" + gaali, but stays respectful ("aap", "boss") with the owner only. Saved per chat.
* Owner can teach stickers: reply to a sticker with  `kawai sticker add`  (sticker ids are per-bot, so the ones from
  your old bot may not work here - this fixes it).
"""
from __future__ import annotations

import asyncio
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
from ..services import chatlog, emojis, gaali, groups, memory, voice

log = logging.getLogger("kawaii.chat")
router = Router(name="chat")

GROUPS = {"group", "supergroup"}
STICKER_CHANCE = 0.22                 # chance of a sticker after a chat reply
STICKER_GAP = 40                      # ...and at least this many seconds apart per chat
_last_sticker: dict[int, float] = {}
_last_msg: dict[int, float] = {}      # per-user flood guard
_stickers: dict = {"ids": None}
_bot: dict = {}


def _is_owner(m: Message) -> bool:
    return bool(m.from_user and m.from_user.id == get_config().owner_id)


# ------------------------------------------------------------------ stickers
async def _sticker_ids() -> list[str]:
    if _stickers["ids"] is None:
        snap = await col("owner_settings").document("kawaii_stickers").get()
        data = (snap.to_dict() or {}) if snap.exists else {}
        removed = set(data.get("removed", []))
        gate = asyncio.Semaphore(8)

        async def _ok(sid: str) -> bool:      # unique id is the only stable way to match a sticker
            async with gate:
                try:
                    return (await _bot["bot"].get_file(sid)).file_unique_id not in removed
                except TelegramAPIError:
                    log.warning("unusable sticker id %s", sid[:12])
                    return False
        every = list(dict.fromkeys(C.DEFAULT_STICKERS + data.get("ids", [])))
        keep = [s for s, ok in zip(every, await asyncio.gather(*[_ok(s) for s in every])) if ok]
        _stickers["ids"] = keep
    return _stickers["ids"]


async def add_stickers(sts) -> None:
    ref = col("owner_settings").document("kawaii_stickers")
    data = (await ref.get()).to_dict() or {}
    gone = {s.file_unique_id for s in sts}
    await ref.set({"ids": list(dict.fromkeys(data.get("ids", []) + [s.file_id for s in sts]))[-400:],
                   "removed": [x for x in data.get("removed", []) if x not in gone]}, merge=True)
    _stickers["ids"] = None


async def add_sticker(st) -> None:
    await add_stickers([st])


async def remove_sticker(st) -> None:
    await col("owner_settings").document("kawaii_stickers").set({"removed": ArrayUnion([st.file_unique_id])}, merge=True)
    _stickers["ids"] = None


async def _send_sticker(m: Message) -> None:
    _bot["bot"] = m.bot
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


# ------------------------------------------------------------------ owner: rage mode on / off
def _rage_msg(m: Message) -> bool:
    return bool(m.text and C.RAGE_RE.match(m.text))


@router.message(_rage_msg)
async def rage_toggle(m: Message):
    if not _is_owner(m):
        return await m.reply("Tu hota kaun hai mujhe gussa dilane wala? Sirf boss ka hukum chalta hai 😤")
    on = C.RAGE_RE.match(m.text).group(1).lower() == "on"
    await groups.patch_gs(m.chat.id, {"rage": on})
    C.forget_chat(m.chat.id)                       # old sweet / angry tone must not leak into the new mood
    if on:
        await m.reply("Rage mode ON 😡 Boss aapke liye sab ok hai, baaki sab ki aaj khair nahi.")
    else:
        await m.reply(sc("Rage mode off ho gaya boss, ab main phir se pyaari bachi ban gayi 🥰"))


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
    return text and C.triggered(m.text or m.caption or "", (await bot.me()).username or "")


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
    text = C.strip_trigger(m.text or m.caption or "", me) or ("ye photo kaisi hai?" if m.photo else "hi")

    rage = False
    try:
        rage = bool((await groups.get_gs(m.chat.id)).get("rage"))
    except Exception:  # noqa: BLE001  a settings hiccup must not stop the chat
        log.exception("rage flag load failed")

    photo = m.photo or (m.reply_to_message.photo if m.reply_to_message else None)
    math = None if photo or rage else C.try_math(text)       # rage mode = plain roast text, no cards
    if math:
        return await rich.send(bot, m.chat.id, math_card(*math), reply_to=m.message_id,
                               thread=m.message_thread_id if m.is_topic_message else None)
    try:
        await bot.send_chat_action(m.chat.id, ChatAction.TYPING)
        notes, recent = "", []
        try:
            notes, recent = await memory.context(bot, m.chat.id, m.from_user)
        except Exception:  # noqa: BLE001  memory must never block a reply
            log.exception("memory load failed")
        if rage:
            try:
                book = await gaali.sample()
            except Exception:  # noqa: BLE001
                book = []
            if book:
                notes += "\nGAALI LEARNED FROM THIS CHAT (use some of these words/phrases in your own reply): " + " | ".join(book)
        if voice.WANTS_RE.search(text) and not rage:
            notes += ("\nThey asked you to say something as a voice note. You CAN send voice notes: your reply is sent as a "
                      "voice message, so reply with only the words to be spoken, short and in character. Never say it is "
                      "not possible." if voice.available() else
                      "\nThey asked for a voice note but voice is temporarily not working: say so in one cute line, then answer in text.")
        if m.chat.type in GROUPS:
            notes += chatlog.context(m.chat.id)
        if photo:
            try:
                data = await bot.download(photo[-1])
                seen = await C.see(data.read())
                notes += "\nThe user is showing you a photo. You can see it. What is in it: " + seen
            except Exception:  # noqa: BLE001
                log.exception("vision failed")
                notes += "\nThe user sent a photo but it did not load. Say so and ask them to resend."
        kind, out, fact = await C.ask(m.chat.id, uid, text, name=m.from_user.first_name or "",
                                      is_owner=_is_owner(m), notes=notes, recent=recent, rage=rage)
        try:
            await memory.save(m.chat.id, uid, C.history(m.chat.id, uid), fact)
        except Exception:  # noqa: BLE001
            log.exception("memory save failed")
    except Exception as e:  # noqa: BLE001
        log.exception("groq failed")
        try:                                   # errors go to the owner's DM, never into the chat
            await bot.send_message(get_config().owner_id, "⚠️ " + esc(f"{type(e).__name__}: {e}"[:300]))
        except TelegramAPIError:
            pass
        return await m.reply("Net atak gaya, thodi der baad bol 😒" if rage and not _is_owner(m)
                             else "Ek sec, net atak gaya… phir bolo na 🥺")
    if kind == "info" and not rage:
        return await rich.send(bot, m.chat.id, info_card(out), reply_to=m.message_id,
                               thread=m.message_thread_id if m.is_topic_message else None)
    if rage:                                   # text only: no voice note, no sticker
        return await emojis.reply(m, esc(out))
    if await voice.maybe(m, text, out):
        return
    await emojis.reply(m, esc(out))
    now = time.monotonic()
    if random.random() < STICKER_CHANCE and now - _last_sticker.get(m.chat.id, 0) > STICKER_GAP:
        _last_sticker[m.chat.id] = now
        await _send_sticker(m)


async def _photo_gate(m: Message, bot: Bot) -> bool:
    return bool(m.photo) and await _wants(m, bot, text=True)


@router.message(F.photo, _photo_gate)
async def photo_chat(m: Message, bot: Bot):
    await chat(m, bot)


@router.message(F.sticker, _sticker_gate)
async def sticker(m: Message, bot: Bot):
    await _send_sticker(m)

