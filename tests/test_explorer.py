import math
import re

import pytest

from cotral_maintenance.explorer.confirmer import FEATURES, Checklist, ConfirmerError, parse, verdict
from cotral_maintenance.explorer.llm import fade_photos
from cotral_maintenance.explorer.geometry import Camera, PathFrame, angle_diff, compass, triangulate
from cotral_maintenance.explorer.session import (GRID, Candidate, plate_matches, names_a_stop_like_thing, EXPLORE_IMAGES, IMAGE_SIZE, MAX_CALLS, MAX_CONFIRMS, MAX_IMAGES,
                                                 MAX_TILES, STOP_PHOTOS, SWEEP_FOV, ZOOM_SIZE, ScanReply, Session,
                                                 ToolError)
from cotral_maintenance.explorer.world import Panorama, Placed, World, _visible_start_shift, shared_stretches
from cotral_maintenance.models import Stop
from cotral_maintenance.roadpath import LocalFrame

FRAME = LocalFrame(41.9, 12.5)
NO = dict.fromkeys(FEATURES, "no")


class FakeMetadata:
    def save(self) -> None:
        pass


class FakeConfirmer:
    """Answers every feature 'no' except the ones given; records the photos it was shown. With `then`, the answers
    for every later call."""

    def __init__(self, then=None, **answers):
        self.answers = answers
        self.then = then
        self.seen = []

    def __call__(self, photo):
        self.seen.append(photo)
        answers = self.answers if len(self.seen) == 1 or self.then is None else self.then
        return Checklist({**NO, **answers}, note="a sign")



def state_at(session, along: float) -> str:
    return min(zip(session.cells, session.state, strict=True), key=lambda c: abs(c[0] - along))[1]


def at(session, photo: int, x: float, y: float) -> tuple[float, float]:
    """Tools take points on the 0-1000 grid of a photo: this converts the pixel the test reasons in."""
    p = session.photos[photo - 1]
    return x * GRID / p.width, y * GRID / p.height

def straight_world(others=()) -> World:
    """A road due east from x = 0 to 600; the start at x = 300; a panorama every 10 m on the centre line."""
    path = PathFrame([(0.0, 0.0), (600.0, 0.0)], start_s=300.0)
    panos = []
    for i, x in enumerate(range(0, 601, 10)):
        lat, lon = FRAME.to_latlon(float(x), 0.0)
        panos.append(Panorama(f"p{i}", lat, lon, "2025-06", x - 300.0, 0.0, "© Google"))
    lat, lon = FRAME.to_latlon(300.0, 0.0)
    start = Placed("GTFS", "gtfs", lat, lon, 0.0, 0.0)
    return World(stop=Stop("f1", "Test stop", lat, lon), frame=FRAME, path=path, limits=(-200.0, 200.0),
                 starts=[start], hints=[], others=list(others), panoramas=panos)


def out_and_back_world() -> World:
    # Out along y = 0 (east) to x = 300, back along y = -1 (west): one row of panoramas serves both passes.
    path = PathFrame([(0.0, 0.0), (300.0, 0.0), (300.0, -1.0), (0.0, -1.0)], start_s=150.0)
    panos = [Panorama(f"p{x}", *FRAME.to_latlon(float(x), 0.0), "2025-06", x - 150.0, 0.0, "© Google")
             for x in range(0, 301, 10)]
    lat, lon = FRAME.to_latlon(150.0, 0.0)
    return World(stop=Stop("f1", "Test", lat, lon), frame=FRAME, path=path, limits=(-150.0, 440.0),
                 starts=[Placed("GTFS", "gtfs", lat, lon, 0.0, 0.0)], hints=[], others=[], panoramas=panos)


class FakeTiles:
    """Every narrow view needs 3 tiles of its own (keyed by panorama and rounded heading); one framing nudge."""

    def __init__(self):
        self.rendered = []

    def plan(self, pano_id, heading, pitch, fov, width, height, paid):
        tiles = {(pano_id, round(heading), i) for i in range(3)}
        return heading + 1.0, pitch, tiles - set(paid)

    def render(self, pano_id, heading, pitch, fov, width, height):
        self.rendered.append((pano_id, heading, pitch, fov, width, height))
        return b"tile view"


def make_session(tmp_path, world=None, confirmer=None) -> Session:
    fetched = []

    def fetch(pano_id, heading, fov, pitch, width, height):
        fetched.append((pano_id, round(heading, 1), fov, round(pitch, 1), width, height))
        return b"jpeg"

    s = Session(world or straight_world(), tmp_path / "run", tmp_path / "cache", FakeMetadata(), fetch,
                confirmer or FakeConfirmer())
    s.fetched = fetched
    return s


@pytest.fixture
def session(tmp_path):
    return make_session(tmp_path)


# ---- geometry

def test_path_frame_measures_from_the_start_and_knows_its_right():
    path = PathFrame([(0.0, 0.0), (100.0, 0.0), (100.0, 100.0)], start_s=50.0)
    assert path.point(0) == pytest.approx((50.0, 0.0))
    assert path.bearing(0) == pytest.approx(90.0)  # east
    assert path.right(0) == pytest.approx((0.0, -1.0))  # right of eastbound is south
    assert path.locate((60.0, -5.0)) == pytest.approx((10.0, 5.0, 5.0))


def test_locate_prefers_the_pass_that_has_the_point_on_its_right():
    # out along y = 0 to x = 100, back along y = 1: a point at y = 8 is left of the outbound pass, right of the return
    path = PathFrame([(0.0, 0.0), (100.0, 0.0), (100.0, 1.0), (0.0, 1.0)], start_s=0.0)
    along, offset, _ = path.locate((50.0, 8.0))
    assert offset > 0 and along == pytest.approx(151.0, abs=0.5)


def test_camera_columns_and_bearings_round_trip():
    camera = Camera((0.0, 0.0), heading=90.0, fov=90.0)
    assert camera.column_of((10.0, 0.0)) == pytest.approx(320.0)
    assert camera.column_of((10.0, -10.0)) == pytest.approx(640.0)  # 45° right, at the edge
    assert camera.column_of((-10.0, 0.0)) is None  # behind
    assert camera.bearing_of(camera.column_of((10.0, -3.0))) == pytest.approx(90 + math.degrees(math.atan(0.3)))


def test_ground_range_from_a_pixel_row():
    camera = Camera((0.0, 0.0), heading=0.0, fov=90.0)
    y = 320 + 320 * 2.5 / 10.0  # 10 m away on flat ground, camera 2.5 m up
    assert camera.ground_range(y) == pytest.approx(10.0, rel=0.01)
    assert camera.ground_range(100) is None  # above the horizon


def test_camera_of_a_wide_image():
    camera = Camera((0.0, 0.0), heading=90.0, fov=90.0, width=1536, height=768)
    assert camera.column_of((10.0, 0.0)) == pytest.approx(768.0)
    assert camera.column_of((10.0, -10.0)) == pytest.approx(1536.0)
    assert camera.ground_range(384 + 768 * 2.5 / 10.0) == pytest.approx(10.0, rel=0.01)
    assert camera.elevation_of(384) == pytest.approx(0.0)
    assert camera.pixels_across(0.6, 10.0) == pytest.approx(0.6 / 10.0 * 768)


def test_triangulates_two_sight_lines():
    (x, y), rms = triangulate([((0.0, 0.0), 45.0), ((20.0, 0.0), 315.0)])
    assert (x, y) == pytest.approx((10.0, 10.0)) and rms == pytest.approx(0.0, abs=1e-6)
    assert triangulate([((0.0, 0.0), 0.0), ((5.0, 0.0), 0.0)]) is None  # parallel


def test_finds_the_same_road_driven_out_and_back():
    world = out_and_back_world()
    stretches = shared_stretches(world.path, *world.limits)
    assert len(stretches) == 1 and stretches[0].opposite
    s = stretches[0]
    # out along -150..+150 (x 0..300) comes back along +151..+451 (x 300..0): -150 is the same place as +451
    assert s.a_from == pytest.approx(-150, abs=6) and s.a_to >= 100
    # near the turnaround the match can be off by up to `near` (12 m)
    assert s.b_from == pytest.approx(301 - s.a_from, abs=12) and s.b_to == pytest.approx(301 - s.a_to, abs=12)


def test_a_straight_road_shares_nothing():
    world = straight_world()
    assert shared_stretches(world.path, *world.limits) == []


# ---- the session

def test_begin_takes_two_outward_sweeps_from_the_start(session):
    result = session.begin()
    assert len(result.images) == 2 and len(session.photos) == 2
    ahead, behind = session.photos
    assert (ahead.toward, behind.toward) == ("opening_ahead", "opening_behind")
    assert ahead.along == pytest.approx(0, abs=6) and behind.along == pytest.approx(0, abs=6)
    assert ahead.heading == pytest.approx(90 + 50) and behind.heading == pytest.approx(90 + 130)
    for a in (5, 15, 25):
        assert session._camera(ahead).column_of(session.world.path.sidewalk(a)) is not None
        assert session._camera(behind).column_of(session.world.path.sidewalk(-a)) is not None
    assert all(p.fov == SWEEP_FOV for p in (ahead, behind))
    assert session.fetched[0][4:] == IMAGE_SIZE
    assert "STOP f1" in result.text and f"{EXPLORE_IMAGES - 2}/{EXPLORE_IMAGES} images" in result.text
    assert session.begin() is result and len(session.photos) == 2


def test_scanned_openings_see_the_sidewalk_close_on_both_sides_of_the_start(tmp_path):
    s = scanning_session(tmp_path, FakeScanner())
    s.begin()
    assert all(state_at(s, a) == "seen_close" for a in (-25, -15, -5, 5, 15, 25))


def test_an_osm_start_is_in_view_of_both_openings(tmp_path):
    world = straight_world()
    lat, lon = FRAME.to_latlon(330.0, -20.0)
    world.starts.insert(0, Placed("OSM shelter", "osm_nearest", lat, lon, 30.0, 20.0))
    s = make_session(tmp_path, world)
    s.begin()
    assert all(s._camera(p).column_of((330.0, -20.0)) is not None for p in s.photos[:2])
    assert s.explore_used == 3 and s.photos[2].along == pytest.approx(-15, abs=6)


def test_openings_stand_at_the_start_even_before_a_corner(tmp_path):
    s = make_session(tmp_path, corner_world())
    s.world.starts[0] = Placed("GTFS", "gtfs", *FRAME.to_latlon(280.0, 0.0), 80.0, 0.0)
    s.begin()
    assert [round(p.along) for p in s.photos] == [80, 80]


def test_a_candidate_seen_once_is_placed_where_its_sight_line_passes_the_osm_start(tmp_path):
    world = straight_world()
    lat, lon = FRAME.to_latlon(330.0, -8.0)
    world.starts.insert(0, Placed("OSM bus stop", "osm_ref", lat, lon, 30.0, 8.0))
    s = make_session(tmp_path, world)
    s.begin()
    camera = s._camera(s.photos[0])
    x = camera.column_of((331.0, -9.0))  # a sign 1.4 m from the OSM point; the click's row says nothing reliable
    s.mark_candidate(1, *at(s, 1, x, 600), "sign")
    c = s.candidates[0]
    assert c.basis == "ray_near_osm" and math.dist(FRAME.to_xy(c.lat, c.lon), (331.0, -9.0)) < 2.0


def test_without_osm_a_candidate_is_placed_on_the_right_hand_sidewalk(session):
    session.begin()
    camera = session._camera(session.photos[0])
    x = camera.column_of(session.world.path.sidewalk(20))
    session.mark_candidate(1, *at(session, 1, x, 630), "sign")  # a low click would put it a couple of metres away
    c = session.candidates[0]
    assert c.basis == "single_ray_sidewalk" and c.along == pytest.approx(20, abs=1.5)
    assert c.offset == pytest.approx(6, abs=0.5)


def test_the_budget_leaves_room_for_the_stop_photos():
    assert EXPLORE_IMAGES + STOP_PHOTOS == MAX_IMAGES == 24 and EXPLORE_IMAGES == 20


