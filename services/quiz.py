"""DIMAAG KI GHANTI - automatic group quiz (also reused by /quiz and /animequiz)."""
from __future__ import annotations

import logging
import random
from datetime import datetime, timedelta, timezone

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramForbiddenError

from ..db import Increment, col, db, now, transactional
from ..fonts import sc
from .. import rich
from ..richfmt import doc, h, hr, ol, p, quote, table
from ..ui import btn, esc, fmt, kb, mention, n
from . import groups
from .scheduler import cancel, job, schedule
from .settings import get_settings
from .stats import ach_text, track
from .wallet import Rejected, get_names, lref, read_balance, stage, uref

log = logging.getLogger(__name__)
LETTERS = "ABCD"
POINTS = {"easy": 1, "medium": 2, "hard": 3}


# ------------------------------------------------------------ config helpers
def parse_duration(s: str) -> int | None:
    """'30m' / '2h' / '90' (minutes) -> minutes."""
    s = s.strip().lower()
    try:
        if s.endswith("h"):
            return int(float(s[:-1]) * 60)
        if s.endswith("m"):
            return int(s[:-1])
        return int(s)
    except ValueError:
        return None


async def effective(gid: int) -> dict:
    """Group quiz config with owner defaults filled in."""
    s, gs = await get_settings(), await groups.get_gs(gid)
    q = gs["quiz"]
    return {
        "enabled": q["enabled"],
        "interval_min": q["interval_min"] or int(s["quiz_default_interval_min"]),
        "duration_min": q["duration_min"] or int(s["quiz_default_duration_min"]),
        "difficulty": q["difficulty"] or s["quiz_default_difficulty"],
        "reward": min(q["reward"] if q["reward"] is not None else int(s["quiz_default_reward"]), int(s["quiz_reward_max"])),
        "bonus": min(q["bonus"] if q["bonus"] is not None else int(s["quiz_default_bonus"]), int(s["quiz_bonus_max"])),
        "overlap": q["overlap"], "fixed_times": q["fixed_times"], "tz_offset_min": q["tz_offset_min"],
    }


def next_run(cfg: dict, after: datetime) -> datetime:
    """Next posting time: fixed daily times (group tz) if set, else interval."""
    if cfg["fixed_times"]:
        tz = timezone(timedelta(minutes=cfg["tz_offset_min"]))
        local = after.astimezone(tz)
        cands = []
        for hhmm in cfg["fixed_times"]:
            hh, mm = map(int, hhmm.split(":"))
            for add in (0, 1):
                c = (local + timedelta(days=add)).replace(hour=hh, minute=mm, second=0, microsecond=0)
                if c > local:
                    cands.append(c)
        return min(cands).astimezone(timezone.utc)
    return after + timedelta(minutes=cfg["interval_min"])


async def schedule_next(gid: int, after: datetime | None = None, immediate: bool = False) -> datetime:
    cfg = await effective(gid)
    when = now() + timedelta(seconds=3) if immediate else next_run(cfg, after or now())
    await schedule(f"quizpost_{gid}", "quiz_post", when, group_id=gid)
    return when


async def enable(gid: int) -> None:
    await groups.patch_gs(gid, {"quiz": {"enabled": True}})
    await schedule_next(gid, immediate=True)


async def disable(gid: int) -> None:
    await groups.patch_gs(gid, {"quiz": {"enabled": False}})
    await cancel(f"quizpost_{gid}")


async def update_config(gid: int, **fields) -> None:
    await groups.patch_gs(gid, {"quiz": fields})
    gs = await groups.get_gs(gid, fresh=True)
    if gs["quiz"]["enabled"]:
        await schedule_next(gid, after=now())


