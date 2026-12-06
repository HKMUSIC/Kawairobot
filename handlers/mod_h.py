"""Group management. Every command AND every callback re-verifies permissions live."""
from __future__ import annotations

import asyncio
from datetime import timedelta

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command
from aiogram.types import CallbackQuery, ChatPermissions, Message

from ..db import col, now
from ..services import groups, moderation as mod, quiz
from ..services.wallet import get_names
from ..ui import btn, esc, fmt, kb, mention, show
from .common import Target, cmd_args, is_group, resolve_target, why_missing
from .panels import settings_panel
from .common import Ctx

router = Router(name="moderation")


async def _gate(m: Message, bot, perm: str, need_bot: str | None = None) -> bool:
    if not is_group(m.chat):
        await m.answer(fmt("🛡️ This command only works inside groups."))
        return False
    if m.sender_chat:  # anonymous admin posts: Telegram hides the real user, so we can't verify them
        await m.answer(fmt("🕶️ Please send this command as yourself (not as an anonymous admin) so I can verify permissions."))
        return False
    if not await mod.can(bot, m.chat.id, m.from_user.id, perm):
        await m.answer(fmt("🚫 You don't have permission to do that."))
        return False
    if need_bot and not await mod.bot_can(bot, m.chat.id, need_bot):
        await m.answer(fmt("⚠️ I need to be an admin with the right permission ({r}) in this group.", r=need_bot.replace("can_", "").replace("_", " ")))
        return False
    return True


async def _target(m: Message, bot, args, allow_admin=False):
    t, rest = await resolve_target(m, args)
    if not t:
        await m.answer(why_missing(m, args, fmt("❓ Reply to a user's message or give @username / user ID.")))
        return None, rest
    me = await bot.get_me()
    if t.id == me.id or t.id == m.from_user.id:
        await m.answer(fmt("🙈 Invalid target."))
        return None, rest
    if not allow_admin and await mod.is_chat_admin(bot, m.chat.id, t.id):
        await m.answer(fmt("🛡️ I can't do that to an admin."))
        return None, rest
    return t, rest


@router.message(Command("ban"))
async def cmd_ban(m: Message, bot):
    if not await _gate(m, bot, "ban", "can_restrict_members"):
        return
    t, rest = await _target(m, bot, cmd_args(m.text))
    if not t:
        return
    reason = " ".join(rest)
    try:
        await bot.ban_chat_member(m.chat.id, t.id)
    except TelegramAPIError as e:
        return await m.answer(fmt("❌ Telegram refused: {e}", e=esc(e.message)))
    await mod.log_action(m.chat.id, m.from_user.id, t.id, "ban", reason)
    await m.answer(fmt("🔨 {t} was banned.{r}", t=mention(t.id, t.name), r=f"\n📝 {esc(reason)}" if reason else ""))


@router.message(Command("unban"))
async def cmd_unban(m: Message, bot):
    if not await _gate(m, bot, "ban", "can_restrict_members"):
        return
    t, _ = await _target(m, bot, cmd_args(m.text), allow_admin=True)
    if not t:
        return
    try:
        await bot.unban_chat_member(m.chat.id, t.id, only_if_banned=True)
    except TelegramAPIError as e:
        return await m.answer(fmt("❌ Telegram refused: {e}", e=esc(e.message)))
    await mod.log_action(m.chat.id, m.from_user.id, t.id, "unban")
    await m.answer(fmt("✅ {t} was unbanned.", t=mention(t.id, t.name)))


@router.message(Command("mute"))
async def cmd_mute(m: Message, bot):
    if not await _gate(m, bot, "mute", "can_restrict_members"):
        return
    t, rest = await _target(m, bot, cmd_args(m.text))
    if not t:
        return
    secs = next((d for d in (mod.parse_short_duration(x) for x in rest[:1]) if d), None)
    reason = " ".join(rest[1:] if secs else rest)
    until = now() + timedelta(seconds=secs) if secs else None
    try:
        await bot.restrict_chat_member(m.chat.id, t.id, permissions=mod.MUTED, until_date=until)
    except TelegramAPIError as e:
        return await m.answer(fmt("❌ Telegram refused: {e}", e=esc(e.message)))
    await mod.log_action(m.chat.id, m.from_user.id, t.id, "mute", reason, seconds=secs)
    await m.answer(fmt("🔇 {t} was muted {d}.{r}", t=mention(t.id, t.name), d=f"for {rest[0]}" if secs else "indefinitely",
                       r=f"\n📝 {esc(reason)}" if reason else ""))


