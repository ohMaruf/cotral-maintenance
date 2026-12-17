# The pipeline: GTFS records in, ranked maintenance scores out

```
GTFS stop ──► ingest ──────────────────► explore ───────────────────────► score ───────────► results.csv
              OSM (Geofabrik) object,     an agent CLI in Street View:     the scorer on the 1-2
              else Places, else GTFS:     finds the stop, confirms it,     stop photos: what is around
              where the search starts     keeps 1-2 photos of it           the stop -> a condition
```

One command runs it all, resumable at any point: `uv run cotral run RUN --limit 20`.
Each phase stores every stop as soon as it is done; re-running the same command continues.

| Phase | Reads | Runs on | Billed |
|---|---|---|---|
| ingest | GTFS (`stops.txt`, `trips.txt`, `stop_times.txt`), OSM store, Places | CPU | Places Nearby Search, only for stops OSM has no object for (capped at the free tier, 5,000 a month, per API key) |
| explore | the start and the GTFS shape snapped to OSM roads; Street View from the Maps website in Chrome (capture extension) | the explorer's agent CLI | nothing |
| score | the explorer's stop photos | the scorer's agent CLI | nothing |

Stops go in chunks (`--chunk`, default 50): explore a chunk, score it, write `results.csv`, next chunk.

## Models: agent settings

Three settings, from a fixed catalogue in `cotral_maintenance/settings.py`: the exploration agent and the
scoring agent (each a CLI, `claude-code` (`claude -p`), `codex` (`codex exec`) or `agy` (`agy -p`), and one of
its models), and the explorer's turns per stop. `cotral run` takes `--explorer`, `--scorer` and `--max-turns`;
the dashboard sets them from its settings page, live: a stop already being explored keeps the settings it
started with. The last used values are kept in `runs/settings.json`. The explorer drives the harness over MCP;
the confirmer and the scanner are fresh calls to the same model; the scorer answers each question set in JSON.
Every call runs at the lowest effort. Every result records the CLI, the model, the CLI's version and the effort.

`.env` needs `MAPS_API_KEY` (Places API enabled) for ingest; `MAPS_API_REFERRER` if the key is restricted
by referrer. Every other input is in the dataset, `inputs/dataset.toml` (see the README).

Ctrl-C loses only the stops in flight. `uv run cotral status RUN` shows progress.

A run is one directory, `runs/RUN/`, with nothing in it that depends on the machine:

```
runs/RUN/
  run.sqlite            stops, starts, explorations, photos, transcripts, scores, usage, invocations
  media/ab/<sha256>.jpg every photo, content-addressed
  results.csv           the ranked table
  results.xlsx          the same for end users, with Maps and Street View links
  versions.json         what each *_version column of results.csv means
  logs/                 the pipeline's log
```

## The run store (`cotral_maintenance/runstore.py`, schema version 4)

SQLite, one row per stop and phase. JSON columns are UTF-8 JSON text. Photos are referenced by the
sha256 of their bytes; the file is `media/<first 2 hex>/<sha256>.jpg`.

| Table | Key | What |
|---|---|---|
| `meta` | key | `gtfs_stops_sha256`; `agents:<invocation>` (the agent settings each invocation started with; older runs: `profile:<invocation>`) |
| `stops` | stop_id | `position` (run order), `name`, `gtfs_lat`, `gtfs_lon`, `services` JSON `[{shape_id, trips, previous[], next[]}]` |
| `starts` | stop_id | `source` (`osm` / `places` / `gtfs`), `lat`, `lon`, `osm` JSON `{osm_id, kind, how, from_gtfs_m, ref, name, operator}`, `places` JSON `{status, reason, lat, lon, offset_m, place_id, ...}` |
| `explorations` | stop_id | `status` (`found` / `not_found` / `no_imagery` / `error`), `reason`, `lat`, `lon`, `position_basis`, `evidence`, `plate_text`, `scan_date`, `stop_photos` JSON `[sha256]` (1-2), `explorer` JSON, `harness` JSON, `billed_static`, `billed_tiles` (always 0 since images come from the browser), `turns`, `seconds`, `started_at`, `finished_at`, `record` JSON |
| `photos` | stop_id, idx | every photo of the search: `media`, `toward` (`opening_before`, `opening_after`, `sweep_ahead`, `sweep_behind`, `zoom`, `look_from`, `stop_photo`), `pano_id`, `date`, `heading`, `fov`, `pitch`, `width`, `height`, `lat`, `lon` (camera) |
| `transcripts` | stop_id | `lines`: JSON lines, the explorer's turns, tool results, confirmer calls |
| `scores` | stop_id | `photos` JSON `[sha256]`, `scorer` JSON, `condition` (0 bad .. 1 good: the mean of the conditions that apply), `has_shelter`, `has_seating`, `has_lamp` (P(the element is there)), `shelter`, `seating` (0 unusable .. 1 good, NULL when the element is missing), `waiting_area`, `accessibility` (0 .. 1 good), `stop_visible` (0-1), `answers` JSON (per question: probabilities, `unknown_probability`, `confidence`, `abstained`) |
| `usage` | month, key_id, api | billed Places requests this run made |
| `invocations` | seq | each `cotral run`: times, status, host, args, git (commit, dirty, sha256 of the diff), `versions` (package and the phase versions it ran with), counts |
| `versions` | version | what a version is: `phase`, `detail` JSON (see below), `first_invocation` |

