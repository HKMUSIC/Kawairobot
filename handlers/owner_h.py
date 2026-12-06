"""Owner dashboard + owner-only commands. Identity = OWNER_TELEGRAM_ID only (never a username)."""
from __future__ import annotations

import asyncio
import gzip
import json
import logging
import platform
import time
from datetime import datetime

from aiogram import F, Bot, Router
from aiogram.exceptions import TelegramAPIError, TelegramRetryAfter
from aiogram.filters import BaseFilter, Command
from aiogram.types import BufferedInputFile, CallbackQuery, Message

from ..config import get_config
from ..db import col, db, now
from ..services import wallet
from ..services.settings import get_settings, set_setting
from ..ui import btn, esc, fmt, kb, mention, n, show
from .common import cmd_args, resolve_target

log = logging.getLogger(__name__)
router = Router(name="owner")
START = time.time()


class IsOwner(BaseFilter):
    async def __call__(self, event) -> bool:
        u = getattr(event, "from_user", None)
        return bool(u and u.id == get_config().owner_id)


router.message.filter(IsOwner())
router.callback_query.filter(IsOwner())

SECTIONS = [
    ("overview", "📊 Overview"), ("users", "👥 Users"), ("groups", "🏘️ Groups"), ("economy", "💴 Yen economy"),
    ("arcade", "🎮 Arcade config"), ("survival", "⚔️ Survival config"), ("robbery", "🏴‍☠️ Robbery config"),
    ("prices", "🛡️ Shield & revive"), ("quizcfg", "🧠 Quiz config"), ("lbcfg", "🏆 Leaderboards"),
    ("welcomecfg", "👋 Welcome defaults"), ("perms", "👮 Admin/mod perms"), ("bcast", "📣 Broadcast"),
    ("modlogs", "📒 Moderation logs"), ("txlogs", "🧾 Transaction logs"), ("health", "🩺 System health"),
    ("dbhealth", "🗄️ Database health"), ("maint", "🛠️ Maintenance"), ("backup", "💾 Backup/restore"),
]


def _kv(s: dict, keys: list[str]) -> str:
    return "\n".join(f"• <code>{k}</code> = {esc(s[k])}" for k in keys)


async def _count(name: str) -> int:
    try:
        r = await col(name).count().get()
        return int(r[0][0].value)
    except Exception:
        return -1


