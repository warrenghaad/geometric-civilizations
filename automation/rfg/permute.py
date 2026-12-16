"""Permutative matrix: generate visual clauses cheaply, then prune through typed gates.

Gates run in order: dimension -> constraint -> carrier -> renderable.
Every surviving clause is a design possibility; RSTa matching happens afterwards
and never removes a clause (an unattested form is still a valid possibility).
"""

from __future__ import annotations

import argparse
import itertools
import json
from collections import Counter
from pathlib import Path
from typing import Iterable, List, Optional, Tuple

from . import carrier as carrier_layer
from . import render_svg, rsta
from .clause import Carrier, DimState, FormUnit, Predicate, VisualClause, classify

SUBJECTS = {
    "dot": ("primitive", "0D"),
    "line": ("primitive", "1D"),
    "zigzag": ("primitive", "1D"),
    "spiral": ("primitive", "1D"),
    "circle": ("shape", "1D"),  # boundary curve; may bound a 2D region
    "triangle": ("shape", "2D"),
    "square": ("shape", "2D"),
    "petal": ("shape", "2D"),
    "meander_unit": ("module", "1D"),
}

CLOSED = {"circle", "triangle", "square", "petal"}
ROTATION_INVARIANT = {"dot", "circle"}
TILES_PLANE = {"square": "square", "triangle": "triangular"}
SIDES = {"triangle": 3, "square": 4}

CARRIERS = {
    "canvas": Carrier("canvas", "flat"),
    "wall": Carrier("wall", "flat"),
    "textile_grid": Carrier("textile_grid", "flat"),
    "vessel_cylinder": Carrier("vessel_cylinder", "curved_surface", "single"),
    "vessel_bulb": Carrier("vessel_bulb", "curved_surface", "double"),
    "eggshell": Carrier("eggshell", "curved_surface", "double"),
}

# action -> (guide_forms, motion_space, affordances, constraints, object_slot, param variants)
PREDICATES = {
    "rotate": (["center_point", "radius"], "2d_canvas", ["rotate"], ["fixed_center", "equal_angular_step"],
               "motif", [{"n": 2, "radius": 0, "size": 220},
                         {"n": 6, "radius": 60, "size": 120},
                         {"n": 8, "radius": 80, "size": 90}]),
    "reflect": (["mirror_axis"], "2d_canvas", ["reflect"], ["bilateral_symmetry"], "motif", [{}]),
    "nest": (["shared_center"], "2d_canvas", ["scale"], ["containment", "scale_progression"], "motif",
             [{"n": 5}]),
    "repeat": (["translation_axis"], "2d_canvas", ["translate"], ["equal_interval"], "units", [{"n": 6}]),
    "tile": (["lattice"], "2d_canvas", ["translate", "rotate", "reflect"], ["edge_adjacency", "no_gap_no_overlap"],
             "units", [{}]),
    "hatch": (["region_boundary", "stroke_direction"], "2d_canvas", ["translate"],
              ["parallel_strokes", "clip_to_region"], "carrier",
              [{"region": "triangle"}, {"region": "square"}, {"region": "circle"}]),
    "wrap": (["carrier_surface", "uv_map"], "curved_surface", ["map"], ["continuous_path", "carrier_curvature"],
             "carrier", [{"band": "zigzag"}, {"band": "hatched"}, {"band": "meander"}]),
}

RESULTS = {
    "repeat": ("pattern", "frieze"),
    "reflect": ("motif", "mirror_pair"),
    "nest": ("motif", "concentric_field"),
    "tile": ("field", "tessellation"),
    "wrap": ("surface", "band_on_carrier"),
}


def _result(subject: str, action: str, params: dict) -> FormUnit:
    if action == "rotate":
        if params.get("radius", 0) == 0:
            return FormUnit("motif", f"{params['n'] * SIDES.get(subject, 0)}-point_star_overlay")
        return FormUnit("motif", "rosette" if subject == "petal" else f"radial_{subject}_array")
    if action == "hatch":
        return FormUnit("shape", f"shaded_{params['region']}")
    cls, name = RESULTS[action]
    return FormUnit(cls, name)


