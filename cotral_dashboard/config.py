from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DIST = Path("dashboard/dist/dashboard/browser")


def repo_path(path: Path | str) -> Path:
    path = Path(path)
    return path if path.is_absolute() else REPO_ROOT / path


@dataclass(frozen=True)
class Settings:
    run: Path
    host: str = "127.0.0.1"
    port: int = 8765
    profile: str | None = None
    images: str = "browser"
    concurrency: int | None = None
    max_turns: int | None = None
    router: bool = True
    frontend_dist: Path = DEFAULT_DIST
