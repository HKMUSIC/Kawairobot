"""Prices, price alerts, reminders, sticker manage, forget-me. Must be registered before chat_h."""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime

from aiogram import Bot, F, Router
from aiogram.enums import ChatAction
from aiogram.exceptions import TelegramAPIError
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message

from ..db import col, now
from ..fonts import sc
from ..services import chatbot as C
from ..services import chatlog, emojis, voice
from ..services import market as M
from ..services import memory
from ..ui import esc
from . import chat_h

log = logging.getLogger("kawaii.smart")
router = Router(name="smart")
ADD_RE = re.compile(r"sticker.*\b(add|save)\b|\b(add|save)\b.*sticker", re.I)
DEL_RE = re.compile(r"sticker.*(hata|remove|delete|mat\s+bhej)|(remove|delete|hata).*sticker", re.I)
FORGET_RE = re.compile(r"\b(meri|mera)\s+(yaade\w*|yaadein|memory|data|chats?)\s+(delete|mita|bhula|bhool|bhul|hata)|\bforget me\b", re.I)
NICK_RE = re.compile(r"(?:iska|iski|uska|uski|is\s+bande\s+ka)\s+(?:naam|name|nick\s*name|nickname)\s+(.{1,30}?)\s*(?:save|set|rakh|rakho|kar\b|kardo|kr\b)"
                     r"|(?:isko|usko)\s+(.{1,30}?)\s+(?:naam\s+se\s+)?(?:bulana|bulao|bula\b|bolna|bolo|kehna)", re.I)
NICK_DEL_RE = re.compile(r"(?:iska|uska)\s+(?:naam|nick\w*).*(?:hata|delete|remove|bhula|mita)", re.I)
TIME_RE = re.compile(r"(?:time|samay|date|tareekh|tarikh)\s*(?:kya|batao|bata|btao|kitna|ho)|kitne\s+baje|what(?:'s| is) the (?:time|date)|aaj\s+(?:ki\s+)?(?:date|tareekh)", re.I)
MEMBERS_RE = re.compile(r"kitne\s+(?:members?|log|bande)|members?\s+(?:kitne|count)|member\s+count|total\s+members?", re.I)
SONG_RE = re.compile(r"(?:vc|voice\s*chat).*(?:play|chal|kya)|(?:play|chal)\w*.*(?:vc|voice\s*chat)"
                     r"|\b(?:song|gaana|gana)\b.*(?:kis\s*kis|kitne|konse|kaun\s*se|kahan)|(?:konsa|kaun\s*sa)\s+(?:song|gaana|gana)", re.I)
REMIND_RE = re.compile(r"alarm|alert|remind|yaad\s+dila|jaga\s*d", re.I)


async def _action(m: Message, bot: Bot) -> dict | bool:
    t = m.text or ""
    if not t or not m.from_user:
        return False
    r = m.reply_to_message
    if r and r.sticker and chat_h._is_owner(m):
        if DEL_RE.search(t):
            return {"act": "del"}
        if ADD_RE.search(t):
            return {"act": "add"}
    if t.startswith("/") or not await chat_h._wants(m, bot, text=True):
        return False
    if chat_h._is_owner(m) and re.search(r"voice\s*test", t, re.I):
        return {"act": "voicetest"}
    if FORGET_RE.search(t):
        return {"act": "forget"}
    if r and r.from_user and not r.from_user.is_bot and chat_h._is_owner(m):
        if NICK_DEL_RE.search(t):
            return {"act": "nick_del"}
        mm = NICK_RE.search(t)
        if mm:
            return {"act": "nick", "nick": re.sub(r"[\n\"'<>]", "", (mm.group(1) or mm.group(2)).strip())[:30]}
    if M.ALERT_RE.search(t):
        return {"act": "alert"}
    if MEMBERS_RE.search(t):
        return {"act": "members"}
    if SONG_RE.search(t):
        return {"act": "songs"}
    if TIME_RE.search(t):
        return {"act": "time"}
    if M.PRICE_RE.search(t):
        return {"act": "price"}
    return False


