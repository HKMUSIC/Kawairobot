# Live test plan (use a test bot + a separate Firebase project)
Optional: run the Firestore emulator and set FIRESTORE_EMULATOR_HOST to test transactions without cost.

- [ ] Registration: /start → exactly 5,000; /start again → no bonus; ledger has one `welcome_<uid>`.
- [ ] /bal and /balance identical; /daily, /weekly once per period, independent; ledger rows exist.
- [ ] Rob: `/rob`, `/rob 2000`, reply `/rob`, reply `/rob 2000`; 2,000 → tax 24 → net 1,976; failed rob moves nothing; shield blocks; dead can't rob.
- [ ] Two accounts press the same robbery/revive/shield at once → no double spend, balances never negative.
- [ ] Survival: kill, self-revive (fee), friend-revive (friend charged), shield blocks kill+rob; status differs per group.
- [ ] Quiz: enable → question posts; wrong answer keeps it open; first correct wins once; two simultaneous correct → one reward; expiry reveals answer; restart mid-question keeps schedule.
- [ ] Moderation: normal user cannot ban/mute/warn; admin can; bot without rights gets a clear error; anonymous-admin message is refused.
- [ ] Welcome: /setmedia by replying to photo/GIF/video; new member sees clickable name + media; no Storage used.
- [ ] Every button works; Back/Home; another user pressing your menu is refused; repeated taps don't double-reward.
