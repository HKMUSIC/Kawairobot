"""Arcade: every game is drawn as a Rich Message (tables, quotes, collapsible blocks) and updates live.

Fast sessions (RPS, hangman, word chain, bingo, mafia, WYR, text quizzes) live in memory: a restart ends them,
rewards already paid stay. The quiz system is fully persistent (see services/quiz.py).
"""
from __future__ import annotations

import asyncio
import logging
import os
import random
import time
from collections import Counter

from aiogram import F, Bot, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message, ReactionTypeEmoji

from .. import rich
from ..config import get_config
from ..data import content as C
from ..fonts import sc
from ..games import engine as E
from ..richfmt import bar, details, doc, h, hr, p, pre, quote, table, ul
from ..services import moderation as mod, quiz
from . import chess_h
from ..services.rewards import reward_game
from ..services.settings import get_settings
from ..services.stats import track
from ..ui import btn, esc, fmt, kb, mention, n, nav, reply, show
from .common import is_group, owner_only_cb, spawn

log = logging.getLogger(__name__)
router = Router(name="arcade")

INFO = {
    "survival": "Kill, revive and shield other players. Reply /kill to a player, /revive to come back, /shield 1d|2d for protection.",
    "bingo": "Join the lobby, get a private 5×5 card and watch numbers get drawn. Press BINGO when you complete a line!",
    "wordchain": "Type a word starting with the last letter of the previous word. No repeats, no playing twice in a row!",
    "tod": "Press Truth or Dare and get a prompt. Be brave!",
    "mafia": "5+ players. Mafia kill at night, villagers vote by day. Everyone must have started the bot in private first.",
    "quiz": "A general-knowledge multiple-choice question. First correct answer wins Yen!",
    "animequiz": "An anime multiple-choice question. First correct answer wins Yen!",
    "guesschar": "Guess the anime character from the clues. Type your answer in chat!",
    "emojiquiz": "Decode the emojis into a movie/anime title. Type your answer in chat!",
    "wyr": "Vote on a would-you-rather dilemma.",
    "hangman": "Guess the word one letter at a time. 6 mistakes and it's over!",
    "rps": "Rock Paper Scissors - challenge the chat or play against the bot.",
    "chess": "Full chess on a tap-to-move board. Use /chess to play the bot, or tag / reply to a player with /chess to start a match with them.",
}
TITLES = {
    "survival": "⚔️ Kill, Revive & Shield", "bingo": "🎱 Bingo", "wordchain": "🔗 Word Chain", "tod": "🎭 Truth or Dare",
    "mafia": "🕵️ Mafia", "quiz": "🧠 Quiz", "animequiz": "🎌 Anime Quiz", "guesschar": "👤 Guess the Character",
    "emojiquiz": "😀 Emoji Quiz", "wyr": "🤔 Would You Rather?", "hangman": "🔤 Hangman", "rps": "✂️ Rock Paper Scissors",
    "chess": "♟️ Chess",
}
RULES = {
    "bingo": ["2+ players, host starts", "A number is drawn every 6 seconds", "Complete any line and press 🎉 BINGO!"],
    "wordchain": ["3+ letters, no repeats", "No playing twice in a row", "Ends after 90s of silence"],
    "mafia": ["5-12 players, everyone must /start me in private", "Night: mafia kills, doctor saves, detective checks", "Day: vote out a suspect"],
    "hangman": ["6 mistakes allowed", "Anyone in the chat can guess", "The solver earns the Yen"],
    "rps": ["Challenge the chat or the bot", "Choices stay secret until both played", "Winner earns Yen"],
    "emojiquiz": ["60 seconds", "Type the answer in chat", "A hint appears at 30s"],
    "guesschar": ["60 seconds", "Type the name in chat", "A hint appears at 30s"],
    "wyr": ["Vote A or B", "Change your vote any time", "Voting closes in 3 minutes"],
    "tod": ["Press a button", "The prompt is for YOU", "Chain as many as you like"],
    "chess": ["/chess = play the bot · /chess @user (or reply) = play a person", "Tap a piece, then tap a blue dot to move",
              "Flip Board · Undo · Finish Game live under the board", "Winner earns Yen (games of 5+ moves each)"],
    "quiz": ["First correct answer wins", "One attempt per player", "Owner-capped rewards"],
    "animequiz": ["First correct answer wins", "One attempt per player", "Owner-capped rewards"],
}
GROUP_ONLY = {"survival", "bingo", "wordchain", "tod", "mafia", "quiz", "animequiz", "guesschar", "emojiquiz", "wyr", "hangman"}

ACTIVE: dict[int, dict] = {}          # chat_id -> text-game session (wordchain / emojiquiz / guesschar)
RPS: dict[tuple, dict] = {}
HM: dict[int, dict] = {}
BG: dict[int, dict] = {}
WY: dict[tuple, dict] = {}
MF: dict[int, dict] = {}
_wordlist: set[str] | None = None


def _words() -> set[str] | None:
    global _wordlist
    p_ = get_config().wordlist_path
    if _wordlist is None and p_ and os.path.exists(p_):
        with open(p_, encoding="utf-8") as f:
            _wordlist = {w.strip().lower() for w in f if w.strip()}
    return _wordlist


async def _settle(bot: Bot, chat_id: int, uid: int, game: str, key: str, setting: str, won: bool = True) -> int:
    s = await get_settings()
    paid = await reward_game(uid, int(s[setting]), game, key, chat_id) if won else 0
    await track(uid, "game_won" if won else "game_played", chat_id)
    return paid


async def _put(bot: Bot, chat_id: int, mid: int, html, markup=None) -> None:
    """Edit a game card; a failed edit (deleted message, flood wait) must never kill the game."""
    try:
        await rich.edit(bot, html, markup, chat_id=chat_id, message_id=mid)
    except TelegramAPIError as e:
        log.debug("edit failed in %s: %s", chat_id, e)