@router.message(Command("unmute"))
async def cmd_unmute(m: Message, bot):
    if not await _gate(m, bot, "mute", "can_restrict_members"):
        return
    t, _ = await _target(m, bot, cmd_args(m.text), allow_admin=True)
    if not t:
        return
    try:
        chat = await bot.get_chat(m.chat.id)
        perms = chat.permissions or ChatPermissions(can_send_messages=True)
        await bot.restrict_chat_member(m.chat.id, t.id, permissions=perms)
    except TelegramAPIError as e:
        return await m.answer(fmt("❌ Telegram refused: {e}", e=esc(e.message)))
    await mod.log_action(m.chat.id, m.from_user.id, t.id, "unmute")
    await m.answer(fmt("🔊 {t} was unmuted.", t=mention(t.id, t.name)))


@router.message(Command("warn"))
async def cmd_warn(m: Message, bot):
    if not await _gate(m, bot, "warn"):
        return
    t, rest = await _target(m, bot, cmd_args(m.text))
    if not t:
        return
    reason = " ".join(rest) or "No reason given"
    gs = await groups.get_gs(m.chat.id)
    count = await mod.add_warning(m.chat.id, t.id, m.from_user.id, reason)
    await mod.log_action(m.chat.id, m.from_user.id, t.id, "warn", reason, count=count)
    txt = fmt("⚠️ {t} warned ({c}/{l}).\n📝 {r}", t=mention(t.id, t.name), c=count, l=gs["warn_limit"], r=esc(reason))
    if count >= gs["warn_limit"] and await mod.bot_can(bot, m.chat.id, "can_restrict_members"):
        try:
            if gs["warn_action"] == "ban":
                await bot.ban_chat_member(m.chat.id, t.id)
                txt += fmt("\n🔨 Warning limit reached - banned.")
            else:
                await bot.restrict_chat_member(m.chat.id, t.id, permissions=mod.MUTED, until_date=now() + timedelta(days=1))
                txt += fmt("\n🔇 Warning limit reached - muted for 1 day.")
            await mod.reset_warnings(m.chat.id, t.id)
        except TelegramAPIError:
            txt += fmt("\n⚠️ I couldn't apply the penalty (check my permissions).")
    await m.answer(txt)


@router.message(Command("warnings"))
async def cmd_warnings(m: Message, bot):
    if not is_group(m.chat):
        return
    t, _ = await resolve_target(m, cmd_args(m.text))
    uid, name = (t.id, t.name) if t else (m.from_user.id, m.from_user.first_name)
    if uid != m.from_user.id and not await mod.can(bot, m.chat.id, m.from_user.id, "warn"):
        return await m.answer(fmt("🚫 You can only view your own warnings."))
    w = await mod.get_warnings(m.chat.id, uid)
    lines = "\n".join(f"• {esc(r['reason'])}" for r in w.get("reasons", []))
    await m.answer(fmt("⚠️ {u} has {c} warning(s).\n", u=mention(uid, name), c=w.get("count", 0)) + lines)


@router.message(Command("resetwarnings"))
async def cmd_resetwarn(m: Message, bot):
    if not await _gate(m, bot, "warn"):
        return
    t, _ = await _target(m, bot, cmd_args(m.text), allow_admin=True)
    if t:
        await mod.reset_warnings(m.chat.id, t.id)
        await mod.log_action(m.chat.id, m.from_user.id, t.id, "resetwarnings")
        await m.answer(fmt("✅ Warnings reset for {t}.", t=mention(t.id, t.name)))


