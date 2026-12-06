"""Group survival game: kill / revive / shield. Status is per group; wallet + shields are global."""
from __future__ import annotations

from datetime import timedelta

from aiogram.types import User

from ..db import Increment, col, db, now, transactional
from ..ui import fmt, fmt_dur, mention, n
from .cooldown import use_action
from .settings import get_settings
from .stats import ach_text, track
from .wallet import InsufficientFunds, Rejected, get_names, read_balance, stage


def sref(gid: int, uid: int):
    return col("survival_status").document(f"{gid}_{uid}")


def shref(uid: int):
    return col("shields").document(str(uid))


async def is_alive(gid: int, uid: int) -> bool:
    s = await sref(gid, uid).get()
    return True if not s.exists else bool(s.to_dict().get("alive", True))


async def shield_left(uid: int):
    s = await shref(uid).get()
    if s.exists:
        left = s.to_dict()["expires_at"] - now()
        if left.total_seconds() > 0:
            return left
    return None


# ------------------------------------------------------------------ kill
@transactional
async def _kill_tx(tx, gid, killer, victim):
    t = now()
    ks = await sref(gid, killer).get(transaction=tx)
    vs = await sref(gid, victim).get(transaction=tx)
    sh = await shref(victim).get(transaction=tx)
    if ks.exists and not ks.to_dict().get("alive", True):
        raise Rejected("killer_dead")
    if vs.exists and not vs.to_dict().get("alive", True):
        raise Rejected("victim_dead")
    if sh.exists and sh.to_dict()["expires_at"] > t:
        raise Rejected("shield")
    tx.set(sref(gid, killer), {"group_id": gid, "user_id": killer, "alive": True, "kills": Increment(1),
                               "last_kill_at": t}, merge=True)
    tx.set(sref(gid, victim), {"group_id": gid, "user_id": victim, "alive": False, "deaths": Increment(1),
                               "killed_by": killer, "died_at": t}, merge=True)
    tx.set(col("game_results").document(), {"type": "kill", "group_id": gid, "actor_id": killer,
                                            "target_id": victim, "created_at": t})


async def do_kill(user: User, gid: int, target_id: int | None, target_is_bot: bool = False) -> str:
    from . import economy
    if gid >= 0:
        return fmt("⚔️ The survival game is played inside groups!")
    if not target_id:
        return fmt("⚔️ Reply to a player or use <code>/kill @username</code>.")
    if target_is_bot:
        return fmt("🤖 Bots can't be killed.")
    if target_id == user.id:
        return fmt("🙈 You can't kill yourself!")
    if not await is_alive(gid, user.id):
        return fmt("💀 Eliminated players can't kill. Get revived first!")
    if not await is_alive(gid, target_id):
        return fmt("💀 That player is already eliminated.")
    if await shield_left(target_id):
        return fmt("🛡️ That player is protected by a shield!")
    s = await get_settings()
    ok, _, left = await use_action(f"u{user.id}_kill", int(s["kill_cooldown"]))
    if not ok:
        return fmt("😮‍💨 You need to catch your breath.\n⏳ Try again in {t}", t=fmt_dur(left))
    try:
        await _kill_tx(db().transaction(), gid, user.id, target_id)
    except Rejected as e:
        return fmt({"killer_dead": "💀 You were eliminated just now!", "victim_dead": "💀 Already eliminated.",
                    "shield": "🛡️ The target just raised a shield!"}.get(e.code, "❌ Failed."))
    bounty = await economy.claim_bounties(user.id, target_id)
    ach = await track(user.id, "kill", gid)
    names = await get_names([user.id, target_id])
    txt = fmt("💀 {k} eliminated {v}!", k=mention(user.id, names[user.id]), v=mention(target_id, names[target_id]))
    if bounty:
        txt += fmt("\n🎯 Bounty claimed: +{b} Yen!", b=n(bounty))
    return txt + ach_text(ach)


# ------------------------------------------------------------------ revive
@transactional
async def _revive_tx(tx, gid, payer, target, fee):
    vs = await sref(gid, target).get(transaction=tx)
    if not vs.exists or vs.to_dict().get("alive", True):
        raise Rejected("not_dead")
    bal = await read_balance(tx, payer)
    t = now()
    stage(tx, payer, bal, -fee, "revive_fee", group_id=gid, counterparty=target, meta={"revived": target})
    tx.set(sref(gid, target), {"alive": True, "revives": Increment(1), "revived_at": t, "revived_by": payer}, merge=True)
    tx.set(col("game_results").document(), {"type": "revive", "group_id": gid, "payer_id": payer, "target_id": target,
                                            "fee": fee, "self": payer == target, "created_at": t})


