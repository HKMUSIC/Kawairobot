"""Chess: /chess (vs the bot) or /chess @user / reply (vs a player).

The board is a Rich Message table (Bot API 10.3). Every piece you can move is an inline <tg-button> INSIDE the table:
tap the piece, its legal squares turn into tappable dots (a piece that can be captured is a red button), tap the target.
Flip / Undo / Finish are <tg-button-row>s inside the same card - there is no keyboard under the message.
On servers without Rich Messages it falls back to a monospaced <pre> board with a classic inline keyboard.

How to move (both work):
  * buttons - tap the piece you want to move (e.g. "Nf3" or "e2"), the board shows its dots, tap the target square
  * typing  - send "e2" (shows the dots) then "e4", or a whole move: "e2e4", "Nf3", "O-O"

Under the board: Flip Board / Undo / Finish Game and, as the very last row, "White vs Black".
Sessions live in memory (like the other fast arcade games): a restart ends them, rewards already paid stay.
"""
from __future__ import annotations

import asyncio
import copy
import logging
import random
import re
import secrets
import time

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from ..fonts import sc
from ..games import chess_engine as CE
from .. import rich
from ..richfmt import details, doc, esc, p, quote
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
CAPTION_MAX = 1000            # Telegram caption limit is 1024

CH: dict[str, dict] = {}      # game id -> session

GLYPH = {"K": "♔", "Q": "♕", "R": "♖", "B": "♗", "N": "♘", "P": "♙",
         "k": "♚", "q": "♛", "r": "♜", "b": "♝", "n": "♞", "p": "♟︎"}
ORDER = "KQRBNP"
SQ_RE = re.compile(r"^[a-h][1-8]$", re.I)
MOVE_RE = re.compile(r"^([a-h][1-8][a-h][1-8][qrbn]?|[KQRBNkqrbn]?[a-h]?[1-8]?x?[a-h][1-8](=?[QRBNqrbn])?[+#]?|[Oo0]-[Oo0](-[Oo0])?)$")


# ------------------------------------------------------------------ helpers
def _name(s: dict, uid: int) -> str:
    return BOT_NAME if uid == BOT else s["names"].get(uid, "Player")


def _who(s: dict, uid: int) -> str:
    return f"🤖 <b>{BOT_NAME}</b>" if uid == BOT else mention(uid, s["names"].get(uid))


def _turn_uid(s: dict) -> int:
    return s["w"] if s["board"].white else s["b"]


def _color_of(s: dict, uid: int) -> bool | None:
    if uid == BOT:
        return None
    if uid == s["w"]:
        return True
    if uid == s["b"]:
        return False
    return None


def _find_active(chat_id: int, uid: int) -> dict | None:
    for s in CH.values():
        if s["chat"] == chat_id and not s["over"] and _color_of(s, uid) is not None:
            return s
    return None


def _short(name: str, k: int = 12) -> str:
    name = " ".join(name.split())
    return name if len(name) <= k else name[:k - 1] + "…"


def _targets(s: dict) -> dict[int, tuple]:
    """to-square -> move for the selected piece (a promotion collapses to one entry; the piece is asked later)."""
    out: dict[int, tuple] = {}
    if s["sel"] is not None:
        for mv in s["board"].moves_from(s["sel"]):
            out.setdefault(mv[1], mv)
    return out


def _is_capture(bd: CE.Board, mv: tuple) -> bool:
    return bd.sq[mv[1]] != "." or (bd.sq[mv[0]] in "Pp" and (mv[0] & 7) != (mv[1] & 7))


# ------------------------------------------------------------------ rendering
def _status(s: dict) -> str:
    bd = s["board"]
    uid = _turn_uid(s)
    color = "White" if bd.white else "Black"
    if s["promo"]:
        return "👑 Promote the pawn to…"
    if s["confirm"]:
        return "🏳️ Finish this game?"
    if uid == BOT:
        line = f"🤖 {BOT_NAME} is thinking as <b>{color}</b>…"
    elif s["bot"]:
        line = f"Your move as <b>{color}</b>"
    else:
        line = f"{mention(uid, s['names'].get(uid))} · your move as <b>{color}</b>"
    return line + ("   ⚠️ <b>Check!</b>" if bd.in_check() else "")