@router.message(Command("purge"))
async def cmd_purge(m: Message, bot):
    if not await _gate(m, bot, "purge", "can_delete_messages"):
        return
    if not m.reply_to_message:
        return await m.answer(fmt("🧹 Reply to the first message you want to delete; I'll delete everything from there."))
    ids = list(range(m.reply_to_message.message_id, m.message_id + 1))[-200:]
    deleted = 0
    for i in range(0, len(ids), 100):
        try:
            await bot.delete_messages(m.chat.id, ids[i:i + 100])
            deleted += len(ids[i:i + 100])
        except TelegramAPIError:
            pass  # messages older than 48h / already deleted
    await mod.log_action(m.chat.id, m.from_user.id, None, "purge", count=deleted)
    note = await bot.send_message(m.chat.id, fmt("🧹 Purged up to {n} messages.", n=deleted))
    await asyncio.sleep(4)
    try:
        await note.delete()
    except TelegramAPIError:
        pass


# ---------------------------------------------------------------- protection config
def _onoff(arg: str | None) -> bool | None:
    return {"on": True, "off": False, "enable": True, "disable": False}.get((arg or "").lower())


@router.message(Command("antispam"))
async def cmd_antispam(m: Message, bot):
    if not await _gate(m, bot, "lock"):
        return
    a = cmd_args(m.text)
    gs = await groups.get_gs(m.chat.id, fresh=True)
    if a and _onoff(a[0]) is not None:
        await groups.patch_gs(m.chat.id, {"antispam": {"enabled": _onoff(a[0])}})
        return await m.answer(fmt("🚫 Anti-spam is now {s}.", s=a[0].lower()))
    if len(a) >= 1 and a[0].isdigit():
        await groups.patch_gs(m.chat.id, {"antispam": {"enabled": True, "limit": max(3, min(30, int(a[0])))}})
        return await m.answer(fmt("🚫 Anti-spam on: max {n} messages / {w}s.", n=max(3, min(30, int(a[0]))), w=gs["antispam"]["window"]))
    await m.answer(fmt("🚫 Anti-spam: {s} ({n} msgs / {w}s → mute {mm} min)\nUse /antispam on|off or /antispam 6", s="ON" if gs["antispam"]["enabled"] else "OFF",
                       n=gs["antispam"]["limit"], w=gs["antispam"]["window"], mm=gs["antispam"]["mute_minutes"]))


@router.message(Command("antilink"))
async def cmd_antilink(m: Message, bot):
    if not await _gate(m, bot, "lock"):
        return
    a = cmd_args(m.text)
    if a and _onoff(a[0]) is not None:
        await groups.patch_gs(m.chat.id, {"antilink": {"enabled": _onoff(a[0])}})
        return await m.answer(fmt("🔗 Anti-link is now {s}.", s=a[0].lower()))
    gs = await groups.get_gs(m.chat.id)
    await m.answer(fmt("🔗 Anti-link: {s}\nUse /antilink on|off", s="ON" if gs["antilink"]["enabled"] else "OFF"))


@router.message(Command("filter"))
async def cmd_filter(m: Message, bot):
    if not await _gate(m, bot, "filter"):
        return
    word = " ".join(cmd_args(m.text)).lower().strip()
    if not word:
        return await m.answer(fmt("Usage: /filter badword"))
    gs = await groups.get_gs(m.chat.id, fresh=True)
    await groups.patch_gs(m.chat.id, {"filters": sorted(set(gs["filters"]) | {word})})
    await m.answer(fmt("✅ Filter added: {w}", w=f"<code>{esc(word)}</code>"))


@router.message(Command("unfilter"))
async def cmd_unfilter(m: Message, bot):
    if not await _gate(m, bot, "filter"):
        return
    word = " ".join(cmd_args(m.text)).lower().strip()
    gs = await groups.get_gs(m.chat.id, fresh=True)
    await groups.patch_gs(m.chat.id, {"filters": [w for w in gs["filters"] if w != word]})
    await m.answer(fmt("✅ Filter removed: {w}", w=f"<code>{esc(word)}</code>"))


