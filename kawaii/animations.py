"""Small frame-by-frame animations (classic messages, edited in place) and compact result lines.

Everything is deliberately tiny: one short message that changes while the action "happens", then
ends as a 2-3 line result. If an edit fails the final result is still delivered.
"""
from __future__ import annotations

import asyncio
import logging

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter
from aiogram.types import InlineKeyboardMarkup, Message, ReplyParameters

from .fonts import sc
from .richfmt import bar

log = logging.getLogger("kawaii.anim")

# a result starting with one of these is an error / cooldown notice -> shown directly, no animation
_ERR = ("⏳", "😴", "🧭 ", "❌", "🕛", "🕶", "💀", "🙈", "🛡", "🪫", "🔍", "🤖")


def is_error(text) -> bool:
    return str(text).lstrip().startswith(_ERR)


def frame(icon: str, line: str, step: int, total: int) -> str:
    """'🔓 picking the pocket…' + a small progress bar."""
    return f"{icon} {line}\n<code>{bar(step, total, 8)}</code> {round(100 * step / total)}%"


class Anim:
    """Plays frames in one message, then swaps in the final text."""

    def __init__(self, bot: Bot, chat_id: int, *, thread: int | None = None, reply_to: int | None = None,
                 message: Message | None = None):
        self.bot, self.chat_id, self.thread, self.reply_to = bot, chat_id, thread, reply_to
        self.msg: Message | None = message  # pass an existing message (button press) to animate it in place

    async def _send(self, text: str, markup: InlineKeyboardMarkup | None = None) -> Message:
        rp = ReplyParameters(message_id=self.reply_to, allow_sending_without_reply=True) if self.reply_to else None
        return await self.bot.send_message(self.chat_id, text, message_thread_id=self.thread,
                                           reply_parameters=rp, reply_markup=markup)

    async def _edit(self, text: str, markup: InlineKeyboardMarkup | None = None) -> None:
        await self.bot.edit_message_text(text, chat_id=self.chat_id, message_id=self.msg.message_id,
                                         reply_markup=markup)

    async def play(self, frames: list[str], delay: float = 0.9) -> None:
        for i, f in enumerate(frames):
            try:
                if self.msg is None:
                    self.msg = await self._send(f)
                else:
                    await self._edit(f)
            except TelegramRetryAfter as e:
                await asyncio.sleep(min(e.retry_after, 3))
            except Exception as e:  # noqa: BLE001  decoration only
                log.debug("frame failed: %s", e)
            if i < len(frames) - 1:
                await asyncio.sleep(delay)

    async def finish(self, result: str, markup: InlineKeyboardMarkup | None = None) -> None:
        if self.msg is not None:
            try:
                await self._edit(result, markup)
                return
            except TelegramBadRequest as e:
                if "not modified" in str(e).lower():
                    return
            except Exception as e:  # noqa: BLE001
                log.debug("final edit failed: %s", e)
        self.msg = await self._send(result, markup)


# ----------------------------------------------------------------------------- robbery
def rob_frames(rm: str, vm: str) -> list[str]:
    return [
        frame("🕶️", f"{rm} " + sc("is sneaking up on") + f" {vm}…", 2, 8),
        frame("🔓", sc("Picking the pocket…") + " 🤫", 5, 8),
        frame("💨", sc("Grabbing the cash and running!"), 7, 8),
    ]


def _ach(names: list[str]) -> str:
    return "".join(sc("\n🏅 Achievement unlocked: ") + f"<b>{x}</b>!" for x in names)


def rob_success(rm: str, vm: str, stolen: str, tax_pct: str, tax: str, net: str, ach: list[str]) -> str:
    return (f"🏴‍☠️ {rm} " + sc("robbed") + f" {vm}!\n"
            f"💰 <b>{stolen}</b> " + sc("Yen stolen") + f"  ·  🧾 −{tax} " + sc("tax") + f"\n"
            f"💴 " + sc("You got") + f" <b>{net}</b> " + sc("Yen") + _ach(ach))


def rob_fail(rm: str, vm: str, ach: list[str]) -> str:
    return (f"🚨 {rm} " + sc("tried to rob") + f" {vm} " + sc("but got caught!") + " 🚓\n"
            + sc("❌ No Yen stolen") + _ach(ach))


# ----------------------------------------------------------------------------- other actions
def daily_frames() -> list[str]:
    return [frame("🎁", sc("Opening your daily box…"), 3, 8), frame("✨", sc("Sparkles everywhere!"), 7, 8)]


def weekly_frames() -> list[str]:
    return [frame("📦", sc("Unwrapping the weekly chest…"), 3, 8), frame("🔓", sc("Unlocking…"), 7, 8)]


def work_frames() -> list[str]:
    return [frame("💼", sc("Heading to work… ☕"), 3, 8), frame("⌨️", sc("Grinding away…"), 7, 8)]


def explore_frames() -> list[str]:
    return [frame("🧭", sc("Setting out…"), 3, 8), frame("🔍", sc("Searching around…"), 7, 8)]


async def play_result(bot: Bot, chat_id: int, frames: list[str], result: str, markup=None, *, thread=None,
                      reply_to=None, message: Message | None = None, delay: float = 0.8) -> None:
    """Animate (unless `result` is an error notice) and then show the result."""
    a = Anim(bot, chat_id, thread=thread, reply_to=reply_to, message=message)
    if not is_error(result):
        await a.play(frames, delay)
    await a.finish(result, markup)
                          
