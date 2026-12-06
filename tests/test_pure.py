import random
from datetime import datetime, timezone

from kawaii.data.questions import build_all
from kawaii.fonts import sc
from kawaii.games import engine as E
from kawaii.services.economy import calc_tax, parse_amount, rob_chance


def test_small_caps_basic():
    assert sc("Welcome to KAWAII!") == "ᴡᴇʟᴄᴏᴍᴇ ᴛᴏ ᴋᴀᴡᴀɪɪ!"


def test_small_caps_keeps_technical_parts():
    out = sc("Use /shield 1d for 5,000 Yen {name} <b>hi</b> https://t.me/x @bob")
    assert "/shield" in out and "1d" in out and "5,000" in out and "{name}" in out
    assert "<b>" in out and "</b>" in out and "https://t.me/x" in out and "@bob" in out
    assert "ʏᴇɴ" in out


def test_tax_example_from_spec():
    assert calc_tax(2000, 0.012) == 24
    assert 2000 - calc_tax(2000, 0.012) == 1976


def test_tax_rounding_half_up():
    assert calc_tax(125, 0.012) == 2   # 1.5 -> 2
    assert calc_tax(1, 0.012) == 0
    assert calc_tax(20000, 0.012) == 240


def test_parse_amount():
    assert parse_amount("20000") == 20000 and parse_amount("20,000") == 20000 and parse_amount("5k") == 5000
    assert parse_amount(None) is None
    for bad in ("abc", "-5", "1.5"):
        try:
            parse_amount(bad)
            assert False
        except ValueError:
            pass


def test_rob_chance_bounds():
    assert 0.15 <= rob_chance(0.5, 1, 1000) <= 0.95
    assert rob_chance(0.5, 1000, 1000) < rob_chance(0.5, 10, 1000)


def test_rps():
    assert E.rps_winner("r", "s") == 1 and E.rps_winner("r", "p") == 2 and E.rps_winner("p", "p") == 0


def test_bingo():
    card = E.make_card(random.Random(1))
    flat = [c for r in card for c in r if c is not None]
    assert len(flat) == 24 and len(set(flat)) == 24 and card[2][2] is None
    assert not E.card_has_bingo(card, set())
    assert E.card_has_bingo(card, set(card[0]) - {None})
    assert E.card_has_bingo(card, {card[i][i] for i in range(5)} - {None})
    assert E.card_has_bingo(card, {card[r][1] for r in range(5)})


def test_hangman_mask():
    assert E.mask_word("kawaii", {"a", "i"}) == "_ A _ A I I"


def test_mafia():
    r = E.mafia_roles(8)
    assert r.count("mafia") == 2 and "doctor" in r and "detective" in r and len(r) == 8
    roles = {1: "mafia", 2: "villager", 3: "villager"}
    assert E.mafia_winner(roles, {1, 2, 3}) is None
    assert E.mafia_winner(roles, {1, 2}) == "mafia"
    assert E.mafia_winner(roles, {2, 3}) == "village"


def test_question_bank_is_consistent():
    docs = build_all()
    assert len(docs) > 300
    ids = set()
    for d in docs:
        assert d["id"] not in ids
        ids.add(d["id"])
        assert len(d["options"]) == 4 and len(set(d["options"])) == 4 and 0 <= d["answer_index"] < 4
        if d["kind"] == "math":
            q = d["question"]
            ans = d["options"][d["answer_index"]]
            if "cube" in q:
                assert int(ans) == int(q.split()[0]) ** 3
            elif "square" in q:
                assert int(ans) == int(q.split()[0]) ** 2
            elif "×" in q:
                a, b = q.split("=")[0].split("×")
                assert int(ans) == int(a) * int(b)


def test_next_run_fixed_and_interval():
    from kawaii.services.quiz import next_run
    t = datetime(2026, 12, 6, 10, 0, tzinfo=timezone.utc)
    cfg = {"fixed_times": [], "interval_min": 30, "tz_offset_min": 0}
    assert next_run(cfg, t) == datetime(2026, 12, 6, 10, 30, tzinfo=timezone.utc)
    cfg = {"fixed_times": ["09:00", "18:30"], "interval_min": 30, "tz_offset_min": 0}
    assert next_run(cfg, t) == datetime(2026, 12, 6, 18, 30, tzinfo=timezone.utc)
    cfg = {"fixed_times": ["09:00"], "interval_min": 30, "tz_offset_min": 330}  # IST 09:00 = 03:30 UTC
    assert next_run(cfg, t) == datetime(2026, 12, 7, 3, 30, tzinfo=timezone.utc)


def test_button_colours():
    from kawaii.ui import _auto_style
    assert _auto_style("🔙 Back", "x") == "primary"
    assert _auto_style("🎁 Daily", "x") == "success"
    assert _auto_style("📣 Send", "x") == "success"       # 'send' must not match 'end'
    assert _auto_style("✖️ Cancel", "x") == "danger"
    assert _auto_style("😈 Dare", "x") == "danger"
    assert _auto_style("🎭 Truth or Dare", "x") != "danger"
    assert _auto_style("🧾 Transactions", "a") in ("primary", "success")
