"""Programmatic SVG rendering of flat visual clauses.

Each clause is drawn as the operation applied to its subject, so the drawing
shows the predicate, not just the finished shape.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Callable, Dict, List, Tuple

from .clause import VisualClause

SIZE = 400
C = SIZE / 2
STROKE = 'fill="none" stroke="#1d1d1b" stroke-width="2"'


def _poly(points: List[Tuple[float, float]], closed: bool = True) -> str:
    pts = " ".join(f"{x:.2f},{y:.2f}" for x, y in points)
    tag = "polygon" if closed else "polyline"
    return f'<{tag} points="{pts}" {STROKE}/>'


def _regular(n: int, cx: float, cy: float, r: float, rot: float) -> List[Tuple[float, float]]:
    return [
        (cx + r * math.cos(rot + 2 * math.pi * k / n - math.pi / 2),
         cy + r * math.sin(rot + 2 * math.pi * k / n - math.pi / 2))
        for k in range(n)
    ]


def _rot(x: float, y: float, cx: float, cy: float, a: float) -> Tuple[float, float]:
    dx, dy = x - cx, y - cy
    return cx + dx * math.cos(a) - dy * math.sin(a), cy + dx * math.sin(a) + dy * math.cos(a)


# Primitive/shape drawers: (cx, cy, size, rotation_radians) -> svg fragment
def _dot(cx, cy, s, a):
    return f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="{max(s * 0.08, 2):.2f}" fill="#1d1d1b"/>'


def _line(cx, cy, s, a):
    p1 = _rot(cx, cy - s / 2, cx, cy, a)
    p2 = _rot(cx, cy + s / 2, cx, cy, a)
    return _poly([p1, p2], closed=False)


def _circle(cx, cy, s, a):
    return f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="{s / 2:.2f}" {STROKE}/>'


def _triangle(cx, cy, s, a):
    return _poly(_regular(3, cx, cy, s / 2, a))


def _square(cx, cy, s, a):
    return _poly(_regular(4, cx, cy, s / math.sqrt(2), a + math.pi / 4))


def _petal(cx, cy, s, a):
    tip = _rot(cx, cy - s / 2, cx, cy, a)
    base = _rot(cx, cy + s / 2, cx, cy, a)
    l = _rot(cx - s / 4, cy, cx, cy, a)
    r = _rot(cx + s / 4, cy, cx, cy, a)
    return (f'<path d="M{base[0]:.2f},{base[1]:.2f} Q{l[0]:.2f},{l[1]:.2f} {tip[0]:.2f},{tip[1]:.2f} '
            f'Q{r[0]:.2f},{r[1]:.2f} {base[0]:.2f},{base[1]:.2f}" {STROKE}/>')


def _zigzag(cx, cy, s, a):
    pts = [_rot(cx - s / 2 + k * s / 6, cy + (s / 6 if k % 2 else -s / 6), cx, cy, a) for k in range(7)]
    return _poly(pts, closed=False)


def _spiral(cx, cy, s, a):
    pts = []
    for k in range(120):
        t = k / 119 * 3 * 2 * math.pi
        r = s / 2 * k / 119
        pts.append((cx + r * math.cos(t + a), cy + r * math.sin(t + a)))
    return _poly(pts, closed=False)


def _meander_unit(cx, cy, s, a):
    h = s / 2
    raw = [(-h, h), (-h, -h), (h, -h), (h, h * 0.2), (-h * 0.4, h * 0.2), (-h * 0.4, -h * 0.4), (h * 0.4, -h * 0.4)]
    return _poly([_rot(cx + x, cy + y, cx, cy, a) for x, y in raw], closed=False)


DRAWERS: Dict[str, Callable] = {
    "dot": _dot, "line": _line, "circle": _circle, "triangle": _triangle,
    "square": _square, "petal": _petal, "zigzag": _zigzag, "spiral": _spiral,
    "meander_unit": _meander_unit,
}


# Operations: (drawer, params) -> list of svg fragments
def op_rotate(draw, p):
    n, radius, size = p.get("n", 6), p.get("radius", 60), p.get("size", 120)
    step = math.radians(p["step_deg"]) if "step_deg" in p else 2 * math.pi / n
    return [
        draw(C + radius * math.sin(step * k), C - radius * math.cos(step * k), size, step * k)
        for k in range(n)
    ]


def op_repeat(draw, p):
    n, size = p.get("n", 6), p.get("size", 50)
    step = (SIZE - 40) / n
    return [draw(20 + step * (k + 0.5), C, size, 0) for k in range(n)]


def op_reflect(draw, p):
    size = p.get("size", 120)
    return [draw(C - size * 0.55, C, size, 0.3), draw(C + size * 0.55, C, size, -0.3),
            f'<line x1="{C}" y1="20" x2="{C}" y2="{SIZE - 20}" stroke="#c0392b" stroke-dasharray="6 4"/>']


def op_nest(draw, p):
    n = p.get("n", 5)
    return [draw(C, C, (SIZE - 40) * (k + 1) / n, 0) for k in range(n)]


def op_tile(draw, p):
    lattice, size = p.get("lattice", "square"), p.get("size", 50)
    out = []
    if lattice == "triangular":
        h = size * math.sqrt(3) / 2
        for row in range(int(SIZE / h) + 1):
            for col in range(int(SIZE / size) + 2):
                x = col * size + (size / 2 if row % 2 else 0)
                y = row * h + h / 2
                out.append(_poly(_regular(3, x, y + h / 6, size / math.sqrt(3), 0)))
                out.append(_poly(_regular(3, x + size / 2, y - h / 6, size / math.sqrt(3), math.pi)))
    else:
        for i in range(int(SIZE / size) + 1):
            for j in range(int(SIZE / size) + 1):
                out.append(draw(i * size + size / 2, j * size + size / 2, size, 0))
    return out


def op_hatch(draw, p):
    """Lines shade a region: the region (carrier) clips a family of parallel strokes."""
    region = p.get("region", "triangle")
    spacing, angle = p.get("spacing", 10), p.get("angle", 45)
    region_svg = DRAWERS[region](C, C, SIZE - 80, 0)
    clip = region_svg.replace(STROKE, "")
    lines = []
    for k in range(-SIZE, 2 * SIZE, spacing):
        x1, y1 = _rot(k, -SIZE, C, C, math.radians(angle))
        x2, y2 = _rot(k, 2 * SIZE, C, C, math.radians(angle))
        lines.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="#1d1d1b" stroke-width="1"/>')
    return [f'<clipPath id="region">{clip}</clipPath>',
            f'<g clip-path="url(#region)">{"".join(lines)}</g>', region_svg]


OPERATIONS: Dict[str, Callable] = {
    "rotate": op_rotate, "repeat": op_repeat, "reflect": op_reflect,
    "nest": op_nest, "tile": op_tile, "hatch": op_hatch,
}


def can_render(clause: VisualClause) -> bool:
    return (
        clause.carrier.dimension == "flat"
        and clause.subject.name in DRAWERS
        and clause.predicate.action in OPERATIONS
    )


def render(clause: VisualClause) -> str:
    if not can_render(clause):
        raise ValueError(f"not renderable as flat SVG: {clause.sentence()}")
    body = OPERATIONS[clause.predicate.action](DRAWERS[clause.subject.name], clause.predicate.params)
    title = clause.sentence().replace("&", "and").replace("<", "").replace(">", "→")
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {SIZE} {SIZE}" width="{SIZE}" height="{SIZE}">'
        f"<title>{title}</title>"
        f'<rect width="{SIZE}" height="{SIZE}" fill="#f7f3ea"/>'
        + "".join(body)
        + "</svg>"
    )


def write(clause: VisualClause, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{clause.id}_{clause.subject.name}_{clause.predicate.action}.svg"
    path.write_text(render(clause), encoding="utf-8")
    return path
