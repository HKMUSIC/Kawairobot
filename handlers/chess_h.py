"""Chess: /chess (vs the bot) or /chess @user / reply (vs a player).

The board is the inline keyboard: tap a piece -> it turns green and its legal squares show a blue dot
(captures turn red) -> tap a dot to move. Under the board: Flip Board / Undo / Finish Game and, as the very last
row, a "White vs Black" label so everybody can see who is playing. The Rich Message above the board shows whose
turn it is, check warnings, captured pieces and the move list (collapsible).

Sessions live in memory (like the other fast arcade games): a restart ends them, rewards already paid stay.
"""
from __future__ import annotations

import asyncio
import copy
import logging
import random
import secrets
import time

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from .. import rich
from ..fonts import sc
from ..games import chess_engine as CE
from ..richfmt import details, doc, esc, h, p, quote
from ..services import moderation as mod
from ..services.rewards import reward_game
from ..services.settings import get_settings
from ..services.stats import track
from ..ui import btn, fmt, kb, mention, n, reply
from .common import cmd_args, is_group, resolve_target, spawn, why_missing

log = logging.getLogger(__name__)
router = Router(name="chess")

BOT = 0                       # player id used for the bot
BOT_NAME = "Kawaii"
IDLE_SECONDS = 1800           # a game nobody touches for 30 minutes is closed
MIN_PLIES_FOR_REWARD = 10     # stops 2-move "farming" wins

CH: dict[str, dict] = {}      # game id -> session

GLYPH = {"K": "♔", "Q": "♕", "R": "♖", "B": "♗", "N": "♘", "P": "♙",
         "k": "♚", "q": "♛", "r": "♜", "b": "♝", "n": "♞", "p": "♟︎"}
BLANK = "⠀"              # invisible but non-empty button label


# ------------------------------------------------------------------ helpers
def _name(s: dict, uid: int) -> str:
    return BOT_NAME if uid == BOT else s["names"].get(uid, "Player")


def _who(s: dict, uid: int) -> str:
    return "🤖 " + sc(BOT_NAME) if uid == BOT else mention(uid, s["names"].get(uid))


def _turn_uid(s: dict) -> int:
    return s["w"] if s["board"].white else s["b"]


def _color_of(s: dict, uid: int) -> bool | None:
    if uid == s["w"] and uid != BOT:
        return True
    if uid == s["b"] and uid != BOT:
        return False
    return None


def _find_active(chat_id: int, uid: int) -> dict | None:
    for s in CH.values():
        if s["chat"] == chat_id and not s["over"] and uid in (s["w"], s["b"]) and uid != BOT:
            return s
    return None


def _short(name: str, k: int = 12) -> str:
    name = " ".join(name.split())
    return name if len(name) <= k else name[:k - 1] + "…"


def _targets(s: dict) -> dict[int, tuple]:
    """to-square -> move, for the selected piece (promotion collapses to the queen entry; chosen later)."""
    out: dict[int, tuple] = {}
    if s["sel"] is None:
        return out
    for mv in s["board"].moves_from(s["sel"]):
        out.setdefault(mv[1], mv)
    return out


# ------------------------------------------------------------------ rendering
def _moves_block(bd: CE.Board):
    sans = bd.sans
    if not sans:
        return ""
    lines = []
    for i in range(0, len(sans), 2):
        lines.append(f"{i // 2 + 1}. {sans[i]}" + (f" {sans[i + 1]}" if i + 1 < len(sans) else ""))
    return details(esc(lines[-1]), "".join(p(esc(x)) for x in lines))


def _captured_line(bd: CE.Board) -> str:
    lw, lb = bd.captured()
    if not lw and not lb:
        return ""
    # what each side has taken: White took black pieces, Black took white pieces
    took_w = "".join(GLYPH[x] for x in lb) or "–"
    took_b = "".join(GLYPH[x] for x in lw) or "–"
    return p(f"⚪ {took_w}   ⚫ {took_b}")


