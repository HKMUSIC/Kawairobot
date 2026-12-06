"""Chess board -> PNG (used by handlers/chess_h.py).

Pure Pillow, no font files needed for the pieces (they are drawn as vector shapes), so it works on a bare
python:3.12-slim image.

render_board(squares, flip=False, selected=None, targets=None, last=None, check_sq=None) -> PNG bytes

  squares   64-char string, index 0 = a1 ... 63 = h8, "." empty, uppercase = white, lowercase = black
  flip      True -> black at the bottom
  selected  square index of the selected piece (highlighted)
  targets   {square: is_capture}; grey dot on quiet moves, red ring on captures
  last      (from_sq, to_sq) of the last move (soft highlight)
  check_sq  square of the king in check (red glow)
"""
from __future__ import annotations

import io
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

CELL = 84               # px per square (final image)
MARGIN = 30             # room for the a-h / 1-8 coordinates
SS = 3                  # supersampling factor for smooth edges

LIGHT = (240, 241, 243)
DARK = (170, 177, 186)
FRAME = (38, 40, 46)
COORD = (205, 208, 214)
SEL = (255, 214, 90)
LASTMV = (255, 233, 150)
CHECK = (232, 76, 76)
DOT = (96, 102, 112)
RING = (214, 48, 49)

W_FILL, W_LINE = (250, 250, 250), (30, 30, 34)
B_FILL, B_LINE = (52, 54, 62), (12, 12, 14)
B_DETAIL = (235, 235, 240)


# --------------------------------------------------------------------------- piece shapes
# Unit coordinates: x in [-1, 1], y in [-1, 1] (y down), the piece sits roughly in [-0.62, 0.62].
def _base() -> list[list[tuple[float, float]]]:
    return [[(-0.52, 0.60), (-0.52, 0.48), (-0.40, 0.40), (0.40, 0.40), (0.52, 0.48), (0.52, 0.60)]]


def _shapes(kind: str):
    """Return (polygons, circles[(cx, cy, r)], detail_lines[((x1,y1),(x2,y2))])."""
    polys: list[list[tuple[float, float]]] = []
    circles: list[tuple[float, float, float]] = []
    lines: list[tuple[tuple[float, float], tuple[float, float]]] = []
    polys += _base()
    if kind == "P":
        polys.append([(-0.16, -0.10), (0.16, -0.10), (0.30, 0.40), (-0.30, 0.40)])
        polys.append([(-0.26, -0.10), (0.26, -0.10), (0.20, -0.02), (-0.20, -0.02)])
        circles.append((0.0, -0.32, 0.22))
    elif kind == "R":
        polys.append([(-0.30, 0.40), (-0.24, -0.22), (0.24, -0.22), (0.30, 0.40)])
        polys.append([(-0.36, -0.22), (-0.36, -0.56), (-0.20, -0.56), (-0.20, -0.44), (-0.08, -0.44), (-0.08, -0.56),
                      (0.08, -0.56), (0.08, -0.44), (0.20, -0.44), (0.20, -0.56), (0.36, -0.56), (0.36, -0.22)])
        lines.append(((-0.36, -0.22), (0.36, -0.22)))
    elif kind == "N":
        polys.append([(-0.38, 0.40), (-0.32, 0.12), (-0.12, -0.12), (-0.50, -0.02), (-0.58, -0.14), (-0.40, -0.40),
                      (-0.28, -0.60), (-0.14, -0.48), (0.02, -0.62), (0.26, -0.42), (0.40, -0.02), (0.38, 0.40)])
        circles.append((-0.14, -0.34, 0.045))
    elif kind == "B":
        polys.append([(-0.28, 0.40), (-0.12, -0.12), (0.12, -0.12), (0.28, 0.40)])
        polys.append([(-0.22, -0.10), (0.22, -0.10), (0.16, -0.02), (-0.16, -0.02)])
        polys.append([(0.0, -0.60), (0.20, -0.34), (0.20, -0.18), (-0.20, -0.18), (-0.20, -0.34)])
        circles.append((0.0, -0.64, 0.07))
        lines.append(((0.0, -0.46), (0.0, -0.30)))
        lines.append(((-0.08, -0.38), (0.08, -0.38)))
    elif kind == "Q":
        polys.append([(-0.30, 0.40), (-0.34, -0.10), (0.34, -0.10), (0.30, 0.40)])
        polys.append([(-0.46, -0.50), (-0.28, -0.20), (-0.20, -0.52), (-0.08, -0.20), (0.0, -0.58), (0.08, -0.20),
                      (0.20, -0.52), (0.28, -0.20), (0.46, -0.50), (0.38, -0.06), (-0.38, -0.06)])
        for cx, cy in ((-0.46, -0.54), (-0.20, -0.58), (0.0, -0.64), (0.20, -0.58), (0.46, -0.54)):
            circles.append((cx, cy, 0.07))
    elif kind == "K":
        polys.append([(-0.30, 0.40), (-0.34, -0.14), (0.34, -0.14), (0.30, 0.40)])
        polys.append([(-0.40, -0.14), (-0.30, -0.40), (0.30, -0.40), (0.40, -0.14)])
        polys.append([(-0.06, -0.40), (-0.06, -0.52), (-0.18, -0.52), (-0.18, -0.62), (-0.06, -0.62), (-0.06, -0.74),
                      (0.06, -0.74), (0.06, -0.62), (0.18, -0.62), (0.18, -0.52), (0.06, -0.52), (0.06, -0.40)])
        lines.append(((-0.30, -0.14), (0.30, -0.14)))
    return polys, circles, lines


