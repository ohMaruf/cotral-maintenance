import hashlib
import logging
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import webbrowser
import zipfile
from pathlib import Path

import requests

from .errors import CotralMaintenanceError
from .settings import Paths

logger = logging.getLogger(__name__)

REPO = Path(__file__).resolve().parent.parent
BUILDS = {"dashboard": REPO / "dashboard", "capture-extension": REPO / "capture-extension"}
MARKER = ".source-stamp"
GITHUB_REPO = "ohMaruf/cotral-maintenance"
PREBUILT_TAG = "prebuilt"
PREBUILT_URL = f"https://github.com/{GITHUB_REPO}/releases/download/{PREBUILT_TAG}"
HEALTH_TIMEOUT_S = 120


class LaunchError(CotralMaintenanceError):
    pass


def say(text: str) -> None:
    print(f"[cotral] {text}", flush=True)


def dist(build: str) -> Path:
    return BUILDS[build] / "dist"


def _run(argv: list[str], cwd: Path = REPO, check: bool = True, stdin: str | None = None) -> subprocess.CompletedProcess:
    exe = shutil.which(argv[0]) or argv[0]
    try:
        result = subprocess.run([exe, *argv[1:]], cwd=cwd, input=stdin, capture_output=True, text=True, encoding="utf-8", errors="replace",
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


def node_version() -> str:
    return (BUILDS["dashboard"] / ".node-version").read_text(encoding="utf-8").strip()


def source_files(project: Path) -> list[str]:
    listed = _run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "."], cwd=project)
    return sorted(name for name in listed.stdout.split("\0") if name and (project / name).is_file())


def source_stamp(project: Path) -> str:
    names = source_files(project)
    blobs = _run(["git", "hash-object", "--stdin-paths"], cwd=project,
                 stdin="\n".join(str(project.resolve() / name) for name in names)).stdout.split()
    digest = hashlib.sha256(node_version().encode())
    for name, blob in zip(names, blobs, strict=True):
        digest.update(f"{name}\0{blob}\n".encode())
    return digest.hexdigest()


def built_stamp(build: str) -> str | None:
    marker = dist(build) / MARKER
    return marker.read_text(encoding="utf-8").strip() if marker.is_file() else None


def npm_command(fnm: str, windows: bool = os.name == "nt") -> list[str]:
    if not windows:
        return ["npm"]
    node = _run([fnm, "exec", f"--using={node_version()}", "--", "node", "-p", "process.execPath"]).stdout.strip()
    cli = Path(node).parent / "node_modules" / "npm" / "bin" / "npm-cli.js"
    if not cli.is_file():
        raise LaunchError(f"npm is missing from the Node.js that fnm installed ({cli}): run "
                          f"`fnm uninstall {node_version()}` and start again")
    return ["node", str(cli)]


def _npm(project: Path, *npm_args: str) -> None:
    fnm = shutil.which("fnm")
    if fnm is None:
        raise LaunchError("fnm is not installed: follow the README's setup steps, then start again")
    command = [fnm, "exec", f"--using={node_version()}", "--", *npm_command(fnm), *npm_args]
    built = subprocess.run(command, cwd=project)
    if built.returncode != 0:
        raise LaunchError(f"npm {' '.join(npm_args)} failed in {project.name} (see the messages above)")


def prebuilt_name(build: str, stamp: str) -> str:
    return f"{build}-{stamp[:20]}.zip"


def download_prebuilt(build: str, stamp: str) -> bool:
    url = f"{PREBUILT_URL}/{prebuilt_name(build, stamp)}"
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / "build.zip"
        try:
            with requests.get(url, stream=True, timeout=60) as r:
                if r.status_code == 404:
                    return False
                r.raise_for_status()
                with archive.open("wb") as f:
                    for chunk in r.iter_content(1 << 20):
                        f.write(chunk)
            target = dist(build)
            staging = target.with_name(target.name + ".partial")
            shutil.rmtree(staging, ignore_errors=True)
            with zipfile.ZipFile(archive) as z:
                z.extractall(staging)
        except (requests.RequestException, zipfile.BadZipFile) as error:
            say(f"Could not download the prebuilt {build} ({error}): building it instead")
            return False
    (staging / MARKER).write_text(stamp + "\n", encoding="utf-8")
    shutil.rmtree(target, ignore_errors=True)
    staging.replace(target)
    return True


