"""Menu panels. Commands and buttons both render through these (single source of truth)."""
from __future__ import annotations

from ..config import get_config
from ..services import economy, leaderboard, quiz, survival
from ..services.cooldown import peek_action
from ..services.settings import get_settings
from ..services.stats import mission_progress, season_key
from ..services.wallet import get_names, get_user_doc, get_wallet, list_transactions
from ..db import col, now
from ..fonts import sc
from ..richfmt import details, doc, h, p, quote, table, tbtn, with_fallback
from ..ui import btn, esc, fmt, fmt_dur, kb, mention, n, nav
from .common import Ctx, is_group

PANELS: dict = {}


def panel(name):
    def deco(fn):
        PANELS[name] = fn
        return fn
    return deco


@panel("home")
async def p_home(c: Ctx):
    u = c.user.id
    w = await get_wallet(u)
    text = doc(h(sc("🌸 KAWAII main menu"), 2),
               quote(fmt("Hey {m}! What would you like to do?", m=mention(u, c.user.first_name)), "KAWAII"),
               table([[sc("👛 Balance"), fmt("<b>{b}</b> Yen", b=n(w.get("balance", 0)))],
                      [sc("📈 Earned"), fmt("{e} Yen", e=n(w.get("total_earned", 0)))]], bordered=False, striped=True),
               p(sc("Tip: /daily every day keeps your streak of Yen going 💗")))
    rows = [
        [btn("🌸 AI 🔜", f"soon:ai:{u}"), btn("🎵 Music 🔜", f"soon:music:{u}")],
        [btn("🛡️ Management", f"nav:mgmt:{u}"), btn("🎮 Arcade", f"nav:arcade:{u}", style="success")],
        [btn("💬 Rooms 🔜", f"soon:rooms:{u}"), btn("💌 Whisper 🔜", f"soon:whisper:{u}")],
        [btn("💴 Yen / Wallet", f"nav:wallet:{u}", style="primary"), btn("👤 My Profile", f"nav:profile:{u}")],
        [btn("🏆 Leaderboard", f"nav:lb:{u}"), btn("⚙️ Settings", f"nav:settings:{u}")],
        [btn("📖 Help", f"nav:help:{u}")],
    ]
    return text, kb(*rows)


@panel("wallet")
async def p_wallet(c: Ctx):
    u = c.user.id
    w = await get_wallet(u)
    s = await get_settings()
    d = await peek_action(f"u{u}_work", int(s["work_cooldown"]), int(s["work_daily_limit"]))
    text = fmt("💴 <b>Wallet</b>\n\n👤 {m}\n👛 Balance: <b>{b}</b> Yen\n📈 Total earned: {e}\n📉 Total spent: {sp}\n💼 Work: {w}",
               m=mention(u, c.user.first_name), b=n(w.get("balance", 0)), e=n(w.get("total_earned", 0)),
               sp=n(w.get("total_spent", 0)), w="Ready" if not d["cooldown_left"] else fmt_dur(d["cooldown_left"]))
    rows = [
        [btn("🎁 Daily", f"act:daily:{u}", style="success"), btn("🎀 Weekly", f"act:weekly:{u}", style="success")],
        [btn("💼 Work", f"act:work:{u}"), btn("🧭 Explore", f"nav:explore:{u}")],
        [btn("🧾 Transactions", f"nav:tx:{u}"), btn("🎒 Inventory", f"nav:inv:{u}")],
        [btn("📜 Missions", f"nav:missions:{u}"), btn("🏅 Achievements", f"nav:ach:{u}")],
        [btn("🎯 Wanted", f"nav:wanted:{u}"), btn("🏴‍☠️ Rob status", f"nav:robstatus:{u}")],
        nav(u, "home", "wallet"),
    ]
    return text, kb(*rows)