def test_a_sweep_can_face_behind(session):
    session.begin()
    no_ring(session)
    session.sweep(at_m=-100, facing="behind")
    photo = session.photos[-1]
    assert photo.toward == "sweep_behind" and photo.heading == pytest.approx(90 + 130)
    with pytest.raises(ToolError, match="facing"):
        session.sweep(at_m=-100, facing="up")


def test_a_sweep_counts_as_seen_close_only_where_a_sign_is_readable(session):
    session.begin()
    no_ring(session)
    session.sweep(at_m=-100, facing="ahead")
    c = session.photos[-1].along
    assert c == pytest.approx(-115, abs=6)
    assert state_at(session, c + 2) == "seen_close" and state_at(session, c + 6) == "seen_close"
    assert state_at(session, c + 30) == "not_looked"
    assert state_at(session, c - 14) == "not_looked"


def test_zoom_costs_an_image_and_aims_at_the_clicked_pixel(session):
    session.begin()
    sweep = session.photos[0]
    camera = session._camera(sweep)
    result = session.zoom(sweep.index, *at(session, sweep.index, 500, 300), fov=8)
    z = session.photos[-1]
    assert z.toward == "zoom" and z.parent == sweep.index and z.pano_id == sweep.pano_id
    assert z.heading == pytest.approx(camera.bearing_of(500)) and z.pitch == pytest.approx(camera.elevation_of(300))
    assert session.explore_used == 3 and "zoom" in result.text
    with pytest.raises(ToolError, match="fov"):
        session.zoom(sweep.index, *at(session, sweep.index, 10, 10), fov=60)
    with pytest.raises(ToolError, match="0-1000 grid"):  # points are on the grid, not pixels
        session.zoom(sweep.index, 1100, 10)


def test_cached_images_are_not_billed_again(tmp_path):
    first = make_session(tmp_path)
    first.begin()
    first.sweep(at_m=30)
    again = make_session(tmp_path)  # the same stop explored again, with the same image cache
    again.begin()
    again.sweep(at_m=30)
    assert len(again.photos) == 3 and again.fetched == [] and again.billed == 0
    assert again.explore_used == 3  # the budget counts every image, billed or not


def fill_images(session, leave: int = 0) -> None:
    """Sweep everywhere new (repeats are refused) until only `leave` wide images are left."""
    for a in range(-190, 191, 10):
        for facing in ("ahead", "behind"):
            if session.explore_used >= EXPLORE_IMAGES - leave:
                return
            try:
                session.sweep(at_m=a, facing=facing)
            except ToolError:
                pass
    assert session.explore_used == EXPLORE_IMAGES - leave


def test_a_sweep_that_would_show_nothing_new_is_refused(tmp_path):
    # f306, 0.14.0: sweeps repeating the opening photos, "this is the same view as photo 1"
    session = scanning_session(tmp_path, FakeScanner())
    session.begin()
    assert state_at(session, -15) == state_at(session, 0) == state_at(session, 15) == "seen_close"
    with pytest.raises(ToolError, match="nothing new.*photos 1"):
        session.sweep(at_m=0)
    assert session.explore_used == 2 and len(session.photos) == 2  # no image spent


def test_scanned_sidewalk_counts_as_seen_close_only_within_30_m(tmp_path):
    session = scanning_session(tmp_path, FakeScanner())
    session.begin()
    before = session.photos[0]
    assert state_at(session, before.along + 25) == "seen_close"
    assert state_at(session, before.along + 45) == "not_looked"


def test_sidewalk_behind_something_is_blocked_and_the_next_sweep_looks_from_the_other_side(tmp_path):
    session = scanning_session(tmp_path, FakeScanner(cover_photos={3}))
    session.begin()
    result = session.sweep(at_m=40)
    assert session.photos[2].toward == "sweep_ahead" and "could hide a sign pole" in result.text
    assert state_at(session, 40) == "blocked" and "BLOCKED from one side" in result.text
    session.sweep(at_m=40)
    again = session.photos[-1]
    assert again.toward == "sweep_behind" and again.along == pytest.approx(55, abs=6)
    assert state_at(session, 40) == "seen_close"


def test_a_blocked_stretch_is_looked_past_from_before_it_facing_ahead_and_after_it_facing_back(tmp_path):
    session = scanning_session(tmp_path, FakeScanner(cover_photos={3}))
    session.begin()
    result = session.sweep(at_m=40)
    site = session.sites[0]
    past = [p for p in session.photos[3:] if p.fov == 110.0]
    assert "LOOK PAST" in result.text and site["kind"] == "blocked" and site["done"]
    far = 20.0 if site["hi"] - site["lo"] > 8.0 else 10.0
    ahead = [p for p in session.photos if p.fov == 110.0 and p.toward.endswith("ahead")
             and p.along == pytest.approx(site["lo"] - far, abs=6)]
    behind = [p for p in past if p.toward == "sweep_behind" and p.along == pytest.approx(site["hi"] + far, abs=6)]
    assert ahead and behind
    assert {p.index for p in past} <= {x["photo"] for x in session.scans}


def test_looking_past_never_repeats_a_wide_view_already_taken(tmp_path):
    session = scanning_session(tmp_path, FakeScanner(cover_photos={3}))
    session.begin()
    session.sweep(at_m=40)
    views = [(p.pano_id, p.toward.rsplit("_", 1)[-1]) for p in session.photos if p.fov == 110.0]
    assert len(views) == len(set(views))


def test_a_small_obstruction_is_looked_past_from_10_m(tmp_path):
    session = scanning_session(tmp_path, FakeScanner())
    session.begin()
    session._add_site("blocked", 20.0, 26.0, "a van")
    for i, a in enumerate(session.cells):
        if 20.0 <= a <= 26.0:
            session.state[i] = "blocked"
    lines, shown = session._look_past()
    alongs = sorted(p.along for p in shown if p.fov == 110.0)
    assert alongs[0] == pytest.approx(10.0, abs=6) and alongs[-1] == pytest.approx(36.0, abs=6)


def test_a_shelter_is_not_zoomed_on_but_the_sidewalk_around_it_is_looked_at_from_both_sides(tmp_path):
    class ShelterScanner(FakeScanner):
        def __call__(self, piece):
            reply = super().__call__(piece)
            if len(self.seen) == 1:
                reply.shelters = [(500.0, 600.0)]
            return reply

    session = scanning_session(tmp_path, ShelterScanner())
    result = session.begin()
    site = next(s for s in session.sites if s["kind"] == "shelter")
    assert "a bus shelter at about" in result.text and "looked around the bus shelter" in result.text
    assert not [p for p in session.photos if p.toward == "zoom"]
    past = [p for p in session.photos[2:] if p.fov == 110.0]
    assert past and all(abs(p.along - site["lo"]) == pytest.approx(10.0, abs=6) for p in past)


def test_the_scanner_reports_shelters():
    from cotral_maintenance.explorer.llm import parse_scan
    reply = parse_scan('{"signs": [], "cover": [], "shelters": [{"x": 420, "y": 610}, [10, 20]]}')
    assert reply.shelters == [(420.0, 610.0), (10.0, 20.0)]


def test_the_state_names_no_most_likely_stretch(session):
    assert "most likely" not in session.begin().text


def spot_and_confirm(session, **answers):
    """A sweep, then a zoom on something: every zoom is judged by the confirmer at once."""
    session.confirmer = FakeConfirmer(**answers)
    session.begin()
    no_ring(session)
    session.sweep(at_m=55)
    return session.zoom(session.photos[-1].index, *at(session, session.photos[-1].index, 520, 330))


def test_every_zoom_is_judged_and_a_stop_becomes_a_confirmed_candidate(session):
    result = spot_and_confirm(session, fermata_or_bus_text="yes", cotral_logo="yes")
    zoom = session.photos[-1]
    c = session.candidates[0]
    assert session.confirmer.seen == [session._file(zoom)] and c.confirm_photo == zoom.index
    assert "CONFIRMED" in result.text and c.status == "confirmed" and c.evidence == "cotral_sign"
    assert session.confirms == 1 and session.explore_used == 4


def test_a_judged_look_alike_is_closed_without_a_candidate(session):
    result = spot_and_confirm(session, walking_figure="yes", plate="yes")
    assert "not a stop" in result.text and session.candidates == [] and len(session.photos) == 4


def test_something_that_could_be_a_stop_is_looked_at_from_a_second_viewpoint(session):
    session.tile_source = FakeTiles()
    result = spot_and_confirm(session, could_be_stop_from_another_angle="yes")  # a shelter from behind, say
    zoom, second, third = session.photos[-3:]
    assert second.toward == "look_from" and second.pano_id != zoom.pano_id
    assert third.toward == "look_from" and third.pano_id not in (zoom.pano_id, second.pano_id)
    assert len(session.confirmer.seen) == 3 and "from a different angle" in result.text
    # a second view that doesn't confirm can't reject: it may not show the object at all
    assert "stays open" in result.text and session.candidates[0].status == "spotted"


def test_an_unsure_second_view_is_followed_by_a_tight_view_from_a_clearly_different_angle(session):
    session.tile_source = FakeTiles()
    spot_and_confirm(session, could_be_stop_from_another_angle="yes")
    c = session.candidates[0]
    target = session.world.frame.to_xy(c.lat, c.lon)
    bearings = [compass(target[0] - session._xy(session._pano(p.pano_id))[0],
                        target[1] - session._xy(session._pano(p.pano_id))[1]) for p in session.photos[-3:]]
    assert all(abs(angle_diff(bearings[2], b)) >= 15.0 for b in bearings[:2])
    assert session.photos[-1].fov <= 20.0


def test_a_second_view_that_says_not_a_stop_gets_no_third(session):
    session.tile_source = FakeTiles()
    session.confirmer = FakeConfirmer(could_be_stop_from_another_angle="yes",
                                      then={"could_be_stop_from_another_angle": "no"})
    session.begin()
    before = len(session.photos)
    result = session.zoom(1, 500, 500, 10, "blue panel on a pole")
    assert len(session.photos) == before + 2 and "different angle" not in result.text


def test_a_cotral_design_beside_a_look_alike_gets_a_second_view(session):
    # f4156, 0.11.1: the real sign behind a tree, an arrow sign in the same close view
    session.tile_source = FakeTiles()
    result = spot_and_confirm(session, same_design_as_reference="yes", arrows="yes")
    assert session.photos[-1].toward == "look_from" and "stays open" in result.text


def test_the_second_view_frames_the_first_views_sight_line(session):
    """The second view covers the sight line from 0.6 to 1.6 times the estimated distance, not just the estimate."""
    session.tile_source = FakeTiles()
    spot_and_confirm(session, could_be_stop_from_another_angle="yes")
    zoom, second = session.photos[-3:-1]
    c = session.candidates[0]
    origin = session._camera(zoom).position
    bearing = c.views[0][1]
    target = session.world.frame.to_xy(c.lat, c.lon)
    d0 = math.dist(origin, target)
    here = session._xy(session._pano(second.pano_id))
    for k in (0.7, 1.0, 1.5):  # the sign may be anywhere along the sight line around the estimate
        q = (origin[0] + d0 * k * math.sin(math.radians(bearing)), origin[1] + d0 * k * math.cos(math.radians(bearing)))
        off = abs(angle_diff(compass(q[0] - here[0], q[1] - here[1]), second.heading - 1.0))  # FakeTiles nudges 1°
        assert off <= second.fov / 2


def test_the_second_viewpoint_can_confirm_it(session):
    session.tile_source = FakeTiles()
    session.confirmer = FakeConfirmer(could_be_stop_from_another_angle="yes", then={"shelter": "yes"})
    session.begin()
    session.sweep(at_m=40)
    result = session.zoom(session.photos[-1].index, *at(session, session.photos[-1].index, 520, 330))
    c = session.candidates[0]
    assert c.status == "confirmed" and c.evidence == "shelter_only" and c.confirm_photo == session.photos[-1].index
    assert "submit_found(1)" in result.text


