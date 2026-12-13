import numpy as np
import pytest

from cotral_maintenance.browser.compose import (
    MAX_VFOV, MIN_VFOV, Capture, Shot, Target, compose, plan, vertical_fov, viewport_for,
)
from cotral_maintenance.render import render_view
from tests.test_render import FakeTiles, geometry

SCALE = 0.5


def website(shot: Shot, tiles: FakeTiles) -> Capture:
    width, height = round(shot.width * SCALE), round(shot.height * SCALE)
    return Capture(shot, render_view(tiles, tiles.geometry, shot.heading, shot.pitch, shot.hfov, width, height))


def assert_matches_tiles(target: Target, shots: list[Shot]) -> None:
    tiles = FakeTiles(geometry(heading=12.0))
    got = np.asarray(compose(target, [website(s, tiles) for s in shots]), dtype=float)
    want = np.asarray(render_view(tiles, tiles.geometry, target.heading, target.pitch, target.fov,
                                  target.width, target.height), dtype=float)
    assert np.abs(got - want)[..., :2].mean() < 1.0
    assert np.abs(got - want)[..., :2].max() < 6.0


def test_vertical_fov_of_a_square_view_equals_its_horizontal_fov():
    assert vertical_fov(110, 640, 640) == pytest.approx(110)
    assert vertical_fov(90, 1600, 900) == pytest.approx(58.7155, abs=1e-3)


def test_viewport_keeps_the_aspect_within_the_screen():
    assert viewport_for(1.0) == (800, 800)
    assert viewport_for(1400 / 800) == (1400, 800)
    assert viewport_for(10.0) == (1400, 240)


def test_a_medium_view_is_one_capture_at_its_own_vertical_fov():
    shots = plan(Target(40, 5, 60, 512, 512))

    assert len(shots) == 1
    assert 60 < shots[0].vfov < 63
    assert (shots[0].heading, shots[0].pitch) == (40, 5)


def test_a_zoom_narrower_than_the_website_allows_is_cropped_from_the_narrowest_view():
    shots = plan(Target(344.87, 1.97, 10, 512, 512))

    assert len(shots) == 1
    assert shots[0].vfov == MIN_VFOV
    assert_matches_tiles(Target(344.87, 1.97, 10, 512, 512), shots)


def test_a_wide_photo_is_stitched_from_views_within_the_websites_limit():
    target = Target(20.76, 0, 110, 640, 640)
    shots = plan(target)

    assert len(shots) > 1
    assert all(MIN_VFOV <= s.vfov <= MAX_VFOV for s in shots)
    assert_matches_tiles(target, shots)


def test_a_wide_scan_strip_is_covered():
    target = Target(100, -3, 110, 2496, 300)
    shots = plan(target)

    assert all(MIN_VFOV <= s.vfov <= MAX_VFOV for s in shots)
    assert_matches_tiles(target, shots)


def test_composing_fails_when_captures_leave_a_gap():
    tiles = FakeTiles(geometry())
    target = Target(0, 0, 100, 400, 400)

    with pytest.raises(ValueError):
        compose(target, [website(Shot(0, 0, 30, 400, 400), tiles)])


def test_a_scan_strip_survives_the_rounding_and_viewport_the_website_gives_back():
    target = Target(5.7, -4.7, 107.2, 2375, 788)
    (planned,) = plan(target)
    tiles = FakeTiles(geometry(heading=12.0))
    rendered = Shot(round(planned.heading, 2) + 0.01, round(planned.pitch, 2) - 0.01, round(planned.vfov, 2),
                    planned.width, planned.height - 1)

    compose(target, [website(rendered, tiles)])
