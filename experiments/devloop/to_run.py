import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from cotral_maintenance.pipeline.explore import _rewrite
from cotral_maintenance.runstore import RunStore
from cotral_maintenance.settings import Paths
from cotral_maintenance.versions import explore_detail, fingerprint

PREFIX = "mcp__explorer__"


def agent_lines(path: Path) -> tuple[list[dict], str | None]:
    lines, model = [], None
    for raw in path.read_text().splitlines() if path.is_file() else []:
        try:
            entry = json.loads(raw)
        except ValueError:
            continue
        if entry.get("type") == "system" and entry.get("model"):
            model = entry["model"]
        if entry.get("type") != "assistant":
            continue
        for block in entry["message"].get("content") or []:
            if block.get("type") == "thinking" and block.get("thinking"):
                lines.append({"reasoning": block["thinking"]})
            elif block.get("type") == "text" and block.get("text"):
                lines.append({"content": block["text"]})
            elif block.get("type") == "tool_use":
                lines.append({"tool": block["name"].removeprefix(PREFIX), "arguments": block.get("input")})
    return lines, model


def results(out: Path) -> dict[str, dict]:
    rows = [json.loads(line) for line in (out / "results.jsonl").read_text().splitlines()] \
        if (out / "results.jsonl").is_file() else []
    return {r["stop"]: r for r in rows}


def convert(out: Path, source: Path, target: Path) -> list[str]:
    folders = sorted(f for f in out.iterdir() if (f / "work" / "record.json").is_file())
    if not folders:
        raise SystemExit(f"no dev loop searches in {out}")
    if (target / "run.sqlite").exists():
        raise SystemExit(f"{target} already exists; remove it first")
    target.mkdir(parents=True)
    with sqlite3.connect(source / "run.sqlite") as src, sqlite3.connect(target / "run.sqlite") as dst:
        src.backup(dst)
    run = RunStore(target)
    keep = [f.name for f in folders]
    with run.transaction() as c:
        marks = ",".join("?" * len(keep))
        for table in ("scores", "transcripts", "photos", "explorations"):
            c.execute(f"DELETE FROM {table}")
        for table in ("starts", "stops"):
            c.execute(f"DELETE FROM {table} WHERE stop_id NOT IN ({marks})", keep)
    ended = results(out)
    for folder in folders:
        work = folder / "work"
        record = json.loads((work / "record.json").read_text())
        shas = {str(p.relative_to(work)): run.put_media(p.read_bytes()) for p in sorted(work.rglob("*"))
                if p.is_file() and p.suffix.lower() in (".jpg", ".jpeg", ".png")}
        record = json.loads(json.dumps(record), object_hook=lambda d: _rewrite(d, shas))
        lines, model = agent_lines(folder / "agent.jsonl")
        summary = ended.get(folder.name, {})
        outcome = record.get("outcome") or {}
        explorer = {"model": model or "unknown", "dialect": "claude-code", "source": f"dev loop {out.name}"}
        harness = record.get("harness") or {}
        detail = explore_detail(harness, explorer)
        version = fingerprint(detail)
        run.add_version(version, detail, None)
        photos = [{"idx": p["index"], "media": p["file"], "toward": p["toward"], "pano_id": p["pano_id"],
                   "date": p["date"], "heading": p["heading"], "fov": p["fov"], "pitch": p["pitch"],
                   "width": p["width"], "height": p["height"], "lat": p["lat"], "lon": p["lon"]}
                  for p in record["photos"]]
        billed = record.get("billed_requests") or {"static": 0, "tiles": 0}
        run.put_exploration({
            "stop_id": folder.name, "status": outcome.get("status") or "not_found",
            "reason": outcome.get("reason") or summary.get("ended") or "the agent stopped",
            "lat": outcome.get("lat"), "lon": outcome.get("lon"), "position_basis": outcome.get("position_basis"),
            "evidence": outcome.get("evidence"), "plate_text": outcome.get("plate_text"),
            "scan_date": outcome.get("scan_date"), "stop_photos": outcome.get("stop_photos") or [],
            "explorer": explorer, "harness": harness, "billed_static": billed["static"],
            "billed_tiles": billed["tiles"], "turns": summary.get("turns") or len(record.get("events") or []),
            "seconds": 0.0, "started_at": record.get("started_at"), "finished_at": record.get("saved_at"),
            "record": record, "version": version, "invocation": None,
        }, photos, lines)
    run.close()
    return keep


def main() -> None:
    parser = argparse.ArgumentParser(description="Load a dev loop's searches into a run the review UI can open.")
    parser.add_argument("tag", help="the dev loop tag (a folder in data/devloop)")
    parser.add_argument("--source-run", required=True, help="the run the dev loop took its stops from")
    parser.add_argument("--name", help="the run to write (default: devloop-<tag>)")
    args = parser.parse_args()
    paths = Paths.from_env()
    target = paths.runs / (args.name or f"devloop-{args.tag}")
    stops = convert(ROOT / "data" / "devloop" / args.tag, paths.runs / args.source_run, target)
    print(f"{', '.join(stops)} -> {target}")
    print(f"./start.sh --run {target.relative_to(ROOT) if target.is_relative_to(ROOT) else target}")


if __name__ == "__main__":
    main()
