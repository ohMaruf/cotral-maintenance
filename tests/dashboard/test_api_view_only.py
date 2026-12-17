import pytest

from .conftest import EXPLORED, store_exploration, write_live


def test_health(view_client):
    assert view_client.get("/api/health").json() == {"ok": True}


def test_state_view_only(view_client, run):
    store_exploration(run)
    state = view_client.get("/api/state").json()
    assert state["router"] is False and state["run"] == "run"
    assert state["counts"]["explored"] == 1 and state["counts"]["found"] == 1
    assert state["capture"] is None


def test_queue_is_empty(view_client):
    assert view_client.get("/api/queue").json() == []


@pytest.mark.parametrize("method, path, body", [
    ("POST", "/api/queue", {"text": "s1", "again": False}),
    ("DELETE", "/api/queue", {"stop_ids": ["s1"]}),
    ("POST", "/api/queue/order", {"stop_ids": ["s1"]}),
    ("POST", "/api/queue/retry", {"stop_ids": ["s1"]}),
    ("POST", "/api/running/s1/cancel", {"requeue": False}),
    ("POST", "/api/control/pause", None),
    ("POST", "/api/control/resume", None),
    ("PUT", "/api/control/concurrency", {"concurrency": 2}),
])
def test_controls_answer_409(view_client, method, path, body):
    response = view_client.request(method, path, json=body)
    assert response.status_code == 409
    assert response.json() == {"detail": "view-only: the router is not running"}


def test_running_comes_from_work_dirs(view_client, run):
    write_live(run.root, "s1", photos=2, lines=3)
    running = view_client.get("/api/running").json()
    assert len(running) == 1
    item = running[0]
    assert item["stop_id"] == "s1" and item["name"] == "Stop 1"
    assert item["turns"] == 3 and item["photos"] == 2
    assert item["last_photo_url"] == "/api/live/s1/photos/02_x.jpg"
    assert item["last_event"]["title"] == "sweep(along=3)"
    assert item["started_at"] == "2026-01-01T00:00:00+00:00"


def test_explorations_list_and_filters(view_client, run):
    store_exploration(run, "s5", "found")
    store_exploration(run, "s3", "not_found")
    everything = view_client.get("/api/explorations").json()
    assert {e["stop_id"] for e in everything} == {"s5", "s3"}
    assert [e["stop_id"] for e in view_client.get("/api/explorations?status=found").json()] == ["s5"]
    assert [e["stop_id"] for e in view_client.get("/api/explorations?q=stop 3").json()] == ["s3"]
    assert [e["stop_id"] for e in view_client.get("/api/explorations?q=S5").json()] == ["s5"]
    assert len(view_client.get("/api/explorations?limit=1").json()) == 1
    assert view_client.get("/api/explorations?status=bogus").status_code == 422


def test_exploration_summary_fields(view_client, run):
    shas = store_exploration(run)
    item = view_client.get("/api/explorations").json()[0]
    assert item["status"] == "found" and item["photos"] == 2 and item["turns"] == 3
    assert item["cover_url"] == f"/api/media/{shas['p2']}"
    assert item["gtfs_lat"] == pytest.approx(41.95)


def test_cover_is_the_confirmed_close_up(view_client, run):
    shas = store_exploration(run)
    run.query("UPDATE explorations SET record = json_set(record, '$.outcome.close_up', ?)", (shas["p1"],))
    assert view_client.get("/api/explorations").json()[0]["cover_url"] == f"/api/media/{shas['p1']}"


def test_search(view_client, run):
    store_exploration(run)
    hits = view_client.get("/api/stops/search?q=stop 5").json()
    assert hits[0]["stop_id"] == EXPLORED and hits[0]["explored"] == "found" and hits[0]["in_queue"] is None
    assert view_client.get("/api/stops/search?q=s3").json()[0]["stop_id"] == "s3"
    assert view_client.get("/api/stops/search?q=s").status_code == 422
    assert view_client.get("/api/stops/search?q=zzzz").json() == []


def test_all_stops_are_compact_rows(view_client):
    zipped = view_client.get("/api/stops")
    assert zipped.status_code == 200 and zipped.headers["content-encoding"] == "gzip"
    rows = zipped.json()
    assert len(rows) == 6 and rows[0][0] == "s0" and len(rows[0]) == 4
    plain = view_client.get("/api/stops", headers={"Accept-Encoding": "identity"})
    assert "content-encoding" not in plain.headers and plain.json() == rows


def test_search_is_capped(view_client):
    assert len(view_client.get("/api/stops/search?q=stop").json()) == 6


def test_stored_stop_detail(view_client, run):
    shas = store_exploration(run)
    detail = view_client.get(f"/api/stops/{EXPLORED}").json()
    assert detail["live"] is False and detail["queue"] is None
    assert detail["result"]["status"] == "found"
    assert detail["outcome"]["evidence"] == "cotral_sign"
    assert [p["index"] for p in detail["photos"]] == [1, 2]
    assert [p["stop_photo"] for p in detail["photos"]] == [False, True]
    assert detail["photos"][1]["url"] == f"/api/media/{shas['p2']}"
    assert detail["aerial_url"] == f"/api/media/{shas['aerial']}"
    assert [e["kind"] for e in detail["events"]] == ["turn", "turn", "end"]
    assert detail["events"][1]["photos"] == [1, 2]
    assert detail["map_urls"] == []