def build_with_node(project: Path, stamp: str) -> None:
    if shutil.which("fnm"):
        _run(["fnm", "install", node_version()], cwd=project)
    lock, installed_lock = project / "package-lock.json", project / "node_modules" / ".package-lock.json"
    if not installed_lock.is_file() or lock.stat().st_mtime > installed_lock.stat().st_mtime:
        _npm(project, "ci", "--no-audit", "--no-fund")
    _npm(project, "run", "build")
    (project / "dist" / MARKER).write_text(stamp + "\n", encoding="utf-8")


def build_apps() -> list[str]:
    rebuilt = []
    for build, project in BUILDS.items():
        stamp = source_stamp(project)
        if built_stamp(build) == stamp:
            continue
        if download_prebuilt(build, stamp):
            say(f"Downloaded the prebuilt {build}")
        else:
            say(f"Building the {build} (a few minutes the first time)")
            build_with_node(project, stamp)
        rebuilt.append(build)
    return rebuilt


def publish_prebuilt() -> int:
    if shutil.which("gh") is None:
        raise LaunchError("publishing needs the GitHub CLI (gh), logged in to the repository")
    if _run(["gh", "release", "view", PREBUILT_TAG, "--repo", GITHUB_REPO], check=False).returncode != 0:
        _run(["gh", "release", "create", PREBUILT_TAG, "--repo", GITHUB_REPO, "--latest=false",
              "--title", "Prebuilt dashboard and Chrome extension",
              "--notes", "Downloaded by `cotral start` when the sources match; named after their fingerprint."])
    published = set(_run(["gh", "release", "view", PREBUILT_TAG, "--repo", GITHUB_REPO, "--json", "assets",
                          "-q", ".assets[].name"]).stdout.split())
    out = REPO / "data" / "prebuilt"
    shutil.rmtree(out, ignore_errors=True)
    tree = out / "tree"
    out.mkdir(parents=True)
    _run(["git", "worktree", "add", "--detach", "--quiet", str(tree), "HEAD"])
    try:
        for build, project in BUILDS.items():
            clean = tree / project.relative_to(REPO)
            stamp = source_stamp(clean)
            name = prebuilt_name(build, stamp)
            if name in published:
                say(f"{name} is already published")
                continue
            say(f"Building the {build} from the last commit")
            build_with_node(clean, stamp)
            archive = out / name
            with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
                for file in sorted((clean / "dist").rglob("*")):
                    if file.is_file() and file.name != MARKER:
                        z.write(file, file.relative_to(clean / "dist").as_posix())
            _run(["gh", "release", "upload", PREBUILT_TAG, str(archive), "--repo", GITHUB_REPO])
            say(f"Published {name}")
    finally:
        _run(["git", "worktree", "remove", "--force", str(tree)], check=False)
    return 0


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
    say("The Chrome extension is new or updated. In Chrome, open chrome://extensions:")
    say("  first time: switch on 'Developer mode' (top right), click 'Load unpacked' and choose this folder:")
    say(f"    {dist('capture-extension')}")
    say("  already installed: click the reload arrow on the 'Cotral Street View Capture' card.")


def start(run: str, port: int, no_router: bool, update: bool, open_browser: bool) -> int:
    paths = Paths.from_env()
    if update:
        say("Checking for updates")
        update_code()
    say("Installing the Python packages")
    install_python_packages()
    prepare_data(paths)
    if "capture-extension" in build_apps():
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
