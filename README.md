<div align="center">

<img src="assets/banner.jpg" alt="KAWAII banner" width="100%">

# 🌸 ᴋᴀᴡᴀɪɪ

### An anime-styled Telegram economy & arcade bot — Yen, robberies, survival, quizzes, chess and more

<p>
  <img src="https://img.shields.io/badge/Python-3.12+-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/aiogram-3.x-2CA5E0?style=for-the-badge&logo=telegram&logoColor=white" alt="aiogram">
  <img src="https://img.shields.io/badge/Firestore-Database-FFCA28?style=for-the-badge&logo=firebase&logoColor=black" alt="Firestore">
  <img src="https://img.shields.io/badge/Bot%20API-10.x%20Rich%20Messages-ff69b4?style=for-the-badge" alt="Rich Messages">
</p>

<p>
  <a href="https://railway.com/new/template?template=https://github.com/HKMUSIC/Kawairobot"><img src="https://railway.com/button.svg" alt="Deploy on Railway" height="40"></a>
</p>

<p>
  <a href="#-features">Features</a> ·
  <a href="#-chess">Chess</a> ·
  <a href="#-quick-start">Quick start</a> ·
  <a href="#-deploy-on-railway">Deploy</a> ·
  <a href="#-project-structure">Structure</a> ·
  <a href="#-design-decisions--limitations">Limitations</a>
</p>

</div>

> [!NOTE]
> **Status: complete code, not yet run against live Telegram/Firestore.** The pure logic (small-caps font, tax, bingo/RPS/mafia rules,
> question bank, quiz schedule maths, chess engine) is unit-tested with `pytest`, and every module imports cleanly against aiogram 3.x.
> Wallet transactions, the scheduler, moderation and all handlers still need the integration pass in
> [`tests/INTEGRATION_CHECKLIST.md`](tests/INTEGRATION_CHECKLIST.md). Do not call it production-ready until that passes.

---

## ✨ Features

<table>
<tr>
<td width="50%" valign="top">

### 💴 Yen economy
- One-time **5,000 Yen** welcome bonus
- Wallet, ledger & transaction history
- `/daily` · `/weekly` · `/work` · `/explore`
- 5 explore locations with collectibles
- Audited `/adjust` for the owner

</td>
<td width="50%" valign="top">

### 🏴‍☠️ Robbery & survival
- 4 robbery formats, **1.2 %** tax, shields, cooldowns
- Bounties & wanted list
- `/kill` · `/revive` · `/shield 1d|2d`
- Survivors list, per group

</td>
</tr>
<tr>
<td valign="top">

### 🎮 Arcade (13 games)
- ♟️ **Chess** · ✂️ RPS · 🔤 Hangman · 🔗 Word Chain
- 🎱 Bingo · 🕵️ Mafia · 🤔 Would You Rather · 🎭 Truth or Dare
- 🧠 Quiz · 🎌 Anime Quiz · 😀 Emoji Quiz · 👤 Guess the Character
- **DIMAAG KI GHANTI** — scheduled quiz, first correct answer wins

</td>
<td valign="top">

### 🏆 Ranks & progress
- Global / group leaderboards
- Monthly season + weekly **group war**
- Missions & achievements
- Inventory of collectibles

</td>
</tr>
<tr>
<td valign="top">

### 🛡️ Moderation
- ban / mute / warn / purge
- Anti-spam, anti-link, word filters
- Lock / unlock, rules, logs
- Welcome & goodbye with media

</td>
<td valign="top">

### 👑 Owner tools
- 19-section dashboard
- `/setreward`, `/settax`, `/setdaily` …
- Broadcast with confirmation
- `/backup` as gzip JSONL

</td>
</tr>
</table>

### 🎨 Looks
Everything is drawn as a **Rich Message** (Bot API 10.1+): tables, quotes, collapsible blocks and progress bars, with coloured buttons
(Bot API 9.4) and small-caps text. If the server rejects rich messages, the bot quietly falls back to classic HTML messages.

---

## ♟️ Chess

<div align="center">
<img src="assets/kawaii_guitar.jpg" alt="KAWAII" width="260">
</div>

| Command | What happens |
|---|---|
| `/chess` | Match against the bot (you play White) |
| `/chess @user` · `/chess <id>` | Match against that player (colours are a coin flip) |
| reply to someone with `/chess` | Match against the person you replied to |

**How to play** — tap a piece (it turns 🟩 green), its legal squares show a 🔵 dot (captures are 🟥 red), tap a dot to move.
Pawn promotion shows a Q / R / B / N picker.

