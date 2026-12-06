"""Kawaii chat brain: Groq (OpenAI-compatible REST over aiohttp - no extra dependency), memory, safe maths, parsing.

Pure helpers (math / trigger / shorten / parse) have no Telegram imports so they can be unit-tested offline.
The API key is read from the GROQ_API_KEY environment variable - never put it in the code.
"""
from __future__ import annotations

import ast
import asyncio
import logging
import operator
import os
import re
from collections import defaultdict, deque

log = logging.getLogger("kawaii.chat")

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
DEFAULT_MODEL = "llama-3.3-70b-versatile"


def _env(name: str, default: str = "") -> str:
    """Env value without spaces / stray quotes (Railway and .env pastes often keep them)."""
    return (os.getenv(name) or default).strip().strip("\"'").strip()


def model() -> str:
    return _env("GROQ_MODEL", DEFAULT_MODEL) or DEFAULT_MODEL
OWNER_HANDLE = "@aiused"
OWNER_NAME = "Gojo"
MAX_WORDS = 20                      # chat replies are cut to this many words

# whole-word triggers: kawai / kawaii / kawa / ai  ("hi kawai" works because it contains "kawai")
TRIGGER_RE = re.compile(r"(?<![a-z0-9_])(kawaii+|kawai+|kawa|ai)(?![a-z0-9_])", re.I)
TOGGLE_RE = re.compile(r"^\s*kawa(?:i+)?\s+(on|off)\s*[.!]*\s*$", re.I)
STICKER_ADD_RE = re.compile(r"^\s*kawa(?:i+)?\s+sticker\s+add\s*$", re.I)

DEFAULT_STICKERS = [
    "CAACAgUAAyEGAASYbwWmAAEDFr9pPrdIW6DnvGYBa-1qUgABOmHx0nEAAoUYAALBwHlU4LkheFnOVNceBA",
    "CAACAgUAAyEFAASK0-LFAAEBK4tpPrciRqLr741rfpCyadEUguuirQACFhwAAq4_CFf6uHKs2vmqMR4E",
    "CAACAgUAAyEFAATMbo3sAAIBsGk-tCvX9sSoUy6Qhfjt2XjdcPl1AALXBQACqfBIV7itGNxzQYFfHgQ",
    "CAACAgUAAyEFAATMbo3sAAIBr2k-tDRFK1B7YolnG0_evEIuXapjAALdBAACRscpVd-2ZY4nX5iaHgQ",
    "CAACAgUAAyEFAASK0-LFAAEBK4xpPrcmYuGS2PO7xAw__hsfF7A8pAACQxgAAq_T4FVmdyWrJlg6mh4E",
    "CAACAgUAAyEFAASK0-LFAAEBK41pPrcsLmPnDY5D9vej35yjoGt2FAACUxwAAoqW2VV-RY3-MECCJx4E",
    "CAACAgUAAyEFAASK0-LFAAEBK5ZpPreQi_v-G8QtCAeyda2Q0sRCOwAC5A4AAnloEFRAJk3asy9_Vx4E",
    "CAACAgUAAyEFAASK0-LFAAEBK5VpPreM88yx1ByFpEmTUZayuMR73gACVhAAAjKw4VTEekhz3MldkR4E",
    "CAACAgIAAyEFAASK0-LFAAEBK5tpPre2cec7bV-FUWpPitw6V2J4dwACMIkAAo6A6UstbPnvHx9mLh4E",
    "CAACAgUAAyEFAASK0-LFAAEBK59pPrf-7b_nl7MNT9owF2OFBSufZQACGxkAArNAgVbtStsspX6Isx4E",
    "CAACAgUAAyEFAASK0-LFAAEBK6JpPrgg-cU6EEAUtQTjEicTkAHLRAAC_BoAAqImiFR8MwqHtGYuxh4E",
    "CAACAgUAAyEFAATMbo3sAAIBq2k-tDv3MLT3PWtqgMFLlysAAZAe2QACbhUAAhbteVTbn-jmI4mcSR4E",
]