def _status(s: dict) -> str:
    bd = s["board"]
    uid = _turn_uid(s)
    color = sc("White") if bd.white else sc("Black")
    if uid == BOT:
        line = "🤖 " + fmt("{b} is thinking as {c}…", b=BOT_NAME, c=color)
    elif s["bot"]:
        line = fmt("Your move as {c}", c=f"<b>{color}</b>")
    else:
        line = f"{mention(uid, s['names'].get(uid))} · " + fmt("your move as {c}", c=f"<b>{color}</b>")
    if bd.in_check():
        line += "  ⚠️ " + sc("Check!")
    if s["promo"]:
        line = "👑 " + sc("Promote the pawn to…")
    if s["confirm"]:
        line = "🏳️ " + sc("Finish this game?")
    return line


def _card(s: dict) -> str:
    bd = s["board"]
    parts = [quote(s["final"] or _status(s))]
    if bd.sans and not s["final"]:
        parts.append(p(sc("Last move: ") + f"<b>{esc(bd.sans[-1])}</b>"))
    parts += [_captured_line(bd), _moves_block(bd)]
    return doc(*parts)


def _sq_button(s: dict, gid: str, sq: int, tg: dict[int, tuple], live: bool):
    bd = s["board"]
    piece = bd.sq[sq]
    dark = ((sq & 7) + (sq >> 3)) % 2 == 0
    data = f"ch:{gid}:s:{sq}" if live else f"ch:{gid}:z"
    style = "none"
    label = GLYPH.get(piece) or ("·" if dark else BLANK)
    if live:
        if s["sel"] == sq:
            style = "success"
        elif sq in tg:
            if piece != ".":
                style = "danger"                                    # capture
            elif bd.sq[s["sel"]] in "Pp" and (sq & 7) != (s["sel"] & 7):
                label, style = "●", "danger"                        # en passant capture
            else:
                label, style = "●", "primary"
        elif piece in "Kk" and bd.in_check() and (piece == "K") == bd.white:
            style = "danger"
    return btn(label, data, style=style, raw=True)


def _board_rows(s: dict, gid: str, live: bool) -> list[list]:
    tg = _targets(s) if live else {}
    ranks = range(8) if s["flip"] else range(7, -1, -1)
    files = range(7, -1, -1) if s["flip"] else range(8)
    return [[_sq_button(s, gid, r * 8 + f, tg, live) for f in files] for r in ranks]


def _names_row(s: dict, gid: str) -> list:
    label = f"⚪ {_short(_name(s, s['w']))}  vs  {_short(_name(s, s['b']))} ⚫"
    return [btn(label, f"ch:{gid}:v", style="none", raw=True)]


def _keyboard(s: dict, gid: str) -> InlineKeyboardMarkup:
    if s["final"]:
        return kb(*_board_rows(s, gid, False), _names_row(s, gid))
    if s["promo"]:
        color_white = s["board"].white
        row = [btn(GLYPH[c.upper() if color_white else c], f"ch:{gid}:p:{c}", style="primary", raw=True) for c in "qrbn"]
        return kb(row, [btn("↩️ Cancel", f"ch:{gid}:pc", style="none")], _names_row(s, gid))
    if s["confirm"]:
        return kb([btn("✅ Yes, finish", f"ch:{gid}:y", style="danger"), btn("❌ No", f"ch:{gid}:n", style="success")],
                  _names_row(s, gid))
    return kb(*_board_rows(s, gid, True),
              [btn("🔄 Flip Board", f"ch:{gid}:f", style="none"), btn("🕘 Undo", f"ch:{gid}:u", style="none")],
              [btn("❌ Finish Game", f"ch:{gid}:x", style="none")],
              _names_row(s, gid))


async def _put(bot: Bot, s: dict) -> None:
    """Redraw the card + board. A failed edit (deleted message, flood wait) must never kill the game."""
    try:
        await rich.edit(bot, _card(s), _keyboard(s, s["gid"]), chat_id=s["chat"], message_id=s["mid"])
    except TelegramAPIError as e:
        log.debug("chess edit failed in %s: %s", s["chat"], e)
        if "not found" in str(e).lower() or "can't be edited" in str(e).lower():
            s["over"] = True
            CH.pop(s["gid"], None)