def _card(title: str, *blocks: str):
    return doc(h(sc(title), 2), *blocks)


def _prize(paid: int) -> str:
    return fmt("💴 +{p} Yen", p=n(paid)) if paid else sc("💴 Daily reward cap reached")


def _start_kb(game: str, uid: int):
    return kb([btn("▶️ Start", f"gm:{game}:{uid}", style="success")], nav(uid, "arcade"))


# ------------------------------------------------------------------ arcade menu + dispatch
@router.callback_query(F.data.startswith("ar:"))
async def cb_arcade(q: CallbackQuery):
    _, game, uid = q.data.split(":")
    if not await owner_only_cb(q, int(uid)):
        return
    u = q.from_user.id
    where = sc("Groups only") if game in GROUP_ONLY else sc("Groups & private chat")
    if game == "survival":
        text = _card(TITLES[game], quote(sc(INFO[game])), table([
            [sc("/kill"), sc("Reply to a player to eliminate them")], [sc("/revive"), sc("Pay Yen to come back")],
            [sc("/shield 1d|2d"), sc("Protection from kills and robberies")]], bordered=False, striped=True),
            p(f"<i>{where}</i>"))
        await show(q, text, kb(
            [btn("📋 Status", f"sv:status:{u}"), btn("🌸 Survivors", f"sv:survivors:{u}")],
            [btn("🛡️ Shield 1d", f"sv:shield1d:{u}"), btn("🛡️ Shield 2d", f"sv:shield2d:{u}")],
            [btn("💫 Revive me", f"sv:revive:{u}")], nav(u, "arcade")))
        return
    text = _card(TITLES[game], quote(sc(INFO[game])), h(sc("How it works"), 4),
                 ul([sc(r) for r in RULES.get(game, [])]), p(f"<i>{where}</i>"))
    await show(q, text, _start_kb(game, u))


@router.callback_query(F.data.startswith("gm:"))
async def cb_start_game(q: CallbackQuery, bot: Bot):
    parts = q.data.split(":")
    if len(parts) > 2 and not await owner_only_cb(q, int(parts[2])):
        return
    await q.answer()
    await start_game(q.message, q.from_user, bot, parts[1])


async def start_game(m: Message, user, bot: Bot, game: str) -> None:
    if game in GROUP_ONLY and not is_group(m.chat):
        return await reply(m, doc(h(sc("🎮 Group game"), 3), p(fmt("This game is played in groups. Add me to a group and use /{g}!", g=game))))
    fn = {"quiz": g_quiz, "animequiz": g_anime, "rps": g_rps, "hangman": g_hangman, "wordchain": g_wordchain,
          "bingo": g_bingo, "tod": g_tod, "wyr": g_wyr, "emojiquiz": g_emoji, "guesschar": g_char, "mafia": g_mafia,
          "chess": chess_h.g_chess}[game]
    await fn(m, user, bot)


def _mk(game):
    async def h_(m: Message, bot: Bot):
        await start_game(m, m.from_user, bot, game)
    return h_


for _g in ("quiz", "animequiz", "rps", "hangman", "wordchain", "bingo", "tod", "wyr", "emojiquiz", "guesschar", "mafia"):
    router.message.register(_mk(_g), Command(_g))


@router.message(Command("endgame"))
async def cmd_endgame(m: Message, bot: Bot):
    if not is_group(m.chat):
        return
    if not await mod.can(bot, m.chat.id, m.from_user.id, "lock"):
        return await reply(m, fmt("🚫 Only admins can end games."))
    gid = m.chat.id
    for d in (ACTIVE, HM, BG, MF):
        d.pop(gid, None)
    chess_h.stop_chat_games(gid)
    await reply(m, doc(h(sc("🛑 Games ended"), 3), p(sc("All running games in this chat were stopped."))))


# ------------------------------------------------------------------ MCQ quiz (persistent engine)
async def _mcq(m: Message, bot: Bot, kind: str):
    res = await quiz.post_question(bot, m.chat.id, manual=True, kind=kind)
    if res == "open":
        await reply(m, fmt("⏳ A question is already open in this group!"))
    elif res == "empty":
        await reply(m, fmt("📭 The question bank is empty. The owner must run scripts/seed_questions.py."))


async def g_quiz(m, u, bot):
    await _mcq(m, bot, "general")


async def g_anime(m, u, bot):
    await _mcq(m, bot, "anime")


@router.callback_query(F.data.startswith("qz:"))
async def cb_quiz(q: CallbackQuery, bot: Bot):
    _, sid, idx = q.data.split(":")
    await quiz.answer(bot, q, sid, int(idx))


# ------------------------------------------------------------------ Rock Paper Scissors
_RPS_ICON = {"r": "🪨", "p": "📄", "s": "✂️"}


def _rps_kb(mid: int):
    row = [btn("🪨 Rock", f"rp:{mid}:r"), btn("📄 Paper", f"rp:{mid}:p"), btn("✂️ Scissors", f"rp:{mid}:s")]
    return kb(row, [btn("🤖 Host vs bot", f"rp:{mid}:b", style="primary")])


def _rps_wait(s: dict):
    def seat(uid):
        if uid is None:
            return sc("⏳ waiting for an opponent…"), ""
        return mention(uid, s["names"][uid]), sc("✅ ready") if uid in s["c"] else sc("🤔 choosing…")
    (hn, hs), (on, os_) = seat(s["host"]), seat(s["opp"])
    return _card("✂️ Rock · Paper · Scissors",
                 table([[sc("Player 1"), hn, hs], [sc("Player 2"), on, os_]], striped=True),
                 quote(sc("Pick your move - choices stay secret until both have played.")))


