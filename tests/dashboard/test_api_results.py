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