# ------------------------------------------------------------------ starting a match
async def start_match(bot: Bot, chat_id: int, thread: int | None, host: tuple[int, str],
                      opp: tuple[int, str] | None) -> dict:
    """host/opp are (id, first_name). opp=None -> play against the bot (host gets White)."""
    names = {host[0]: host[1]}
    if opp is None:
        w, b = host[0], BOT
    else:
        names[opp[0]] = opp[1]
        w, b = random.sample([host[0], opp[0]], 2)          # coin flip for colours
    gid = secrets.token_hex(3)
    s = {"gid": gid, "chat": chat_id, "mid": 0, "board": CE.Board(), "w": w, "b": b, "names": names, "bot": opp is None,
         "sel": None, "promo": None, "confirm": False, "flip": False, "last": None, "over": False, "final": "",
         "busy": False, "t": time.time(), "lock": asyncio.Lock(), "host": host[0]}
    CH[gid] = s
    try:
        msg = await rich.send(bot, chat_id, _card(s), _keyboard(s, gid), thread=thread)
    except Exception:
        CH.pop(gid, None)
        raise
    s["mid"] = msg.message_id
    spawn(_watch(bot, s))
    return s


async def g_chess(m: Message, user, bot: Bot) -> None:
    """Entry point used by the arcade menu button: a game against the bot."""
    if _find_active(m.chat.id, user.id):
        return await reply(m, doc(h(sc("♟ Chess"), 3), p(sc("You already have a game running in this chat. Finish it first."))))
    await start_match(bot, m.chat.id, m.message_thread_id if m.is_topic_message else None, (user.id, user.first_name), None)


@router.message(Command("chess"))
async def cmd_chess(m: Message, bot: Bot):
    u = m.from_user
    if not u:
        return
    thread = m.message_thread_id if m.is_topic_message else None
    args = cmd_args(m.text)
    target, _rest = await resolve_target(m, args)
    me = await bot.get_me()
    opp: tuple[int, str] | None = None
    if target is not None:
        if target.id == u.id:
            return await reply(m, fmt("😅 You can't play chess against yourself. Tag someone else, or use /chess alone to play me!"))
        if target.is_bot and target.id != me.id:
            return await reply(m, fmt("🤖 Other bots can't play chess. Tag a real player - or use /chess alone to play me!"))
        if target.id != me.id:
            if not is_group(m.chat):
                return await reply(m, fmt("👥 Tagging works inside groups. Here in private you can play me with /chess!"))
            opp = (target.id, target.name)
    elif args:
        return await reply(m, why_missing(m, args, fmt("♟ Usage: /chess (play the bot) · /chess @user or reply to someone with /chess")))
    for uid in (u.id, opp[0] if opp else None):
        if uid and _find_active(m.chat.id, uid):
            who = "You are" if uid == u.id else f"{opp[1]} is"
            return await reply(m, doc(h(sc("♟ Chess"), 3), p(sc(f"{who} already in a running game in this chat."))))
    await start_match(bot, m.chat.id, thread, (u.id, u.first_name), opp)   # vs the bot the host is White: the human moves first


# ------------------------------------------------------------------ game flow
async def _end(bot: Bot, s: dict, text: str, winner: int | None = None, reward: bool = True) -> None:
    s["over"], s["sel"], s["promo"], s["confirm"] = True, None, None, False
    paid_line = ""
    humans = [x for x in (s["w"], s["b"]) if x != BOT]
    plies = len(s["board"].sans)
    try:
        if winner is not None and winner != BOT and reward and plies >= MIN_PLIES_FOR_REWARD:
            cfg = await get_settings()
            amount = int(cfg["reward_chess_bot_win" if s["bot"] else "reward_chess_win"])
            paid = await reward_game(winner, amount, "chess", f"chess_{s['chat']}_{s['gid']}", s["chat"])
            await track(winner, "game_won", s["chat"])
            paid_line = "  " + (fmt("💴 +{p} Yen", p=n(paid)) if paid else sc("💴 Daily reward cap reached"))
        for uid in humans:
            if uid != winner and plies >= 2:
                await track(uid, "game_played", s["chat"])
    except Exception:  # noqa: BLE001  (bookkeeping must never block the result card)
        log.exception("chess reward failed")
    s["final"] = text + paid_line
    await _put(bot, s)
    CH.pop(s["gid"], None)