def test_confirm_needs_a_zoom(session):
    session.begin()
    session.mark_candidate(1, *at(session, 1, 500, 400), "sign")
    with pytest.raises(ToolError, match="zoom on it"):
        session.confirm(1)


def test_a_manual_confirm_judges_a_close_view_not_judged_yet(session):
    answers = iter([ConfirmerError("no JSON"), Checklist({**NO, "bus_pictogram": "yes"}, note="a bus-lane sign")])

    def flaky(photo):
        a = next(answers)
        if isinstance(a, Exception):
            raise a
        return a

    session.confirmer = flaky
    session.begin()
    assert "Not judged automatically" in session.zoom(1, *at(session, 1, 500, 400)).text
    session.mark_candidate(3, *at(session, 3, 320, 400), "sign")
    result = session.confirm(1)
    assert "REJECTED" in result.text and "bus pictogram alone" in result.text


def test_confirm_refuses_a_photo_the_confirmer_already_judged(session):
    # first20 f8520, 0.11.1: 16 rounds of mark_candidate + confirm on already judged zooms spent every confirmation
    session.begin()
    session.zoom(1, *at(session, 1, 500, 400))  # judged at once: not a stop
    session.mark_candidate(3, *at(session, 3, 320, 400), "sign")
    with pytest.raises(ToolError, match="already judged"):
        session.confirm(1)
    assert session.confirms == 1


def test_a_failed_confirmer_call_spends_nothing(session):
    def broken(photo):
        raise ConfirmerError("no JSON object in the reply")

    session.confirmer = broken
    session.begin()
    session.zoom(1, *at(session, 1, 500, 400))
    session.mark_candidate(3, *at(session, 3, 320, 400), "sign")
    result = session.confirm(1)
    assert "no usable answer" in result.text and session.candidates[0].status == "spotted" and session.confirms == 0


def test_confirmations_are_capped(session):
    session.begin()
    session.zoom(1, *at(session, 1, 500, 400))
    session.mark_candidate(3, *at(session, 3, 320, 400), "sign")
    session.confirms = MAX_CONFIRMS
    with pytest.raises(ToolError, match="confirmations are used"):
        session.confirm(1)
    assert "Not judged automatically" in session.zoom(1, *at(session, 1, 300, 400)).text


def test_a_second_view_must_come_from_another_panorama(session):
    session.begin()
    session.zoom(1, *at(session, 1, 500, 400))
    session.mark_candidate(3, *at(session, 3, 320, 400), "sign")
    with pytest.raises(ToolError, match="another panorama"):
        session.mark_candidate(1, *at(session, 1, 500, 400), "sign", same_as=1)


def test_submit_needs_a_confirmed_candidate(session):
    session.begin()
    session.mark_candidate(1, *at(session, 1, 500, 400), "sign")
    with pytest.raises(ToolError, match="not confirmed"):
        session.submit_found(1)


def test_submit_found_ends_the_search_and_photographs_the_stop(session):
    spot_and_confirm(session, fermata_or_bus_text="yes")
    result = session.submit_found(1)
    stop_photos = [p for p in session.photos if p.toward == "stop_photo"]
    assert result.done and session.outcome["status"] == "found"
    sky = [p for p in session.photos if p.toward == "sky"]
    assert len(stop_photos) + len(sky) == STOP_PHOTOS and len({p.pano_id for p in stop_photos}) == 2
    assert all((p.width, p.height) == (640, 640) for p in stop_photos)
    assert session.outcome["stop_photos"] == [p.file for p in stop_photos]
    assert session.outcome["sky_photos"] == [p.file for p in sky]
    travel = session._travel_bearing(session.candidates[0].along)
    assert [round(angle_diff(p.heading, travel)) % 360 for p in sky] == [0, 180]
    assert all(p.pitch == 20 and p.fov == 90 and p.pano_id == sky[0].pano_id for p in sky)
    assert session.outcome["close_up"] == session.photos[3].file
    assert len(session.photos) <= MAX_IMAGES
    with pytest.raises(ToolError, match="over"):
        session.sweep(at_m=0)


def test_with_free_images_the_stop_photos_are_1280_pixels(session):
    session.__init__(session.world, session.run_dir, session.image_cache, session.metadata, session.fetch_image,
                     session.confirmer, session.tile_source, free_images=True)
    spot_and_confirm(session, fermata_or_bus_text="yes")
    session.submit_found(1)
    assert {(p.width, p.height) for p in session.photos if p.toward == "stop_photo"} == {(1280, 1280)}
    assert {(p.width, p.height) for p in session.photos if p.toward == "sky"} == {(640, 640)}


def test_the_stop_photos_are_kept_back_when_the_explorer_runs_out(session):
    session.begin()
    fill_images(session, leave=1)
    session.confirmer = FakeConfirmer(fermata_or_bus_text="yes")
    session.zoom(session.photos[-1].index, *at(session, session.photos[-1].index, 500, 330))
    assert session.explore_used == EXPLORE_IMAGES and "NO IMAGES LEFT" in session._state()
    with pytest.raises(ToolError, match="no tiles and no images left"):
        session.zoom(1, *at(session, 1, 300, 300))
    session.submit_found(1)
    assert len(session.photos) == MAX_IMAGES


def test_a_sign_next_to_another_stop_is_refused_only_when_its_plate_reads_the_other_id(session):
    # f2164, 0.14.0: an unreadable plate doesn't mean the stop wasn't found
    spot_and_confirm(session, fermata_or_bus_text="yes")
    c = session.candidates[0]
    session.world.others.append(Placed("f2 Other stop", "stop", c.lat, c.lon, c.along, c.offset, "f2"))
    c.plate_text = "N.f 2"
    with pytest.raises(ToolError, match="exactly the id of f2 Other stop: it is that stop's sign, handed over"):
        session.submit_found(1)
    assert [x["plate"] for x in session.record()["sightings"]] == ["N.f 2"]
    c.plate_text = ""
    session.submit_found(1)
    assert session.outcome["near_other_stop"] == "f2 Other stop" and session.outcome["plate_matches"] is False


def test_plate_reads_are_matched_against_every_stop_nearby_and_only_a_clear_winner_counts():
    from cotral_maintenance.explorer.session import plate_verdict
    assert plate_verdict("N.f 10510", "f10910", []) == ("f10910", 1.0)
    assert plate_verdict("13370", "f13310", ["f13303"]) == ("f13310", 0.5)
    assert plate_verdict("N.f.77556", "f7556", ["f7511"]) == ("f7556", 1.0)
    assert plate_verdict("4858", "f4556", ["f4546"])[0] is None
    assert plate_verdict("N.f 11164", "f2164", ["f2154"])[0] is None
    assert plate_verdict("3808", "f3806", ["f3801"])[0] is None
    assert plate_verdict("N.f 2164", "f2164", ["f2154"]) == (None, 0.0)
    assert plate_verdict("N. f 3801", "f3806", ["f3801"]) == ("f3801", 0.0)
    assert plate_verdict("800 174 471", "f8096", ["f8109"])[0] is None
    assert plate_verdict("", "f8096", ["f8109"]) == (None, math.inf)


def test_a_sign_whose_plate_is_unclear_stays_with_every_stop_and_a_clear_other_id_goes_to_that_stop(tmp_path):
    from cotral_maintenance.explorer.aerial import place_sightings
    world = straight_world([Placed("f3801 Other", "stop", *FRAME.to_latlon(250.0, -9.0), -50.0, 9.0, "f3801")])
    world.stop = Stop("f3806", "Test stop", world.stop.lat, world.stop.lon)
    spot = dict(zip(("lat", "lon"), FRAME.to_latlon(420.0, -6.0)))
    world.sightings = place_sightings(world, [("f2", {"source": "confirmed", "plate": "N.f 3808", **spot}),
                                              ("f3", {"source": "confirmed", "plate": "N.f 3801", **spot})])
    s = make_session(tmp_path, world=world)
    assert [label.split(", plate ")[1] for _, label, _ in s._anchors()] == ["'N.f 3808'"]


def test_the_explorer_stopping_is_not_found(session):
    session.begin()
    session.finish("the explorer stopped without submitting")
    assert session.outcome["status"] == "not_found"


def test_invalid_arguments_are_explained(session):
    session.begin()
    with pytest.raises(ToolError, match="outside the search limits"):
        session.sweep(at_m=900)
    with pytest.raises(ToolError, match="no photo"):
        session.zoom(99, 10, 10)
    with pytest.raises(ToolError, match="kind"):
        session.mark_candidate(1, *at(session, 1, 10, 10), "lamp")


def test_a_sweep_from_the_return_pass_looks_at_its_own_right_hand_side(tmp_path):
    s = make_session(tmp_path, out_and_back_world())
    no_ring(s)
    s.sweep(at_m=315.0)
    photo = s.photos[-1]
    assert photo.along == pytest.approx(300.0, abs=2) and photo.heading == pytest.approx(270 + 50)


def test_the_briefing_names_the_same_road_driven_twice(tmp_path):
    assert "SAME ROAD TWICE" in make_session(tmp_path, out_and_back_world()).begin().text