async def g_rps(m: Message, user, bot: Bot):
    s = {"host": user.id, "opp": None, "c": {}, "names": {user.id: user.first_name}, "t": time.time()}
    msg = await rich.send(bot, m.chat.id, _rps_wait(s), None, thread=m.message_thread_id if m.is_topic_message else None)
    key = (m.chat.id, msg.message_id)
    RPS[key] = s
    await _put(bot, m.chat.id, msg.message_id, _rps_wait(s), _rps_kb(msg.message_id))
    spawn(_rps_expire(bot, key, s))


async def _rps_expire(bot: Bot, key: tuple, s: dict):
    await asyncio.sleep(300)
    if RPS.get(key) is s:
        RPS.pop(key, None)
        await _put(bot, key[0], key[1], _card("✂️ Rock · Paper · Scissors", p(sc("⌛ Nobody finished this match in time."))))


async def _rps_reveal(bot: Bot, chat_id: int, mid: int, left: str, right: str, a: str, b: str, verdict: str, win: bool):
    """3-2-1 countdown that morphs the card, then the result."""
    for frame in ("✊ " + sc("Rock…"), "✋ " + sc("Paper…"), "✌️ " + sc("Scissors…"), "🔥 " + sc("SHOOT!")):
        await _put(bot, chat_id, mid, _card("✂️ Rock · Paper · Scissors", h(frame, 1)))
        await asyncio.sleep(0.7)
    await _put(bot, chat_id, mid, _card("✂️ Rock · Paper · Scissors", h(f"{a}  ⚔️  {b}", 1), p(f"{left}  ·  {right}"), hr(), h(verdict, 3)))


@router.callback_query(F.data.startswith("rp:"))
async def cb_rps(q: CallbackQuery, bot: Bot):
    _, mid, mv = q.data.split(":")
    chat_id = q.message.chat.id
    key = (chat_id, int(mid))
    s = RPS.get(key)
    u = q.from_user
    if not s or time.time() - s["t"] > 300:
        RPS.pop(key, None)
        return await q.answer(sc("This game expired."), show_alert=True)
    if mv == "b":
        if u.id != s["host"]:
            return await q.answer(sc("Only the host can play vs the bot."), show_alert=True)
        if s["host"] not in s["c"]:
            return await q.answer(sc("Pick your move first (Rock / Paper / Scissors), then press 'Host vs bot'."), show_alert=True)
        RPS.pop(key, None)
        await q.answer()
        mine, theirs = s["c"][s["host"]], random.choice("rps")
        res = E.rps_winner(mine, theirs)
        if res == 1:
            paid = await _settle(bot, chat_id, u.id, "rps", f"rps_{chat_id}_{mid}", "reward_rps_win")
            verdict = fmt("🏆 {u} wins! ", u=mention(u.id, u.first_name)) + _prize(paid)
        else:
            await track(u.id, "game_played", chat_id)
            verdict = sc("🤝 Draw!") if res == 0 else sc("💥 The bot wins!")
        await _rps_reveal(bot, chat_id, int(mid), mention(u.id, u.first_name), "🤖 Kawaii",
                          _RPS_ICON[mine], _RPS_ICON[theirs], verdict, res == 1)
        return
    if s["opp"] is None and u.id != s["host"]:
        s["opp"] = u.id
        s["names"][u.id] = u.first_name
    if u.id not in (s["host"], s["opp"]):
        return await q.answer(sc("This match already has two players."), show_alert=True)
    s["c"][u.id] = mv
    await q.answer(fmt("You chose {m}", m=_RPS_ICON[mv]))
    if len(s["c"]) < 2:
        return await _put(bot, chat_id, int(mid), _rps_wait(s), _rps_kb(int(mid)))
    RPS.pop(key, None)
    a, b = s["host"], s["opp"]
    res = E.rps_winner(s["c"][a], s["c"][b])
    if res == 0:
        for pl in (a, b):
            await track(pl, "game_played", chat_id)
        verdict = sc("🤝 Draw! Nobody wins this round.")
    else:
        w, lo = (a, b) if res == 1 else (b, a)
        paid = await _settle(bot, chat_id, w, "rps", f"rps_{chat_id}_{mid}", "reward_rps_win")
        await track(lo, "game_played", chat_id)
        verdict = fmt("🏆 {w} wins! ", w=mention(w, s["names"][w])) + _prize(paid)
    await _rps_reveal(bot, chat_id, int(mid), mention(a, s["names"][a]), mention(b, s["names"][b]),
                      _RPS_ICON[s["c"][a]], _RPS_ICON[s["c"][b]], verdict, res != 0)


# ------------------------------------------------------------------ Hangman
_GALLOWS = [
    "  +---+\n  |   |\n      |\n      |\n      |\n      |\n=========",
    "  +---+\n  |   |\n  O   |\n      |\n      |\n      |\n=========",
    "  +---+\n  |   |\n  O   |\n  |   |\n      |\n      |\n=========",
    "  +---+\n  |   |\n  O   |\n /|   |\n      |\n      |\n=========",
    "  +---+\n  |   |\n  O   |\n /|\\  |\n      |\n      |\n=========",
    "  +---+\n  |   |\n  O   |\n /|\\  |\n /    |\n      |\n=========",
    "  +---+\n  |   |\n  O   |\n /|\\  |\n / \\  |\n      |\n=========",
]


def _hm_card(s: dict, final: str = ""):
    word = [[(ch.upper() if ch in s["guessed"] or final else "·") for ch in s["word"]]]
    wrong = " ".join(sorted(x.upper() for x in s["guessed"] if x not in s["word"])) or "-"
    hearts = "❤️" * (6 - s["wrong"]) + "🖤" * s["wrong"]
    blocks = [pre(_GALLOWS[s["wrong"]]), table(word, align="center"), p(hearts),
              p(sc("❌ Wrong: "), f"<code>{esc(wrong)}</code>")]
    if s["players"]:
        blocks.append(p(sc("👥 Players: "), ", ".join(mention(u, nm) for u, nm in s["players"].items())))
    if final:
        blocks += [hr(), final]
    return _card("🔤 Hangman", *blocks)


