import json
import shutil
from pathlib import Path

import pytest

from .explore_fixtures import JPEG, event, turn

STOP = "h8"


def live_record(events: list[dict], **extra) -> dict:
    return {
        "layout": "agent-explorer/1", "harness": {"version": "0.31.1"},
        "stop": {"stop_id": STOP, "name": "Live stop", "lat": 41.0, "lon": 12.0},
        "started_at": "2026-12-13T12:00:00+00:00", "saved_at": "2026-12-13T12:05:00+00:00",
        "limits": [-100.0, 300.0], "max_photos": 23, "path": [[41.0, 12.0], [41.001, 12.001]],
        "starts": [{"label": "GTFS", "kind": "gtfs", "lat": 41.0, "lon": 12.0, "along": 0.0, "offset": 1.0}],
        "budget": {"unit": "images", "images": 20, "tiles": 60, "confirms": 30,
                   "used": {"images": 2, "zooms": 0, "confirms": 0, "tiles": 6, "stop_photos": 0, "billed": 2}},
        "photos": [{"index": 1, "pano_id": "p1", "date": "2025-08", "along": 1.0, "offset": 0.5, "heading": 7.0,
                    "fov": 110.0, "pitch": 0.0, "toward": "opening_ahead", "file": "photos/01_p1.jpg", "lat": 41.0,
                    "lon": 12.0, "width": 640, "height": 640, "shot": 0, "parent": None, "billed": True}],
        "candidates": [], "events": events, "outcome": None, **extra,
    }


@pytest.fixture
def work(run_dir: Path) -> Path:
    folder = run_dir / "work" / STOP
    for sub in ("photos", "maps", "scans"):
        (folder / sub).mkdir(parents=True)
    (folder / "photos" / "01_p1.jpg").write_bytes(JPEG)
    (folder / "maps" / "map_002.png").write_bytes(b"\x89PNGmap")
    (folder / "scans" / "09_1.jpg").write_bytes(JPEG + b"scan")
    return folder


