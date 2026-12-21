import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

from dotenv import load_dotenv

from .errors import ConfigError
from .fileutils import write_atomic

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RUN = "default"
SETTINGS_FILE = "settings.json"
EFFORT = "low"
EXPLORE_CONCURRENCY = 4
MIN_TURNS, DEFAULT_TURNS, MAX_TURNS = 5, 10, 30
ROLES = ("explorer", "scorer")


@dataclass(frozen=True)
class Paths:
    gtfs: Path
    osm_store: Path
    dataset_manifest: Path
    cache: Path
    runs: Path

    @classmethod
    def from_env(cls) -> "Paths":
        load_dotenv(ROOT / ".env")

        def p(var: str, default: str | Path) -> Path:
            value = Path(os.environ.get(var) or default).expanduser()
            return value if value.is_absolute() else ROOT / value

        return cls(gtfs=p("COTRAL_GTFS", "GTFS_COTRAL"), osm_store=p("COTRAL_OSM_STORE", "data/osm/osm.sqlite3"),
                   dataset_manifest=p("COTRAL_DATASET", "inputs/dataset.toml"),
                   cache=p("COTRAL_CACHE", "data/cache"), runs=p("COTRAL_RUNS", "runs"))

    @property
    def default_run(self) -> Path:
        return self.runs / DEFAULT_RUN

    def settings_file(self, run_id: str) -> Path:
        return self.runs / run_id / SETTINGS_FILE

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


MAPS_API_KEY = "AIzaSyB0oB8u_FccdS2y3mZJdG9puw5e5vrFeL4"
MAPS_API_REFERRER = "https://cotralspa.it/"


@dataclass(frozen=True)
class GoogleKey:
    api_key: str
    referrer: str | None

    @classmethod
    def from_env(cls) -> "GoogleKey":
        load_dotenv(ROOT / ".env")
        return cls(os.environ.get("MAPS_API_KEY") or MAPS_API_KEY,
                   os.environ.get("MAPS_API_REFERRER") or MAPS_API_REFERRER)


@dataclass(frozen=True)
class Cli:
    id: str
    name: str
    app: str


@dataclass(frozen=True)
class Model:
    id: str
    cli: str
    label: str
    tier: str
    description: str


CLIS = (Cli("claude-code", "Claude", "Claude Code"), Cli("codex", "ChatGPT", "Codex"),
        Cli("agy", "Gemini", "Antigravity"))
LIGHT_NOTE = "Fast, and light on your {name} usage limits"
STRONG_NOTE = "More careful, slower, uses more of your limits"
TOP_NOTE = "The most capable, but much heavier on your {name} usage limits: a few stops can use up a session"
MODELS = (
    Model("haiku", "claude-code", "Claude Haiku", "light", LIGHT_NOTE.format(name="Claude")),
    Model("sonnet", "claude-code", "Claude Sonnet", "strong", STRONG_NOTE),
    Model("opus", "claude-code", "Claude Opus", "top", TOP_NOTE.format(name="Claude")),
    Model("gpt-6-luna", "codex", "GPT-6 Luna", "light", LIGHT_NOTE.format(name="ChatGPT")),
    Model("gpt-6.1-terra", "codex", "GPT-6.1 Terra", "strong", STRONG_NOTE),
    Model("gpt-6.1-sol", "codex", "GPT-6.1 Sol", "top", TOP_NOTE.format(name="ChatGPT")),
    Model("gemini-4-hydrogen-low", "agy", "Gemini 4 Hydrogen", "light", LIGHT_NOTE.format(name="Gemini")),
    Model("gemini-4-neon-low", "agy", "Gemini 4 Neon", "strong", STRONG_NOTE),
    Model("gemini-4-argon-low", "agy", "Gemini 4 Argon", "top", TOP_NOTE.format(name="Gemini")),
)
RECOMMENDED_TIER = {"explorer": "light", "scorer": "strong"}
CLI_DIALECTS = tuple(c.id for c in CLIS)


def model_info(model: str) -> Model:
    for m in MODELS:
        if m.id == model:
            return m
    raise ConfigError(f"unknown model {model!r}; the models are {', '.join(m.id for m in MODELS)}")


def recommended(role: str, cli: str) -> Model:
    return next(m for m in MODELS if m.cli == cli and m.tier == RECOMMENDED_TIER[role])


@dataclass(frozen=True)
class ModelSpec:
    role: str
    dialect: str
    model: str

    def describe(self) -> dict:
        return {"role": self.role, "dialect": self.dialect, "model": self.model, "effort": EFFORT}


@dataclass(frozen=True)
class AgentSettings:
    cli: str
    explorer_model: str
    scorer_model: str
    max_turns: int

    def spec(self, role: str) -> ModelSpec:
        return ModelSpec(role, self.cli, getattr(self, f"{role}_model"))

    def to_json(self) -> dict:
        return asdict(self)

    @classmethod
    def from_json(cls, data: dict) -> "AgentSettings":
        try:
            if "explorer" in data:
                cli = data["explorer"]["cli"]
                scorer = data["scorer"]
                if scorer["cli"] != cli and cli in CLI_DIALECTS:
                    scorer = {"model": recommended("scorer", cli).id}
                settings = cls(cli, data["explorer"]["model"], scorer["model"], data["max_turns"])
            else:
                settings = cls(data["cli"], data["explorer_model"], data["scorer_model"], data["max_turns"])
        except (KeyError, TypeError) as error:
            raise ConfigError(f"agent settings need cli, explorer_model, scorer_model and max_turns: {error}") \
                from None
        return settings.validated()

    def validated(self) -> "AgentSettings":
        if self.cli not in CLI_DIALECTS:
            raise ConfigError(f"the CLI must be one of {', '.join(CLI_DIALECTS)}, got {self.cli!r}")
        for role in ROLES:
            model = getattr(self, f"{role}_model")
            if model_info(model).cli != self.cli:
                models = ", ".join(m.id for m in MODELS if m.cli == self.cli)
                raise ConfigError(f"{role}: {model!r} does not run on {self.cli}; its models are {models}")
        if isinstance(self.max_turns, bool) or not isinstance(self.max_turns, int) \
                or not MIN_TURNS <= self.max_turns <= MAX_TURNS:
            raise ConfigError(f"max_turns must be a whole number from {MIN_TURNS} to {MAX_TURNS}, "
                              f"got {self.max_turns!r}")
        return self


DEFAULT_SETTINGS = AgentSettings("claude-code", "haiku", "sonnet", DEFAULT_TURNS)


class SettingsStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def saved(self) -> AgentSettings | None:
        if not self.path.is_file():
            return None
        try:
            return AgentSettings.from_json(json.loads(self.path.read_text(encoding="utf-8")))
        except (ValueError, ConfigError) as error:
            raise ConfigError(f"{self.path}: {error}") from None

    def load(self) -> AgentSettings:
        return self.saved() or DEFAULT_SETTINGS

    def save(self, settings: AgentSettings) -> AgentSettings:
        settings = settings.validated()
        write_atomic(self.path, (json.dumps(settings.to_json(), indent=1) + "\n").encode())
        return settings
