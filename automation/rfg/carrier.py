"""Carrier layer: map flat patterns onto curved carriers.

Carriers are surfaces of revolution, so the UV map is exact:
u = angle / 2pi around the axis, v = position along the profile.
libigl (curvature, principal directions) and potpourri3d (heat-method geodesics)
are optional; functions needing them raise ImportError if absent.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Callable, Dict, List, Tuple

import numpy as np

from .clause import VisualClause

UV = Tuple[float, float]


def _cylinder(v):
    return 1.0, 2.0 * v


def _bulb(v):
    return 0.55 + 0.45 * math.sin(math.pi * v), 2.0 * v


def _egg(v):
    t = math.pi * (0.08 + 0.84 * v)
    return 0.8 * math.sin(t), -1.1 * math.cos(t)


PROFILES: Dict[str, Callable[[float], Tuple[float, float]]] = {
    "vessel_cylinder": _cylinder,
    "vessel_bulb": _bulb,
    "eggshell": _egg,
}


def can_wrap(kind: str) -> bool:
    return kind in PROFILES


def uv_to_xyz(kind: str, u: float, v: float) -> Tuple[float, float, float]:
    r, z = PROFILES[kind](v)
    a = 2 * math.pi * u
    return r * math.cos(a), r * math.sin(a), z


def make_carrier_mesh(kind: str, nu: int = 64, nv: int = 32, welded: bool = True):
    """Triangle mesh of the carrier. welded=False cuts the seam (disk topology, for flattening)."""
    cols = nu if welded else nu + 1
    V = np.array([uv_to_xyz(kind, i / nu, j / (nv - 1)) for j in range(nv) for i in range(cols)])
    F = []
    for j in range(nv - 1):
        for i in range(nu):
            i2 = (i + 1) % cols if welded else i + 1
            a, b = j * cols + i, j * cols + i2
            c, d = (j + 1) * cols + i, (j + 1) * cols + i2
            F += [[a, b, d], [a, d, c]]
    return V, np.array(F, dtype=np.int64)


# Band patterns as UV polylines, v centred on `mid` with half-height `h`.
def band_polylines(band: str, repeats: int = 16, mid: float = 0.5, h: float = 0.08) -> List[List[UV]]:
    lo, hi = mid - h, mid + h
    if band == "zigzag":
        pts = [(k / (2 * repeats), hi if k % 2 else lo) for k in range(2 * repeats + 1)]
        return [pts]
    if band == "hatched":
        border = [[(k / 200, lo) for k in range(201)], [(k / 200, hi) for k in range(201)]]
        strokes = [[(k / (3 * repeats), lo), (k / (3 * repeats) + 0.02, hi)] for k in range(3 * repeats)]
        return border + strokes
    if band == "meander":
        unit = [(0, 1), (0, 0), (1, 0), (1, 0.6), (0.3, 0.6), (0.3, 0.3), (0.7, 0.3)]
        lines = []
        for k in range(repeats):
            lines.append([((k + x * 0.9) / repeats, lo + y * (hi - lo)) for x, y in unit])
        return lines
    raise ValueError(f"unknown band {band}")


def wrap_pattern(kind: str, polylines: List[List[UV]], samples: int = 6) -> List[np.ndarray]:
    """Map UV polylines onto the carrier; segments are resampled so they follow curvature."""
    out = []
    for line in polylines:
        pts = []
        for (u0, v0), (u1, v1) in zip(line, line[1:]):
            for s in range(samples):
                t = s / samples
                pts.append(uv_to_xyz(kind, u0 + (u1 - u0) * t, v0 + (v1 - v0) * t))
        pts.append(uv_to_xyz(kind, *line[-1]))
        out.append(np.array(pts))
    return out


def gaussian_curvature(kind: str) -> np.ndarray:
    """Per-vertex Gaussian curvature (angle defect / Voronoi area) from libigl."""
    import igl

    V, F = make_carrier_mesh(kind)
    K = igl.gaussian_curvature(V, F)
    M = igl.massmatrix(V, F, igl.MASSMATRIX_TYPE_VORONOI)
    return K / M.diagonal()


def curvature_class(kind: str, nv: int = 32) -> str:
    """'single' if developable (K ~ 0 away from the boundary), else 'double'."""
    K = gaussian_curvature(kind)
    interior = K.reshape(nv, -1)[2:-2].ravel()
    return "single" if np.max(np.abs(interior)) < 1e-2 else "double"


def hatch_directions(kind: str) -> np.ndarray:
    """Principal-curvature direction per vertex: form-following hatch strokes."""
    import igl

    V, F = make_carrier_mesh(kind)
    return igl.principal_curvature(V, F)[0]


def evenly_spaced_points(kind: str, n: int) -> List[int]:
    """Farthest-point sampling with heat-method geodesic distance (potpourri3d)."""
    import potpourri3d as pp3d

    V, F = make_carrier_mesh(kind)
    solver = pp3d.MeshHeatMethodDistanceSolver(V, F)
    chosen = [0]
    dist = solver.compute_distance(0)
    for _ in range(n - 1):
        nxt = int(np.argmax(dist))
        chosen.append(nxt)
        dist = np.minimum(dist, solver.compute_distance(nxt))
    return chosen


def write_wrapped(clause: VisualClause, out_dir: Path) -> Path:
    """Write carrier mesh + wrapped band as OBJ (polylines as 'l') and JSON for the browser demo."""
    kind = clause.carrier.kind
    band = clause.predicate.params["band"]
    V, F = make_carrier_mesh(kind, nu=48, nv=16, welded=False)
    lines = wrap_pattern(kind, band_polylines(band))

    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{clause.id}_{band}_on_{kind}"
    obj = [f"# {clause.sentence()}"]
    obj += [f"v {x:.5f} {y:.5f} {z:.5f}" for x, y, z in V]
    obj += [f"f {a + 1} {b + 1} {c + 1}" for a, b, c in F]
    base = len(V)
    for line in lines:
        obj += [f"v {x:.5f} {y:.5f} {z:.5f}" for x, y, z in line]
        obj.append("l " + " ".join(str(base + k + 1) for k in range(len(line))))
        base += len(line)
    (out_dir / f"{stem}.obj").write_text("\n".join(obj) + "\n", encoding="utf-8")

    data = {
        "sentence": clause.sentence(),
        "vertices": V.round(5).tolist(),
        "faces": F.tolist(),
        "polylines": [line.round(5).tolist() for line in lines],
    }
    path = out_dir / f"{stem}.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def write_carrier_obj(kind: str, path: Path, nu: int = 48, nv: int = 16) -> Path:
    """Mesh-only OBJ with the seam cut (disk topology), loadable by geometry-processing-js."""
    V, F = make_carrier_mesh(kind, nu=nu, nv=nv, welded=False)
    lines = [f"# carrier {kind}"]
    lines += [f"v {x:.5f} {y:.5f} {z:.5f}" for x, y, z in V]
    lines += [f"f {a + 1} {b + 1} {c + 1}" for a, b, c in F]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def main() -> None:
    import argparse

    from . import permute

    ap = argparse.ArgumentParser(description="Write carrier demo samples (meshes + wrapped bands)")
    ap.add_argument("--out", type=Path, default=Path("demos/carrier/samples"))
    args = ap.parse_args()
    accepted, _, _ = permute.run_gates(permute.generate(
        ["zigzag", "line", "meander_unit"], ["wrap"], list(PROFILES)))
    manifest = []
    for kind in PROFILES:
        write_carrier_obj(kind, args.out / f"{kind}.obj")
    for cl in accepted:
        p = write_wrapped(cl, args.out)
        (args.out / f"{p.stem}.obj").unlink()
        manifest.append({"file": p.name, "sentence": cl.sentence()})
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"wrote {len(manifest)} wrapped bands and {len(PROFILES)} carrier meshes to {args.out}")


if __name__ == "__main__":
    main()
