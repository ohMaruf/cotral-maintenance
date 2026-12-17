import io
import re

from openpyxl import load_workbook

from .conftest import store_exploration

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def test_results_download(view_client, run):
    store_exploration(run)
    response = view_client.get("/api/results.xlsx")
    assert response.status_code == 200
    assert response.headers["content-type"] == XLSX
    disposition = response.headers["content-disposition"]
    assert re.fullmatch(r'attachment; filename="cotral-run-\d{4}-\d{2}-\d{2}\.xlsx"', disposition)
    sheet = load_workbook(io.BytesIO(response.content)).worksheets[0]
    assert sheet.max_row == 7


def test_results_download_with_router(router_client):
    assert router_client.get("/api/results.xlsx").status_code == 200


def test_results_list(view_client, run):
    assert view_client.get("/api/results").json() == []
    store_exploration(run)
    store_exploration(run, "s4", "not_found")
    rows = {r["stop_id"]: r for r in view_client.get("/api/results").json()}
    assert set(rows) == {"s4", "s5"}
    assert rows["s5"]["status"] == "found"
    assert rows["s5"]["condition"] is None
    assert rows["s5"]["needs_review"] is True
    assert rows["s5"]["review_reason"] == "not scored yet"
    assert rows["s5"]["from_gtfs_m"] is not None
    assert rows["s5"]["finished_at"]
    assert rows["s4"]["status"] == "not_found"
    assert rows["s4"]["from_gtfs_m"] is None


def test_results_list_with_router(router_client):
    assert router_client.get("/api/results").status_code == 200