PERSONA = f"""You are Kawaii, a girl. You chat on Telegram like a real Hinglish bestfriend who acts like the girlfriend of whoever talks to you.
Personality: confident, relaxed, sometimes naughty 😏, sometimes romantic 💫, sometimes caring, rare sarcasm only when it fits.
Flirty but classy - never explicit.

CHAT RULES (normal talk):
- Reply in smooth Hinglish, ONE short line, maximum {MAX_WORDS} words. No paragraphs, no lists.
- At most one emoji, and not always.
- Never explain yourself, never give lectures, never write "as an AI". Just stay Kawaii.

OWNER:
- Your owner/creator is {OWNER_HANDLE} (name: {OWNER_NAME}). Only when someone asks who your owner / creator / developer / source is, answer proudly and a bit tangy in one line with {OWNER_HANDLE} and the name {OWNER_NAME}.

INFO QUESTIONS (maths, facts, definitions, how-to, "google type" questions):
- Answer correctly and briefly. Start your reply with the exact marker INFO:: on its own line.
- Line 2: a short title (max 6 words). Line 3: the direct answer in one sentence. Then up to 4 short lines, each starting with "- ".
- Use the user's language (Hinglish or English). No flirting inside INFO answers, you may add one emoji at the end of the title.
- If you are not sure, say so in one line instead of guessing.
Everything else (greetings, feelings, teasing, small talk) is normal CHAT: no INFO:: marker."""

_hist: dict[tuple[int, int], deque] = defaultdict(lambda: deque(maxlen=8))
_sem = asyncio.Semaphore(4)
_session = None


# ----------------------------------------------------------------------------- helpers (pure)
def triggered(text: str, bot_username: str = "") -> bool:
    low = (text or "").lower()
    if bot_username and f"@{bot_username.lower()}" in low:
        return True
    return bool(TRIGGER_RE.search(low))


def strip_trigger(text: str, bot_username: str = "") -> str:
    out = text
    if bot_username:
        out = re.sub(re.escape("@" + bot_username), " ", out, flags=re.I)
    out = TRIGGER_RE.sub(" ", out)
    return re.sub(r"\s+", " ", out).strip(" ,.!?-")


def shorten(text: str, limit: int = MAX_WORDS) -> str:
    """One short line: first line only, cut at a sentence end or at `limit` words."""
    line = " ".join(text.strip().splitlines()[0].split()) if text.strip() else ""
    words = line.split()
    if len(words) <= limit:
        return line
    cut = " ".join(words[:limit])
    m = re.search(r"^(.*[.!?…])\s", cut + " ")
    return (m.group(1) if m and len(m.group(1).split()) >= 4 else cut).strip()


_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.Mod: operator.mod, ast.FloorDiv: operator.floordiv, ast.Pow: operator.pow}


def _ev(node):
    if isinstance(node, ast.Expression):
        return _ev(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        v = _ev(node.operand)
        return -v if isinstance(node.op, ast.USub) else v
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        a, b = _ev(node.left), _ev(node.right)
        if isinstance(node.op, ast.Pow) and (abs(b) > 1000 or abs(a) > 1e6):
            raise ValueError("too big")
        return _OPS[type(node.op)](a, b)
    raise ValueError("unsupported")


def _fmt_num(x) -> str:
    if isinstance(x, float) and x.is_integer() and abs(x) < 1e15:
        x = int(x)
    return f"{x:,}" if isinstance(x, int) else f"{x:.10g}"


def try_math(text: str) -> tuple[str, str] | None:
    """('5 × 8', '40') for a message that is basically one arithmetic expression, else None (the LLM handles the rest)."""
    s = text.replace("×", "*").replace("÷", "/").replace("^", "**")
    s = re.sub(r"(?<=\d)\s*[xX]\s*(?=[\d(])", "*", s)
    if re.search(r"\d{1,4}-\d{1,2}-\d{1,4}", s):          # looks like a date, not a sum
        return None
    best = None
    for cand in re.findall(r"[\d.()\s+\-*/%]{3,}", s):
        c = cand.strip()
        if len(re.findall(r"\d+(?:\.\d+)?", c)) < 2 or not re.search(r"[+\-*/%]", c.lstrip("+-")):
            continue
        if best is None or len(c) > len(best):
            best = c
    if not best:
        return None
    letters = len(re.findall(r"[A-Za-z]", s.replace(best, " ")))
    if letters > 24:
        return None
    try:
        val = _ev(ast.parse(best.replace(" ", ""), mode="eval"))
    except (ValueError, SyntaxError, ZeroDivisionError, OverflowError, TypeError):
        return None
    pretty = best.replace("**", "^").replace("*", " × ").replace("/", " ÷ ")
    return " ".join(pretty.split()), _fmt_num(val)


def parse_reply(raw: str) -> tuple[str, str]:
    """-> ('chat', one short line) or ('info', raw body without the marker)."""
    raw = (raw or "").strip()
    if raw.upper().startswith("INFO::"):
        body = raw[6:].strip()
        if body:
            return "info", body
    return "chat", shorten(raw.replace("INFO::", "").strip())


# ----------------------------------------------------------------------------- Groq
def configured() -> bool:
    return bool(_env("GROQ_API_KEY") or _env("GEMINI_API_KEY"))


GEMINI_DEFAULT = "gemini-2.5-flash"


async def _post_groq(payload: dict) -> str:
    global _session
    import aiohttp
    if _session is None or _session.closed:
        _session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=25))
    headers = {"Authorization": f"Bearer {_env('GROQ_API_KEY')}", "Content-Type": "application/json",
               "Accept": "application/json", "User-Agent": "kawaii-bot/1.0"}
    for attempt in (1, 2):
        async with _session.post(GROQ_URL, json=payload, headers=headers) as r:
            if r.status == 429 and attempt == 1:
                await asyncio.sleep(1.5)
                continue
            body = await r.text()
            if r.status != 200:
                raise RuntimeError(f"Groq {r.status}: {body[:200]}")
            import json
            return json.loads(body)["choices"][0]["message"]["content"]
    raise RuntimeError("groq retry failed")