def _moves_text(bd: CE.Board, budget: int) -> str:
    """Newest first, so the collapsed quote shows the latest moves; trimmed to fit the caption."""
    sans = bd.sans
    lines = [f"{i // 2 + 1}. {sans[i]}" + (f" {sans[i + 1]}" if i + 1 < len(sans) else "") for i in range(0, len(sans), 2)]
    out, used = [], 0
    for ln in reversed(lines):
        if used + len(ln) + 1 > budget:
            out.append("…")
            break
        out.append(esc(ln))
        used += len(ln) + 1
    return "\n".join(out)


def _caption(s: dict) -> str:
    bd = s["board"]
    parts = [f"<blockquote>{s['final'] or _status(s)}</blockquote>"]
    lw, lb = bd.captured()
    if lw or lb:
        parts.append(f"⚪ {''.join(GLYPH[x] for x in lb) or '–'}    ⚫ {''.join(GLYPH[x] for x in lw) or '–'}")
    if bd.sans:
        used = sum(len(re.sub(r"<[^>]+>", "", x)) for x in parts) + 40
        parts.append(f"<blockquote expandable>{_moves_text(bd, max(80, CAPTION_MAX - used))}</blockquote>")
    return "\n".join(parts)


def _tg_map(s: dict) -> dict[int, bool]:
    """square -> is_capture for the selected piece (empty once the game is over)."""
    if s["final"]:
        return {}
    bd = s["board"]
    return {sq: _is_capture(bd, mv) for sq, mv in _targets(s).items()}


def _tb(label: str, data: str, style: str | None = None) -> str:
    """Inline callback button (valid inside <p>, table cells and <tg-button-row>). style: primary|success|danger|link|None."""
    st = f' style="{style}"' if style else ""
    return f'<tg-button type="callback_data"{st} data="{data}">{esc(label)}</tg-button>'


def _row(*buttons: str) -> str:
    return "<tg-button-row>" + "".join(buttons) + "</tg-button-row>"


def _cell(s: dict, sq: int, tg: dict[int, bool], movable: set[int]) -> str:
    bd, gid = s["board"], s["gid"]
    piece = bd.sq[sq]
    dark = ((sq & 7) + (sq >> 3)) % 2 == 0
    live = not (s["final"] or s["promo"] or s["confirm"]) and _turn_uid(s) != BOT
    if piece == ".":
        if sq in tg and live:
            return _tb("✕" if tg[sq] else "●", f"ch:{gid}:s:{sq}", "link")      # '✕' = en-passant capture
        return "·" if dark else "\u2003"
    g = GLYPH[piece]
    if not live:
        return g
    if sq == s["sel"]:
        return _tb(g, f"ch:{gid}:s:{sq}", "primary")                             # the piece you picked up
    if tg.get(sq):
        return _tb(g, f"ch:{gid}:s:{sq}", "danger")                              # can be captured
    if sq in movable:
        return _tb(g, f"ch:{gid}:s:{sq}", "link")                                # tap to pick up
    return g


def _axes(s: dict) -> tuple[list[int], list[int]]:
    """(ranks top->bottom, files left->right) as 0-7 indexes, respecting Flip Board."""
    return (list(range(8)), list(range(7, -1, -1))) if s["flip"] else (list(range(7, -1, -1)), list(range(8)))


def _board_table(s: dict) -> str:
    tg = _tg_map(s)
    bd = s["board"]
    movable = {m[0] for m in bd.legal_moves()} if not s["final"] else set()
    ranks, files = _axes(s)
    letters = "".join(f'<td align="center"><b>{CE.FILES[f]}</b></td>' for f in files)
    out = ['<table compact>', f'<tr><td align="center"> </td>{letters}<td align="center"> </td></tr>']
    for r in ranks:
        lab = f'<td align="center"><b>{r + 1}</b></td>'
        cells = "".join(f'<td align="center">{_cell(s, r * 8 + f, tg, movable)}</td>' for f in files)
        out.append(f"<tr>{lab}{cells}{lab}</tr>")
    out.append(f'<tr><td align="center"> </td>{letters}<td align="center"> </td></tr></table>')
    return "".join(out)


