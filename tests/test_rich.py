from kawaii.fonts import sc
from kawaii.richfmt import (Rich, bar, details, doc, h, legacy_to_rich, ol, p, plain, quote, table, to_legacy)


def test_bar():
    assert bar(5, 10, 10) == "▰▰▰▰▰▱▱▱▱▱"
    assert bar(0, 0) == "▱" * 10
    assert bar(99, 10, 4) == "▰▰▰▰"


def test_table_shape():
    t = table([["a", "b"], ["c", "d"]], header=["x", "y"], striped=True)
    assert t.startswith("<table bordered striped>") and t.count("<tr>") == 3 and "<th>x</th>" in t


def test_legacy_heading_and_kv_become_table():
    src = "🌸 <b>Wallet</b>\n\n👛 Balance: <b>5,000</b> Yen\n📈 Total earned: 9\n💼 Work: Ready"
    out = legacy_to_rich(src)
    assert isinstance(out, Rich)
    assert out.startswith("<h3>🌸 Wallet</h3>")
    assert "<table" in out and "<td>👛 Balance</td>" in out and out.count("<tr>") == 3


def test_single_kv_line_stays_paragraph():
    assert legacy_to_rich("Hello: world") == "<p>Hello: world</p>"


def test_every_line_gets_its_own_block():
    out = legacy_to_rich("line one\nline two\n\nline three")
    assert out.count("<p>") == 3


def test_pre_block_is_untouched():
    out = legacy_to_rich("<b>Card</b>\n<pre>a b\nc d</pre>\nbye")
    assert "<pre>a b\nc d</pre>" in out


def test_mention_link_survives():
    out = legacy_to_rich('hi <a href="tg://user?id=5">Neo</a>!')
    assert '<a href="tg://user?id=5">Neo</a>' in out


def test_to_legacy_roundtrip_is_readable():
    html = doc(h("Title", 2), quote("said", "me"), table([["a", "b"]]), details("More", p("body")), ol(["x", "y"], "A"))
    out = to_legacy(html)
    assert "<b>Title</b>" in out and "a  b" in out and "<b>More</b>" in out and "<table" not in out and "<details" not in out
    assert "—" in out


def test_plain_has_no_tags():
    assert "<" not in plain(doc(h("T", 1), p("x")))


def test_small_caps_inside_blocks_keeps_tags():
    assert sc("Hi <b>there</b>") == "ʜɪ <b>ᴛʜᴇʀᴇ</b>"


def test_glyph_swaps_emoji_and_keeps_text():
    from kawaii.icons import glyph
    out = glyph("🌸 Wallet 💴 5,000 ✅")
    assert out == "✿ Wallet ¥ 5,000 ✔"
    assert glyph("🏴‍☠️ x").startswith("☠")
    assert glyph("plain") == "plain"


# ----------------------------------------------------------------------------- buttons inside the card
from types import SimpleNamespace as NS

from kawaii.richfmt import brow, keyboard_to_html, tbtn, with_fallback


def _kb(*rows):
    return NS(inline_keyboard=[list(r) for r in rows])


def _b(text, cb=None, url=None, style=None):
    return NS(text=text, callback_data=cb, url=url, style=style)


def test_tbtn_callback_and_url():
    assert tbtn("▶ Play", data="ar:chess:5", style="success") == \
        '<tg-button type="callback_data" style="success" data="ar:chess:5">▶ Play</tg-button>'
    assert tbtn("Add", url="https://t.me/x?startgroup=true&a=1", style="link") == \
        '<tg-button type="url" url="https://t.me/x?startgroup=true&amp;a=1">Add</tg-button>'   # 'link' is callback-only
    assert tbtn("<b>Hi</b> & co", data="x") == '<tg-button type="callback_data" data="x">Hi &amp; co</tg-button>'


def test_tbtn_validates():
    import pytest
    with pytest.raises(ValueError):
        tbtn("x")
    with pytest.raises(ValueError):
        tbtn("x", data="a" * 65)


def test_keyboard_to_html_rows():
    out = keyboard_to_html(_kb([_b("A", "a:1", style="primary"), _b("B", "b:1")], [_b("Go", url="https://t.me/x")]))
    assert out.count("<tg-button-row>") == 2 and out.count("<tg-button ") == 3
    assert 'style="primary" data="a:1"' in out and 'type="url" url="https://t.me/x"' in out


def test_keyboard_to_html_refuses_what_cannot_be_embedded():
    assert keyboard_to_html(_kb([_b("A", "a")] * 9)) is None                       # >8 buttons in a row
    assert keyboard_to_html(_kb(*[[_b("A", "a")] for _ in range(11)])) is None     # >10 rows
    assert keyboard_to_html(_kb([_b("A", "a")]), used_rows=10) is None             # rows already in the card count
    assert keyboard_to_html(_kb([NS(text="S", callback_data=None, url=None, style=None)])) is None   # other button types
    assert keyboard_to_html(_kb()) == ""


def test_with_fallback_and_to_legacy_drops_buttons():
    html = with_fallback(doc(h("T", 2), table([["a", tbtn("Go", data="x")]]), brow(tbtn("B", data="y"))), "KB")
    assert isinstance(html, Rich) and html.fallback == "KB"
    out = to_legacy(html)
    assert "tg-button" not in out and "Go" not in out and "<b>T</b>" in out


def test_table_per_column_align():
    t = table([["a", "b"]], header=["x", "y"], aligns=[None, "center"])
    assert '<th>x</th>' in t and '<th align="center">y</th>' in t and '<td align="center">b</td>' in t
    
