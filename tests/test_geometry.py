import pytest
from app.geometry import Table, centroid, foot_point, point_in_polygon, slugify

QUAD = [(0.2, 0.2), (0.6, 0.2), (0.6, 0.6), (0.2, 0.6)]
L_SHAPE = [(0, 0), (0.5, 0), (0.5, 0.5), (1, 0.5), (1, 1), (0, 1)]  # côncavo


def test_dentro_e_fora():
    assert point_in_polygon((0.4, 0.4), QUAD)
    assert not point_in_polygon((0.1, 0.4), QUAD)
    assert not point_in_polygon((0.4, 0.7), QUAD)


def test_borda_conta_como_dentro():
    assert point_in_polygon((0.2, 0.4), QUAD)
    assert point_in_polygon((0.6, 0.6), QUAD)  # vértice


def test_poligono_concavo():
    assert point_in_polygon((0.25, 0.25), L_SHAPE)
    assert point_in_polygon((0.75, 0.75), L_SHAPE)
    assert not point_in_polygon((0.75, 0.25), L_SHAPE)  # o "buraco" do L


def test_poligono_degenerado():
    assert not point_in_polygon((0.5, 0.5), [(0, 0), (1, 1)])
    assert not point_in_polygon((0.5, 0.5), [])


def test_foot_point_e_centro_da_base():
    assert foot_point((10, 20, 50, 100)) == (30.0, 100)


def test_centroid():
    assert centroid(QUAD) == pytest.approx((0.4, 0.4))


def test_label_e_slug():
    assert Table("a", "Mesa 2").label == "T02"
    assert Table("a", "Varanda").label == "VARA"
    assert slugify("Mesa 1") == "mesa-1"
    assert slugify("Mesa 1", ["mesa-1"]) == "mesa-1-2"


def test_slugify_tira_acentos():
    assert slugify("Balcão Sul") == "balcao-sul"