@panel("profile")
async def p_profile(c: Ctx):
    u = c.user.id
    d = await get_user_doc(u) or {}
    st = d.get("stats", {})
    w = await get_wallet(u)
    top = [x async for x in col("wallets").order_by("balance", direction="DESCENDING").limit(1).stream()]
    crown = "\n👑 Richest player" if top and int(top[0].id) == u else ""
    extra = ""
    if is_group(c.chat):
        snap = await survival.sref(c.chat.id, u).get()
        alive = True if not snap.exists else snap.to_dict().get("alive", True)
        extra = fmt("\n❤️ Survival here: {s}", s="Alive" if alive else "Eliminated")
    text = fmt("👤 <b>Player profile</b>\n\n{m}\n🆔 <code>{u}</code>{crown}\n💴 Balance: {b} Yen\n"
               "🧭 Explorations: {ex}\n🏴‍☠️ Robberies won: {rb}\n⚔️ Kills: {k}\n🧠 Quiz correct: {q}\n"
               "🎮 Games played: {g}\n🏅 Achievements: {a}{extra}",
               m=mention(u, c.user.first_name), u=u, crown=crown, b=n(w.get("balance", 0)), ex=st.get("explores", 0),
               rb=st.get("robs_success", 0), k=st.get("kills", 0), q=st.get("quiz_correct", 0),
               g=st.get("games_played", 0), a=len(d.get("achievements", [])), extra=extra)
    return text, kb(nav(u, "home", "profile"))


GAMES = [("⚔️ Kill, Revive & Shield", "survival", "Group"), ("🎱 Bingo", "bingo", "Group"), ("🔗 Word Chain", "wordchain", "Group"),
         ("🎭 Truth or Dare", "tod", "Group"), ("🕵️ Mafia", "mafia", "Group · 5+"), ("🧠 Quiz", "quiz", "Group"),
         ("🎌 Anime Quiz", "animequiz", "Group"), ("👤 Guess the Character", "guesschar", "Group"), ("😀 Emoji Quiz", "emojiquiz", "Group"),
         ("🤔 Would You Rather?", "wyr", "Group"), ("🔤 Hangman", "hangman", "Group"), ("✂️ Rock Paper Scissors", "rps", "Anywhere"), ("♟️ Chess", "chess", "Anywhere")]


# Play-button colour per game: red = dark/dangerous games, blue = brain games, green = party games
GAME_STYLE = {"survival": "danger", "mafia": "danger", "tod": "danger",
              "quiz": "primary", "animequiz": "primary", "guesschar": "primary", "emojiquiz": "primary", "wyr": "primary",
              "chess": "primary", "bingo": "success", "wordchain": "success", "hangman": "success", "rps": "success"}
GAME_ICON = {"survival": "⚔️", "bingo": "🎱", "wordchain": "🔗", "tod": "🎭", "mafia": "🕵️", "quiz": "🧠", "animequiz": "🎌",
             "guesschar": "👤", "emojiquiz": "😀", "wyr": "🤔", "hangman": "🔤", "rps": "✂️", "chess": "♟️"}


@panel("arcade")
async def p_arcade(c: Ctx):
    """/games: one table - game name | where it can be played | its own button on the same row (inside the card)."""
    u = c.user.id
    rows = [[sc(t), sc(w), tbtn(GAME_ICON.get(g, "▶️") + " " + sc("Play"), data=f"ar:{g}:{u}", style=GAME_STYLE.get(g))]
            for t, g, w in GAMES]
    text = doc(h(sc("🎮 KAWAII Arcade"), 2), quote(sc("Pick a game! Most games are played inside groups.")),
               table(rows, header=[sc("Game"), sc("Where"), ""], striped=True, aligns=[None, None, "center"]))
    classic = [[btn(t, f"ar:{g}:{u}") for t, g, _ in GAMES[i:i + 2]] for i in range(0, len(GAMES), 2)] + [nav(u, "home")]
    return with_fallback(text, kb(*classic)), kb(nav(u, "home"))


@panel("help")
async def p_help(c: Ctx):
    u = c.user.id
    def cmds(*names):
        return p(" ".join(f"/{x}" for x in names))
    text = doc(h(sc("📖 Help & commands"), 2), quote(sc("Tap a section to expand it.")),
               details(sc("🌸 Basics"), cmds("start", "menu", "help", "profile", "bal", "games", "leaderboard"), open_=True),
               details(sc("💴 Yen"), cmds("daily", "weekly", "work", "explore", "rob", "robstatus", "transactions", "inventory", "missions", "achievements", "bounty", "wanted")),
               details(sc("⚔️ Survival"), p("/kill /revive /shield 1d|2d /status /survivors")),
               details(sc("🎮 Games"), cmds("games", "quiz", "animequiz", "rps", "chess", "hangman", "wordchain", "bingo", "tod", "wyr", "emojiquiz", "guesschar", "mafia", "endgame")),
               details(sc("🏆 Ranks"), cmds("toprich", "topgroups", "toprobbers", "topexplorers", "topplayers", "season", "groupwar")),
               details(sc("🛡️ Admins"), cmds("ban", "unban", "mute", "unmute", "warn", "warnings", "resetwarnings", "purge", "antispam", "antilink", "filter", "unfilter", "lock", "unlock",
                                           "welcome", "setwelcome", "setmedia", "removemedia", "goodbye", "rules", "setrules", "settings", "admins", "logs", "id",
                                           "quizsettings", "quizon", "quizoff", "quizinterval", "quiztime")))
    return text, kb(nav(u, "home"))