def _hm_kb(s: dict):
    letters = "abcdefghijklmnopqrstuvwxyz"
    btns = [btn("·" if x in s["guessed"] else x.upper(), f"hg:{x}", raw=True, style="none") for x in letters]
    return kb(*[btns[i:i + 7] for i in range(0, 26, 7)])


async def g_hangman(m: Message, user, bot: Bot):
    if m.chat.id in HM:
        return await reply(m, fmt("🔤 A hangman game is already running here!"))
    s = {"word": random.choice(C.HANGMAN_WORDS), "guessed": set(), "wrong": 0, "players": {}, "t": time.time()}
    HM[m.chat.id] = s
    msg = await rich.send(bot, m.chat.id, _hm_card(s), _hm_kb(s), thread=m.message_thread_id if m.is_topic_message else None)
    s["mid"] = msg.message_id
    spawn(_hm_watch(bot, m.chat.id, s))


async def _hm_watch(bot: Bot, gid: int, s: dict):
    while HM.get(gid) is s and time.time() - s["t"] < 300:
        await asyncio.sleep(15)
    if HM.get(gid) is s:
        HM.pop(gid, None)
        await _put(bot, gid, s["mid"], _hm_card(s, p(fmt("⌛ Game closed - the word was {w}", w=f"<b>{esc(s['word'])}</b>"))))


@router.callback_query(F.data.startswith("hg:"))
async def cb_hangman(q: CallbackQuery, bot: Bot):
    gid = q.message.chat.id
    s = HM.get(gid)
    if not s or s["mid"] != q.message.message_id:
        return await q.answer(sc("Game over."), show_alert=True)
    letter = q.data.split(":")[1]
    if letter in s["guessed"]:
        return await q.answer()
    s["guessed"].add(letter)
    s["t"] = time.time()
    s["players"][q.from_user.id] = q.from_user.first_name
    if letter not in s["word"]:
        s["wrong"] += 1
    solved = all(ch in s["guessed"] for ch in s["word"])
    await q.answer(sc("✅ Nice!") if letter in s["word"] else sc("❌ Nope"))
    if solved or s["wrong"] >= 6:
        HM.pop(gid, None)
        if solved:
            paid = await _settle(bot, gid, q.from_user.id, "hangman", f"hm_{gid}_{s['mid']}", "reward_hangman_win")
            final = h(fmt("🏆 {u} solved it! ", u=mention(q.from_user.id, q.from_user.first_name)) + _prize(paid), 3)
        else:
            final = h(fmt("💀 Game over! The word was {w}", w=f"<b>{esc(s['word'])}</b>"), 3)
        for uid in set(s["players"]) - ({q.from_user.id} if solved else set()):
            await track(uid, "game_played", gid)
        await _put(bot, gid, s["mid"], _hm_card(s, final))
    else:
        await _put(bot, gid, s["mid"], _hm_card(s), _hm_kb(s))


# ------------------------------------------------------------------ Word Chain (live board)
def _wc_board(s: dict, final: str = ""):
    last = s["words"][-1] if s["words"] else None
    blocks = [h(s["last"].upper(), 1), p(sc("Next word must start with this letter"))]
    if last:
        blocks.append(quote(fmt("Last word: {w}", w=f"<b>{esc(last)}</b>"), mention(s["last_user"], s["names"][s["last_user"]])))
    if s["players"]:
        rows = [[f"{i}.", mention(u, s["names"][u]), str(c)] for i, (u, c) in enumerate(s["players"].most_common(5), 1)]
        blocks.append(table(rows, header=[sc("#"), sc("Player"), sc("Words")], striped=True))
    if s["words"]:
        blocks.append(details(sc(f"Chain · {len(s['words'])} words"), p(" → ".join(esc(w) for w in s["words"][-40:]))))
    if final:
        blocks += [hr(), final]
    return _card("🔗 Word Chain", *blocks)


async def g_wordchain(m: Message, user, bot: Bot):
    if m.chat.id in ACTIVE:
        return await reply(m, fmt("A text game is already running here. (/endgame to stop it)"))
    letter = random.choice("abcdefghilmnoprstw")
    s = {"type": "wc", "last": letter, "used": set(), "players": Counter(), "last_user": None, "t": time.time(),
         "names": {}, "words": [], "edit_at": 0.0}
    ACTIVE[m.chat.id] = s
    msg = await rich.send(bot, m.chat.id, _wc_board(s) + doc(quote(sc("3+ letters · no repeats · no playing twice in a row · ends after 90s of silence · "
                                                                    "rewards need 2+ players and 6+ words"))), None)
    s["mid"] = msg.message_id
    spawn(_wc_watch(bot, m.chat.id, s))


async def _wc_watch(bot: Bot, gid: int, s: dict):
    while ACTIVE.get(gid) is s:
        await asyncio.sleep(10)
        if time.time() - s["t"] > 90 or sum(s["players"].values()) >= 60:
            break
    if ACTIVE.get(gid) is not s:
        return
    ACTIVE.pop(gid, None)
    total = sum(s["players"].values())
    if not s["players"]:
        return await _put(bot, gid, s["mid"], _card("🔗 Word Chain", p(sc("Nobody played this time."))))
    ranking = s["players"].most_common()
    final = h(fmt("🏁 Finished! {w} words", w=total), 3)
    if len(ranking) >= 2 and total >= 6:
        w = ranking[0][0]
        paid = await _settle(bot, gid, w, "wordchain", f"wc_{gid}_{int(s['t'])}", "reward_wordchain_win")
        final += p(fmt("🏆 {w} wins! ", w=mention(w, s["names"][w])) + _prize(paid))
        for u, _ in ranking[1:]:
            await track(u, "game_played", gid)
    await _put(bot, gid, s["mid"], _wc_board(s, final))