async def section(name: str) -> str:
    s = await get_settings()
    if name == "overview":
        stats = (await col("owner_settings").document("economy_stats").get()).to_dict() or {}
        try:
            r = await col("wallets").sum("balance").get()
            circ = int(r[0][0].value or 0)
        except Exception:
            circ = -1
        return fmt("📊 <b>Overview</b>\n\n👥 Users: {u}\n🏘️ Groups: {g}\n💴 Yen in circulation: {c}\n🔥 Yen removed by robbery tax: {t}\n🧾 Ledger rows: {l}\n🛠️ Maintenance: {m}",
                   u=await _count("users"), g=await _count("groups"), c=n(circ), t=n(stats.get("tax_burned", 0)),
                   l=await _count("wallet_transactions"), m="ON" if s["maintenance"] else "OFF")
    if name == "users":
        rows = [d async for d in col("users").order_by("created_at", direction="DESCENDING").limit(15).stream()]
        lines = [f"{mention(int(d.id), d.to_dict().get('first_name'))} <code>{d.id}</code>" for d in rows]
        return fmt("👥 <b>Users</b> (total {t}) - newest:\n\n", t=await _count("users")) + "\n".join(lines)
    if name == "groups":
        rows = [d.to_dict() async for d in col("groups").order_by("score", direction="DESCENDING").limit(15).stream()]
        return fmt("🏘️ <b>Groups</b> (total {t})\n\n", t=await _count("groups")) + "\n".join(
            f"• {esc(r.get('title'))} <code>{r.get('group_id')}</code> · {n(r.get('score', 0))} pts" for r in rows)
    if name == "economy":
        return fmt("💴 <b>Yen economy</b>\n\n") + _kv(s, ["welcome_bonus", "daily_min", "daily_max", "weekly_min", "weekly_max", "work_cooldown", "work_daily_limit", "explore_cooldown", "explore_daily_limit", "game_reward_cap_daily"]) + \
            fmt("\n\nEdit: /setdaily /setweekly /setwelcome_bonus /setwork /setcooldown /setreward")
    if name == "arcade":
        return fmt("🎮 <b>Arcade rewards</b>\n\n") + _kv(s, [k for k in s if k.startswith("reward_")]) + fmt("\n\nEdit: /setreward name amount")
    if name == "survival":
        return fmt("⚔️ <b>Survival</b>\n\n") + _kv(s, ["kill_cooldown", "revive_self", "revive_friend", "shield_1d", "shield_2d", "bounty_min"])
    if name == "robbery":
        return fmt("🏴‍☠️ <b>Robbery</b>\n\n") + _kv(s, [k for k in s if k.startswith("rob_")]) + fmt("\n\nEdit: /settax 1.2 · /setrob key value · /setcooldown rob 600")
    if name == "prices":
        return fmt("🛡️ <b>Prices</b>\n\n") + _kv(s, ["shield_1d", "shield_2d", "revive_self", "revive_friend"]) + fmt("\n\n/setshield 1d 5000 · /setrevive self 3000")
    if name == "quizcfg":
        return fmt("🧠 <b>Quiz defaults</b>\n\n") + _kv(s, [k for k in s if k.startswith("quiz_")] + ["manual_quiz_seconds", "reward_quiz_manual"]) + \
            fmt("\n\n/setquizreward /setquizbonus /setdefaultquiz interval|duration|difficulty value")
    if name == "lbcfg":
        from ..services.stats import season_key, week_key
        return fmt("🏆 <b>Leaderboards</b>\n\nSeason key: {s} (monthly, Yen is never reset)\nWar week: {w}\nGroup rank = meaningful game activity only.", s=season_key(), w=week_key())
    if name == "welcomecfg":
        from ..services.welcome import DEFAULT_GOODBYE, DEFAULT_WELCOME
        return fmt("👋 <b>Welcome defaults</b>\n\n") + esc(DEFAULT_WELCOME) + "\n\n" + esc(DEFAULT_GOODBYE)
    if name == "perms":
        return fmt("👮 <b>Permissions</b>\n\nModerators registered: {m}\nTelegram admins are verified live on every action; mods get only the perms admins grant (/addmod).", m=await _count("group_admins"))
    if name == "bcast":
        return fmt("📣 <b>Broadcast</b>\n\nReply to any message with /broadcast users | groups | all. You'll get a confirmation button first.")
    if name == "modlogs":
        rows = [d.to_dict() async for d in col("moderation_logs").order_by("created_at", direction="DESCENDING").limit(10).stream()]
        return fmt("📒 <b>Latest moderation logs</b>\n\n") + "\n".join(f"{r['created_at']:%d %b %H:%M} · {esc(r['action'])} · grp <code>{r['group_id']}</code>" for r in rows)
    if name == "txlogs":
        rows = [d.to_dict() async for d in col("wallet_transactions").order_by("created_at", direction="DESCENDING").limit(10).stream()]
        return fmt("🧾 <b>Latest transactions</b>\n\n") + "\n".join(f"{r['created_at']:%d %b %H:%M} · <code>{r['user_id']}</code> · {r['delta']:+,} · {esc(r['kind'])}" for r in rows)
    if name == "health":
        pend = await _count("scheduled_jobs")
        return fmt("🩺 <b>System health</b>\n\nUptime: {u}s\nPython: {p}\nScheduled jobs queued: {j}", u=int(time.time() - START), p=platform.python_version(), j=pend)
    if name == "dbhealth":
        t0 = time.perf_counter()
        await col("owner_settings").document("global").get()
        ms = int((time.perf_counter() - t0) * 1000)
        return fmt("🗄️ <b>Database health</b>\n\nFirestore read latency: {ms} ms\nUsers: {u} · Wallets: {w} · Groups: {g} · Quiz sessions: {q}",
                   ms=ms, u=await _count("users"), w=await _count("wallets"), g=await _count("groups"), q=await _count("quiz_sessions"))
    if name == "maint":
        return fmt("🛠️ <b>Maintenance</b>: {s}\nWhen ON, only you can use the bot.", s="ON" if s["maintenance"] else "OFF")
    return fmt("💾 <b>Backup / restore</b>\n\n/backup sends a gzip JSON-lines export of core collections to this chat (Telegram storage - no Firebase Storage).\nRestore with scripts/restore_backup.py.")


