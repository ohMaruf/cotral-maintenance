import io

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from . import export_labels as L

MAPS_URL = "https://www.google.com/maps/search/?api=1&query={lat:.6f},{lon:.6f}"
STREET_VIEW_URL = "https://www.google.com/maps/@?api=1&map_action=pano&viewpoint={lat:.6f},{lon:.6f}"
ELEMENT_COLUMNS = ("shelter", "seating", "waiting_area", "accessibility")
HEADER_FILL = PatternFill("solid", start_color="1F3864")
HEADER_FONT = Font(bold=True, color="FFFFFF")
LINK_FONT = Font(color="0563C1", underline="single")
WIDTHS = {"name": 34, "review_reason": 46, "missing": 24, "position": 44, "found_from_gtfs_m": 26, "maps": 22,
          "street_view": 22, "condition": 18, "stop_photos": 40}


def score(value: float | None) -> int | None:
    return None if value is None else round(value * L.TOP_SCORE)


def element_grade(value: float | None) -> int | None:
    return None if value is None else round(value * L.TOP_GRADE)


def level(points: int | None) -> str | None:
    return None if points is None else next(name for limit, name in L.LEVELS if points < limit)


def position(d: dict) -> tuple[float, float, bool]:
    if d.get("lat") is not None:
        return d["lat"], d["lon"], True
    return d["gtfs_lat"], d["gtfs_lon"], False


def maps_link(lat: float, lon: float) -> str:
    return MAPS_URL.format(lat=lat, lon=lon)


def street_view_link(d: dict) -> str:
    lat, lon, found = position(d)
    if found and d.get("camera_lat") is not None:
        url = STREET_VIEW_URL.format(lat=d["camera_lat"], lon=d["camera_lon"])
        return f"{url}&heading={round(d['camera_heading'], 1)}"
    return STREET_VIEW_URL.format(lat=lat, lon=lon)


def element(d: dict, name: str) -> int | str | None:
    if name in ("shelter", "seating") and d.get(f"has_{name}") is not None and d[f"has_{name}"] < 0.5:
        return L.MISSING_ELEMENT
    return element_grade(d.get(name))


def grade_level(grade: int) -> str:
    return L.GRADE_NAMES[grade]


def ranking_row(d: dict) -> dict:
    lat, lon, found = position(d)
    points = score(d.get("condition"))
    return {
        "rank": d.get("rank"), "stop_id": d["stop_id"], "name": d["name"], "condition": points,
        "level": level(points), **{k: element(d, k) for k in ELEMENT_COLUMNS},
        "missing": ", ".join(L.MISSING_NAMES[m] for m in d["missing"].split(";")) if d.get("missing") else None,
        "needs_review": L.YES if d["needs_review"] else L.NO, "review_reason": d["review_reason"] or None,
        "lat": round(lat, 6), "lon": round(lon, 6), "position": L.POSITION_FOUND if found else L.POSITION_ESTIMATED,
        "found_from_gtfs_m": d.get("found_from_gtfs_m"),
        "maps": (L.LINK_MAPS, maps_link(lat, lon)), "street_view": (L.LINK_STREET_VIEW, street_view_link(d)),
    }


def write_sheet(sheet: Worksheet, headers: dict[str, str], rows: list[dict]) -> None:
    sheet.append(list(headers.values()))
    for r in rows:
        sheet.append([None if isinstance(r.get(k), tuple) else r.get(k) for k in headers])
        for column, key in enumerate(headers, 1):
            if isinstance(r.get(key), tuple):
                label, url = r[key]
                cell = sheet.cell(row=sheet.max_row, column=column, value=label)
                cell.hyperlink = url
                cell.font = LINK_FONT
    for cell in sheet[1]:
        cell.fill, cell.font = HEADER_FILL, HEADER_FONT
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    for column, key in enumerate(headers, 1):
        sheet.column_dimensions[get_column_letter(column)].width = WIDTHS.get(key, 16)
    sheet.row_dimensions[1].height = 45
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions


def build_workbook(data: list[dict]) -> Workbook:
    book = Workbook()
    ranking = book.active
    ranking.title = L.SHEET_RANKING
    write_sheet(ranking, L.RANKING_HEADERS, [ranking_row(d) for d in data])
    write_sheet(book.create_sheet(L.SHEET_TECHNICAL), L.TECHNICAL_HEADERS, data)
    return book


def workbook_bytes(data: list[dict]) -> bytes:
    buffer = io.BytesIO()
    build_workbook(data).save(buffer)
    return buffer.getvalue()