async def _react(bot: Bot, m: Message, emoji: str) -> None:
    try:
        await bot.set_message_reaction(m.chat.id, m.message_id, [ReactionTypeEmoji(emoji=emoji)])
    except TelegramAPIError:
        pass


# ------------------------------------------------------------------ text quizzes (emoji / character) with half-time hint
def _tq_card(s: dict, left: int, result: str = ""):
    blocks = [s["body"]]
    if s.get("hint") and not result:
        blocks.append(quote(fmt("💡 Hint: {h}", h=f"<code>{esc(s['hint'])}</code>")))
    if result:
        blocks += [hr(), result]
    else:
        blocks.append(p(f"⏳ {bar(left, 60)} {left}s"))
    return _card(s["title"], *blocks)


async def _tq_start(m: Message, bot: Bot, kind: str, title: str, body: str, answers: list[str]):
    if m.chat.id in ACTIVE:
        return await reply(m, fmt("A text game is already running here. (/endgame to stop it)"))
    first = answers[0]
    hint = " ".join(ch.upper() if i == 0 or not ch.isalpha() else "_" for i, ch in enumerate(first))
    s = {"type": kind, "answers": {E.norm(a) for a in answers}, "t": time.time(), "title": title, "body": body,
         "hint": "", "hint_text": hint, "shown": answers[0]}
    ACTIVE[m.chat.id] = s
    msg = await rich.send(bot, m.chat.id, _tq_card(s, 60), None, thread=m.message_thread_id if m.is_topic_message else None)
    s["mid"] = msg.message_id

    async def run():
        await asyncio.sleep(30)
        if ACTIVE.get(m.chat.id) is not s:
            return
        s["hint"] = s["hint_text"]
        await _put(bot, m.chat.id, s["mid"], _tq_card(s, 30))
        await asyncio.sleep(30)
        if ACTIVE.get(m.chat.id) is s:
            ACTIVE.pop(m.chat.id, None)
            await _put(bot, m.chat.id, s["mid"], _tq_card(s, 0, h(fmt("⌛ Time's up! The answer was {a}", a=f"<b>{esc(s['shown'])}</b>"), 3)))
    spawn(run())


async def g_emoji(m, u, bot):
    clue, ans = random.choice(C.EMOJI_QUIZ)
    await _tq_start(m, bot, "emoji", "😀 Emoji Quiz", p(sc("Which movie or anime is this?")) + h(clue, 1), ans)


async def g_char(m, u, bot):
    clues, ans = random.choice(C.CHARACTERS)
    await _tq_start(m, bot, "char", "👤 Guess the Character", ul([esc(c) for c in clues]), ans)


@router.message(F.text & ~F.text.startswith("/"), F.chat.type.in_({"group", "supergroup"}))
async def on_text(m: Message, bot: Bot):
    s = ACTIVE.get(m.chat.id)
    if not s or not m.from_user:
        return
    text = m.text.strip()
    u = m.from_user
    if s["type"] == "wc":
        w = text.lower()
        if not w.isalpha() or len(w) < 3 or not w.startswith(s["last"]):
            return
        if w in s["used"] or u.id == s["last_user"]:
            return
        wl = _words()
        if wl is not None and w not in wl:
            return await _react(bot, m, "👎")
        s["used"].add(w)
        s["players"][u.id] += 1
        s["names"][u.id] = u.first_name
        s["words"].append(w)
        s["last"], s["last_user"], s["t"] = w[-1], u.id, time.time()
        await _react(bot, m, "👍")
        if time.time() - s["edit_at"] > 1.2:  # keep under Telegram's edit rate limit; the next word catches up
            s["edit_at"] = time.time()
            await _put(bot, m.chat.id, s["mid"], _wc_board(s))
    elif s["type"] in ("emoji", "char"):
        if E.norm(text) in s["answers"]:
            ACTIVE.pop(m.chat.id, None)
            paid = await _settle(bot, m.chat.id, u.id, s["type"], f"tq_{m.chat.id}_{m.message_id}", "reward_textquiz_win")
            await _react(bot, m, "🎉")
            await _put(bot, m.chat.id, s["mid"], _tq_card(s, 0, h(fmt("🎉 {u} got it! ", u=mention(u.id, u.first_name)) + _prize(paid), 3)
                                                          + p(fmt("Answer: {a}", a=f"<b>{esc(s['shown'])}</b>"))))


# ------------------------------------------------------------------ Truth or Dare
def _tod_kb():
    return kb([btn("😇 Truth", "td:t", style="primary"), btn("😈 Dare", "td:d", style="danger"), btn("🎲 Random", "td:r")])


async def g_tod(m: Message, user, bot: Bot):
    await reply(m, _card("🎭 Truth or Dare", quote(sc("Press a button - the prompt is for YOU!"))), _tod_kb())


@router.callback_query(F.data.startswith("td:"))
async def cb_tod(q: CallbackQuery, bot: Bot):
    k = q.data.split(":")[1]
    k = random.choice("td") if k == "r" else k
    prompt = random.choice(C.TRUTHS if k == "t" else C.DARES)
    head = fmt("{i} {u}, your {k}", i="😇" if k == "t" else "😈", u=mention(q.from_user.id, q.from_user.first_name),
               k="truth" if k == "t" else "dare")
    await rich.send(bot, q.message.chat.id, doc(h(head, 3), quote(esc(prompt))), _tod_kb(),
                    thread=q.message.message_thread_id if q.message.is_topic_message else None)
    await q.answer()


# ------------------------------------------------------------------ Would You Rather (live results)
def _wy_card(s: dict, closed: bool = False):
    c = Counter(s["votes"].values())
    total = max(1, c[0] + c[1])
    rows = [["🅰️", esc(s["a"]), f"{c[0]}", f"{bar(c[0], total)} {round(100 * c[0] / total)}%"],
            ["🅱️", esc(s["b"]), f"{c[1]}", f"{bar(c[1], total)} {round(100 * c[1] / total)}%"]]
    foot = p(sc("🔒 Voting closed!")) if closed else p(sc("Voting closes in 3 minutes · you can change your vote"))
    return _card("🤔 Would you rather…", table(rows, striped=True), foot)