def dash_kb():
    rows = [[btn(t, f"ow:{k}") for k, t in SECTIONS[i:i + 2]] for i in range(0, len(SECTIONS), 2)]
    return kb(*rows)


@router.message(Command("owner"))
async def cmd_owner(m: Message):
    await m.answer(fmt("👑 <b>Owner dashboard</b>"), reply_markup=dash_kb())


@router.callback_query(F.data.startswith("ow:"))
async def cb_owner(q: CallbackQuery):
    name = q.data.split(":")[1]
    extra = []
    if name == "maint":
        extra = [btn("🔁 Toggle maintenance", "owt:maint", style="danger")]
    if name == "backup":
        extra = [btn("💾 Run backup now", "owt:backup", style="primary")]
    await show(q, await section(name), kb(extra, [btn("🔙 Dashboard", "ow:overview"), btn("📋 Sections", "owt:menu")]))


@router.callback_query(F.data.startswith("owt:"))
async def cb_owner_tools(q: CallbackQuery, bot: Bot):
    act = q.data.split(":")[1]
    if act == "menu":
        return await show(q, fmt("👑 <b>Owner dashboard</b>"), dash_kb())
    if act == "maint":
        s = await get_settings()
        await set_setting("maintenance", not s["maintenance"], q.from_user.id)
        return await show(q, await section("maint"), kb([btn("🔁 Toggle maintenance", "owt:maint", style="danger")], [btn("📋 Sections", "owt:menu")]))
    if act == "backup":
        await q.answer(fmt("Working..."))
        await do_backup(bot, q.message.chat.id)


async def system_logs() -> str:
    rows = [d.to_dict() async for d in col("scheduled_jobs").where("status", "==", "failed").limit(10).stream()]
    return fmt("🧾 <b>System log</b>\n\nFailed jobs: {n}\n", n=len(rows)) + "\n".join(f"• {esc(r['kind'])} {r.get('failed_at')}" for r in rows) + \
        fmt("\n\nFull logs are on the host (LOG_LEVEL env). Moderation logs: /logs in a group.")


# ---------------------------------------------------------------- config setters
def _int(v: str) -> int:
    x = int(v.replace(",", ""))
    if x < 0:
        raise ValueError
    return x


ALIASES = {
    "setshield": {"1d": "shield_1d", "2d": "shield_2d"},
    "setrevive": {"self": "revive_self", "friend": "revive_friend"},
    "setcooldown": {"rob": "rob_cooldown", "kill": "kill_cooldown", "work": "work_cooldown", "explore": "explore_cooldown", "robpair": "rob_pair_cooldown"},
    "setwork": {"cooldown": "work_cooldown", "limit": "work_daily_limit"},
    "setrob": {"cooldown": "rob_cooldown", "limit": "rob_daily_limit", "max": "rob_max_amount", "minvictim": "rob_min_victim_balance",
               "chance": "rob_success_chance", "pair": "rob_pair_cooldown", "victimlimit": "rob_victim_daily_limit"},
    "setdefaultquiz": {"interval": "quiz_default_interval_min", "duration": "quiz_default_duration_min", "difficulty": "quiz_default_difficulty",
                       "rewardmax": "quiz_reward_max", "bonusmax": "quiz_bonus_max"},
    "setexplore": {"cooldown": "explore_cooldown", "limit": "explore_daily_limit"},
}


