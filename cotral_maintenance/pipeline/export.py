import csv
import io
import json
import math

from ..fileutils import write_atomic
from ..geo import distance_m
from ..runstore import SCORE_COLUMNS, RunStore, media_path
from ..scorer.questions import missing
from .export_xlsx import workbook_bytes

VISIBLE_MIN = 0.5
COLUMNS = ("rank", "stop_id", "name", "needs_review", "review_reason", *SCORE_COLUMNS, "missing", "status", "evidence",
           "plate_text", "lat", "lon", "found_from_gtfs_m", "position_basis", "scan_date", "start_source",
           "start_lat", "start_lon", "gtfs_lat", "gtfs_lon", "stop_photos", "explore_reason", "explorer_model",
           "scorer_model", "ingest_version", "explore_version", "score_version")


def rows(run: RunStore, stop_id: str | None = None) -> list[dict]:
    out = []
    for r in run.query("""
        SELECT s.stop_id, s.name, s.gtfs_lat, s.gtfs_lon, st.source AS start_source, st.lat AS start_lat,
               st.lon AS start_lon, e.status, e.reason AS explore_reason, e.lat, e.lon, e.evidence, e.plate_text,
               e.position_basis, e.scan_date, e.finished_at, e.seconds AS explore_seconds, e.stop_photos, e.explorer, sc.scorer, st.version AS ingest_version,
               e.version AS explore_version, sc.version AS score_version,
               """ + ", ".join(f"sc.{c}" for c in SCORE_COLUMNS) + """
        FROM stops s LEFT JOIN starts st USING (stop_id) LEFT JOIN explorations e USING (stop_id)
        LEFT JOIN scores sc USING (stop_id) WHERE (? IS NULL OR s.stop_id = ?) ORDER BY s.position""",
                       (stop_id, stop_id)):
        d = dict(r)
        photos = json.loads(d.pop("stop_photos") or "[]")
        d["stop_photos"] = ";".join(media_path(run.root, p).relative_to(run.root).as_posix() for p in photos)
        d["camera_lat"], d["camera_lon"], d["camera_heading"] = _camera(run, d["stop_id"], photos)
        d["explorer_model"] = json.loads(d.pop("explorer"))["model"] if d.get("explorer") else None
        d["scorer_model"] = json.loads(d.pop("scorer"))["model"] if d.get("scorer") else None
        if d["lat"] is not None:
            d["found_from_gtfs_m"] = round(distance_m(d["gtfs_lat"], d["gtfs_lon"], d["lat"], d["lon"]), 1)
        d["missing"] = ";".join(missing(d)) if d["condition"] is not None else None
        d["needs_review"], d["review_reason"] = _review(d)
        out.append(d)
    ranked = sorted((d for d in out if not d["needs_review"]), key=lambda d: d["condition"])
    for i, d in enumerate(ranked, 1):
        d["rank"] = i
    return ranked + [d for d in out if d["needs_review"]]


def _camera(run: RunStore, stop_id: str, photos: list[str]) -> tuple[float | None, float | None, float | None]:
    for sha in photos:
        for r in run.query("SELECT lat, lon, heading FROM photos WHERE stop_id = ? AND media = ?", (stop_id, sha)):
            return r["lat"], r["lon"], r["heading"]
    return None, None, None


def _review(d: dict) -> tuple[bool, str]:
    if d["status"] is None:
        return True, "not explored yet"
    if d["status"] != "found":
        text = {"not_found": "the explorer did not find the stop", "no_imagery": "no recent Street View",
                "error": "the search failed"}.get(d["status"], d["status"])
        reason = (d.get("explore_reason") or "").removeprefix("the explorer ended: ")
        return True, f"{text} ({reason})" if reason and d["status"] != "no_imagery" else text
    if d["condition"] is None:
        return True, "not scored yet"
    if d["stop_visible"] is not None and d["stop_visible"] < VISIBLE_MIN:
        return True, "the scorer does not see the stop in its photos"
    return False, ""


def write_results(run: RunStore) -> tuple[str, int]:
    data = rows(run)
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=COLUMNS, extrasaction="ignore")
    writer.writeheader()
    for d in data:
        writer.writerow({k: ("" if v is None or (isinstance(v, float) and math.isnan(v)) else v)
                         for k, v in d.items()})
    path = run.root / "results.csv"
    write_atomic(path, buffer.getvalue().encode("utf-8"))
    write_atomic(run.root / "results.xlsx", workbook_bytes(data))
    write_atomic(run.root / "versions.json", json.dumps(versions(run), indent=1, ensure_ascii=False).encode("utf-8"))
    return str(path), len(data)


def versions(run: RunStore) -> dict:
    return {"phases": run.versions_summary(), "versions": run.version_details(),
            "invocations": [{**dict(r), **{k: json.loads(r[k]) if r[k] else None
                                           for k in ("host", "args", "git", "versions", "counts")}}
                            for r in run.query("SELECT * FROM invocations ORDER BY seq")]}
