"""Pure game logic (unit-tested): bingo cards, RPS, hangman masking."""
from __future__ import annotations

import random

BEATS = {"r": "s", "p": "r", "s": "p"}
NAMES = {"r": "🪨 Rock", "p": "📄 Paper", "s": "✂️ Scissors"}


def rps_winner(a: str, b: str) -> int:
    """0 draw, 1 if a wins, 2 if b wins."""
    if a == b:
        return 0
    return 1 if BEATS[a] == b else 2


def make_card(rng: random.Random | None = None, pool: int = 50) -> list[list[int | None]]:
    rng = rng or random
    nums = rng.sample(range(1, pool + 1), 24)
    flat = nums[:12] + [None] + nums[12:]
    return [flat[i * 5:(i + 1) * 5] for i in range(5)]


def card_has_bingo(card, called: set[int]) -> bool:
    mark = [[(c is None or c in called) for c in row] for row in card]
    lines = mark + [list(col) for col in zip(*mark)]
    lines.append([mark[i][i] for i in range(5)])
    lines.append([mark[i][4 - i] for i in range(5)])
    return any(all(line) for line in lines)


def card_text(card, called: set[int]) -> str:
    out = []
    for row in card:
        out.append(" ".join("★ " if c is None else (f"✔{c:02d}" if c in called else f" {c:02d}") for c in row))
    return "\n".join(out)


def mask_word(word: str, guessed: set[str]) -> str:
    return " ".join(ch.upper() if ch in guessed else "_" for ch in word)


def norm(s: str) -> str:
    return "".join(ch for ch in s.lower() if ch.isalnum() or ch == " ").strip()


def mafia_roles(n: int, rng: random.Random | None = None) -> list[str]:
    rng = rng or random
    mafia = max(1, n // 4)
    roles = ["mafia"] * mafia + ["doctor", "detective"] + ["villager"] * (n - mafia - 2)
    rng.shuffle(roles)
    return roles


def mafia_winner(roles: dict[int, str], alive: set[int]) -> str | None:
    m = sum(1 for u in alive if roles[u] == "mafia")
    v = len(alive) - m
    if m == 0:
        return "village"
    if m >= v:
        return "mafia"
    return None
