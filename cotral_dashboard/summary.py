from cotral_maintenance.pipeline import export_labels as L
from cotral_maintenance.pipeline.export import rows
from cotral_maintenance.pipeline.export_xlsx import ELEMENT_COLUMNS, element, level, maps_link, position, score, street_view_link
from cotral_maintenance.runstore import RunStore

from .schemas import ElementScore, StopScore, StopSummary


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
                                     level=None if number is None else level(number), absent=absent))
    return StopScore(condition=points, level=level(points) or "", elements=elements,
                     missing=[L.MISSING_NAMES[m] for m in d["missing"].split(";")] if d.get("missing") else [],
                     needs_review=bool(d["needs_review"]), review_reason=d["review_reason"] or None)