def _songs_text(m: Message) -> str:
    owner, r = chat_h._is_owner(m), m.reply_to_message
    head = ("VC me kya chal raha ye main dekh nahi sakti (bots VC join nahi kar sakte), par GC me jo gaane "
            "bheje gaye wo mere paas hain.\n\n") if re.search(r"vc|voice", m.text or "", re.I) else ""
    if r and r.audio:
        t = (r.audio.title or r.audio.file_name or "").lower()
        hits = [s for s in chatlog.SONGS if s["key"] == r.audio.file_unique_id or (t and s["title"].lower() == t)]
        names = sorted({s["chat"] for s in hits})
        if not hits:
            return head + "Ye gaana maine kisi GC me bheja hua nahi dekha."
        if owner:
            return head + "🎵 Ye gaana in GCs me bheja gaya:\n" + "\n".join("• " + esc(n) for n in names)
        here = sum(1 for s in hits if s["chat_id"] == m.chat.id)
        return head + f"🎵 Is GC me ye gaana {here} baar bheja gaya hai."
    pool = [s for s in chatlog.SONGS if owner or s["chat_id"] == m.chat.id]
    if not pool:
        return head + "Abhi tak koi gaana bheja hua nahi dekha (restart ke baad ka hi yaad rehta hai)."
    rows = [f"• {esc(s['title'])}" + (f" - {esc(s['artist'])}" if s["artist"] else "") +
            (f"  <i>({esc(s['chat'])})</i>" if owner and m.chat.type == "private" else "") for s in pool[-6:][::-1]]
    return head + "🎵 Haal ke gaane:\n" + "\n".join(rows)


async def _can_dm(bot: Bot, uid: int) -> bool:
    try:
        await bot.send_chat_action(uid, ChatAction.TYPING)
        return True
    except TelegramAPIError:
        return False


async def _teach_gate(m: Message) -> bool:
    return (m.chat.type == "private" and chat_h._is_owner(m)
            and bool(emojis.LINK_RE.search(m.text or "") or any(e.type == "custom_emoji" for e in m.entities or [])))


@router.message(F.text, _teach_gate)
async def teach(m: Message, bot: Bot):
    """Owner DM: send emoji-pack / sticker-pack links (or premium emoji) and the bot saves them."""
    pairs, stickers, bad = [], [], []
    for e in m.entities or []:
        if e.type == "custom_emoji":
            pairs.append((e.extract_from(m.text), e.custom_emoji_id))
    for kind, name in emojis.LINK_RE.findall(m.text):
        try:
            st = await bot.get_sticker_set(name)
        except TelegramAPIError:
            bad.append(name)
            continue
        if st.sticker_type == "custom_emoji":
            pairs += [(x.emoji or "", x.custom_emoji_id) for x in st.stickers if x.custom_emoji_id]
        else:
            stickers += st.stickers
    n = await emojis.add(pairs) if pairs else 0
    if stickers:
        await chat_h.add_stickers(stickers)
    out = []
    if pairs:
        out.append(f"{n} naye premium emoji")
    if stickers:
        out.append(f"{len(stickers)} stickers")
    msg = ("Save kar liye 💗 " + " + ".join(out)) if out else "Kuch save nahi hua 🥺"
    if bad:
        msg += "\nYe pack nahi mile: " + ", ".join(esc(b) for b in bad)
    await emojis.reply(m, msg)


