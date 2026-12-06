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
