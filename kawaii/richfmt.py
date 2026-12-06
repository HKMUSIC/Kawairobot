"""Builders for Telegram Rich Message HTML (Bot API 10.1+).

Rich HTML is real HTML: newlines do not break lines, so every line has to be its own block.
Everything here is plain string work - no Telegram objects - so it can be unit-tested offline.
"""
from __future__ import annotations

import re
from html import escape


class Rich(str):
    """Marks a string that is already Rich HTML (so ui.show() will not convert it again).

    `fallback` (optional) is the classic InlineKeyboardMarkup to use when Rich Messages are unavailable - set it
    with with_fallback() when the card carries its own <tg-button>s.
    """
    fallback = None


def esc(v) -> str:
    return escape(str(v), quote=False)


# ----------------------------------------------------------------------------- blocks
def h(text: str, size: int = 3) -> str:
    return f"<h{size}>{text}</h{size}>"


def p(*parts: str) -> str:
    return "<p>" + "".join(parts) + "</p>"


def quote(text: str, credit: str | None = None) -> str:
    cite = f"<cite>{credit}</cite>" if credit else ""
    return f"<blockquote>{text}{cite}</blockquote>"


def pull(text: str, credit: str | None = None) -> str:
    cite = f"<cite>{credit}</cite>" if credit else ""
    return f"<aside>{text}{cite}</aside>"


def pre(text: str) -> str:
    return f"<pre>{esc(text)}</pre>"


def hr() -> str:
    return "<hr/>"


def footer(text: str) -> str:
    return f"<footer>{text}</footer>"


def ul(items: list[str]) -> str:
    return "<ul>" + "".join(f"<li>{i}</li>" for i in items) + "</ul>"


def ol(items: list[str], kind: str = "1") -> str:
    return f'<ol type="{kind}">' + "".join(f"<li>{i}</li>" for i in items) + "</ol>"


def details(summary: str, body: str, open_: bool = False) -> str:
    return f"<details{' open' if open_ else ''}><summary>{summary}</summary>{body}</details>"


def table(rows: list[list[str]], header: list[str] | None = None, *, bordered: bool = True,
          striped: bool = False, align: str | None = None, caption: str | None = None,
          aligns: list[str | None] | None = None) -> str:
    """aligns: optional per-column alignment ('left' | 'center' | 'right' | None); `align` applies to every column."""
    attrs = (" bordered" if bordered else "") + (" striped" if striped else "")

    def a(i: int) -> str:
        v = aligns[i] if aligns and i < len(aligns) and aligns[i] else align
        return f' align="{v}"' if v else ""

    out = [f"<table{attrs}>"]
    if caption:
        out.append(f"<caption>{caption}</caption>")
    if header:
        out.append("<tr>" + "".join(f"<th{a(i)}>{c}</th>" for i, c in enumerate(header)) + "</tr>")
    for r in rows:
        out.append("<tr>" + "".join(f"<td{a(i)}>{c}</td>" for i, c in enumerate(r)) + "</tr>")
    out.append("</table>")
    return "".join(out)


def bar(done: float, total: float, width: int = 10) -> str:
    """▰▰▰▱▱ style progress bar."""
    frac = 0 if total <= 0 else max(0.0, min(1.0, done / total))
    k = round(frac * width)
    return "▰" * k + "▱" * (width - k)


def thinking(text: str) -> str:
    """'Thinking…' placeholder - only valid inside sendRichMessageDraft."""
    return f"<tg-thinking>{text}</tg-thinking>"


def doc(*blocks: str) -> Rich:
    return Rich("".join(b for b in blocks if b))


# ----------------------------------------------------------------------------- inline buttons (inside the card)
MAX_ROW_BUTTONS = 8      # Telegram: 1-8 buttons per <tg-button-row>
MAX_BUTTON_ROWS = 10     # ... and at most 10 rows per message
_STYLES = {"primary", "success", "danger"}


def tbtn(label: str, *, data: str | None = None, url: str | None = None, style: str | None = None) -> str:
    """One <tg-button>. Valid inside <p>, a table cell or a <tg-button-row>. Give either `data` (callback) or `url`.

    style: primary (blue) | success (green) | danger (red) | link (callback buttons only) | None (grey).
    The label is plain text (tags are stripped).
    """
    if (data is None) == (url is None):
        raise ValueError("tbtn needs exactly one of data= or url=")
    text = _TAG.sub("", str(label)).strip() or "·"
    if data is not None:
        if len(data.encode()) > 64:
            raise ValueError(f"callback_data too long: {data}")
        ok = style in _STYLES or style == "link"
        attrs = 'type="callback_data"' + (f' style="{style}"' if ok else "") + f' data="{escape(data, quote=True)}"'
    else:
        ok = style in _STYLES                      # 'link' is not allowed on url buttons
        attrs = 'type="url"' + (f' style="{style}"' if ok else "") + f' url="{escape(url, quote=True)}"'
    return f"<tg-button {attrs}>{esc(text)}</tg-button>"


