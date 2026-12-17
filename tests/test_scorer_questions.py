import json

import pytest

from cotral_maintenance.scorer import questions as Q
from cotral_maintenance.scorer.cli import UNKNOWN, candidates
from cotral_maintenance.scorer.questions import Question

NOUL = Question("visible", "noul", "Is the stop visible?")


def test_stop_questions_fit_the_scorer():
    qs = Q.questions()
    assert len(qs) <= 8 and {q.name for q in qs} == set(Q.CONDITIONS) | {"has_shelter", "has_seating", Q.LAMP,
                                                                           Q.VISIBLE}
    assert all(2 <= len(q.criteria) <= 10 for q in qs if q.type == "score")
    assert len(json.dumps(Q.state("Roma", "cotral_sign", ["Photo 1: x", "Photo 2: y"]))) < 32_000
    assert {q.name for q in Q.questions(others=False)} == {Q.LAMP} and Q.LAMP not in {q.name for q in Q.questions(lamp=False)}


def test_photos_are_described_from_their_geometry():
    stop = (42.0002, 12.0)
    close = {"heading": 0.0, "fov": 60.0, "lat": 42.0, "lon": 12.0}
    text = Q.describe_photo(1, close, *stop)
    assert text.startswith("Photo 1: close view, 60 degree field of view, camera about 22 m") and "in the centre" in text
    assert "left of centre" in Q.describe_photo(2, {**close, "heading": 15.0}, *stop)
    assert "not in the frame" in Q.describe_photo(2, {**close, "heading": 180.0}, *stop)
    assert "same_stop" in Q.state("A", None, ["a", "b"]) and "same_stop" not in Q.state("A", None, ["a"])


def test_the_lamp_prefers_a_zoom_pair_from_one_panorama():
    stop = (42.0002, 12.0)
    near = {"media": "s1", "pano_id": "p1", "heading": 0.0, "fov": 50.0, "lat": 42.00012, "lon": 12.0}
    back = {"media": "s2", "pano_id": "p2", "heading": 0.0, "fov": 60.0, "lat": 42.0, "lon": 12.0}
    wide = {"media": "w", "pano_id": "p2", "heading": 3.0, "fov": 110.0, "lat": 42.0, "lon": 12.0}
    pair = Q.lamp_photos([near, back], [wide], *stop)
    assert [p["media"] for p in pair] == ["s2", "w"]
    texts = Q.describe_photos(pair, *stop)
    assert "the same camera position as Photo 1" in texts[1] and "same camera" not in texts[0]


def test_the_lamp_reads_a_wide_photo_facing_like_the_stop_photo():
    stop = (42.0002, 12.0)
    first = {"media": "s1", "heading": 0.0, "fov": 60.0, "lat": 42.0, "lon": 12.0}
    behind = {"media": "w1", "heading": 180.0, "fov": 110.0, "lat": 42.0004, "lon": 12.0}
    ahead = {"media": "w2", "heading": 5.0, "fov": 110.0, "lat": 42.0, "lon": 12.0}
    too_close = {"media": "w3", "heading": 0.0, "fov": 110.0, "lat": 42.00018, "lon": 12.0}
    assert [p["media"] for p in Q.lamp_photos([first], [behind, ahead, too_close], *stop)] == ["s1", "w2"]
    assert [p["media"] for p in Q.lamp_photos([first], [too_close], *stop)] == ["s1"]


def test_the_lamp_also_looks_across_the_road_when_the_scorer_has_room():
    stop = (42.0002, 12.0)
    first = {"media": "s1", "heading": 0.0, "fov": 60.0, "lat": 42.0, "lon": 12.0}
    ahead = {"media": "w2", "heading": 5.0, "fov": 110.0, "lat": 42.0, "lon": 12.0}
    across = {"media": "a", "toward": "across_road", "heading": 270.0, "fov": 90.0, "lat": 42.0002, "lon": 12.0}
    assert [p["media"] for p in Q.lamp_photos([first], [ahead], *stop, [across], 8)] == ["s1", "w2", "a"]
    assert [p["media"] for p in Q.lamp_photos([first], [ahead], *stop, [across], 2)] == ["s1", "w2"]
    assert [p["media"] for p in Q.lamp_photos([first], [], *stop, [across], 2)] == ["s1", "a"]
    assert "facing across the road" in Q.describe_photos([first, across], *stop)[1]
    sky = {"media": "k", "toward": "sky", "heading": 0.0, "fov": 90.0, "lat": 42.0002, "lon": 12.0}
    assert "tilted up" in Q.describe_photos([sky], *stop)[0]


def test_unknown_is_the_last_candidate():
    assert candidates(NOUL)[-1][0] == UNKNOWN


def score(level):
    probs = {str(i): float(i == level) for i in range(5)}
    return {"type": "score", "score": float(level), "probabilities": probs}


def noul(p):
    return {"type": "noul", "noul": p}


def test_missing_elements_count_as_zero_and_high_is_good():
    v = Q.values({"has_shelter": noul(0.1), "shelter": score(0), "has_seating": noul(0.9), "seating": score(1),
                  "waiting_area": score(4), "accessibility": score(2), "has_lamp": noul(0.2), "stop_visible": noul(1)})
    assert v["shelter"] is None and v["seating"] == 0.25 and v["waiting_area"] == 1.0
    assert v["condition"] == pytest.approx((0.0 + 0.25 + 1.0 + 0.5 + 0.0) / 5, abs=1e-4)
    bare = Q.values({"has_shelter": noul(0.1), "shelter": score(4), "has_seating": noul(0.1), "seating": score(4),
                     "waiting_area": score(3), "accessibility": score(3), "has_lamp": noul(0.1),
                     "stop_visible": noul(1)})
    kept = Q.values({"has_shelter": noul(0.9), "shelter": score(2), "has_seating": noul(0.9), "seating": score(3),
                     "waiting_area": score(3), "accessibility": score(3), "has_lamp": noul(0.9),
                     "stop_visible": noul(1)})
    assert bare["condition"] < kept["condition"]
    assert Q.missing(v) == ["shelter", "lamp"]
    assert Q.condition({}) is None
