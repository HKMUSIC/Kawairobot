"""Pure-Python chess: legal moves, check/mate/draw detection, SAN, undo and a small alpha-beta bot.

No third-party dependency (so it runs anywhere the bot runs). Squares are 0..63 with a1 = 0, h1 = 7, a8 = 56.
A move is a tuple (from_sq, to_sq, promo) where promo is '' or one of 'q', 'r', 'b', 'n'.
Pieces are one-character strings: 'PNBRQK' for White, 'pnbrqk' for Black, '.' for an empty square.
"""
from __future__ import annotations

import random
import time

FILES = "abcdefgh"
START = "RNBQKBNR" + "P" * 8 + "." * 32 + "p" * 8 + "rnbqkbnr"

Move = tuple  # (frm, to, promo)


def sq_name(sq: int) -> str:
    return FILES[sq & 7] + str((sq >> 3) + 1)


def parse_sq(name: str) -> int:
    return FILES.index(name[0]) + (int(name[1]) - 1) * 8


def uci(mv: Move) -> str:
    return sq_name(mv[0]) + sq_name(mv[1]) + mv[2]


def _on(f: int, r: int) -> bool:
    return 0 <= f < 8 and 0 <= r < 8


def _table(deltas):
    out = []
    for sq in range(64):
        f, r = sq & 7, sq >> 3
        out.append([(r + dr) * 8 + f + df for df, dr in deltas if _on(f + df, r + dr)])
    return out


def _rays(dirs):
    out = []
    for sq in range(64):
        f, r = sq & 7, sq >> 3
        rays = []
        for df, dr in dirs:
            ray, x, y = [], f + df, r + dr
            while _on(x, y):
                ray.append(y * 8 + x)
                x += df
                y += dr
            if ray:
                rays.append(ray)
        out.append(rays)
    return out


_KNIGHT = _table([(1, 2), (2, 1), (-1, 2), (-2, 1), (1, -2), (2, -1), (-1, -2), (-2, -1)])
_KING = _table([(1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)])
_ROOK_R = _rays([(1, 0), (-1, 0), (0, 1), (0, -1)])
_BISHOP_R = _rays([(1, 1), (1, -1), (-1, 1), (-1, -1)])
_PAWN_ATT = {True: _table([(-1, 1), (1, 1)]), False: _table([(-1, -1), (1, -1)])}
# squares a pawn of the given colour must stand on to attack a square (reverse of the above)
_PAWN_FROM = {True: _table([(-1, -1), (1, -1)]), False: _table([(-1, 1), (1, 1)])}

_CASTLE_LOSS = {0: "Q", 7: "K", 4: "KQ", 56: "q", 63: "k", 60: "kq"}
_VALUE = {"P": 100, "N": 320, "B": 330, "R": 500, "Q": 900, "K": 0}
_MATE = 100000


def _white(p: str) -> bool:
    return p.isupper()