@panel("settings")
async def p_settings(c: Ctx):
    u = c.user.id
    d = await get_user_doc(u) or {}
    on = d.get("rob_alerts", True)
    text = fmt("⚙️ <b>Settings</b>\n\n🆔 Your ID: <code>{u}</code>\n🚨 Robbery alerts (DM): {s}", u=u, s="On" if on else "Off")
    rows = [[btn("🚨 Toggle robbery alerts", f"set:robalert:{u}")], nav(u, "home")]
    return text, kb(*rows)


@panel("mgmt")
async def p_mgmt(c: Ctx):
    u = c.user.id
    me = await c.bot.get_me()
    if not is_group(c.chat):
        text = fmt("🛡️ <b>Management</b>\n\nAdd KAWAII to your group as an <b>administrator</b>, then use /settings there.")
        rows = [[btn("➕ Add to group", url=f"https://t.me/{me.username}?startgroup=true&admin=delete_messages+restrict_members+pin_messages+invite_users+change_info", style="success")],
                nav(u, "home")]
        return text, kb(*rows)
    from ..services.moderation import can
    if not await can(c.bot, c.chat.id, u, "welcome"):
        return fmt("🚫 Only group admins can open management."), kb(nav(u, "home"))
    return await settings_panel(c)


async def settings_panel(c: Ctx):
    from ..services import groups
    from ..services.welcome import get_cfg
    gid, u = c.chat.id, c.user.id
    gs = await groups.get_gs(gid, fresh=True)
    wc = await get_cfg(gid)
    q = await quiz.effective(gid)
    flag = lambda b: "✅" if b else "❌"
    text = fmt("🛡️ <b>Group settings</b>\n\n🚫 Anti-spam: {a}\n🔗 Anti-link: {l}\n👋 Welcome: {w} (media: {m})\n🥀 Goodbye: {g}\n"
               "🧠 Auto quiz: {q}\n📜 Rules set: {r}\n🔒 Locks: {lk}\n⚠️ Warn limit: {wl} ({wa})",
               a=flag(gs["antispam"]["enabled"]), l=flag(gs["antilink"]["enabled"]), w=flag(wc["enabled"]),
               m=flag(bool(wc["media"])), g=flag(wc["goodbye_enabled"]), q=flag(q["enabled"]),
               r=flag(bool(gs["rules"])), lk=", ".join(gs["locks"]) or "none", wl=gs["warn_limit"], wa=gs["warn_action"])
    rows = [
        [btn("🚫 Anti-spam", f"gs:antispam:{u}"), btn("🔗 Anti-link", f"gs:antilink:{u}")],
        [btn("👋 Welcome", f"gs:welcome:{u}"), btn("🥀 Goodbye", f"gs:goodbye:{u}")],
        [btn("🧠 Auto quiz", f"gs:quiz:{u}"), btn("⚙️ Quiz settings", f"gs:quizset:{u}")],
        [btn("🔄 Refresh", f"gs:refresh:{u}"), btn("🏠 Home", f"nav:home:{u}", style="primary")],
    ]
    return text, kb(*rows)


