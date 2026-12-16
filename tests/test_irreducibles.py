import io
import math
import xml.etree.ElementTree as ET

import numpy as np
import pytest
from PIL import Image

from automation.rfg import derived
from automation.rfg.irreducibles import (Path, Piece, Turn, inventory, outline_points, to_svg,
                                         trace)
from automation.rfg.halftone import image_to_marks

IRREDUCIBLE_NAMES = {"Mark", "Path", "Piece", "Turn", "Transform", "Repeat", "Group", "Clip", "Cut"}


def _raster(node, size=200):
    cairosvg = pytest.importorskip("cairosvg")
    png = cairosvg.svg2png(bytestring=to_svg(node, background="#ffffff").encode(), output_width=size)
    return np.asarray(Image.open(io.BytesIO(png)).convert("L"), float) / 255


def test_zero_curvature_is_a_straight_line():
    pts = trace(Path([Piece(100)]))
    assert np.allclose(pts[:, 1], 0) and pts[-1, 0] == pytest.approx(100)


def test_constant_curvature_closes_into_a_circle():
    r = 50
    pts = trace(Path([Piece(2 * math.pi * r, 1 / r)]))
    assert np.linalg.norm(pts[-1] - pts[0]) < 0.5
    assert np.allclose(np.linalg.norm(pts - [0, r], axis=1), r, atol=0.5)


@pytest.mark.parametrize("n", range(3, 9))
def test_regular_polygons_close(n):
    pts = trace(derived.polygon(n, 80))
    assert np.linalg.norm(pts[-1] - pts[0]) < 1e-6


def test_petal_closes():
    pts = trace(derived.petal(120, 70))
    assert np.linalg.norm(pts[-1] - pts[0]) < 1.0


def test_wave_keeps_its_course():
    pts = trace(derived.wave(4, 30, 0.04))
    assert abs(pts[-1, 1] - pts[0, 1]) < 5  # oscillates around the axis rather than drifting


def test_every_derived_form_uses_only_irreducibles_and_renders():
    for name, build in derived.LIBRARY.items():
        node = build()
        assert set(inventory(node)) <= IRREDUCIBLE_NAMES, name
        root = ET.fromstring(to_svg(node))
        assert root.tag.endswith("svg"), name


def test_square_decompositions_render_identically():
    images = [_raster(b()) for b in derived.DECOMPOSITIONS["square"]]
    for img in images[1:]:
        assert np.mean(np.abs(img - images[0])) < 0.005


def test_eight_point_star_is_two_squares():
    pts = outline_points(derived.eight_point_star(170))
    radii = np.linalg.norm(pts - [derived.C, derived.C], axis=1)
    corners = np.isclose(radii, 170 / math.sqrt(2), atol=0.5)
    angles = np.round(np.degrees(np.arctan2(*(pts[corners] - derived.C).T[::-1])) % 360).astype(int)
    assert sorted(set(angles)) == [0, 45, 90, 135, 180, 225, 270, 315]


def test_any_raster_image_rebuilds_from_marks():
    yy, xx = np.mgrid[0:120, 0:120]
    src = np.uint8(255 * (0.5 + 0.5 * np.sin(xx / 9) * np.cos(yy / 13)))
    img = Image.fromarray(np.stack([src, 255 - src, src // 2], -1))
    node = image_to_marks(img, cells=60)
    assert set(inventory(node)) <= IRREDUCIBLE_NAMES
    got = _raster(node, 60)
    want = np.asarray(img.convert("L").resize((60, 60), Image.Resampling.BOX), float) / 255
    assert np.mean(np.abs(got - want)) < 0.05
