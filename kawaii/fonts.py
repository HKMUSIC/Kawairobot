"""Unicode small-caps converter used for every KAWAII-generated string."""
from __future__ import annotations

import re

_LOWER = "abcdefghijklmnopqrstuvwxyz"
_SC = "ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀꜱᴛᴜᴠᴡxʏᴢ"
_MAP = {**dict(zip(_LOWER, _SC)), **dict(zip(_LOWER.upper(), _SC))}

# Parts that must stay readable: HTML tags/entities, URLs, /commands, {placeholders},
# @usernames and numbers (with suffixes such as 1d, 30m, 5,000, 12:30).
_SKIP = re.compile(
    r"(<[^>]*>|&[a-zA-Z#0-9]+;|https?://\S+|(?<![\w])/[a-zA-Z_]\w*|\{[^{}]*\}|@\w+|\d[\d,.:]*\w*)"
)


def sc(text: str) -> str:
    parts = _SKIP.split(text)
    for i in range(0, len(parts), 2):
        parts[i] = "".join(_MAP.get(c, c) for c in parts[i])
    return "".join(parts)
