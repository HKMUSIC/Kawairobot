"""Static content + owner-configurable defaults."""

WORK_JOBS = [
    {"name": "Ramen Shop Helper", "min": 200, "max": 600},
    {"name": "Delivery Rider", "min": 250, "max": 700},
    {"name": "Shrine Maiden Assistant", "min": 300, "max": 800},
    {"name": "Arcade Attendant", "min": 200, "max": 650},
    {"name": "Manga Translator", "min": 350, "max": 900},
]

EXPLORE_LOCATIONS = {
    "forest": {"emoji": "🌲", "name": "Forest", "yen": [300, 1200],
               "weights": {"yen": 45, "collectible": 20, "special": 3, "nothing": 32}},
    "haunted": {"emoji": "👻", "name": "Haunted House", "yen": [200, 2000],
                "weights": {"yen": 35, "collectible": 20, "special": 6, "nothing": 39}},
    "temple": {"emoji": "⛩️", "name": "Ancient Temple", "yen": [400, 1600],
               "weights": {"yen": 40, "collectible": 25, "special": 5, "nothing": 30}},
    "ocean": {"emoji": "🌊", "name": "Ocean", "yen": [250, 1400],
              "weights": {"yen": 42, "collectible": 22, "special": 4, "nothing": 32}},
    "island": {"emoji": "🏝️", "name": "Secret Island", "yen": [500, 2500],
               "weights": {"yen": 40, "collectible": 20, "special": 8, "nothing": 32}},
}

SPECIAL_MULTIPLIER = [3, 6]

COLLECTIBLES = [
    {"id": "sakura_petal", "emoji": "🌸", "name": "Sakura Petal", "w": 50},
    {"id": "lucky_coin", "emoji": "🪙", "name": "Lucky Coin", "w": 30},
    {"id": "old_scroll", "emoji": "📜", "name": "Old Scroll", "w": 25},
    {"id": "jade_charm", "emoji": "🧿", "name": "Jade Charm", "w": 10},
    {"id": "spirit_lantern", "emoji": "🏮", "name": "Spirit Lantern", "w": 8},
    {"id": "dragon_scale", "emoji": "🐉", "name": "Dragon Scale", "w": 3},
]

MISSIONS = [
    {"id": "explore_3", "name": "Explore 3 times", "event": "explore", "target": 3, "reward": 600},
    {"id": "work_2", "name": "Work 2 times", "event": "work", "target": 2, "reward": 400},
    {"id": "quiz_1", "name": "Answer 1 quiz correctly", "event": "quiz_correct", "target": 1, "reward": 500},
    {"id": "game_2", "name": "Play 2 arcade games", "event": "game_played", "target": 2, "reward": 500},
    {"id": "rob_1", "name": "Pull off 1 robbery", "event": "rob_success", "target": 1, "reward": 400},
]

ACHIEVEMENTS = [
    {"id": "explorer_10", "name": "Treasure Hunter", "stat": "explores", "target": 10, "reward": 500},
    {"id": "explorer_100", "name": "Legendary Explorer", "stat": "explores", "target": 100, "reward": 5000},
    {"id": "robber_5", "name": "Sticky Fingers", "stat": "robs_success", "target": 5, "reward": 1000},
    {"id": "quiz_10", "name": "Big Brain", "stat": "quiz_correct", "target": 10, "reward": 1500},
    {"id": "killer_5", "name": "Reaper", "stat": "kills", "target": 5, "reward": 1000},
    {"id": "games_25", "name": "Arcade Regular", "stat": "games_played", "target": 25, "reward": 1000},
    {"id": "rare_5", "name": "Lucky Charm", "stat": "rare_finds", "target": 5, "reward": 2000},
]

TRUTHS = [
    "What's the most embarrassing thing you've done in a group chat?",
    "What's your biggest irrational fear?",
    "Which anime character would you honestly date?",
    "What's the last lie you told?",
    "What's a talent you secretly wish you had?",
    "Who was your first crush (initials are fine)?",
    "What's the weirdest food combo you actually enjoy?",
    "What's the most childish thing you still do?",
    "Which song do you secretly love but never admit?",
    "What's your most used emoji and why?",
    "What's the worst gift you ever gave?",
    "If you could swap lives with someone here for a day, who?",
    "What's the longest you've gone without showering?",
    "What's a rule you always break?",
    "What was your most cringe phase?",
]

DARES = [
    "Send a voice note singing the chorus of your favourite song.",
    "Change your profile photo to a cute animal for one hour.",
    "Type the next 3 messages using only emojis.",
    "Send a selfie making your silliest face.",
    "Say something nice about every active member right now.",
    "Write a haiku about the person above you.",
    "Do 10 jumping jacks and send proof (a voice note of counting is fine).",
    "Speak only in questions for the next 5 messages.",
    "Send the 5th photo in your gallery (SFW!).",
    "Compliment the admin in the most dramatic way possible.",
    "Write a 2-line love poem about instant noodles.",
    "Talk like a pirate for the next 5 minutes.",
    "Set your status to 'I love KAWAII' for 30 minutes.",
    "Describe your day as an anime opening narration.",
    "Send a sticker that best describes your mood.",
]

WOULD_YOU_RATHER = [
    ("Be able to fly", "Be invisible"),
    ("Live in an anime world", "Live in a fantasy game world"),
    ("Never use social media again", "Never watch a video again"),
    ("Always be 10 minutes late", "Always be 20 minutes early"),
    ("Have unlimited ramen", "Have unlimited pizza"),
    ("Speak every language", "Talk to animals"),
    ("Lose your phone for a month", "Lose your wallet for a month"),
    ("Be the strongest hero", "Be the smartest detective"),
    ("Read minds", "See the future"),
    ("Live by the beach", "Live in the mountains"),
    ("Have a pet dragon", "Have a pet robot"),
    ("Only eat sweet food", "Only eat spicy food"),
    ("Time travel to the past", "Time travel to the future"),
    ("Be famous but broke", "Be rich but unknown"),
    ("Always have to sing", "Always have to dance"),
]

