from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, Message

from .. import animations as anim
from .. import rich
from ..db import now
from ..fonts import sc
from ..richfmt import Rich, footer, h, hr, quote, table, tbtn, ul, with_fallback
from ..services import economy, leaderboard, quiz, survival
from ..services.moderation import can
from ..services.stats import claim_mission
from ..services.wallet import ensure_user, get_balance, get_user_doc, uref
from ..services.welcome import bold_digits
from ..ui import btn, esc, fmt, kb, mention, n, nav, reply, show
from .common import Ctx, Target, cmd_args, is_group, owner_only_cb, resolve_target, why_missing
from .panels import PANELS

router = Router(name="user")


def ctx_of(ev: Message | CallbackQuery, bot, page: int = 0) -> Ctx:
    chat = ev.chat if isinstance(ev, Message) else ev.message.chat
    return Ctx(bot, ev.from_user, chat, page)


async def open_panel(ev: Message | CallbackQuery, name: str, bot, page: int = 0) -> None:
    text, markup = await PANELS[name](ctx_of(ev, bot, page))
    await show(ev, text, markup)


def _thr(m: Message):
    return m.message_thread_id if getattr(m, "is_topic_message", False) else None


async def _animated_cmd(m: Message, bot, frames, text) -> None:
    """Command path: animate in a fresh message, then show the result card."""
    await anim.play_result(bot, m.chat.id, frames, text, thread=_thr(m), reply_to=m.message_id)


# ---------------------------------------------------------------- /start
def _start_kb(u: int, username: str):
    """Classic keyboard - only used when Rich Messages are unavailable."""
    return kb(
        [btn("🌸 Open Menu", f"nav:home:{u}", style="primary"), btn("💴 My Wallet", f"nav:wallet:{u}")],
        [btn("🎮 Arcade", f"nav:arcade:{u}", style="success"), btn("📖 Help & Commands", f"nav:help:{u}")],
        [btn("➕ Add me to your group", url=f"https://t.me/{username}?startgroup=true", style="primary")])


def _start_rows_kb(u: int, username: str):
    """Rows under the feature table - embedded INSIDE the rich card by rich.send()."""
    return kb(
        [btn("🌸 Open Menu", f"nav:home:{u}", style="primary"), btn("📖 Help & Commands", f"nav:help:{u}", style="none")],
        [btn("➕ Add me to your group", url=f"https://t.me/{username}?startgroup=true", style="success")])


def _intro_steps(name: str, bonus: int | None, balance: int, u: int | None = None) -> list[str]:
    """One block per animation frame; the final message is these blocks joined together.

    With `u` the feature table gets a button on every row (final card); without it it is plain text (typing frames).
    """
    if bonus is not None:
        head = h(sc("🌸 Yokoso to KAWAII!"), 1)
        hello = quote(fmt("Hey {m}! 💗 A whole new world of fun, friends, games and rewards is waiting for you ✨", m=name), "KAWAII")
        gift = table([[sc("🎁 Starter gift"), fmt("💴 +{b} Yen", b=bold_digits(bonus))],
                      [sc("👛 Wallet"), fmt("{b} Yen", b=bold_digits(balance))]], bordered=True, striped=True)
    else:
        head = h(sc("🌸 Welcome back!"), 1)
        hello = quote(fmt("Good to see you again, {m}! Your adventure continues 💗", m=name), "KAWAII")
        gift = table([[sc("👛 Wallet"), fmt("{b} Yen", b=n(balance))]], bordered=True, striped=True)
    feats = [(sc("🎮 Arcade"), sc("12 games · quizzes, mafia, bingo"), ("🎮 " + sc("Play"), f"nav:arcade:{u}", "success")),
             (sc("💴 Economy"), sc("Earn, explore, rob and spend Yen"), ("💴 " + sc("Wallet"), f"nav:wallet:{u}", "primary")),
             (sc("🏆 Ranks"), sc("Climb the global leaderboard"), ("🏆 " + sc("Ranks"), f"nav:lb:{u}", None)),
             (sc("🛡️ Survival"), sc("Kill, revive and shield"), ("⚔️ " + sc("Open"), f"ar:survival:{u}", "danger"))]
    if u is None:
        trows = [[a, b] for a, b, _ in feats]
        aligns = None
    else:
        trows = [[a, b, tbtn(lbl, data=cb, style=st)] for a, b, (lbl, cb, st) in feats]
        aligns = [None, None, "center"]
    todo = h(sc("🌷 What can you do?"), 4) + table(trows, bordered=False, striped=True, aligns=aligns)
    return [head, hello, gift, todo, hr() + footer(sc("Your adventure starts now 💗"))]