@router.message(Command(*ALIASES, "setdaily", "setweekly", "setwelcome_bonus", "settax", "setreward", "setquizreward", "setquizbonus"))
async def cmd_set(m: Message, bot: Bot):
    cmd = (m.text or "").split()[0][1:].split("@")[0].lower()
    a = cmd_args(m.text)
    s = await get_settings()
    try:
        if cmd in ("setdaily", "setweekly"):
            base = cmd[3:]
            lo, hi = _int(a[0]), _int(a[1])
            assert lo <= hi
            await set_setting(f"{base}_min", lo, m.from_user.id)
            await set_setting(f"{base}_max", hi, m.from_user.id)
            return await m.answer(fmt("✅ {b} reward range: {lo}-{hi} Yen", b=base, lo=n(lo), hi=n(hi)))
        if cmd == "setwelcome_bonus":
            await set_setting("welcome_bonus", _int(a[0]), m.from_user.id)
            return await m.answer(fmt("✅ First-start bonus: {v} Yen", v=n(_int(a[0]))))
        if cmd == "settax":
            rate = float(a[0].rstrip("%")) / 100 if (a[0].endswith("%") or float(a[0]) >= 1) else float(a[0])
            assert 0 <= rate <= 0.5
            await set_setting("rob_tax", rate, m.from_user.id)
            return await m.answer(fmt("✅ Robbery tax: {r}%", r=f"{rate * 100:g}"))
        if cmd in ("setquizreward", "setquizbonus"):
            key = "quiz_default_reward" if cmd == "setquizreward" else "quiz_default_bonus"
            await set_setting(key, _int(a[0]), m.from_user.id)
            return await m.answer(fmt("✅ {k} = {v}", k=key, v=_int(a[0])))
        if cmd == "setreward":
            name, val = a[0].lower(), _int(a[1])
            if name.startswith(("mission:", "achievement:")):
                kind, _, rid = name.partition(":")
                lst = list(s["missions" if kind == "mission" else "achievements"])
                item = next(x for x in lst if x["id"] == rid)
                item["reward"] = val
                await set_setting("missions" if kind == "mission" else "achievements", lst, m.from_user.id)
            else:
                key = name if name.startswith("reward_") else f"reward_{name}"
                if key not in s:
                    raise KeyError
                await set_setting(key, val, m.from_user.id)
            return await m.answer(fmt("✅ {n} reward = {v} Yen", n=esc(name), v=n(val)))
        amap = ALIASES[cmd]
        k = a[0].lower()
        if k not in amap:
            raise KeyError
        raw = a[1]
        val = raw.lower() if amap[k].endswith("difficulty") else (float(raw) if amap[k] == "rob_success_chance" else _int(raw))
        if amap[k] == "rob_success_chance":
            assert 0 < val <= 1
        if amap[k].endswith("difficulty"):
            assert val in ("easy", "medium", "hard", "mixed")
        await set_setting(amap[k], val, m.from_user.id)
        await m.answer(fmt("✅ {k} = {v}", k=amap[k], v=val))
    except (IndexError, ValueError, AssertionError, KeyError, StopIteration):
        usage = {"setdaily": "/setdaily min max", "setweekly": "/setweekly min max", "setwelcome_bonus": "/setwelcome_bonus 5000",
                 "settax": "/settax 1.2 (percent)", "setreward": "/setreward rps_win 150 · /setreward mission:explore_3 600",
                 "setquizreward": "/setquizreward 500", "setquizbonus": "/setquizbonus 250"}.get(cmd, f"/{cmd} " + "|".join(ALIASES.get(cmd, {})) + " value")
        await m.answer(fmt("❌ Usage: {u}", u=esc(usage)))


@router.message(Command("maintenance"))
async def cmd_maint(m: Message):
    a = cmd_args(m.text)
    if not a or a[0].lower() not in ("on", "off"):
        return await m.answer(fmt("Usage: /maintenance on|off"))
    await set_setting("maintenance", a[0].lower() == "on", m.from_user.id)
    await m.answer(fmt("🛠️ Maintenance {s}.", s=a[0].lower()))


@router.message(Command("adjust"))
async def cmd_adjust(m: Message):
    """/adjust <user_id> <+/-amount> <reason...> - recorded in the ledger with before/after balances."""
    a = cmd_args(m.text)
    try:
        uid, amount, reason = int(a[0]), int(a[1].replace(",", "")), " ".join(a[2:]).strip()
        assert reason and amount != 0
    except (IndexError, ValueError, AssertionError):
        return await m.answer(fmt("Usage: /adjust user_id +5000 reason text (user ID, amount, reason are all required)"))
    if not await wallet.get_user_doc(uid):
        return await m.answer(fmt("❌ Unknown user ID."))
    try:
        old, new = await wallet.adjust(m.from_user.id, uid, amount, reason)
    except wallet.InsufficientFunds:
        return await m.answer(fmt("❌ That would make the balance negative."))
    await m.answer(fmt("✅ Adjusted <code>{u}</code>: {o} → {nw} Yen\n📝 {r}", u=uid, o=n(old), nw=n(new), r=esc(reason)))