class Board:
    def __init__(self, squares: str = START):
        self.sq: list[str] = list(squares)
        self.white = True                # side to move
        self.castling = "KQkq"
        self.ep = -1                     # en-passant target square (only set when a pawn can really capture)
        self.half = 0                    # half-move clock (50-move rule)
        self.full = 1
        self.king = {True: 4, False: 60}
        self.stack: list = []
        self.keys: list = [self._key()]
        self.sans: list[str] = []        # SAN of every played move (kept in sync with the stack)

    # ------------------------------------------------------------------ attacks
    def attacked(self, sq: int, by_white: bool) -> bool:
        b = self.sq
        pawn, knight, king = ("P", "N", "K") if by_white else ("p", "n", "k")
        for s in _PAWN_FROM[by_white][sq]:
            if b[s] == pawn:
                return True
        for s in _KNIGHT[sq]:
            if b[s] == knight:
                return True
        for s in _KING[sq]:
            if b[s] == king:
                return True
        rook, bishop, queen = ("R", "B", "Q") if by_white else ("r", "b", "q")
        for ray in _ROOK_R[sq]:
            for s in ray:
                p = b[s]
                if p != ".":
                    if p == rook or p == queen:
                        return True
                    break
        for ray in _BISHOP_R[sq]:
            for s in ray:
                p = b[s]
                if p != ".":
                    if p == bishop or p == queen:
                        return True
                    break
        return False

    def in_check(self, white: bool | None = None) -> bool:
        w = self.white if white is None else white
        return self.attacked(self.king[w], not w)

    # ------------------------------------------------------------------ generation
    def pseudo_moves(self, captures_only: bool = False) -> list[Move]:
        b, w = self.sq, self.white
        out: list[Move] = []
        for frm in range(64):
            p = b[frm]
            if p == "." or _white(p) != w:
                continue
            t = p.upper()
            if t == "P":
                step = 8 if w else -8
                last = 7 if w else 0
                start = 1 if w else 6
                r = frm >> 3
                to = frm + step
                if b[to] == "." and (not captures_only or (to >> 3) == last):
                    if (to >> 3) == last:
                        out += [(frm, to, c) for c in "qrbn"]
                    else:
                        out.append((frm, to, ""))
                        if r == start and b[to + step] == "." and not captures_only:
                            out.append((frm, to + step, ""))
                for to in _PAWN_ATT[w][frm]:
                    tp = b[to]
                    if (tp != "." and _white(tp) != w) or to == self.ep:
                        if (to >> 3) == last:
                            out += [(frm, to, c) for c in "qrbn"]
                        else:
                            out.append((frm, to, ""))
            elif t == "N" or t == "K":
                for to in (_KNIGHT if t == "N" else _KING)[frm]:
                    tp = b[to]
                    if tp == "." and not captures_only or (tp != "." and _white(tp) != w):
                        out.append((frm, to, ""))
                if t == "K" and not captures_only:
                    self._castles(out)
            else:
                rays = []
                if t in "RQ":
                    rays += _ROOK_R[frm]
                if t in "BQ":
                    rays += _BISHOP_R[frm]
                for ray in rays:
                    for to in ray:
                        tp = b[to]
                        if tp == ".":
                            if not captures_only:
                                out.append((frm, to, ""))
                            continue
                        if _white(tp) != w:
                            out.append((frm, to, ""))
                        break
        return out

    def _castles(self, out: list[Move]) -> None:
        b, w = self.sq, self.white
        base = 0 if w else 56
        if self.king[w] != base + 4:
            return
        rights = self.castling
        k, q = ("K", "Q") if w else ("k", "q")
        rook = "R" if w else "r"
        if k in rights and b[base + 7] == rook and b[base + 5] == "." and b[base + 6] == "." \
                and not self.attacked(base + 4, not w) and not self.attacked(base + 5, not w) \
                and not self.attacked(base + 6, not w):
            out.append((base + 4, base + 6, ""))
        if q in rights and b[base] == rook and b[base + 1] == "." and b[base + 2] == "." and b[base + 3] == "." \
                and not self.attacked(base + 4, not w) and not self.attacked(base + 3, not w) \
                and not self.attacked(base + 2, not w):
            out.append((base + 4, base + 2, ""))

    def legal_moves(self) -> list[Move]:
        out = []
        for mv in self.pseudo_moves():
            self.make(mv, record=False)
            if not self.attacked(self.king[not self.white], self.white):
                out.append(mv)
            self.unmake(record=False)
        return out

    def moves_from(self, frm: int) -> list[Move]:
        return [m for m in self.legal_moves() if m[0] == frm]

    # ------------------------------------------------------------------ make / unmake
    def make(self, mv: Move, record: bool = True) -> None:
        frm, to, promo = mv
        b, w = self.sq, self.white
        piece, cap, cap_sq = b[frm], b[to], to
        if piece in "Pp" and to == self.ep and cap == ".":
            cap_sq = to - 8 if w else to + 8
            cap = b[cap_sq]
        self.stack.append((mv, piece, cap, cap_sq, self.castling, self.ep, self.half, self.full,
                           self.king[True], self.king[False]))
        b[frm] = "."
        b[cap_sq] = "."
        b[to] = (promo.upper() if w else promo) if promo else piece
        if piece in "Kk":
            self.king[w] = to
            if abs(to - frm) == 2:  # castling: move the rook too
                if to > frm:
                    b[to - 1], b[frm + 3] = b[frm + 3], "."
                else:
                    b[to + 1], b[frm - 4] = b[frm - 4], "."
        rights = self.castling
        for s in (frm, to):
            if s in _CASTLE_LOSS:
                for c in _CASTLE_LOSS[s]:
                    rights = rights.replace(c, "")
        self.castling = rights
        self.ep = -1
        if piece in "Pp" and abs(to - frm) == 16:
            mid = (frm + to) // 2
            enemy = "p" if w else "P"
            if any(b[s] == enemy for s in ((to - 1,) if (to & 7) > 0 else ()) + ((to + 1,) if (to & 7) < 7 else ())):
                self.ep = mid
        self.half = 0 if (piece in "Pp" or cap != ".") else self.half + 1
        if not w:
            self.full += 1
        self.white = not w
        if record:
            self.keys.append(self._key())

    def unmake(self, record: bool = True) -> None:
        mv, piece, cap, cap_sq, castling, ep, half, full, kw, kb = self.stack.pop()
        frm, to, _ = mv
        b = self.sq
        self.white = not self.white
        b[frm] = piece
        b[to] = "."
        b[cap_sq] = cap
        if piece in "Kk" and abs(to - frm) == 2:
            if to > frm:
                b[frm + 3], b[to - 1] = b[to - 1], "."
            else:
                b[frm - 4], b[to + 1] = b[to + 1], "."
        self.castling, self.ep, self.half, self.full = castling, ep, half, full
        self.king[True], self.king[False] = kw, kb
        if record:
            self.keys.pop()

    # ------------------------------------------------------------------ game level
    def _key(self):
        return ("".join(self.sq), self.white, self.castling, self.ep)

    def push(self, mv: Move) -> str:
        """Play a legal move, return its SAN."""
        s = self.san(mv)
        self.make(mv)
        self.sans.append(s)
        return s

    def pop(self) -> Move:
        mv = self.stack[-1][0]
        self.unmake()
        self.sans.pop()
        return mv

    def san(self, mv: Move) -> str:
        frm, to, promo = mv
        b = self.sq
        piece = b[frm].upper()
        if piece == "K" and abs(to - frm) == 2:
            s = "O-O" if to > frm else "O-O-O"
        else:
            cap = b[to] != "." or (piece == "P" and (to & 7) != (frm & 7))
            if piece == "P":
                s = (FILES[frm & 7] + "x" if cap else "") + sq_name(to) + ("=" + promo.upper() if promo else "")
            else:
                others = [m for m in self.legal_moves() if m != mv and m[1] == to and b[m[0]] == b[frm]]
                dis = ""
                if others:
                    if all((m[0] & 7) != (frm & 7) for m in others):
                        dis = FILES[frm & 7]
                    elif all((m[0] >> 3) != (frm >> 3) for m in others):
                        dis = str((frm >> 3) + 1)
                    else:
                        dis = sq_name(frm)
                s = piece + dis + ("x" if cap else "") + sq_name(to)
        self.make(mv, record=False)
        if self.in_check():
            s += "#" if not self.legal_moves() else "+"
        self.unmake(record=False)
        return s

    def parse(self, text: str):
        """Typed move -> legal move tuple or None. Accepts UCI (e2e4, e7e8q) and SAN (Nf3, exd5, O-O, e8=Q, +/# optional)."""
        t = (text or "").strip()
        if not t:
            return None
        legal = self.legal_moves()
        low = t.lower()
        if len(low) in (4, 5) and low[0] in FILES and low[1] in "12345678" and low[2] in FILES and low[3] in "12345678":
            promo = low[4] if len(low) == 5 else ""
            if promo and promo not in "qrbn":
                return None
            cand = [m for m in legal if m[0] == parse_sq(low[:2]) and m[1] == parse_sq(low[2:4])]
            if promo:
                cand = [m for m in cand if m[2] == promo]
            elif any(m[2] for m in cand):
                cand = [m for m in cand if m[2] == "q"]        # "e7e8" -> queen
            return cand[0] if cand else None

        def norm(x: str) -> str:
            return x.replace("0", "O").replace("+", "").replace("#", "").replace("=", "").replace("x", "").replace(":", "")

        want = {norm(t)}
        if low.startswith("o-o"):
            want = {low.replace("o", "O")}
        elif t[0] in "nrqk" or (t[0] == "b" and len(t) > 2 and t[1] != "x"):   # 'nf3' -> 'Nf3', 'bc4' -> 'Bc4'
            want.add(norm(t[0].upper() + t[1:]))
        if t[-1] in "QRBN":
            want.add(norm(t)[:-1] + t[-1])
        if t[-1] in "qrbn":
            want.add(norm(t)[:-1] + t[-1].upper())
        for m in legal:
            if norm(self.san(m)) in want:
                return m
        return None

    def insufficient_material(self) -> bool:
        minors, bishops_sq = [], []
        for s, p in enumerate(self.sq):
            t = p.upper()
            if p == "." or t == "K":
                continue
            if t in "PRQ":
                return False
            minors.append(t)
            if t == "B":
                bishops_sq.append(((s & 7) + (s >> 3)) & 1)
        if len(minors) <= 1:
            return True
        return all(t == "B" for t in minors) and len(set(bishops_sq)) == 1

    def result(self) -> tuple[str, str | None]:
        """('ongoing'|'checkmate'|'stalemate'|'draw', reason). On 'checkmate' the side to move has lost."""
        if not self.legal_moves():
            return ("checkmate", None) if self.in_check() else ("stalemate", None)
        if self.insufficient_material():
            return "draw", "insufficient material"
        if self.keys.count(self.keys[-1]) >= 3:
            return "draw", "threefold repetition"
        if self.half >= 100:
            return "draw", "50-move rule"
        return "ongoing", None

    def captured(self) -> tuple[list[str], list[str]]:
        """Pieces missing from the board: (white pieces lost, black pieces lost), strongest first."""
        full = {"P": 8, "N": 2, "B": 2, "R": 2, "Q": 1}
        have: dict[str, int] = {}
        for p in self.sq:
            if p not in ".Kk":
                have[p] = have.get(p, 0) + 1
        lost_w, lost_b = [], []
        for t in "QRBNP":
            lost_w += [t] * max(0, full[t] - have.get(t, 0))
            lost_b += [t.lower()] * max(0, full[t] - have.get(t.lower(), 0))
        return lost_w, lost_b

    def perft(self, depth: int) -> int:
        if depth == 0:
            return 1
        n = 0
        for mv in self.pseudo_moves():
            self.make(mv, record=False)
            if not self.attacked(self.king[not self.white], self.white):
                n += 1 if depth == 1 else self.perft(depth - 1)
            self.unmake(record=False)
        return n

    @classmethod
    def from_fen(cls, fen: str) -> "Board":
        parts = fen.split()
        rows = parts[0].split("/")
        sq = ["."] * 64
        for i, row in enumerate(rows):
            r, f = 7 - i, 0
            for ch in row:
                if ch.isdigit():
                    f += int(ch)
                else:
                    sq[r * 8 + f] = ch
                    f += 1
        bd = cls("".join(sq))
        bd.white = parts[1] == "w"
        bd.castling = "" if parts[2] == "-" else parts[2]
        bd.ep = -1 if parts[3] == "-" else parse_sq(parts[3])
        bd.half = int(parts[4]) if len(parts) > 4 else 0
        bd.full = int(parts[5]) if len(parts) > 5 else 1
        bd.king = {True: bd.sq.index("K"), False: bd.sq.index("k")}
        bd.keys = [bd._key()]
        return bd


