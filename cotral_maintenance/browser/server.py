import base64
import io
import itertools
import json
import logging
import os
import queue
import shutil
import subprocess
import threading
from dataclasses import dataclass
from typing import Self

from PIL import Image
from websockets.exceptions import ConnectionClosed
from websockets.sync.server import Server, ServerConnection, serve

from ..errors import CotralMaintenanceError
from .compose import Shot

logger = logging.getLogger(__name__)
logging.getLogger("websockets").setLevel(logging.INFO)

PROTOCOL_VERSION = 2
HOST = "127.0.0.1"
PORT = 8766
CONNECT_TIMEOUT_S = 300.0
CAPTURE_TIMEOUT_S = 45.0
VIEW_TOLERANCE_DEG = 0.05


class CaptureError(CotralMaintenanceError):
    pass


@dataclass(frozen=True)
class Captured:
    shot: Shot
    image: Image.Image
    capture_date: str | None
    elapsed_ms: int


def _angle_diff(a: float, b: float) -> float:
    return abs((a - b + 180) % 360 - 180)


def parse_captured(message: dict, pano_id: str, shot: Shot) -> Captured:
    view = message["view"]
    if (view["pano_id"] != pano_id or _angle_diff(view["heading"], shot.heading) > VIEW_TOLERANCE_DEG
            or abs(view["pitch"] - shot.pitch) > VIEW_TOLERANCE_DEG or abs(view["vfov"] - shot.vfov) > VIEW_TOLERANCE_DEG):
        raise CaptureError(f"the website showed {view}, not {pano_id} {shot}")
    image = Image.open(io.BytesIO(base64.b64decode(message["png_base64"]))).convert("RGB")
    viewport = message["viewport"]
    if abs(image.width / image.height - viewport["width"] / viewport["height"]) > 0.01:
        raise CaptureError(f"a {image.size} capture of a {viewport} viewport")
    rendered = Shot(view["heading"], view["pitch"], view["vfov"], viewport["width"], viewport["height"])
    return Captured(rendered, image, message.get("capture_date"), int(message.get("elapsed_ms", 0)))


class CaptureServer:
    def __init__(self, host: str = HOST, port: int = PORT, connect_timeout_s: float = CONNECT_TIMEOUT_S,
                 capture_timeout_s: float = CAPTURE_TIMEOUT_S) -> None:
        self._host, self._port = host, port
        self._connect_timeout_s = connect_timeout_s
        self._capture_timeout_s = capture_timeout_s
        self._ids = itertools.count(1)
        self._slots = threading.BoundedSemaphore(1)
        self.slot_count = 0
        self._connected = threading.Condition()
        self._connection: ServerConnection | None = None
        self._replies: dict[str, tuple[ServerConnection, queue.Queue]] = {}
        self._server: Server | None = None
        self._thread: threading.Thread | None = None
        self._awake: subprocess.Popen | None = None
        self.captures = 0

    def __enter__(self) -> Self:
        self.start()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    @property
    def connected(self) -> bool:
        return self._connection is not None

    @property
    def port(self) -> int:
        return self._server.socket.getsockname()[1] if self._server else self._port

    def start(self) -> None:
        self._server = serve(self._handle, self._host, self._port, max_size=64 * 2 ** 20)
        self._thread = threading.Thread(target=self._server.serve_forever, name="capture-server", daemon=True)
        self._thread.start()
        if shutil.which("caffeinate"):
            self._awake = subprocess.Popen(["caffeinate", "-d", "-w", str(os.getpid())])
        logger.info("Waiting for the capture extension on ws://%s:%d", self._host, self.port)

    def close(self) -> None:
        if self._awake is not None:
            self._awake.terminate()
            self._awake.wait(timeout=5)
            self._awake = None
        if self._server:
            self._server.shutdown()
        if self._thread:
            self._thread.join(timeout=5)

    def _handle(self, connection: ServerConnection) -> None:
        try:
            hello = json.loads(connection.recv(timeout=10))
        except (TimeoutError, ConnectionClosed, ValueError):
            return
        if hello.get("type") != "hello" or hello.get("version") != PROTOCOL_VERSION:
            logger.warning("Capture extension refused: %s", hello)
            connection.close()
            return
        slots = max(1, int(hello.get("slots", 1)))
        logger.info("Capture extension connected (%s, %d capture slots)", hello.get("extension"), slots)
        with self._connected:
            self._connection = connection
            self._slots = threading.BoundedSemaphore(slots)
            self.slot_count = slots
            self._connected.notify_all()
        try:
            for raw in connection:
                message = json.loads(raw)
                if message.get("type") == "ping":
                    connection.send(json.dumps({"type": "ping"}))
                elif (entry := self._replies.get(str(message.get("id")))) is not None and entry[0] is connection:
                    entry[1].put(message)
        except ConnectionClosed:
            pass
        finally:
            with self._connected:
                if self._connection is connection:
                    self._connection = None
            for sent_on, reply in list(self._replies.values()):
                if sent_on is not connection:
                    continue
                reply.put({"type": "error", "code": "disconnected", "message": "the extension disconnected"})
            logger.warning("Capture extension disconnected")

    def _wait_for_connection(self) -> tuple[ServerConnection, threading.BoundedSemaphore]:
        with self._connected:
            if self._connection is None:
                logger.info("No capture extension connected: open Chrome with the extension loaded")
            if not self._connected.wait_for(lambda: self._connection is not None, timeout=self._connect_timeout_s):
                raise CaptureError(f"no capture extension connected within {self._connect_timeout_s:.0f} s")
            return self._connection, self._slots

    def capture(self, pano_id: str, shot: Shot) -> Captured:
        connection, slots = self._wait_for_connection()
        with slots:
            request_id = str(next(self._ids))
            reply: queue.Queue = queue.Queue()
            self._replies[request_id] = (connection, reply)
            try:
                connection.send(json.dumps({
                    "type": "capture", "id": request_id, "pano_id": pano_id, "heading": round(shot.heading % 360, 2),
                    "pitch": round(shot.pitch, 2), "vfov": round(shot.vfov, 2),
                    "viewport": {"width": shot.width, "height": shot.height}}))
                message = reply.get(timeout=self._capture_timeout_s)
            except queue.Empty:
                raise CaptureError(f"no capture within {self._capture_timeout_s:.0f} s") from None
            except ConnectionClosed as error:
                raise CaptureError(f"the extension disconnected: {error}") from None
            finally:
                del self._replies[request_id]
        if message.get("type") != "captured":
            raise CaptureError(f"{message.get('code')}: {message.get('message')}")
        self.captures += 1
        return parse_captured(message, pano_id, Shot(round(shot.heading % 360, 2), round(shot.pitch, 2),
                                                     round(shot.vfov, 2), shot.width, shot.height))