@router.message(F.text, _action)
async def smart(m: Message, bot: Bot, act: str, nick: str = ""):
    uid, text = m.from_user.id, m.text
    if act == "voicetest":
        return await voice.preview(m, (re.search(r"voice\s*test\s+(\w+)", text, re.I) or [None, ""])[1])
    if act == "time":
        n = datetime.now(M.IST)
        return await emojis.reply(m, f"🕒 {n:%I:%M %p}, {n:%A %d %B %Y} (IST)")
    if act == "members":
        if m.chat.type == "private":
            return await emojis.reply(m, "Yahan to bas hum dono hain 😌")
        try:
            total = await bot.get_chat_member_count(m.chat.id)
            adm = len(await bot.get_chat_administrators(m.chat.id))
        except TelegramAPIError:
            return await emojis.reply(m, "Abhi count nahi mil raha, thodi der baad puchna 🥺")
        return await emojis.reply(m, f"👥 <b>{esc(m.chat.title or 'Is GC')}</b>\nMembers: {total} (bots mila ke)\nAdmins: {adm}")
    if act in ("nick", "nick_del"):
        t = m.reply_to_message.from_user
        await col("chat_people").document(str(t.id)).set({"nick": nick if act == "nick" else ""}, merge=True)
        if act == "nick_del":
            return await emojis.reply(m, "Theek hai, ab uska naam wapas normal 🙂")
        return await emojis.reply(m, f"Done 😌 ab se {esc(t.first_name)} ko <b>{esc(nick)}</b> bulaungi")
    if act == "songs":
        return await emojis.reply(m, _songs_text(m), disable_web_page_preview=True)
    if act == "add":
        await chat_h.add_sticker(m.reply_to_message.sticker)
        return await emojis.reply(m, "Save kar liya boss 💗")
    if act == "del":
        await chat_h.remove_sticker(m.reply_to_message.sticker)
        return await emojis.reply(m, "Hata diya, ab ye nahi bhejungi 😌")
    if act == "forget":
        await memory.forget(uid)
        C.forget(uid)
        return await emojis.reply(m, "Theek hai, tumhari saari yaadein mita di 🥺")
    try:
        coin = await M.find_coin(text)
        cur = (await M.prices([coin])).get(coin) if coin else None
    except Exception:  # noqa: BLE001
        log.exception("price fetch failed")
        return await emojis.reply(m, "Market ka data abhi nahi mil raha, thodi der me puchna 🥺")
    if act == "price":
        if not cur:
            return await chat_h.chat(m, bot)          # not a coin question
        ch = cur.get("usd_24h_change") or 0
        return await emojis.reply(m, f"{'📈' if ch >= 0 else '📉'} <b>{esc(coin.title())}</b>\n"
                             f"${cur['usd']:,.8g}  |  ₹{cur['inr']:,.8g}\n24h: {ch:+.2f}%")

    job = {"uid": uid, "chat_id": m.chat.id, "created": now()}
    if cur:
        # numbers inside "24h" or "10 min" are not price targets
        tg = M.target(re.sub(r"\d+\s*(?:h|hr|hours?|min\w*)\b", " ", text, flags=re.I))
        if not tg:
            return await emojis.reply(m, "Kis price pe alert du? Jaise: kawai btc 100000 pe alert")
        val, ccy = tg
        job |= {"kind": "price", "coin": coin, "target": val, "ccy": ccy, "up": val >= cur[ccy]}
        ok = f"Done ✅ {coin.title()} {val:,.8g} {ccy.upper()} {'ke upar' if job['up'] else 'ke niche'} gaya to bataungi"
    else:
        if not REMIND_RE.search(text):
            return await chat_h.chat(m, bot)          # just normal talk like "bata na"
        at = M.when(text)
        if not at:
            return await emojis.reply(m, "Kab yaad dilau? Jaise: 10 min baad, ya kal 7 baje subah")
        job |= {"kind": "time", "at": at, "note": C.strip_trigger(text)[:200]}
        ok = f"Done ⏰ {at:%d %b, %I:%M %p} (IST) pe yaad dila dungi"
    await col("alerts").add(job)
    if await _can_dm(bot, uid):
        return await emojis.reply(m, esc(ok))
    me = (await bot.me()).username
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Start karo 💗", url=f"https://t.me/{me}?start=alert")]])
    await emojis.reply(m, esc(ok) + "\nDM me alert ke liye pehle mujhe start karna hoga 👇", reply_markup=kb)


async def _fire(bot: Bot, a: dict, msg: str) -> None:
    try:
        await bot.send_message(a["uid"], msg)
    except TelegramAPIError:        # not started: tell them where they asked
        await bot.send_message(a["chat_id"], f'<a href="tg://user?id={a["uid"]}">Suno</a>, {msg}')


async def alert_loop(bot: Bot) -> None:
    tick = 0
    while True:
        try:
            docs = [d async for d in col("alerts").stream()]
            coins = list({d.to_dict()["coin"] for d in docs if d.to_dict()["kind"] == "price"})
            live = {}
            if coins and tick % 4 == 0:          # prices every ~60s, reminders every 15s
                try:
                    live = await M.prices(coins)
                except Exception:  # noqa: BLE001
                    log.warning("alert price fetch failed", exc_info=True)
            for d in docs:
                a, msg = d.to_dict(), None
                if a["kind"] == "time" and a["at"] <= now():
                    msg = "⏰ Yaad dilane ko bola tha: " + esc(a["note"])
                elif a["kind"] == "price" and a["coin"] in live:
                    p = live[a["coin"]][a["ccy"]]
                    if (p >= a["target"]) if a["up"] else (p <= a["target"]):
                        msg = f"🚨 {a['coin'].title()} abhi {p:,.8g} {a['ccy'].upper()} hai (target {a['target']:,.8g})"
                if msg:
                    await d.reference.delete()
                    try:
                        await _fire(bot, a, msg)
                    except TelegramAPIError:
                        log.warning("alert delivery failed for %s", a["uid"])
        except Exception:
            log.exception("alert tick failed")
        tick += 1
        await asyncio.sleep(15)
      