```
 ♜ ♞ ♝ ♛ ♚ ♝ ♞ ♜
 ♟ ♟ ♟ ♟ ♟ ♟ ♟ ♟
 · ⠀ · ⠀ · ⠀ · ⠀      ← the board is the inline keyboard
 ⠀ · ⠀ · ⠀ · ⠀ ·
 ...
 [ 🔄 Flip Board ] [ 🕘 Undo ]
 [ ❌ Finish Game ]
 [ ⚪ Name  vs  Name ⚫ ]   ← always the last row
```

- **Flip Board** turns the board around · **Undo** takes back your move (vs bot: your move + its reply) · **Finish Game** asks for confirmation
  (players resign, a group admin just closes the game).
- The last row shows who is playing; tap it to see whose turn it is.
- Full rules: castling, en passant, promotion, check / checkmate / stalemate, threefold repetition, 50-move rule, insufficient material.
- Rewards via `/setreward chess_win 400` and `/setreward chess_bot_win 200` — paid only for games of **10+ plies**, daily cap still applies.
- Idle games close after 30 minutes; `/endgame` closes them too. The engine is pure Python (`games/chess_engine.py`), verified with perft.

---

## 🚀 Quick start

### 1 · Credentials (nothing is hard-coded)

| Env var | Where to get it |
|---|---|
| `BOT_TOKEN` | Telegram → [@BotFather](https://t.me/BotFather) → `/newbot` (or `/token`) |
| `OWNER_TELEGRAM_ID` | Your numeric ID (message [@userinfobot](https://t.me/userinfobot)). Username is never used. |
| `FIREBASE_CREDENTIALS_PATH` or `FIREBASE_CREDENTIALS_JSON` | Firebase Console → Project settings → Service accounts → **Generate new private key** |

### 2 · Firebase (Database only)

1. Firebase Console → create project → **Build → Firestore Database → Create database** (production mode). Do **not** enable Storage.
2. Deploy indexes + deny-all client rules: `firebase deploy --only firestore:indexes,firestore:rules`
   (files: `firestore.indexes.json`, `firestore.rules`). A missing-index error in the logs includes a one-click creation link.
3. Seed the quiz bank: `python -m scripts.seed_questions` (≈400 questions: computed math, general knowledge, anime).
   Add your own verified ones with `--file extra.json`. Math answers are computed in code; static facts were chosen as well-known — **review them**.

### 3 · BotFather

- `/setprivacy` → **Disable** (needed for anti-spam / anti-link / filters, word chain and text games in groups).
- `/setjoingroups` → Enable. `/setcommands` → paste the list from [`docs/COMMANDS.txt`](docs/COMMANDS.txt).
- Make the bot **admin** in groups with: delete messages, restrict members (pin, invite optional).
- Custom button emoji only work for eligible bots: set `CUSTOM_EMOJI_JSON`; normal emoji are always the fallback.
  If your Bot API server rejects `style`, set `BUTTON_STYLES=false`.

### 4 · Run

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                   # fill it in
python run.py
```

Docker: `docker compose up -d --build` (mount `serviceAccountKey.json`). Run **one** instance (long polling).
Jobs live in Firestore, so restarts neither lose nor duplicate quizzes.

---

## 💌 Rich Messages (Bot API 10.1+)

<div align="center">
<img src="assets/kawaii_portrait.jpg" alt="KAWAII" width="240">
</div>

Every game, the menus, the quiz and the group welcome are Rich Messages. `/start` streams the intro with `sendRichMessageDraft`
and lands with a confetti `message_effect_id` (private chats, new players).

- Transport in `kawaii/rich.py`, pure HTML builders in `kawaii/richfmt.py` (unit-tested). The three API methods are declared there,
  so it does not depend on a specific aiogram release.
- Rejected by the server? The bot degrades to classic HTML messages by itself. `RICH_MESSAGES=false` forces that.
- `WELCOME_PHOTO` (file_id or https URL) adds a banner to the `/start` card; `WELCOME_EFFECT_ID` changes or removes the effect.
- Icons are plain Unicode emoji everywhere — no premium emoji ids needed.
- Classic text from services (wallet, profile, status…) is auto-upgraded: first bold line → heading, `label: value` runs → table.
- Moderation / owner command replies are still classic messages.

---

## 🚂 Deploy on Railway

[![Deploy on Railway](https://railway.com/button.svg)](https://railway.com/new/template?template=https://github.com/HKMUSIC/Kawairobot)

1. Push this repo to GitHub → Railway **New Project → Deploy from GitHub repo**. `railway.json` + `Dockerfile` are picked up automatically.
2. Service → **Variables**:
   - `BOT_TOKEN`, `OWNER_TELEGRAM_ID`
   - `FIREBASE_CREDENTIALS_JSON` = the whole service-account JSON pasted as one line (never upload the key file to GitHub)
   - optional: `RICH_MESSAGES`, `ICON_STYLE`, `WELCOME_PHOTO`, `WELCOME_EFFECT_ID`, `LOG_LEVEL`
3. It is a long-polling worker: no port, no domain. Keep **one replica** (two instances would fight over updates).
4. Watch **Deployments → Logs** for `KAWAII running as @yourbot`.

---

## 🗂️ Project structure

```
Kawairobot/
├── run.py                  # entry point
├── kawaii/                 # core: config, db, rich transport, ui helpers, middlewares
├── handlers/               # user, arcade, chess, moderation, owner, welcome, panels
├── services/               # wallet, economy, quiz, survival, leaderboard, scheduler …
├── games/                  # pure game logic: engine.py (bingo/RPS/hangman), chess_engine.py
├── data/                   # content defaults, question bank
├── scripts/                # seed_questions, restore_backup
├── assets/                 # banner & images, intro video
├── tests/                  # pytest suite + INTEGRATION_CHECKLIST.md
└── docs/                   # FIRESTORE.md, COMMANDS.txt
```

> The Dockerfile moves `handlers/ services/ data/ games/` into `kawaii/` at build time, so imports resolve as `kawaii.handlers…`.

---

## ✅ What is implemented

<details>
<summary><b>Open the full list</b></summary>

Registration + one-time 5,000 Yen bonus (idempotent ledger id `welcome_<uid>`), approved welcome message, menus with
Back/Home/Refresh, wallet/ledger/transactions, daily/weekly (UTC period keys), work, explore (5 locations, collectibles),
robbery (all 4 formats, 1.2 % tax rounded half-up, shields, cooldowns, per-pair/victim/day limits, atomic transfer),
bounty/wanted, missions, achievements, inventory, survival (kill/revive self+friend paid/shield/status/survivors, per-group),
13 arcade entries (including chess), DIMAAG KI GHANTI (persistent schedule, first-correct-wins transaction, expiry reveal, one attempt per user),
global/group leaderboards + season + weekly group-war standings, full moderation set, welcome/goodbye with media `file_id`,
owner dashboard (19 sections), owner config commands, `/adjust` audited balance changes, broadcast with confirmation, backup.

</details>

## ⚠️ Design decisions & limitations

<details>
<summary><b>Read before going live</b></summary>

- **Quiz rewards are capped by the owner** (`quiz_reward_max/bonus_max`) so group admins cannot print Yen.
- **One answer attempt per player per quiz question** (otherwise 4 options can be brute-forced).
- Game rewards go through a per-user **daily cap** (`game_reward_cap_daily`) to limit collusion farming.
- Fast arcade sessions (RPS, hangman, word chain, bingo, mafia, WYR, chess, text quizzes) are **in memory**: a restart ends them
  (rewards/results already paid stay). Quiz/DKG sessions are persistent.
- Word Chain accepts any alphabetic word unless you provide `WORDLIST_PATH` (one word per line) for dictionary checks.
- Mafia needs every player to have started the bot in private (Telegram rule); it cancels and tells you who hasn't.
- Redis is not used (cooldowns/locks are Firestore-backed). Add it later if throughput requires.
- Group wars: weekly points + `/groupwar` standings only; **no automatic prize payout**. No shop commands.
- "Group richest" reads up to 500 known members' wallets (fine for normal groups).
- Welcome custom text is plain text (HTML-escaped) with variables; it is not re-styled.
- Users appear in "random robbery" / survivors lists only after the bot has seen them speak or join.
- `/backup` exports core collections as gzip JSONL to Telegram (≤ 49 MB). For big databases use a managed Firestore export.
- Ledger "immutability" is by design (the code only ever creates ledger docs); Firestore cannot enforce it against the Admin SDK.
- Yen is virtual only; no wagering and no cash-out anywhere.

</details>

See [`docs/FIRESTORE.md`](docs/FIRESTORE.md) for collections and [`tests/INTEGRATION_CHECKLIST.md`](tests/INTEGRATION_CHECKLIST.md) for the live test plan.

<div align="center">

<br>

<sub>Made with 🌸 for anime-loving Telegram communities</sub>

</div>