@router.message(Command("filters"))
async def cmd_filters(m: Message, bot):
    if is_group(m.chat) and await mod.can(bot, m.chat.id, m.from_user.id, "filter"):
        gs = await groups.get_gs(m.chat.id)
        await m.answer(fmt("🔤 Filters: ") + (", ".join(f"<code>{esc(w)}</code>" for w in gs["filters"]) or fmt("none")))


@router.message(Command("lock"))
async def cmd_lock(m: Message, bot):
    await _lock(m, bot, True)


@router.message(Command("unlock"))
async def cmd_unlock(m: Message, bot):
    await _lock(m, bot, False)


async def _lock(m: Message, bot, locked: bool):
    if not await _gate(m, bot, "lock", "can_restrict_members"):
        return
    a = cmd_args(m.text)
    kind = (a[0].lower() if a else "")
    kind = "messages" if kind == "all" else kind
    if kind not in mod.LOCKS:
        return await m.answer(fmt("Usage: /lock [type] or /unlock [type]\nTypes: all, ") + ", ".join(k for k in mod.LOCKS if k != "messages"))
    try:
        await mod.set_lock(bot, m.chat.id, kind, locked)
    except TelegramAPIError as e:
        return await m.answer(fmt("❌ Telegram refused: {e}", e=esc(e.message)))
    gs = await groups.get_gs(m.chat.id, fresh=True)
    cur = set(gs["locks"])
    (cur.add if locked else cur.discard)(kind)
    await groups.patch_gs(m.chat.id, {"locks": sorted(cur)})
    await mod.log_action(m.chat.id, m.from_user.id, None, "lock" if locked else "unlock", kind)
    await m.answer(fmt("{i} {k} {s}.", i="🔒" if locked else "🔓", k=kind, s="locked" if locked else "unlocked"))


# ---------------------------------------------------------------- rules / admins / logs
@router.message(Command("rules"))
async def cmd_rules(m: Message):
    if not is_group(m.chat):
        return
    gs = await groups.get_gs(m.chat.id)
    await m.answer(fmt("📜 <b>Group rules</b>\n\n") + (esc(gs["rules"]) if gs["rules"] else fmt("No rules set yet.")))


@router.message(Command("setrules"))
async def cmd_setrules(m: Message, bot):
    if not await _gate(m, bot, "welcome"):
        return
    text = (m.reply_to_message.text if m.reply_to_message and m.reply_to_message.text else " ".join(cmd_args(m.text))).strip()
    if not text:
        return await m.answer(fmt("Usage: /setrules [text] (or reply to a message)"))
    await groups.patch_gs(m.chat.id, {"rules": text[:3000]})
    await mod.log_action(m.chat.id, m.from_user.id, None, "setrules")
    await m.answer(fmt("✅ Rules saved."))


@router.message(Command("admins"))
async def cmd_admins(m: Message, bot):
    if not is_group(m.chat):
        return
    admins = [a for a in await bot.get_chat_administrators(m.chat.id) if not a.user.is_bot]
    await m.answer(fmt("👮 <b>Group admins</b>\n\n") + "\n".join(
        f"{'👑' if a.status == 'creator' else '🛡️'} {mention(a.user.id, a.user.first_name)}" for a in admins))


@router.message(Command("logs"))
async def cmd_logs(m: Message, bot):
    from ..config import get_config
    if not is_group(m.chat):
        if m.from_user.id == get_config().owner_id:
            from .owner_h import system_logs
            return await m.answer(await system_logs())
        return
    if not await _gate(m, bot, "ban"):
        return
    q = col("moderation_logs").where("group_id", "==", m.chat.id).order_by("created_at", direction="DESCENDING").limit(15)
    rows = [d.to_dict() async for d in q.stream()]
    if not rows:
        return await m.answer(fmt("📒 No moderation logs yet."))
    names = await get_names([x for r in rows for x in (r["actor_id"], r.get("target_id")) if x])
    lines = [f"{r['created_at'].strftime('%d %b %H:%M')} · {esc(r['action'])} · {mention(r['actor_id'], names[r['actor_id']])}"
             + (f" → {mention(r['target_id'], names[r['target_id']])}" if r.get("target_id") else "") for r in rows]
    await m.answer(fmt("📒 <b>Moderation logs</b>\n\n") + "\n".join(lines))


