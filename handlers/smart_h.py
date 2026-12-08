"""Prices, price alerts, reminders, sticker manage, forget-me. Must be registered before chat_h."""
from __future__ import annotations

import asyncio
import logging
import re

from aiogram import Bot, F, Router
from aiogram.enums import ChatAction
from aiogram.exceptions import TelegramAPIError
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message

from ..db import col, now
from ..fonts import sc
from ..services import chatbot as C
from ..services import market as M
from ..services import memory
from ..ui import esc
from . import chat_h

log = logging.getLogger("kawaii.smart")
router = Router(name="smart")
ADD_RE = re.compile(r"sticker.*\b(add|save)\b|\b(add|save)\b.*sticker", re.I)
DEL_RE = re.compile(r"sticker.*(hata|remove|delete|mat\s+bhej)|(remove|delete|hata).*sticker", re.I)
FORGET_RE = re.compile(r"\b(meri|mera)\s+(yaade\w*|yaadein|memory|data|chats?)\s+(delete|mita|bhula|bhool|bhul|hata)|\bforget me\b", re.I)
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
    if FORGET_RE.search(t):
        return {"act": "forget"}
    if M.ALERT_RE.search(t):
        return {"act": "alert"}
    if M.PRICE_RE.search(t):
        return {"act": "price"}
    return False


async def _can_dm(bot: Bot, uid: int) -> bool:
    try:
        await bot.send_chat_action(uid, ChatAction.TYPING)
        return True
    except TelegramAPIError:
        return False


@router.message(F.text, _action)
async def smart(m: Message, bot: Bot, act: str):
    uid, text = m.from_user.id, m.text
    if act == "add":
        await chat_h.add_sticker(m.reply_to_message.sticker)
        return await m.reply("Save kar liya boss 💗")
    if act == "del":
        await chat_h.remove_sticker(m.reply_to_message.sticker)
        return await m.reply("Hata diya, ab ye nahi bhejungi 😌")
    if act == "forget":
        await memory.forget(uid)
        C.forget(uid)
        return await m.reply("Theek hai, tumhari saari yaadein mita di 🥺")
    try:
        coin = await M.find_coin(text)
        cur = (await M.prices([coin])).get(coin) if coin else None
    except Exception:  # noqa: BLE001
        log.exception("price fetch failed")
        return await m.reply("Market ka data abhi nahi mil raha, thodi der me puchna 🥺")
    if act == "price":
        if not cur:
            return await chat_h.chat(m, bot)          # not a coin question
        ch = cur.get("usd_24h_change") or 0
        return await m.reply(f"{'📈' if ch >= 0 else '📉'} <b>{esc(coin.title())}</b>\n"
                             f"${cur['usd']:,.8g}  |  ₹{cur['inr']:,.8g}\n24h: {ch:+.2f}%")

    job = {"uid": uid, "chat_id": m.chat.id, "created": now()}
    if cur:
        # numbers inside "24h" or "10 min" are not price targets
        tg = M.target(re.sub(r"\d+\s*(?:h|hr|hours?|min\w*)\b", " ", text, flags=re.I))
        if not tg:
            return await m.reply("Kis price pe alert du? Jaise: kawai btc 100000 pe alert")
        val, ccy = tg
        job |= {"kind": "price", "coin": coin, "target": val, "ccy": ccy, "up": val >= cur[ccy]}
        ok = f"Done ✅ {coin.title()} {val:,.8g} {ccy.upper()} {'ke upar' if job['up'] else 'ke niche'} gaya to bataungi"
    else:
        if not REMIND_RE.search(text):
            return await chat_h.chat(m, bot)          # just normal talk like "bata na"
        at = M.when(text)
        if not at:
            return await m.reply("Kab yaad dilau? Jaise: 10 min baad, ya kal 7 baje subah")
        job |= {"kind": "time", "at": at, "note": C.strip_trigger(text)[:200]}
        ok = f"Done ⏰ {at:%d %b, %I:%M %p} (IST) pe yaad dila dungi"
    await col("alerts").add(job)
    if await _can_dm(bot, uid):
        return await m.reply(esc(ok))
    me = (await bot.me()).username
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Start karo 💗", url=f"https://t.me/{me}?start=alert")]])
    await m.reply(esc(ok) + "\nDM me alert ke liye pehle mujhe start karna hoga 👇", reply_markup=kb)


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
