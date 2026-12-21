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

Settings, from a fixed catalogue in `cotral_maintenance/settings.py`: one CLI for exploring and scoring,
`claude-code` (`claude -p`), `codex` (`codex exec`) or `agy` (`agy -p`), a model of it for each, and the explorer's
turns per stop. `cotral run` takes `--cli`, `--explorer`, `--scorer` and `--max-turns`;
the dashboard sets them from its settings page, live: a stop already being explored keeps the settings it
started with. The last used values are kept in the run's `settings.json`. The explorer drives the harness over MCP;
the confirmer and the scanner are fresh calls to the same model; the scorer answers each question set in JSON.
Every call runs at the lowest effort. Every result records the CLI, the model, the CLI's version and the effort.

The Places key for ingest is built in; `MAPS_API_KEY` / `MAPS_API_REFERRER` in `.env` override it. Every other input is in the dataset, `inputs/dataset.toml` (see "Inputs: the dataset" below).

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

## Developer reference

The models run on subscription agent CLIs (no API key). Street View images come from the Maps website in
Chrome, through the capture extension (`capture-extension/`). Every phase stores each stop as soon as it is
done, so a run can be stopped and resumed anywhere. The dashboard (`cotral_dashboard/` + `dashboard/`)
queues and watches explorations and exports the results.

### Builds

`cotral start` makes sure `dashboard/dist` and `capture-extension/dist` match their sources. The sources'
fingerprint is the sha256 of the git blob id of every file git lists for the project (tracked and untracked,
not ignored, so the same on Windows with CRLF checkouts) and the Node version in `dashboard/.node-version`; it is
kept in `dist/.source-stamp`. When the fingerprint changed, it first tries the GitHub release `prebuilt` for
`<project>-<fingerprint>.zip`; if there is none (edited sources, or nothing published for them) it builds with
Node through `fnm exec` (`npm ci` only when `package-lock.json` is newer than the installed one).

After committing a change to `dashboard/` or `capture-extension/`, run `uv run cotral publish-builds` (needs
`fnm` and `gh`): it builds both from a clean worktree of the last commit and uploads the zips that are not yet
published, so first starts skip Node. Without it, starts still work, building with Node. After a new
extension, reload it in `chrome://extensions`.

### AI agents

Settings, chosen in the dashboard's setup (or with `cotral run --cli CLI --explorer MODEL --scorer MODEL --max-turns N`):
the AI service (one for exploring and scoring), the model that explores (it also confirms and scans), the model that
scores, and the explorer's turns per stop. The last used values are kept in the run's `settings.json`
(`runs/default/settings.json`); a fresh install uses Claude with Haiku, Sonnet and 10 turns.

| CLI | Explores (recommended) | Scores (recommended) | Top tier (not recommended) |
|---|---|---|---|
| `claude -p` (Claude Code login) | `haiku` | `sonnet` | `opus` |
| `codex exec` (ChatGPT login) | `gpt-6-luna` | `gpt-6.1-terra` | `gpt-6.1-sol` |
| `agy -p` (Antigravity login; `$AGY`, else `agy` on the PATH, else the one in Gemini.app) | `gemini-4-hydrogen-low` | `gemini-4-neon-low` | `gemini-4-argon-low` |

Either model of a CLI can take either role, and the two roles may use different CLIs. Every call runs at the
lowest effort.

### Inputs: the dataset

