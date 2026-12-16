import io

import pytest
from openpyxl import load_workbook

from cotral_maintenance.pipeline.export import rows, write_results
from cotral_maintenance.pipeline import export_labels as L
from cotral_maintenance.pipeline.export_xlsx import street_view_link, workbook_bytes
from cotral_maintenance.runstore import RunStore

STOPS = [{"stop_id": f"f{i}", "name": f"Stop {i}", "gtfs_lat": 41.9 + i / 1000, "gtfs_lon": 12.5, "services": []}
         for i in range(1, 5)]
CAMERA = (41.8998, 12.4998, 45.0)


def exploration(stop_id, status, photos=()):
    found = status == "found"
    return {"stop_id": stop_id, "status": status, "reason": None if found else "stalled",
            "lat": 41.9 if found else None, "lon": 12.5 if found else None, "evidence": "cotral_sign" if found else None,
            "stop_photos": list(photos), "explorer": {"model": "m"}, "harness": {"version": "1"}, "billed_static": 0,
            "billed_tiles": 0, "turns": 1, "seconds": 1.0, "started_at": "t0", "finished_at": "t1",
            "record": {"outcome": {"status": status}}}


def score(stop_id, condition):
    return {"stop_id": stop_id, "photos": [], "scorer": {"model": "s"}, "condition": condition, "has_shelter": 0.1,
            "shelter": None, "has_seating": 0.9, "seating": 0.75, "waiting_area": 0.5, "accessibility": 0.25,
            "has_lamp": 0.2, "stop_visible": 0.9, "answers": {}, "seconds": 1.0}


@pytest.fixture
def run(tmp_path):
    store = RunStore(tmp_path / "r", create=True)
    store.add_stops(STOPS)
    sha = store.put_media(b"jpeg")
    photo = {"idx": 1, "media": sha, "toward": "stop_photo", "pano_id": "p", "date": "2025-04", "heading": CAMERA[2],
             "fov": 50.0, "pitch": 0.0, "width": 640, "height": 640, "lat": CAMERA[0], "lon": CAMERA[1]}
    store.put_exploration(exploration("f1", "found", [sha]), [photo], [])
    store.put_score(score("f1", 0.8))
    store.put_exploration(exploration("f2", "found", [sha]), [photo], [])
    store.put_score(score("f2", 0.2))
    store.put_exploration(exploration("f3", "not_found"), [], [])
    yield store
    store.close()


def sheet(run):
    book = load_workbook(io.BytesIO(workbook_bytes(rows(run))))
    ws = book[L.SHEET_RANKING]
    header = [c.value for c in ws[1]]
    return book, ws, [dict(zip(header, [c for c in r])) for r in ws.iter_rows(min_row=2)]


def test_ranking_worst_first_then_review(run):
    _, _, data = sheet(run)
    ids = [r[L.RANKING_HEADERS["stop_id"]].value for r in data]
    assert ids == ["f2", "f1", "f3", "f4"]
    rank = L.RANKING_HEADERS["rank"]
    assert [r[rank].value for r in data] == [1, 2, None, None]
    review = L.RANKING_HEADERS["needs_review"]
    assert [r[review].value for r in data] == [L.NO, L.NO, L.YES, L.YES]
    assert data[2][L.RANKING_HEADERS["review_reason"]].value.startswith("the explorer did not find")


def test_scores_are_readable(run):
    _, _, data = sheet(run)
    worst = data[0]
    assert worst[L.RANKING_HEADERS["condition"]].value == 20
    assert worst[L.RANKING_HEADERS["level"]].value == "Very poor"
    assert worst[L.RANKING_HEADERS["shelter"]].value == L.MISSING_ELEMENT
    assert worst[L.RANKING_HEADERS["seating"]].value == 75
    assert worst[L.RANKING_HEADERS["missing"]].value == "Shelter, Street lamp"


def test_position_basis_and_links(run):
    _, _, data = sheet(run)
    found, estimated = data[0], data[2]
    assert found[L.RANKING_HEADERS["position"]].value == L.POSITION_FOUND
    assert (found[L.RANKING_HEADERS["lat"]].value, found[L.RANKING_HEADERS["lon"]].value) == (41.9, 12.5)
    assert found[L.RANKING_HEADERS["found_from_gtfs_m"]].value is not None
    assert found[L.RANKING_HEADERS["maps"]].hyperlink.target == "https://www.google.com/maps/search/?api=1&query=41.900000,12.500000"
    assert found[L.RANKING_HEADERS["street_view"]].hyperlink.target == (
        "https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=41.899800,12.499800&heading=45.0")
    assert estimated[L.RANKING_HEADERS["position"]].value == L.POSITION_ESTIMATED
    assert estimated[L.RANKING_HEADERS["found_from_gtfs_m"]].value is None
    assert (estimated[L.RANKING_HEADERS["lat"]].value, estimated[L.RANKING_HEADERS["lon"]].value) == (41.903, 12.5)
    assert estimated[L.RANKING_HEADERS["street_view"]].hyperlink.target == (
        "https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=41.903000,12.500000")


def test_sheet_layout(run):
    book, ws, _ = sheet(run)
    assert ws.freeze_panes == "A2" and ws.auto_filter.ref
    assert book.sheetnames == [L.SHEET_RANKING, L.SHEET_TECHNICAL]
    technical = [c.value for c in book[L.SHEET_TECHNICAL][1]]
    assert L.TECHNICAL_HEADERS["explorer_model"] in technical and L.TECHNICAL_HEADERS["explorer_model"] not in [
        c.value for c in ws[1]]


def test_street_view_without_photo_uses_stop_position():
    d = {"gtfs_lat": 1.0, "gtfs_lon": 2.0, "lat": 3.0, "lon": 4.0, "camera_lat": None}
    assert street_view_link(d).endswith("viewpoint=3.000000,4.000000")


def test_export_phase_writes_xlsx_next_to_csv(run):
    path, _ = write_results(run)
    assert (run.root / "results.xlsx").is_file() and path.endswith("results.csv")