`starts`, `explorations` and `scores` each carry `version` and `invocation`: what made the row.

`explorations.record` is the explorer session's record (layout `agent-explorer/1`, see
`cotral_maintenance/explorer/session.py`, `Session.record`): `stop`, `limits`, `budget`, `path`,
`starts`, `hints`, `others`, `previous`, `next`, `shared`, `panoramas`, `cells`, `photos`,
`candidates`, `events`, `outcome`, where every photo `file` (and every path in `events[].photos`,
`outcome.stop_photos`, `outcome.close_up`) is a media sha256.

## What is scored

The explorer reports a stop only once it has confirmed it (a stop sign, or a shelter or stop markings
when there is no sign: the exploration's `evidence` says which), so the stop itself is not scored.
The scorer judges what is around it, on the 1-2 stop photos. Every value is 0 (bad) .. 1 (good):

| Score | Question |
|---|---|
| `has_shelter`, `has_seating` | is there a shelter, a bench (probability) |
| `shelter`, `seating` | the condition of the shelter, of the bench, **only when it is there** |
| `waiting_area`, `accessibility` | pavement, litter, vegetation; kerb, step-free access |
| `has_lamp` | is there a street lamp at the stop (the pole is enough, even with its top out of the photo; poles that only carry wires are not lamps) |
| `stop_visible` | do the photos show the stop at all (below 0.5: the stop goes to a person) |

Cotral puts a shelter or a bench at some stops and not at others, so a missing element is not a
defect and has no condition: it is listed in the `missing` column of `results.csv` (`shelter`,
`seating`, `lamp`: presence below 0.5). A degraded bench where there is one is what needs fixing.
A lamp's condition cannot be judged from daytime photos, so lighting is presence only.

`condition`, what the results are ranked by (worst first), is the mean of the conditions that apply:
shelter and seating when present, waiting area, accessibility. Runs of older schemas are upgraded
when the pipeline opens them: their scores are dropped, their explorations kept;
`cotral run RUN --resume --phases score` scores them again.

## Versions: one run, one batch

Every result says what made it. Each phase has a **version**, a 12-hex hash of what decides its output
(`cotral_maintenance/versions.py`):

| Phase | Hash of |
|---|---|
| ingest | `INGEST_VERSION`, the OSM store's build version, its extracts' sha256 and region (not when or where it was built), the GTFS `stops.txt` sha256 |
| explore | `HARNESS_VERSION`, the explorer prompt's sha256, the reference images' sha256, the explorer's CLI, model, effort and CLI version |
| score | `SCORER_VERSION`, the sha256 of the scorer's prompt (system text, questions, state), the scorer's CLI, model and effort |

Ports and concurrency are left out (they change speed, not results), and so is the git commit: a
commit that does not touch a phase must not split its rows. The commit, a sha256 of any uncommitted
diff and the package version are recorded per invocation. A code change that alters a phase's
output without touching a prompt must bump that phase's constant.

Ingest and explore rows of different versions mix in one run: a found stop is found, whatever
harness found it, and every row keeps its version. Scores must be uniform: `cotral run` refuses to
add scores of one version to a run scored by another, and says so. Then either rescore the run
(`--resume --force score`; scores are free), start a new run, or pass `--allow-mixed`.
`cotral status RUN` lists the rows per version; `results.csv` has `ingest_version`,
`explore_version`, `score_version`, and `versions.json` holds what each means.
Rows made before versions were recorded show `unknown`; explorations got theirs back from the
harness and models they had recorded.

Before anything else, `cotral run` fetches the branch's upstream and refuses to start when the
checkout is behind it (or has diverged), or when `inputs/` is not at the commit the checkout pins:
`git pull && git submodule update inputs` first. Unpushed local commits, a missing upstream, a
detached HEAD or a failed fetch (offline) only warn. `--allow-stale` skips the check.

## Measured

See the commit history and `docs/explore-harness-versions.md` for the explorer.