# ------------------------------------------------------------ posting
def _question_card(sess: dict, secs: int, result: str = ""):
    """Rich question card. `result` (Rich HTML) replaces the footer once the question is settled."""
    title = "🧠 DIMAAG KI GHANTI" if not sess.get("manual") else f"🧠 {'ANIME QUIZ' if sess['kind'] == 'anime' else 'QUIZ'}"
    prize = sess["reward"] + sess["bonus"]
    opts = [sc(esc(o)) for o in sess["options"]]
    if result:
        opts[sess["correct_index"]] = f"<b>✅ {opts[sess['correct_index']]}</b>"
    parts = [h(sc(title), 2),
             table([[sc("📊 Level"), sc(sess["difficulty"].upper())], [sc("❓ Question"), f"#{sess['number']}"],
                    [sc("🏆 Prize"), fmt("{p} Yen", p=n(prize))]], bordered=False, striped=True),
             h(f"<b>{sc(esc(sess['question']))}</b>", 3), ol(opts, "A")]
    if result:
        parts += [hr(), result]
    else:
        parts.append(quote(fmt("⏳ Closes in {m} min · one attempt per player · first correct answer wins", m=max(1, secs // 60))))
    return doc(*parts)


def _answer_kb(sid: str, sess: dict):
    row = [btn(f"{LETTERS[i]}. {o}"[:30], f"qz:{sid}:{i}") for i, o in enumerate(sess["options"])]
    return kb(row[:2], row[2:])


@transactional
async def _next_number(tx, gid):
    ref = col("group_settings").document(str(gid))
    s = await ref.get(transaction=tx)
    num = ((s.to_dict() or {}).get("quiz_counter", 0) if s.exists else 0) + 1
    tx.set(ref, {"quiz_counter": num}, merge=True)
    return num


async def has_open(gid: int) -> dict | None:
    async for d in col("quiz_sessions").where("group_id", "==", gid).where("status", "==", "open").limit(1).stream():
        x = d.to_dict()
        if x["expires_at"] > now():
            return x
    return None


async def post_question(bot: Bot, gid: int, manual: bool = False, kind: str = "general") -> str:
    from . import quizbank
    s = await get_settings()
    cfg = await effective(gid)
    open_q = await has_open(gid)
    if open_q and (manual or not cfg["overlap"]):
        return "open"
    gs = await groups.get_gs(gid, fresh=True)
    recent = set(gs.get("quiz_recent", []))
    kinds = [kind] if manual else ["math", "general", "anime"]
    q = await quizbank.pick(kinds, "mixed" if manual else cfg["difficulty"], recent)
    if not q:
        log.warning("no quiz questions available - run scripts/seed_questions.py")
        return "empty"
    secs = int(s["manual_quiz_seconds"]) if manual else cfg["duration_min"] * 60
    number = await _next_number(db().transaction(), gid)
    # shuffle options per posting; correct index travels with the session (server-side only)
    order = list(range(4))
    random.shuffle(order)
    options = [q["options"][i] for i in order]
    correct = order.index(q["answer_index"])
    ref = col("quiz_sessions").document()
    sess = {"group_id": gid, "question_id": q["id"], "number": number, "difficulty": q["difficulty"], "kind": q["kind"],
            "question": q["question"], "options": options, "correct_index": correct, "status": "open",
            "manual": manual, "reward": int(s["reward_quiz_manual"]) if manual else cfg["reward"],
            "bonus": 0 if manual else cfg["bonus"], "opens_at": now(), "expires_at": now() + timedelta(seconds=secs)}
    await ref.set(sess)
    try:
        msg = await rich.send(bot, gid, _question_card(sess, secs), _answer_kb(ref.id, sess))
    except TelegramForbiddenError:
        await ref.update({"status": "failed"})
        await disable(gid)
        return "forbidden"
    except TelegramAPIError:
        log.exception("quiz send failed in %s", gid)
        await ref.update({"status": "failed"})
        return "error"
    await ref.update({"message_id": msg.message_id})
    await schedule(f"quizexp_{ref.id}", "quiz_expire", sess["expires_at"], session_id=ref.id)
    await groups.patch_gs(gid, {"quiz_recent": (list(recent) + [q["id"]])[-100:], "last_quiz_at": now()})
    return "ok"


@job("quiz_post")
async def job_post(bot: Bot, group_id: int) -> None:
    cfg = await effective(group_id)
    if not cfg["enabled"]:
        return
    res = await post_question(bot, group_id)
    if res == "open":  # previous question unresolved: retry right after it closes
        open_q = await has_open(group_id)
        when = (open_q["expires_at"] + timedelta(seconds=5)) if open_q else now() + timedelta(minutes=1)
        await schedule(f"quizpost_{group_id}", "quiz_post", when, group_id=group_id)
        return
    if res in ("forbidden",):
        return
    await schedule_next(group_id, after=now())


# ------------------------------------------------------------ answering
@transactional
async def _answer_tx(tx, sid, uid, idx, bonus_rules):
    sref = col("quiz_sessions").document(sid)
    aref = col("quiz_answers").document(f"{sid}_{uid}")
    sess_snap = await sref.get(transaction=tx)
    ans_snap = await aref.get(transaction=tx)
    if not sess_snap.exists:
        raise Rejected("missing")
    s = sess_snap.to_dict()
    t = now()
    if s["status"] != "open" or s["expires_at"] <= t:
        raise Rejected("closed", status=s["status"])
    if ans_snap.exists:
        raise Rejected("already")
    gid = s["group_id"]
    correct = idx == s["correct_index"]
    bal = await read_balance(tx, uid) if correct else 0
    gsref = col("user_group_stats").document(f"{gid}_{uid}")
    pts = POINTS.get(s["difficulty"], 1)
    tx.set(aref, {"session_id": sid, "user_id": uid, "group_id": gid, "choice": idx, "correct": correct, "at": t})
    gstats = {"group_id": gid, "user_id": uid, "quiz_attempts_total": Increment(1)}
    if not correct:
        tx.set(gsref, gstats, merge=True)
        return {"correct": False, "session": s}
    prize = s["reward"] + s["bonus"]
    stage(tx, uid, bal, prize, "quiz_reward", txid=f"quiz_{sid}", group_id=gid, meta={"session": sid})
    tx.update(sref, {"status": "won", "winner_id": uid, "won_at": t, "paid": prize})
    gstats.update(quiz_first_wins=Increment(1), quiz_yen=Increment(prize), quiz_points=Increment(pts))
    tx.set(gsref, gstats, merge=True)
    tx.update(uref(uid), {"stats.quiz_points": Increment(pts), "stats.quiz_yen": Increment(prize)})
    return {"correct": True, "session": s, "prize": prize}


async def answer(bot: Bot, query, sid: str, idx: int) -> None:
    uid = query.from_user.id
    try:
        res = await _answer_tx(db().transaction(), sid, uid, idx, None)
    except Rejected as e:
        msg = {"already": "You already used your attempt on this question!",
               "closed": "This question is closed." if e.info.get("status") != "won" else "Too late - someone already won!",
               "missing": "Question not found."}[e.code]
        await query.answer(sc(msg), show_alert=True)
        return
    s = res["session"]
    gid = s["group_id"]
    if not res["correct"]:
        await track(uid, "quiz_attempt", gid)
        await query.answer(sc("❌ Wrong answer! The question stays open for others."), show_alert=True)
        return
    ach = await track(uid, "quiz_correct", gid)
    await track(uid, "quiz_win", gid)
    await query.answer(sc("✅ Correct! You were first!"), show_alert=True)
    names = await get_names([uid])
    result = h(fmt("🏆 Winner: {w}", w=mention(uid, names[uid])), 3) + p(fmt("💴 Reward: +{p} Yen", p=n(res["prize"])))
    try:
        await rich.edit(bot, _question_card(s, 0, result), None, chat_id=gid, message_id=s["message_id"])
    except TelegramAPIError:
        pass
    await rich.send(bot, gid, doc(p(fmt("🎉 {w} answered first and won {p} Yen!", w=mention(uid, names[uid]), p=n(res["prize"])) + ach_text(ach))),
                    None, reply_to=s["message_id"])
    await cancel(f"quizexp_{sid}")


@transactional
async def _expire_tx(tx, sid):
    ref = col("quiz_sessions").document(sid)
    s = await ref.get(transaction=tx)
    if not s.exists or s.to_dict().get("status") != "open":
        return None
    tx.update(ref, {"status": "expired", "expired_at": now()})
    return s.to_dict()


@job("quiz_expire")
async def job_expire(bot: Bot, session_id: str) -> None:
    s = await _expire_tx(db().transaction(), session_id)
    if not s:
        return
    try:
        await rich.edit(bot, _question_card(s, 0, h(sc("⌛ Time's up! Nobody answered correctly."), 3)), None,
                        chat_id=s["group_id"], message_id=s["message_id"])
    except TelegramAPIError:
        pass


async def quiz_board(gid: int | None) -> str:
    from .leaderboard import _render, _rows
    if gid:
        q = (col("user_group_stats").where("group_id", "==", gid).where("quiz_points", ">", 0)
             .order_by("quiz_points", direction="DESCENDING").limit(10))
        items = [(int(d.to_dict()["user_id"]), int(d.to_dict()["quiz_points"])) async for d in q.stream()]
        return _render("🧠 Group quiz ranking", await _rows(items), "pts")
    q = col("users").where("stats.quiz_points", ">", 0).order_by("stats.quiz_points", direction="DESCENDING").limit(10)
    items = [(int(d.id), int(d.to_dict()["stats"]["quiz_points"])) async for d in q.stream()]
    return _render("🧠 Global quiz ranking", await _rows(items), "pts")
