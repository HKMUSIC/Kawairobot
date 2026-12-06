# 🌸 KAWAII — Telegram bot, Phase 1

[![Deploy on Railway](https://railway.com/button.svg)](https://railway.com/new/template?template=https://github.com/HKMUSIC/Kawairobot)

Python 3.12+ · aiogram 3 · Cloud Firestore (Admin SDK, **no Firebase Storage**) · Bot API 10.x Rich Messages + 9.4 coloured buttons.

> **Status: complete code, NOT yet run against live Telegram/Firestore.** The pure logic (small-caps font, tax,
> bingo/RPS/mafia rules, question bank, quiz schedule maths) is unit-tested (`pytest`, 12 tests) and every module
> imports cleanly against aiogram 3.34. Wallet transactions, the scheduler, moderation and all handlers still need
> the integration pass in `tests/INTEGRATION_CHECKLIST.md`. Do not call it production-ready until that passes.

## 1. Credentials you must provide (nothing is hard-coded)
| Env var | Where to get it |
|---|---|
| `BOT_TOKEN` | Telegram → @BotFather → `/newbot` (or `/token`) |
| `OWNER_TELEGRAM_ID` | Your numeric ID (message @userinfobot). Username is never used. |
| `FIREBASE_CREDENTIALS_PATH` or `FIREBASE_CREDENTIALS_JSON` | Firebase Console → Project settings → Service accounts → **Generate new private key** |

## 2. Firebase setup (Database only)
1. Firebase Console → create project → **Build → Firestore Database → Create database** (production mode).
   Do **not** enable Storage.
2. Deploy indexes + deny-all client rules: `firebase deploy --only firestore:indexes,firestore:rules`
   (files: `firestore.indexes.json`, `firestore.rules`). Missing index errors in the logs include a one-click creation link as well.
3. Seed the quiz bank: `python -m scripts.seed_questions` (≈400 questions: computed math, general knowledge, anime). Add your own
   verified ones with `--file extra.json`. Math answers are computed in code; static facts were chosen as well-known; **review them**.

## 3. BotFather configuration
- `/setprivacy` → **Disable** (needed for anti-spam/anti-link/filters, word chain and text games in groups).
- `/setjoingroups` → Enable. `/setcommands` → paste the list from `docs/COMMANDS.txt`.
- Make the bot **admin** in groups with: delete messages, restrict members, (pin, invite optional).
- Custom button emoji only work for eligible bots: set `CUSTOM_EMOJI_JSON`; normal emoji are always the fallback.
  If your Bot API server rejects `style`, set `BUTTON_STYLES=false`.

## 4. Run
```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env   # fill it in
python run.py
```
Docker: `docker compose up -d --build` (mount `serviceAccountKey.json`). Run **one** instance (long polling).
Jobs live in Firestore, so restarts neither lose nor duplicate quizzes.

## 4b. Rich Messages (Bot API 10.1+)
Every game, the menus, the quiz and the group welcome are drawn as Rich Messages (tables, quotes, collapsible blocks, progress bars).
`/start` streams the intro with `sendRichMessageDraft` and lands with a confetti `message_effect_id` (private chats, new players).
- Implemented in `kawaii/rich.py` (transport) and `kawaii/richfmt.py` (pure HTML builders, unit-tested). The three API methods are declared
  there, so it does not depend on a specific aiogram release.
- If the server rejects rich messages the bot degrades to classic HTML messages by itself. `RICH_MESSAGES=false` forces that.
- `WELCOME_PHOTO` (file_id or https URL) adds a banner to the `/start` card; `WELCOME_EFFECT_ID` changes/removes the effect.
- Icons: plain Unicode emoji everywhere. Custom (premium) emoji ids are NOT needed and not used.
- Classic text from services (wallet, profile, status...) is auto-upgraded: first bold line -> heading, `label: value` runs -> table.
- Moderation/owner command replies are still classic messages.

## 4c. Deploy on Railway

[![Deploy on Railway](https://railway.com/button.svg)](https://railway.com/new/template?template=https://github.com/HKMUSIC/Kawairobot)

One click: press the button above, fill in the variables below, deploy.

Or manually:
1. Push this repo to GitHub, then Railway -> **New Project -> Deploy from GitHub repo**. `railway.json` + `Dockerfile` are picked up automatically.
2. Service -> **Variables**, add:
   - `BOT_TOKEN`, `OWNER_TELEGRAM_ID`
   - `FIREBASE_CREDENTIALS_JSON` = the whole service-account JSON pasted as one line (do not upload the key file to GitHub)
   - optional: `RICH_MESSAGES`, `ICON_STYLE`, `WELCOME_PHOTO`, `WELCOME_EFFECT_ID`, `LOG_LEVEL`
3. It is a long-polling worker: no port, no domain needed. Keep **one replica** (two instances would fight over updates).
4. Watch **Deployments -> Logs** for `KAWAII running as @yourbot`.

## 5. What is implemented
Registration + one-time 5,000 Yen bonus (idempotent ledger id `welcome_<uid>`), approved welcome message, menus with
Back/Home/Refresh, wallet/ledger/transactions, daily/weekly (UTC period keys), work, explore (5 locations, collectibles),
robbery (all 4 formats, 1.2 % tax rounded half-up, shields, cooldowns, per-pair/victim/day limits, atomic transfer),
bounty/wanted, missions, achievements, inventory, survival (kill/revive self+friend paid/shield/status/survivors, per-group),
12 arcade entries, DIMAAG KI GHANTI (persistent schedule, first-correct-wins transaction, expiry reveal, one attempt per user),
global/group leaderboards + season + weekly group-war standings, full moderation set, welcome/goodbye with media `file_id`,
owner dashboard (19 sections), owner config commands, `/adjust` audited balance changes, broadcast with confirmation, backup.

## 6. Design decisions & honest limitations
- **Quiz rewards are capped by the owner** (`quiz_reward_max/bonus_max`) so group admins cannot print Yen.
- **One answer attempt per player per quiz question** (otherwise 4 options can be brute-forced).
- Game rewards go through a per-user **daily cap** (`game_reward_cap_daily`) to limit collusion farming.
- Fast arcade sessions (RPS, hangman, word chain, bingo, mafia, WYR, text quizzes) are **in memory**: a restart ends them
  (rewards/results already paid stay). Quiz/DKG sessions are persistent.
- Word Chain accepts any alphabetic word unless you provide `WORDLIST_PATH` (one word per line) for dictionary checks.
- Mafia needs every player to have started the bot in private (Telegram rule); it cancels and tells you who hasn't.
- Redis is not used (cooldowns/locks are Firestore-backed). Add it later if throughput requires.
- Group wars: weekly points + `/groupwar` standings only; **no automatic prize payout**. No shop/`shop_items` commands (not in the command list).
- "Group richest" reads up to 500 known members' wallets (fine for normal groups).
- Welcome custom text is plain text (HTML-escaped) with variables; it is not re-styled.
- Users appear in "random robbery" / survivors lists only after the bot has seen them speak or join.
- `/backup` exports core collections as gzip JSONL to Telegram (≤ 49 MB). For big databases use a managed Firestore export.
- Ledger "immutability" is by design (the code only ever creates ledger docs); Firestore cannot enforce it against the Admin SDK.
- Yen is virtual only; no wagering and no cash-out anywhere.

See `docs/FIRESTORE.md` for collections and `tests/INTEGRATION_CHECKLIST.md` for the live test plan.
