"""Completeness by construction: any raster image becomes a field of Marks.

Two encodings, both using only the irreducibles:
  - tone:  one mark per cell, fixed size, tone/colour = the cell's average (exact up to cell size)
  - size:  one black mark per cell, area proportional to darkness (classic halftone)
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path as FsPath

import numpy as np
from PIL import Image

from .irreducibles import Group, Mark, Transform, describe, to_svg, translate


def image_to_marks(img: Image.Image, cells: int = 48, size: float = 400, mode: str = "tone") -> Group:
    rows = max(1, round(cells * img.height / img.width))
    rgb = np.asarray(img.convert("RGB").resize((cells, rows), Image.Resampling.BOX), float) / 255
    cell = size / cells
    marks = []
    for j in range(rows):
        for i in range(cells):
            r, g, b = rgb[j, i]
            darkness = 1 - (0.299 * r + 0.587 * g + 0.114 * b)
            if mode == "tone":
                m = Mark(cell * math.sqrt(2), tone=darkness,
                         color=f"#{int(r * 255):02x}{int(g * 255):02x}{int(b * 255):02x}")
            else:
                if darkness < 0.02:
                    continue
                m = Mark(2 * cell * math.sqrt(darkness / math.pi), tone=1.0)
            marks.append(Transform(m, translate((i + 0.5) * cell, (j + 0.5) * cell)))
    return Group(marks)


def main() -> None:
    ap = argparse.ArgumentParser(description="Rebuild a raster image from Marks only")
    ap.add_argument("image", type=FsPath)
    ap.add_argument("--cells", type=int, default=48)
    ap.add_argument("--mode", choices=["tone", "size"], default="tone")
    ap.add_argument("--out", type=FsPath)
    args = ap.parse_args()
    node = image_to_marks(Image.open(args.image), args.cells, mode=args.mode)
    out = args.out or args.image.with_suffix(f".{args.mode}.svg")
    img = Image.open(args.image)
    height = 400 * img.height / img.width
    out.write_text(to_svg(node, background="#ffffff", title=f"{len(node.children)} marks", height=height),
                   encoding="utf-8")
    print(f"{len(node.children)} marks -> {out}")


if __name__ == "__main__":
    main()
