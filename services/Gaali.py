"""Rage-mode gaali book: spots abusive words in group chat, remembers the phrases (short, no names) and feeds a few back
to Kawaii so she swears in the chat's own language. Detection is pure (testable); storage is one Firestore doc."""
from __future__ import annotations

import logging
import random
import re
from collections import deque

from ..db import col

log = logging.getLogger("kawaii.gaali")

# stems of common Hinglish / English swear words (roman script). Substring match on purpose (spelling varies a lot).
STEMS = ("madarch", "maderch", "behench", "bhench", "bhosd", "bhosad", "chutiya", "chutia", "chut ", "lund", "loda", "lauda",
         "gandu", "gaand", "gand ", "randi", "raand", "harami", "haramz", "kamin", "kutt", "kutiy", "saala", "saale", "sala ",
         "tatti", "jhaat", "jhant", "hijda", "bkl", "bsdk", "bhadwa", "bhadve", "chodu", "chod ", "chodna", "chudai", "chud ",
         "mc ", " loda ", "randi", "gand ke mote bal", "100 baap ke", " bc ", "mkc", "teri maa", "teri behan", "teri behen", "teri ma ", "maa ki", "behan ki", "behen ki",
         "fuck", "bitch", "bastard", "asshole", "dick", "motherf")
STEM_RE = re.compile("|".join(re.escape(s) for s in STEMS), re.I)
_NOISE = re.compile(r"https?://\S+|t\.me/\S+|@\w+|\d{5,}")
MAX_KEEP = 300
MAX_LEN = 48

_book: deque[str] = deque(maxlen=MAX_KEEP)
_loaded = False
_dirty = 0


def extract(text: str) -> list[str]:
    """Short abusive phrases (<= 6 words) found in `text`; names, links and @mentions are stripped out."""
    clean = _NOISE.sub(" ", text or "").lower()
    out: list[str] = []
    for part in re.split(r"[\n.!?,;]+", clean):
        words = part.split()
        if not words or not STEM_RE.search(" " + part + " "):
            continue
        # keep the window of up to 6 words around the first swear word
        idx = next((i for i, w in enumerate(words) if STEM_RE.search(" " + w + " ")), 0)
        lo = max(0, idx - 2)
        phrase = " ".join(words[lo:lo + 6]).strip()
        if 3 <= len(phrase) <= MAX_LEN and phrase not in out:
            out.append(phrase)
    return out


def _doc():
    return col("owner_settings").document("kawaii_gaali")


async def load() -> None:
    global _loaded
    if _loaded:
        return
    _loaded = True
    try:
        for p in ((await _doc().get()).to_dict() or {}).get("items", []):
            if p not in _book:
                _book.append(p)
    except Exception:  # noqa: BLE001
        log.warning("gaali book load failed", exc_info=True)


async def learn(text: str) -> None:
    """Called for every group message; saves new phrases (batched write, never raises)."""
    global _dirty
    try:
        found = extract(text)
        if not found:
            return
        await load()
        for p in found:
            if p not in _book:
                _book.append(p)
                _dirty += 1
        if _dirty >= 5:
            _dirty = 0
            await _doc().set({"items": list(_book)}, merge=True)
    except Exception:  # noqa: BLE001
        log.debug("gaali learn failed", exc_info=True)


async def sample(n: int = 14) -> list[str]:
    await load()
    items = list(_book)
    return random.sample(items, min(n, len(items)))


def forget_all() -> None:
    _book.clear()
  
