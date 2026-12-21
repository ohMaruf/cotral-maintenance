import logging
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import tomllib
import webbrowser
import zipfile
from pathlib import Path

import requests

from .errors import CotralMaintenanceError
from .settings import Paths

logger = logging.getLogger(__name__)

REPO = Path(__file__).resolve().parent.parent
GITHUB_REPO = "ohMaruf/cotral-maintenance"
RELEASES = f"https://github.com/{GITHUB_REPO}/releases/download"
BUILDS = {"dashboard": REPO / "dashboard", "capture-extension": REPO / "capture-extension"}
MARKER = ".release"
HEALTH_TIMEOUT_S = 120


class LaunchError(CotralMaintenanceError):
    pass


def say(text: str) -> None:
    print(f"[cotral] {text}", flush=True)


def version() -> str:
    return tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]


def tag() -> str:
    return f"v{version()}"


def asset_name(build: str) -> str:
    return f"cotral-{build}.zip"


def dist(build: str) -> Path:
    return BUILDS[build] / "dist"


def _run(argv: list[str], cwd: Path = REPO, check: bool = True) -> subprocess.CompletedProcess:
    exe = shutil.which(argv[0]) or argv[0]
    try:
        result = subprocess.run([exe, *argv[1:]], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    except FileNotFoundError as error:
        raise LaunchError(f"{argv[0]} is not installed: follow the README's setup steps") from error
    if check and result.returncode != 0:
        raise LaunchError(f"`{' '.join(argv)}` failed:\n{(result.stderr or result.stdout).strip()}")
    return result


def update_code() -> None:
    if _run(["git", "status", "--porcelain", "--untracked-files=no"]).stdout.strip():
        say("Local changes found: skipping the update")
        return
    pulled = _run(["git", "pull", "--ff-only", "--quiet"], check=False)
    if pulled.returncode != 0:
        say("Could not download updates (offline?): starting the version you have")
    _run(["git", "submodule", "update", "--init", "--quiet"])


def install_python_packages() -> None:
    uv = os.environ.get("UV") or "uv"
    running_exe = ["--no-install-project"] if os.name == "nt" else []
    _run([uv, "sync", "--inexact", "--quiet", *running_exe, "--extra", "osm", "--extra", "dashboard"])


def prepare_data(paths: Paths) -> None:
    from .dataset import fetch

    dataset = paths.dataset
    if any(state == "lfs-pointer" for _, state in dataset.check()):
        say("Downloading the map data (about 800 MB, once)")
        if _run(["git", "lfs", "version"], check=False).returncode != 0:
            raise LaunchError("Git LFS is missing: install it (see the README), then start again")
        _run(["git", "lfs", "install", "--local"], cwd=dataset.manifest.parent)
        _run(["git", "lfs", "pull"], cwd=dataset.manifest.parent)
    if not (paths.gtfs / "stops.txt").is_file():
        say("Checking and unpacking the bus stop data (once)")
        fetch(dataset, paths.gtfs)
    if not road_map_built(paths.osm_store):
        say("Building the road map (a few minutes, once)")
        built = subprocess.run([sys.executable, "-m", "cotral_maintenance", "osm", "build"], cwd=REPO)
        if built.returncode != 0:
            raise LaunchError("building the road map failed (see the messages above)")


def road_map_built(path: Path) -> bool:
    import sqlite3

    from .osm_store import OsmStore

    if not path.is_file():
        return False
    try:
        return bool(OsmStore(path).meta().get("built_at"))
    except sqlite3.Error:
        return False


def installed(build: str) -> str | None:
    marker = dist(build) / MARKER
    return marker.read_text(encoding="utf-8").strip() if marker.is_file() else None


def unpack(build: str, archive: Path, release: str) -> None:
    target = dist(build)
    staging = target.with_name(target.name + ".partial")
    shutil.rmtree(staging, ignore_errors=True)
    with zipfile.ZipFile(archive) as z:
        z.extractall(staging)
    (staging / MARKER).write_text(release + "\n", encoding="utf-8")
    shutil.rmtree(target, ignore_errors=True)
    staging.replace(target)


def download_builds() -> bool:
    release = tag()
    fresh = False
    for build in BUILDS:
        if installed(build) == release:
            continue
        url = f"{RELEASES}/{release}/{asset_name(build)}"
        say(f"Downloading the {build} ({release})")
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / asset_name(build)
            try:
                with requests.get(url, stream=True, timeout=60) as r:
                    r.raise_for_status()
                    with archive.open("wb") as f:
                        for chunk in r.iter_content(1 << 20):
                            f.write(chunk)
            except requests.RequestException as error:
                raise LaunchError(f"cannot download {url}: {error}") from error
            unpack(build, archive, release)
        fresh = True
    return fresh


def port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


def wait_healthy(process: subprocess.Popen, port: int) -> None:
    deadline = time.monotonic() + HEALTH_TIMEOUT_S
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise LaunchError("the dashboard stopped while starting (see the messages above)")
        try:
            if requests.get(f"http://127.0.0.1:{port}/api/health", timeout=2).ok:
                return
        except requests.RequestException:
            pass
        time.sleep(0.5)
    raise LaunchError(f"the dashboard did not start on port {port}")


def extension_help() -> None:
    say("One-time step in Chrome: open chrome://extensions, switch on 'Developer mode' (top right),")
    say("click 'Load unpacked' and choose this folder:")
    say(f"    {dist('capture-extension')}")
    say("After an update, click the reload arrow on the extension's card in chrome://extensions.")


def start(run: str, port: int, no_router: bool, update: bool, open_browser: bool) -> int:
    paths = Paths.from_env()
    if update:
        say("Checking for updates")
        update_code()
    say("Installing the Python packages")
    install_python_packages()
    prepare_data(paths)
    if download_builds():
        extension_help()
    if not port_free(port):
        raise LaunchError(f"port {port} is in use: is the dashboard already open in another window? "
                          f"Close it, or pass --port {port + 1}")
    argv = [sys.executable, "-m", "cotral_dashboard", "serve", "--run", run, "--port", str(port)]
    process = subprocess.Popen(argv + (["--no-router"] if no_router else []), cwd=REPO,
                               env={**os.environ, "PYTHONUTF8": "1"})
    try:
        wait_healthy(process, port)
        url = f"http://127.0.0.1:{port}"
        say(f"Dashboard ready at {url}")
        say("Keep this window open while you use it. To stop, press Ctrl+C here.")
        if open_browser:
            webbrowser.open(url)
        return process.wait()
    except KeyboardInterrupt:
        return 0
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(10)
            except subprocess.TimeoutExpired:
                process.kill()


def _node(project: Path, *npm_args: str) -> None:
    node = (BUILDS["dashboard"] / ".node-version").read_text(encoding="utf-8").strip()
    _run(["fnm", "install", node], cwd=project)
    built = subprocess.run([shutil.which("fnm") or "fnm", "exec", f"--using={node}", "--", "npm", *npm_args],
                           cwd=project)
    if built.returncode != 0:
        raise LaunchError(f"npm {' '.join(npm_args)} failed in {project.name}")


def release(publish: bool) -> int:
    release_tag = tag()
    out = REPO / "data" / "release" / release_tag
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    for build, project in BUILDS.items():
        say(f"Building the {build}")
        _node(project, "ci", "--no-audit", "--no-fund")
        _node(project, "run", "build")
        archive = out / asset_name(build)
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
            for file in sorted(dist(build).rglob("*")):
                if file.is_file() and file.name != MARKER:
                    z.write(file, file.relative_to(dist(build)).as_posix())
        (dist(build) / MARKER).write_text(release_tag + "\n", encoding="utf-8")
        say(f"{archive}")
    if publish:
        if _run(["git", "status", "--porcelain", "--untracked-files=no"]).stdout.strip():
            raise LaunchError("commit your changes before publishing a release")
        _run(["git", "push", "--quiet"])
        _run(["gh", "release", "create", release_tag, "--repo", GITHUB_REPO, "--target",
              _run(["git", "rev-parse", "HEAD"]).stdout.strip(), "--title", release_tag,
              "--notes", f"Dashboard and capture extension builds for {release_tag}",
              *(str(out / asset_name(b)) for b in BUILDS)])
        say(f"Published {release_tag}")
    return 0