def brow(*buttons: str) -> str:
    """A row of buttons (1-8) inside the card."""
    return "<tg-button-row>" + "".join(buttons) + "</tg-button-row>" if buttons else ""


def keyboard_to_html(markup, used_rows: int = 0) -> str | None:
    """Turn a classic inline keyboard into <tg-button-row>s so the buttons live INSIDE the rich card.

    Duck-typed (anything with .inline_keyboard whose buttons have text/callback_data/url/style).
    Returns "" for an empty keyboard and None when it cannot be embedded (too many rows / buttons, or a button type
    other than callback/url) - the caller then keeps the normal keyboard under the message.
    """
    rows = [r for r in (getattr(markup, "inline_keyboard", None) or []) if r]
    if not rows:
        return ""
    if len(rows) + used_rows > MAX_BUTTON_ROWS:
        return None
    out = []
    for r in rows:
        if len(r) > MAX_ROW_BUTTONS:
            return None
        cells = []
        for b in r:
            cb, url = getattr(b, "callback_data", None), getattr(b, "url", None)
            if cb and not url:
                cells.append(tbtn(b.text, data=cb, style=getattr(b, "style", None)))
            elif url and not cb:
                cells.append(tbtn(b.text, url=url, style=getattr(b, "style", None)))
            else:
                return None
        out.append(brow(*cells))
    return "".join(out)


def with_fallback(html: str, markup) -> Rich:
    """Attach the classic keyboard used only when Rich Messages are not available."""
    r = Rich(str(html))
    r.fallback = markup
    return r


# ----------------------------------------------------------------------------- legacy text -> rich
_PRE = re.compile(r"(<pre[\s>].*?</pre>)", re.S)
_KV = re.compile(r"^(?P<k>[^<>:\n]{2,40}?):\s+(?P<v>\S.*)$")
_BOLD_LINE = re.compile(r"<b>.+?</b>", re.S)
_TAG = re.compile(r"<[^>]+>")


def _is_heading(line: str) -> bool:
    if not _BOLD_LINE.search(line):
        return False
    outside = _BOLD_LINE.sub("", line).strip()
    return len(outside) <= 8 and "\n" not in line


def legacy_to_rich(text: str) -> Rich:
    """Turn classic Telegram-HTML (newline separated) into Rich HTML.

    * first bold line -> heading
    * runs of 'label: value' lines -> compact table
    * every other line -> its own paragraph
    """
    out: list[str] = []
    kv: list[tuple[str, str]] = []
    state = {"first": True}

    def flush() -> None:
        if len(kv) >= 2:
            out.append(table([[k, v] for k, v in kv], bordered=False, striped=True))
        else:
            out.extend(p(f"{k}: {v}") for k, v in kv)
        kv.clear()

    for chunk in _PRE.split(text.strip()):
        if chunk.startswith("<pre"):
            flush()
            out.append(chunk)
            state["first"] = False
            continue
        for raw in chunk.split("\n"):
            line = raw.strip()
            if not line:
                flush()
                continue
            if state["first"] and _is_heading(line):
                flush()
                out.append(h(re.sub(r"</?b>", "", line), 3))
                state["first"] = False
                continue
            state["first"] = False
            m = _KV.match(line)
            if m:
                kv.append((m["k"], m["v"]))
                continue
            flush()
            out.append(p(line))
    flush()
    return Rich("".join(out))


# ----------------------------------------------------------------------------- rich -> legacy
def to_legacy(html: str) -> str:
    """Best-effort classic Telegram HTML, used when Rich Messages are unavailable."""
    s = str(html)
    s = re.sub(r"<tg-button\b[^>]*>.*?</tg-button>", "", s, flags=re.S)   # buttons are re-sent as a normal keyboard
    s = re.sub(r"</?tg-button-row\b[^>]*>", "", s)
    s = re.sub(r"<tg-thinking>(.*?)</tg-thinking>", r"<i>\1</i>\n", s, flags=re.S)
    s = re.sub(r"<h[1-6]>(.*?)</h[1-6]>", r"<b>\1</b>\n", s, flags=re.S)
    s = re.sub(r"<summary>(.*?)</summary>", r"<b>\1</b>\n", s, flags=re.S)
    s = re.sub(r"<cite>(.*?)</cite>", r"\n— \1", s, flags=re.S)
    s = re.sub(r"</t[dh]>\s*<t[dh](?:\s[^>]*)?>", "  ", s)
    s = re.sub(r"</tr>", "\n", s)
    s = re.sub(r"</(?:p|li|footer|aside|caption)>", "\n", s)
    s = s.replace("<li>", "• ")
    s = re.sub(r"<hr\s*/?>", "──────────\n", s)
    s = re.sub(r"<img[^>]*>", "", s)
    s = re.sub(r"</?(?:p|ul|ol|li|table|tr|td|th|details|footer|aside|caption|mark|sup|sub|figure|figcaption)"
               r"(?:\s[^>]*)?/?>", "", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()[:4096]


def plain(html: str) -> str:
    return _TAG.sub("", to_legacy(html))