def _wy_kb(mid, a, b, votes):
    c = Counter(votes.values())
    return kb([btn(f"A · {a} ({c[0]})"[:60], f"wy:{mid}:0", raw=True, style="primary")],
              [btn(f"B · {b} ({c[1]})"[:60], f"wy:{mid}:1", raw=True, style="success")])


async def g_wyr(m: Message, user, bot: Bot):
    a, b = random.choice(C.WOULD_YOU_RATHER)
    s = {"a": a, "b": b, "votes": {}}
    msg = await rich.send(bot, m.chat.id, _wy_card(s), None, thread=m.message_thread_id if m.is_topic_message else None)
    key = (m.chat.id, msg.message_id)
    WY[key] = s
    await _put(bot, m.chat.id, msg.message_id, _wy_card(s), _wy_kb(msg.message_id, a, b, {}))

    async def close():
        await asyncio.sleep(180)
        if WY.pop(key, None):
            await _put(bot, m.chat.id, msg.message_id, _wy_card(s, True))
    spawn(close())


@router.callback_query(F.data.startswith("wy:"))
async def cb_wy(q: CallbackQuery, bot: Bot):
    _, mid, ch = q.data.split(":")
    s = WY.get((q.message.chat.id, int(mid)))
    if not s:
        return await q.answer(sc("Voting closed."), show_alert=True)
    if s["votes"].get(q.from_user.id) == int(ch):
        return await q.answer(sc("Already voted for this."))
    s["votes"][q.from_user.id] = int(ch)
    await q.answer(sc("Vote saved!"))
    await _put(bot, q.message.chat.id, int(mid), _wy_card(s), _wy_kb(mid, s["a"], s["b"], s["votes"]))


# ------------------------------------------------------------------ Bingo
def _bg_grid(called: list[int]):
    cs = set(called)
    rows = [[f"<mark><b>{x:02d}</b></mark>" if x in cs else f"{x:02d}" for x in range(r * 10 + 1, r * 10 + 11)] for r in range(5)]
    return table(rows, align="center")


def _bg_card(s: dict, final: str = ""):
    pl = ", ".join(mention(u, nm) for u, nm in s["names"].items()) or "-"
    if s["phase"] == "lobby":
        return _card("🎱 Bingo", quote(sc("Join to get a private card. The host starts the game (2+ players).")),
                     p(sc("👥 Players: "), pl))
    cur = f"{s['called'][-1]:02d}" if s["called"] else "--"
    recent = " ".join(f"{x:02d}" for x in s["called"][-8:-1][::-1]) or "-"
    blocks = [h(f"🔔 {cur}", 1), p(sc("Recent: "), recent), _bg_grid(s["called"]), p(sc("👥 "), pl)]
    if final:
        blocks += [hr(), final]
    return _card("🎱 Bingo", *blocks)


def _bg_kb(s):
    if s["phase"] == "lobby":
        return kb([btn("➕ Join", "bg:join", style="success"), btn("▶️ Start", "bg:start", style="primary")])
    return kb([btn("🃏 My card", "bg:card"), btn("🎉 BINGO!", "bg:claim", style="success")])


async def g_bingo(m: Message, user, bot: Bot):
    gid = m.chat.id
    if gid in BG:
        return await reply(m, fmt("🎱 A bingo game is already running!"))
    s = {"host": user.id, "players": {user.id: E.make_card()}, "names": {user.id: user.first_name}, "called": [], "phase": "lobby", "mid": None}
    BG[gid] = s
    msg = await rich.send(bot, gid, _bg_card(s), _bg_kb(s), thread=m.message_thread_id if m.is_topic_message else None)
    s["mid"] = msg.message_id


@router.callback_query(F.data.startswith("bg:"))
async def cb_bingo(q: CallbackQuery, bot: Bot):
    gid, act, u = q.message.chat.id, q.data.split(":")[1], q.from_user
    s = BG.get(gid)
    if not s or s["mid"] != q.message.message_id:
        return await q.answer(sc("This game is over."), show_alert=True)
    if act == "join":
        if s["phase"] != "lobby":
            return await q.answer(sc("The game already started."), show_alert=True)
        if u.id not in s["players"]:
            s["players"][u.id] = E.make_card()
            s["names"][u.id] = u.first_name
            await _put(bot, gid, s["mid"], _bg_card(s), _bg_kb(s))
        return await q.answer(sc("Joined!"))
    if act == "start":
        if u.id != s["host"] or s["phase"] != "lobby":
            return await q.answer(sc("Only the host can start."), show_alert=True)
        if len(s["players"]) < 2:
            return await q.answer(sc("Need at least 2 players."), show_alert=True)
        s["phase"] = "run"
        await q.answer()
        return spawn(_bg_run(bot, gid, s))
    if act == "card":
        if u.id not in s["players"]:
            return await q.answer(sc("You didn't join this game."), show_alert=True)
        return await q.answer(E.card_text(s["players"][u.id], set(s["called"])), show_alert=True)
    if act == "claim":
        if s["phase"] != "run":
            return await q.answer(sc("The game hasn't started yet."), show_alert=True)
        if u.id not in s["players"]:
            return await q.answer(sc("You didn't join."), show_alert=True)
        if not E.card_has_bingo(s["players"][u.id], set(s["called"])):
            return await q.answer(sc("❌ No line yet - keep going!"), show_alert=True)
        s["phase"] = "done"
        BG.pop(gid, None)
        await q.answer(sc("🎉 BINGO!"))
        paid = await _settle(bot, gid, u.id, "bingo", f"bg_{gid}_{s['mid']}", "reward_bingo_win")
        for pl in s["players"]:
            if pl != u.id:
                await track(pl, "game_played", gid)
        await _put(bot, gid, s["mid"], _bg_card(s, h(fmt("🏆 BINGO! {w} wins! ", w=mention(u.id, u.first_name)) + _prize(paid), 3)))
        return
    await q.answer()