def _buttons_html(s: dict) -> str:
    """Flip / Undo / Finish (and the promotion / confirm questions) as rows inside the card."""
    gid, bd = s["gid"], s["board"]
    if s["final"]:
        return ""
    if s["promo"]:
        white = bd.white
        names = {"q": "Queen", "r": "Rook", "b": "Bishop", "n": "Knight"}
        pick = [_tb(GLYPH[c.upper() if white else c] + " " + names[c], f"ch:{gid}:p:{c}", "primary") for c in "qrbn"]
        return _row(*pick[:2]) + _row(*pick[2:]) + _row(_tb("↩️ Cancel", f"ch:{gid}:pc"))
    if s["confirm"]:
        return _row(_tb("✅ Yes, finish", f"ch:{gid}:y", "danger"), _tb("❌ No", f"ch:{gid}:n", "success"))
    names = f"⚪ {_short(_name(s, s['w']))}  vs  {_short(_name(s, s['b']))} ⚫"
    return (_row(_tb("🔄 Flip Board", f"ch:{gid}:f"), _tb("🕘 Undo", f"ch:{gid}:u"))
            + _row(_tb("❌ Finish Game", f"ch:{gid}:x"))
            + _row(_tb(names, f"ch:{gid}:v")))


def _rich_doc(s: dict):
    bd = s["board"]
    blocks = [_board_table(s), quote(s["final"] or _status(s))]
    lw, lb = bd.captured()
    if lw or lb:
        blocks.append(p(f"⚪ {''.join(GLYPH[x] for x in lb) or '–'}    ⚫ {''.join(GLYPH[x] for x in lw) or '–'}"))
    if bd.sans:
        sans = bd.sans
        lines = [f"{i // 2 + 1}. {sans[i]}" + (f" {sans[i + 1]}" if i + 1 < len(sans) else "") for i in range(0, len(sans), 2)]
        newest_first = [esc(x) for x in reversed(lines)]
        body = "".join(p(x) for x in newest_first[:60])
        blocks.append(details(newest_first[0], body))
    blocks.append(_buttons_html(s))
    return doc(*blocks)


def _legacy(s: dict) -> str:
    """Classic-message fallback: monospaced board + the old caption."""
    bd = s["board"]
    ranks, files = _axes(s)
    tg = _tg_map(s)
    head = "   " + " ".join(CE.FILES[f] for f in files)
    out = [head]
    for r in ranks:
        cells = []
        for f in files:
            sq = r * 8 + f
            piece = bd.sq[sq]
            cells.append(("●" if sq in tg else "·") if piece == "." else GLYPH[piece])
        out.append(f"{r + 1}  " + " ".join(cells) + f"  {r + 1}")
    out.append(head)
    return "<pre>" + esc("\n".join(out)) + "</pre>\n" + _caption(s)


def _names_row(s: dict, gid: str) -> list:
    label = f"⚪ {_short(_name(s, s['w']))}  vs  {_short(_name(s, s['b']))} ⚫"
    return [btn(label, f"ch:{gid}:v", style="none", raw=True)]


def _label(bd: CE.Board, sq: int) -> str:
    p = bd.sq[sq]
    return CE.sq_name(sq) if p in "Pp" else p.upper() + CE.sq_name(sq)


def _chunks(buttons: list, per: int = 5) -> list[list]:
    return [buttons[i:i + per] for i in range(0, len(buttons), per)]


def _keyboard(s: dict) -> InlineKeyboardMarkup:
    gid, bd = s["gid"], s["board"]
    if s["final"]:
        return kb(_names_row(s, gid))
    if s["promo"]:
        white = bd.white
        row = [btn(GLYPH[c.upper() if white else c] + " " + {"q": "Queen", "r": "Rook", "b": "Bishop", "n": "Knight"}[c],
                   f"ch:{gid}:p:{c}", style="primary", raw=True) for c in "qrbn"]
        return kb(row[:2], row[2:], [btn("↩️ Cancel", f"ch:{gid}:pc", style="none")], _names_row(s, gid))
    if s["confirm"]:
        return kb([btn("✅ Yes, finish", f"ch:{gid}:y", style="danger"), btn("❌ No", f"ch:{gid}:n", style="success")],
                  _names_row(s, gid))
    rows: list[list] = []
    if _turn_uid(s) != BOT:
        if s["sel"] is None:
            froms = sorted({m[0] for m in bd.legal_moves()}, key=lambda q: (ORDER.index(bd.sq[q].upper()), q))
            rows += _chunks([btn(_label(bd, q), f"ch:{gid}:s:{q}", style="none", raw=True) for q in froms])
        else:
            tg = _targets(s)
            dest = []
            for q, mv in sorted(tg.items()):
                cap = _is_capture(bd, mv)
                dest.append(btn(("×" if cap else "") + CE.sq_name(q), f"ch:{gid}:s:{q}",
                                style="danger" if cap else "primary", raw=True))
            rows += _chunks(dest)
            rows.append([btn("↩️ Back", f"ch:{gid}:s:{s['sel']}", style="none")])
    rows.append([btn("🔄 Flip Board", f"ch:{gid}:f", style="none"), btn("🕘 Undo", f"ch:{gid}:u", style="none")])
    rows.append([btn("❌ Finish Game", f"ch:{gid}:x", style="none")])
    rows.append(_names_row(s, gid))
    return kb(*rows)


