import base64
import inspect
import io
import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import anyio
import uvicorn
from mcp.server.mcpserver import Image, MCPServer
from PIL import Image as PILImage

from ..browser.server import CaptureError
from ..errors import ApiError, CotralMaintenanceError
from ..settings import EFFORT
from .llm import MAX_REPEATS, STALL_END, STALL_NUDGE, TOOLS, call, check, progress
from .session import Session, ToolError

CHILD_ENV_DROP = {"ANTHROPIC_API_KEY", "CLAUDE_CODE_CHILD_SESSION", "CLAUDE_CODE_MESSAGING_SOCKET",
                  "CLAUDE_CODE_MESSAGING_TOKEN", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_SESSION_ATTENDED",
                  "CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT"}
VISION_TIMEOUT_S = 300
STATUS_TIMEOUT_S = 20
EXPLORER_TIMEOUT_S = 3600
EXTRA_AGENT_TURNS = 10
GRACE_AFTER_END_S = 60
MCP_TOOL_TIMEOUT_S = 900
MAX_CAPTURE_FAILURES = 2
AGY_APP = "/Applications/Gemini.app/Contents/Helpers/agy"
LIMIT_WORDS = re.compile(r"usage limit|rate limit|limit reached|out of extra usage|credit balance|"
                         r"please run /login|not logged in|sign in|invalid api key|quota|resource.exhausted",
                         re.I)
TOOL_NAMES = [t["function"]["name"] for t in TOOLS]


def child_env() -> dict:
    return {k: v for k, v in os.environ.items() if k not in CHILD_ENV_DROP}


def exe(argv: list[str]) -> list[str]:
    return [shutil.which(argv[0]) or argv[0], *argv[1:]]


def agy_binary() -> str:
    return os.environ.get("AGY") or shutil.which("agy") or AGY_APP


def _version(argv: list[str]) -> str:
    try:
        return subprocess.run(exe(argv), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, env=child_env()).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"


@dataclass(frozen=True)
class CliStatus:
    cli: str
    installed: bool
    logged_in: bool | None
    detail: str
    models: list[str] | None = None


def _probe(argv: list[str]) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(exe(argv), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=STATUS_TIMEOUT_S, env=child_env(),
                              stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None


def _claude_status() -> CliStatus:
    if not shutil.which("claude"):
        return CliStatus("claude-code", False, None, "Claude Code is not installed")
    run = _probe(["claude", "auth", "status"])
    try:
        state = json.loads(run.stdout) if run else {}
    except ValueError:
        state = {}
    if "loggedIn" not in state:
        return CliStatus("claude-code", True, None, "could not read `claude auth status`")
    if not state["loggedIn"]:
        return CliStatus("claude-code", True, False, "not logged in: run `claude` and log in")
    return CliStatus("claude-code", True, True, f"logged in ({state.get('authMethod') or 'unknown method'})")


def _codex_status() -> CliStatus:
    if not shutil.which("codex"):
        return CliStatus("codex", False, None, "Codex is not installed")
    run = _probe(["codex", "login", "status"])
    if run is None:
        return CliStatus("codex", True, None, "could not run `codex login status`")
    text = (run.stdout or run.stderr).strip()
    if run.returncode == 0 and text.lower().startswith("logged in"):
        return CliStatus("codex", True, True, text)
    return CliStatus("codex", True, False, text or "not logged in: run `codex login`")


def _agy_status() -> CliStatus:
    binary = agy_binary()
    if not (shutil.which(binary) or Path(binary).is_file()):
        return CliStatus("agy", False, None, "Antigravity is not installed")
    run = _probe([binary, "models"])
    if run is None:
        return CliStatus("agy", True, None, "could not run `agy models`")
    models = [line.split()[0] for line in run.stdout.splitlines() if line.strip() and not line.startswith("Fetching")]
    if run.returncode == 0 and models:
        return CliStatus("agy", True, True, f"logged in, {len(models)} models available", models)
    return CliStatus("agy", True, False, (run.stderr or run.stdout).strip()[-300:] or "not logged in: run `agy login`")


def cli_statuses() -> list[CliStatus]:
    with ThreadPoolExecutor(3) as pool:
        return list(pool.map(lambda probe: probe(), (_claude_status, _codex_status, _agy_status)))


def _jpeg(path: Path) -> Image:
    img = PILImage.open(path).convert("RGB")
    buffer = io.BytesIO()
    img.save(buffer, format="JPEG", quality=88)
    return Image(data=buffer.getvalue(), format="jpeg")


def _data_bytes(url: str) -> tuple[bytes, str]:
    header, data = url.split(",", 1)
    media = header.split(":", 1)[1].split(";", 1)[0]
    return base64.b64decode(data), media.split("/", 1)[1]


def _flatten(messages: list[dict]) -> tuple[str, list[dict]]:
    system = "\n".join(m["content"] for m in messages if m["role"] == "system" and isinstance(m["content"], str))
    parts = []
    for m in messages:
        if m["role"] == "user":
            parts += m["content"] if isinstance(m["content"], list) else [{"type": "text", "text": m["content"]}]
    return system, parts


def _limited(detail: str) -> bool:
    return bool(LIMIT_WORDS.search(detail))


class _Http:
    def __init__(self, mcp: MCPServer) -> None:
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        config = uvicorn.Config(mcp.streamable_http_app(), log_level="warning", lifespan="on")
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, kwargs={"sockets": [self.sock]}, daemon=True)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/mcp"

    def __enter__(self) -> "_Http":
        self.thread.start()
        deadline = time.monotonic() + 20
        while not self.server.started:
            if time.monotonic() > deadline or not self.thread.is_alive():
                raise RuntimeError("an MCP server did not start")
            time.sleep(0.05)
        return self

    def __exit__(self, *exc) -> None:
        self.server.should_exit = True
        self.thread.join(timeout=10)
        self.sock.close()