async def _bg_run(bot: Bot, gid: int, s: dict):
    pool = list(range(1, 51))
    random.shuffle(pool)
    for num in pool:
        if BG.get(gid) is not s or s["phase"] != "run":
            return
        s["called"].append(num)
        await _put(bot, gid, s["mid"], _bg_card(s), _bg_kb(s))
        await asyncio.sleep(6)
    if BG.get(gid) is s:
        BG.pop(gid, None)
        await _put(bot, gid, s["mid"], _bg_card(s, p(sc("🎱 All numbers were called - nobody claimed Bingo. Game over!"))))


# ------------------------------------------------------------------ Mafia
ROLE_INFO = {
    "mafia": ("🔪", "Mafia", "Each night choose someone to eliminate. Stay hidden by day."),
    "doctor": ("💉", "Doctor", "Each night protect one player (yourself included) from the mafia."),
    "detective": ("🔍", "Detective", "Each night investigate one player to learn if they are mafia."),
    "villager": ("🏘️", "Villager", "Find the mafia and vote them out during the day."),
}


def _mf_lobby(s):
    rows = [[str(i), mention(u, nm)] for i, (u, nm) in enumerate(s["players"].items(), 1)]
    return _card("🕵️ Mafia", quote(sc("5-12 players. Everyone must press /start with me in private first - I DM the roles.")),
                 table(rows, header=[sc("#"), sc("Player")], striped=True), p(sc(f"{len(s['players'])}/12 joined")))


def _mf_lobby_kb(gid: int, username: str):
    return kb([btn("➕ Join", f"mf:j:{gid}", style="success"), btn("▶️ Start", f"mf:s:{gid}", style="primary")],
              [btn("🤖 Start bot in DM", url=f"https://t.me/{username}?start=mafia")])


async def g_mafia(m: Message, user, bot: Bot):
    gid = m.chat.id
    if gid in MF:
        return await reply(m, fmt("🕵️ A mafia game is already running!"))
    me = await bot.get_me()
    s = {"host": user.id, "players": {user.id: user.first_name}, "phase": "lobby", "roles": {}, "alive": set(),
         "acts": {}, "votes": {}, "mid": None, "me": me.username}
    MF[gid] = s
    msg = await rich.send(bot, gid, _mf_lobby(s), _mf_lobby_kb(gid, me.username), thread=m.message_thread_id if m.is_topic_message else None)
    s["mid"] = msg.message_id


def _alive_line(s) -> str:
    return ", ".join(mention(u, s["players"][u]) for u in s["players"] if u in s["alive"])


def _vote_card(s, secs_left: int | None = None, closed: bool = False):
    tally = Counter(s["votes"].values())
    rows = [[mention(u, s["players"][u]), "▰" * tally[u] or "▱", str(tally[u])] for u in s["players"] if u in s["alive"]]
    foot = p(sc("🗳️ Voting closed.")) if closed else p(sc(f"⏳ Voting ends in {secs_left}s · you can change your vote"))
    return _card("🗳️ Day vote", quote(sc("Who is the mafia? Vote to eliminate a suspect.")),
                 table(rows, header=[sc("Player"), sc("Votes"), "#"], striped=True), foot)


@router.callback_query(F.data.startswith("mf:"))
async def cb_mafia(q: CallbackQuery, bot: Bot):
    _, act, gid_s, *rest = q.data.split(":")
    gid, u = int(gid_s), q.from_user
    s = MF.get(gid)
    if not s:
        return await q.answer(sc("Game over."), show_alert=True)
    if act == "j":
        if s["phase"] != "lobby":
            return await q.answer(sc("The game already started."), show_alert=True)
        if len(s["players"]) >= 12:
            return await q.answer(sc("Lobby full."), show_alert=True)
        if u.id not in s["players"]:
            s["players"][u.id] = u.first_name
            await _put(bot, gid, s["mid"], _mf_lobby(s), _mf_lobby_kb(gid, s["me"]))
        return await q.answer(sc("Joined!"))
    if act == "s":
        if u.id != s["host"] or s["phase"] != "lobby":
            return await q.answer(sc("Only the host can start."), show_alert=True)
        if len(s["players"]) < 5:
            return await q.answer(sc("Need at least 5 players."), show_alert=True)
        s["phase"] = "starting"  # blocks a second Start press while roles are being DMed
        await q.answer()
        return spawn(_mf_game(bot, gid, s))
    target = int(rest[0]) if rest else 0
    if act in ("k", "d", "i"):
        if s["phase"] != "night" or u.id not in s["alive"] or s["roles"].get(u.id) != {"k": "mafia", "d": "doctor", "i": "detective"}[act]:
            return await q.answer(sc("Not allowed right now."), show_alert=True)
        s["acts"][u.id] = (act, target)
        who = esc(s["players"][target])
        if act == "i":
            body = fmt("🔍 {n} is {r}.", n=who, r="<b>MAFIA</b>" if s["roles"][target] == "mafia" else "not mafia")
        else:
            body = fmt("✅ Choice saved: {n}", n=who)
        try:
            await rich.edit(bot, doc(h(sc("🌙 Night action"), 3), p(body)), None, chat_id=q.message.chat.id, message_id=q.message.message_id)
        except TelegramAPIError:
            pass
        return await q.answer()
    if act == "v":
        if s["phase"] != "day" or u.id not in s["alive"] or target not in s["alive"]:
            return await q.answer(sc("You can't vote now."), show_alert=True)
        s["votes"][u.id] = target
        await q.answer(fmt("Vote: {n}", n=s["players"][target]))
        left = max(0, int(s.get("vote_end", 0) - time.time()))
        await _put(bot, gid, q.message.message_id, _vote_card(s, left), _targets(s, "v", gid))
        return
    await q.answer()


