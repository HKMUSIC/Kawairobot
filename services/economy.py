"""Yen economy: daily, weekly, work, explore, rob, bounty, inventory. Commands and buttons share these."""
from __future__ import annotations

import random
import uuid
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from aiogram.types import User

from ..db import Increment, col, db, now, transactional
from .. import animations as anim
from ..ui import fmt, fmt_dur, mention, n, esc
from . import survival
from .cooldown import peek_action, use_action
from .settings import get_settings
from .stats import ach_text, track, week_key
from .wallet import (AlreadyDone, InsufficientFunds, Rejected, get_names, get_wallet, lref, read_balance,
                     stage, uref, wref)


def calc_tax(stolen: int, rate: float) -> int:
    """Tax = stolen * rate, rounded to the nearest whole Yen (half up)."""
    return int((Decimal(stolen) * Decimal(str(rate))).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def rob_chance(base: float, amount: int, victim_balance: int) -> float:
    ratio = min(1.0, amount / max(1, victim_balance))
    return max(0.15, min(0.95, base - 0.3 * ratio))


# ---------------------------------------------------------------- daily / weekly
@transactional
async def _claim_tx(tx, uid, doc_ref, doc, amount, kind, txid):
    if (await doc_ref.get(transaction=tx)).exists:
        raise AlreadyDone()
    bal = await read_balance(tx, uid)
    tx.set(doc_ref, doc)
    return stage(tx, uid, bal, amount, kind, txid=txid)


async def do_daily(user: User) -> str:
    s, t = await get_settings(), now()
    day = t.strftime("%Y%m%d")
    amount = random.randint(int(s["daily_min"]), int(s["daily_max"]))
    try:
        bal = await _claim_tx(db().transaction(), user.id, col("daily_rewards").document(f"{user.id}_{day}"),
                              {"user_id": user.id, "day": day, "amount": amount, "claimed_at": t},
                              amount, "daily", f"daily_{user.id}_{day}")
    except AlreadyDone:
        nxt = (t + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        return fmt("⏳ You already claimed today's reward!\n\n🕛 Next claim: {at} UTC (in {left})",
                   at=nxt.strftime("%d %b 00:00"), left=fmt_dur((nxt - t).total_seconds()))
    ach = await track(user.id, "daily")
    return fmt("🎁 Daily reward claimed!\n\n💴 +{amt} Yen\n👛 Balance: {bal} Yen",
               amt=n(amount), bal=n(bal)) + ach_text(ach)


async def do_weekly(user: User) -> str:
    s, t = await get_settings(), now()
    wk = week_key()
    amount = random.randint(int(s["weekly_min"]), int(s["weekly_max"]))
    try:
        bal = await _claim_tx(db().transaction(), user.id, col("weekly_rewards").document(f"{user.id}_{wk}"),
                              {"user_id": user.id, "week": wk, "amount": amount, "claimed_at": t},
                              amount, "weekly", f"weekly_{user.id}_{wk}")
    except AlreadyDone:
        nxt = (t + timedelta(days=7 - t.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
        return fmt("⏳ You already claimed this week's reward!\n\n🕛 Next claim: {at} UTC (in {left})",
                   at=nxt.strftime("%a %d %b 00:00"), left=fmt_dur((nxt - t).total_seconds()))
    ach = await track(user.id, "weekly")
    return fmt("🎀 Weekly reward claimed!\n\n💴 +{amt} Yen\n👛 Balance: {bal} Yen",
               amt=n(amount), bal=n(bal)) + ach_text(ach)


# ---------------------------------------------------------------- work
@transactional
async def _plain_credit_tx(tx, uid, amount, kind, gid, meta):
    bal = await read_balance(tx, uid)
    return stage(tx, uid, bal, amount, kind, group_id=gid, meta=meta)


async def do_work(user: User, gid: int | None = None) -> str:
    s = await get_settings()
    ok, why, left = await use_action(f"u{user.id}_work", int(s["work_cooldown"]), int(s["work_daily_limit"]))
    if not ok:
        what = "You're tired! Rest a bit." if why == "cooldown" else "Daily work limit reached."
        return fmt("😴 {w}\n⏳ Try again in {t}", w=what, t=fmt_dur(left))
    job = random.choice(s["work_jobs"])
    amount = random.randint(int(job["min"]), int(job["max"]))
    bal = await _plain_credit_tx(db().transaction(), user.id, amount, "work", gid, {"job": job["name"]})
    ach = await track(user.id, "work", gid)
    return fmt("💼 You worked as {job}!\n\n💴 +{amt} Yen\n👛 Balance: {bal} Yen",
               job=f"<b>{esc(job['name'])}</b>", amt=n(amount), bal=n(bal)) + ach_text(ach)


# ---------------------------------------------------------------- explore
def _weighted(items: dict[str, int]) -> str:
    return random.choices(list(items), weights=list(items.values()))[0]


async def do_explore(user: User, loc_key: str, gid: int | None = None) -> str:
    s = await get_settings()
    loc = s["explore_locations"].get(loc_key)
    if not loc:
        return fmt("❌ Unknown location.")
    ok, why, left = await use_action(f"u{user.id}_explore", int(s["explore_cooldown"]), int(s["explore_daily_limit"]))
    if not ok:
        what = "You're still recovering from your last trip." if why == "cooldown" else "Daily exploration limit reached."
        return fmt("🧭 {w}\n⏳ Try again in {t}", w=what, t=fmt_dur(left))
    from ..data.content import COLLECTIBLES, SPECIAL_MULTIPLIER
    outcome = _weighted(loc["weights"])
    head = f"{loc['emoji']} <b>{esc(loc['name'])}</b>\n\n"
    reward, item = 0, None
    if outcome == "yen":
        reward = random.randint(*loc["yen"])
        body = fmt("You found a hidden treasure!\n💴 +{amt} Yen", amt=n(reward))
    elif outcome == "special":
        reward = random.randint(*loc["yen"]) * random.randint(*SPECIAL_MULTIPLIER)
        body = fmt("✨ Special find! A legendary stash!\n💴 +{amt} Yen", amt=n(reward))
        await uref(user.id).update({"stats.rare_finds": Increment(1)})
    elif outcome == "collectible":
        item = random.choices(COLLECTIBLES, weights=[c["w"] for c in COLLECTIBLES])[0]
        await col("user_inventory").document(f"{user.id}_{item['id']}").set(
            {"user_id": user.id, "item_id": item["id"], "name": item["name"], "emoji": item["emoji"],
             "count": Increment(1), "updated_at": now()}, merge=True)
        body = fmt("You discovered a collectible!\n{e} {name}", e=item["emoji"], name=item["name"])
    else:
        body = fmt("You searched everywhere but found nothing... 🍃")
    bal = None
    if reward:
        bal = await _plain_credit_tx(db().transaction(), user.id, reward, "explore", gid, {"location": loc_key, "outcome": outcome})
    await col("exploration_runs").document(uuid.uuid4().hex).set(
        {"user_id": user.id, "group_id": gid, "location": loc_key, "outcome": outcome, "reward": reward,
         "item": item["id"] if item else None, "created_at": now()})
    ach = await track(user.id, "explore", gid)
    tail = fmt("\n👛 Balance: {bal} Yen", bal=n(bal)) if bal is not None else ""
    return head + body + tail + ach_text(ach)


async def inventory_text(uid: int) -> str:
    q = col("user_inventory").where("user_id", "==", uid).limit(50)
    rows = [d.to_dict() async for d in q.stream()]
    if not rows:
        return fmt("🎒 <b>Inventory</b>\n\nEmpty for now. Try /explore to find collectibles!")
    lines = [f"{r.get('emoji', '🎁')} {esc(r.get('name'))} × {r.get('count', 0)}" for r in rows]
    return fmt("🎒 <b>Inventory</b>\n\n") + "\n".join(lines)


# ---------------------------------------------------------------- robbery
async def _check_target(gid: int, robber: int, victim: int, s: dict) -> tuple[bool, str, int]:
    if victim == robber:
        return False, "self", 0
    if await survival.shield_left(victim):
        return False, "shield", 0
    bal = (await get_wallet(victim)).get("balance", 0)
    if bal < int(s["rob_min_victim_balance"]):
        return False, "poor", bal
    pair = await col("rob_pairs").document(f"{robber}_{victim}").get()
    if pair.exists and (now() - pair.to_dict()["last_at"]).total_seconds() < int(s["rob_pair_cooldown"]):
        return False, "pair", bal
    return True, "", bal


@transactional
async def _rob_tx(tx, gid, robber, victim, amount, auto, rate, s):
    t = now()
    day = t.strftime("%Y%m%d")
    vbal = await read_balance(tx, victim)
    rbal = await read_balance(tx, robber)
    cref = col("rob_victim_daily").document(f"{victim}_{day}")
    cs = await cref.get(transaction=tx)
    count = (cs.to_dict() or {}).get("count", 0) if cs.exists else 0
    sh = await col("shields").document(str(victim)).get(transaction=tx)
    if sh.exists and sh.to_dict()["expires_at"] > t:
        raise Rejected("shield")
    if count >= int(s["rob_victim_daily_limit"]):
        raise Rejected("victim_limit")
    stolen = min(amount, vbal) if auto else amount
    if stolen <= 0 or (not auto and vbal < amount):
        raise Rejected("balance_changed", balance=vbal)
    tax = calc_tax(stolen, rate)
    net = stolen - tax
    stage(tx, victim, vbal, -stolen, "rob_victim", group_id=gid, counterparty=robber, meta={"gross": stolen})
    nb = stage(tx, robber, rbal, net, "rob_gain", group_id=gid, counterparty=victim,
               meta={"gross": stolen, "tax": tax, "net": net, "rate": rate})
    tx.set(cref, {"victim_id": victim, "day": day, "count": count + 1})
    tx.set(col("rob_pairs").document(f"{robber}_{victim}"), {"last_at": t})
    tx.set(col("robbery_logs").document(), {
        "group_id": gid, "robber_id": robber, "victim_id": victim, "success": True,
        "gross": stolen, "tax": tax, "net": net, "created_at": t})
    tx.set(col("owner_settings").document("economy_stats"), {"tax_burned": Increment(tax)}, merge=True)
    return stolen, tax, net, nb


def parse_amount(arg: str | None) -> int | None:
    if arg is None:
        return None
    a = arg.replace(",", "").lower()
    mult = 1
    if a.endswith("k"):
        mult, a = 1000, a[:-1]
    if not a.isdigit():
        raise ValueError
    return int(a) * mult


async def pick_random_victim(gid: int, robber: int, s: dict) -> tuple[int, int] | None:
    q = col("user_group_stats").where("group_id", "==", gid).limit(200)
    ids = [int(d.to_dict()["user_id"]) async for d in q.stream() if int(d.to_dict()["user_id"]) != robber]
    random.shuffle(ids)
    for vid in ids[:20]:
        ok, _, bal = await _check_target(gid, robber, vid, s)
        if ok:
            return vid, bal
    return None


async def do_rob(user: User, gid: int, victim_id: int | None, amount: int | None, victim_is_bot: bool = False,
                 on_start=None):
    """on_start(robber_mention, victim_mention) is awaited once the robbery is really going ahead (animation hook)."""
    s = await get_settings()
    if gid >= 0:
        return fmt("🏴‍☠️ Robberies only happen in groups. Use /rob in a group chat!")
    if not await survival.is_alive(gid, user.id):
        return fmt("💀 Eliminated players cannot rob. Get revived first!")
    if amount is not None and not (1 <= amount <= int(s["rob_max_amount"])):
        return fmt("❌ Amount must be between 1 and {m} Yen.", m=n(s["rob_max_amount"]))
    if victim_is_bot:
        return fmt("🤖 You can't rob a bot!")
    if victim_id is not None:
        ok, why, vbal = await _check_target(gid, user.id, victim_id, s)
        if not ok:
            return fmt({"self": "🙈 You can't rob yourself!", "shield": "🛡️ That player is protected by a shield!",
                        "poor": "🪫 That player has too little Yen to be worth robbing.",
                        "pair": "⏳ You robbed that player recently. Pick someone else or wait."}[why])
    else:
        picked = await pick_random_victim(gid, user.id, s)
        if not picked:
            return fmt("🔍 No eligible targets found right now. Try again later or reply to someone!")
        victim_id, vbal = picked
    if amount is not None and amount > vbal:
        return fmt("❌ Target only has {b} Yen. Pick a smaller amount.", b=n(vbal))
    ok, why, left = await use_action(f"u{user.id}_rob", int(s["rob_cooldown"]), int(s["rob_daily_limit"]))
    if not ok:
        what = "You're lying low after your last job." if why == "cooldown" else "Daily robbery limit reached."
        return fmt("🕶️ {w}\n⏳ Try again in {t}", w=what, t=fmt_dur(left))
    names = await get_names([user.id, victim_id])
    rm, vm = mention(user.id, names[user.id]), mention(victim_id, names[victim_id])
    if on_start is not None:
        try:
            await on_start(rm, vm)
        except Exception:  # noqa: BLE001  the animation must never block the robbery
            pass
    auto = amount is None
    if auto:
        pct = random.uniform(float(s["rob_auto_min_pct"]), float(s["rob_auto_max_pct"]))
        amount = max(1, min(int(vbal * pct), int(s["rob_max_amount"])))
    if random.random() > rob_chance(float(s["rob_success_chance"]), amount, vbal):
        await col("robbery_logs").document().set({"group_id": gid, "robber_id": user.id, "victim_id": victim_id,
                                                  "success": False, "attempted": amount, "created_at": now()})
        ach = await track(user.id, "rob_fail", gid)
        return anim.rob_fail(rm, vm, ach)
    try:
        stolen, tax, net, _ = await _rob_tx(db().transaction(), gid, user.id, victim_id, amount, auto,
                                            float(s["rob_tax"]), s)
    except Rejected as e:
        msg = {"shield": "🛡️ The target just activated a shield!", "victim_limit": "🧱 That player was robbed too many times today.",
               "balance_changed": "💨 The target's balance changed - robbery aborted."}.get(e.code, "❌ Robbery failed.")
        return fmt(msg)
    ach = await track(user.id, "rob_success", gid, amount=stolen)
    return anim.rob_success(rm, vm, n(stolen), f"{float(s['rob_tax']) * 100:g}", n(tax), n(net), ach)


async def rob_status(uid: int) -> str:
    s = await get_settings()
    p = await peek_action(f"u{uid}_rob", int(s["rob_cooldown"]), int(s["rob_daily_limit"]))
    sh = await survival.shield_left(uid)
    cd = fmt_dur(p["cooldown_left"]) if p["cooldown_left"] else "Ready"
    return fmt("🏴‍☠️ <b>Robbery status</b>\n\n⏱️ Cooldown: {cd}\n📊 Used today: {u}/{l}\n🛡️ Your shield: {sh}\n💸 Tax: {tax}%",
               cd=cd, u=p["used_today"], l=p["limit"], sh=fmt_dur(sh.total_seconds()) if sh else "None",
               tax=f"{float(s['rob_tax']) * 100:g}")


# ---------------------------------------------------------------- bounty
@transactional
async def _bounty_tx(tx, placer, target, amount, gid):
    bal = await read_balance(tx, placer)
    ref = col("bounties").document()
    stage(tx, placer, bal, -amount, "bounty_placed", group_id=gid, counterparty=target, meta={"bounty_id": ref.id})
    tx.set(ref, {"target_id": target, "placed_by": placer, "amount": amount, "group_id": gid,
                 "active": True, "created_at": now()})


async def place_bounty(user: User, target_id: int | None, amount: int | None, gid: int | None, target_is_bot=False) -> str:
    s = await get_settings()
    if not target_id or amount is None:
        return fmt("🎯 Usage: reply to a player with <code>/bounty 5000</code> or <code>/bounty @user 5000</code>.")
    if target_id == user.id or target_is_bot:
        return fmt("❌ Invalid bounty target.")
    if amount < int(s["bounty_min"]):
        return fmt("❌ Minimum bounty is {m} Yen.", m=n(s["bounty_min"]))
    if not (await uref(target_id).get()).exists:
        return fmt("❌ That player isn't registered with KAWAII yet.")
    try:
        await _bounty_tx(db().transaction(), user.id, target_id, amount, gid)
    except InsufficientFunds:
        return fmt("💸 Not enough Yen!")
    names = await get_names([user.id, target_id])
    return fmt("🎯 {p} placed a bounty of {a} Yen on {t}!\nKill them to claim it.",
               p=mention(user.id, names[user.id]), a=n(amount), t=mention(target_id, names[target_id]))


async def wanted_text() -> str:
    totals: dict[int, int] = {}
    async for d in col("bounties").where("active", "==", True).limit(300).stream():
        b = d.to_dict()
        totals[b["target_id"]] = totals.get(b["target_id"], 0) + b["amount"]
    if not totals:
        return fmt("🎯 <b>Wanted list</b>\n\nNo active bounties. Use /bounty to place one!")
    top = sorted(totals.items(), key=lambda x: -x[1])[:10]
    names = await get_names([u for u, _ in top])
    lines = [f"{i}. {mention(u, names[u])} — 💴 {n(a)}" for i, (u, a) in enumerate(top, 1)]
    return fmt("🎯 <b>Wanted list</b>\n\n") + "\n".join(lines)


@transactional
async def _claim_bounty_tx(tx, bref, killer):
    snap = await bref.get(transaction=tx)
    b = snap.to_dict() if snap.exists else None
    if not b or not b.get("active"):
        return 0
    bal = await read_balance(tx, killer)
    tx.update(bref, {"active": False, "claimed_by": killer, "claimed_at": now()})
    stage(tx, killer, bal, b["amount"], "bounty_claimed", txid=f"bounty_{bref.id}", counterparty=b["target_id"])
    return b["amount"]


async def claim_bounties(killer: int, victim: int) -> int:
    total = 0
    refs = [d.reference async for d in col("bounties").where("target_id", "==", victim).where("active", "==", True).limit(50).stream()]
    for r in refs:
        total += await _claim_bounty_tx(db().transaction(), r, killer)
    return total
