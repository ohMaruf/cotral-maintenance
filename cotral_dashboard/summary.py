from cotral_maintenance.pipeline import export_labels as L
from cotral_maintenance.pipeline.export import rows
from cotral_maintenance.pipeline.export_xlsx import ELEMENT_COLUMNS, element, grade_level, level, maps_link, position, score, street_view_link
from cotral_maintenance.runstore import RunStore

from .schemas import ElementScore, ResultRow, StopScore, StopSummary


def stop_summary(run: RunStore, stop_id: str) -> StopSummary | None:
    found = rows(run, stop_id)
    if not found:
        return None
    d = found[0]
    lat, lon, exact = position(d)
    return StopSummary(
        scan_date=d.get("scan_date"), position_exact=exact, maps_url=maps_link(lat, lon),
        street_view_url=street_view_link(d), score=_score(d))


def _score(d: dict) -> StopScore | None:
    points = score(d.get("condition"))
    if points is None:
        return None
    elements = []
    for key in ELEMENT_COLUMNS:
        value = element(d, key)
        absent = value == L.MISSING_ELEMENT
        number = None if absent else value
        elements.append(ElementScore(key=key, label=L.ELEMENT_NAMES[key], points=number,
                                     level=None if number is None else grade_level(number), absent=absent))
    return StopScore(condition=points, level=level(points) or "", elements=elements,
                     missing=[L.MISSING_NAMES[m] for m in d["missing"].split(";")] if d.get("missing") else [],
                     needs_review=bool(d["needs_review"]), review_reason=d["review_reason"] or None)


def result_rows(run: RunStore) -> list[ResultRow]:
    return [ResultRow(
        stop_id=d["stop_id"], name=d["name"], status=d["status"], condition=score(d.get("condition")),
        level=level(score(d.get("condition"))),
        missing=[L.MISSING_NAMES[m] for m in d["missing"].split(";")] if d.get("missing") else [],
        needs_review=bool(d["needs_review"]), review_reason=d["review_reason"] or None,
        from_gtfs_m=d.get("found_from_gtfs_m"), finished_at=d.get("finished_at"),
        seconds=d.get("explore_seconds"))
        for d in rows(run) if d["status"] is not None]