def _targets(s, kind: str, gid: int, exclude=()):
    rows = [btn(s["players"][p_], f"mf:{kind}:{gid}:{p_}", raw=True, style="none") for p_ in s["players"] if p_ in s["alive"] and p_ not in exclude]
    return kb(*[rows[i:i + 2] for i in range(0, len(rows), 2)])


async def _mf_game(bot: Bot, gid: int, s: dict):
    ids = list(s["players"])
    roles = E.mafia_roles(len(ids))
    s["roles"] = dict(zip(ids, roles))
    s["alive"] = set(ids)
    mafia_ids = [u for u, r in s["roles"].items() if r == "mafia"]
    fails = []
    for u, r in s["roles"].items():
        icon, name, desc = ROLE_INFO[r]
        extra = ""
        if r == "mafia" and len(mafia_ids) > 1:
            extra = p(sc("Your team: "), ", ".join(esc(s["players"][x]) for x in mafia_ids))
        try:
            await rich.send(bot, u, doc(h(sc("🕵️ Your secret role"), 3), h(f"{icon} {sc(name)}", 1), quote(sc(desc)), extra), None)
        except TelegramAPIError:
            fails.append(u)
    if fails:
        MF.pop(gid, None)
        names = ", ".join(mention(u, s["players"][u]) for u in fails)
        return await _put(bot, gid, s["mid"], _card("🕵️ Mafia", p(fmt("❌ I can't DM: {n}", n=names)),
                                                    quote(sc("They must /start me in private. Game cancelled."))))
    await _put(bot, gid, s["mid"], _card("🕵️ Mafia begins!", table([[sc("Players"), str(len(ids))], [sc("Mafia"), str(len(mafia_ids))],
                                                                    [sc("Doctor"), "1"], [sc("Detective"), "1"]], striped=True),
                                         quote(sc("Roles were sent by DM. Night is falling… 🌙"))))
    rnd = 0
    while MF.get(gid) is s:
        rnd += 1
        s["phase"], s["acts"] = "night", {}
        actors = []
        for u in list(s["alive"]):
            r = s["roles"][u]
            if r in ("mafia", "doctor", "detective"):
                kind = {"mafia": "k", "doctor": "d", "detective": "i"}[r]
                prompt = {"mafia": "🔪 Choose who to eliminate", "doctor": "💉 Choose who to protect", "detective": "🔍 Choose who to investigate"}[r]
                try:
                    await rich.send(bot, u, _card(f"🌙 Night {rnd}", p(sc(prompt))), _targets(s, kind, gid, exclude=(u,) if r != "doctor" else ()))
                    actors.append(u)
                except TelegramAPIError:
                    pass
        await rich.send(bot, gid, _card(f"🌙 Night {rnd}", quote(sc("The town sleeps. Special roles check your DMs (45s)."))), None)
        for _ in range(45):
            await asyncio.sleep(1)
            if MF.get(gid) is not s or all(a in s["acts"] for a in actors):
                break
        if MF.get(gid) is not s:
            return
        kills = Counter(t for a, (k, t) in s["acts"].items() if k == "k")
        saves = {t for a, (k, t) in s["acts"].items() if k == "d"}
        victim = kills.most_common(1)[0][0] if kills else None
        if victim and victim not in saves:
            s["alive"].discard(victim)
            body = p(fmt("{v} was eliminated in the night.", v=mention(victim, s["players"][victim])))
        else:
            body = p(sc("Nobody died tonight."))
        await rich.send(bot, gid, _card("☀️ Morning", body, p(sc("Alive: "), _alive_line(s))), None)
        if await _mf_check(bot, gid, s):
            return
        s["phase"], s["votes"], s["vote_end"] = "day", {}, time.time() + 60
        vmsg = await rich.send(bot, gid, _vote_card(s, 60), _targets(s, "v", gid))
        while MF.get(gid) is s and time.time() < s["vote_end"] and len(s["votes"]) < len(s["alive"]):
            await asyncio.sleep(1)
        if MF.get(gid) is not s:
            return
        s["phase"] = "closed"
        await _put(bot, gid, vmsg.message_id, _vote_card(s, closed=True))
        tally = Counter(s["votes"].values()).most_common(2)
        if not tally or (len(tally) > 1 and tally[0][1] == tally[1][1]):
            await rich.send(bot, gid, _card("⚖️ Verdict", p(sc("🤷 The vote is tied or empty - nobody is eliminated."))), None)
        else:
            out = tally[0][0]
            s["alive"].discard(out)
            await rich.send(bot, gid, _card("⚖️ Verdict", p(fmt("{v} was voted out. They were <b>{r}</b>.", v=mention(out, s["players"][out]), r=s["roles"][out].upper()))), None)
            if await _mf_check(bot, gid, s):
                return


async def _mf_check(bot: Bot, gid: int, s: dict) -> bool:
    w = E.mafia_winner(s["roles"], s["alive"])
    if not w:
        return False
    MF.pop(gid, None)
    winners = {u for u, r in s["roles"].items() if (r == "mafia") == (w == "mafia")}
    rows = []
    for u in s["players"]:
        icon, name, _ = ROLE_INFO[s["roles"][u]]
        if u in winners:
            paid = await _settle(bot, gid, u, "mafia", f"mf_{gid}_{s['mid']}", "reward_mafia_win")
            rows.append([mention(u, s["players"][u]), f"{icon} {sc(name)}", f"🏆 +{n(paid)}"])
        else:
            await track(u, "game_played", gid)
            rows.append([mention(u, s["players"][u]), f"{icon} {sc(name)}", "—"])
    await rich.send(bot, gid, _card("🏁 " + ("Mafia wins!" if w == "mafia" else "The village wins!"),
                                    table(rows, header=[sc("Player"), sc("Role"), sc("Reward")], striped=True)), None)
    return True