def generate(subjects: Iterable[str], actions: Iterable[str], carriers: Iterable[str]) -> Iterable[VisualClause]:
    for s, a, c in itertools.product(subjects, actions, carriers):
        guide, motion, aff, cons, slot, variants = PREDICATES[a]
        s_class, s_dim = SUBJECTS[s]
        car = CARRIERS[c]
        for params in variants:
            if a == "rotate" and params.get("radius") == 0 and s in SIDES:
                params = {**params, "step_deg": 180 // SIDES[s]}
            motion_space = "curved_surface" if car.dimension == "curved_surface" else motion
            yield VisualClause(
                subject=FormUnit(s_class, s),
                predicate=Predicate(a, list(guide), motion_space, list(aff), list(cons), dict(params)),
                object=FormUnit(s_class, s, params.get("n", 1)),
                carrier=car,
                result=_result(s, a, params),
                dim=DimState(
                    d_intrinsic=s_dim,
                    d_carrier="2D" if car.dimension == "flat" else "2D_in_3D",
                    d_embedding="2D_plane" if car.dimension == "flat" else "3D_euclidean",
                    d_represented="flat" if car.dimension == "flat" else "curved_surface",
                ),
                object_slot=slot,
            )


# Each gate returns a rejection reason, or None to pass.
def gate_dimension(cl: VisualClause) -> Optional[str]:
    s, a = cl.subject.name, cl.predicate.action
    if a == "hatch" and s != "line":
        return "hatch strokes must be 1D lines"
    if a == "nest" and s not in CLOSED:
        return "nesting needs a closed boundary"
    if a == "wrap" and cl.subject.name not in {"zigzag", "line", "meander_unit"}:
        return "only band-forming units wrap as a register"
    return None


def gate_constraint(cl: VisualClause) -> Optional[str]:
    s, a, p = cl.subject.name, cl.predicate.action, cl.predicate.params
    if a == "tile" and s not in TILES_PLANE:
        return f"{s} cannot satisfy no_gap_no_overlap alone"
    if a == "rotate" and p.get("radius", 0) == 0 and s in ROTATION_INVARIANT:
        return "rotation about own center is an identity for this form"
    if a == "rotate" and p.get("radius", 0) == 0 and s not in {"square", "triangle"}:
        return "overlay star needs a polygon"
    if a == "reflect" and s in ROTATION_INVARIANT:
        return "mirror pair of a symmetric form adds no relation"
    if a == "wrap":
        band = p["band"]
        expected = {"zigzag": "zigzag", "hatched": "line", "meander": "meander_unit"}[band]
        if s != expected:
            return f"band '{band}' is built from {expected}"
    if a == "tile":
        cl.predicate.params["lattice"] = TILES_PLANE[s]
    return None


def gate_carrier(cl: VisualClause) -> Optional[str]:
    a, car = cl.predicate.action, cl.carrier
    if car.dimension == "flat" and a == "wrap":
        return "wrap needs a curved carrier"
    if car.dimension == "curved_surface" and a != "wrap":
        return "flat operation on curved carrier: express it as a wrap"
    if car.kind == "textile_grid" and (a not in {"tile", "repeat", "hatch"}
                                       or cl.subject.name not in {"line", "square", "triangle", "zigzag"}):
        return "textile grid admits only rectilinear/diagonal interlace units"
    return None


def gate_renderable(cl: VisualClause) -> Optional[str]:
    if cl.carrier.dimension == "flat":
        return None if render_svg.can_render(cl) else "no flat SVG renderer for this clause"
    return None if carrier_layer.can_wrap(cl.carrier.kind) else "no carrier mapping for this surface"


GATES = [("dimension", gate_dimension), ("constraint", gate_constraint),
         ("carrier", gate_carrier), ("renderable", gate_renderable)]


def run_gates(clauses: Iterable[VisualClause]) -> Tuple[List[VisualClause], List[dict], Counter]:
    accepted, pruned, counts = [], [], Counter()
    for cl in clauses:
        counts["generated"] += 1
        for name, gate in GATES:
            reason = gate(cl)
            if reason:
                counts[f"pruned_{name}"] += 1
                pruned.append({"sentence": cl.sentence(), "params": cl.predicate.params,
                               "gate": name, "reason": reason})
                break
            cl.gate_log.append(name)
        else:
            cl.matrix_class = classify(cl)
            accepted.append(cl)
            counts["accepted"] += 1
    return accepted, pruned, counts


def main(argv: Optional[List[str]] = None) -> dict:
    ap = argparse.ArgumentParser(description="Generate and prune the RFG permutative matrix")
    ap.add_argument("--subjects", default=",".join(SUBJECTS))
    ap.add_argument("--actions", default=",".join(PREDICATES))
    ap.add_argument("--carriers", default=",".join(CARRIERS))
    ap.add_argument("--out", type=Path, default=Path("output/rfg"))
    ap.add_argument("--no-render", action="store_true")
    args = ap.parse_args(argv)

    accepted, pruned, counts = run_gates(generate(
        args.subjects.split(","), args.actions.split(","), args.carriers.split(",")))
    evidence = rsta.load_seed()
    for cl in accepted:
        rsta.annotate(cl, evidence)
    counts["rsta_source_found"] = sum(cl.evidence.rsta == "source_found" for cl in accepted)

    args.out.mkdir(parents=True, exist_ok=True)
    if not args.no_render:
        for cl in accepted:
            if cl.carrier.dimension == "flat":
                render_svg.write(cl, args.out / "svg")
            else:
                carrier_layer.write_wrapped(cl, args.out / "carrier")

    report = {
        "counts": dict(counts),
        "by_matrix_class": dict(Counter(cl.matrix_class for cl in accepted)),
        "accepted": [cl.to_dict() for cl in accepted],
        "pruned": pruned,
    }
    (args.out / "matrix.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    print("=== RFG permutative matrix ===")
    for k in ["generated", "pruned_dimension", "pruned_constraint", "pruned_carrier",
              "pruned_renderable", "accepted", "rsta_source_found"]:
        print(f"{k:>20}: {counts.get(k, 0)}")
    print(f"{'by class':>20}: {report['by_matrix_class']}")
    print(f"wrote {args.out / 'matrix.json'}")
    return report


if __name__ == "__main__":
    main()