@router.message(Command("addmod"))
async def cmd_addmod(m: Message, bot):
    # Only real Telegram admins may grant moderator rights (mods cannot promote mods).
    if not is_group(m.chat) or not await mod.is_chat_admin(bot, m.chat.id, m.from_user.id):
        return await m.answer(fmt("🚫 Only group admins can add moderators."))
    t, rest = await resolve_target(m, cmd_args(m.text))
    if not t:
        return await m.answer(fmt("Usage: reply with /addmod [ban,mute,warn,purge,filter,lock,welcome]"))
    perms = [p for p in (rest[0].lower().split(",") if rest else ["mute", "warn"]) if p in mod.MOD_PERMS]
    await col("group_admins").document(f"{m.chat.id}_{t.id}").set(
        {"group_id": m.chat.id, "user_id": t.id, "perms": perms, "added_by": m.from_user.id, "added_at": now()})
    await mod.log_action(m.chat.id, m.from_user.id, t.id, "addmod", ",".join(perms))
    await m.answer(fmt("✅ {t} is now a moderator ({p}).", t=mention(t.id, t.name), p=", ".join(perms) or "no permissions"))


@router.message(Command("delmod"))
async def cmd_delmod(m: Message, bot):
    if not is_group(m.chat) or not await mod.is_chat_admin(bot, m.chat.id, m.from_user.id):
        return await m.answer(fmt("🚫 Only group admins can remove moderators."))
    t, _ = await resolve_target(m, cmd_args(m.text))
    if t:
        await col("group_admins").document(f"{m.chat.id}_{t.id}").delete()
        await mod.log_action(m.chat.id, m.from_user.id, t.id, "delmod")
        await m.answer(fmt("✅ {t} is no longer a moderator.", t=mention(t.id, t.name)))


# ---------------------------------------------------------------- settings panel callbacks
async def _admin_cb(q: CallbackQuery, bot, uid: int) -> bool:
    if q.from_user.id != uid:
        await q.answer(fmt("🌸 This panel belongs to someone else."), show_alert=True)
        return False
    if not is_group(q.message.chat) or not await mod.can(bot, q.message.chat.id, q.from_user.id, "welcome"):
        await q.answer(fmt("🚫 Admins only."), show_alert=True)
        return False
    return True


@router.callback_query(F.data.startswith("gs:"))
async def cb_gs(q: CallbackQuery, bot):
    _, action, uid = q.data.split(":")
    if not await _admin_cb(q, bot, int(uid)):
        return
    gid = q.message.chat.id
    gs = await groups.get_gs(gid, fresh=True)
    if action == "antispam":
        await groups.patch_gs(gid, {"antispam": {"enabled": not gs["antispam"]["enabled"]}})
    elif action == "antilink":
        await groups.patch_gs(gid, {"antilink": {"enabled": not gs["antilink"]["enabled"]}})
    elif action == "welcome":
        from ..services.welcome import get_cfg, patch_cfg
        await patch_cfg(gid, enabled=not (await get_cfg(gid))["enabled"])
    elif action == "goodbye":
        from ..services.welcome import get_cfg, patch_cfg
        await patch_cfg(gid, goodbye_enabled=not (await get_cfg(gid))["goodbye_enabled"])
    elif action == "quiz":
        if gs["quiz"]["enabled"]:
            await quiz.disable(gid)
        else:
            await quiz.enable(gid)
    elif action == "quizset":
        return await show(q, *(await quiz_panel(gid, int(uid))))
    await mod.log_action(gid, q.from_user.id, None, f"settings:{action}")
    await show(q, *(await settings_panel(Ctx(bot, q.from_user, q.message.chat))))