class ClaudeCodeClient:

    def __init__(self, model: str, cwd: Path) -> None:
        self.model = model
        self.cwd = cwd
        self.fatal: str | None = None

    def complete(self, messages: list[dict]):
        if self.fatal:
            return 0, self.fatal, 0.0
        system, parts = _flatten(messages)
        content = []
        for part in parts:
            if part["type"] == "text":
                content.append({"type": "text", "text": part["text"]})
            elif part["type"] == "image_url":
                header, data = part["image_url"]["url"].split(",", 1)
                media = header.split(":", 1)[1].split(";", 1)[0]
                content.append({"type": "image", "source": {"type": "base64", "media_type": media, "data": data}})
        message = {"type": "user", "message": {"role": "user", "content": content}}
        command = ["claude", "-p", "--model", self.model, "--effort", EFFORT, "--tools", "", "--strict-mcp-config",
                   "--setting-sources", "", "--no-session-persistence", "--input-format", "stream-json",
                   "--output-format", "stream-json", "--verbose"]
        if system:
            command += ["--system-prompt", system]
        started = time.monotonic()
        try:
            run = subprocess.run(exe(command), input=json.dumps(message) + "\n", capture_output=True, text=True, encoding="utf-8", errors="replace",
                                 env=child_env(), cwd=self.cwd, timeout=VISION_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            return 0, "timed out", time.monotonic() - started
        seconds = time.monotonic() - started
        result = _last_event(run.stdout, lambda e: e.get("type") == "result")
        if result is None or result.get("is_error"):
            detail = str((result or {}).get("result") or run.stderr or run.stdout)[-500:]
            if _limited(detail):
                self.fatal = f"claude: {detail.strip()}"
            return 0, f"claude -p failed (exit {run.returncode}): {detail}", seconds
        return 200, {"choices": [{"message": {"content": str(result.get("result") or "")}}]}, seconds

    def close(self) -> None:
        pass


def _last_event(stdout: str, wanted: Callable[[dict], bool]) -> dict | None:
    for line in reversed(stdout.splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if wanted(entry):
            return entry
    return None


def _codex_command(model: str, instructions: str, cwd: Path, extra: list[str] = ()) -> list[str]:
    return ["codex", "exec", "--json", "--ephemeral", "--skip-git-repo-check", "--ignore-user-config", "--ignore-rules",
            "-s", "read-only", "-m", model, "-c", f"model_reasoning_effort={json.dumps(EFFORT)}",
            "-c", f"developer_instructions={json.dumps(instructions)}", "-C", str(cwd), *extra]


def _codex_failure(entry: dict | None) -> str | None:
    if entry is not None and entry.get("type") == "turn.completed":
        return None
    error = (entry or {}).get("error") or {}
    return str((entry or {}).get("message") or error.get("message") or "no result")


def _codex_answer(stdout: str) -> str | None:
    item = (_last_event(stdout, lambda e: e.get("type") == "item.completed"
                        and (e.get("item") or {}).get("type") == "agent_message") or {}).get("item") or {}
    return item.get("text")


class CodexClient:

    def __init__(self, model: str) -> None:
        self.model = model
        self.fatal: str | None = None
        self.root = Path(tempfile.mkdtemp(prefix="cotral-codex-"))

    def complete(self, messages: list[dict]):
        if self.fatal:
            return 0, self.fatal, 0.0
        system, parts = _flatten(messages)
        folder = Path(tempfile.mkdtemp(dir=self.root))
        lines, images = [], []
        for part in parts:
            if part["type"] == "text":
                lines.append(part["text"])
                continue
            data, ext = _data_bytes(part["image_url"]["url"])
            path = folder / f"image_{len(images) + 1}.{ext}"
            path.write_bytes(data)
            images.append(f"--image={path}")
            lines.append(f"[image {len(images)}]")
        command = _codex_command(self.model, system or "Answer the request about the attached images.", folder,
                                 images)
        started = time.monotonic()
        try:
            run = subprocess.run(exe(command), input="\n".join(lines), capture_output=True, text=True, encoding="utf-8", errors="replace", env=child_env(),
                                 timeout=VISION_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            return 0, "timed out", time.monotonic() - started
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        seconds = time.monotonic() - started
        final = _last_event(run.stdout, lambda e: e.get("type") in ("turn.completed", "turn.failed", "error"))
        failure = _codex_failure(final)
        answer = _codex_answer(run.stdout)
        if failure or answer is None:
            detail = (failure or run.stderr or run.stdout)[-500:]
            if _limited(detail):
                self.fatal = f"codex: {detail.strip()}"
            return 0, f"codex exec failed (exit {run.returncode}): {detail}", seconds
        return 200, {"choices": [{"message": {"content": answer}}]}, seconds

    def close(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)


def _agy_workspace(root: Path, agent: str, description: str, body: str, server: str | None = None,
                   url: str | None = None, tools: list[str] = ()) -> None:
    agents = root / ".agents" / "agents"
    agents.mkdir(parents=True, exist_ok=True)
    if server:
        (root / ".agents" / "mcp_config.json").write_text(json.dumps({"mcpServers": {server: {
            "url": url, "timeoutSeconds": MCP_TOOL_TIMEOUT_S, "tools": {t: {"eager": True} for t in tools}}}}), encoding="utf-8")
    (agents / f"{agent}.md").write_text(f"---\nname: {agent}\ndescription: {description}\ntools:\n  - read_file\n"
                                        f"subagent: false\n---\n{body}\n", encoding="utf-8")


def _agy_command(model: str, agent: str, prompt: str, timeout_s: int, server: str | None = None) -> list[str]:
    command = [agy_binary(), "-p", prompt, "--model", model, "--effort", EFFORT, "--agent", agent,
               "--output-format", "stream-json", "--disable-slash-commands", "--print-timeout", f"{timeout_s}s"]
    if server:
        command += ["--settings", json.dumps({"permissions": {"allow": [f"mcp({server}/*)"]}})]
    return command


def _agy_result(stdout: str) -> dict:
    return (_last_event(stdout, lambda e: e.get("event") == "result") or {}).get("result") or {}


class AgyClient:
    AGENT = "looker"

    def __init__(self, model: str) -> None:
        self.model = model
        self.fatal: str | None = None
        self.root = Path(tempfile.mkdtemp(prefix="cotral-agy-"))
        _agy_workspace(self.root, self.AGENT, "Answers one request about photos.",
                       "You answer one request about photos. The request names image files: open every one of them "
                       "with read_file, in order, before answering. Then reply with the answer only, in the format "
                       "the request asks for.")

    def complete(self, messages: list[dict]):
        if self.fatal:
            return 0, self.fatal, 0.0
        system, parts = _flatten(messages)
        folder = Path(tempfile.mkdtemp(dir=self.root))
        lines = [system] if system else []
        for part in parts:
            if part["type"] == "text":
                lines.append(part["text"])
                continue
            data, ext = _data_bytes(part["image_url"]["url"])
            path = folder / f"image_{len(list(folder.iterdir())) + 1}.{ext}"
            path.write_bytes(data)
            lines.append(f"[image file: {path}]")
        prompt = "\n".join(lines)
        started = time.monotonic()
        try:
            run = subprocess.run(exe(_agy_command(self.model, self.AGENT, prompt, VISION_TIMEOUT_S)), capture_output=True,
                                 text=True, encoding="utf-8", errors="replace", env=child_env(), cwd=self.root, timeout=VISION_TIMEOUT_S + 30,
                                 stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return 0, "timed out", time.monotonic() - started
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        seconds = time.monotonic() - started
        result = _agy_result(run.stdout)
        if result.get("status") != "SUCCESS":
            detail = str(result.get("error") or run.stderr or run.stdout)[-500:]
            if _limited(detail):
                self.fatal = f"agy: {detail.strip()}"
            return 0, f"agy failed (exit {run.returncode}): {detail}", seconds
        return 200, {"choices": [{"message": {"content": str(result.get("response") or "")}}]}, seconds

    def close(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)


class Gate:
    def __init__(self, session: Session, references: list[Path], draw_map: Callable, max_turns: int,
                 log: Callable[[dict], None]) -> None:
        self.session = session
        self.references = references
        self.draw_map = draw_map
        self.max_turns = max_turns
        self.log = log
        self.lock = threading.Lock()
        self.turns = 0
        self.stalled = 0
        self.repeats = 0
        self.last_failure: str | None = None
        self.ended: str | None = None
        self.ended_at: float | None = None
        self.fatal: BaseException | None = None
        self.begun: tuple[str, list[Path]] | None = None
        self.capture_failures = 0

    def end(self, reason: str) -> None:
        if self.ended is None:
            self.ended = reason
            self.ended_at = time.monotonic()

    def __call__(self, name: str, args: dict) -> tuple[str, list[Path]]:
        with self.lock:
            if self.ended is not None:
                return f"The search is over ({self.ended}). Stop now.", []
            session = self.session
            if name == "begin" and self.begun is not None:
                return self.begun
            self.turns += 1
            before = progress(session)
            failed = None
            images: list[Path] = []
            try:
                problem = check(name, args)
                if problem:
                    raise ToolError(problem)
                result = call(session, name, args, self.references, self.draw_map)
                text, images = result.text, list(result.images)
                self.capture_failures = 0
            except ToolError as error:
                session.log_error(name, args, str(error))
                failed = f"{name}:{error}"
                text = f"ERROR: {error}"
            except (CotralMaintenanceError, OSError) as error:
                failed = f"{name}:{type(error).__name__}"
                self.capture_failures = self.capture_failures + 1 if isinstance(error, CaptureError) else 0
                if self.capture_failures >= MAX_CAPTURE_FAILURES:
                    self.fatal = error
                    self.end("the browser capture failed")
                    return f"ERROR: {error}. The search is over. Stop now.", []
                if isinstance(error, ApiError) and error.fatal:
                    self.fatal = error
                    self.end("Google refused a request")
                    return f"ERROR: {error}. The search is over. Stop now.", []
                text = (f"ERROR: a network request failed ({type(error).__name__}) and the call did not "
                        f"complete. Try again or try something else.")
                session.log_error(name, args, f"{type(error).__name__}: {error}")
            self.log({"turn": self.turns, "tool": name, "result": text[:4000], "images": [p.name for p in images]})
            self.repeats = self.repeats + 1 if failed and failed == self.last_failure else (1 if failed else 0)
            self.last_failure = failed
            self.stalled = 0 if progress(session) != before else self.stalled + 1
            if session.outcome is not None:
                self.end("outcome")
            elif self.repeats >= MAX_REPEATS:
                self.end("stuck repeating a failing call")
            elif session.exhausted():
                self.end(session.exhausted())
            elif self.stalled >= STALL_END:
                self.end("stalled")
            elif self.turns >= self.max_turns:
                self.end("turn cap")
            if self.ended is not None:
                text += f"\n\nHARNESS: the search is over ({self.ended}). Stop now."
            elif self.repeats >= 2:
                text += ("\n\nHARNESS: That call failed again with the same error. Read the error, fix the arguments "
                         "or do something else.")
            elif self.stalled == STALL_NUDGE:
                text += "\n\nHARNESS: The last turns changed nothing."
            if name == "begin" and not failed:
                self.begun = (text, images)
            return text, images


def _server(gate: Gate, deliver: Callable[[str, list[Path]], list]) -> MCPServer:
    mcp = MCPServer("explorer")
    specs = {t["function"]["name"]: t["function"]["description"] for t in TOOLS}

    def tool(fn):
        async def run(**args) -> list:
            text, images = await anyio.to_thread.run_sync(lambda: gate(fn.__name__, args))
            return deliver(text, images)

        run.__name__ = fn.__name__
        run.__signature__ = inspect.signature(fn)
        run.__annotations__ = {**fn.__annotations__, "return": list}
        mcp.tool(name=fn.__name__, description=specs[fn.__name__])(run)

    def begin() -> list: ...
    def sweep(at_m: float) -> list: ...
    def zoom(photo: int, x: float, y: float, fov: float, what: str) -> list: ...
    def look_from(candidate: int) -> list: ...
    def mark_candidate(photo: int, x: float, y: float, kind: str, same_as: int | None = None) -> list: ...
    def confirm(candidate: int) -> list: ...
    def submit_found(candidate: int) -> list: ...
    def find_other_scans(at_m: float) -> list: ...
    def show_map() -> list: ...

    for fn in (begin, sweep, zoom, look_from, mark_candidate, confirm, submit_found, find_other_scans, show_map):
        tool(fn)
    return mcp


class ClaudeCodeBackend:
    PREFIX = "mcp__explorer__"

    def version(self) -> str:
        return _version(["claude", "--version"])

    def vision(self, model: str, cwd: Path) -> ClaudeCodeClient:
        return ClaudeCodeClient(model, cwd)

    def deliver(self, text: str, images: list[Path]) -> list:
        return [text, *(_jpeg(p) for p in images)]

    def prepare(self, model: str, prompt: str, task: str, url: str, max_turns: int, work: Path,
                cwd: Path) -> tuple[list[str], Path]:
        config = work / "mcp.json"
        config.write_text(json.dumps({"mcpServers": {"explorer": {"type": "http", "url": url,
                                                                  "timeout": MCP_TOOL_TIMEOUT_S * 1000}}}), encoding="utf-8")
        return ["claude", "-p", "--model", model, "--effort", EFFORT, "--mcp-config", str(config),
                "--strict-mcp-config", "--setting-sources", "", "--tools", "", "--allowedTools", f"{self.PREFIX}*",
                "--no-session-persistence", "--output-format", "stream-json", "--verbose",
                "--max-turns", str(max_turns + EXTRA_AGENT_TURNS), "--system-prompt", prompt, task], cwd

    def lines(self, entry: dict, turn: int) -> list[dict]:
        if entry.get("type") != "assistant":
            return []
        lines = []
        message = entry.get("message") or {}
        finish = message.get("stop_reason")
        calls = [{"name": b["name"].removeprefix(self.PREFIX), "arguments": json.dumps(b.get("input") or {})}
                 for b in message.get("content") or [] if b.get("type") == "tool_use"]
        for block in message.get("content") or []:
            if block.get("type") == "thinking" and block.get("thinking"):
                lines.append({"turn": turn, "finish": finish, "reasoning": block["thinking"]})
            elif block.get("type") == "text" and block.get("text"):
                lines.append({"turn": turn, "finish": finish, "content": block["text"]})
        if calls:
            lines.append({"turn": turn, "finish": finish, "tool_calls": calls})
        return lines

    def failure(self, entry: dict | None) -> str | None:
        if entry is not None and entry.get("type") == "result" and not entry.get("is_error"):
            return None
        return str((entry or {}).get("result") or "no result")

    def is_result(self, entry: dict) -> bool:
        return entry.get("type") == "result"


class AgyBackend:
    PREFIX = "mcp_explorer_"

    def __init__(self) -> None:
        self.texts: dict[int, str] = {}
        self.root: Path | None = None
        self.delivered = 0

    def version(self) -> str:
        return "agy " + _version([agy_binary(), "--version"])

    def vision(self, model: str, cwd: Path) -> AgyClient:
        return AgyClient(model)

    def deliver(self, text: str, images: list[Path]) -> list:
        if not images:
            return [text]
        files = []
        for path in images:
            self.delivered += 1
            target = self.root / "photos" / f"{self.delivered:03d}_{path.name}"
            shutil.copyfile(path, target)
            files.append(str(target))
        return [text + "\n\nIMAGES of this result, in order (open each with read_file to see it):\n"
                + "\n".join(files)]

    def prepare(self, model: str, prompt: str, task: str, url: str, max_turns: int, work: Path,
                cwd: Path) -> tuple[list[str], Path]:
        self.root = Path(tempfile.mkdtemp(prefix="cotral-agy-explorer-"))
        (self.root / "photos").mkdir()
        _agy_workspace(self.root, "explorer", "Finds one Cotral bus stop through the explorer tools.", prompt,
                       "explorer", url, TOOL_NAMES)
        task += " Tool results name image files: open each with read_file to see it."
        return _agy_command(model, "explorer", task, EXPLORER_TIMEOUT_S, "explorer"), self.root

    def lines(self, entry: dict, turn: int) -> list[dict]:
        if entry.get("event") != "step_update":
            return []
        update = entry.get("step_update") or {}
        step = update.get("step_index", -1)
        if update.get("step_type") == "agent_response":
            self.texts[step] = self.texts.get(step, "") + (update.get("text_delta") or "")
            if update.get("state") != "DONE":
                return []
            text = self.texts.pop(step, "").strip()
            return [{"turn": turn, "finish": "stop", "content": text}] if text else []
        if update.get("step_type") == "tool" and update.get("state") == "DONE":
            info = update.get("tool_info") or {}
            name = str(info.get("name") or update.get("tool_name") or "")
            if name.startswith(self.PREFIX):
                turn -= 1
            return [{"turn": turn, "finish": "tool_calls", "tool_calls": [{
                "name": name.removeprefix(self.PREFIX), "arguments": json.dumps(info.get("parameters") or {})}]}]
        return []

    def failure(self, entry: dict | None) -> str | None:
        result = (entry or {}).get("result") or {}
        if result.get("status") == "SUCCESS":
            return None
        return str(result.get("error") or "no result")

    def is_result(self, entry: dict) -> bool:
        return entry.get("event") == "result"

    def cleanup(self) -> None:
        if self.root is not None:
            shutil.rmtree(self.root, ignore_errors=True)


class CodexBackend:
    SERVER = "explorer"

    def version(self) -> str:
        return _version(["codex", "--version"])

    def vision(self, model: str, cwd: Path) -> CodexClient:
        return CodexClient(model)

    def deliver(self, text: str, images: list[Path]) -> list:
        return [text, *(_jpeg(p) for p in images)]

    def prepare(self, model: str, prompt: str, task: str, url: str, max_turns: int, work: Path,
                cwd: Path) -> tuple[list[str], Path]:
        server = f"mcp_servers.{self.SERVER}"
        return _codex_command(model, prompt, work, [
            "-c", f"{server}.url={json.dumps(url)}", "-c", f"{server}.tool_timeout_sec={MCP_TOOL_TIMEOUT_S}",
            "-c", f"{server}.startup_timeout_sec=30", task]), work

    def lines(self, entry: dict, turn: int) -> list[dict]:
        item = entry.get("item") or {}
        kind = item.get("type")
        if entry.get("type") == "item.started" and kind == "mcp_tool_call" and item.get("server") == self.SERVER:
            arguments = item.get("arguments")
            return [{"turn": turn, "finish": "tool_calls", "tool_calls": [{
                "name": item.get("tool"),
                "arguments": arguments if isinstance(arguments, str) else json.dumps(arguments or {})}]}]
        if entry.get("type") != "item.completed":
            return []
        if kind == "agent_message" and item.get("text"):
            return [{"turn": turn, "finish": "stop", "content": item["text"]}]
        if kind == "reasoning" and item.get("text"):
            return [{"turn": turn, "finish": None, "reasoning": item["text"]}]
        return []

    def failure(self, entry: dict | None) -> str | None:
        return _codex_failure(entry)

    def is_result(self, entry: dict) -> bool:
        return entry.get("type") in ("turn.completed", "turn.failed", "error")


BACKENDS = {"claude-code": ClaudeCodeBackend, "agy": AgyBackend, "codex": CodexBackend}


def cli_version(dialect: str) -> str:
    return BACKENDS[dialect]().version()


def vision_client(dialect: str, model: str, cwd: Path):
    return BACKENDS[dialect]().vision(model, cwd)


class CliExplorer:
    def __init__(self, dialect: str, model: str, prompt: str, references: list[Path], draw_map: Callable, cwd: Path,
                 max_turns: int, should_stop: Callable[[], bool] = lambda: False) -> None:
        self.backend = BACKENDS[dialect]()
        self.model = model
        self.prompt = prompt
        self.references = references
        self.draw_map = draw_map
        self.cwd = cwd
        self.max_turns = max_turns
        self.should_stop = should_stop

    def run(self, session: Session, work: Path, log: Callable[[dict], None], vision) -> tuple[str, int]:
        gate = Gate(session, self.references, self.draw_map, self.max_turns, log)
        task = f"Find bus stop {session.world.stop.stop_id}. Start with begin()."
        try:
            with _Http(_server(gate, self.backend.deliver)) as http:
                command, cwd = self.backend.prepare(self.model, self.prompt, task, http.url, self.max_turns, work,
                                                    self.cwd)
                agent = subprocess.Popen(exe(command), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                         stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", env=child_env(), cwd=cwd)
                threading.Thread(target=self._watch, args=(agent, gate), daemon=True).start()
                result = None
                tail: list[str] = []
                for raw in agent.stdout:
                    tail = [*tail[-20:], raw]
                    try:
                        entry = json.loads(raw)
                    except ValueError:
                        continue
                    if self.backend.is_result(entry):
                        result = entry
                    for line in self.backend.lines(entry, gate.turns + 1):
                        log(line)
                agent.wait()
        finally:
            getattr(self.backend, "cleanup", lambda: None)()
        if gate.fatal is not None:
            raise gate.fatal
        if self.should_stop():
            return "interrupted", gate.turns
        failure = self.backend.failure(result)
        if failure and result is None:
            failure = "".join(tail)[-300:].strip() or failure
        if vision.fatal or (failure and gate.turns == 0) or (failure and _limited(failure)):
            return f"server unreachable: {vision.fatal or failure}", gate.turns
        if gate.ended is None:
            gate.end("the agent stopped" + (f" ({failure})" if failure else ""))
        return gate.ended, gate.turns

    def _watch(self, agent: subprocess.Popen, gate: Gate) -> None:
        while agent.poll() is None:
            overdue = gate.ended_at is not None and time.monotonic() - gate.ended_at > GRACE_AFTER_END_S
            if self.should_stop() or gate.fatal is not None or overdue:
                agent.terminate()
                return
            time.sleep(0.5)