async def _put(bot: Bot, s: dict) -> None:
    """Redraw board + status + buttons. A failed edit (deleted message, flood wait) must never kill the game."""
    try:
        await rich.edit(bot, _rich_doc(s), None, chat_id=s["chat"], message_id=s["mid"], legacy=_legacy(s),
                        legacy_markup=_keyboard(s))
    except TelegramBadRequest as e:
        low = str(e).lower()
        if "not modified" in low:
            return
        log.debug("chess edit failed in %s: %s", s["chat"], e)
        if "not found" in low or "can't be edited" in low:
            s["over"] = True
            CH.pop(s["gid"], None)
    except TelegramAPIError as e:
        log.debug("chess edit failed in %s: %s", s["chat"], e)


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
        msg = await rich.send(bot, chat_id, _rich_doc(s), None, legacy=_legacy(s), thread=thread,
                              legacy_markup=_keyboard(s))
    except Exception:
        CH.pop(gid, None)
        raise
    s["mid"] = msg.message_id
    spawn(_watch(bot, s))
    return s


async def g_chess(m: Message, user, bot: Bot) -> None:
    """Entry point used by the arcade menu button: a game against the bot."""
    if _find_active(m.chat.id, user.id):
        return await reply(m, fmt("♟ You already have a game running in this chat. Finish it first."))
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
            return await reply(m, fmt("♟ {w} already in a running game in this chat.", w=who))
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
            paid_line = "   " + (f"💴 +{n(paid)} Yen" if paid else "💴 Daily reward cap reached")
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
        win_color = "White" if winner == s["w"] else "Black"
        return await _end(bot, s, f"👑 <b>Checkmate!</b> {_who(s, winner)} ({win_color}) wins!", winner)
    if kind == "stalemate":
        return await _end(bot, s, "🤝 <b>Stalemate</b> - it's a draw.")
    if kind == "draw":
        return await _end(bot, s, f"🤝 <b>Draw</b> by {why}.")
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
                    await _end(bot, s, "⌛ Game closed - nobody moved for 30 minutes.", reward=False)


def _who_text(s: dict) -> str:
    uid = _turn_uid(s)
    return f"{_name(s, uid)} to move ({'White' if s['board'].white else 'Black'})"


# ------------------------------------------------------------------ one tap / one typed square
async def _tap(bot: Bot, s: dict, me: bool, sq: int) -> str | None:
    """Select a piece / pick a target square. Returns a short message for the player, or None. Call with the lock held."""
    bd = s["board"]
    if _turn_uid(s) == BOT or s["busy"]:
        return "🤖 Wait - I'm thinking!"
    if me != bd.white:
        return "It's not your turn."
    if s["promo"]:
        return "Choose the promotion piece first."
    piece = bd.sq[sq]
    if piece != "." and piece.isupper() == bd.white:            # own piece -> select / deselect
        if s["sel"] == sq:
            s["sel"] = None
        elif bd.moves_from(sq):
            s["sel"] = sq
        else:
            return "That piece has no legal moves."
        await _put(bot, s)
        return None
    tg = _targets(s)
    if s["sel"] is not None and sq in tg:
        mv = tg[sq]
        if bd.sq[mv[0]] in "Pp" and (sq >> 3) in (0, 7):
            s["promo"] = (mv[0], sq)
            await _put(bot, s)
            return None
        await _apply(bot, s, mv)
        return None
    if s["sel"] is not None:
        s["sel"] = None
        await _put(bot, s)
        return "Not a legal move."
    return None