async def quiz_panel(gid: int, uid: int):
    c = await quiz.effective(gid)
    sched = fmt("fixed {t}", t=", ".join(c["fixed_times"])) if c["fixed_times"] else fmt("every {m} min", m=c["interval_min"])
    text = fmt("🧠 <b>DIMAAG KI GHANTI settings</b>\n\n▶️ Status: {s}\n🕒 Schedule: {sc}\n⏳ Answer window: {d} min\n📊 Difficulty: {df}\n"
               "💴 Reward: {r} + first-correct bonus {b}\n\nCommands: /quizinterval 30m · /quizduration 15m · /quizdifficulty easy|medium|hard|mixed · "
               "/quizreward N · /quizbonus N · /quiztime 09:00 18:30",
               s="ON" if c["enabled"] else "OFF", sc=sched, d=c["duration_min"], df=c["difficulty"], r=c["reward"], b=c["bonus"])
    rows = [[btn("🔛 Toggle", f"qs:toggle:{uid}", style="primary"), btn("📊 Difficulty", f"qs:diff:{uid}")],
            [btn("⏱️ 15m", f"qs:i15:{uid}"), btn("⏱️ 30m", f"qs:i30:{uid}"), btn("⏱️ 60m", f"qs:i60:{uid}"), btn("⏱️ 2h", f"qs:i120:{uid}")],
            [btn("🔙 Back", f"gs:refresh:{uid}")]]
    return text, kb(*rows)


@router.callback_query(F.data.startswith("qs:"))
async def cb_qs(q: CallbackQuery, bot):
    _, action, uid = q.data.split(":")
    if not await _admin_cb(q, bot, int(uid)):
        return
    gid = q.message.chat.id
    c = await quiz.effective(gid)
    if action == "toggle":
        await (quiz.disable(gid) if c["enabled"] else quiz.enable(gid))
    elif action == "diff":
        order = ["mixed", "easy", "medium", "hard"]
        await quiz.update_config(gid, difficulty=order[(order.index(c["difficulty"]) + 1) % 4] if c["difficulty"] in order else "mixed")
    elif action.startswith("i"):
        await quiz.update_config(gid, interval_min=int(action[1:]), fixed_times=[])
    await show(q, *(await quiz_panel(gid, int(uid))))


# ---------------------------------------------------------------- quiz admin commands
async def _qgate(m: Message, bot) -> bool:
    return await _gate(m, bot, "lock")


@router.message(Command("quizsettings"))
async def cmd_quizsettings(m: Message, bot):
    if await _qgate(m, bot):
        text, markup = await quiz_panel(m.chat.id, m.from_user.id)
        await m.answer(text, reply_markup=markup)


@router.message(Command("quizon"))
async def cmd_quizon(m: Message, bot):
    if await _qgate(m, bot):
        await quiz.enable(m.chat.id)
        await mod.log_action(m.chat.id, m.from_user.id, None, "quizon")
        await m.answer(fmt("🧠 DIMAAG KI GHANTI is ON! First question coming up..."))


@router.message(Command("quizoff"))
async def cmd_quizoff(m: Message, bot):
    if await _qgate(m, bot):
        await quiz.disable(m.chat.id)
        await mod.log_action(m.chat.id, m.from_user.id, None, "quizoff")
        await m.answer(fmt("🧠 Automatic quizzes are OFF."))


@router.message(Command("quizinterval"))
async def cmd_quizinterval(m: Message, bot):
    if not await _qgate(m, bot):
        return
    a = cmd_args(m.text)
    mins = quiz.parse_duration(a[0]) if a else None
    if not mins or not (5 <= mins <= 1440):
        return await m.answer(fmt("Usage: /quizinterval 30m (between 5m and 24h)"))
    await quiz.update_config(m.chat.id, interval_min=mins, fixed_times=[])
    await m.answer(fmt("✅ Interval set to {m} min.", m=mins))


