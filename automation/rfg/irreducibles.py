"""Irreducible kernel: the smallest set of forms, attributes and operators from which
any image can be built.

FORM (2)
  Mark   a located, sized point. A field of marks with tone/colour reproduces any raster image.
  Path   a curvature program: pieces of length L whose curvature runs linearly k0 -> k1,
         plus Turn impulses (corners). Line (k=0), arc (k const), circle (closed arc),
         spiral (k decaying), wave (k oscillating) and angle (Turn) are all one Path.

ATTRIBUTES (4)  tone (0 white .. 1 black), colour, width, fill.

OPERATORS (5)
  Transform  one affine map (translate, rotate, reflect, scale, shear are its parameters).
  Repeat     apply a transform 0..n-1 times to copies of a node.
  Group      superpose nodes.
  Clip       keep a node only inside a closed region (intersection).
  Cut        remove closed regions from a closed region (subtraction, holes).

Everything else (square, rosette, meander, hatching, tessellation, halftone) is derived.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field
from itertools import count
from typing import List, Optional, Sequence, Union

import numpy as np

# ---------- forms ----------


@dataclass
class Mark:
    size: float = 4.0
    tone: float = 1.0
    color: Optional[str] = None


@dataclass
class Piece:
    length: float
    k0: float = 0.0
    k1: Optional[float] = None  # None: constant curvature k0


@dataclass
class Turn:
    degrees: float


@dataclass
class Path:
    program: List[Union[Piece, Turn]]
    closed: bool = False
    width: float = 2.0
    tone: float = 1.0
    fill: Optional[float] = None  # tone of the enclosed region, if any
    color: Optional[str] = None


# ---------- operators ----------


@dataclass
class Transform:
    child: "Node"
    matrix: np.ndarray


@dataclass
class Repeat:
    child: "Node"
    step: np.ndarray
    n: int


@dataclass
class Group:
    children: List["Node"] = field(default_factory=list)


@dataclass
class Clip:
    child: "Node"
    region: "Node"  # a closed Path, possibly transformed


@dataclass
class Cut:
    region: "Node"  # a closed Path, possibly transformed
    holes: List["Node"]


Node = Union[Mark, Path, Transform, Repeat, Group, Clip, Cut]


# ---------- affine parameters ----------


def translate(dx: float, dy: float) -> np.ndarray:
    return np.array([[1, 0, dx], [0, 1, dy], [0, 0, 1]], float)


def rotate(degrees: float, cx: float = 0, cy: float = 0) -> np.ndarray:
    a = math.radians(degrees)
    r = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
    return translate(cx, cy) @ r @ translate(-cx, -cy)


def reflect(axis_degrees: float) -> np.ndarray:
    a = math.radians(2 * axis_degrees)
    return np.array([[math.cos(a), math.sin(a), 0], [math.sin(a), -math.cos(a), 0], [0, 0, 1]])


def scale(sx: float, sy: Optional[float] = None) -> np.ndarray:
    return np.diag([sx, sx if sy is None else sy, 1.0])


def shear(kx: float, ky: float = 0) -> np.ndarray:
    return np.array([[1, kx, 0], [ky, 1, 0], [0, 0, 1]], float)


def compose(*ms: np.ndarray) -> np.ndarray:
    """compose(a, b, c) applies a first, then b, then c."""
    out = np.eye(3)
    for m in ms:
        out = m @ out
    return out


# ---------- evaluation ----------


def trace(path: Path, step: float = 1.0) -> np.ndarray:
    """Integrate the curvature program from (0,0) heading east into a polyline."""
    x = y = heading = 0.0
    pts = [(x, y)]
    for op in path.program:
        if isinstance(op, Turn):
            heading += math.radians(op.degrees)
            continue
        k0 = op.k0
        k1 = op.k0 if op.k1 is None else op.k1
        n = max(4, int(math.ceil(op.length / step)))
        ds = op.length / n
        for i in range(n):
            s = (i + 0.5) * ds  # midpoint rule on heading
            k = k0 + (k1 - k0) * s / op.length
            h = heading + k0 * s + (k1 - k0) * s * s / (2 * op.length)
            x += ds * math.cos(h)
            y += ds * math.sin(h)
            pts.append((x, y))
        heading += op.length * (k0 + k1) / 2
    return np.array(pts)


def _apply(m: np.ndarray, pts: np.ndarray) -> np.ndarray:
    return (np.c_[pts, np.ones(len(pts))] @ m.T)[:, :2]


def _ink(tone: float, color: Optional[str]) -> str:
    if color:
        return color
    g = int(round(255 * (1 - max(0.0, min(1.0, tone)))))
    return f"#{g:02x}{g:02x}{g:02x}"


def _d(pts: np.ndarray, closed: bool) -> str:
    body = " L".join(f"{x:.2f},{y:.2f}" for x, y in pts)
    return f"M{body}{' Z' if closed else ''}"


class _Renderer:
    def __init__(self):
        self.ids = count()
        self.defs: List[str] = []

    def node(self, n: Node, m: np.ndarray) -> List[str]:
        if isinstance(n, Mark):
            cx, cy = _apply(m, np.zeros((1, 2)))[0]
            r = n.size / 2 * math.sqrt(abs(np.linalg.det(m[:2, :2])))
            return [f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="{r:.2f}" fill="{_ink(n.tone, n.color)}"/>']
        if isinstance(n, Path):
            pts = _apply(m, trace(n))
            fill = "none" if n.fill is None else _ink(n.fill, n.color if n.fill else None)
            stroke = "none" if n.width == 0 else _ink(n.tone, n.color)
            return [f'<path d="{_d(pts, n.closed)}" fill="{fill}" stroke="{stroke}" '
                    f'stroke-width="{n.width}" stroke-linejoin="round"/>']
        if isinstance(n, Transform):
            return self.node(n.child, m @ n.matrix)
        if isinstance(n, Repeat):
            out, cur = [], np.eye(3)
            for _ in range(n.n):
                out += self.node(n.child, m @ cur)
                cur = n.step @ cur
            return out
        if isinstance(n, Group):
            return [s for c in n.children for s in self.node(c, m)]
        if isinstance(n, Clip):
            cid = f"clip{next(self.ids)}"
            self.defs.append(f'<clipPath id="{cid}"><path d="{" ".join(_closed_ds(n.region, m))}"/></clipPath>')
            return [f'<g clip-path="url(#{cid})">{"".join(self.node(n.child, m))}</g>']
        if isinstance(n, Cut):
            d = " ".join(d for part in [n.region, *n.holes] for d in _closed_ds(part, m))
            r = _first_path(n.region)
            return [f'<path d="{d}" fill-rule="evenodd" fill="{_ink(r.fill or 0, r.color)}" '
                    f'stroke="{_ink(r.tone, r.color)}" stroke-width="{r.width}"/>']
        raise TypeError(type(n))


def _closed_ds(n: Node, m: np.ndarray) -> List[str]:
    if isinstance(n, Path):
        return [_d(_apply(m, trace(n)), True)]
    if isinstance(n, Transform):
        return _closed_ds(n.child, m @ n.matrix)
    if isinstance(n, Group):
        return [d for c in n.children for d in _closed_ds(c, m)]
    raise TypeError(f"region must be built from closed paths, got {type(n).__name__}")


def _first_path(n: Node) -> Path:
    while not isinstance(n, Path):
        n = n.child if isinstance(n, Transform) else n.children[0]
    return n


def to_svg(node: Node, size: float = 400, background: str = "#f7f3ea", title: str = "",
           height: Optional[float] = None) -> str:
    h = size if height is None else height
    r = _Renderer()
    body = "".join(r.node(node, np.eye(3)))
    defs = f"<defs>{''.join(r.defs)}</defs>" if r.defs else ""
    t = f"<title>{title}</title>" if title else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {h:g}" '
            f'width="{size}" height="{h:g}">{t}<rect width="{size}" height="{h:g}" fill="{background}"/>'
            f"{defs}{body}</svg>")


# ---------- introspection: decomposition ----------


def inventory(node: Node) -> Counter:
    """Count irreducibles used (forms, turns, operators)."""
    c: Counter = Counter()

    def walk(n):
        c[type(n).__name__] += 1
        if isinstance(n, Path):
            for op in n.program:
                c[type(op).__name__] += 1
        for child in _children(n):
            walk(child)

    walk(node)
    return c


def _children(n: Node) -> Sequence[Node]:
    if isinstance(n, (Transform, Repeat)):
        return [n.child]
    if isinstance(n, Group):
        return n.children
    if isinstance(n, Clip):
        return [n.child, n.region]
    if isinstance(n, Cut):
        return [n.region, *n.holes]
    return []


def describe(node: Node) -> str:
    """Readable decomposition formula."""
    if isinstance(node, Mark):
        return "Mark"
    if isinstance(node, Path):
        parts = []
        for op in node.program:
            if isinstance(op, Turn):
                parts.append(f"T{op.degrees:g}")
            elif op.k1 is None or op.k1 == op.k0:
                parts.append(f"L{op.length:g}" + (f"k{op.k0:.3g}" if op.k0 else ""))
            else:
                parts.append(f"L{op.length:g}k{op.k0:.3g}>{op.k1:.3g}")
        s = " ".join(parts)
        if len(s) > 60:
            s = s[:57] + "..."
        return f"Path[{s}]" + ("°" if node.closed else "")
    if isinstance(node, Transform):
        return f"Transform({describe(node.child)})"
    if isinstance(node, Repeat):
        return f"Repeat×{node.n}({describe(node.child)})"
    if isinstance(node, Group):
        return "Group(" + ", ".join(describe(c) for c in node.children) + ")"
    if isinstance(node, Clip):
        return f"Clip({describe(node.child)} ∩ {describe(node.region)})"
    if isinstance(node, Cut):
        return f"Cut({describe(node.region)} − {', '.join(describe(h) for h in node.holes)})"
    raise TypeError(type(node))


def outline_points(node: Node, m: Optional[np.ndarray] = None) -> np.ndarray:
    """All traced points (in world coordinates) of the paths and marks in a node."""
    m = np.eye(3) if m is None else m
    if isinstance(node, Mark):
        return _apply(m, np.zeros((1, 2)))
    if isinstance(node, Path):
        return _apply(m, trace(node))
    if isinstance(node, Transform):
        return outline_points(node.child, m @ node.matrix)
    if isinstance(node, Repeat):
        out, cur = [], np.eye(3)
        for _ in range(node.n):
            out.append(outline_points(node.child, m @ cur))
            cur = node.step @ cur
        return np.vstack(out)
    return np.vstack([outline_points(c, m) for c in _children(node)])