def test_zooms_are_paid_in_tiles_then_in_images(session):
    session.tile_source = FakeTiles()
    session.begin()
    for i in range(MAX_TILES // 3):
        session.zoom(1, *at(session, 1, 20 + 30 * i, 330))
    zooms = session.photos[2:]
    assert all(z.source == "tiles" and z.tiles == 3 and (z.width, z.height) == ZOOM_SIZE for z in zooms)
    assert zooms[0].heading == pytest.approx(session._camera(session.photos[0]).bearing_of(20) + 1.0)  # the nudge
    assert len(session.tiles_paid) == 3 * (MAX_TILES // 3) and session.explore_used == 2
    session.zoom(1, *at(session, 1, 600, 330))  # not enough tiles left: a narrow Static image instead
    assert session.photos[-1].source == "static" and session.explore_used == 3
    session.zoom(1, *at(session, 1, 20, 330))  # the same framing again: its tiles are already paid
    assert session.photos[-1].source == "tiles" and session.photos[-1].tiles == 0


def test_look_from_shows_a_candidate_from_another_panorama_before_it(session):
    session.tile_source = FakeTiles()
    session.begin()
    session.zoom(1, *at(session, 1, 500, 330))
    session.mark_candidate(3, *at(session, 3, 256, 300), "sign")
    c = session.candidates[0]
    result = session.look_from(1)
    v = session.photos[-1]
    target = FRAME.to_xy(c.lat, c.lon)
    assert v.toward == "look_from" and v.pano_id != session.photos[0].pano_id
    assert session._camera(v).position[0] < target[0] - 2  # before it in the direction of travel (east)
    assert "same_as=1" in result.text
    assert session.confirmer.seen[-1] == session._file(v)  # the new viewpoint is judged at once
    session.mark_candidate(v.index, *at(session, v.index, 256, 300), "sign", same_as=1)
    with pytest.raises(ToolError, match="already judged"):  # asking again would get the same answer
        session.confirm(1)


def test_look_from_a_position_already_used_is_refused(session):
    session.tile_source = FakeTiles()
    session.begin()
    session.zoom(1, *at(session, 1, 500, 330))
    session.mark_candidate(3, *at(session, 3, 256, 300), "sign")
    with pytest.raises(ToolError, match="already seen"):
        session.look_from(1, from_m=session.photos[0].along)


def test_a_sweep_glimpses_the_sidewalk_where_a_sign_would_be_a_few_pixels(session):
    session.begin()
    no_ring(session)
    session.sweep(at_m=-100, facing="ahead")
    c = session.photos[-1].along
    assert state_at(session, c + 6) == "seen_close" and state_at(session, c + 22) == "glimpsed"
    assert state_at(session, c + 50) == "not_looked"


def test_the_state_suggests_no_sweeps(session):
    # the model chooses where to look: a ready-made list was followed blindly (NVFP4, f8520, 0.11.1: 14 sweeps
    # marked clear, no zoom, past the real sign)
    assert "BEST NEXT" not in session.begin().text and "sweep(" not in session._state()


def test_the_search_ends_when_nothing_is_left_to_look_with(session):
    session.begin()
    assert session.exhausted() is None
    session.confirms = MAX_CONFIRMS
    assert "confirmations" in session.exhausted()
    session.confirms = 0
    fill_images(session)
    assert "no images or tiles" in session.exhausted()  # no tile source here, so no close view either


def test_a_confirmed_candidate_keeps_the_search_open(session):
    spot_and_confirm(session, cotral_logo="yes")
    session.confirms = MAX_CONFIRMS
    assert session.exhausted() is None  # it can still be submitted


def test_an_osm_start_beside_an_unscanned_access_road_moves_to_the_scanned_road(tmp_path):
    world = straight_world()
    world.panoramas = [p for p in world.panoramas if p.along >= 30]  # no Street View before +15 m
    lat, lon = FRAME.to_latlon(300.0, -12.0)
    world.starts.insert(0, Placed("OSM shelter", "osm_nearest", lat, lon, 0.0, 12.0))
    shift = _visible_start_shift(world)
    assert not world.scanned(0.0) and world.scanned(shift) and 14 <= shift <= 20  # within 25 m of the object


def test_a_scanned_start_stays(tmp_path):
    world = straight_world()
    lat, lon = FRAME.to_latlon(300.0, -8.0)
    world.starts.insert(0, Placed("OSM bus stop", "osm_ref", lat, lon, 0.0, 8.0))
    assert _visible_start_shift(world) == 0.0


def corner_world() -> World:
    """East from x = 0 to 300, then a right turn: south to y = -300. The start at x = 200, 100 m before the corner."""
    path = PathFrame([(0.0, 0.0), (300.0, 0.0), (300.0, -300.0)], start_s=200.0)
    panos = [Panorama(f"e{x}", *FRAME.to_latlon(float(x), 0.0), "2025-06", x - 200.0, 0.0, "© Google")
             for x in range(0, 301, 10)]
    panos += [Panorama(f"s{y}", *FRAME.to_latlon(300.0, -float(y)), "2025-06", 100.0 + y, 0.0, "© Google")
              for y in range(10, 301, 10)]
    lat, lon = FRAME.to_latlon(200.0, 0.0)
    return World(stop=Stop("f1", "Test", lat, lon), frame=FRAME, path=path, limits=(-150.0, 300.0),
                 starts=[Placed("GTFS", "gtfs", lat, lon, 0.0, 0.0)], hints=[], others=[], panoramas=panos)


def test_the_corners_of_the_path_are_found(tmp_path):
    s = make_session(tmp_path, corner_world())
    assert len(s.bends) == 1
    along, turn = s.bends[0]
    assert along == pytest.approx(100, abs=3) and turn == pytest.approx(90, abs=5)


def test_nothing_round_a_corner_is_seen(tmp_path):
    s = make_session(tmp_path, corner_world())
    s.begin()
    no_ring(s)
    s.sweep(at_m=70)
    states = {round(a): st for a, st in zip(s.cells, s.state, strict=True)}
    assert states[60] == "seen_close" and states[120] == "not_looked"  # round the corner: not even glimpsed


def test_a_sweep_facing_a_corner_makes_the_harness_look_round_it(tmp_path):
    s = make_session(tmp_path, corner_world())
    s.begin()
    assert "CORNERS NOT YET EXAMINED" not in s._state()
    s.ring_start_m = 100.0
    s.ring_balance_m = math.inf
    assert "CORNERS NOT YET EXAMINED" in s._state() and "+100 m (right turn 90°" in s._state()
    result = s.sweep(at_m=95)
    after, before = s.photos[-2:]
    assert len(result.images) == 3 and "CORNER +100 m" in result.text
    assert after.toward == "sweep_behind" and after.along == pytest.approx(106, abs=6)  # past it, looking back
    assert before.toward == "sweep_ahead" and before.along == pytest.approx(94, abs=6)
    states = {round(a): st for a, st in zip(s.cells, s.state, strict=True)}
    assert states[104] in ("seen_close", "glimpsed")  # just round the corner
    assert "CORNERS NOT YET EXAMINED" not in s._state()


# ---- the confirmer's checklist

def test_verdict_needs_a_stop_feature_and_no_lookalike():
    assert verdict({**NO, "shelter": "yes"}).evidence == "shelter_only"
    assert not verdict({**NO, "shelter": "yes", "letter_p": "yes"}).confirmed
    assert not verdict({**NO, "fermata_or_bus_text": "unsure"}).confirmed


def test_a_plate_alone_is_not_a_stop():
    # NVFP4, f8520, 0.11.1: a private-road sign with a "96" house-number plate at a dirt track was confirmed
    house_number = {**NO, "plate": "yes", "fermata_or_bus_text": "unsure", "cotral_logo": "unsure"}
    assert not verdict(house_number).confirmed and "plate alone" in verdict(house_number).reason
    assert verdict({**house_number, "fermata_or_bus_text": "yes"}).evidence == "other_stop_sign"


def test_the_cotral_logo_wins_over_a_road_sign_in_the_same_view():
    # NVFP4, f4156, 0.11.1: "A Cotral bus stop sign ... next to a bench", a parking P in the frame: rejected
    seen = {**NO, "fermata_or_bus_text": "yes", "cotral_logo": "yes", "same_design_as_reference": "yes", "letter_p": "yes"}
    assert verdict(seen).confirmed and verdict(seen).evidence == "cotral_sign"
    assert not verdict({**NO, "fermata_or_bus_text": "yes", "letter_p": "yes"}).confirmed  # FERMATA alone: no


def test_prohibition_discs_private_plates_and_narrow_tracks_are_look_alikes():
    for feature in ("prohibition_disc", "private_plate", "narrow_track"):
        assert not verdict({**NO, "fermata_or_bus_text": "yes", feature: "yes"}).confirmed


def test_a_sign_too_small_to_read_is_confirmed_by_its_design():
    far = {**NO, "same_design_as_reference": "yes", "fermata_or_bus_text": "unsure", "cotral_logo": "unsure"}
    assert verdict(far).confirmed and verdict(far).evidence == "cotral_sign_by_design"
    assert not verdict({**far, "letter_p": "yes"}).confirmed  # a look-alike still wins
    readable_other = {**far, "text_readable": "yes", "fermata_or_bus_text": "no", "cotral_logo": "no"}
    assert not verdict(readable_other).confirmed  # read, and not a Cotral sign
    # f4156, 0.11.1: "too far/obscured to read", yet text and logo answered "no": unreadable, so the design decides
    assert verdict({**far, "fermata_or_bus_text": "no", "cotral_logo": "no"}).confirmed


def test_parse_reads_the_last_json_object_and_checks_every_answer():
    body = ", ".join(f'"{k}": "{v}"' for k, v in NO.items())
    good = parse('thinking... {"x": 1} then {' + body + ', "plate_text": "F7824", "note": "a stop sign"}')
    assert good.plate_text == "F7824" and good.answers["plate"] == "no"
    with pytest.raises(ConfirmerError, match="cotral_logo"):
        parse('{"fermata_or_bus_text": "yes"}')


def test_row_of_places_heights_consistently_with_the_ground_range():
    camera = Camera((0.0, 0.0), 90.0, 110.0)
    assert camera.row_of((20.0, 0.0), 2.5) == pytest.approx(camera.height / 2)  # camera height: the horizon
    y = camera.row_of((12.0, 0.0), 0.0)  # the ground 12 m away
    assert camera.ground_range(y) == pytest.approx(12.0, rel=1e-6)
    assert camera.row_of((12.0, 0.0), 2.2) < y  # a sign panel above it is higher in the image


def test_captions_say_what_stretch_is_in_view_but_give_no_points(session):
    # f4156, 0.13.0: given ready-made points, the explorer zoomed on all 16 of them (cars, motorcycles, faces) and
    # never on the sign standing in plain view
    result = session.begin()
    caption = result.text.split("PHOTO 1")[1].split("PHOTO 2")[0]
    assert not re.search(r"\(\d+, \d+\)", caption)
    near, far = (float(v) for v in re.search(r"from ([+-]\d+) m \(\d+ m away\) to ([+-]\d+) m", caption).groups())
    assert near == pytest.approx(session.photos[0].along, abs=3) and far > 30  # from beside the camera, far ahead
    assert "clear from" in caption and "small from" in caption and "a speck from" in caption


def test_a_plate_matches_its_stop_id_however_it_is_written():
    # f2164, 0.14.0: read as "f.2164" and "N.f 2164", refused 28 times by a substring test
    for read in ("f2164", "f.2164", "N.f 2164", "N. f 2164", "F 2164"):
        assert plate_matches(read, "f2164")
    for read in ("N.f 11164", "21640", "", "f 2165"):
        assert not plate_matches(read, "f2164")
    assert plate_matches("f 77", "f00077")


def test_a_zoom_must_name_the_stop_like_thing_it_is_aimed_at(session):
    # f306, 0.15.0: 26 zooms on a grid of guessed points (tree tops, sky, hedges) while the sign's pole was in view
    for good in ("dark panel on a thin pole by the gate", "back of a sign", "shelter roof behind the van",
                 "people waiting at the kerb", "BUS road marking", "blue plates on a post"):
        assert names_a_stop_like_thing(good), good
    for bad in ("trees", "green bushes and hedge", "the sky", "check the area", "possible", "", "foliage near +40 m"):
        assert not names_a_stop_like_thing(bad), bad
    session.begin()
    with pytest.raises(ToolError, match="names nothing stop-like"):
        session.zoom(1, 500, 500, 10, what="green bushes")
    assert len(session.photos) == 2  # refused before any image
    result = session.zoom(1, 500, 500, 10, what="dark panel on a pole")
    assert "on 'dark panel on a pole'" in result.text


def test_a_sweep_looks_at_its_spot_from_before_it_away_from_the_start(session):
    session.begin()
    session.sweep(at_m=-40)
    behind = session.photos[-1]
    assert behind.toward == "sweep_behind" and behind.heading == pytest.approx(90 + 130)
    assert behind.along == pytest.approx(-25, abs=6)
    session.sweep(at_m=45)
    ahead = session.photos[-1]
    assert ahead.toward == "sweep_ahead" and ahead.along == pytest.approx(30, abs=6)
    assert session._camera(ahead).column_of(session.world.path.sidewalk(45)) is not None


def test_sweeps_aim_inside_a_ring_that_widens_every_two_sweeps(tmp_path):
    s = scanning_session(tmp_path, FakeScanner())
    s.begin()
    assert "SEARCH RING: sweeps aim from -50 m to +50 m" in s._state()
    with pytest.raises(ToolError, match="outside the search ring.*from -50 m to \\+50 m.*next to 75 m after 2 more"):
        s.sweep(at_m=80)
    assert len(s.photos) == 2
    s.sweep(at_m=40)
    s.sweep(at_m=-40)
    assert s.ring_m == 75
    s.sweep(at_m=70)
    assert s.photos[-1].along == pytest.approx(55, abs=6)


def test_the_ring_widens_faster_the_wider_it_is(tmp_path):
    s = make_session(tmp_path)
    rings = []
    for aimed in range(0, 18, 2):
        s.aimed = aimed
        rings.append(round(s.ring_m))
    assert rings == [50, 75, 100, 130, 169, 220, 286, 371, 483]


def test_the_ring_stops_widening_at_600_m(tmp_path):
    s = make_session(tmp_path)
    s.aimed = 40
    assert s.ring_m == 600
    assert "at its widest, 600 m along the path" in s._ring_text()


def long_world() -> World:
    path = PathFrame([(0.0, 0.0), (2000.0, 0.0)], start_s=1000.0)
    panos = [Panorama(f"p{x}", *FRAME.to_latlon(float(x), 0.0), "2025-06", x - 1000.0, 0.0, "© Google")
             for x in range(0, 2001, 10)]
    lat, lon = FRAME.to_latlon(1000.0, 0.0)
    return World(stop=Stop("f1", "Test", lat, lon), frame=FRAME, path=path, limits=(-600.0, 600.0),
                 starts=[Placed("GTFS", "gtfs", lat, lon, 0.0, 0.0)], hints=[], others=[], panoramas=panos)


def test_viewpoints_reach_100_m_past_the_600_m_search_and_no_further(tmp_path):
    s = make_session(tmp_path, long_world())
    assert s.world.reach == (-700.0, 700.0)
    assert s._nearest_pano(680.0, None).pano_id == "p1680"
    with pytest.raises(ToolError, match="too far from the start: the stop is within 600 m of it along the bus's path"):
        s._nearest_pano(720.0, None)
    with pytest.raises(ToolError, match="too far from the start"):
        s.find_other_scans(-750.0)
    with pytest.raises(ToolError, match="outside the search limits"):
        s.sweep(at_m=650.0)


def test_an_opening_widens_its_own_side_without_compounding_the_ring(tmp_path):
    s = make_session(tmp_path)
    s.ring_floor_m[1] = 293.0
    s.ring_balance_m = math.inf
    s.aimed = 4
    assert s.ring_m == 100 and s.ring_side(1) == 293 and s.ring_side(-1) == 100


def test_one_side_reaches_no_further_than_50_m_beyond_the_other(tmp_path):
    s = scanning_session(tmp_path, FakeScanner())
    s.begin()
    s.aimed = 8
    assert s.ring_m == 169
    reach_behind = s._reach(-1)
    with pytest.raises(ToolError, match="outside the search ring.*One side reaches at most 50 m"):
        s.sweep(at_m=reach_behind + 80)
    s.sweep(at_m=-(reach_behind + 30))
    assert s._reach(-1) > reach_behind
    s.sweep(at_m=reach_behind + 60)


def test_an_opening_at_a_far_estimate_does_not_count_toward_the_balance(tmp_path):
    s = scanning_session(tmp_path, FakeScanner())
    s.__init__(misplaced_osm_world(), s.run_dir, s.image_cache, s.metadata, s.fetch_image, s.confirmer,
               s.tile_source, scanner=s.scanner)
    s.begin()
    assert state_at(s, 100) == "seen_close"
    assert s._reach(1) < 40
    s.aimed = 8
    assert s.ring_side(-1) < 90


def test_balance_gives_way_when_the_other_side_has_nothing_left(tmp_path):
    s = scanning_session(tmp_path, FakeScanner())
    s.begin()
    s.aimed = 8
    with pytest.raises(ToolError, match="outside the search ring. Sweep from"):
        s.sweep(at_m=120)
    real = s._sweep_options
    s._sweep_options = lambda a, f, scan: ([], None) if a < 0 else real(a, f, scan)
    s.sweep(at_m=120)
    assert s.photos[-1].along == pytest.approx(105, abs=6)


def test_a_confirmed_candidate_left_of_the_path_is_not_submitted(session):
    session.candidates.append(Candidate(1, "sign", [], 0.0, 0.0, 10.0, -15.0, status="confirmed"))
    with pytest.raises(ToolError, match="15 m left of the path"):
        session.submit_found(1)
    assert session.outcome is None


def far_candidate(session, turn: float) -> Candidate:
    session.begin()
    photo = session.photos[0]
    bearing = session._travel_bearing(photo.along) + turn
    c = Candidate(1, "sign", [(1, bearing, 0.0)], 0.0, 0.0, 10.0, -0.01, status="confirmed", basis="ground_range")
    session.candidates.append(c)
    return c


def test_a_confirmed_candidate_of_unknown_side_is_not_submitted(session):
    far_candidate(session, 3.0)
    with pytest.raises(ToolError, match="which side of the road.*sweep at about"):
        session.submit_found(1)
    assert session.exhausted() is None or "budget" in session.exhausted()
    session.finish("turn cap")
    assert session.outcome == {"status": "not_found", "reason": "turn cap"}


def test_a_far_sign_left_of_the_road_is_the_other_side(session):
    c = far_candidate(session, -3.0)
    with pytest.raises(ToolError, match="passes left of the road"):
        session.submit_found(1)
    assert "left of the road" in session._state() and "side unknown" not in session._describe(c)


def test_an_unsubmittable_candidate_does_not_hold_the_search_open(session):
    far_candidate(session, -3.0)
    session.confirmer = object()
    session.confirms = 10 ** 6
    assert session.exhausted() is not None


def test_a_plate_with_this_stops_id_settles_an_unknown_side(session):
    session.begin()
    session.candidates.append(Candidate(1, "sign", [(1, 0.0, 0.0)], *FRAME.to_latlon(320.0, -6.0), 20.0, -0.01,
                                        status="confirmed", basis="ground_range",
                                        plate_text=session.world.stop.stop_id))
    session.submit_found(1)
    assert session.outcome["status"] == "found"


def test_an_osm_start_has_a_tighter_ring(tmp_path):
    s = make_session(tmp_path, osm_start_world())
    s.begin()
    assert s.ring_m == 25
    with pytest.raises(ToolError, match="from -25 m to \\+25 m"):
        s.sweep(at_m=60)
    assert make_session(tmp_path / "g").ring_m == 50


def test_the_ring_opens_when_nothing_inside_it_is_left_to_see(tmp_path):
    s = scanning_session(tmp_path, FakeScanner())
    s.begin()
    real = s._sweep_options
    s._sweep_options = lambda a, f, scan: ([], None) if abs(a) <= s.ring_m else real(a, f, scan)
    s.sweep(at_m=120)
    assert s.photos[-1].along == pytest.approx(105, abs=6)


# ---- the aerial map and the stops already found

def solid_tile(z, x, y):
    import io
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (256, 256), (60, 120, 60)).save(buf, format="JPEG")
    return buf.getvalue()


def test_the_map_is_shown_at_begin(tmp_path):
    from PIL import Image
    from cotral_maintenance.explorer.aerial import SIZE, draw_aerial
    world = straight_world()
    out = draw_aerial(world, tmp_path / "aerial.jpg", solid_tile)
    assert Image.open(out).size == (SIZE, SIZE // 2)
    s = Session(world, tmp_path / "run", tmp_path / "cache", FakeMetadata(), lambda *a: b"jpeg", FakeConfirmer(),
                aerial=out)
    result = s.begin()
    assert result.images[0] == out and len(result.images) == 3 and "MAP (street map" in result.text
    assert s.record()["aerial"] is True


def test_a_stop_already_found_is_placed_and_its_sign_is_never_submitted(session):
    from cotral_maintenance.explorer.aerial import place_found
    spot_and_confirm(session, fermata_or_bus_text="yes")
    c = session.candidates[0]
    far = FRAME.to_latlon(1500.0, 1500.0)
    session.world.found = place_found(session.world, [("f9", "Found stop", c.lat, c.lon), ("f8", "Far", *far),
                                                      ("f1", "this stop", c.lat, c.lon)])
    assert [o.ref for o in session.world.found] == ["f9"]
    with pytest.raises(ToolError, match="confirmed sign of f9"):
        session.submit_found(1)
    assert "already FOUND" in session._briefing()


def test_a_found_partner_across_the_road_is_a_hint(session):
    from cotral_maintenance.explorer.aerial import place_found
    across = FRAME.to_latlon(260.0, 9.0)  # -40 m, left of the eastbound path
    session.world.found = place_found(session.world, [("f2", "Test stop", *across), ("f3", "Other name", *across)])
    assert [o.kind for o in session.world.found] == ["found_partner", "found"]
    session.prior = session._prior()
    text = session._briefing()
    assert "PARTNER STOP FOUND: f2" in text and "f3" not in text.split("PARTNER")[1].split("\n")[0]
    near = max(range(len(session.cells)), key=lambda i: session.prior[i])
    assert session.cells[near] == pytest.approx(-40, abs=6)  # the likeliest cell is across from the partner


class ScanTiles(FakeTiles):
    def tiles(self, pano_id, heading, pitch, fov, width, height):
        return {(pano_id, round(heading), i) for i in range(5)}

    def render(self, pano_id, heading, pitch, fov, width, height):
        import io

        from PIL import Image
        self.rendered.append((pano_id, heading, pitch, fov, width, height))
        buffer = io.BytesIO()
        Image.new("RGB", (width, height), "grey").save(buffer, format="JPEG")
        return buffer.getvalue()


class FakeScanner:

    def __init__(self, hits=None, cover_photos=()):
        self.hits = hits or {}
        self.cover_photos = cover_photos
        self.seen = []

    def __call__(self, piece):
        from PIL import Image
        self.seen.append((piece.name, Image.open(piece).size))
        covered = int(piece.name.split("_")[0]) in self.cover_photos
        hit = self.hits.get(len(self.seen), [])
        return ScanReply(hit if isinstance(hit, list) else [hit], [(0.0, 1000.0)] if covered else [])


def scanning_session(tmp_path, scanner, confirmer=None) -> Session:
    s = make_session(tmp_path, confirmer=confirmer)
    s.tile_source = ScanTiles()
    s.scanner = scanner
    return s


def test_every_wide_photo_is_scanned_in_pieces_and_a_miss_says_so(tmp_path):
    scanner = FakeScanner()
    s = scanning_session(tmp_path, scanner)
    result = s.begin()
    assert len(s.scans) == 2 and [scan["photo"] for scan in s.scans] == [1, 2]
    assert all(w <= 1000 for _, (w, _) in scanner.seen) and len(scanner.seen) == sum(len(x["pieces"]) for x in s.scans)
    assert result.text.count("no stop sign found") == 2 and "does not clear it" in result.text
    assert len(s.photos) == 2


def test_a_scan_hit_becomes_a_zoom_judged_by_the_confirmer(tmp_path):
    scanner = FakeScanner({1: (500.0, 500.0)})
    s = scanning_session(tmp_path, scanner, FakeConfirmer(fermata_or_bus_text="yes", cotral_logo="yes"))
    result = s.begin()
    zoom = s.photos[2]
    hit_bearing = s.scans[0]["pieces"][0]["hits"][0][0]
    assert zoom.toward == "zoom" and zoom.parent == 1 and s.scans[0]["zooms"] == [3]
    assert abs(angle_diff(zoom.heading, hit_bearing)) <= 1.5
    assert "possible stop sign" in result.text and s.candidates[0].status == "confirmed"
    assert s._file(zoom) in result.images


def test_a_confirmed_cotral_sign_stops_the_harness_looking_further_in_that_call(tmp_path):
    s = scanning_session(tmp_path, FakeScanner({1: [(700.0, 500.0, 0.8), (900.0, 500.0, 0.8)]}),
                         FakeConfirmer(fermata_or_bus_text="yes", cotral_logo="yes"))
    result = s.begin()
    assert [scan["photo"] for scan in s.scans] == [1] and s.scans[0]["zooms"] == [3] and len(s.photos) == 3
    assert "STOPPED LOOKING: candidate 1" in result.text and "submit_found(1)" in result.text
    s.sweep(at_m=-40)
    assert [scan["photo"] for scan in s.scans] == [1, 4]


def test_a_spot_confirmed_from_two_close_views_is_not_zoomed_on_again(tmp_path):
    s = scanning_session(tmp_path, FakeScanner({1: [(700.0, 500.0, 0.8), (900.0, 500.0, 0.8)]}),
                         FakeConfirmer(same_design_as_reference="yes"))
    s.begin()
    c = s.candidates[0]
    x, y = s.world.frame.to_xy(c.lat, c.lon)
    origin = s._camera(s.photos[0]).position
    bearing = compass(x - origin[0], y - origin[1])
    s.candidates = [c]
    assert s._confirmed_spot(origin, bearing) == []
    c.views = c.views * 2
    assert c in s._confirmed_spot(origin, bearing)
    assert s._confirmed_spot(origin, (bearing + 90) % 360) == []


def test_a_confirmed_candidate_gets_one_look_from(session):
    spot_and_confirm(session, fermata_or_bus_text="yes", cotral_logo="yes")
    session.look_from(1)
    with pytest.raises(ToolError, match="one look_from"):
        session.look_from(1)


def test_a_look_at_a_refused_candidate_is_not_its_triangulation(session):
    spot_and_confirm(session, fermata_or_bus_text="yes", cotral_logo="yes")
    session.candidates[0].offset = -5.0
    session.look_from(1)
    assert session.triangulated is None


def test_a_sign_confirmed_only_by_its_design_does_not_stop_the_harness(tmp_path):
    s = scanning_session(tmp_path, FakeScanner({1: [(700.0, 500.0, 0.8), (900.0, 500.0, 0.8)]}),
                         FakeConfirmer(same_design_as_reference="yes"))
    result = s.begin()
    assert len(s.scans) == 2 and len(s.scans[0]["zooms"]) == 2 and "STOPPED LOOKING" not in result.text


def test_the_state_says_whose_plate_a_candidate_shows(session):
    spot_and_confirm(session, fermata_or_bus_text="yes", cotral_logo="yes")
    session.candidates[0].plate_text = "N.f1"
    assert "[confirmed, plate 'N.f1' = THIS stop]" in session._state()


def test_a_scan_hit_that_does_not_look_like_a_bus_stop_is_only_noted(tmp_path):
    scanner = FakeScanner({1: [(300.0, 500.0, 0.1), (700.0, 500.0, 0.8)]})
    confirmer = FakeConfirmer()
    s = scanning_session(tmp_path, scanner, confirmer)
    result = s.begin()
    assert s.scans[0]["zooms"] == [3] and len(confirmer.seen) == 1
    assert abs(angle_diff(s.photos[2].heading, s.scans[0]["pieces"][0]["hits"][1][0])) <= 1.5
    assert "do not look like a bus stop sign, not zoomed on: at (" in result.text and len(s.scans[0]["unlike"]) == 1


def test_signs_left_of_the_road_are_not_zoomed(tmp_path):
    s = scanning_session(tmp_path, FakeScanner({1: [(100.0, 500.0), (900.0, 500.0)]}))
    s.begin()
    across, ours = s.scans[0]["pieces"][0]["hits"]
    assert s._ray_side(s.photos[0], across[0]) == -1
    (only,) = (s._photo(i) for i in s.scans[0]["zooms"])
    assert abs(angle_diff(only.heading, ours[0])) <= 1.5


def test_a_sign_left_of_the_road_is_kept_for_the_other_directions_stops(tmp_path):
    s = scanning_session(tmp_path, FakeScanner({1: [(100.0, 500.0), (900.0, 500.0)]}))
    s.begin()
    (seen,) = s.record()["sightings"]
    along, offset, _ = s.world.path.locate(s.world.frame.to_xy(seen["lat"], seen["lon"]))
    assert seen["source"] == "scan" and seen["photo"] == 1 and offset == pytest.approx(-6.0, abs=0.5) and along > 0


def test_a_confirmed_sign_not_submitted_is_kept_and_the_submitted_one_is_not(session):
    spot_and_confirm(session, fermata_or_bus_text="yes", cotral_logo="yes")
    assert [x["source"] for x in session.record()["sightings"]] == ["confirmed"]
    session.submit_found(1)
    assert session.record()["sightings"] == []


def test_signs_seen_from_other_searches_on_our_side_open_the_search(tmp_path):
    from cotral_maintenance.explorer.aerial import place_sightings
    world = straight_world([Placed("f5 Other", "stop", *FRAME.to_latlon(250.0, -9.0), -50.0, 9.0, "f5")])
    ours = dict(zip(("lat", "lon"), FRAME.to_latlon(150.0, -6.0)))
    world.sightings = place_sightings(world, [
        ("f2", {"source": "scan", "plate": "", **ours}),
        ("f3", {"source": "confirmed", "plate": "", **dict(zip(("lat", "lon"), FRAME.to_latlon(420.0, -6.0)))}),
        ("f4", {"source": "confirmed", "plate": "", **dict(zip(("lat", "lon"), FRAME.to_latlon(200.0, 6.0)))}),
        ("f5", {"source": "confirmed", "plate": "N. f5", **dict(zip(("lat", "lon"), FRAME.to_latlon(240.0, -6.0)))}),
        ("f1", {"source": "confirmed", "plate": "", **ours})])
    s = make_session(tmp_path, world=world)
    assert [(round(a), label.split(" during")[0]) for a, label, _ in s._anchors()] == [
        (120, "a Cotral sign confirmed across the road"),
        (-150, "a possible stop sign spotted by the scanner across the road")]
    s.prior = s._prior()
    assert s.cells[max(range(len(s.cells)), key=lambda i: s.prior[i])] == pytest.approx(120, abs=6)
    assert "SIGNS SEEN FROM OTHER STOPS' SEARCHES" in s._briefing() and "f4" not in s._briefing()


def test_scan_tiles_are_capped(tmp_path, monkeypatch):
    from cotral_maintenance.explorer import session as module
    monkeypatch.setattr(module, "MAX_SCAN_TILES", 7)
    s = scanning_session(tmp_path, FakeScanner())
    result = s.begin()
    assert len(s.scans) == 1 and "scan tiles are used up" in result.text and len(s.scan_tiles) == 5


def test_a_zoom_that_describes_a_search_is_refused(session):
    session.begin()
    for bad in ("checking the right-hand sidewalk area for any pole or sign",
                "looking for a sign or panel on the right side near the fence",
                "structure at right edge of photo 1, possibly a shelter or sign near the kerb"):
        with pytest.raises(ToolError, match="describes a search"):
            session.zoom(1, 500, 500, 10, what=bad)
    assert len(session.photos) == 2
    session.zoom(1, 500, 500, 10, what="dark panel on a thin pole by the roadside, possible bus stop sign")
    assert len(session.photos) == 3


class PlateConfirmer(FakeConfirmer):
    def __init__(self, plate, **answers):
        super().__init__(**answers)
        self.plate = plate

    def __call__(self, photo):
        checklist = super().__call__(photo)
        checklist.plate_text = self.plate
        return checklist


def test_a_misread_plate_is_said_to_be_a_misreading(session):
    session.confirmer = PlateConfirmer("N.f 9", fermata_or_bus_text="yes", cotral_logo="yes")
    session.begin()
    session.sweep(at_m=40)
    result = session.zoom(session.photos[-1].index, *at(session, session.photos[-1].index, 520, 330))
    assert "not clearly the id of this stop or of any stop near here" in result.text
    assert "1 digit from this stop's id f1" in result.text


def test_a_plate_with_this_stops_id_or_a_neighbours_is_named(tmp_path):
    lat, lon = FRAME.to_latlon(290.0, -10.0)
    s = make_session(tmp_path, straight_world([Placed("f4 Other", "stop", lat, lon, -10.0, -10.0, "f4")]),
                     PlateConfirmer("f 1", fermata_or_bus_text="yes", cotral_logo="yes"))
    s.begin()
    s.sweep(at_m=40)
    assert "reads this stop's id, f1" in s.zoom(s.photos[-1].index, 500, 500).text
    s.confirmer.plate = "N.f 4"
    assert "reads f4 Other's id exactly" in s.zoom(s.photos[-1].index, 400, 500).text


def test_a_scan_reply_carries_the_sign_and_what_stands_in_front():
    from cotral_maintenance.explorer.llm import parse_scan
    assert parse_scan('{"sign": false, "cover": [[100, 300], [700, 650]]}') == ScanReply([], [(100.0, 300.0), (650.0, 700.0)])
    assert parse_scan('{"sign": false, "cover": 1}') == parse_scan('{"sign": false, "cover": true}') == ScanReply()
    assert parse_scan('{"sign": false, "cover": [100, 300]}').cover == [(100.0, 300.0)]
    assert parse_scan('{"sign": false, "cover": [{"x_from": 10, "x_to": 20}]}').cover == [(10.0, 20.0)]
    assert parse_scan('{"sign": false, "cover": [[100, 300, "tree"], ["5", "9"]]}').cover == [(100.0, 300.0), (5.0, 9.0)]
    assert parse_scan('```json\n{"sign": false}\n```\nNote: {"maybe": 1}') == ScanReply()
    assert parse_scan('```json\n{"sign": true, "x": 400, "y": 1200, "cover": []}\n```') == ScanReply([(400.0, 1000.0, 1.0)], [])
    assert parse_scan('{"sign": false}') == ScanReply([], [])
    assert parse_scan('{"sign": false, "cover": [[1, "a"], 5]}') == ScanReply([], [])
    assert parse_scan('{"sign": true}') is None and parse_scan("no") is None
    assert parse_scan('{"sign": true, "x": 1, "y": 2, "signs": null}') == ScanReply([(1.0, 2.0, 1.0)], [])
    assert parse_scan('{"sign": false, "signs": null}') == ScanReply()
    assert parse_scan('{"signs": [{"x": 3}, [400, 300], {"x": 5, "y": 6}], "cover": [[1, 2]]}') == ScanReply(
        [(400.0, 300.0, 1.0), (5.0, 6.0, 1.0)], [(1.0, 2.0)])
    assert parse_scan('{"signs": [{"x": 3}]}') is None
    assert parse_scan('{"signs": [{"x": 57, "y": 339}, {"x": 345, "y": 330}], "cover": [[68, 355]]}') == \
        ScanReply([(57.0, 339.0, 1.0), (345.0, 330.0, 1.0)], [(68.0, 355.0)])
    assert parse_scan('{"signs": [], "cover": []}') == ScanReply()
    assert parse_scan('{"signs": [{"x": 5}]}') is None and parse_scan('{"signs": [3]}') is None
    assert parse_scan('{"signs": [{"x": 5, "y": 6, "score": 0.2}, [7, 8, "0.9"], {"x": 1, "y": 1, "score": 4}]}') == \
        ScanReply([(5.0, 6.0, 0.2), (7.0, 8.0, 0.9), (1.0, 1.0, 1.0)], [])


def osm_start_world():
    world = straight_world()
    s = world.starts[0]
    world.starts = [Placed("OSM bus stop", "osm_ref", s.lat, s.lon, s.along, s.offset)]
    return world


def test_the_briefing_gives_the_measured_odds_of_the_start(tmp_path):
    s = make_session(tmp_path, osm_start_world())
    assert "Of 504 checked stops with a start like this one, 55% within 10 m, 74% within 25 m" in s.begin().text


def test_the_scan_covers_a_sign_a_little_left_of_the_route_line(tmp_path):
    s = scanning_session(tmp_path, FakeScanner())
    s.begin()
    before = s.photos[0]
    camera = s._camera(before)
    x0, _, x1, _ = s._scan_box(camera, before.along)
    sign = s.world.path.point(before.along + 30, -2.0)
    assert x0 <= camera.column_of(sign) <= x1


def test_without_scan_tiles_the_same_sweep_is_not_taken_again(tmp_path, monkeypatch):
    from cotral_maintenance.explorer import session as module
    monkeypatch.setattr(module, "MAX_SCAN_TILES", 10)
    s = scanning_session(tmp_path, FakeScanner())
    s.begin()
    s.sweep(at_m=40)
    s.sweep(at_m=40)
    assert [p.toward for p in s.photos[2:]] == ["sweep_ahead", "sweep_behind"]
    with pytest.raises(ToolError, match="nothing new"):
        s.sweep(at_m=40)
    assert len(s.photos) == 4


class FailingScanner(FakeScanner):
    def __call__(self, piece):
        super().__call__(piece)
        return None


def test_a_scan_without_answers_gives_no_close_credit(tmp_path):
    s = scanning_session(tmp_path, FailingScanner())
    result = s.begin()
    assert "no answer on" in result.text and all(p.strip is None for p in s.photos[:2])
    before = s.photos[0]
    assert state_at(s, before.along + 25) != "seen_close"


def test_an_osm_ring_already_seen_close_lets_the_search_out(tmp_path):
    s = scanning_session(tmp_path, FakeScanner())
    s.__init__(osm_start_world(), s.run_dir, s.image_cache, s.metadata, s.fetch_image, s.confirmer, s.tile_source,
               scanner=s.scanner)
    s.begin()
    s.sweep(at_m=-25)
    s.sweep(at_m=25)
    s.ring_start_m = 0.0
    inside = [st for a, st in zip(s.cells, s.state, strict=True) if abs(a) <= s.ring_m]
    assert all(st == "seen_close" for st in inside)
    s.sweep(at_m=s.ring_m + 40)


def misplaced_osm_world(partner=True):
    world = straight_world()
    gtfs = world.starts[0]
    lat, lon = FRAME.to_latlon(300.0, -4.0)
    world.starts = [Placed("OSM bus stop", "osm_ref", lat, lon, 0.0, 4.0),
                    Placed("GTFS", "gtfs", *FRAME.to_latlon(400.0, -5.0), 100.0, 5.0)]
    if partner:
        world.others = [Placed("f2 Test stop", "stop", *FRAME.to_latlon(426.0, 9.0), 126.0, -9.0, "f2")]
    return world


def test_openings_also_sweep_the_other_likely_positions(tmp_path):
    s = scanning_session(tmp_path, FakeScanner())
    s.__init__(misplaced_osm_world(), s.run_dir, s.image_cache, s.metadata, s.fetch_image, s.confirmer,
               s.tile_source, scanner=s.scanner)
    result = s.begin()
    alongs = [p.along for p in s.photos if p.toward.startswith("opening")]
    assert alongs[:2] == [0, 0] and 80 <= alongs[2] <= 90 and 105 <= alongs[3] <= 115
    assert "aimed at +100 m: GTFS" in result.text and "across the road from f2 Test stop" in result.text
    assert state_at(s, 100) == "seen_close" and state_at(s, 119) == "seen_close"
    assert s.ring_side(1) >= 141 and s.ring_m == 25
    s.sweep(at_m=135)


def test_a_likely_position_already_seen_close_gets_no_opening_of_its_own(tmp_path):
    s = scanning_session(tmp_path, FakeScanner())
    world = misplaced_osm_world(partner=False)
    world.starts[1] = Placed("GTFS", "gtfs", *FRAME.to_latlon(320.0, -5.0), 20.0, 5.0)
    s.__init__(world, s.run_dir, s.image_cache, s.metadata, s.fetch_image, s.confirmer, s.tile_source,
               scanner=s.scanner)
    s.begin()
    assert s.explore_used == 2


def test_at_most_five_opening_photos(tmp_path):
    s = scanning_session(tmp_path, FakeScanner())
    world = misplaced_osm_world()
    world.others += [Placed("f3 Test stop", "stop", *FRAME.to_latlon(150.0, 9.0), -150.0, -9.0, "f3"),
                     Placed("f4 Test stop", "stop", *FRAME.to_latlon(220.0, 9.0), -80.0, -9.0, "f4")]
    s.__init__(world, s.run_dir, s.image_cache, s.metadata, s.fetch_image, s.confirmer, s.tile_source,
               scanner=s.scanner)
    s.begin()
    assert s.explore_used == 5


def test_the_other_directions_osm_node_gets_an_opening_and_close_spots_share_one(tmp_path):
    s = scanning_session(tmp_path, FakeScanner())
    world = misplaced_osm_world()
    world.hints = [Placed("OSM bus stop 'Test stop'", "bus_stop", *FRAME.to_latlon(360.0, 6.0), 60.0, -6.0, "f2"),
                   Placed("OSM bus stop 'Test stop'", "bus_stop", *FRAME.to_latlon(430.0, 6.0), 130.0, -6.0, "f2")]
    s.__init__(world, s.run_dir, s.image_cache, s.metadata, s.fetch_image, s.confirmer, s.tile_source,
               scanner=s.scanner)
    anchors = [round(a) for a, *_ in s._anchors()]
    assert anchors == [100, 60, 130]
    result = s.begin()
    assert "in OpenStreetMap" in result.text and s.explore_used == 5


def test_a_same_name_stop_on_the_right_is_not_a_partner_and_gtfs_does_not_widen_the_ring(tmp_path):
    s = scanning_session(tmp_path, FakeScanner())
    world = misplaced_osm_world(partner=False)
    world.others = [Placed("f2 Test stop", "stop", *FRAME.to_latlon(426.0, -9.0), 126.0, 9.0, "f2")]
    s.__init__(world, s.run_dir, s.image_cache, s.metadata, s.fetch_image, s.confirmer, s.tile_source,
               scanner=s.scanner)
    assert [round(a) for a, *_ in s._anchors()] == [100]
    s.begin()
    assert s.ring_start_m == 25.0


def test_a_found_partner_replaces_its_osm_and_timetable_openings(tmp_path):
    from cotral_maintenance.explorer.aerial import place_found
    s = scanning_session(tmp_path, FakeScanner())
    world = misplaced_osm_world()
    world.hints = [Placed("OSM bus stop 'Test stop'", "bus_stop", *FRAME.to_latlon(360.0, 6.0), 60.0, -6.0, "f2")]
    s.__init__(world, s.run_dir, s.image_cache, s.metadata, s.fetch_image, s.confirmer, s.tile_source,
               scanner=s.scanner)
    s.world.found = place_found(s.world, [("f2", "Test stop", *FRAME.to_latlon(420.0, 9.0))])
    anchors = s._anchors()
    assert [round(a) for a, *_ in anchors] == [100, 120]
    assert "(found)" in anchors[1][1]


def test_evidence_from_other_searches_comes_first_then_the_start_and_the_guesses(tmp_path):
    from cotral_maintenance.explorer.aerial import place_found
    s = scanning_session(tmp_path, FakeScanner())
    world = misplaced_osm_world()
    world.hints = [Placed("OSM bus stop 'Test stop'", "bus_stop", *FRAME.to_latlon(360.0, 6.0), 60.0, -6.0, "f2")]
    s.__init__(world, s.run_dir, s.image_cache, s.metadata, s.fetch_image, s.confirmer, s.tile_source,
               scanner=s.scanner)
    s.world.found = place_found(s.world, [("f2", "Test stop", *FRAME.to_latlon(420.0, 9.0))])
    result = s.begin()
    captions = [line for line in result.text.split("\n") if line.startswith("PHOTO")]
    assert "aimed at +120 m: across the road from f2" in captions[0]
    assert "from the start" in captions[1] and "aimed at +100 m: GTFS" in result.text
    assert s.explore_used == 4


def test_a_stop_like_osm_object_on_this_side_gets_an_opening_unless_it_is_another_stops(tmp_path):
    s = scanning_session(tmp_path, FakeScanner())
    world = misplaced_osm_world(partner=False)
    world.hints = [Placed("OSM bus stop", "bus_stop", *FRAME.to_latlon(360.0, -6.0), 60.0, 6.0),
                   Placed("OSM bus stop", "bus_stop", *FRAME.to_latlon(440.0, -6.0), 140.0, 6.0, "f9")]
    world.others = [Placed("f9 Other stop", "stop", *FRAME.to_latlon(440.0, -9.0), 140.0, 9.0, "f9")]
    s.__init__(world, s.run_dir, s.image_cache, s.metadata, s.fetch_image, s.confirmer, s.tile_source,
               scanner=s.scanner)
    assert [round(a) for a, *_ in s._anchors()] == [100, 60]
    assert "in OpenStreetMap on this side" in s.begin().text


def test_without_evidence_the_openings_fall_back_to_the_start_and_the_guesses(tmp_path):
    s = scanning_session(tmp_path, FakeScanner())
    s.__init__(misplaced_osm_world(), s.run_dir, s.image_cache, s.metadata, s.fetch_image, s.confirmer,
               s.tile_source, scanner=s.scanner)
    result = s.begin()
    assert "from the start, AHEAD-RIGHT" in result.text and "aimed at +100 m: GTFS" in result.text


def test_a_confirmed_candidate_left_unsubmitted_is_submitted_when_the_search_ends(session):
    spot_and_confirm(session, fermata_or_bus_text="yes", cotral_logo="yes")
    assert session.candidates[0].status == "confirmed" and session.outcome is None
    session.finish("turn cap")
    assert session.outcome["status"] == "found" and session.outcome["candidate"] == 1
    assert session.outcome["submitted_by"] == "the harness (turn cap)"


def test_a_confirmed_candidate_is_submitted_after_the_call_cap(session):
    spot_and_confirm(session, fermata_or_bus_text="yes", cotral_logo="yes")
    session.calls = MAX_CALLS
    with pytest.raises(ToolError, match="call cap"):
        session.note("x")
    session.finish("the explorer ended: outcome")
    assert session.outcome["status"] == "found" and session.outcome["submitted_by"] == "the harness (call cap)"
    assert session.events[-1]["tool"] == "harness_submit"


def test_a_failed_harness_submit_ends_not_found_instead_of_crashing(session):
    spot_and_confirm(session, fermata_or_bus_text="yes", cotral_logo="yes")

    def down(*_):
        raise ConnectionError("timeout")
    session.fetch_image = down
    session.image_cache = session.run_dir / "empty_cache"
    session.finish("turn cap")
    assert session.outcome["status"] == "not_found" and "could not submit candidate 1" in session.outcome["reason"]


def test_the_harness_does_not_submit_a_candidate_left_of_the_path(session):
    spot_and_confirm(session, fermata_or_bus_text="yes", cotral_logo="yes")
    session.candidates[0].offset = -9.0
    session.finish("turn cap")
    assert session.outcome == {"status": "not_found", "reason": "turn cap"}


def test_without_a_confirmed_candidate_the_end_is_not_found(session):
    spot_and_confirm(session)
    session.finish("turn cap")
    assert session.outcome == {"status": "not_found", "reason": "turn cap"}


def test_found_scans_open_an_unscanned_stretch(tmp_path, monkeypatch):
    world = straight_world()
    full = list(world.panoramas)
    world.panoramas = [p for p in full if not 80 <= p.along <= 160]
    s = make_session(tmp_path, world)
    assert state_at(s, 120) == "unscanned"
    monkeypatch.setattr("cotral_maintenance.explorer.session.find_panoramas", lambda *a, **k: full)
    s.find_other_scans(at_m=120)
    assert state_at(s, 120) == "not_looked"


def no_ring(s):
    s.ring_start_m = math.inf
    s.ring_balance_m = math.inf


def photo_message(*indices):
    parts = [{"type": "text", "text": "result"}]
    for i in indices:
        parts += [{"type": "text", "text": f"PHOTO {i}:"}, {"type": "image_url", "image_url": {"url": f"p{i}"}}]
    return {"role": "tool", "content": parts}


def images_of(messages):
    return [p["image_url"]["url"] for m in messages if isinstance(m["content"], list)
            for p in m["content"] if p.get("type") == "image_url"]


def test_every_sweep_comes_back_with_the_coverage_map(session):
    from cotral_maintenance.explorer.session import ToolResult

    def draw(s, out):
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"png")
        return out

    result = session.coverage(ToolResult("swept"), draw)
    assert result.text.startswith("swept\n\nCOVERAGE MAP") and result.images[0].parent.name == "maps"
    assert session.events[-1]["tool"] == "coverage_map"
    assert session.coverage(ToolResult("over", done=True), draw).images == []


def test_old_photos_fade_but_candidate_photos_the_street_map_and_the_latest_coverage_map_stay():
    reference = {"type": "text", "text": "fermata:"}
    first = {"role": "tool", "content": [reference, {"type": "image_url", "image_url": {"url": "ref"}},
                                         {"type": "text", "text": "MAP:"}, {"type": "image_url",
                                                                             "image_url": {"url": "map1"}},
                                         *photo_message(1, 2)["content"]]}
    messages = [{"role": "system", "content": "prompt"}, first, photo_message(3), photo_message(4)]
    shown = {1: 1, 2: 1, 3: 2, 4: 3}
    faded = {}
    fade_photos(messages, shown, keep={2}, turn=3, faded=faded)
    assert images_of(messages) == ["ref", "map1", "p2", "p3", "p4"]
    for url in ("cov1", "cov2"):
        messages.append({"role": "tool", "content": [{"type": "text", "text": "COVERAGE MAP:"},
                                                     {"type": "image_url", "image_url": {"url": url}}]})
    fade_photos(messages, shown, keep={2}, turn=4, faded=faded)
    assert images_of(messages) == ["ref", "map1", "p2", "p4", "cov2"]
    assert any("PHOTO 1: no longer shown" in (p.get("text") or "") for p in messages[1]["content"])
    fade_photos(messages, shown, keep={2, 1}, turn=5, faded=faded)
    assert images_of(messages) == ["ref", "map1", "p1", "p2", "cov2"]


def test_no_stop_stretches_come_from_osm_tags_and_points_but_not_junctions():
    from cotral_maintenance.explorer.world import no_stop_stretches
    from cotral_maintenance.osm_store import NoStopPoint, Road

    def road(way, pts, nodes, no_stop="", highway="primary"):
        return Road(way, highway, "", 0, tuple(nodes), tuple(FRAME.to_latlon(*p) for p in pts), no_stop)

    path = PathFrame([(0.0, 0.0), (600.0, 0.0)], start_s=300.0)
    roads = [road(1, [(0, 0), (100, 0)], [1, 2]),
             road(2, [(100, 0), (150, 0)], [2, 3], "roundabout"),
             road(3, [(150, 0), (400, 0), (600, 0)], [3, 6, 5]),
             road(4, [(400, 0), (400, 80)], [6, 7], "slip road", highway="primary_link")]
    crossing = [NoStopPoint(1, "level crossing", *FRAME.to_latlon(500.0, 0.0))]
    out = no_stop_stretches(path, FRAME, roads, crossing, -300.0, 300.0, [])
    assert [(round(a), round(b), why) for a, b, why in out] == [(-199, -151, "roundabout"),
                                                                 (189, 209, "level crossing")]
    spared = no_stop_stretches(path, FRAME, roads, crossing, -300.0, 300.0, [(500.0, 3.0)])
    assert [why for *_, why in spared] == ["roundabout"]


def test_only_motorway_and_trunk_links_are_no_stop_and_never_near_the_start():
    from cotral_maintenance.explorer.world import no_stop_stretches
    from cotral_maintenance.osm_store import Road, road_no_stop

    def road(way, x0, x1, highway):
        return Road(way, highway, "", 0, (way, way + 100),
                    (FRAME.to_latlon(x0, 0.0), FRAME.to_latlon(x1, 0.0)), road_no_stop({"highway": highway}))

    path = PathFrame([(0.0, 0.0), (600.0, 0.0)], start_s=300.0)
    roads = [road(1, 0, 100, "primary_link"), road(2, 100, 200, "trunk_link"), road(3, 200, 450, "motorway_link"),
             road(4, 450, 600, "secondary_link")]
    out = no_stop_stretches(path, FRAME, roads, [], -300.0, 300.0, [])
    assert [(round(a), round(b), why) for a, b, why in out] == [(-199, -51, "slip road"), (51, 149, "slip road")]
    stale = [Road(1, "primary_link", "", 0, (1, 2), (FRAME.to_latlon(0.0, 0.0), FRAME.to_latlon(600.0, 0.0)),
                  "slip road")]
    assert no_stop_stretches(path, FRAME, stale, [], -300.0, 300.0, []) == []


def test_a_no_stop_stretch_is_never_swept_and_holds_no_odds(tmp_path):
    world = straight_world()
    world.no_stop = [(60.0, 80.0, "roundabout")]
    s = make_session(tmp_path, world)
    assert state_at(s, 70) == "no_stop" and s.prior[s.cells.index(min(s.cells, key=lambda a: abs(a - 70)))] == 0
    assert "NO STOP POSSIBLE (the harness does not sweep there): +60 m to +80 m, roundabout" in s._briefing()
    s.begin()
    with pytest.raises(ToolError, match="on a roundabout .*no bus stop can be there"):
        s.sweep(at_m=70)


class NavyScanTiles(ScanTiles):
    def render(self, pano_id, heading, pitch, fov, width, height):
        import io

        from PIL import Image, ImageDraw
        self.rendered.append((pano_id, heading, pitch, fov, width, height))
        image = Image.new("RGB", (width, height), "grey")
        if width > 1000:
            x, y = 500, height // 2 - 95
            ImageDraw.Draw(image).rectangle((x - 12, y - 25, x + 12, y + 25), fill=(28, 45, 110))
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()


def free_scanning_session(tmp_path, scanner, confirmer=None) -> Session:
    s = scanning_session(tmp_path, scanner, confirmer)
    s.tile_source = NavyScanTiles()
    s.free_images = True
    return s


def test_with_free_images_a_navy_patch_the_scanner_missed_is_zoomed(tmp_path):
    s = free_scanning_session(tmp_path, FakeScanner())
    s.begin()
    assert s.scans[0]["navy"] and s.scans[0]["zooms"]
    zoom = s._photo(s.scans[0]["zooms"][0])
    assert abs(angle_diff(zoom.heading, s.scans[0]["navy"][0][0])) <= 1.5


def test_with_free_images_a_weak_scanner_hit_on_navy_is_zoomed(tmp_path):
    s = free_scanning_session(tmp_path, FakeScanner({1: [(500.0, 370.0, 0.1)]}))
    s.begin()
    hit = next(h for p in s.scans[0]["pieces"] for h in p["hits"])
    assert hit[2] >= 0.5


class LowNavyScanTiles(NavyScanTiles):
    def render(self, pano_id, heading, pitch, fov, width, height):
        import io

        from PIL import Image, ImageDraw
        image = Image.new("RGB", (width, height), "grey")
        if width > 1000:
            ImageDraw.Draw(image).rectangle((300, height - 160, 420, height - 100), fill=(28, 45, 110))
            ImageDraw.Draw(image).rectangle((900, 10, 930, 60), fill=(28, 45, 110))
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()


def test_with_free_images_navy_below_the_horizon_or_high_above_it_is_not_zoomed(tmp_path):
    s = free_scanning_session(tmp_path, FakeScanner())
    s.tile_source = LowNavyScanTiles()
    s.begin()
    assert s.scans[0]["navy"] == [] and s.scans[0]["zooms"] == []


def test_a_navy_patch_above_a_scanner_hit_on_the_same_bearing_is_still_zoomed(tmp_path):
    s = free_scanning_session(tmp_path, FakeScanner({1: [(500.0, 900.0, 0.6)]}))
    s.begin()
    assert len(s.scans[0]["navy"]) == 1 and len(s.scans[0]["zooms"]) == 2


def test_without_free_images_navy_is_ignored(tmp_path):
    s = scanning_session(tmp_path, FakeScanner())
    s.tile_source = NavyScanTiles()
    s.begin()
    assert s.scans[0]["navy"] == [] and s.scans[0]["zooms"] == []


class FailingZoomTiles(ScanTiles):
    def plan(self, pano_id, heading, pitch, fov, width, height, paid):
        return heading, pitch, set()

    def render(self, pano_id, heading, pitch, fov, width, height):
        from cotral_maintenance.browser.server import CaptureError
        if width == 512:
            raise CaptureError("timeout: still grey")
        return super().render(pano_id, heading, pitch, fov, width, height)


def test_a_scan_zoom_that_fails_is_reported_and_the_other_opening_photo_is_still_scanned(tmp_path):
    s = scanning_session(tmp_path, FakeScanner({1: (500.0, 500.0)}))
    s.tile_source = FailingZoomTiles()
    result = s.begin()
    assert [scan["photo"] for scan in s.scans] == [1, 2]
    assert "no close view could be taken (timeout: still grey)" in result.text


def test_a_scan_strip_that_fails_is_reported_and_begin_goes_on(tmp_path):
    from cotral_maintenance.browser.server import CaptureError

    class NoStrip(ScanTiles):
        def render(self, *view):
            raise CaptureError("timeout")

    s = scanning_session(tmp_path, FakeScanner())
    s.tile_source = NoStrip()
    result = s.begin()
    assert result.text.count("its sidewalk could not be rendered") == 2 and len(s.photos) == 2


def test_a_begin_sent_again_gets_the_first_result_back(session):
    first = session.begin()
    again = session.begin()
    assert again is first and [e["tool"] for e in session.events].count("begin") == 1


def test_a_begin_sent_again_by_the_agent_cli_is_not_a_turn(session):
    from cotral_maintenance.explorer.agent import Gate
    gate = Gate(session, [], lambda *a, **k: None, 10, lambda entry: None)
    text, images = gate("begin", {})
    again, again_images = gate("begin", {})
    assert again == text and again_images == images and gate.turns == 1 and gate.stalled == 0


def test_a_sweep_from_across_the_road_is_narrower_and_turned_further_along_it(session):
    from dataclasses import replace
    near = session.world.panoramas[5]
    lat, lon = session.world.latlon(session.world.path.point(near.along, -3.0))
    far = replace(near, lat=lat, lon=lon, offset=-3.0)
    travel = session._travel_bearing(near.along)
    assert session._wide_view(near, near.along, "ahead") == (pytest.approx((travel + 50) % 360), 110.0)
    assert session._wide_view(far, near.along, "ahead") == (pytest.approx((travel + 40) % 360), 75.0)
    assert session._wide_view(far, near.along, "behind") == (pytest.approx((travel + 140) % 360), 75.0)


def test_navy_inside_something_that_blocks_the_kerb_is_not_zoomed(tmp_path):
    s = free_scanning_session(tmp_path, FakeScanner(cover_photos={1}))
    s.begin()
    assert s.scans[0]["navy"] == []


def test_a_second_view_already_taken_is_not_taken_again(session):
    session.tile_source = FakeTiles()
    spot_and_confirm(session, could_be_stop_from_another_angle="yes")
    zoom = session.photos[-3]
    before = len(session.photos)
    result = session.zoom(zoom.parent, *at(session, zoom.parent, 520, 330))
    assert "already taken" in result.text and len(session.photos) == before + 1


def test_a_parked_bus_is_looked_past_from_20_m(tmp_path):
    session = scanning_session(tmp_path, FakeScanner())
    session.begin()
    session._add_site("blocked", 20.0, 28.0, "a bus")
    for i, a in enumerate(session.cells):
        if 20.0 <= a <= 28.0:
            session.state[i] = "blocked"
    _, shown = session._look_past()
    assert [p.along for p in shown if p.toward == "sweep_behind"] == [pytest.approx(48.0, abs=6)]
    assert any(p.toward.endswith("ahead") and p.along == pytest.approx(0.0, abs=6) for p in session.photos)


def test_two_failed_captures_in_a_row_end_the_search_without_a_result(session, monkeypatch):
    from cotral_maintenance.browser.server import CaptureError
    from cotral_maintenance.explorer.agent import Gate

    def blank():
        raise CaptureError("capture_failed: captured frame was blank")

    monkeypatch.setattr(session, "begin", blank)
    gate = Gate(session, [], lambda *a, **k: None, 10, lambda entry: None)
    first, _ = gate("begin", {})
    assert "Try again" in first and gate.fatal is None
    second, _ = gate("begin", {})
    assert isinstance(gate.fatal, CaptureError) and gate.ended == "the browser capture failed"
    assert "search is over" in second and session.outcome is None


def test_a_begin_that_failed_is_not_replayed(session, monkeypatch):
    from cotral_maintenance.browser.server import CaptureError
    from cotral_maintenance.explorer.agent import Gate
    real, attempts = session.begin, []

    def flaky():
        attempts.append(1)
        if len(attempts) == 1:
            raise CaptureError("timeout: still grey")
        return real()

    monkeypatch.setattr(session, "begin", flaky)
    gate = Gate(session, [], lambda *a, **k: None, 10, lambda entry: None)
    gate("begin", {})
    text, _ = gate("begin", {})
    assert len(attempts) == 2 and "STOP f1" in text and gate.fatal is None
