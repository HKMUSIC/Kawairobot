"""Emoji -> monochrome symbol glyphs (same look as the chess pieces), applied centrally.

Colourful emoji are swapped for plain Unicode symbols; text-presentation selectors (U+FE0E) stop phones
from turning the ambiguous ones back into emoji. Anything not listed is left alone. ICON_STYLE=emoji disables it.
"""
from __future__ import annotations

T = "\ufe0e"
_PAIRS = {
    "🌸": "✿", "🌷": "❀", "💗": "♥" + T, "❤️": "♥" + T, "❤": "♥" + T, "🖤": "♡", "💞": "♥" + T, "💴": "¥", "👛": "▣", "💼": "▣",
    "🎁": "❖", "🎀": "❖", "🎮": "◈", "🏆": "♛", "🥇": "❶", "🥈": "❷", "🥉": "❸", "🏅": "✪", "🛡️": "☗", "🛡": "☗",
    "⚔️": "⚔" + T, "⚔": "⚔" + T, "🔪": "⚔" + T, "🕵️": "◉", "🎱": "●", "🔗": "⚭", "🧠": "✺", "🎌": "⚑", "🏁": "⚑",
    "👤": "☻", "👥": "☻", "😀": "☺", "😇": "☺", "😈": "☻", "🎭": "◐", "🤔": "؟", "🔤": "Aa", "✂️": "✂" + T, "✂": "✂" + T,
    "🪨": "●", "📄": "▤", "🤖": "⚙" + T, "⚙️": "⚙" + T, "⚙": "⚙" + T, "✅": "✔", "❌": "✘", "⚠️": "⚠" + T, "⚠": "⚠" + T,
    "⏳": "⌛" + T, "⌛": "⌛" + T, "🔔": "✦", "💡": "✧", "🎉": "✦", "✨": "✦", "💫": "✦", "💥": "✸", "🔥": "✹",
    "💀": "☠" + T, "🏴‍☠️": "☠" + T, "💉": "✚", "🔍": "⌕", "🌙": "☾", "☀️": "☀" + T, "⚖️": "⚖" + T, "🗳️": "☑",
    "🏘️": "⌂", "🏠": "⌂", "🤝": "＝", "📋": "▤", "🧾": "▤", "🎒": "▦", "📜": "☰", "📖": "☰", "📈": "↗", "📉": "↘",
    "🎯": "◎", "🧭": "✢", "🔙": "◂", "⬅️": "◂", "➡️": "▸", "🔄": "↻", "➕": "＋", "▶️": "▶" + T, "🚨": "⚑",
    "🎵": "♪", "💬": "✉" + T, "💌": "✉" + T, "🛠️": "⚒" + T, "🎲": "⚄", "🅰️": "Ⓐ", "🅱️": "Ⓑ", "⚡": "ϟ", "🔒": "◘",
    "🚫": "⊘", "🆔": "ID", "🔜": "›", "🥀": "❀", "👋": "✋" + T, "✊": "✊" + T,
}
_MAP = {k.replace("\ufe0f", ""): v for k, v in _PAIRS.items()}
_KEYS = sorted(_MAP, key=len, reverse=True)


def glyph(text: str) -> str:
    s = str(text).replace("\ufe0f", "")
    for k in _KEYS:
        if k in s:
            s = s.replace(k, _MAP[k])
    return s
