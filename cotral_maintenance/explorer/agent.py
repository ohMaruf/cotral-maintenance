import inspect
import io
import json
import os
import re
import socket
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path

import anyio
import uvicorn
from mcp.server.mcpserver import Image, MCPServer
from PIL import Image as PILImage

from ..errors import ApiError, CotralMaintenanceError
from .llm import MAX_REPEATS, STALL_END, STALL_NUDGE, TOOLS, call, check, progress
from .session import Session, ToolError

CHILD_ENV_DROP = {"ANTHROPIC_API_KEY", "CLAUDE_CODE_CHILD_SESSION", "CLAUDE_CODE_MESSAGING_SOCKET",
                  "CLAUDE_CODE_MESSAGING_TOKEN", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_SESSION_ATTENDED",
                  "CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT"}
VISION_TIMEOUT_S = 180
EXTRA_AGENT_TURNS = 10
PREFIX = "mcp__explorer__"
LIMIT_WORDS = re.compile(r"usage limit|rate limit|limit reached|out of extra usage|credit balance|"
                         r"please run /login|not logged in|invalid api key", re.I)


def child_env() -> dict:
    return {k: v for k, v in os.environ.items() if k not in CHILD_ENV_DROP}


def cli_version() -> str:
    try:
        return subprocess.run(["claude", "--version"], capture_output=True, text=True, timeout=30,
                              env=child_env()).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def _result_of(stdout: str) -> dict | None:
    for line in reversed(stdout.splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if entry.get("type") == "result":
            return entry
    return None


class ClaudeCodeClient:
    dialect = "strict"

    def __init__(self, model: str, cwd: Path) -> None:
        self.model = model
        self.cwd = cwd
        self.fatal: str | None = None

    def complete(self, messages: list[dict], tools: list[dict], slot, seed: int, template=None):
        if self.fatal:
            return 0, self.fatal, 0.0
        system = "\n".join(m["content"] for m in messages if m["role"] == "system" and isinstance(m["content"], str))
        content = []
        for m in messages:
            if m["role"] != "user":
                continue
            parts = m["content"] if isinstance(m["content"], list) else [{"type": "text", "text": m["content"]}]
            for part in parts:
                if part["type"] == "text":
                    content.append({"type": "text", "text": part["text"]})
                elif part["type"] == "image_url":
                    header, data = part["image_url"]["url"].split(",", 1)
                    media = header.split(":", 1)[1].split(";", 1)[0]
                    content.append({"type": "image", "source": {"type": "base64", "media_type": media, "data": data}})
        message = {"type": "user", "message": {"role": "user", "content": content}}
        command = ["claude", "-p", "--model", self.model, "--tools", "", "--strict-mcp-config", "--setting-sources", "",
                   "--no-session-persistence", "--input-format", "stream-json", "--output-format", "stream-json",
                   "--verbose"]
        if system:
            command += ["--system-prompt", system]
        started = time.monotonic()
        try:
            run = subprocess.run(command, input=json.dumps(message) + "\n", capture_output=True, text=True,
                                 env=child_env(), cwd=self.cwd, timeout=VISION_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            return 0, "timed out", time.monotonic() - started
        seconds = time.monotonic() - started
        result = _result_of(run.stdout)
        if result is None or result.get("is_error"):
            detail = str((result or {}).get("result") or run.stderr or run.stdout)[-500:]
            if LIMIT_WORDS.search(detail):
                self.fatal = f"claude: {detail.strip()}"
            return 0, f"claude -p failed (exit {run.returncode}): {detail}", seconds
        return 200, {"choices": [{"message": {"content": str(result.get("result") or "")}}]}, seconds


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
        self.fatal: BaseException | None = None

    def end(self, reason: str) -> None:
        if self.ended is None:
            self.ended = reason

    def __call__(self, name: str, args: dict) -> tuple[str, list[Path]]:
        with self.lock:
            if self.ended is not None:
                return f"The search is over ({self.ended}). Stop now.", []
            session = self.session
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
            except ToolError as error:
                session.log_error(name, args, str(error))
                failed = f"{name}:{error}"
                text = f"ERROR: {error}"
            except (CotralMaintenanceError, OSError) as error:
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
            return text, images


def _jpeg(path: Path) -> Image:
    img = PILImage.open(path).convert("RGB")
    buffer = io.BytesIO()
    img.save(buffer, format="JPEG", quality=88)
    return Image(data=buffer.getvalue(), format="jpeg")


def _server(gate: Gate) -> MCPServer:
    mcp = MCPServer("explorer")
    specs = {t["function"]["name"]: t["function"]["description"] for t in TOOLS}

    def tool(fn):
        async def run(**args) -> list:
            text, images = await anyio.to_thread.run_sync(lambda: gate(fn.__name__, args))
            return [text, *(_jpeg(p) for p in images)]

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
                raise RuntimeError("the explorer's MCP server did not start")
            time.sleep(0.05)
        return self

    def __exit__(self, *exc) -> None:
        self.server.should_exit = True
        self.thread.join(timeout=10)
        self.sock.close()


def _transcript_lines(entry: dict, turn: int) -> list[dict]:
    if entry.get("type") != "assistant":
        return []
    lines = []
    message = entry.get("message") or {}
    calls = [{"name": b["name"].removeprefix(PREFIX), "arguments": json.dumps(b.get("input") or {})}
             for b in message.get("content") or [] if b.get("type") == "tool_use"]
    finish = message.get("stop_reason")
    for block in message.get("content") or []:
        if block.get("type") == "thinking" and block.get("thinking"):
            lines.append({"turn": turn, "finish": finish, "reasoning": block["thinking"]})
        elif block.get("type") == "text" and block.get("text"):
            lines.append({"turn": turn, "finish": finish, "content": block["text"]})
    if calls:
        lines.append({"turn": turn, "finish": finish, "tool_calls": calls})
    return lines


class CliExplorer:
    def __init__(self, model: str, prompt: str, references: list[Path], draw_map: Callable, cwd: Path,
                 max_turns: int, should_stop: Callable[[], bool] = lambda: False) -> None:
        self.model = model
        self.prompt = prompt
        self.references = references
        self.draw_map = draw_map
        self.cwd = cwd
        self.max_turns = max_turns
        self.should_stop = should_stop

    def run(self, session: Session, work: Path, log: Callable[[dict], None],
            vision: ClaudeCodeClient) -> tuple[str, int]:
        gate = Gate(session, self.references, self.draw_map, self.max_turns, log)
        with _Http(_server(gate)) as http:
            config = work / "mcp.json"
            config.write_text(json.dumps({"mcpServers": {"explorer": {"type": "http", "url": http.url}}}))
            command = ["claude", "-p", "--model", self.model, "--mcp-config", str(config), "--strict-mcp-config",
                       "--setting-sources", "", "--tools", "", "--allowedTools", f"{PREFIX}*",
                       "--no-session-persistence", "--output-format", "stream-json", "--verbose",
                       "--max-turns", str(self.max_turns + EXTRA_AGENT_TURNS), "--system-prompt", self.prompt,
                       f"Find bus stop {session.world.stop.stop_id}. Start with begin()."]
            agent = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, text=True, env=child_env(), cwd=self.cwd)
            watcher = threading.Thread(target=self._watch, args=(agent, gate), daemon=True)
            watcher.start()
            result = None
            tail: list[str] = []
            for raw in agent.stdout:
                tail = [*tail[-20:], raw]
                try:
                    entry = json.loads(raw)
                except ValueError:
                    continue
                if entry.get("type") == "result":
                    result = entry
                for line in _transcript_lines(entry, gate.turns + 1):
                    log(line)
            agent.wait()
        if gate.fatal is not None:
            raise gate.fatal
        if self.should_stop():
            return "interrupted", gate.turns
        failure = None
        if result is None or result.get("is_error"):
            failure = str((result or {}).get("result") or "".join(tail))[-300:].strip()
        if vision.fatal or (failure and gate.turns == 0) or (failure and LIMIT_WORDS.search(failure)):
            return f"server unreachable: {vision.fatal or failure}", gate.turns
        if gate.ended is None:
            gate.end("the agent stopped" + (f" ({failure})" if failure else ""))
        return gate.ended, gate.turns

    def _watch(self, agent: subprocess.Popen, gate: Gate) -> None:
        while agent.poll() is None:
            if self.should_stop() or gate.fatal is not None:
                agent.terminate()
                return
            time.sleep(0.5)