async def _after_move(bot: Bot, s: dict) -> None:
    bd = s["board"]
    kind, why = bd.result()
    if kind == "checkmate":
        loser = _turn_uid(s)
        winner = s["b"] if loser == s["w"] else s["w"]
        win_color = sc("White") if winner == s["w"] else sc("Black")
        return await _end(bot, s, "👑 " + sc("Checkmate!") + f" {_who(s, winner)} ({win_color}) " + sc("wins!"), winner)
    if kind == "stalemate":
        return await _end(bot, s, "🤝 " + sc("Stalemate - it's a draw."))
    if kind == "draw":
        return await _end(bot, s, "🤝 " + sc(f"Draw by {why}."))
    await _put(bot, s)
    if _turn_uid(s) == BOT and not s["over"]:
        spawn(_bot_move(bot, s))


async def _bot_move(bot: Bot, s: dict) -> None:
    if s["busy"] or s["over"]:
        return
    s["busy"] = True
    try:
        snap, plies = copy.deepcopy(s["board"]), len(s["board"].sans)
        await asyncio.sleep(0.4)
        mv = await asyncio.to_thread(CE.Bot(max_depth=4, think=2.0).choose, snap)
        async with s["lock"]:
            if s["over"] or len(s["board"].sans) != plies or mv is None:
                return              # finished or undone while the bot was thinking
            s["board"].push(mv)
            s["last"], s["t"] = mv, time.time()
            await _after_move(bot, s)
    except Exception:  # noqa: BLE001
        log.exception("chess bot move failed")
    finally:
        s["busy"] = False


async def _apply(bot: Bot, s: dict, mv: tuple) -> None:
    s["board"].push(mv)
    s["last"], s["sel"], s["promo"], s["t"] = mv, None, None, time.time()
    await _after_move(bot, s)


async def _watch(bot: Bot, s: dict) -> None:
    while not s["over"]:
        await asyncio.sleep(60)
        if not s["over"] and time.time() - s["t"] > IDLE_SECONDS:
            async with s["lock"]:
                if not s["over"]:
                    await _end(bot, s, "⌛ " + sc("Game closed - nobody moved for 30 minutes."), reward=False)


