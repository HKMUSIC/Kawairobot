"""Live crypto prices (CoinGecko) + Hinglish parsing. No Telegram imports."""
from __future__ import annotations

import os
import re
import time
from datetime import datetime, timedelta, timezone

API = "https://api.coingecko.com/api/v3"
IST = timezone(timedelta(hours=5, minutes=30))
COINS = {"btc": "bitcoin", "bitcoin": "bitcoin", "eth": "ethereum", "ethereum": "ethereum", "sol": "solana",
         "solana": "solana", "bnb": "binancecoin", "xrp": "ripple", "doge": "dogecoin", "dogecoin": "dogecoin",
         "ton": "the-open-network", "toncoin": "the-open-network", "ada": "cardano", "shib": "shiba-inu",
         "trx": "tron", "ltc": "litecoin", "pepe": "pepe", "usdt": "tether", "matic": "polygon-ecosystem-token"}
PRICE_RE = re.compile(r"\b(price|rate|bhav|bhaav|kitne|kitna)\b", re.I)
ALERT_RE = re.compile(r"\b(alert|alarm|remind|reminder|yaad\s+dila\w*|bata\s*(?:dena|na)|bta\s*(?:dena|na)|jaga\s*dena)\b", re.I)
_cache: dict[str, tuple[float, dict]] = {}


async def _get(path: str, **params) -> dict:
    import aiohttp
    key = os.getenv("COINGECKO_API_KEY", "").strip()
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=12)) as s:
        async with s.get(API + path, params=params, headers={"x-cg-demo-api-key": key} if key else {}) as r:
            r.raise_for_status()
            return await r.json()


async def find_coin(text: str) -> str | None:
    for w in re.findall(r"[a-z]+", text.lower()):
        if w in COINS:
            return COINS[w]
    m = re.search(r"([a-z0-9]{2,15})\s+(?:coin|token)\b", text, re.I)
    if m and m.group(1).lower() not in {"ka", "ke", "ki", "koi", "aur", "ye", "yeh"}:
        found = (await _get("/search", query=m.group(1))).get("coins") or []
        return found[0]["id"] if found else None
    return None


async def prices(ids: list[str]) -> dict:
    fresh = {i: _cache[i][1] for i in ids if i in _cache and time.time() - _cache[i][0] < 30}
    need = [i for i in ids if i not in fresh]
    if need:
        data = await _get("/simple/price", ids=",".join(need), vs_currencies="usd,inr", include_24hr_change="true")
        for i, v in data.items():
            _cache[i] = (time.time(), v)
            fresh[i] = v
    return fresh


def target(text: str) -> tuple[float, str] | None:
    """'90k', '$3,500', '80 lakh rs' -> (number, 'usd'|'inr')."""
    t = text.lower().replace(",", "")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(k|lakh|lac|crore|cr)?(?![a-z0-9])", t)
    if not m:
        return None
    val = float(m.group(1)) * {"k": 1e3, "lakh": 1e5, "lac": 1e5, "crore": 1e7, "cr": 1e7, None: 1}[m.group(2)]
    inr = m.group(2) in {"lakh", "lac", "crore", "cr"} or re.search(r"₹|\b(rs|inr|rupees?|rupaye)\b", t)
    return val, "inr" if inr else "usd"


def when(text: str, now: datetime | None = None) -> datetime | None:
    """'10 min baad', '2 ghante mein', 'kal 7:30 baje', '9 pm' (IST) -> aware datetime."""
    t, now = text.lower(), (now or datetime.now(IST)).astimezone(IST)
    m = re.search(r"(\d+)\s*(sec\w*|min\w*|ghant\w*|hours?|hrs?|din|days?)\b", t)
    if m:
        n, u = int(m.group(1)), m.group(2)
        unit = "seconds" if u[0] == "s" else "minutes" if u[0] == "m" else "days" if u[0] == "d" else "hours"
        return now + timedelta(**{unit: min(n, 100000)})
    m = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm|baje)\b|\b(\d{1,2}):(\d{2})\b", t)
    if not m:
        return None
    h, mi = int(m.group(1) or m.group(4)), int(m.group(2) or m.group(5) or 0)
    ap = m.group(3)
    if h > 23 or mi > 59:
        return None
    if ap == "pm" or re.search(r"\b(shaam|sham|raat|dopahar)\b", t):
        h = h % 12 + 12
    elif ap == "am" or re.search(r"\b(subah|savere)\b", t):
        h %= 12
    at = now.replace(hour=h, minute=mi, second=0, microsecond=0)
    if re.search(r"\bkal\b", t):
        return at + timedelta(days=1)
    return at if at > now else at + timedelta(days=1)
         
