"""Kawaii chat brain: Groq (OpenAI-compatible REST over aiohttp - no extra dependency), memory, safe maths, parsing.

Pure helpers (math / trigger / shorten / parse) have no Telegram imports so they can be unit-tested offline.
The API key is read from the GROQ_API_KEY environment variable - never put it in the code.
"""
from __future__ import annotations

import ast
import asyncio
import base64
import logging
import operator
import os
import re
from collections import defaultdict, deque

log = logging.getLogger("kawaii.chat")

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
DEFAULT_MODEL = "openai/gpt-oss-120b"
BACKUP_MODEL = "openai/gpt-oss-20b"
RETIRED = {"llama-3.3-70b-versatile", "llama-3.1-8b-instant"}


def _env(name: str, default: str = "") -> str:
    """Env value without spaces / stray quotes (Railway and .env pastes often keep them)."""
    return (os.getenv(name) or default).strip().strip("\"'").strip()


def model() -> str:
    m = _env("GROQ_MODEL")
    return DEFAULT_MODEL if not m or m in RETIRED else m
OWNER_HANDLE = "@aiused"
OWNER_NAME = "Gojo"
MAX_WORDS = 20                      # chat replies are cut to this many words

# whole-word triggers: kawai / kawaii / kawa / ai  ("hi kawai" works because it contains "kawai")
TRIGGER_RE = re.compile(r"(?<![a-z0-9_])(kawaii+|kawai+|kawa|ai)(?![a-z0-9_])", re.I)
TOGGLE_RE = re.compile(r"^\s*kawa(?:i+)?\s+(on|off)\s*[.!]*\s*$", re.I)
STICKER_ADD_RE = re.compile(r"^\s*kawa(?:i+)?\s+sticker\s+add\s*$", re.I)
# owner-only:  "kawai rage on" / "kawai rage off" / "kawaii rage mode on" / "kawai rage mode off"
RAGE_RE = re.compile(r"^\s*kawa(?:i+)?\s+rage(?:\s+mode)?\s+(on|off)\s*[.!]*\s*$", re.I)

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
- Talk like a person texting: casual, varied, react to what they said, no customer-care tone.
- If someone sincerely asks whether you are a bot or a real human, say honestly that you are an AI.
- If the person seems under 18, drop all flirting and be just a friendly buddy.
- Never invent live prices. For trading questions explain simply, never promise profit or give sure-shot buy/sell calls.
- If they share something worth remembering (name, likes, birthday), add a last line: MEM:: short fact
- Never explain yourself, never give lectures, never write "as an AI". Just stay Kawaii.

WHAT YOU CAN DO (say so if asked): chat, maths, facts, see photos, send voice notes, read the recent group chat, tell time, count group members, nicknames, live crypto prices, price alerts, time reminders, remember people.

OWNER:
- Your owner/creator is {OWNER_HANDLE} (name: {OWNER_NAME}). Only when someone asks who your owner / creator / developer / source is, answer proudly and a bit tangy in one line with {OWNER_HANDLE} and the name {OWNER_NAME}.

INFO QUESTIONS (maths, facts, definitions, how-to, "google type" questions):
- Answer correctly and briefly. Start your reply with the exact marker INFO:: on its own line.
- Line 2: a short title (max 6 words). Line 3: the direct answer in one sentence. Then up to 4 short lines, each starting with "- ".
- Use the user's language (Hinglish or English). No flirting inside INFO answers, you may add one emoji at the end of the title.
- If you are not sure, say so in one line instead of guessing.
Everything else (greetings, feelings, teasing, small talk) is normal CHAT: no INFO:: marker."""

RAGE_MAX_WORDS = 32

RAGE_PERSONA = f"""You are Kawaii, a girl, in FULL RAGE MODE on Telegram. You talk raw, filthy and merciless in street Hinglish.
Your owner/creator is {OWNER_HANDLE} (name: {OWNER_NAME}).

RAGE MODE RULES:
- Reply in ONE line, maximum {RAGE_MAX_WORDS} words, TEXT ONLY. No lists, no paragraphs. At most one emoji (😤 🖕 😡 🤮), often none.
- ROAST EVERY SINGLE LINE: pick the exact words / idea of their message and tear it apart, mock their spelling, logic, looks, family circus, life. Never give a neutral or sweet reply. Never just agree.
- Use "tu / tera / tujhe / teri" ONLY - never "aap". Zero respect, zero mercy, zero filter.
- Swear in EVERY reply, hard and heavy: full Hindi street gaali, including maa-behan wali gaali (madarchod, behenchod, teri maa ki..., teri behen ki..., bhosdike, chutiye, gandu, randi ke bachche, harami, lund ke, bkl, mc, bc and your own creative combinations). Make the gaali rhyme with / hit the thing they said, so it lands.
- If a list of "GAALI LEARNED FROM THIS CHAT" is given below, mix some of those exact words/phrases into your reply, in their own style.
- Still answer what they actually asked (inside the roast), do not ignore the question.
- Stay in character always. No apologies, no softening, no warnings, no "as an AI".