def test_live_stop_detail_keeps_stored_result(view_client, run):
    store_exploration(run, "s1")
    write_live(run.root, "s1", photos=2)
    detail = view_client.get("/api/stops/s1").json()
    assert detail["live"] is True and detail["result"]["status"] == "found"
    assert [p["url"] for p in detail["photos"]] == ["/api/live/s1/photos/01_x.jpg", "/api/live/s1/photos/02_x.jpg"]
    assert detail["photos"][0]["along"] == 5.0
    assert detail["aerial_url"] == "/api/live/s1/aerial.jpg"
    assert detail["map_urls"] == ["/api/live/s1/maps/m1.jpg"]
    assert len(detail["events"]) == 3


def test_unexplored_stop_detail(view_client):
    detail = view_client.get("/api/stops/s2").json()
    assert detail["live"] is False and detail["result"] is None and detail["photos"] == [] and detail["events"] == []
    assert detail["name"] == "Stop 2"


def test_unknown_stop_is_404(view_client):
    assert view_client.get("/api/stops/nope").status_code == 404
    assert view_client.get("/api/stops/..%2fx").status_code == 404


def test_media(view_client, run):
    shas = store_exploration(run)
    ok = view_client.get(f"/api/media/{shas['p1']}")
    assert ok.status_code == 200 and ok.headers["content-type"] == "image/jpeg"
    assert view_client.get(f"/api/media/{'0' * 64}").status_code == 404
    assert view_client.get("/api/media/..%2f..%2frun.sqlite").status_code == 404
    assert view_client.get("/api/media/abc").status_code == 404


def test_frontend_fallback(run, view_service, tmp_path):
    from contextlib import nullcontext

    from fastapi.testclient import TestClient

    from cotral_dashboard.app import create_app

    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html>index</html>")
    (dist / "main.js").write_text("js")
    with TestClient(create_app(lambda: nullcontext(view_service), dist)) as client:
        assert client.get("/").text == "<html>index</html>"
        assert client.get("/stops/s1").text == "<html>index</html>"
        assert client.get("/main.js").text == "js"
        assert client.get("/../../etc/passwd").text == "<html>index</html>"
        assert client.get("/api/nothing").status_code == 404
    with TestClient(create_app(lambda: nullcontext(view_service), tmp_path / "missing")) as client:
        assert client.get("/").status_code == 404


def test_detail_summary_has_links_and_no_score_before_scoring(view_client, run):
    store_exploration(run)
    summary = view_client.get(f"/api/stops/{EXPLORED}").json()["summary"]
    assert summary["position_exact"] is True
    assert summary["score"] is None
    assert "query=41.950000,12.500000" in summary["maps_url"]
    assert "pano" in summary["street_view_url"]


def test_detail_summary_has_the_score_in_words(view_client, run):
    store_exploration(run)
    run.put_score({"stop_id": EXPLORED, "photos": [], "scorer": {"model": "s"}, "condition": 0.8, "has_shelter": 0.1,
                   "shelter": None, "has_seating": 1.0, "seating": 0.3, "waiting_area": 0.9, "accessibility": 0.5,
                   "has_lamp": 1.0, "stop_visible": 1.0, "answers": {}, "seconds": 1.0})
    score = view_client.get(f"/api/stops/{EXPLORED}").json()["summary"]["score"]
    assert (score["condition"], score["level"]) == (80, "Good")
    by_key = {e["key"]: e for e in score["elements"]}
    assert by_key["shelter"]["absent"] is True
    assert (by_key["seating"]["points"], by_key["seating"]["level"]) == (30, "Poor")
    assert score["missing"] == ["Shelter"]


def test_unexplored_stop_summary_estimates_from_gtfs(view_client):
    summary = view_client.get("/api/stops/s1").json()["summary"]
    assert summary["position_exact"] is False and summary["score"] is None


def test_detail_marks_stop_and_sky_photos(view_client, run):
    shas = [run.put_media(b"\xff\xd8\xff\xe0" + bytes([i]) * 64) for i in range(4)]
    photos = [{"idx": i + 1, "media": sha, "toward": toward, "pano_id": "p", "date": "2025-05", "heading": 90.0,
               "fov": 50.0, "pitch": 0.0, "width": 640, "height": 640, "lat": 41.9, "lon": 12.5}
              for i, (sha, toward) in enumerate(zip(shas, ("stop_photo", "stop_photo", "sky", "sky")))]
    run.put_exploration(
        {"stop_id": "s2", "status": "found", "reason": None, "lat": 41.9, "lon": 12.5, "evidence": "cotral_sign",
         "stop_photos": shas[:2], "explorer": {"model": "m"}, "harness": {"version": "1"}, "billed_static": 0,
         "billed_tiles": 0, "turns": 1, "seconds": 1.0, "started_at": "2026-01-01T00:00:00+00:00",
         "finished_at": "2026-01-01T00:01:00+00:00",
         "record": {"outcome": {"status": "found", "stop_photos": shas[:2], "sky_photos": shas[2:]}}}, photos, [])
    got = view_client.get("/api/stops/s2").json()["photos"]
    assert [(p["stop_photo"], p["sky_photo"]) for p in got] == [(True, False)] * 2 + [(False, True)] * 2