@router.message(Command("start"))
async def cmd_start(m: Message, bot) -> None:
    from ..config import get_config
    from ..services.settings import get_settings
    created, granted = await ensure_user(m.from_user, grant_bonus=True)
    u = m.from_user.id
    me = await bot.me()
    bonus = int((await get_settings())["welcome_bonus"]) if granted else None
    name, balance = mention(u, m.from_user.first_name), await get_balance(u)
    cfg = get_config()
    media = None
    photo = ""
    if cfg.welcome_photo:
        photo = '<img src="tg://photo?id=banner"/>'
        media = [{"id": "banner", "media": {"type": "photo", "media": cfg.welcome_photo}}]
    if m.chat.type == "private":
        # typing/streaming intro (sendRichMessageDraft); silently skipped if the server doesn't support it
        await rich.typewriter(bot, m.chat.id, _intro_steps(name, bonus, balance), loader=sc("Waking up Kawaii…"))
    card = with_fallback(Rich(photo + "".join(_intro_steps(name, bonus, balance, u))), _start_kb(u, me.username))
    await rich.send(bot, m.chat.id, card, _start_rows_kb(u, me.username),
                    effect=cfg.welcome_effect if (granted and m.chat.type == "private") else None, media=media,
                    thread=m.message_thread_id if m.is_topic_message else None)


@router.message(Command("menu"))
async def cmd_menu(m: Message, bot):
    await open_panel(m, "home", bot)


@router.message(Command("help"))
async def cmd_help(m: Message, bot):
    await open_panel(m, "help", bot)


@router.message(Command("profile"))
async def cmd_profile(m: Message, bot):
    await open_panel(m, "profile", bot)


@router.message(Command("games"))
async def cmd_games(m: Message, bot):
    await open_panel(m, "arcade", bot)


@router.message(Command("leaderboard"))
async def cmd_lb(m: Message, bot):
    await open_panel(m, "lb", bot)


@router.message(Command("settings"))
async def cmd_settings(m: Message, bot):
    if is_group(m.chat):
        if not await can(bot, m.chat.id, m.from_user.id, "welcome"):
            return await reply(m, fmt("🚫 Only group admins can open group settings."))
        from .panels import settings_panel
        text, markup = await settings_panel(ctx_of(m, bot))
        return await reply(m, text, reply_markup=markup)
    await open_panel(m, "settings", bot)


async def balance_text(user) -> str:
    return fmt("👛 {m}, your balance: <b>{b}</b> Yen", m=mention(user.id, user.first_name), b=n(await get_balance(user.id)))


@router.message(Command("bal", "balance"))  # one handler => one backend function for both aliases
async def cmd_bal(m: Message):
    await reply(m, await balance_text(m.from_user))


# ---------------------------------------------------------------- economy commands (same services as buttons)
@router.message(Command("daily"))
async def cmd_daily(m: Message, bot):
    await _animated_cmd(m, bot, anim.daily_frames(), await economy.do_daily(m.from_user))


@router.message(Command("weekly"))
async def cmd_weekly(m: Message, bot):
    await _animated_cmd(m, bot, anim.weekly_frames(), await economy.do_weekly(m.from_user))


@router.message(Command("work"))
async def cmd_work(m: Message, bot):
    text = await economy.do_work(m.from_user, m.chat.id if is_group(m.chat) else None)
    await _animated_cmd(m, bot, anim.work_frames(), text)


@router.message(Command("explore"))
async def cmd_explore(m: Message, bot):
    await open_panel(m, "explore", bot)


@router.message(Command("transactions"))
async def cmd_tx(m: Message, bot):
    await open_panel(m, "tx", bot)


@router.message(Command("inventory"))
async def cmd_inv(m: Message, bot):
    await open_panel(m, "inv", bot)


@router.message(Command("missions"))
async def cmd_missions(m: Message, bot):
    await open_panel(m, "missions", bot)


@router.message(Command("achievements"))
async def cmd_ach(m: Message, bot):
    await open_panel(m, "ach", bot)


@router.message(Command("wanted"))
async def cmd_wanted(m: Message, bot):
    await open_panel(m, "wanted", bot)


@router.message(Command("robstatus"))
async def cmd_robstatus(m: Message):
    await reply(m, await economy.rob_status(m.from_user.id))