# ------------------------------------------------------------------ buttons
@router.callback_query(F.data.startswith("ch:"))
async def cb_chess(q: CallbackQuery, bot: Bot):
    parts = q.data.split(":")
    gid, act = parts[1], parts[2]
    s = CH.get(gid)
    if act == "z":
        return await q.answer()
    if not s or s["over"] or not q.message or q.message.message_id != s["mid"]:
        return await q.answer(sc("This chess game is over."), show_alert=True)
    u = q.from_user
    if act == "v":
        turn = _who_text(s)
        return await q.answer(f"⚪ {_name(s, s['w'])}  vs  ⚫ {_name(s, s['b'])}\n{turn}", show_alert=True)
    me = _color_of(s, u.id)
    if me is None:
        admin_ok = act in ("x", "y", "n") and is_group(q.message.chat) \
            and await mod.is_chat_admin(bot, q.message.chat.id, u.id, cached=True)
        if not admin_ok:
            return await q.answer(sc("Only the two players can use this board."), show_alert=True)
    async with s["lock"]:
        if s["over"]:
            return await q.answer(sc("This chess game is over."), show_alert=True)
        s["t"] = time.time()
        if act == "f":
            s["flip"] = not s["flip"]
            await q.answer()
            return await _put(bot, s)
        if act == "x":
            s["confirm"] = True
            await q.answer()
            return await _put(bot, s)
        if act == "n":
            s["confirm"] = False
            await q.answer()
            return await _put(bot, s)
        if act == "y":
            if not s["confirm"]:
                return await q.answer()
            await q.answer()
            return await _finish(bot, s, u.id, me)
        if s["confirm"]:
            return await q.answer(sc("Answer the 'Finish this game?' question first."), show_alert=True)
        if act == "u":
            return await _undo(bot, s, q, me)
        # --- everything below needs it to be your turn
        if _turn_uid(s) == BOT or s["busy"]:
            return await q.answer(sc("🤖 Wait - I'm thinking!"), show_alert=False)
        if me != s["board"].white:
            return await q.answer(sc("It's not your turn."), show_alert=False)
        bd = s["board"]
        if act == "pc":
            s["promo"] = None
            await q.answer()
            return await _put(bot, s)
        if act == "p":
            if not s["promo"]:
                return await q.answer()
            frm, to = s["promo"]
            mv = (frm, to, parts[3])
            if mv not in bd.legal_moves():
                return await q.answer()
            await q.answer()
            return await _apply(bot, s, mv)
        if act == "s":
            if s["promo"]:
                return await q.answer()
            sq = int(parts[3])
            piece = bd.sq[sq]
            if piece != "." and piece.isupper() == bd.white:        # own piece -> select / deselect
                if s["sel"] == sq:
                    s["sel"] = None
                elif bd.moves_from(sq):
                    s["sel"] = sq
                else:
                    return await q.answer(sc("That piece has no legal moves."), show_alert=False)
                await q.answer()
                return await _put(bot, s)
            tg = _targets(s)
            if s["sel"] is not None and sq in tg:
                mv = tg[sq]
                await q.answer()
                if bd.sq[mv[0]] in "Pp" and (sq >> 3) in (0, 7):
                    s["promo"] = (mv[0], sq)
                    return await _put(bot, s)
                return await _apply(bot, s, mv)
            if s["sel"] is not None:                                 # tapped somewhere illegal -> clear
                s["sel"] = None
                await q.answer(sc("Not a legal move."), show_alert=False)
                return await _put(bot, s)
            return await q.answer()


def _who_text(s: dict) -> str:
    uid = _turn_uid(s)
    color = "White" if s["board"].white else "Black"
    return f"{_name(s, uid)} to move ({color})"


async def _undo(bot: Bot, s: dict, q: CallbackQuery, me: bool) -> None:
    bd = s["board"]
    if not bd.sans:
        return await q.answer(sc("Nothing to undo yet."), show_alert=True)
    if s["busy"]:
        return await q.answer(sc("🤖 Wait - I'm thinking!"), show_alert=False)
    last_mover_white = not bd.white
    if s["bot"]:
        bd.pop()
        if last_mover_white != me and bd.sans:        # that was the bot's reply -> take back your own move as well
            bd.pop()
    else:
        if last_mover_white != me:
            return await q.answer(sc("You can only take back your own last move, before your opponent replies."), show_alert=True)
        bd.pop()
    s["sel"] = s["promo"] = None
    s["last"] = bd.stack[-1][0] if bd.stack else None
    await q.answer(sc("Move taken back."))
    await _put(bot, s)


async def _finish(bot: Bot, s: dict, uid: int, me: bool | None) -> None:
    plies = len(s["board"].sans)
    if me is None:
        return await _end(bot, s, "🛑 " + sc("Game finished by a group admin."), reward=False)
    if plies == 0:
        return await _end(bot, s, "🛑 " + sc("Game cancelled before the first move."), reward=False)
    winner = s["b"] if me else s["w"]
    await _end(bot, s, "🏳️ " + f"{_who(s, uid)} " + sc("resigned.") + f" {_who(s, winner)} " + sc("wins!"), winner)


def stop_chat_games(chat_id: int) -> int:
    """Used by /endgame: closes every chess game of a chat (the cards simply stop responding)."""
    gone = [g for g, s in CH.items() if s["chat"] == chat_id]
    for g in gone:
        CH[g]["over"] = True
        CH.pop(g, None)
    return len(gone)
