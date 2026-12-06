# Firestore collections
IDs are deterministic where idempotency matters. All timestamps are UTC.

| Collection | Doc ID | Purpose |
|---|---|---|
| users | uid | profile, `stats.*` counters, `achievements[]`, `welcome_claimed`, `rob_alerts` |
| wallets | uid | `balance`, `total_earned`, `total_spent` (only changed via transactions) |
| wallet_transactions | `welcome_<uid>` / `daily_<uid>_<yyyymmdd>` / `quiz_<session>` / random | immutable ledger: delta, kind, balance_after, meta |
| daily_rewards / weekly_rewards | `<uid>_<day>` / `<uid>_<isoweek>` | claim records (duplicate prevention) |
| daily_caps | `<uid>_<day>` | game reward cap usage |
| user_actions | `u<uid>_<action>` | cooldown + daily-limit counters |
| groups | gid | title, score, active |
| group_settings | gid | antispam, antilink, filters, locks, rules, warn config, `quiz{}`, `quiz_counter`, `quiz_recent` |
| group_admins | `<gid>_<uid>` | authorised moderators + perms |
| moderation_logs | auto | actor, target, action, reason |
| warnings | `<gid>_<uid>` | count + last 10 reasons |
| welcome_configs | gid | text, media `{type,file_id}`, goodbye (no Storage involved) |
| survival_status | `<gid>_<uid>` | alive, kills, deaths, revives (per group) |
| shields | uid | `expires_at` (global) |
| robbery_logs, rob_pairs, rob_victim_daily | auto / `<robber>_<victim>` / `<victim>_<day>` | audit + abuse limits |
| bounties | auto | target, amount, active |
| exploration_runs | auto | explore history |
| user_inventory | `<uid>_<item>` | collectibles |
| user_missions | `<uid>_<day>` | counters + claimed |
| user_achievements | `<uid>_<id>` | unlocked achievements |
| user_group_stats | `<gid>_<uid>` | per-group stats, points, quiz points |
| season_stats / group_war_stats | `<season>_<uid>` / `<week>_<gid>` | seasonal + war points |
| quiz_questions | sha1 prefix | verified question bank |
| quiz_sessions / quiz_answers | auto / `<session>_<uid>` | persistent quiz state |
| game_results | auto | kill/revive records |
| scheduled_jobs | `quizpost_<gid>` / `quizexp_<session>` | persistent scheduler |
| owner_settings | `global`, `economy_stats` | all owner-configurable values |
