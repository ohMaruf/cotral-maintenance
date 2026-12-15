import json
import os
import time

import pytest
from fastapi.testclient import TestClient

from cotral_dashboard.live import LiveWork, last_seen, live_url, photo_of_file

from .conftest import write_live


def test_stop_ids_need_a_record_or_transcript(tmp_path):
    write_live(tmp_path, "s1")
    (tmp_path / "work" / "empty").mkdir()
    (tmp_path / "work" / "only_transcript").mkdir()
    (tmp_path / "work" / "only_transcript" / "transcript.jsonl").write_text("{}\n")
    assert LiveWork(tmp_path).stop_ids() == ["only_transcript", "s1"]


def test_snapshot_parses_record_lines_and_events(tmp_path):
    write_live(tmp_path, "s1", photos=2, lines=3)
    snapshot = LiveWork(tmp_path).snapshot("s1")
    assert [p["index"] for p in snapshot.photos] == [1, 2]
    assert len(snapshot.lines) == 3 and len(snapshot.events) == 3
    assert snapshot.events[0].title == "sweep(along=1)"


def test_snapshot_is_cached_until_files_change(tmp_path):
    folder = write_live(tmp_path, "s1")
    live = LiveWork(tmp_path)
    first = live.snapshot("s1")
    assert live.snapshot("s1") is first
    with (folder / "transcript.jsonl").open("a") as out:
        out.write(json.dumps({"turn": 9, "error": "x"}) + "\n")
    assert live.snapshot("s1") is not first
    assert len(live.snapshot("s1").lines) == 4


def test_partial_record_keeps_the_last_good_parse(tmp_path):
    folder = write_live(tmp_path, "s1", photos=2)
    live = LiveWork(tmp_path)
    assert len(live.snapshot("s1").photos) == 2
    (folder / "record.json").write_text('{"photos": [{"index": 1, "fi')
    snapshot = live.snapshot("s1")
    assert len(snapshot.photos) == 2


def test_partial_record_before_any_good_parse_has_no_record(tmp_path):
    folder = write_live(tmp_path, "s1")
    (folder / "record.json").write_text('{"photos": [')
    snapshot = LiveWork(tmp_path).snapshot("s1")
    assert snapshot.record is None and snapshot.photos == []


def test_partial_transcript_line_is_ignored(tmp_path):
    folder = write_live(tmp_path, "s1", lines=2)
    with (folder / "transcript.jsonl").open("a") as out:
        out.write('{"turn": 3, "fin')
    assert len(LiveWork(tmp_path).snapshot("s1").lines) == 2


def test_snapshot_of_missing_or_invalid_stop(tmp_path):
    live = LiveWork(tmp_path)
    assert live.snapshot("nope") is None
    assert live.snapshot("../x") is None
    assert live.snapshot("") is None


def test_removed_dir_is_forgotten(tmp_path):
    write_live(tmp_path, "s1")
    live = LiveWork(tmp_path)
    live.snapshot("s1")
    import shutil
    shutil.rmtree(tmp_path / "work" / "s1")
    assert live.stop_ids() == []
    assert live.snapshot("s1") is None


def test_maps_are_listed_relative(tmp_path):
    write_live(tmp_path, "s1")
    assert LiveWork(tmp_path).maps("s1") == ["maps/m1.jpg"]


@pytest.mark.parametrize("relative", ["../s2/record.json", "/etc/passwd", "photos/../../s2/photos/01_x.jpg",
                                      "record.json", "photos/missing.jpg", "photos/01_x.gif", "", "photos"])
def test_file_rejects_everything_but_images_inside_the_folder(tmp_path, relative):
    write_live(tmp_path, "s1")
    write_live(tmp_path, "s2")
    assert LiveWork(tmp_path).file("s1", relative) is None


def test_file_finds_an_image(tmp_path):
    write_live(tmp_path, "s1")
    assert LiveWork(tmp_path).file("s1", "photos/01_x.jpg").name == "01_x.jpg"


def test_file_rejects_symlink_escape(tmp_path):
    folder = write_live(tmp_path, "s1")
    secret = tmp_path / "secret.jpg"
    secret.write_bytes(b"x")
    (folder / "photos" / "link.jpg").symlink_to(secret)
    assert LiveWork(tmp_path).file("s1", "photos/link.jpg") is None


