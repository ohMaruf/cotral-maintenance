import re
from typing import Any

from cotral_maintenance.runstore import RunStore

from .schemas import ExplorationSummary, Outcome, Photo

Record = dict[str, Any]
SHA = re.compile(r"[0-9a-f]{64}")

SUMMARY_SQL = """
    SELECT e.stop_id, s.name, s.gtfs_lat, s.gtfs_lon, e.status, e.reason, e.lat, e.lon, e.evidence, e.turns,
           e.seconds, e.finished_at,
           (SELECT COUNT(*) FROM photos p WHERE p.stop_id = e.stop_id) AS photos,
           COALESCE(json_extract(e.record, '$.outcome.close_up'), json_extract(e.stop_photos, '$[0]'),
                    (SELECT p.media FROM photos p WHERE p.stop_id = e.stop_id ORDER BY p.idx DESC LIMIT 1)) AS cover
    FROM explorations e JOIN stops s USING (stop_id)
    {where} ORDER BY e.finished_at DESC, e.stop_id LIMIT ?"""


def media_url(sha: str) -> str:
    return f"/api/media/{sha}"


def _summary(row) -> ExplorationSummary:
    return ExplorationSummary(
        stop_id=row["stop_id"], name=row["name"], status=row["status"], reason=row["reason"], lat=row["lat"],
        lon=row["lon"], gtfs_lat=row["gtfs_lat"], gtfs_lon=row["gtfs_lon"], evidence=row["evidence"],
        turns=row["turns"], seconds=row["seconds"], finished_at=row["finished_at"], photos=row["photos"],
        cover_url=media_url(row["cover"]) if row["cover"] else None)


def summaries(run: RunStore, status: str | None = None, q: str | None = None, limit: int = 200) -> list[ExplorationSummary]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("e.status = ?")
        params.append(status)
    if q and q.strip():
        needle = q.strip().lower()
        clauses.append("(instr(lower(e.stop_id), ?) > 0 OR instr(lower(s.name), ?) > 0)")
        params += [needle, needle]
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return [_summary(r) for r in run.query(SUMMARY_SQL.format(where=where), (*params, limit))]


def summary(run: RunStore, stop_id: str) -> ExplorationSummary | None:
    rows = run.query(SUMMARY_SQL.format(where="WHERE e.stop_id = ?"), (stop_id, 1))
    return _summary(rows[0]) if rows else None


def statuses(run: RunStore) -> dict[str, str]:
    return {r["stop_id"]: r["status"] for r in run.query("SELECT stop_id, status FROM explorations")}


def status_counts(run: RunStore) -> dict[str, int]:
    return {r["status"]: r["n"] for r in run.query("SELECT status, COUNT(*) AS n FROM explorations GROUP BY status")}


def stored_photos(run: RunStore, stop_id: str, stop_photos: set[str], sky_photos: set[str] = frozenset()) -> list[Photo]:
    rows = run.query("SELECT * FROM photos WHERE stop_id = ? ORDER BY idx", (stop_id,))
    return [Photo(index=r["idx"], url=media_url(r["media"]), pano_id=r["pano_id"], date=r["date"], heading=r["heading"],
                  fov=r["fov"], pitch=r["pitch"], width=r["width"], height=r["height"], lat=r["lat"], lon=r["lon"],
                  toward=r["toward"], stop_photo=r["media"] in stop_photos, sky_photo=r["media"] in sky_photos)
            for r in rows]


def outcome_of(record: Record | None) -> Outcome | None:
    raw = (record or {}).get("outcome")
    if not isinstance(raw, dict) or not isinstance(raw.get("status"), str):
        return None
    return Outcome(status=raw["status"], reason=raw.get("reason"), lat=raw.get("lat"), lon=raw.get("lon"),
                   evidence=raw.get("evidence"), plate_text=raw.get("plate_text"))


def sky_of(record: Record | None) -> set[str]:
    sky = ((record or {}).get("outcome") or {}).get("sky_photos")
    return {s for s in sky if isinstance(s, str)} if isinstance(sky, list) else set()


def aerial_sha(record: Record | None) -> str | None:
    aerial = (record or {}).get("aerial")
    return aerial if isinstance(aerial, str) and SHA.fullmatch(aerial) else None