def write(folder: Path, record: dict, lines: list[dict] | None = None) -> None:
    (folder / "record.json").write_text(json.dumps(record))
    (folder / "transcript.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines or []))


def tool_line(n: int, name: str) -> dict:
    return {"turn": n, "tool": name, "result": "ok", "images": []}


def test_live_exploration_is_listed_first_and_served(client, work):
    write(work, live_record([event(1, "begin", "STOP\nmore", photos=["photos/01_p1.jpg"], photos_used=1)]),
          [turn(1, "Starting.", "Think.", ("begin",)), tool_line(1, "begin")])
    listed = client.get("/api/explorations").json()
    assert listed[0]["run_id"] == STOP and listed[0]["live"] is True
    assert [s["live"] for s in listed[1:]] == [False] * (len(listed) - 1)
    run = client.get(f"/api/explorations/{STOP}").json()
    assert run["live"] is True and run["outcome"] == "exploring" and run["name"] == "Live stop"
    assert run["turns"] == 1 and run["events"] == 1 and run["photos"] == 1 and run["billed_static"] == 0
    assert run["seconds"] > 0 and run["budget_used"] == 2 and run["budget_max"] == 20
    assert [e["kind"] for e in run["event_list"]] == ["thought", "thought", "begin"]
    assert run["event_list"][2]["photos"] == [1]
    url = run["photo_list"][0]["url"]
    assert url == f"/api/explorations/{STOP}/live/photos/01_p1.jpg"
    response = client.get(url)
    assert response.status_code == 200 and response.content == JPEG
    assert response.headers["content-type"] == "image/jpeg"


def test_maps_and_scans_are_images_of_their_event(client, work):
    events = [event(1, "show_map", photos=["maps/map_002.png"]), event(2, "sweep", photos=["photos/01_p1.jpg"]),
              event(3, "scan", photos=["scans/09_1.jpg"])]
    write(work, live_record(events), [])
    run = client.get(f"/api/explorations/{STOP}").json()
    maps, sweep, scan = run["event_list"]
    assert maps["photos"] == [] and maps["images"] == [f"/api/explorations/{STOP}/live/maps/map_002.png"]
    assert sweep["photos"] == [1] and sweep["images"] == []
    assert scan["images"] == [f"/api/explorations/{STOP}/live/scans/09_1.jpg"]
    for image in (maps["images"][0], scan["images"][0]):
        assert client.get(image).status_code == 200
    assert client.get(maps["images"][0]).headers["content-type"] == "image/png"


def test_call_in_progress_is_a_pending_event(client, work):
    lines = [turn(1, None, None, ("begin",)), tool_line(1, "begin"), tool_line(2, "sweep")]
    lines.insert(2, turn(2, "Sweeping now.", None, ("sweep", "look")))
    lines[2]["tool_calls"][0]["arguments"] = '{"at_m": 5}'
    lines[2]["tool_calls"][1]["arguments"] = '{"from_m": 9}'
    write(work, live_record([event(1, "begin"), event(2, "sweep", args={"at_m": 5})]), lines)
    events = client.get(f"/api/explorations/{STOP}").json()["event_list"]
    assert [(e["kind"], e["pending"]) for e in events] == [
        ("begin", False), ("thought", False), ("sweep", False), ("look", True)]
    assert events[-1]["raw"]["request"] == {"from_m": 9} and events[-1]["summary"] == "running…"
    write(work, live_record([event(1, "begin"), event(2, "sweep"), event(3, "look")]), [*lines, tool_line(2, "look")])
    events = client.get(f"/api/explorations/{STOP}").json()["event_list"]
    assert [e["pending"] for e in events] == [False] * 4


def test_half_written_record_keeps_the_last_good_one(client, work):
    write(work, live_record([event(1, "begin")]))
    assert client.get(f"/api/explorations/{STOP}").json()["events"] == 1
    (work / "record.json").write_text('{"layout": "agent-explorer/1", "events": [{"se')
    run = client.get(f"/api/explorations/{STOP}")
    assert run.status_code == 200 and run.json()["events"] == 1
    assert client.get("/api/explorations").json()[0]["run_id"] == STOP


def test_unreadable_record_that_was_never_good_is_not_live(client, work):
    (work / "record.json").write_text("{")
    assert not [s for s in client.get("/api/explorations").json() if s["live"]]
    assert client.get(f"/api/explorations/{STOP}").status_code == 404


def test_half_written_transcript_line_is_skipped(client, work):
    write(work, live_record([event(1, "begin")]), [turn(1, "Hi.", None, ("begin",))])
    with (work / "transcript.jsonl").open("a") as f:
        f.write('{"turn": 2, "con')
    assert [e["kind"] for e in client.get(f"/api/explorations/{STOP}").json()["event_list"]] == ["thought", "begin"]


def test_live_wins_over_a_finished_row_and_loses_when_the_folder_is_gone(client, run_dir, work):
    again = run_dir / "work" / "a1"
    work.rename(again)
    write(again, live_record([event(1, "begin")]) | {"stop": {"stop_id": "a1", "name": "Again", "lat": 41.0, "lon": 12.0}})
    listed = client.get("/api/explorations").json()
    assert [s["run_id"] for s in listed].count("a1") == 1
    assert listed[0]["run_id"] == "a1" and listed[0]["live"] is True
    assert client.get("/api/explorations/a1").json()["live"] is True
    shutil.rmtree(again)
    finished = client.get("/api/explorations/a1").json()
    assert finished["live"] is False and finished["outcome"] == "found"
    assert all(not s["live"] for s in client.get("/api/explorations").json())


def test_live_run_is_listed_whatever_the_harness_filter(client, work):
    write(work, live_record([]))
    listed = client.get("/api/explorations", params={"harness": "0.11.1"}).json()
    assert listed[0]["run_id"] == STOP and all(s["harness"]["version"] == "0.11.1" for s in listed[1:])
    versions = client.get("/api/explorations/harness-versions").json()
    assert "0.31.1" not in [v["version"] for v in versions]


@pytest.mark.parametrize("path", [
    "../record.json", "..%2Frecord.json", "photos/../../record.json", "%2e%2e/%2e%2e/run.sqlite",
    "photos/nope.jpg", "record.json", "photos", "%2Fetc%2Fpasswd.jpg", "mcp.json",
])
def test_live_files_cannot_leave_the_work_folder(client, work, path):
    write(work, live_record([]))
    (work / "mcp.json").write_text("{}")
    (work.parent.parent / "outside.jpg").write_bytes(JPEG)
    assert client.get(f"/api/explorations/{STOP}/live/{path}").status_code == 404


def test_live_file_through_a_symlink_out_of_the_folder_is_refused(client, work, run_dir):
    write(work, live_record([]))
    (work / "photos" / "link.jpg").symlink_to(run_dir / "run.sqlite")
    assert client.get(f"/api/explorations/{STOP}/live/photos/link.jpg").status_code == 404


def test_other_stops_and_bad_ids_have_no_live_files(client, work):
    write(work, live_record([]))
    assert client.get("/api/explorations/a1/live/photos/01_p1.jpg").status_code == 404
    assert client.get("/api/explorations/..%2Fwork%2Fh8/live/photos/01_p1.jpg").status_code == 404
