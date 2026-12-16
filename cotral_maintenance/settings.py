import copy
import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

from .errors import ConfigError

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PROFILE = "claude-haiku"


@dataclass(frozen=True)
class Paths:
    gtfs: Path
    osm_store: Path
    dataset_manifest: Path
    cache: Path
    runs: Path
    profiles: Path

    @classmethod
    def from_env(cls) -> "Paths":
        load_dotenv(ROOT / ".env")

        def p(var: str, default: str | Path) -> Path:
            value = Path(os.environ.get(var) or default).expanduser()
            return value if value.is_absolute() else ROOT / value

        return cls(gtfs=p("COTRAL_GTFS", "GTFS_COTRAL"), osm_store=p("COTRAL_OSM_STORE", "data/osm/osm.sqlite3"),
                   dataset_manifest=p("COTRAL_DATASET", "inputs/dataset.toml"),
                   cache=p("COTRAL_CACHE", "data/cache"), runs=p("COTRAL_RUNS", "runs"),
                   profiles=p("COTRAL_PROFILES", "config/profiles.toml"))

    @property
    def dataset(self) -> "Dataset":
        from .dataset import Dataset

        return Dataset.load(self.dataset_manifest)

    @property
    def reference_sign(self) -> Path:
        return self.dataset.sign

    @property
    def lookalikes(self) -> list[Path]:
        return self.dataset.lookalikes


@dataclass(frozen=True)
class GoogleKey:
    api_key: str
    referrer: str | None

    @classmethod
    def from_env(cls) -> "GoogleKey":
        load_dotenv(ROOT / ".env")
        key = os.environ.get("MAPS_API_KEY")
        if not key:
            raise ConfigError("MAPS_API_KEY is not set (environment or .env)")
        return cls(key, os.environ.get("MAPS_API_REFERRER") or None)


@dataclass(frozen=True)
class ModelSpec:
    role: str
    dialect: str
    model: str
    concurrency: int = 1
    raw: dict = field(default_factory=dict)

    def describe(self) -> dict:
        return {"role": self.role, "dialect": self.dialect, "model": self.model, "profile_entry": self.raw}


@dataclass(frozen=True)
class Profile:
    name: str
    description: str
    explorer: ModelSpec
    scorer: ModelSpec


CLI_DIALECTS = ("claude-code", "agy", "codex")


def load_profiles(path: Path) -> dict[str, dict]:
    if not path.is_file():
        raise ConfigError(f"no profiles file at {path}")
    return tomllib.loads(path.read_text()).get("profiles", {})


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and v.get("inherit") is False:
            out[k] = {key: copy.deepcopy(x) for key, x in v.items() if key != "inherit"}
        elif isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def _resolve(profiles: dict[str, dict], name: str, seen: tuple[str, ...] = ()) -> dict:
    if name not in profiles:
        raise ConfigError(f"no profile {name!r}; profiles: {', '.join(sorted(profiles))}")
    if name in seen:
        raise ConfigError(f"profile inheritance loops: {' -> '.join((*seen, name))}")
    entry = profiles[name]
    parent = entry.get("inherit")
    return _merge(_resolve(profiles, parent, (*seen, name)), entry) if parent else entry


def _model(role: str, value: dict) -> ModelSpec:
    dialect = value.get("dialect")
    if dialect not in CLI_DIALECTS:
        raise ConfigError(f"{role}: dialect must be one of {', '.join(CLI_DIALECTS)}, got {dialect!r}")
    return ModelSpec(role=role, dialect=dialect, model=value["model"], concurrency=int(value.get("concurrency", 1)),
                     raw=value)


def load_profile(paths: Paths, name: str | None = None) -> Profile:
    name = name or os.environ.get("COTRAL_PROFILE") or DEFAULT_PROFILE
    entry = _resolve(load_profiles(paths.profiles), name)
    return Profile(name=name, description=entry.get("description", ""),
                   explorer=_model("explorer", entry["explorer"]),
                   scorer=_model("scorer", entry["scorer"]))
