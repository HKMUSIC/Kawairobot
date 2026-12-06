"""Activity tracking: stats, group score, season, missions, achievements."""
from __future__ import annotations

import logging

from google.api_core.exceptions import NotFound

from ..db import ArrayUnion, Increment, col, db, now, transactional
from .settings import get_settings
from .wallet import lref, read_balance, stage, uref

log = logging.getLogger(__name__)

# event -> (stat field, group-score weight). weight 0 = not "meaningful activity".
EVENTS = {
    "explore": ("explores", 2), "work": ("works", 1), "rob_success": ("robs_success", 3),
    "rob_fail": ("robs_failed", 1), "kill": ("kills", 3), "revive": ("revives", 2),
    "quiz_correct": ("quiz_correct", 3), "quiz_attempt": ("quiz_attempts", 1), "quiz_win": ("quiz_first_wins", 0),
    "game_played": ("games_played", 1), "game_won": ("games_won", 3), "daily": ("dailies", 0), "weekly": ("weeklies", 0),
}


def season_key() -> str:
    return now().strftime("%Y-%m")


def week_key() -> str:
    iso = now().isocalendar()
    return f"{iso.year}W{iso.week:02d}"


async def track(uid: int, event: str, gid: int | None = None, amount: int = 0) -> list[str]:
    """Best-effort bookkeeping. Returns names of achievements unlocked by this event."""
    field, weight = EVENTS[event]
    t = now()
    try:
        upd = {f"stats.{field}": Increment(1)}
        if weight:
            upd["stats.activity"] = Increment(1)
        if event == "rob_success":
            upd["stats.rob_stolen"] = Increment(amount)
        try:
            await uref(uid).update(upd)
        except NotFound:
            return []
        if gid and gid < 0:
            gs = {"group_id": gid, "user_id": uid, "last_active": t, field: Increment(1)}
            if weight:
                gs.update(activity=Increment(1), points=Increment(weight))
            await col("user_group_stats").document(f"{gid}_{uid}").set(gs, merge=True)
            if weight:
                await col("groups").document(str(gid)).set({"score": Increment(weight)}, merge=True)
                wk = week_key()
                await col("group_war_stats").document(f"{wk}_{gid}").set(
                    {"week": wk, "group_id": gid, "points": Increment(weight)}, merge=True)
        if weight:
            sk = season_key()
            await col("season_stats").document(f"{sk}_{uid}").set(
                {"season": sk, "user_id": uid, "points": Increment(weight)}, merge=True)
        day = t.strftime("%Y%m%d")
        await col("user_missions").document(f"{uid}_{day}").set(
            {"user_id": uid, "day": day, "counters": {event: Increment(1)}}, merge=True)
        return await check_achievements(uid)
    except Exception:  # bookkeeping must never break the action itself
        log.exception("track failed (%s, %s)", uid, event)
        return []


def ach_text(names: list[str]) -> str:
    from ..ui import fmt
    return "".join(fmt("\n🏅 Achievement unlocked: {n}!", n=f"<b>{x}</b>") for x in names)


@transactional
async def _grant_ach_tx(tx, uid, a):
    aref = col("user_achievements").document(f"{uid}_{a['id']}")
    if (await aref.get(transaction=tx)).exists:
        return False
    bal = await read_balance(tx, uid)
    tx.set(aref, {"user_id": uid, "achievement_id": a["id"], "reward": a["reward"], "earned_at": now()})
    if a["reward"] > 0:
        stage(tx, uid, bal, a["reward"], "achievement", txid=f"ach_{uid}_{a['id']}", meta={"achievement": a["id"]})
    tx.update(uref(uid), {"achievements": ArrayUnion([a["id"]])})
    return True


async def check_achievements(uid: int) -> list[str]:
    s = await get_settings()
    snap = await uref(uid).get()
    if not snap.exists:
        return []
    d = snap.to_dict()
    stats, have = d.get("stats", {}), set(d.get("achievements", []))
    out = []
    for a in s["achievements"]:
        if a["id"] not in have and stats.get(a["stat"], 0) >= a["target"]:
            if await _grant_ach_tx(db().transaction(), uid, a):
                out.append(a["name"])
    return out


@transactional
async def _claim_mission_tx(tx, uid, day, m):
    mref = col("user_missions").document(f"{uid}_{day}")
    snap = await mref.get(transaction=tx)
    d = snap.to_dict() if snap.exists else {}
    if d.get("claimed", {}).get(m["id"]):
        return "claimed"
    if d.get("counters", {}).get(m["event"], 0) < m["target"]:
        return "incomplete"
    bal = await read_balance(tx, uid)
    tx.set(mref, {"claimed": {m["id"]: True}}, merge=True)
    stage(tx, uid, bal, m["reward"], "mission", txid=f"mission_{uid}_{day}_{m['id']}", meta={"mission": m["id"]})
    return "ok"


async def claim_mission(uid: int, mission_id: str) -> tuple[str, int]:
    s = await get_settings()
    m = next((x for x in s["missions"] if x["id"] == mission_id), None)
    if not m:
        return "unknown", 0
    res = await _claim_mission_tx(db().transaction(), uid, now().strftime("%Y%m%d"), m)
    return res, m["reward"]


async def mission_progress(uid: int) -> list[dict]:
    s = await get_settings()
    snap = await col("user_missions").document(f"{uid}_{now().strftime('%Y%m%d')}").get()
    d = snap.to_dict() if snap.exists else {}
    out = []
    for m in s["missions"]:
        done = int(d.get("counters", {}).get(m["event"], 0))
        out.append({**m, "done": min(done, m["target"]), "complete": done >= m["target"],
                    "claimed": bool(d.get("claimed", {}).get(m["id"]))})
    return out
