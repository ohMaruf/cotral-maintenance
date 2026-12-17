import numpy as np
import pytest

from cotral_maintenance.render import choose_zoom, level_to_panorama, tiles_for_view, view_directions
from tests.panorama import TILE, FakeTiles, geometry, render_view

def test_centre_pixel_looks_at_heading_and_pitch():
    yaw, elevation = view_directions(heading=70, pitch=10, fov=60, width=101, height=101)

    assert yaw[50, 50] == pytest.approx(70)
    assert elevation[50, 50] == pytest.approx(10)

    assert yaw[50, 0] == pytest.approx(70 - 30, abs=0.5)


def test_level_panorama_is_left_unchanged():
    yaw, elevation = level_to_panorama(np.array([30.0]), np.array([-5.0]), geometry())

    assert yaw[0] == pytest.approx(30)
    assert elevation[0] == pytest.approx(-5)


def test_tilt_shifts_the_horizon():
    _, elevation = level_to_panorama(np.array([0.0]), np.array([0.0]), geometry(tilt=88.0))

    assert elevation[0] == pytest.approx(2.0)


def test_zoom_is_the_lowest_with_enough_detail():

    assert choose_zoom(geometry(), pixels_per_degree=10) == 3
    assert choose_zoom(geometry(), pixels_per_degree=100) == 5


def test_render_samples_the_panorama_in_the_viewed_direction():
    tiles = FakeTiles(geometry(heading=200))

    image = np.asarray(render_view(tiles, tiles.geometry, heading=290, pitch=0, fov=30, width=64, height=64))

    assert image[32, 32, 0] == pytest.approx(0.75 * 255, abs=2)
    assert image[32, 32, 1] == pytest.approx(0.5 * 255, abs=2)


def test_a_view_needs_only_a_few_tiles():
    tiles = FakeTiles(geometry())

    render_view(tiles, tiles.geometry, heading=0, pitch=0, fov=30, width=256, height=256)

    zoom = choose_zoom(tiles.geometry, 256 / 30)
    columns, rows = (n // TILE for n in tiles.geometry.size_at(zoom))
    assert tiles.requested == tiles_for_view(tiles.geometry, 0, 0, 30, 256, 256)
    assert 0 < len(tiles.requested) < columns * rows / 4


def test_render_wraps_around_the_panorama_seam():
    tiles = FakeTiles(geometry())

    image = np.asarray(render_view(tiles, tiles.geometry, heading=180, pitch=0, fov=20, width=64, height=64))

    assert image[32, 10, 0] > 200
    assert image[32, 54, 0] < 50
