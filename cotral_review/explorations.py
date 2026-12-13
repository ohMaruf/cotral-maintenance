
import json
import logging
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from cotral_maintenance.geo import distance_m
from cotral_maintenance.runstore import RunStore, RunStoreError

from .explore_schemas import (
    AlongLimits, Exploration, ExplorationCandidate, ExplorationEvent, ExplorationPhoto, ExplorationSummary,
    Harness, HarnessVersion, Position, PositionKind, RawExchange, UNVERSIONED,
)
from .live import LiveWork
from .media import COPYRIGHT, photo_file
from .osm_lookup import OsmLookup
from .positions import Coords, PositionIndex

logger = logging.getLogger(__name__)

Record = dict[str, Any]
LABELS: dict[PositionKind, str] = {
    "gtfs": "GTFS", "places": "Places", "verified": "Verified", "estimate": "Submitted position",
}

SUMMARY_SQL = """
    SELECT e.stop_id, s.name, s.gtfs_lat, s.gtfs_lon, e.status, e.reason, e.lat, e.lon, e.scan_date, e.explorer,
           e.harness, e.billed_static, e.billed_tiles, e.turns, e.seconds, e.started_at, e.finished_at,
           json_extract(e.record, '$.budget', '$.max_photos', '$.starts[0].kind') AS extras,
           COALESCE(json_array_length(e.record, '$.events'), 0) AS events,
           (SELECT COUNT(*) FROM photos p WHERE p.stop_id = e.stop_id) AS photos, st.source AS start_source
    FROM explorations e JOIN stops s USING (stop_id) LEFT JOIN starts st USING (stop_id)
    {where} ORDER BY s.position"""


class UnknownRun(Exception):
    """No exploration for the stop id."""


class UnknownLayout(Exception):
    """The exploration's record does not match its layout."""


def version_order(version: str) -> tuple[int, tuple[int, ...], str]:
    try:
        return 1, tuple(int(part) for part in version.split(".")), version
    except ValueError:
        return 0, (), version


def photo_url(stop_id: str, file: str) -> str:
    return f"/api/explorations/{stop_id}/photos/{file}"


def media_url(stop_id: str, sha: str) -> str:
    return f"/api/explorations/{stop_id}/media/{sha}.jpg"


def live_url(stop_id: str, file: str) -> str:
    return f"/api/explorations/{stop_id}/live/{file}"


def first_line(text: str) -> str:
    return text.strip().splitlines()[0] if text.strip() else ""


def _harness(harness: Record, explorer: Record) -> Harness:
    git = harness.get("git") or {}
    confirmer = explorer.get("confirmer")
    return Harness(
        version=harness.get("version") or UNVERSIONED, git_commit=git.get("commit"), git_dirty=git.get("dirty"),
        prompt_sha256=harness.get("prompt_sha256"), explorer_model=explorer.get("model"),
        confirmer_model=confirmer if isinstance(confirmer, str) else None)


def _positions(gtfs: Coords, places: Coords | None, verified: Coords | None, found: Coords | None) -> list[Position]:
    wanted: list[tuple[PositionKind, Coords | None]] = [
        ("gtfs", gtfs), ("places", places), ("verified", verified), ("estimate", found)]
    return [
        Position(kind=kind, lat=c[0], lon=c[1], label=LABELS[kind],
                 error_m=None if verified is None or kind == "verified" else distance_m(*c, *verified))
        for kind, c in wanted if c is not None
    ]


def _photo(url: str, p: Record, opening: list[str]) -> ExplorationPhoto:
    return ExplorationPhoto(
        index=p["index"], url=url, pano_id=p["pano_id"],
        lat=p["lat"], lon=p["lon"], date=p.get("date"), heading=p["heading"], fov=p["fov"], pitch=p["pitch"],
        along_m=p["along"], right_m=p["offset"], toward=p["toward"], opening=p["file"] in opening,
        copyright=COPYRIGHT, billed=p.get("billed"), width=p.get("width"), height=p.get("height"),
        shot=p.get("shot") or 0, parent=p.get("parent"), source=p.get("source") or "static",
        tiles=p.get("tiles") or 0,
    )


def _candidate(c: Record) -> ExplorationCandidate:
    return ExplorationCandidate(
        index=c["index"], kind=c["kind"], lat=c["lat"], lon=c["lon"], along_m=c["along"], right_m=c["offset"],
        status=c["status"], evidence=c.get("evidence") or None, basis=c.get("basis", ""),
        checklist=dict(c.get("checklist") or {}), confirmer_note=c.get("confirmer_note") or "",
        confirm_photo=c.get("confirm_photo"),
    )