@router.message(Command("rob"))
async def cmd_rob(m: Message, command: CommandObject, bot):
    args = cmd_args(m.text)
    target, rest = await resolve_target(m, args)
    try:
        amount = economy.parse_amount(rest[0]) if rest else None
    except ValueError:
        return await reply(m, fmt("❌ Usage: /rob, /rob 20000, or reply with /rob [amount]."))
    if not target and (m.reply_to_message or (args and not args[0].replace(",", "").isdigit())):
        return await reply(m, why_missing(m, args, fmt("❌ I couldn't find that player. Reply to their message instead.")))
    a = anim.Anim(bot, m.chat.id, thread=_thr(m), reply_to=m.message_id)

    async def _go(rm: str, vm: str) -> None:  # called by do_rob only when the robbery really happens
        await a.play(anim.rob_frames(rm, vm), 1.0)

    res = await economy.do_rob(m.from_user, m.chat.id, target.id if target else None, amount,
                               target.is_bot if target else False, on_start=_go)
    if a.msg is not None:
        await a.finish(res)
    else:
        await reply(m, res)


@router.message(Command("bounty"))
async def cmd_bounty(m: Message):
    target, rest = await resolve_target(m, cmd_args(m.text))
    try:
        amount = economy.parse_amount(rest[0]) if rest else None
    except ValueError:
        amount = None
    await reply(m, await economy.place_bounty(m.from_user, target.id if target else None, amount,
                                             m.chat.id if is_group(m.chat) else None, target.is_bot if target else False))


# ---------------------------------------------------------------- survival commands
@router.message(Command("kill"))
async def cmd_kill(m: Message):
    args = cmd_args(m.text)
    target, _ = await resolve_target(m, args)
    if not target:
        return await reply(m, why_missing(m, args, fmt("⚔️ Reply to a player or use <code>/kill @username</code>.")))
    await reply(m, await survival.do_kill(m.from_user, m.chat.id, target.id if target else None,
                                          target.is_bot if target else False))


@router.message(Command("revive"))
async def cmd_revive(m: Message):
    args = cmd_args(m.text)
    target, _ = await resolve_target(m, args)
    if not target and (args or m.reply_to_message):
        return await reply(m, why_missing(m, args, fmt("💫 Use /revive for yourself, or reply to / @mention a player.")))
    await reply(m, await survival.do_revive(m.from_user, m.chat.id, target.id if target else None))


@router.message(Command("shield"))
async def cmd_shield(m: Message):
    args = cmd_args(m.text)
    await reply(m, await survival.do_shield(m.from_user, args[0] if args else None,
                                           m.chat.id if is_group(m.chat) else None))


@router.message(Command("status"))
async def cmd_status(m: Message):
    if not is_group(m.chat):
        return await reply(m, fmt("📋 Survival status is per group - use /status inside a group."))
    target, _ = await resolve_target(m, cmd_args(m.text))
    uid, name = (target.id, target.name) if target else (m.from_user.id, m.from_user.first_name)
    await reply(m, await survival.status_text(m.chat.id, uid, name))


@router.message(Command("survivors"))
async def cmd_survivors(m: Message):
    if not is_group(m.chat):
        return await reply(m, fmt("🌸 Use /survivors inside a group."))
    await reply(m, await survival.survivors_text(m.chat.id))


# ---------------------------------------------------------------- leaderboard commands
@router.message(Command("toprich"))
async def cmd_toprich(m: Message):
    await reply(m, await leaderboard.global_board("richest"))


@router.message(Command("topgroups"))
async def cmd_topgroups(m: Message):
    await reply(m, await leaderboard.global_board("groups"))


@router.message(Command("toprobbers"))
async def cmd_toprobbers(m: Message):
    await reply(m, await leaderboard.global_board("robbers"))


@router.message(Command("topexplorers"))
async def cmd_topexp(m: Message):
    await reply(m, await leaderboard.global_board("explorers"))


@router.message(Command("topplayers"))
async def cmd_topplayers(m: Message):
    await reply(m, await leaderboard.global_board("active"))


@router.message(Command("season"))
async def cmd_season(m: Message):
    await reply(m, await leaderboard.global_board("season"))


@router.message(Command("groupwar"))
async def cmd_war(m: Message):
    await reply(m, await leaderboard.war_text())


@router.message(Command("id"))
async def cmd_id(m: Message):
    lines = [fmt("🆔 Your ID: <code>{u}</code>", u=m.from_user.id)]
    if is_group(m.chat):
        lines.append(fmt("👥 Group ID: <code>{g}</code>", g=m.chat.id))
    r = m.reply_to_message
    if r and r.from_user:
        lines.append(fmt("↪️ Replied user ID: <code>{u}</code>", u=r.from_user.id))
    await reply(m, "\n".join(lines))


