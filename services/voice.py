"""Occasional voice-note replies via Gemini TTS (free key). PCM -> ogg/opus needs ffmpeg (see Dockerfile)."""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import random
import re
import time

from aiogram.enums import ChatAction
from aiogram.types import BufferedInputFile

log = logging.getLogger("kawaii.voice")
WANTS_RE = re.compile(r"voice\s*(?:note|me+|mai|mein|bhej\w*|do)\b|bol\s*ke|bolke|awaaz|aawaz|sunao|suna\s*do", re.I)
CHANCE = float(os.getenv("VOICE_CHANCE", "0.12"))     # share of short replies sent as voice; 0 turns it off
GAP = 90                                              # seconds between auto voice notes per chat
MODEL = os.getenv("GEMINI_TTS_MODEL", "gemini-2.5-flash-preview-tts").strip()
VOICE = os.getenv("KAWAII_VOICE", "Leda").strip()     # try Kore, Aoede, Zephyr, Achernar for other female voices
_last: dict[int, float] = {}
_pause_until = 0.0
_session = None


def _key() -> str:
    return (os.getenv("GEMINI_API_KEY") or "").strip().strip("\"'")


def _clean(text: str) -> str:
    t = re.sub(r"<[^>]+>|https?://\S+", " ", text)
    t = re.sub(r"[^\w\s.,!?'’\-:;…]", " ", t)           # drops emoji and symbols
    return re.sub(r"\s+", " ", t).strip()[:320]


async def synth(text: str, voice: str = "") -> bytes | None:
    """Text -> ogg/opus bytes, or None on any problem."""
    global _session, _pause_until
    import aiohttp
    if _session is None or _session.closed:
        _session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30))
    body = {"contents": [{"parts": [{"text": "Say in a soft, relaxed, playful young woman's voice, like a quick voice "
                                             "note to a friend, natural casual pace: " + text}]}],
            "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {
                "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice or VOICE}}}}}
    try:
        async with _session.post(f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent",
                                 json=body, headers={"x-goog-api-key": _key()}) as r:
            raw = await r.text()
            if r.status != 200:
                raise RuntimeError(f"{r.status}: {raw[:160]}")
        part = json.loads(raw)["candidates"][0]["content"]["parts"][0]["inlineData"]
        rate = re.search(r"rate=(\d+)", part.get("mimeType", ""))
        proc = await asyncio.create_subprocess_exec(
            "ffmpeg", "-loglevel", "error", "-f", "s16le", "-ar", rate.group(1) if rate else "24000", "-ac", "1",
            "-i", "pipe:0", "-c:a", "libopus", "-b:a", "32k", "-application", "voip", "-f", "ogg", "pipe:1",
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        ogg, err = await asyncio.wait_for(proc.communicate(base64.b64decode(part["data"])), 30)
        if proc.returncode or not ogg:
            raise RuntimeError("ffmpeg: " + err.decode()[:160])
        return ogg
    except Exception as e:  # noqa: BLE001  voice is a bonus; never break the chat
        _pause_until = time.time() + 300                 # quota / outage: stay quiet for 5 minutes
        log.warning("voice failed: %s", e)
        return None


async def maybe(m, user_text: str, out: str) -> bool:
    """Send `out` as a voice note when asked (always) or by chance (short replies). True if sent."""
    if not _key() or time.time() < _pause_until:
        return False
    forced = bool(WANTS_RE.search(user_text))
    now = time.monotonic()
    if not forced and not (len(out) <= 220 and random.random() < CHANCE and now - _last.get(m.chat.id, 0) > GAP):
        return False
    text = _clean(out)
    if len(text) < 2:
        return False
    try:
        await m.bot.send_chat_action(m.chat.id, ChatAction.RECORD_VOICE)
    except Exception:  # noqa: BLE001
        pass
    ogg = await synth(text)
    if not ogg:
        return False
    _last[m.chat.id] = now
    await m.reply_voice(BufferedInputFile(ogg, "kawaii.ogg"))
    return True


SAMPLE = "Heyy, main Kawaii hoon. Aaj tumne kuch khaya ya nahi? Batao na, kya chal raha hai?"


async def preview(m) -> None:
    """Owner test: one sample voice note per voice, so you can pick KAWAII_VOICE by ear."""
    global _pause_until
    _pause_until = 0.0
    if not _key():
        return await m.reply("GEMINI_API_KEY set nahi hai, pehle wo Railway me daalo.")
    for name in ("Leda", "Kore", "Aoede", "Zephyr", "Achernar"):
        ogg = await synth(SAMPLE, name)
        if not ogg:
            return await m.reply("Voice nahi ban payi (quota ya ffmpeg). Railway log me `voice failed` dekho.")
        await m.reply_voice(BufferedInputFile(ogg, f"{name}.ogg"), caption=name)
        await asyncio.sleep(2)
