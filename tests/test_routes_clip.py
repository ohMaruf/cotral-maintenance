from cotral_maintenance.geo import distance_m
from cotral_maintenance.routes import clip


def test_a_stop_beside_a_long_straight_segment_gets_the_road_around_it():
    shape = [(41.40, 12.80), (41.40, 12.88), (41.41, 12.88)]

    got = clip(shape, 41.4001, 12.84, 1500)

    assert distance_m(*got[0], *got[-1]) >= 2900
    assert min(distance_m(41.4001, 12.84, *p) for p in got) < 50


def test_a_finely_drawn_shape_is_clipped_unchanged():
    shape = [(41.40, 12.80 + i * 0.0005) for i in range(200)]

    got = clip(shape, 41.40, 12.85, 1500)

    assert set(got) <= set(shape)
    assert got == shape[shape.index(got[0]): shape.index(got[0]) + len(got)]