# ---------------------------------------------------------------- callbacks
@router.callback_query(F.data.startswith("nav:"))
async def cb_nav(q: CallbackQuery, bot):
    _, target, uid = q.data.split(":")
    if not await owner_only_cb(q, int(uid)):
        return
    if target not in PANELS:
        return await q.answer("…")
    await open_panel(q, target, bot)


@router.callback_query(F.data.startswith("txp:"))
async def cb_txp(q: CallbackQuery, bot):
    _, page, uid = q.data.split(":")
    if await owner_only_cb(q, int(uid)):
        await open_panel(q, "tx", bot, int(page))


@router.callback_query(F.data.startswith("soon:"))
async def cb_soon(q: CallbackQuery):
    await q.answer(fmt("🔜 Coming in a future phase!"), show_alert=True)


@router.callback_query(F.data.startswith("noop:"))
async def cb_noop(q: CallbackQuery):
    await q.answer()


@router.callback_query(F.data.startswith("act:"))
async def cb_act(q: CallbackQuery):
    _, action, uid = q.data.split(":")
    if not await owner_only_cb(q, int(uid)):
        return
    fn = {"daily": economy.do_daily, "weekly": economy.do_weekly}.get(action)
    text = await fn(q.from_user) if fn else await economy.do_work(q.from_user, q.message.chat.id if is_group(q.message.chat) else None)
    frames = {"daily": anim.daily_frames, "weekly": anim.weekly_frames}.get(action, anim.work_frames)()
    await q.answer()
    await anim.play_result(q.bot, q.message.chat.id, frames, text, kb(nav(q.from_user.id, "wallet")),
                           message=q.message)


@router.callback_query(F.data.startswith("ex:"))
async def cb_explore(q: CallbackQuery):
    _, loc, uid = q.data.split(":")
    if not await owner_only_cb(q, int(uid)):
        return
    await q.answer(fmt("🧭 Exploring..."))
    text = await economy.do_explore(q.from_user, loc, q.message.chat.id if is_group(q.message.chat) else None)
    await anim.play_result(q.bot, q.message.chat.id, anim.explore_frames(), text, kb(nav(q.from_user.id, "explore")),
                           message=q.message)


@router.callback_query(F.data.startswith("ms:"))
async def cb_mission(q: CallbackQuery, bot):
    _, mid, uid = q.data.split(":")
    if not await owner_only_cb(q, int(uid)):
        return
    res, reward = await claim_mission(q.from_user.id, mid)
    note = {"ok": fmt("🎁 Mission reward claimed: +{r} Yen!", r=n(reward)), "claimed": fmt("Already claimed."),
            "incomplete": fmt("Mission not complete yet.")}.get(res, fmt("Unknown mission."))
    await q.answer(note, show_alert=True)
    await open_panel(q, "missions", bot)


@router.callback_query(F.data.startswith("set:robalert:"))
async def cb_robalert(q: CallbackQuery, bot):
    uid = int(q.data.split(":")[2])
    if not await owner_only_cb(q, uid):
        return
    d = await get_user_doc(uid) or {}
    await uref(uid).set({"rob_alerts": not d.get("rob_alerts", True)}, merge=True)
    await open_panel(q, "settings", bot)


@router.callback_query(F.data.startswith("lbv:"))
async def cb_lb(q: CallbackQuery):
    _, scope, kind, uid = q.data.split(":")
    if not await owner_only_cb(q, int(uid)):
        return
    if scope == "g":
        text = await quiz.quiz_board(None) if kind == "quiz" else await leaderboard.global_board(kind)
    else:
        text = await quiz.quiz_board(q.message.chat.id) if kind == "quiz" else await leaderboard.group_board(q.message.chat.id, kind)
    await show(q, text, kb(nav(q.from_user.id, "lb", None)))


@router.callback_query(F.data.startswith("sv:"))
async def cb_survival(q: CallbackQuery):
    _, action, _uid = q.data.split(":")
    chat = q.message.chat
    if not is_group(chat):
        return await q.answer(fmt("Use this inside a group!"), show_alert=True)
    if action == "status":
        txt = await survival.status_text(chat.id, q.from_user.id, q.from_user.first_name)
    elif action == "survivors":
        txt = await survival.survivors_text(chat.id)
    elif action == "revive":
        txt = await survival.do_revive(q.from_user, chat.id, None)
    else:
        txt = await survival.do_shield(q.from_user, action[-2:], chat.id)
    await reply(q.message, txt)
    await q.answer()