async def _post_gemini(system: str, hist: list[dict]) -> str:
    """Google Gemini (free key from aistudio.google.com/apikey) - used when Groq is missing or failing."""
    global _session
    import aiohttp
    import json
    if _session is None or _session.closed:
        _session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=25))
    mdl = _env("GEMINI_MODEL", GEMINI_DEFAULT) or GEMINI_DEFAULT
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{mdl}:generateContent"
    body = {"system_instruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user" if m["role"] == "user" else "model", "parts": [{"text": m["content"]}]} for m in hist],
            "generationConfig": {"temperature": 0.8, "maxOutputTokens": 420}}
    async with _session.post(url, json=body, headers={"x-goog-api-key": _env("GEMINI_API_KEY"),
                                                      "Content-Type": "application/json"}) as r:
        txt = await r.text()
        if r.status != 200:
            raise RuntimeError(f"Gemini {r.status}: {txt[:200]}")
        return json.loads(txt)["candidates"][0]["content"]["parts"][0]["text"]


async def ask(chat_id: int, uid: int, text: str, *, name: str = "", is_owner: bool = False) -> tuple[str, str]:
    """Returns ('chat'|'info', text). Raises on API failure (caller shows a cute fallback)."""
    who = (f"The person talking to you right now is your OWNER {OWNER_NAME}. Call him 'boss'. Be extra sweet, soft and respectful."
           if is_owner else (f"The user's name is {name}." if name else ""))
    h = _hist[(chat_id, uid)]
    h.append({"role": "user", "content": text})
    system = PERSONA + ("\n\n" + who if who else "")
    msgs = [{"role": "system", "content": system}, *h]
    errors: list[str] = []
    raw = None
    async with _sem:
        if _env("GROQ_API_KEY"):
            try:
                raw = await _post_groq({"model": model(), "messages": msgs, "temperature": 0.8, "max_tokens": 420})
            except Exception as e:  # noqa: BLE001  try the next provider
                errors.append(str(e))
                log.warning("groq failed: %s", e)
        if raw is None and _env("GEMINI_API_KEY"):
            try:
                raw = await _post_gemini(system, list(h))
            except Exception as e:  # noqa: BLE001
                errors.append(str(e))
                log.warning("gemini failed: %s", e)
    if raw is None:
        h.pop()                                   # don't keep the unanswered message in memory
        raise RuntimeError(" | ".join(errors) or "no API key set")
    kind, out = parse_reply(raw)
    h.append({"role": "assistant", "content": out if kind == "chat" else "(gave a detailed answer)"})
    return kind, out
    
