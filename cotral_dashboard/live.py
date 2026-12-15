import json
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote

from .schemas import AgentEvent
from .transcript import events_of, parse_lines

Record = dict[str, Any]
STOP_ID = re.compile(r"[\w][\w.-]*")
IMAGE_SUFFIXES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}
Signature = tuple[tuple[int, int] | None, tuple[int, int] | None]


def live_url(stop_id: str, relative: str) -> str:
    return f"/api/live/{stop_id}/{quote(relative, safe='/')}"


def media_type(path: Path) -> str:
    return IMAGE_SUFFIXES[path.suffix.lower()]


def photos_of(record: Record | None) -> list[Record]:
    photos = (record or {}).get("photos")
    if not isinstance(photos, list):
        return []
    return [p for p in photos if isinstance(p, dict) and isinstance(p.get("index"), int)]


@dataclass(frozen=True)
class LiveSnapshot:
    stop_id: str
    record: Record | None
    lines: list[Record]
    events: list[AgentEvent]
    signature: Signature

    @property
    def photos(self) -> list[Record]:
        return photos_of(self.record)


def _stat(path: Path) -> tuple[int, int] | None:
    try:
        info = path.stat()
    except OSError:
        return None
    return info.st_mtime_ns, info.st_size


class LiveWork:
    def __init__(self, root: Path) -> None:
        self.work = root / "work"
        self._lock = threading.Lock()
        self._cache: dict[str, LiveSnapshot] = {}
        self._last_good: dict[str, Record] = {}

    def stop_ids(self) -> list[str]:
        if not self.work.is_dir():
            return []
        found = sorted(p.name for p in self.work.iterdir()
                       if p.is_dir() and ((p / "record.json").is_file() or (p / "transcript.jsonl").is_file())
                       and STOP_ID.fullmatch(p.name))
        with self._lock:
            for gone in set(self._cache) - set(found):
                self._cache.pop(gone, None)
                self._last_good.pop(gone, None)
        return found

    def folder(self, stop_id: str) -> Path | None:
        return self.work / stop_id if STOP_ID.fullmatch(stop_id) and stop_id not in (".", "..") else None

    def snapshot(self, stop_id: str) -> LiveSnapshot | None:
        folder = self.folder(stop_id)
        if folder is None or not folder.is_dir():
            return None
        signature = (_stat(folder / "record.json"), _stat(folder / "transcript.jsonl"))
        if signature == (None, None):
            return None
        with self._lock:
            cached = self._cache.get(stop_id)
            if cached is not None and cached.signature == signature:
                return cached
        record = self._record(stop_id, folder)
        try:
            text = (folder / "transcript.jsonl").read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        lines = parse_lines(text)
        known = {p["index"] for p in photos_of(record)}
        snapshot = LiveSnapshot(stop_id, record, lines, events_of(lines, known or None), signature)
        with self._lock:
            self._cache[stop_id] = snapshot
        return snapshot

    def _record(self, stop_id: str, folder: Path) -> Record | None:
        path = folder / "record.json"
        if not path.is_file():
            return None
        try:
            parsed = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            parsed = None
        with self._lock:
            if isinstance(parsed, dict):
                self._last_good[stop_id] = parsed
                return parsed
            return self._last_good.get(stop_id)

    def file(self, stop_id: str, relative: str) -> Path | None:
        folder = self.folder(stop_id)
        path = Path(relative)
        if folder is None or path.suffix.lower() not in IMAGE_SUFFIXES or path.is_absolute() or ".." in path.parts:
            return None
        resolved = (folder / path).resolve()
        return resolved if resolved.is_relative_to(folder.resolve()) and resolved.is_file() else None

    def maps(self, stop_id: str) -> list[str]:
        folder = self.folder(stop_id)
        if folder is None or not (folder / "maps").is_dir():
            return []
        images = [p for p in (folder / "maps").iterdir() if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES]
        ordered = sorted(images, key=lambda p: (p.stat().st_mtime_ns, p.name))
        return [str(p.relative_to(folder)) for p in ordered]
