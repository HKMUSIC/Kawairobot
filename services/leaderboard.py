from __future__ import annotations

from ..db import col, db
from ..ui import esc, fmt, mention, n
from .stats import season_key, week_key
from .wallet import get_names

MEDALS = {1: "🥇", 2: "🥈", 3: "🥉"}

# kind -> (title, user stat field, unit)
USER_BOARDS = {
    "explorers": ("🧭 Top explorers", "explores", "trips"),
    "robbers": ("🏴‍☠️ Top robbers", "robs_success", "robberies"),
    "survivors": ("🛡️ Survival champions (kills)", "kills", "kills"),
    "quiz": ("🧠 Top quiz players", "quiz_correct", "correct"),
    "active": ("⚡ Most active players", "activity", "actions"),
}
GROUP_BOARDS = {
    "explorers": ("🧭 Best explorers", "explores", "trips"),
    "robbers": ("🏴‍☠️ Successful robbers", "robs_success", "robberies"),
    "survivors": ("🛡️ Survival champions", "kills", "kills"),
    "quiz": ("🧠 Quiz champions", "quiz_correct", "correct"),
    "active": ("⚡ Most active", "activity", "actions"),
    "overall": ("🏆 Overall game ranking", "points", "pts"),
}


def _render(title: str, rows: list[tuple[int, str, int]], unit: str) -> str:
    if not rows:
        return fmt("{t}\n\nNothing to show yet — go play some games!", t=title)
    lines = [f"{MEDALS.get(i, f'{i}.')} {mention(u, nm)} — {n(v)} {unit}" for i, (u, nm, v) in enumerate(rows, 1)]
    return fmt("<b>{t}</b>\n\n", t=title) + "\n".join(lines)


async def _rows(items: list[tuple[int, int]]) -> list[tuple[int, str, int]]:
    names = await get_names([u for u, _ in items])
    return [(u, names[u], v) for u, v in items]


async def richest() -> str:
    q = col("wallets").order_by("balance", direction="DESCENDING").limit(10)
    items = [(int(d.id), int(d.to_dict()["balance"])) async for d in q.stream() if d.to_dict().get("balance", 0) > 0]
    return _render("💴 Richest players", await _rows(items), "Yen")


async def global_board(kind: str) -> str:
    if kind == "richest":
        return await richest()
    if kind == "groups":
        q = col("groups").order_by("score", direction="DESCENDING").limit(10)
        rows = [(d.to_dict().get("title") or "Group", int(d.to_dict().get("score", 0))) async for d in q.stream()]
        if not rows:
            return fmt("🏘️ Top groups\n\nNo group activity yet.")
        lines = [f"{MEDALS.get(i, f'{i}.')} {esc(t)} — {n(v)} pts" for i, (t, v) in enumerate(rows, 1)]
        return fmt("<b>🏘️ Top groups</b>\n<i>(meaningful game activity, not chat spam)</i>\n\n") + "\n".join(lines)
    if kind == "season":
        sk = season_key()
        q = col("season_stats").where("season", "==", sk).order_by("points", direction="DESCENDING").limit(10)
        items = [(int(d.to_dict()["user_id"]), int(d.to_dict()["points"])) async for d in q.stream()]
        return _render(f"🌸 Season {sk}", await _rows(items), "pts")
    title, field, unit = USER_BOARDS[kind]
    q = col("users").where(f"stats.{field}", ">", 0).order_by(f"stats.{field}", direction="DESCENDING").limit(10)
    items = [(int(d.id), int(d.to_dict()["stats"][field])) async for d in q.stream()]
    return _render(title, await _rows(items), unit)


async def group_board(gid: int, kind: str) -> str:
    if kind == "richest":
        ids = [int(d.to_dict()["user_id"]) async for d in
               col("user_group_stats").where("group_id", "==", gid).limit(500).stream()]
        bals = []
        for i in range(0, len(ids), 100):
            async for s in db().get_all([col("wallets").document(str(u)) for u in ids[i:i + 100]]):
                if s.exists:
                    bals.append((int(s.id), int(s.to_dict().get("balance", 0))))
        bals = sorted(bals, key=lambda x: -x[1])[:10]
        return _render("💴 Richest members", await _rows(bals), "Yen")
    title, field, unit = GROUP_BOARDS[kind]
    q = (col("user_group_stats").where("group_id", "==", gid).where(field, ">", 0)
         .order_by(field, direction="DESCENDING").limit(10))
    items = [(int(d.to_dict()["user_id"]), int(d.to_dict()[field])) async for d in q.stream()]
    return _render(title, await _rows(items), unit)


async def war_text() -> str:
    wk = week_key()
    q = col("group_war_stats").where("week", "==", wk).order_by("points", direction="DESCENDING").limit(10)
    rows = [d.to_dict() async for d in q.stream()]
    if not rows:
        return fmt("⚔️ <b>Group war</b> ({w})\n\nNo points yet. Play games to score for your group!", w=wk)
    titles = {}
    async for s in db().get_all([col("groups").document(str(r["group_id"])) for r in rows]):
        titles[int(s.id)] = (s.to_dict() or {}).get("title", "Group") if s.exists else "Group"
    lines = [f"{MEDALS.get(i, f'{i}.')} {esc(titles.get(int(r['group_id']), 'Group'))} — {n(r['points'])} pts"
             for i, r in enumerate(rows, 1)]
    return fmt("⚔️ <b>Group war</b> ({w})\n\n", w=wk) + "\n".join(lines)