def test_live_url_quotes_the_path():
    assert live_url("s1", "photos/a b.jpg") == "/api/live/s1/photos/a%20b.jpg"


def test_api_live_serves_images(view_client, run):
    write_live(run.root, "s1")
    response = view_client.get("/api/live/s1/photos/01_x.jpg")
    assert response.status_code == 200 and response.headers["content-type"] == "image/jpeg"


@pytest.mark.parametrize("path", ["%2e%2e/%2e%2e/s2/photos/01_x.jpg", "%2e%2e/s2/photos/01_x.jpg", "record.json",
                                  "..%2fs2%2fphotos%2f01_x.jpg", "photos/nope.jpg"])
def test_api_live_blocks_traversal(view_client, run, path):
    write_live(run.root, "s1")
    write_live(run.root, "s2")
    assert view_client.get(f"/api/live/s1/{path}").status_code == 404


def test_api_live_rejects_traversal_in_stop_id(view_client, run):
    write_live(run.root, "s1")
    assert view_client.get("/api/live/..%2fs1/photos/01_x.jpg").status_code == 404
    assert view_client.get("/api/live/../s1/photos/01_x.jpg").status_code == 404


def test_photo_file_names_parse_with_underscores_in_the_pano_id():
    assert photo_of_file("12_t_ZjLOZEONjBs5lO3fE_U_Bg_308.7_10.0_1.7_512x512.jpg") == {
        "index": 12, "pano_id": "ZjLOZEONjBs5lO3fE_U_Bg", "heading": 308.7, "fov": 10.0, "pitch": 1.7, "width": 512,
        "height": 512, "file": "photos/12_t_ZjLOZEONjBs5lO3fE_U_Bg_308.7_10.0_1.7_512x512.jpg", "toward": "tile view"}
    opening = photo_of_file("01_-A7mHdUO9AMKn9YSWvUgIg_5.9_110.0_-2.0_640x640.jpg")
    assert opening["pano_id"] == "-A7mHdUO9AMKn9YSWvUgIg" and opening["pitch"] == -2.0 and opening["toward"] is None
    assert photo_of_file("01_1.jpg") is None and photo_of_file("notes.txt") is None


def test_photos_on_disk_show_before_the_first_record(tmp_path):
    folder = tmp_path / "work" / "f1"
    (folder / "photos").mkdir(parents=True)
    (folder / "transcript.jsonl").write_text("")
    (folder / "photos" / "01_pano_5.0_110.0_0.0_640x640.jpg").write_bytes(b"x")
    live = LiveWork(tmp_path)
    assert [p["index"] for p in live.snapshot("f1").photos] == [1]
    (folder / "photos" / "02_t_pano_6.0_10.0_1.0_512x512.jpg").write_bytes(b"x")
    os.utime(folder / "photos", ns=(time.time_ns() + 10**9,) * 2)
    assert [p["index"] for p in live.snapshot("f1").photos] == [1, 2]
    (folder / "record.json").write_text(json.dumps({"photos": [
        {"index": 2, "file": "photos/02_t_pano_6.0_10.0_1.0_512x512.jpg", "toward": "zoom", "along": 12.0}]}))
    photos = live.snapshot("f1").photos
    assert [p.get("toward") for p in photos] == [None, "zoom"]


def test_last_seen_is_the_last_image_shown_to_the_model():
    photos = [{"index": 1, "file": "photos/01.jpg"}, {"index": 2, "file": "photos/02.jpg"}]
    record = {"events": [{"photos": ["photos/01.jpg", "maps/m1.png"]}, {"photos": []}, {"photos": None}]}
    assert last_seen(record, photos) == "maps/m1.png"
    assert last_seen({"events": [{"photos": []}]}, photos) == "photos/02.jpg"
    assert last_seen(None, []) is None


def test_started_at_falls_back_to_the_first_transcript_line(tmp_path):
    folder = tmp_path / "work" / "f1"
    folder.mkdir(parents=True)
    (folder / "transcript.jsonl").write_text('{"at": "2026-12-15T12:00:00+00:00", "scan": 1}\n')
    assert LiveWork(tmp_path).snapshot("f1").started_at == "2026-12-15T12:00:00+00:00"