HANGMAN_WORDS = [
    "telegram", "python", "kawaii", "sakura", "samurai", "origami", "ramen", "sushi", "dragon", "castle",
    "rocket", "guitar", "jungle", "planet", "island", "whisper", "treasure", "lantern", "festival", "ninja",
    "rainbow", "thunder", "library", "mystery", "journey", "village", "volcano", "diamond", "penguin", "pyramid",
    "lighthouse", "butterfly", "waterfall", "adventure", "umbrella", "chocolate", "universe", "bicycle",
]

# (emoji clue, accepted answers)
EMOJI_QUIZ = [
    ("🦁👑", ["lion king", "the lion king"]),
    ("🕷️🧑", ["spider man", "spiderman", "spider-man"]),
    ("❄️👸⛄", ["frozen"]),
    ("🐠🔍", ["finding nemo", "nemo"]),
    ("🧙‍♂️⚡", ["harry potter"]),
    ("🦇🌃", ["batman", "the dark knight"]),
    ("🚢🧊💔", ["titanic"]),
    ("🦈🏖️", ["jaws"]),
    ("🧞‍♂️🪔", ["aladdin"]),
    ("🐀👨‍🍳", ["ratatouille"]),
    ("🌊👧🐓", ["moana"]),
    ("🦖🏝️", ["jurassic park", "jurassic world"]),
    ("🍥🦊🍜", ["naruto"]),
    ("💀📓🍎", ["death note"]),
    ("🏴‍☠️👒🍖", ["one piece"]),
    ("⚔️👹🎍", ["demon slayer", "kimetsu no yaiba"]),
    ("🐉🔮🟠", ["dragon ball", "dragon ball z"]),
    ("⚡🐭🔴", ["pokemon", "pokémon", "pikachu"]),
]

# (clues, accepted answers)
CHARACTERS = [
    (["Orange-clad ninja", "Dreams of becoming Hokage", "Has a nine-tailed fox sealed inside"], ["naruto", "naruto uzumaki"]),
    (["Rubber body", "Straw hat", "Wants to be King of the Pirates"], ["luffy", "monkey d luffy", "monkey d. luffy"]),
    (["Saiyan raised on Earth", "Loves fighting strong opponents", "Famous for the Kamehameha"], ["goku", "son goku"]),
    (["Genius student with a mysterious notebook", "Calls himself Kira"], ["light", "light yagami", "yagami light"]),
    (["Eccentric detective", "Loves sweets", "Sits in a strange crouch"], ["l", "l lawliet"]),
    (["Electric mouse", "Best friend of Ash", "Says its own name"], ["pikachu"]),
    (["Demon slayer with a scar on his forehead", "Carries his sister in a box"], ["tanjiro", "tanjiro kamado"]),
    (["Blindfolded sorcerer", "Self-proclaimed strongest", "Teacher at Tokyo Jujutsu High"], ["gojo", "satoru gojo", "gojo satoru"]),
    (["Short but called humanity's strongest soldier", "Obsessed with cleanliness"], ["levi", "levi ackerman", "rivaille"]),
    (["Young telepath", "Loves peanuts", "Adopted by a spy"], ["anya", "anya forger"]),
]

_SC_NOTE = "Quiz banks live in data/questions.py (seeded into Firestore)."

DEFAULT_SETTINGS = {
    # --- economy ---
    "welcome_bonus": 5000,
    "daily_min": 1000, "daily_max": 2000,
    "weekly_min": 10000, "weekly_max": 20000,
    "work_cooldown": 3600, "work_daily_limit": 8, "work_jobs": WORK_JOBS,
    "explore_cooldown": 1800, "explore_daily_limit": 12,
    "explore_locations": EXPLORE_LOCATIONS,
    "game_reward_cap_daily": 5000,
    # --- robbery ---
    "rob_tax": 0.012, "rob_cooldown": 600, "rob_daily_limit": 10, "rob_max_amount": 50000,
    "rob_min_victim_balance": 500, "rob_success_chance": 0.5,
    "rob_auto_min_pct": 0.05, "rob_auto_max_pct": 0.20,
    "rob_pair_cooldown": 3600, "rob_victim_daily_limit": 5,
    # --- survival ---
    "shield_1d": 5000, "shield_2d": 9000, "revive_self": 3000, "revive_friend": 4000, "kill_cooldown": 300,
    "bounty_min": 1000,
    # --- game rewards (all owner-configurable via /setreward) ---
    "reward_rps_win": 150, "reward_hangman_win": 300, "reward_wordchain_win": 400,
    "reward_bingo_win": 600, "reward_mafia_win": 500, "reward_textquiz_win": 300,
    "reward_quiz_manual": 300, "reward_chess_win": 400, "reward_chess_bot_win": 200,
    "manual_quiz_seconds": 300,
    # --- quiz defaults (groups can override within the caps) ---
    "quiz_default_interval_min": 30, "quiz_default_duration_min": 15, "quiz_default_difficulty": "mixed",
    "quiz_default_reward": 500, "quiz_default_bonus": 250,
    "quiz_reward_max": 2000, "quiz_bonus_max": 1000,
    # --- misc ---
    "maintenance": False,
    "missions": MISSIONS,
    "achievements": ACHIEVEMENTS,
}
