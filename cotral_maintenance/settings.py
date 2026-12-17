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

    @property
    def settings(self) -> Path:
        return self.runs / SETTINGS_FILE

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
MODELS = (
    Model("haiku", "claude-code", "Claude Haiku", "light", "Fast, and light on your Claude usage limits"),
    Model("sonnet", "claude-code", "Claude Sonnet", "strong", "More careful, slower, uses more of your limits"),
    Model("gpt-6-luna", "codex", "GPT-6 Luna", "light", "Fast, and light on your ChatGPT usage limits"),
    Model("gpt-6.1-terra", "codex", "GPT-6.1 Terra", "strong", "More careful, slower, uses more of your limits"),
    Model("gemini-4-hydrogen-low", "agy", "Gemini 4 Hydrogen", "light",
          "Fast, and light on your Gemini usage limits"),
    Model("gemini-4-neon-low", "agy", "Gemini 4 Neon", "strong", "More careful, slower, uses more of your limits"),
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
class Agent:
    cli: str
    model: str


@dataclass(frozen=True)
class ModelSpec:
    role: str
    dialect: str
    model: str

    def describe(self) -> dict:
        return {"role": self.role, "dialect": self.dialect, "model": self.model, "effort": EFFORT}


@dataclass(frozen=True)
class AgentSettings:
    explorer: Agent
    scorer: Agent
    max_turns: int

    def spec(self, role: str) -> ModelSpec:
        agent = getattr(self, role)
        return ModelSpec(role, agent.cli, agent.model)

    def to_json(self) -> dict:
        return asdict(self)

    @classmethod
    def from_json(cls, data: dict) -> "AgentSettings":
        try:
            settings = cls(Agent(**data["explorer"]), Agent(**data["scorer"]), data["max_turns"])
        except (KeyError, TypeError) as error:
            raise ConfigError(f"agent settings need explorer and scorer {{cli, model}} and max_turns: {error}") from None
        return settings.validated()

    def validated(self) -> "AgentSettings":
        for role in ROLES:
            agent = getattr(self, role)
            if agent.cli not in CLI_DIALECTS:
                raise ConfigError(f"{role}: the CLI must be one of {', '.join(CLI_DIALECTS)}, got {agent.cli!r}")
            if model_info(agent.model).cli != agent.cli:
                models = ", ".join(m.id for m in MODELS if m.cli == agent.cli)
                raise ConfigError(f"{role}: {agent.model!r} does not run on {agent.cli}; its models are {models}")
        if isinstance(self.max_turns, bool) or not isinstance(self.max_turns, int) \
                or not MIN_TURNS <= self.max_turns <= MAX_TURNS:
            raise ConfigError(f"max_turns must be a whole number from {MIN_TURNS} to {MAX_TURNS}, "
                              f"got {self.max_turns!r}")
        return self


DEFAULT_SETTINGS = AgentSettings(Agent("claude-code", "haiku"), Agent("claude-code", "sonnet"), DEFAULT_TURNS)


class SettingsStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def saved(self) -> AgentSettings | None:
        if not self.path.is_file():
            return None
        try:
            return AgentSettings.from_json(json.loads(self.path.read_text()))
        except (ValueError, ConfigError) as error:
            raise ConfigError(f"{self.path}: {error}") from None

    def load(self) -> AgentSettings:
        return self.saved() or DEFAULT_SETTINGS

    def save(self, settings: AgentSettings) -> AgentSettings:
        settings = settings.validated()
        write_atomic(self.path, (json.dumps(settings.to_json(), indent=1) + "\n").encode())
        return settings
