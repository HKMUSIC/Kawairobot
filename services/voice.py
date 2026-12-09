"""Voice-note replies. Providers: sarvam (best for Hindi/Hinglish), elevenlabs, gemini. PCM/WAV/MP3 -> ogg/opus via ffmpeg."""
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
SAMPLE = "Heyy, main Kawaii hoon. Aaj tumne kuch khaya ya nahi? Batao na, kya chal raha hai?"
GEMINI_VOICES = ("Leda", "Kore", "Aoede", "Zephyr", "Achernar")
_last: dict[int, float] = {}
_pause_until = 0.0
_session = None
last_error = ""


def _env(k: str, d: str = "") -> str:
    return (os.getenv(k) or d).strip().strip("\"'")


def provider() -> str:
    p = _env("VOICE_PROVIDER").lower()
    if p:
        return p
    return "sarvam" if _env("SARVAM_API_KEY") else "elevenlabs" if _env("ELEVENLABS_API_KEY") else "gemini"


def ready() -> bool:
    return bool({"sarvam": _env("SARVAM_API_KEY"), "elevenlabs": _env("ELEVENLABS_API_KEY"),
                 "gemini": _env("GEMINI_API_KEY"), "edge": "free"}.get(provider()))


def _clean(text: str) -> str:
    t = re.sub(r"<[^>]+>|https?://\S+", " ", text)
    t = re.sub(r"[^\w\s.,!?'’\-:;…]", " ", t)           # drops emoji and symbols
    return re.sub(r"\s+", " ", t).strip()[:320]


async def _post(url: str, headers: dict, body: dict) -> bytes:
    global _session
    import aiohttp
    if _session is None or _session.closed:
        _session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=90))
    async with _session.post(url, json=body, headers=headers) as r:
        raw = await r.read()
        if r.status != 200:
            raise RuntimeError(f"{provider()} HTTP {r.status}: {raw[:200].decode(errors='ignore')}")
        return raw


async def _to_ogg(data: bytes, pcm_rate: str = "") -> bytes:
    src = ["-f", "s16le", "-ar", pcm_rate, "-ac", "1"] if pcm_rate else []
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-loglevel", "error", *src, "-i", "pipe:0", "-c:a", "libopus", "-b:a", "32k", "-application", "voip",
        "-f", "ogg", "pipe:1", stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    ogg, err = await asyncio.wait_for(proc.communicate(data), 30)
    if proc.returncode or not ogg:
        raise RuntimeError("ffmpeg: " + err.decode()[:160])
    return ogg


async def _gemini(text: str, voice: str) -> bytes:
    model = _env("GEMINI_TTS_MODEL", "gemini-2.5-flash-preview-tts")
    body = {"contents": [{"parts": [{"text": "Say in a soft, relaxed, playful young woman's voice, like a quick voice "
                                             "note to a friend, natural casual pace: " + text}]}],
            "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {"voiceConfig": {
                "prebuiltVoiceConfig": {"voiceName": voice or _env("KAWAII_VOICE", "Leda")}}}}}
    raw = await _post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                      {"x-goog-api-key": _env("GEMINI_API_KEY")}, body)
    part = json.loads(raw)["candidates"][0]["content"]["parts"][0]["inlineData"]
    rate = re.search(r"rate=(\d+)", part.get("mimeType", ""))
    return await _to_ogg(base64.b64decode(part["data"]), rate.group(1) if rate else "24000")


async def _sarvam(text: str, voice: str) -> bytes:
    body = {"text": text, "target_language_code": _env("SARVAM_LANG", "hi-IN"), "model": _env("SARVAM_MODEL", "bulbul:v3"),
            "speaker": voice or _env("SARVAM_SPEAKER", "priya")}
    raw = await _post("https://api.sarvam.ai/text-to-speech", {"api-subscription-key": _env("SARVAM_API_KEY")}, body)
    return await _to_ogg(base64.b64decode(json.loads(raw)["audios"][0]))


async def _eleven(text: str, voice: str) -> bytes:
    vid = voice or _env("ELEVENLABS_VOICE_ID")
    if not vid:
        raise RuntimeError("ELEVENLABS_VOICE_ID not set")
    raw = await _post(f"https://api.elevenlabs.io/v1/text-to-speech/{vid}?output_format=mp3_44100_64",
                      {"xi-api-key": _env("ELEVENLABS_API_KEY")},
                      {"text": text, "model_id": _env("ELEVENLABS_MODEL", "eleven_v4")})
    return await _to_ogg(raw)


async def _edge(text: str, voice: str) -> bytes:
    import edge_tts                                  # free, no key (unofficial Microsoft endpoint)
    comm = edge_tts.Communicate(text, voice or _env("EDGE_VOICE", "hi-IN-SwaraNeural"))
    mp3 = b"".join([c["data"] async for c in comm.stream() if c["type"] == "audio"])
    if not mp3:
        raise RuntimeError("edge-tts returned no audio")
    return await _to_ogg(mp3)


async def synth(text: str, voice: str = "") -> bytes | None:
    """Text -> ogg/opus bytes, or None on any problem (reason in `last_error`)."""
    global _pause_until, last_error
    try:
        fn = {"sarvam": _sarvam, "elevenlabs": _eleven, "gemini": _gemini, "edge": _edge}[provider()]
        return await fn(text, voice)
    except Exception as e:  # noqa: BLE001  voice is a bonus; never break the chat
        last_error = (f"{type(e).__name__}: {e}" if str(e) else f"{type(e).__name__} (provider ne time pe jawab nahi diya)")[:300]
        _pause_until = time.time() + 300                 # quota / outage: stay quiet for 5 minutes
        log.warning("voice failed: %s", last_error)
        return None


async def maybe(m, user_text: str, out: str) -> bool:
    """Send `out` as a voice note when asked (always) or by chance (short replies). True if sent."""
    if not ready() or time.time() < _pause_until:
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


async def preview(m, name: str = "") -> None:
    """Owner test: sample voice notes so you can pick a voice by ear. `kawai voice test <name>` tries one voice."""
    global _pause_until
    _pause_until = 0.0
    name = "" if name.lower() in {"karo", "kro", "kar", "do", "dikhao", "sunao", "suna", "bhejo"} else name
    if not ready():
        return await m.reply(f"Provider <b>{provider()}</b> ki API key Railway me set nahi hai.")
    names = [name] if name else (list(GEMINI_VOICES) if provider() == "gemini" else [""])
    for n in names:
        ogg = await synth(SAMPLE, n)
        if not ogg:
            return await m.reply(f"Voice nahi ban payi ({provider()}):\n<code>{last_error}</code>")
        await m.reply_voice(BufferedInputFile(ogg, "sample.ogg"), caption=(n or provider()))
        await asyncio.sleep(2)
        