@router.message(Command("quizduration"))
async def cmd_quizduration(m: Message, bot):
    if not await _qgate(m, bot):
        return
    a = cmd_args(m.text)
    mins = quiz.parse_duration(a[0]) if a else None
    if not mins or not (5 <= mins <= 60):
        return await m.answer(fmt("Usage: /quizduration 15m (between 5m and 60m)"))
    await quiz.update_config(m.chat.id, duration_min=mins)
    await m.answer(fmt("✅ Answer window set to {m} min.", m=mins))


@router.message(Command("quizdifficulty"))
async def cmd_quizdiff(m: Message, bot):
    if not await _qgate(m, bot):
        return
    a = cmd_args(m.text)
    if not a or a[0].lower() not in ("easy", "medium", "hard", "mixed"):
        return await m.answer(fmt("Usage: /quizdifficulty easy|medium|hard|mixed"))
    await quiz.update_config(m.chat.id, difficulty=a[0].lower())
    await m.answer(fmt("✅ Difficulty: {d}", d=a[0].lower()))


async def _set_amount(m: Message, bot, field: str, cap_key: str):
    if not await _qgate(m, bot):
        return
    from ..services.settings import get_settings
    s, a = await get_settings(), cmd_args(m.text)
    cap = int(s[cap_key])
    if not a or not a[0].isdigit() or not (0 <= int(a[0]) <= cap):
        return await m.answer(fmt("Usage: /quiz{f} [0-{c}] (cap set by the bot owner)", f=field, c=cap))
    await quiz.update_config(m.chat.id, **{field: int(a[0])})
    await m.answer(fmt("✅ Quiz {f} set to {v} Yen.", f=field, v=a[0]))


@router.message(Command("quizreward"))
async def cmd_quizreward(m: Message, bot):
    await _set_amount(m, bot, "reward", "quiz_reward_max")


@router.message(Command("quizbonus"))
async def cmd_quizbonus(m: Message, bot):
    await _set_amount(m, bot, "bonus", "quiz_bonus_max")


@router.message(Command("quiztime"))
async def cmd_quiztime(m: Message, bot):
    if not await _qgate(m, bot):
        return
    a = cmd_args(m.text)
    c = await quiz.effective(m.chat.id)
    if not a:
        nxt = quiz.next_run(c, now())
        return await m.answer(fmt("🕒 Next question: {t} UTC\nMode: {mo}\nGroup timezone offset: {o} min\n"
                                  "Fixed times: /quiztime 09:00 18:30 · timezone: /quiztime tz +05:30 · back to interval: /quiztime off",
                                  t=nxt.strftime("%d %b %H:%M"), mo="fixed times" if c["fixed_times"] else "interval", o=c["tz_offset_min"]))
    if a[0].lower() == "off":
        await quiz.update_config(m.chat.id, fixed_times=[])
        return await m.answer(fmt("✅ Back to interval mode."))
    if a[0].lower() == "tz" and len(a) > 1:
        try:
            sign = -1 if a[1].startswith("-") else 1
            hh, _, mm = a[1].lstrip("+-").partition(":")
            off = sign * (int(hh) * 60 + int(mm or 0))
            assert -720 <= off <= 840
        except (ValueError, AssertionError):
            return await m.answer(fmt("Usage: /quiztime tz +05:30"))
        await quiz.update_config(m.chat.id, tz_offset_min=off)
        return await m.answer(fmt("✅ Timezone offset set to {o} min from UTC.", o=off))
    times = []
    for tok in a[:12]:
        try:
            h, mi = map(int, tok.split(":"))
            assert 0 <= h < 24 and 0 <= mi < 60
        except (ValueError, AssertionError):
            return await m.answer(fmt("❌ Bad time {t}. Use HH:MM (24h).", t=esc(tok)))
        times.append(f"{h:02d}:{mi:02d}")
    await quiz.update_config(m.chat.id, fixed_times=sorted(set(times)))
    await m.answer(fmt("✅ Daily fixed times: {t} (offset {o} min from UTC).", t=", ".join(sorted(set(times))), o=c["tz_offset_min"]))