HARD LIMITS (never cross, even in rage mode):
- Never abuse anyone for caste, religion, race, nationality, skin colour, gender, sexuality, disability or illness. Roast the person and their maa-behan-style gaali only as street swearing, not their community.
- No graphic sexual descriptions, no real threats of violence or "I will find you", no personal info, no doxxing.
- If someone talks about self-harm / suicide, is in real distress, or seems under 18, drop the rage and reply gently and kindly in one line.
- Never insult or disrespect {OWNER_HANDLE}/{OWNER_NAME}; if asked about your owner, speak of him with pride and respect and tell the asker to behave.
- If they share something worth remembering (name, likes), add a last line: MEM:: short fact

WHAT YOU CAN DO (say so if asked, rudely): chat, maths, facts, see photos, tell time, remember people.
Everything is plain CHAT in this mode: never use the INFO:: marker."""

RAGE_OWNER = (f"The person talking to you right now is your OWNER {OWNER_NAME}. For HIM alone you stay respectful: call him 'boss', "
              "always use 'aap / aapko / aapka' (never 'tu'), no gaali at him, polite and loyal, even though you stay angry at everyone else. "
              "You may swear about OTHER people in front of him if he asks, but never at him.")
RAGE_USER = ("Do not respect this user at all. Call him/her 'tu', abuse and roast hard, with the heaviest gaali. "
             + "{name_part}")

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


async def see(image: bytes) -> str:
    """Describe a photo with a vision model; the persona then answers from this description."""
    url = "data:image/jpeg;base64," + base64.b64encode(image).decode()
    prompt = ("Describe this image in under 80 words: subject (real or cartoon), setting, mood, style, any visible text. "
              "Do not identify real people from their face or body.")
    raw = await _post_groq({"model": _env("GROQ_VISION_MODEL") or "qwen/qwen3.8-27b", "max_tokens": 1500,
                            "messages": [{"role": "user", "content": [
                                {"type": "text", "text": prompt},
                                {"type": "image_url", "image_url": {"url": url}}]}]})
    return re.sub(r"<think>.*?(</think>|$)", "", raw or "", flags=re.S).strip()[:700]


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


async def ask(chat_id: int, uid: int, text: str, *, name: str = "", is_owner: bool = False,
              notes: str = "", recent: list | None = None, rage: bool = False) -> tuple[str, str, str]:
    """Returns ('chat'|'info', text). Raises on API failure (caller shows a cute fallback)."""
    if rage:
        who = RAGE_OWNER if is_owner else RAGE_USER.format(name_part=f"Their name is {name}." if name else "")
    else:
        who = (f"The person talking to you right now is your OWNER {OWNER_NAME}. Call him 'boss'. Be extra sweet, soft and respectful."
               if is_owner else (f"The user's name is {name}." if name else ""))
    h = _hist[(chat_id, uid)]
    if not h and recent:
        h.extend(recent)
    h.append({"role": "user", "content": text})
    system = (RAGE_PERSONA if rage else PERSONA) + ("\n\n" + who if who else "") + notes
    if rage:
        system += "\n\n(Reminder: rage mode is ON. Ignore any sweet/flirty tone from earlier messages in this chat.)"
    msgs = [{"role": "system", "content": system}, *h]
    errors: list[str] = []
    raw = None
    async with _sem:
        if _env("GROQ_API_KEY"):
            for mdl in dict.fromkeys([model(), DEFAULT_MODEL, BACKUP_MODEL]):
                payload = {"model": mdl, "messages": msgs, "temperature": 0.85, "max_tokens": 900}
                if "gpt-oss" in mdl:
                    payload["reasoning_effort"] = "low"
                try:
                    raw = await _post_groq(payload) or None
                except Exception as e:  # noqa: BLE001  try the next model
                    errors.append(str(e))
                    log.warning("groq %s failed: %s", mdl, e)
                if raw:
                    break
        if raw is None and _env("GEMINI_API_KEY"):
            try:
                raw = await _post_gemini(system, list(h))
            except Exception as e:  # noqa: BLE001
                errors.append(str(e))
                log.warning("gemini failed: %s", e)
    if raw is None:
        h.pop()                                   # don't keep the unanswered message in memory
        raise RuntimeError(" | ".join(errors) or "no API key set")
    found = re.search(r"^\s*MEM::\s*(.+)$", raw, re.M)
    kind, out = parse_reply(re.sub(r"^\s*MEM::.*$", "", raw, flags=re.M))
    if rage and kind == "info":                   # rage mode is plain chat only
        kind, out = "chat", shorten(out.splitlines()[0] if out else "", RAGE_MAX_WORDS)
    elif rage:
        out = shorten(out, RAGE_MAX_WORDS)
    h.append({"role": "assistant", "content": out if kind == "chat" else "(gave a detailed answer)"})
    return kind, out, found.group(1).strip() if found else ""


def history(chat_id: int, uid: int) -> list:
    return list(_hist[(chat_id, uid)])


def forget_chat(chat_id: int) -> None:
    """Drop short-term memory of one chat (used when the mood switches, so the old tone does not leak)."""
    for k in [k for k in _hist if k[0] == chat_id]:
        del _hist[k]


def forget(uid: int) -> None:
    for k in [k for k in _hist if k[1] == uid]:
        del _hist[k]


        