@panel("lb")
async def p_lb(c: Ctx):
    u = c.user.id
    rows = [
        [btn("💴 Richest", f"lbv:g:richest:{u}"), btn("🏘️ Groups", f"lbv:g:groups:{u}")],
        [btn("🛡️ Survivors", f"lbv:g:survivors:{u}"), btn("🧭 Explorers", f"lbv:g:explorers:{u}")],
        [btn("🏴‍☠️ Robbers", f"lbv:g:robbers:{u}"), btn("🧠 Quiz", f"lbv:g:quiz:{u}")],
        [btn("⚡ Active", f"lbv:g:active:{u}"), btn("🌸 Season", f"lbv:g:season:{u}")],
    ]
    if is_group(c.chat):
        rows.append([btn("— this group —", f"noop:{u}")])
        rows += [
            [btn("💴 Richest", f"lbv:l:richest:{u}"), btn("⚡ Active", f"lbv:l:active:{u}"), btn("🏆 Overall", f"lbv:l:overall:{u}")],
            [btn("🏴‍☠️ Robbers", f"lbv:l:robbers:{u}"), btn("🧭 Explorers", f"lbv:l:explorers:{u}")],
            [btn("🛡️ Survival", f"lbv:l:survivors:{u}"), btn("🧠 Quiz", f"lbv:l:quiz:{u}")],
        ]
    rows.append(nav(u, "home"))
    return fmt("🏆 <b>Leaderboards</b>\n\nPick a ranking:"), kb(*rows)


@panel("tx")
async def p_tx(c: Ctx):
    u = c.user.id
    rows_ = await list_transactions(u, c.page)
    if not rows_:
        body = fmt("No transactions yet.")
    else:
        lines = []
        for r in rows_:
            sign = "+" if r["delta"] >= 0 else "−"
            lines.append(f"{r['created_at'].strftime('%d %b %H:%M')} · {sign}{n(abs(r['delta']))} · {esc(r['kind'])}")
        body = "\n".join(lines)
    text = fmt("🧾 <b>Transactions</b> (page {p})\n\n", p=c.page + 1) + body
    pager = []
    if c.page > 0:
        pager.append(btn("⬅️ Prev", f"txp:{c.page - 1}:{u}"))
    if len(rows_) == 10:
        pager.append(btn("Next ➡️", f"txp:{c.page + 1}:{u}"))
    return text, kb(pager, nav(u, "wallet"))


@panel("inv")
async def p_inv(c: Ctx):
    return await economy.inventory_text(c.user.id), kb(nav(c.user.id, "wallet"))


@panel("wanted")
async def p_wanted(c: Ctx):
    return await economy.wanted_text(), kb(nav(c.user.id, "wallet", "wanted"))


@panel("robstatus")
async def p_robstatus(c: Ctx):
    return await economy.rob_status(c.user.id), kb(nav(c.user.id, "wallet", "robstatus"))


@panel("explore")
async def p_explore(c: Ctx):
    s = await get_settings()
    u = c.user.id
    locs = list(s["explore_locations"].items())
    rows = [[btn(f"{v['emoji']} {v['name']}", f"ex:{k}:{u}") for k, v in locs[i:i + 2]] for i in range(0, len(locs), 2)]
    rows.append(nav(u, "wallet"))
    return fmt("🧭 <b>Explore</b>\n\nChoose a location. You may find Yen, collectibles or nothing!"), kb(*rows)


@panel("missions")
async def p_missions(c: Ctx):
    u = c.user.id
    prog = await mission_progress(u)
    lines, rows = [], []
    for m in prog:
        mark = "✅" if m["claimed"] else ("🎁" if m["complete"] else "▫️")
        lines.append(f"{mark} {esc(m['name'])} — {m['done']}/{m['target']} · 💴 {n(m['reward'])}")
        if m["complete"] and not m["claimed"]:
            rows.append([btn(f"🎁 Claim: {m['name']}"[:32], f"ms:{m['id']}:{u}", style="success")])
    rows.append(nav(u, "wallet", "missions"))
    return fmt("📜 <b>Daily missions</b> (reset 00:00 UTC)\n\n") + "\n".join(lines), kb(*rows)


@panel("ach")
async def p_ach(c: Ctx):
    s = await get_settings()
    d = await get_user_doc(c.user.id) or {}
    have, st = set(d.get("achievements", [])), d.get("stats", {})
    lines = []
    for a in s["achievements"]:
        done = a["id"] in have
        prog = "" if done else f" ({min(st.get(a['stat'], 0), a['target'])}/{a['target']})"
        lines.append(f"{'🏅' if done else '▫️'} {esc(a['name'])}{prog} · 💴 {n(a['reward'])}")
    return fmt("🏅 <b>Achievements</b>\n\n") + "\n".join(lines), kb(nav(c.user.id, "wallet"))
        
