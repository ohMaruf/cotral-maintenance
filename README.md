# Cotral bus stop maintenance

Finds Cotral bus stops in Google Street View and ranks them by their need of maintenance.

```
GTFS stop ─► ingest ─────────────────► explore ─────────────────────► score ────────────────► results.csv
             OSM (Geofabrik) object,    an agent CLI in Street View:    the same CLI one tier     results.xlsx
             else Places, else GTFS:    finds and confirms the stop,    up, on the stop photos
             where the search starts    photographs it                  -> a condition
```

The models run on subscription agent CLIs (no API key). Street View images come from the Maps website in
Chrome, through the capture extension (`capture-extension/`). Every phase stores each stop as soon as it is
done, so a run can be stopped and resumed anywhere. The dashboard (`cotral_dashboard/` + `dashboard/`)
queues and watches explorations and exports the results.

More detail: [docs/pipeline.md](docs/pipeline.md) (phases, run format, scores, versions).

## AI agents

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

## Inputs: the dataset

The data a run reads is a **dataset**, described by a manifest, `inputs/dataset.toml`: every input file,
its role, where it came from (URL, date of the data, licence) and its sha256. The files live next to it in
a separate, private repository, [cotral-maintenance-data](https://github.com/ohMaruf/cotral-maintenance-data),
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

---

## Street View capture

Build the extension once and load it unpacked in Chrome (`chrome://extensions`, developer mode, "Load
unpacked", `capture-extension/dist`):

```bash
cd capture-extension && eval "$(fnm env)" && fnm use --install-if-missing && npm ci && npm run build
```

While a run explores, keep the Chrome window the extension drives visible and the display on: it connects
to the pipeline over a local WebSocket and captures the Maps website's views.

## Run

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
happens (see "Versions" in [docs/pipeline.md](docs/pipeline.md)).

## Dashboard

Needs [uv](https://docs.astral.sh/uv/) and [fnm](https://github.com/Schniz/fnm) (`brew install uv fnm`).
`start.sh` installs the Python and Node dependencies.

```bash
./start.sh                 # runs/default: http://localhost:4200 (BFF on :8765)
./start.sh --prod          # build once, served by the BFF on :8765
./start.sh --no-router     # view only
```

## Tests

```bash
uv run pytest -q                                                    # Python: pipeline, BFF
cd dashboard && eval "$(fnm env)" && fnm use && npm run check       # Angular
```

## Repository

| Path | What |
|---|---|
| `cotral_maintenance/` | the pipeline, `cotral` CLI |
| `cotral_dashboard/`, `dashboard/` | the dashboard: BFF (FastAPI, hosts the exploration router) and web app (Angular) |
| `capture-extension/` | the Chrome extension that captures Street View from the Maps website |
| `docs/` | pipeline, explorer design and harness versions |
| `experiments/` | scratch experiments, not part of the pipeline |
| `inputs/` | the data repository (submodule): `dataset.toml`, the GTFS zip, the OSM extracts (LFS), ground truth |
| `runs/`, `data/` | runs and caches (not in git) |
