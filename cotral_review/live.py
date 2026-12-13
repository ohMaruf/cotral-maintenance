
import json
import re
from pathlib import Path
from typing import Any

Record = dict[str, Any]
STOP_ID = re.compile(r"[\w][\w.-]*")
IMAGE_SUFFIXES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}


class LiveWork:
    def __init__(self, root: Path) -> None:
        self.work = root / "work"
        self._last_good: dict[str, Record] = {}

    def stop_ids(self) -> list[str]:
        if not self.work.is_dir():
            return []
        return sorted(p.name for p in self.work.iterdir() if p.is_dir() and (p / "record.json").is_file())

    def record(self, stop_id: str) -> Record | None:
        folder = self._folder(stop_id)
        if folder is None or not (folder / "record.json").is_file():
            self._last_good.pop(stop_id, None)
            return None
        try:
            parsed = json.loads((folder / "record.json").read_text(encoding="utf-8"))
        except (ValueError, OSError):
            return self._last_good.get(stop_id)
        if not isinstance(parsed, dict):
            return self._last_good.get(stop_id)
        self._last_good[stop_id] = parsed
        return parsed

    def lines(self, stop_id: str) -> list[Record]:
        folder = self._folder(stop_id)
        try:
            text = (folder / "transcript.jsonl").read_text(encoding="utf-8", errors="replace") if folder else ""
        except OSError:
            text = ""
        lines = []
        for raw in text.splitlines():
            try:
                line = json.loads(raw)
            except ValueError:
                continue
            if isinstance(line, dict):
                lines.append(line)
        return lines

    def file(self, stop_id: str, relative: str) -> Path | None:
        folder = self._folder(stop_id)
        path = Path(relative)
        if folder is None or path.suffix.lower() not in IMAGE_SUFFIXES or path.is_absolute() or ".." in path.parts:
            return None
        resolved = (folder / path).resolve()
        return resolved if resolved.is_relative_to(folder.resolve()) and resolved.is_file() else None

    def _folder(self, stop_id: str) -> Path | None:
        return self.work / stop_id if STOP_ID.fullmatch(stop_id) and stop_id not in (".", "..") else None


def media_type(path: Path) -> str:
    return IMAGE_SUFFIXES[path.suffix.lower()]
