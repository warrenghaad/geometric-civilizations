import json
import xml.etree.ElementTree as ET

import pytest

from automation.rfg import carrier, permute, render_svg, rsta
from automation.rfg.clause import VisualClause, classify


def _clauses(subjects, actions, carriers):
    return list(permute.generate(subjects, actions, carriers))


def _accepted(subjects, actions, carriers):
    accepted, _, _ = permute.run_gates(_clauses(subjects, actions, carriers))
    return accepted


def test_clause_round_trip():
    cl = _clauses(["circle"], ["rotate"], ["canvas"])[1]
    again = VisualClause.from_dict(json.loads(json.dumps(cl.to_dict())))
    assert again.id == cl.id
    assert again.sentence() == "circle rotate circle on canvas -> radial_circle_array"


def test_wrap_on_flat_carrier_is_pruned():
    _, pruned, counts = permute.run_gates(_clauses(["zigzag"], ["wrap"], ["canvas"]))
    assert counts["accepted"] == 0
    assert {p["gate"] for p in pruned} == {"constraint", "carrier"}


def test_circles_do_not_tile_but_squares_do():
    assert not _accepted(["circle"], ["tile"], ["canvas"])
    [sq] = _accepted(["square"], ["tile"], ["canvas"])
    assert sq.predicate.params["lattice"] == "square"


def test_class_follows_object_slot_not_verb():
    by_action = {cl.predicate.action: cl.matrix_class
                 for cl in _accepted(["line"], ["rotate", "repeat", "hatch"], ["canvas"])}
    assert by_action == {"rotate": "Permutation", "repeat": "Aggregation", "hatch": "Ornamentation"}
    assert all(classify(cl) == cl.matrix_class for cl in _accepted(["square"], ["tile", "nest"], ["wall"]))


def test_eight_point_star_is_two_squares_and_attested():
    rows = rsta.load_seed()
    [star] = [cl for cl in _accepted(["square"], ["rotate"], ["canvas"]) if cl.predicate.params["radius"] == 0]
    assert star.result.name == "8-point_star_overlay"
    assert star.predicate.params["step_deg"] == 45
    rsta.annotate(star, rows)
    assert star.evidence.rsta == "source_found"
    assert star.evidence.rstb == "unassigned"


def test_unattested_clause_stays_as_possibility():
    rows = rsta.load_seed()
    [tri] = _accepted(["triangle"], ["tile"], ["canvas"])
    rsta.annotate(tri, rows)
    assert tri.evidence.rsta == "unverified"
    assert tri.evidence.design_possibility == "generated"


def test_disputed_source_is_flagged():
    rows = rsta.load_seed()
    six = [cl for cl in _accepted(["circle"], ["rotate"], ["canvas"]) if cl.predicate.params["n"] == 6][0]
    assert rsta.annotate(six, rows).evidence.rsta == "disputed"


def test_rendered_svg_is_valid_xml():
    for cl in _accepted(["petal", "line", "triangle", "meander_unit"], ["rotate", "hatch", "tile", "repeat"], ["canvas"]):
        root = ET.fromstring(render_svg.render(cl))
        assert root.tag.endswith("svg")
        assert len(root) > 2


def test_wrapped_band_lies_on_cylinder(tmp_path):
    [cl] = _accepted(["zigzag"], ["wrap"], ["vessel_cylinder"])
    data = json.loads(carrier.write_wrapped(cl, tmp_path).read_text())
    for line in data["polylines"]:
        for x, y, _ in line:
            assert abs((x * x + y * y) ** 0.5 - 1.0) < 1e-3
    assert (tmp_path / f"{cl.id}_zigzag_on_vessel_cylinder.obj").exists()


def test_curvature_labels_match_geometry():
    pytest.importorskip("igl")
    for kind, c in permute.CARRIERS.items():
        if c.dimension == "curved_surface":
            assert carrier.curvature_class(kind) == c.curvature, kind


def test_geodesic_sampling_spreads_points():
    pytest.importorskip("potpourri3d")
    pts = carrier.evenly_spaced_points("vessel_bulb", 4)
    assert len(set(pts)) == 4
