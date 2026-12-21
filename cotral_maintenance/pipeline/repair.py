import json
import logging
import re
from pathlib import Path

from ..runstore import RunStore

logger = logging.getLogger(__name__)

SHA = re.compile(r"[0-9a-f]{64}")
PHOTO_FILE = re.compile(r"photos[/\\]\d+_(?P<key>.+)")


def relink_photos(run: RunStore, image_cache: Path) -> dict[str, list[str]]:
    broken: dict[str, set[str]] = {}
    for r in run.query("SELECT stop_id, media FROM photos"):
        if not SHA.fullmatch(r["media"]):
            broken.setdefault(r["stop_id"], set()).add(r["media"])
    report: dict[str, list[str]] = {"relinked": [], "unrecoverable": []}
    for stop_id, names in sorted(broken.items()):
        shas = {name: sha for name in names if (sha := _recover(run, image_cache, name))}
        exploration = run.query("SELECT stop_photos FROM explorations WHERE stop_id = ?", (stop_id,))
        needed = set(json.loads(exploration[0]["stop_photos"])) & names if exploration else set()
        if needed - set(shas):
            report["unrecoverable"].append(stop_id)
        if shas:
            _rewrite_stop(run, stop_id, shas)
        if shas and not needed - set(shas):
            report["relinked"].append(stop_id)
    if report["relinked"] or report["unrecoverable"]:
        logger.warning("Photo links repaired for %d stops; %d stops need exploring again: %s",
                       len(report["relinked"]), len(report["unrecoverable"]), ", ".join(report["unrecoverable"]))
    return report


def _recover(run: RunStore, image_cache: Path, name: str) -> str | None:
    match = PHOTO_FILE.fullmatch(name)
    cached = image_cache / match["key"] if match else None
    if cached is None or not cached.is_file():
        return None
    return run.put_media(cached.read_bytes())


def _rewrite_stop(run: RunStore, stop_id: str, shas: dict[str, str]) -> None:
    def swap(value):
        if isinstance(value, str):
            return shas.get(value, value)
        if isinstance(value, list):
            return [swap(v) for v in value]
        if isinstance(value, dict):
            return {k: swap(v) for k, v in value.items()}
        return value

    with run.transaction() as c:
        for name, sha in shas.items():
            c.execute("UPDATE photos SET media = ? WHERE stop_id = ? AND media = ?", (sha, stop_id, name))
        for row in c.execute("SELECT stop_photos, record FROM explorations WHERE stop_id = ?", (stop_id,)).fetchall():
            c.execute("UPDATE explorations SET stop_photos = ?, record = ? WHERE stop_id = ?",
                      (*(json.dumps(swap(json.loads(v)), ensure_ascii=False) for v in row), stop_id))
        for (lines,) in c.execute("SELECT lines FROM transcripts WHERE stop_id = ?", (stop_id,)).fetchall():
            c.execute("UPDATE transcripts SET lines = ? WHERE stop_id = ?",
                      ("\n".join(json.dumps(swap(json.loads(line)), ensure_ascii=False)
                                 for line in lines.splitlines() if line), stop_id))
        if c.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'queue'").fetchone():
            c.execute("UPDATE queue SET state = 'scoring', reason = NULL, finished_at = NULL "
                      "WHERE stop_id = ? AND state = 'failed' AND reason LIKE 'scoring failed%'", (stop_id,))