def _call_name(call: Any) -> str | None:
    if not isinstance(call, dict):
        return None
    name = call.get("name") or (call.get("function") or {}).get("name")
    return name if isinstance(name, str) else None


def _call_arguments(call: Any) -> Any:
    arguments = call.get("arguments") if "arguments" in call else (call.get("function") or {}).get("arguments")
    try:
        return json.loads(arguments) if isinstance(arguments, str) else arguments
    except ValueError:
        return arguments


def _pending_calls(lines: list[Record], recorded_after: int) -> list[Any]:
    turns = [line for line in lines if "tool" not in line and "turn" in line]
    if not turns:
        return []
    last = turns[-1]
    done = sum(1 for line in lines if "tool" in line and line.get("turn") == last["turn"])
    calls = [c for c in last.get("tool_calls") or [] if _call_name(c)]
    return calls[done + recorded_after:]


PAIRING_SECONDS = 2.0


def _moment(text: Any) -> float | None:
    try:
        moment = datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None
    return (moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)).timestamp()


def _match(waiting: list[Record], line: Record) -> int | None:
    seen = _moment(line.get("at"))
    for i, e in enumerate(waiting):
        if e["tool"] != line["tool"]:
            continue
        happened = _moment(e.get("at"))
        if seen is None or happened is None or abs(seen - happened) <= PAIRING_SECONDS:
            return i
    return None


def _events(recorded: list[Record], lines: list[Record], by_file: dict[str, int],
            image_url: Callable[[str], str] | None = None, live: bool = False) -> list[ExplorationEvent]:
    events: list[ExplorationEvent] = []
    used = budget_used = 0

    def add(kind: str, summary: str, error: str | None, files: list[str], photos_used: int | None,
            request: Any, response: Any, spent: int | None = None, pending: bool = False) -> None:
        nonlocal used, budget_used
        used = max(used, photos_used or 0)
        budget_used = max(budget_used, spent or 0)
        events.append(ExplorationEvent(
            seq=len(events) + 1, kind=kind, summary=summary, error=error,
            photos=[by_file[f] for f in files if f in by_file], photos_used=used, budget_used=budget_used,
            raw=RawExchange(request=request, response=response), pending=pending,
            images=[image_url(f) for f in files if f not in by_file] if image_url else []))

    def add_recorded(e: Record) -> None:
        error, result = e.get("error"), e.get("result")
        add(e["tool"], f"ERROR: {error}" if error else first_line(result or ""), error, e.get("photos") or [],
            e.get("photos_used"), e.get("args"), error if error else result, e.get("budget_used"))

    waiting = list(recorded)
    for line in lines:
        if "tool" in line:
            match = _match(waiting, line)
            if match is not None:
                for skipped in waiting[:match]:
                    add_recorded(skipped)
                add_recorded(waiting[match])
                del waiting[:match + 1]
            continue
        for key in ("reasoning", "content"):
            text = line.get(key)
            if isinstance(text, str) and text.strip():
                add("thought", text.strip(), None, [], None, None, text.strip())
    leftover = len(waiting)
    for rest in waiting:
        add_recorded(rest)
    if live:
        for call in _pending_calls(lines, leftover):
            add(_call_name(call) or "", "running…", None, [], None, _call_arguments(call), None, pending=True)
    return events


def _transcript(text: str | None) -> list[Record]:
    lines = []
    for raw in (text or "").splitlines():
        try:
            line = json.loads(raw)
        except ValueError:
            continue
        if isinstance(line, dict):
            lines.append(line)
    return lines


def _report(lines: list[Record]) -> str | None:
    turns = [line for line in lines if "tool" not in line and "turn" in line and "finish" in line]
    last = turns[-1] if turns else {}
    content = last.get("content")
    return content.strip() if isinstance(content, str) and content.strip() and not last.get("tool_calls") else None


def _seconds_since(started_at: str) -> float:
    try:
        started = datetime.fromisoformat(started_at)
    except ValueError:
        return 0.0
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    return max(0.0, (datetime.now(timezone.utc) - started).total_seconds())


