"""Frame-by-frame animations (edit-based, so they also work in groups) and rich result cards.

An animation is: send frame 1, edit it into frame 2, 3 ... and finally into the result card.
Everything is decoration - if an edit fails the final result is still delivered.
"""
from __future__ import annotations

import asyncio
import logging

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter
from aiogram.types import InlineKeyboardMarkup, Message

from . import rich
from .fonts import sc
from .richfmt import Rich, bar, doc, footer, h, hr, p, quote, table

log = logging.getLogger("kawaii.anim")

# a result text starting with one of these is an error / cooldown notice -> no animation
_ERR = ("⏳", "😴", "🧭 ", "❌", "🕛", "🕶", "💀", "🙈", "🛡", "🪫", "🔍", "🤖")


def is_error(text) -> bool:
    plain = str(text).lstrip()
    return plain.startswith(_ERR)


def frame(icon: str, title: str, line: str, step: int, total: int, extra: str = "") -> Rich:
    """One animation frame: big title, a quote line and a progress bar."""
    pct = round(100 * step / total)
    return doc(h(sc(f"{icon} {title}"), 2),
               quote(line),
               p(f"<b>{bar(step, total, 10)}</b>  {pct}%"),
               extra)


class Anim:
    """Plays frames in one message, then swaps in the final card."""

    def __init__(self, bot: Bot, chat_id: int, *, thread: int | None = None, reply_to: int | None = None,
                 message: Message | None = None):
        self.bot, self.chat_id, self.thread, self.reply_to = bot, chat_id, thread, reply_to
        self.msg: Message | None = message  # pass an existing message (button press) to animate it in place

    async def play(self, frames: list[Rich], delay: float = 0.9) -> None:
        for i, f in enumerate(frames):
            try:
                if self.msg is None:
                    self.msg = await rich.send_text(self.bot, self.chat_id, f, None, thread=self.thread,
                                                    reply_to=self.reply_to)
                else:
                    await rich.edit_text(self.bot, f, None, chat_id=self.chat_id, message_id=self.msg.message_id)
            except TelegramRetryAfter as e:
                await asyncio.sleep(min(e.retry_after, 3))
            except Exception as e:  # noqa: BLE001  decoration only
                log.debug("frame failed: %s", e)
            if i < len(frames) - 1:
                await asyncio.sleep(delay)

    async def finish(self, result, markup: InlineKeyboardMarkup | None = None) -> None:
        if self.msg is not None:
            try:
                await rich.edit_text(self.bot, result, markup, chat_id=self.chat_id, message_id=self.msg.message_id)
                return
            except TelegramBadRequest as e:
                if "not modified" in str(e).lower():
                    return
            except Exception as e:  # noqa: BLE001
                log.debug("final edit failed: %s", e)
        self.msg = await rich.send_text(self.bot, self.chat_id, result, markup, thread=self.thread,
                                        reply_to=self.reply_to)


# ----------------------------------------------------------------------------- robbery
def rob_frames(rm: str, vm: str) -> list[Rich]:
    return [
        frame("🕶️", "Sneaking in…", f"{rm} pulls on a mask and creeps toward {vm}… 🌙", 1, 5, p("👣 👣 👣")),
        frame("🔦", "Scouting the target", f"{rm} checks the guards, the cameras, the exits… 👀", 2, 5, p("🏙️ ▫️ 📹 ▫️ 🚪")),
        frame("🔓", "Picking the lock", f"Click… click… {rm} is working on {vm}'s wallet 🔐", 3, 5, p("🗝️ ✨ 🔒")),
        frame("💨", "Grabbing the cash!", f"{rm} snatches the loot and sprints! 🏃‍♂️💨", 4, 5, p("💴 💴 💴 🏃‍♂️💨")),
        frame("⚖️", "Counting the haul…", "Did the escape work? 🚓", 5, 5, p("🎲 🎲 🎲")),
    ]


def rob_success(rm: str, vm: str, stolen: str, tax_pct: str, tax: str, net: str, ach: list[str]) -> Rich:
    return doc(
        h(sc("🏴‍☠️ Robbery successful!"), 2),
        quote(sc("A perfect heist! ") + f"{rm} " + sc("slipped away with the loot from ") + f"{vm} 💨", "KAWAII"),
        table([[sc("💰 Stolen"), f"<b>{stolen}</b> Yen"],
               [sc(f"🧾 Tax ({tax_pct}%)"), f"−{tax} Yen"],
               [sc("💴 You receive"), f"<b>{net}</b> Yen"]], bordered=True, striped=True),
        ach_block(ach),
        hr() + footer(sc("Crime pays… sometimes 😈")))


def rob_fail(rm: str, vm: str, ach: list[str]) -> Rich:
    return doc(
        h(sc("🚨 Busted!"), 2),
        quote(f"{rm} " + sc("tried to rob ") + f"{vm} " + sc("but the police showed up! 🚓"), "KAWAII"),
        table([[sc("💰 Stolen"), "0 Yen"], [sc("⚖️ Result"), sc("Caught red-handed ❌")]], bordered=True),
        ach_block(ach),
        hr() + footer(sc("Better luck next time 🍀")))


def ach_block(names: list[str]) -> str:
    if not names:
        return ""
    return "".join(p(sc("🏅 Achievement unlocked: ") + f"<b>{x}</b> ✨") for x in names)


# ----------------------------------------------------------------------------- other actions
def daily_frames() -> list[Rich]:
    return [frame("🎁", "Opening your daily box…", "Something shiny is inside… ✨", 1, 3, p("🎀 🎁 🎀")),
            frame("✨", "Sparkles everywhere!", "Almost there… 💫", 2, 3, p("🌟 ✨ 🌟 ✨ 🌟"))]


def weekly_frames() -> list[Rich]:
    return [frame("🎊", "Unwrapping the weekly chest…", "It's heavy! 💰", 1, 3, p("📦 🔒")),
            frame("🗝️", "Unlocking…", "Click! 🔓", 2, 3, p("🗝️ ✨ 📦"))]


def work_frames() -> list[Rich]:
    return [frame("💼", "Heading to work…", "Coffee in hand, deadline in mind ☕", 1, 3, p("🚶 ☕ 🏢")),
            frame("⌨️", "Grinding…", "Typing, meeting, repeat 🧑‍💻", 2, 3, p("💻 📊 📞"))]


def explore_frames(place: str = "") -> list[Rich]:
    where = place or "the unknown"
    return [frame("🧭", "Setting out…", f"Off to {where}! 🎒", 1, 3, p("🗺️ 👣 🧭")),
            frame("🔍", "Searching around…", "Something is glittering over there… 👀", 2, 3, p("🌿 🔍 ✨"))]


async def play_result(bot: Bot, chat_id: int, frames: list[Rich], result, markup=None, *, thread=None,
                      reply_to=None, message: Message | None = None, delay: float = 0.8) -> None:
    """Animate (unless `result` is an error notice) and then show the result."""
    a = Anim(bot, chat_id, thread=thread, reply_to=reply_to, message=message)
    if not is_error(result):
        await a.play(frames, delay)
    await a.finish(result, markup)