def _piece(d: ImageDraw.ImageDraw, cx: float, cy: float, size: float, p: str) -> None:
    white = p.isupper()
    fill, line = (W_FILL, W_LINE) if white else (B_FILL, B_LINE)
    detail = W_LINE if white else B_DETAIL
    polys, circles, lines = _shapes(p.upper())
    k = size * 0.5
    lw = max(2, int(size * 0.035))

    def tp(pt):
        return (cx + pt[0] * k * 1.45, cy + pt[1] * k * 1.45 + k * 0.08)

    for poly in polys:
        pts = [tp(q) for q in poly]
        d.polygon(pts, fill=fill)
        d.line(pts + [pts[0]], fill=line, width=lw, joint="curve")
    for ccx, ccy, r in circles:
        x, y = tp((ccx, ccy))
        rr = r * k * 1.45
        if r <= 0.05:          # tiny eye of the knight
            d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=detail)
        else:
            d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=fill, outline=line, width=lw)
    for a, b in lines:
        d.line([tp(a), tp(b)], fill=detail, width=max(1, lw - 1))


# --------------------------------------------------------------------------- fonts
@lru_cache(maxsize=1)
def _font(size: int):
    for name in ("DejaVuSans-Bold.ttf", "DejaVuSans.ttf", "Arial.ttf", "arial.ttf", "LiberationSans-Regular.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)       # Pillow >= 10.1
    except TypeError:
        return ImageFont.load_default()


# --------------------------------------------------------------------------- main entry
def render_board(squares: str, *, flip: bool = False, selected: int | None = None,
                 targets: dict[int, bool] | None = None, last: tuple[int, int] | None = None,
                 check_sq: int | None = None) -> bytes:
    targets = targets or {}
    cell, margin = CELL * SS, MARGIN * SS
    side = cell * 8 + margin * 2
    img = Image.new("RGB", (side, side), FRAME)
    d = ImageDraw.Draw(img)

    def pos(sq: int) -> tuple[int, int]:
        f, r = sq & 7, sq >> 3
        col, row = (7 - f, r) if flip else (f, 7 - r)
        return margin + col * cell, margin + row * cell

    # squares
    for sq in range(64):
        x, y = pos(sq)
        f, r = sq & 7, sq >> 3
        colour = DARK if (f + r) % 2 == 0 else LIGHT
        if last and sq in last:
            colour = tuple((a + b) // 2 for a, b in zip(colour, LASTMV))
        if selected is not None and sq == selected:
            colour = SEL
        d.rectangle([x, y, x + cell - 1, y + cell - 1], fill=colour)
        if check_sq is not None and sq == check_sq:
            for i, a in enumerate((70, 110, 150)):       # soft red glow
                pad = int(cell * (0.34 - i * 0.1))
                glow = tuple(int(c * (a / 255) + base * (1 - a / 255)) for c, base in zip(CHECK, colour))
                d.ellipse([x + pad, y + pad, x + cell - pad, y + cell - pad], fill=glow)

    # pieces
    for sq in range(64):
        p = squares[sq]
        if p != ".":
            x, y = pos(sq)
            _piece(d, x + cell / 2, y + cell / 2, cell * 0.86, p)

    # legal-move markers (on top of pieces so captures stay visible)
    for sq, cap in targets.items():
        x, y = pos(sq)
        cx, cy = x + cell / 2, y + cell / 2
        if cap:
            r = cell * 0.46
            d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=RING, width=int(cell * 0.075))
        else:
            r = cell * 0.15
            d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=DOT)

    # coordinates
    font = _font(14 * SS)
    files = "abcdefgh"[::-1] if flip else "abcdefgh"
    ranks = "12345678" if flip else "87654321"
    for i in range(8):
        cx = margin + i * cell + cell / 2
        cy = margin + i * cell + cell / 2
        for yy in (margin // 2, margin + cell * 8 + margin // 2):
            d.text((cx, yy), files[i], fill=COORD, font=font, anchor="mm")
        for xx in (margin // 2, margin + cell * 8 + margin // 2):
            d.text((xx, cy), ranks[i], fill=COORD, font=font, anchor="mm")

    out = img.resize((CELL * 8 + MARGIN * 2,) * 2, Image.LANCZOS)
    buf = io.BytesIO()
    out.save(buf, "PNG", optimize=True)
    return buf.getvalue()