The data a run reads is a **dataset**, described by a manifest, `inputs/dataset.toml`: every input file,
its role, where it came from (URL, date of the data, licence) and its sha256. The files live next to it in
a separate repository, [cotral-maintenance-data](https://github.com/ohMaruf/cotral-maintenance-data),
included here as a git submodule at `inputs/`, pinned to a commit; the large OSM extracts are in Git LFS.

| Role | File (in `inputs/`) | Used for |
|---|---|---|
| `gtfs` | `GTFS_COTRAL.zip`: the Cotral feed of 2026-10-28, unzipped into `GTFS_COTRAL/` | every run |
| `osm` | `osm/centro-latest.osm.pbf`, `osm/sud-latest.osm.pbf`: Geofabrik's extracts of 2026-11-06 (ODbL) | the OSM store (`data/osm/osm.sqlite3`): roads and mapped stops |
| `sign`, `lookalike` | `GROUND_TRUTH/stop_sign_reference.png`, `GROUND_TRUTH/lookalikes/*.png` | the explorer |
| `reference` | `GROUND_TRUTH/*.xlsx`: verified stop positions | experiments only |

The Google Maps key for Places is built in (`cotral_maintenance/settings.py`); `MAPS_API_KEY` and
`MAPS_API_REFERRER` in the environment or `.env` override it. Only ingest needs it: Places gives the search start
of a stop that OSM does not map, capped at Places' free tier (5,000 a month).

**Why the files are copied, not downloaded.** Geofabrik's `-latest` extracts and the operator's feed
change over time, and old versions disappear; a run made from a URL cannot be repeated later. The data
repository keeps the exact bytes; the manifest's sha256 proves them. A file that is missing is fetched
from its URL and **accepted only if its sha256 matches**: a URL that has moved on is refused, not used.
The OSM store is rebuilt from the extracts on each machine (`cotral osm build`, a few minutes) and
records their sha256, so the results' ingest version names the data, the same on every machine.

```bash
git clone --recurse-submodules https://github.com/ohMaruf/cotral-maintenance.git   # code + inputs/ (+ LFS)
git submodule update --init inputs && git -C inputs lfs pull   # in a clone made without --recurse-submodules
uv run cotral inputs check                  # every file against its sha256
uv run cotral inputs fetch                  # fetch what is missing, unzip the GTFS into GTFS_COTRAL/ (once)
uv run --extra osm cotral osm build         # the OSM store from the extracts (once)
```

**Updating the data** (a new feed, newer OSM): in the data repository, replace the file (for OSM,
`uv run cotral osm download` fetches the newest extracts in place and prints their sha256), update its
`sha256` and dates in `dataset.toml`, commit and push; here, `git -C inputs pull origin main` and commit
the new `inputs` pointer. Then start new runs: an unzipped feed and a built store are never replaced by
the setup (a run is tied to the data it started with), so remove `GTFS_COTRAL/` and
`data/osm/osm.sqlite3` and fetch / build again.

**Another city or operator.** Make a data repository like `cotral-maintenance-data`, with a
`dataset.toml` listing the operator's GTFS zip, OSM extracts that cover its network (from Geofabrik or
any other source) and reference images of its stop sign, and point `COTRAL_DATASET` at it (or use it
as the `inputs` submodule). What is still Cotral-specific in the code: the explorer's prompt and the
scorer's wording ("a Cotral bus stop in Lazio"), and the `f<digits>` stop-id filter that selects the
operator's own stops in the GTFS.

Other locations can be set in `.env` or the environment: `COTRAL_DATASET` (default `inputs/dataset.toml`),
`COTRAL_GTFS` (`GTFS_COTRAL/`), `COTRAL_OSM_STORE` (`data/osm/osm.sqlite3`), `COTRAL_RUNS` (`runs/`),
`COTRAL_CACHE` (`data/cache/`) (see `cotral_maintenance/settings.py`).


### Street View capture

`cotral start` builds the extension; load it once unpacked in Chrome (`chrome://extensions`, developer mode,
"Load unpacked", `capture-extension/dist`). To build it alone:

```bash
cd capture-extension && fnm exec --using=$(cat ../dashboard/.node-version) -- npm ci && fnm exec --using=$(cat ../dashboard/.node-version) -- npm run build
```

While a run explores, keep the Chrome window the extension drives visible and the display on: it connects
to the pipeline over a local WebSocket and captures the Maps website's views.

### Run

```bash
uv run cotral run --stop-id f13457   # ingest, explore and score one stop in runs/default
```

Every command works on `runs/default` unless a run name is given first (`cotral run RUN ...`).

| Command | Does |
|---|---|
| `uv run cotral run --limit N` | the first N stops of the sample (raising N later extends the same sample) |
| `uv run cotral run --stop-id f13457` | given stops (repeatable) |
| `uv run cotral run --resume` | continue the run: only what is not done yet |
| `uv run cotral run --resume --phases score --force score` | score the run's stops again |
| `uv run cotral status` | progress, versions, invocations |
| `uv run cotral export` | rewrite `runs/default/results.csv` and `results.xlsx` |
| `uv run cotral merge NEW A B` | a new run from runs A and B: per stop, a found row wins, then the later run |

A run refuses to mix scores from different code or prompt versions; `cotral run` says what to do when that
happens (see "Versions" above).

### Dashboard

Needs [uv](https://docs.astral.sh/uv/) and [fnm](https://github.com/Schniz/fnm). `uv run cotral start` (any OS)
sets everything up and serves the built app on :8765; `start.sh` (macOS/Linux) is for UI work, with the Angular
dev server and live reload:

```bash
./start.sh                 # runs/default: http://localhost:4200 (BFF on :8765)
./start.sh --prod          # build once, served by the BFF on :8765
./start.sh --no-router     # view only
```

### Tests

```bash
uv run pytest -q                                                    # Python: pipeline, BFF
cd dashboard && eval "$(fnm env)" && fnm use && npm run check       # Angular
```

### Repository

| Path | What |
|---|---|
| `cotral_maintenance/` | the pipeline, `cotral` CLI |
| `cotral_dashboard/`, `dashboard/` | the dashboard: BFF (FastAPI, hosts the exploration router) and web app (Angular) |
| `capture-extension/` | the Chrome extension that captures Street View from the Maps website |
| `docs/` | pipeline, explorer design and harness versions |
| `experiments/` | scratch experiments, not part of the pipeline |
| `inputs/` | the data repository (submodule): `dataset.toml`, the GTFS zip, the OSM extracts (LFS), ground truth |
| `runs/`, `data/` | runs and caches (not in git) |
