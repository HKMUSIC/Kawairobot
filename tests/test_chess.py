"""Chess engine tests (pure Python, no Telegram needed). perft numbers are the published reference values."""
import random

from kawaii.games.chess_engine import Bot, Board, parse_sq, uci


def mv(b, s):
    m = (parse_sq(s[:2]), parse_sq(s[2:4]), s[4:])
    assert m in b.legal_moves(), s
    return b.push(m)


def test_perft_start_position():
    assert [Board().perft(d) for d in (1, 2, 3)] == [20, 400, 8902]


def test_perft_kiwipete_castling_ep_promotion():
    b = Board.from_fen("r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1")
    assert [b.perft(d) for d in (1, 2, 3)] == [48, 2039, 97862]
    assert [Board.from_fen("8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1").perft(d) for d in (1, 2, 3, 4)] == [14, 191, 2812, 43238]
    assert [Board.from_fen("r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1").perft(d) for d in (1, 2, 3)] == [6, 264, 9467]


def test_fools_mate_and_san():
    b = Board()
    assert [mv(b, x) for x in ("f2f3", "e7e5", "g2g4", "d8h4")] == ["f3", "e5", "g4", "Qh4#"]
    assert b.result() == ("checkmate", None)


def test_castling_san_and_stalemate():
    b = Board()
    assert [mv(b, x) for x in "e2e4 e7e5 g1f3 b8c6 f1b5 a7a6 e1g1".split()][-1] == "O-O"
    assert Board.from_fen("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1").result() == ("stalemate", None)


def test_en_passant_promotion_san():
    e = Board.from_fen("4k3/P7/8/3pP3/8/8/8/4K3 w - d6 0 1")
    assert e.san((parse_sq("e5"), parse_sq("d6"), "")) == "exd6"
    assert e.san((parse_sq("a7"), parse_sq("a8"), "q")) == "a8=Q+"


def test_draws():
    b = Board()
    for _ in range(2):
        for x in "g1f3 g8f6 f3g1 f6g8".split():
            mv(b, x)
    assert b.result() == ("draw", "threefold repetition")
    assert Board.from_fen("8/8/4k3/8/8/3K4/8/8 w - - 0 1").result() == ("draw", "insufficient material")
    assert Board.from_fen("8/8/4k3/8/8/3K4/8/R7 w - - 100 80").result() == ("draw", "50-move rule")
    assert Board.from_fen("8/8/4k3/8/8/3K4/8/R7 w - - 99 80").result()[0] == "ongoing"


def test_undo_restores_everything():
    b = Board()
    key = b._key()
    for x in "e2e4 d7d5 e4d5 d8d5".split():
        mv(b, x)
    for _ in range(4):
        b.pop()
    assert b._key() == key and not b.sans and not b.stack and len(b.keys) == 1


def test_bot_finds_mate_in_one_and_keeps_board_intact():
    b = Board.from_fen("6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1")
    assert uci(Bot(think=1.0, rng=random.Random(1)).choose(b)) == "a1a8"
    assert not b.stack


def test_bot_selfplay_only_plays_legal_moves():
    b, bot = Board(), Bot(max_depth=2, think=0.2, rng=random.Random(3))
    for _ in range(60):
        if b.result()[0] != "ongoing":
            break
        m = bot.choose(b)
        assert m in b.legal_moves()
        b.push(m)
