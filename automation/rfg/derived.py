"""Derived forms: every entry is written only in irreducibles (see irreducibles.py).

Some forms have several decompositions (e.g. a square as one closed path, as four
rotated lines, or as a scaled cut through a grid); `DECOMPOSITIONS` keeps them side by
side so learners can practise decomposing and recomposing the same form.
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path as FsPath
from typing import Callable, Dict, List

from .irreducibles import (Clip, Cut, Group, Mark, Path, Piece, Repeat, Transform, Turn,
                           compose, describe, inventory, rotate, scale, to_svg, translate)

C = 200.0  # canvas centre for a 400 x 400 view


def at(node, x=C, y=C, deg=0.0, s=1.0):
    return Transform(node, compose(scale(s), rotate(deg), translate(x, y)))


# --- curves (one Path each) ---

def dot(size=10):
    return Mark(size)


def line(length=200):
    return Path([Piece(length)])


def arc(radius=100, degrees=120):
    return Path([Piece(radius * math.radians(degrees), 1 / radius)])


def circle(radius=100, **kw):
    return Path([Piece(2 * math.pi * radius, 1 / radius)], closed=True, **kw)


def angle(length=120, degrees=60):
    return Path([Piece(length), Turn(180 - degrees), Piece(length)])


def zigzag(n=6, length=40, degrees=60):
    prog = [Turn(-degrees / 2)]
    for i in range(n):
        prog += [Piece(length), Turn(degrees if i % 2 == 0 else -degrees)]
    return Path(prog[:-1])


def wave(n=3, length=30, k=0.035):
    """Curvature oscillates 0 -> k -> 0 -> -k -> 0: the curve undulates."""
    prog = [Turn(-math.degrees(k * length) / 2)]
    for _ in range(n):
        prog += [Piece(length, 0, k), Piece(length, k, 0), Piece(length, 0, -k), Piece(length, -k, 0)]
    return Path(prog)


def spiral(turns=3, r0=3.0, growth=1.17):
    """Curvature decays as the curve lengthens (piecewise approximation of k ~ 1/s)."""
    prog, r = [], r0
    for _ in range(turns * 8):
        r2 = r * growth
        prog.append(Piece(math.pi / 4 * (r + r2) / 2, 1 / r, 1 / r2))
        r = r2
    return Path(prog)


def polygon(n=4, side=120, **kw):
    return Path([Piece(side), Turn(360 / n)] * n, closed=True, **kw)


def petal(length=90, bulge_deg=70):
    """Vesica-like petal: two arcs meeting at two corners."""
    r = length / (2 * math.sin(math.radians(bulge_deg) / 2))
    a = Piece(r * math.radians(bulge_deg), 1 / r)
    return Path([Turn(-bulge_deg / 2), a, Turn(180 - bulge_deg), a], closed=True)


def meander_unit(u=12):
    return Path([Piece(5 * u), Turn(-90), Piece(4 * u), Turn(-90), Piece(3 * u), Turn(-90),
                 Piece(2 * u), Turn(-90), Piece(u)])


# --- compositions of curves through operators ---

def square_as_path(side=160):
    return at(Transform(polygon(4, side), translate(-side / 2, -side / 2)))


def square_as_rotated_lines(side=160):
    edge = Transform(line(side), translate(-side / 2, -side / 2))
    return at(Repeat(edge, rotate(90), 4))


def square_as_clipped_grid(side=160):
    lines = Repeat(Transform(line(side), translate(-side / 2, -side / 2)), translate(0, side), 2)
    return at(Group([lines, Transform(lines, rotate(90))]))


def cross(length=200):
    bar = Transform(line(length), translate(-length / 2, 0))
    return at(Group([bar, Transform(bar, rotate(90))]))


def grid(n=8, cell=40):
    span = n * cell
    h = Repeat(Transform(line(span), translate(-span / 2, -span / 2)), translate(0, cell), n + 1)
    return at(Group([h, Transform(h, rotate(90))]))


def rosette(n=8, length=90):
    p = Transform(petal(length), rotate(-90))  # petal points outward from centre
    return at(Repeat(p, rotate(360 / n), n))


def eight_point_star(side=170):
    sq = Transform(polygon(4, side), translate(-side / 2, -side / 2))
    return at(Repeat(sq, rotate(45), 2))


def hexagram(side=200):
    h = side * math.sqrt(3) / 2
    tri = Transform(polygon(3, side), translate(-side / 2, -h / 3))
    return at(Group([tri, Transform(tri, rotate(180))]))


def seed_of_life(r=60):
    ring = Repeat(Transform(Transform(circle(r), translate(0, -r)), translate(r, 0)), rotate(60), 6)
    return at(Group([Transform(circle(r), translate(0, -r)), ring]), deg=0)


def concentric(n=5, step=30):
    return at(Group([Transform(circle(step * (i + 1)), translate(0, -step * (i + 1))) for i in range(n)]))


def frieze(unit: Callable, n=6, spacing=60):
    return Transform(Repeat(unit(), translate(spacing, 0), n), translate(20, C))


def meander_frieze():
    return frieze(lambda: meander_unit(9), n=7, spacing=52)


def triangular_tiling(side=50, rows=9, cols=10):
    h = side * math.sqrt(3) / 2
    up = polygon(3, side)
    row = Repeat(Group([up, Transform(up, compose(rotate(60), translate(side, 0)))]), translate(side, 0), cols)
    return Transform(Repeat(Group([row, Transform(row, translate(-side / 2, h))]),
                            translate(0, 2 * h), rows // 2 + 1), translate(0, h))


def hatched_triangle(spacing=9, side=280):
    """Lines shade a triangle: parallel strokes clipped by the region, plus its outline."""
    h = side * math.sqrt(3) / 2
    tri = Transform(polygon(3, side), translate(-side / 2, -h / 3))
    stroke = Transform(line(700), compose(translate(-350, 0), rotate(45), translate(-400, 0)))
    strokes = Repeat(stroke, translate(spacing, 0), int(800 / spacing))
    return at(Group([Clip(strokes, tri), tri]))


def ring(outer=140, inner=80):
    """Subtraction: a filled disc with a concentric disc removed."""
    disc = Transform(Path([Piece(2 * math.pi * outer, 1 / outer)], closed=True, fill=0.85), translate(0, -outer))
    hole = Transform(circle(inner), translate(0, -inner))
    return at(Cut(disc, [hole]))


def tone_ramp(n=8, cell=40):
    """Tone (value) built from marks alone: mark density/size encodes darkness."""
    cols = []
    for i in range(n):
        size = cell * (0.15 + 0.85 * i / (n - 1))
        cols.append(Transform(Repeat(Mark(size), translate(0, cell), n), translate(cell * i + cell / 2, cell / 2)))
    return Transform(Group(cols), translate(C - n * cell / 2, C - n * cell / 2))


LIBRARY: Dict[str, Callable] = {
    "dot": lambda: at(dot(20)),
    "line": lambda: at(line(260), x=70),
    "arc": lambda: at(arc(120, 140), x=110, y=280, deg=-70),
    "circle": lambda: at(circle(120), y=80),
    "angle": lambda: at(angle(150, 60), x=90, y=260),
    "zigzag": lambda: at(zigzag(8, 40, 70), x=60),
    "wave": lambda: at(wave(3, 25, 0.045), x=60),
    "spiral": lambda: at(spiral(3), x=200, y=200),
    "triangle": lambda: at(polygon(3, 220), x=90, y=135),
    "square": square_as_path,
    "petal": lambda: at(petal(220, 80), x=90),
    "cross": cross,
    "grid": grid,
    "meander_frieze": meander_frieze,
    "rosette": rosette,
    "eight_point_star": eight_point_star,
    "hexagram": hexagram,
    "seed_of_life": seed_of_life,
    "concentric": concentric,
    "triangular_tiling": triangular_tiling,
    "hatched_triangle": hatched_triangle,
    "ring": ring,
    "tone_ramp": tone_ramp,
}

DECOMPOSITIONS: Dict[str, List[Callable]] = {
    "square": [square_as_path, square_as_rotated_lines, square_as_clipped_grid],
}


def main() -> None:
    ap = argparse.ArgumentParser(description="Render every derived form from irreducibles")
    ap.add_argument("--out", type=FsPath, default=FsPath("output/irreducibles"))
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    rows = []
    for name, build in LIBRARY.items():
        node = build()
        (args.out / f"{name}.svg").write_text(to_svg(node, title=describe(node)), encoding="utf-8")
        inv = inventory(node)
        rows.append(f"{name:<18} {dict(inv)}")
    for name, builders in DECOMPOSITIONS.items():
        for i, b in enumerate(builders):
            node = b()
            (args.out / f"{name}_decomposition_{i + 1}.svg").write_text(
                to_svg(node, title=describe(node)), encoding="utf-8")
    print("\n".join(rows))
    print(f"wrote {len(LIBRARY)} forms to {args.out}")


if __name__ == "__main__":
    main()