async def do_revive(user: User, gid: int, target_id: int | None) -> str:
    if gid >= 0:
        return fmt("💫 Revival only works inside groups!")
    s = await get_settings()
    target_id = target_id or user.id
    selfie = target_id == user.id
    fee = int(s["revive_self"] if selfie else s["revive_friend"])
    if await is_alive(gid, target_id):
        return fmt("✨ That player is already alive!")
    try:
        await _revive_tx(db().transaction(), gid, user.id, target_id, fee)
    except InsufficientFunds:
        return fmt("💸 You need {f} Yen to revive.", f=n(fee))
    except Rejected:
        return fmt("✨ That player is already alive!")
    ach = await track(user.id, "revive", gid)
    names = await get_names([user.id, target_id])
    if selfie:
        return fmt("💫 {u} paid {f} Yen and revived themselves!", u=mention(user.id, names[user.id]), f=n(fee)) + ach_text(ach)
    return fmt("💞 {p} paid {f} Yen to revive {t}!", p=mention(user.id, names[user.id]), f=n(fee),
               t=mention(target_id, names[target_id])) + ach_text(ach)


# ------------------------------------------------------------------ shield
@transactional
async def _shield_tx(tx, uid, price, days, gid):
    sh = await shref(uid).get(transaction=tx)
    t = now()
    if sh.exists and sh.to_dict()["expires_at"] > t:
        raise Rejected("active", left=(sh.to_dict()["expires_at"] - t).total_seconds())
    bal = await read_balance(tx, uid)
    stage(tx, uid, bal, -price, "shield", group_id=gid, meta={"days": days})
    exp = t + timedelta(days=days)
    tx.set(shref(uid), {"user_id": uid, "expires_at": exp, "days": days, "bought_at": t})
    return exp


async def do_shield(user: User, arg: str | None, gid: int | None = None) -> str:
    s = await get_settings()
    arg = (arg or "").lower()
    if arg not in ("1d", "2d"):
        return fmt("🛡️ <b>Shield shop</b>\n\n/shield 1d — {a} Yen\n/shield 2d — {b} Yen\n\n"
                   "Protects against kills and robberies.", a=n(s["shield_1d"]), b=n(s["shield_2d"]))
    days = int(arg[0])
    price = int(s[f"shield_{arg}"])
    try:
        await _shield_tx(db().transaction(), user.id, price, days, gid)
    except Rejected as e:
        return fmt("🛡️ You already have an active shield!\n⏳ Remaining: {t}", t=fmt_dur(e.info["left"]))
    except InsufficientFunds:
        return fmt("💸 You need {p} Yen for this shield.", p=n(price))
    return fmt("🛡️ Shield activated for {d} day(s)! (-{p} Yen)", d=days, p=n(price))


# ------------------------------------------------------------------ status
async def status_text(gid: int, uid: int, name: str) -> str:
    snap = await sref(gid, uid).get()
    d = snap.to_dict() if snap.exists else {}
    alive = d.get("alive", True)
    sh = await shield_left(uid)
    return fmt("📋 <b>Survival status</b>\n\n👤 {u}\n❤️ Status: {st}\n🛡️ Shield: {sh}\n⚔️ Kills: {k}\n💀 Deaths: {dd}\n💫 Revivals: {r}",
               u=mention(uid, name), st="Alive" if alive else "Eliminated",
               sh=fmt_dur(sh.total_seconds()) if sh else "None", k=d.get("kills", 0), dd=d.get("deaths", 0),
               r=d.get("revives", 0))


async def survivors_text(gid: int) -> str:
    members = {int(d.to_dict()["user_id"]) async for d in
               col("user_group_stats").where("group_id", "==", gid).limit(300).stream()}
    dead = {int(d.to_dict()["user_id"]) async for d in
            col("survival_status").where("group_id", "==", gid).where("alive", "==", False).limit(300).stream()}
    alive = sorted(members - dead)
    if not alive:
        return fmt("🌸 <b>Survivors</b>\n\nNo known survivors yet.")
    names = await get_names(alive[:30])
    lines = ", ".join(mention(u, names[u]) for u in alive[:30])
    more = f"\n… +{len(alive) - 30}" if len(alive) > 30 else ""
    return fmt("🌸 <b>Survivors</b> ({a} alive / {d} eliminated)\n\n", a=len(alive), d=len(dead & members)) + lines + more