# ---------------------------------------------------------------------------------------- bot
_CENTER = [0, 1, 2, 3, 3, 2, 1, 0]


def _pst(p: str, s: int) -> int:
    f, r = s & 7, s >> 3
    t = p.upper()
    if not p.isupper():
        r = 7 - r
    c = _CENTER[f] + _CENTER[r]
    if t == "P":
        return r * 6 + (c * 2 if 2 <= r <= 5 else 0)
    if t == "N":
        return c * 6 - 12
    if t == "B":
        return c * 3
    if t == "R":
        return 6 if r == 6 else 0
    if t == "Q":
        return c
    return 10 if r == 0 else -r * 10             # king: stay on the back rank


def evaluate(bd: Board) -> int:
    """Static score in centipawns from the side-to-move's point of view."""
    score = 0
    for s, p in enumerate(bd.sq):
        if p == ".":
            continue
        v = _VALUE[p.upper()] + _pst(p, s)
        score += v if p.isupper() else -v
    return score if bd.white else -score


class _Timeout(Exception):
    pass


class Bot:
    """Iterative-deepening negamax with alpha-beta, MVV-LVA ordering and a capture quiescence search."""

    def __init__(self, max_depth: int = 3, think: float = 2.0, rng: random.Random | None = None):
        self.max_depth, self.think = max_depth, think
        self.rng = rng or random.Random()
        self.deadline = 0.0
        self.nodes = 0

    def _order(self, bd: Board, moves: list[Move]) -> list[Move]:
        b = bd.sq

        def key(m):
            v = 0
            if b[m[1]] != ".":
                v = 10 * _VALUE[b[m[1]].upper()] - _VALUE[b[m[0]].upper()] + 1000
            elif b[m[0]] in "Pp" and (m[0] & 7) != (m[1] & 7):
                v = 1100
            if m[2]:
                v += 800
            return -v
        return sorted(moves, key=key)

    def _tick(self):
        self.nodes += 1
        if self.nodes & 255 == 0 and time.monotonic() > self.deadline:
            raise _Timeout

    def _quiesce(self, bd: Board, alpha: int, beta: int, qd: int) -> int:
        self._tick()
        stand = evaluate(bd)
        if qd == 0:
            return stand
        if stand >= beta:
            return stand
        alpha = max(alpha, stand)
        for mv in self._order(bd, bd.pseudo_moves(captures_only=True)):
            bd.make(mv, record=False)
            if bd.attacked(bd.king[not bd.white], bd.white):
                bd.unmake(record=False)
                continue
            sc = -self._quiesce(bd, -beta, -alpha, qd - 1)
            bd.unmake(record=False)
            if sc >= beta:
                return sc
            alpha = max(alpha, sc)
        return alpha

    def _search(self, bd: Board, depth: int, alpha: int, beta: int, ply: int) -> int:
        self._tick()
        if depth == 0:
            return self._quiesce(bd, alpha, beta, 4)
        best, legal = -_MATE, 0
        for mv in self._order(bd, bd.pseudo_moves()):
            bd.make(mv, record=False)
            if bd.attacked(bd.king[not bd.white], bd.white):
                bd.unmake(record=False)
                continue
            legal += 1
            sc = -self._search(bd, depth - 1, -beta, -alpha, ply + 1)
            bd.unmake(record=False)
            if sc > best:
                best = sc
            alpha = max(alpha, sc)
            if alpha >= beta:
                break
        if legal == 0:
            return -_MATE + ply if bd.in_check() else 0
        return best

    def choose(self, bd: Board) -> Move | None:
        moves = bd.legal_moves()
        if not moves:
            return None
        if len(moves) == 1:
            return moves[0]
        self.rng.shuffle(moves)                      # variety between equal moves
        moves = self._order(bd, moves)
        best_move = moves[0]
        self.deadline = time.monotonic() + self.think
        self.nodes = 0
        base = len(bd.stack)
        for depth in range(1, self.max_depth + 1):
            try:
                alpha, cur_best, cur_score = -_MATE - 1, None, -_MATE - 1
                for mv in moves:
                    bd.make(mv, record=False)
                    sc = -self._search(bd, depth - 1, -_MATE - 1, -alpha, 1)
                    bd.unmake(record=False)
                    if sc > cur_score:
                        cur_score, cur_best = sc, mv
                    alpha = max(alpha, sc)
                best_move = cur_best
                moves.remove(cur_best)
                moves.insert(0, cur_best)
                if cur_score > _MATE - 50:
                    break
            except _Timeout:
                while len(bd.stack) > base:                         # restore after an aborted search
                    bd.unmake(record=False)
                break
        return best_move