# ------------------------------------------------------------------ buttons
@router.callback_query(F.data.startswith("ch:"))
async def cb_chess(q: CallbackQuery, bot: Bot):
    parts = q.data.split(":")
    gid, act = parts[1], parts[2]
    s = CH.get(gid)
    if not s or s["over"] or not q.message or q.message.message_id != s["mid"]:
        return await q.answer("This chess game is over.", show_alert=True)
    u = q.from_user
    if act == "v":
        return await q.answer(f"⚪ {_name(s, s['w'])}  vs  ⚫ {_name(s, s['b'])}\n{_who_text(s)}", show_alert=True)
    me = _color_of(s, u.id)
    if me is None:
        admin_ok = act in ("x", "y", "n") and is_group(q.message.chat) \
            and await mod.is_chat_admin(bot, q.message.chat.id, u.id, cached=True)
        if not admin_ok:
            return await q.answer("Only the two players can use this board.", show_alert=True)
    async with s["lock"]:
        if s["over"]:
            return await q.answer("This chess game is over.", show_alert=True)
        s["t"] = time.time()
        bd = s["board"]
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
            await q.answer()
            if s["confirm"]:
                await _finish(bot, s, u.id, me)
            return
        if s["confirm"]:
            return await q.answer("Answer the 'Finish this game?' question first.", show_alert=True)
        if act == "u":
            return await _undo(bot, s, q, me)
        if act == "pc":
            s["promo"] = None
            await q.answer()
            return await _put(bot, s)
        if act == "p":
            if _turn_uid(s) == BOT or me != bd.white or not s["promo"]:
                return await q.answer()
            frm, to = s["promo"]
            mv = (frm, to, parts[3])
            if mv not in bd.legal_moves():
                return await q.answer()
            await q.answer()
            return await _apply(bot, s, mv)
        if act == "s":
            msg = await _tap(bot, s, me, int(parts[3]))
            return await q.answer(msg or None)
    await q.answer()


async def _undo(bot: Bot, s: dict, q: CallbackQuery, me: bool) -> None:
    bd = s["board"]
    if not bd.sans:
        return await q.answer("Nothing to undo yet.", show_alert=True)
    if s["busy"]:
        return await q.answer("🤖 Wait - I'm thinking!")
    last_mover_white = not bd.white
    if s["bot"]:
        bd.pop()
        if last_mover_white != me and bd.sans:        # that was the bot's reply -> take back your own move as well
            bd.pop()
    else:
        if last_mover_white != me:
            return await q.answer("You can only take back your own last move, before your opponent replies.", show_alert=True)
        bd.pop()
    s["sel"] = s["promo"] = None
    s["last"] = bd.stack[-1][0] if bd.stack else None
    await q.answer("Move taken back.")
    await _put(bot, s)


async def _finish(bot: Bot, s: dict, uid: int, me: bool | None) -> None:
    plies = len(s["board"].sans)
    if me is None:
        return await _end(bot, s, "🛑 Game finished by a group admin.", reward=False)
    if plies == 0:
        return await _end(bot, s, "🛑 Game cancelled before the first move.", reward=False)
    winner = s["b"] if me else s["w"]
    await _end(bot, s, f"🏳️ {_who(s, uid)} resigned. {_who(s, winner)} wins!", winner)


# ------------------------------------------------------------------ typing moves ("e2", "e4", "e2e4", "Nf3", "O-O")
def _typing_game(m: Message) -> bool:
    if not m.from_user or not m.text:
        return False
    t = m.text.strip()
    if " " in t or not (SQ_RE.match(t) or MOVE_RE.match(t)):
        return False
    s = _find_active(m.chat.id, m.from_user.id)
    return bool(s and s["mid"])


@router.message(F.text & ~F.text.startswith("/"), _typing_game)
async def on_typed_move(m: Message, bot: Bot):
    s = _find_active(m.chat.id, m.from_user.id)
    if not s:
        return
    me = _color_of(s, m.from_user.id)
    t = m.text.strip()
    async with s["lock"]:
        if s["over"] or s["confirm"] or _turn_uid(s) == BOT or s["busy"] or me != s["board"].white:
            return
        s["t"] = time.time()
        bd = s["board"]
        if SQ_RE.match(t):
            note = await _tap(bot, s, me, CE.parse_sq(t.lower()))
        else:
            mv = bd.parse(t)
            if mv is None:
                note = "That's not a legal move."
            elif s["promo"]:
                note = "Choose the promotion piece first."
            else:
                s["sel"] = None
                await _apply(bot, s, mv)
                note = None
        if note:
            try:
                await m.reply(note)
            except TelegramAPIError:
                pass
    try:                                                    # keep the chat clean: the board already shows the move
        await m.delete()
    except TelegramAPIError:
        pass


def stop_chat_games(chat_id: int) -> int:
    """Used by /endgame: closes every chess game of a chat (the cards simply stop responding)."""
    gone = [g for g, s in CH.items() if s["chat"] == chat_id]
    for g in gone:
        CH[g]["over"] = True
        CH.pop(g, None)
    return len(gone)