class ExplorationRepository:
    def __init__(self, run: RunStore, positions: PositionIndex, osm: OsmLookup) -> None:
        self.run = run
        self.positions = positions
        self.osm = osm
        self.live = LiveWork(run.root)

    def list(self, harness: str | None = None) -> list[ExplorationSummary]:
        live = self._live_summaries()
        taken = {s.stop_id for s in live}
        return live + [s for s in self._finished(harness) if s.stop_id not in taken]

    def _finished(self, harness: str | None = None) -> list[ExplorationSummary]:
        summaries = [self._summary(r) for r in self.run.query(SUMMARY_SQL.format(where=""))]
        return [s for s in summaries if harness is None or s.harness.version == harness]

    def _live_summaries(self) -> list[ExplorationSummary]:
        summaries = []
        for stop_id in self.live.stop_ids():
            record = self.live.record(stop_id)
            if record is None:
                continue
            try:
                summaries.append(self._live_summary(stop_id, record, self.live.lines(stop_id)))
            except (KeyError, TypeError, ValueError, IndexError, AttributeError, RunStoreError):
                logger.warning("live exploration of %s does not match its layout", stop_id, exc_info=True)
        return sorted(summaries, key=lambda s: s.started_at, reverse=True)

    def harness_versions(self) -> list[HarnessVersion]:
        counts: dict[str, int] = {}
        for summary in self._finished():
            counts[summary.harness.version] = counts.get(summary.harness.version, 0) + 1
        return [HarnessVersion(version=v, runs=counts[v]) for v in sorted(counts, key=version_order, reverse=True)]

    def get(self, stop_id: str) -> Exploration:
        live = self.live.record(stop_id)
        if live is not None:
            try:
                lines = self.live.lines(stop_id)
                return self._detail(self._live_summary(stop_id, live, lines), live, lines, None, live=True)
            except (KeyError, TypeError, ValueError, IndexError, AttributeError, RunStoreError) as error:
                raise UnknownLayout(f"the live record of {stop_id} does not match its layout: {error!r}") from error
        rows = self.run.query(SUMMARY_SQL.format(where="WHERE e.stop_id = ?"), (stop_id,))
        row = self.run.exploration(stop_id)
        if not rows or row is None:
            raise UnknownRun(stop_id)
        try:
            lines = _transcript(next(iter(self.run.query(
                "SELECT lines FROM transcripts WHERE stop_id = ?", (stop_id,))), {"lines": None})["lines"])
            found = (row["lat"], row["lon"]) if row["lat"] is not None else None
            return self._detail(self._summary(rows[0]), row["record"], lines, found)
        except (KeyError, TypeError, ValueError, IndexError) as error:
            raise UnknownLayout(f"the record of {stop_id} does not match its layout: {error!r}") from error

    def photo_path(self, stop_id: str, file: str) -> Path | None:
        row = self.run.exploration(stop_id)
        if row is None:
            raise UnknownRun(stop_id)
        taken = {r["media"] for r in self.run.query("SELECT media FROM photos WHERE stop_id = ?", (stop_id,))}
        return photo_file(self.run, taken | set(row["stop_photos"]), file)

    def media_path(self, stop_id: str, file: str) -> Path | None:
        row = self.run.exploration(stop_id)
        if row is None:
            raise UnknownRun(stop_id)
        referenced = {f for e in row["record"].get("events") or [] for f in e.get("photos") or []}
        return photo_file(self.run, referenced, file)

    def live_file(self, stop_id: str, file: str) -> Path | None:
        return self.live.file(stop_id, file)

    def _live_summary(self, stop_id: str, record: Record, lines: list[Record]) -> ExplorationSummary:
        stop_record = record.get("stop") or {}
        name = stop_record.get("name") or self.run.stop(stop_id)["name"]
        budget = record.get("budget") if isinstance(record.get("budget"), dict) else {}
        used = budget.get("used") or {}
        billed = used.get("billed")
        starts = record.get("starts") or []
        start_kind = starts[0].get("kind") if starts else None
        if start_kind is None:
            start_kind = (self.run.start(stop_id) or {}).get("source")
        started_at = record.get("started_at") or ""
        gtfs = self._gtfs(stop_id, record)
        verified = self.positions.verified.get(stop_id)
        return ExplorationSummary(
            run_id=stop_id, stop_id=stop_id, name=name, outcome="exploring", outcome_reason=None, model=None,
            turns=sum(1 for line in lines if "turn" in line and "tool" not in line), seconds=_seconds_since(started_at),
            scan_date=None, photos=len(record.get("photos") or []), max_photos=record.get("max_photos") or 0,
            budget_unit="images", budget_used=used.get("images", 0), budget_max=budget.get("images", 0),
            zooms_used=used.get("zooms", 0), confirms_used=used.get("confirms", 0),
            billed_used=billed if isinstance(billed, int) else None, stop_photos_used=used.get("stop_photos", 0),
            harness=_harness(record.get("harness") or {}, {}), billed_static=0, billed_tiles=0,
            tiles_used=used.get("tiles") if "tiles" in budget else None, tiles_max=budget.get("tiles"),
            start_kind=start_kind, events=len(record.get("events") or []),
            err_gtfs_m=distance_m(*gtfs, *verified) if verified else None, err_found_m=None,
            started_at=started_at, finished_at=record.get("saved_at") or started_at, live=True)

    def _gtfs(self, stop_id: str, record: Record) -> Coords:
        stop = record.get("stop") or {}
        if "lat" in stop and "lon" in stop:
            return stop["lat"], stop["lon"]
        row = self.run.stop(stop_id)
        return row["gtfs_lat"], row["gtfs_lon"]

    def _summary(self, r) -> ExplorationSummary:
        budget, max_photos, start_kind = json.loads(r["extras"])
        budget = budget if isinstance(budget, dict) else {}
        used = budget.get("used") or {}
        billed = used.get("billed")
        gtfs: Coords = (r["gtfs_lat"], r["gtfs_lon"])
        found: Coords | None = (r["lat"], r["lon"]) if r["lat"] is not None else None
        verified = self.positions.verified.get(r["stop_id"])
        return ExplorationSummary(
            run_id=r["stop_id"], stop_id=r["stop_id"], name=r["name"], outcome=r["status"], outcome_reason=r["reason"],
            model=json.loads(r["explorer"]).get("model"), turns=r["turns"], seconds=r["seconds"],
            scan_date=r["scan_date"], photos=r["photos"], max_photos=max_photos or 0, budget_unit="images",
            budget_used=used.get("images", 0), budget_max=budget.get("images", 0), zooms_used=used.get("zooms", 0),
            confirms_used=used.get("confirms", 0), billed_used=billed if isinstance(billed, int) else None,
            stop_photos_used=used.get("stop_photos", 0),
            harness=_harness(json.loads(r["harness"]), json.loads(r["explorer"])),
            billed_static=r["billed_static"], billed_tiles=r["billed_tiles"],
            tiles_used=used.get("tiles") if "tiles" in budget else None, tiles_max=budget.get("tiles"),
            start_kind=start_kind or r["start_source"], events=r["events"],
            err_gtfs_m=distance_m(*gtfs, *verified) if verified else None,
            err_found_m=distance_m(*found, *verified) if verified and found else None,
            started_at=r["started_at"], finished_at=r["finished_at"])

    def _detail(self, summary: ExplorationSummary, record: Record, lines: list[Record], found: Coords | None,
                live: bool = False) -> Exploration:
        stop_id = summary.stop_id
        outcome = record.get("outcome") or {}
        gtfs = self._gtfs(stop_id, record)
        start = self.run.start(stop_id) or {}
        places = (start["lat"], start["lon"]) if start.get("source") == "places" else None
        photo_records = record.get("photos") or []
        opening = next((e.get("photos") or [] for e in record.get("events") or [] if e.get("tool") == "begin"), [])
        by_file = {p["file"]: p["index"] for p in photo_records}
        events = (_events(record.get("events") or [], lines, by_file, lambda f: live_url(stop_id, f), live=True)
                  if live else _events(record.get("events") or [], lines, by_file, lambda f: media_url(stop_id, f)))
        limits = record.get("limits") or [0.0, 0.0]
        photo_list = [
            _photo(live_url(stop_id, p["file"]) if live else photo_url(stop_id, f"{p['file']}.jpg"), p, opening)
            for p in photo_records]
        return Exploration(
            **summary.model_dump(),
            positions=_positions(gtfs, places, self.positions.verified.get(stop_id), found),
            osm_features=self.osm.near(*gtfs), limits=AlongLimits(along_from=limits[0], along_to=limits[1]),
            path=[(lat, lon) for lat, lon in record.get("path") or []],
            candidates=[_candidate(c) for c in record.get("candidates") or []], report=_report(lines),
            photo_list=photo_list, event_list=events, transcript=lines,
            stop_photos=[by_file[f] for f in outcome.get("stop_photos") or [] if f in by_file],
            close_up=by_file.get(outcome.get("close_up")),
        )