@router.message(Command("stats"))
async def cmd_stats(m: Message):
    await m.answer(await section("overview"))


@router.message(Command("users"))
async def cmd_users(m: Message):
    await m.answer(await section("users"))


@router.message(Command("groups"))
async def cmd_groups(m: Message):
    await m.answer(await section("groups"))


# ---------------------------------------------------------------- broadcast
PENDING: dict[int, tuple[int, int, str]] = {}


@router.message(Command("broadcast"))
async def cmd_broadcast(m: Message):
    a = cmd_args(m.text)
    if not m.reply_to_message or not a or a[0].lower() not in ("users", "groups", "all"):
        return await m.answer(fmt("Reply to the message you want to send with /broadcast users|groups|all"))
    PENDING[m.from_user.id] = (m.chat.id, m.reply_to_message.message_id, a[0].lower())
    await m.answer(fmt("📣 Send this to <b>{t}</b>?", t=a[0].lower()), reply_markup=kb(
        [btn("✅ Send", "bc:go", style="success"), btn("✖️ Cancel", "bc:no", style="danger")]))


@router.callback_query(F.data.startswith("bc:"))
async def cb_bc(q: CallbackQuery, bot: Bot):
    job = PENDING.pop(q.from_user.id, None)
    if q.data.endswith("no") or not job:
        return await show(q, fmt("Cancelled."))
    await show(q, fmt("📣 Broadcasting..."))
    chat, mid, mode = job
    targets: list[int] = []
    if mode in ("users", "all"):
        targets += [int(d.id) async for d in col("users").select([]).stream()]
    if mode in ("groups", "all"):
        targets += [int(d.id) async for d in col("groups").where("active", "==", True).select([]).stream()]
    ok = fail = 0
    for t in targets:
        try:
            await bot.copy_message(t, chat, mid)
            ok += 1
        except TelegramRetryAfter as e:
            await asyncio.sleep(e.retry_after)
        except TelegramAPIError:
            fail += 1
        await asyncio.sleep(0.05)
    await bot.send_message(chat, fmt("📣 Broadcast done. Delivered: {o} · Failed: {f}", o=ok, f=fail))


# ---------------------------------------------------------------- backup (Telegram-hosted file, no Firebase Storage)
BACKUP_COLLECTIONS = ["users", "wallets", "groups", "group_settings", "group_admins", "owner_settings", "welcome_configs",
                      "survival_status", "shields", "bounties", "user_group_stats", "user_achievements", "user_inventory",
                      "quiz_questions", "warnings"]


def _default(o):
    return o.isoformat() if isinstance(o, datetime) else str(o)


async def do_backup(bot: Bot, chat_id: int) -> None:
    import io
    buf = io.BytesIO()
    total = 0
    with gzip.GzipFile(fileobj=buf, mode="wb") as gz:
        for name in BACKUP_COLLECTIONS:
            async for d in col(name).stream():
                gz.write((json.dumps({"c": name, "id": d.id, "d": d.to_dict()}, default=_default) + "\n").encode())
                total += 1
        async for d in col("wallet_transactions").order_by("created_at", direction="DESCENDING").limit(50000).stream():
            gz.write((json.dumps({"c": "wallet_transactions", "id": d.id, "d": d.to_dict()}, default=_default) + "\n").encode())
            total += 1
    data = buf.getvalue()
    if len(data) > 49 * 1024 * 1024:
        return await bot.send_message(chat_id, fmt("❌ Backup is larger than Telegram's 50MB bot limit. Use a Firestore managed export (gcloud) instead."))
    fn = f"kawaii-backup-{now():%Y%m%d-%H%M}.jsonl.gz"
    await bot.send_document(chat_id, BufferedInputFile(data, fn), caption=fmt("💾 Backup: {n} documents", n=total))


@router.message(Command("backup"))
async def cmd_backup(m: Message, bot: Bot):
    await m.answer(fmt("💾 Exporting..."))
    await do_backup(bot, m.chat.id)
