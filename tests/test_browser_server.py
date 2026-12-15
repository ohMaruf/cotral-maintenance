import base64
import io
import json
import threading
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest
from PIL import Image
from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect

from cotral_maintenance.browser.compose import Shot
from cotral_maintenance.browser.server import CaptureError, CaptureServer
from cotral_maintenance.browser.views import BrowserViews
from cotral_maintenance.render import render_view
from tests.test_render import FakeTiles, geometry

DPR = 0.5


def png(image: Image.Image) -> str:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return base64.b64encode(buffer.getvalue()).decode()


class FakeExtension:
    def __init__(self, port: int, tiles: FakeTiles, answer=None, slots: int = 1) -> None:
        self.tiles = tiles
        self.slots = slots
        self.answer = answer or self.render
        self.requests: list[dict] = []
        self.ready = threading.Event()
        self.thread = threading.Thread(target=self.run, args=(port,), daemon=True)
        self.thread.start()
        assert self.ready.wait(5)

    def render(self, request: dict) -> dict:
        shot = Shot(request["heading"], request["pitch"], request["vfov"], request["viewport"]["width"],
                    request["viewport"]["height"])
        width, height = round(shot.width * DPR), round(shot.height * DPR)
        image = render_view(self.tiles, self.tiles.geometry, shot.heading, shot.pitch, shot.hfov, width, height)
        return {"type": "captured", "id": request["id"], "png_base64": png(image),
                "image": {"width": width, "height": height},
                "viewport": {**request["viewport"], "device_pixel_ratio": DPR},
                "view": {k: request[k] for k in ("pano_id", "heading", "pitch", "vfov")},
                "url": "", "capture_date": "ago 2025", "elapsed_ms": 10}

    def run(self, port: int) -> None:
        with connect(f"ws://127.0.0.1:{port}", max_size=None) as ws:
            ws.send(json.dumps({"type": "hello", "version": 2, "extension": "fake", "slots": self.slots}))
            self.ready.set()
            pending = []
            for raw in ws:
                request = json.loads(raw)
                if request["type"] == "capture":
                    self.requests.append(request)
                    pending.append(request)
                    if len(pending) == self.slots:
                        for waiting in pending:
                            ws.send(json.dumps(self.answer(waiting)))
                        pending.clear()


@pytest.fixture
def server():
    with CaptureServer(port=0, connect_timeout_s=5, capture_timeout_s=5) as s:
        yield s


def test_browser_views_compose_the_view_the_tiles_would_give(server):
    tiles = FakeTiles(geometry(heading=12.0))
    extension = FakeExtension(server.port, tiles)
    views = BrowserViews(server)

    got = np.asarray(Image.open(io.BytesIO(views.photo("pano", 20.76, 110, 0, 640, 640))), dtype=float)
    want = np.asarray(render_view(tiles, tiles.geometry, 20.76, 0, 110, 640, 640), dtype=float)

    assert len(extension.requests) == 2
    assert all(15 <= r["vfov"] <= 90 for r in extension.requests)
    assert np.abs(got - want)[..., :2].mean() < 2.0
    assert views.dates == {"pano": "ago 2025"}
    assert views.fetched == 0


def test_browser_views_count_tiles_like_the_tile_source_for_the_budget(server):
    views = BrowserViews(server)

    assert 1 <= len(views.tiles("pano", 344.87, 1.97, 10, 512, 512)) <= 4


def test_a_view_other_than_the_requested_one_is_refused(server):
    def wrong(request):
        answer = FakeExtension.render(extension, request)
        answer["view"]["heading"] = request["heading"] + 1
        return answer

    extension = FakeExtension(server.port, FakeTiles(geometry()), wrong)

    with pytest.raises(CaptureError, match="the website showed"):
        server.capture("pano", Shot(10, 0, 40, 800, 800))


def test_extension_errors_are_raised(server):
    FakeExtension(server.port, FakeTiles(geometry()),
                  lambda r: {"type": "error", "id": r["id"], "code": "timeout", "message": "still grey"})

    with pytest.raises(CaptureError, match="timeout: still grey"):
        server.capture("pano", Shot(10, 0, 40, 800, 800))


def test_captures_run_in_parallel_up_to_the_slots_the_extension_offers(server):
    extension = FakeExtension(server.port, FakeTiles(geometry()), slots=3)
    shot = Shot(10.0, 0.0, 60.0, 400, 300)

    with ThreadPoolExecutor(3) as pool:
        captured = list(pool.map(lambda pano: server.capture(pano, shot), ["pano"] * 3))

    assert len(captured) == len(extension.requests) == 3


def test_an_extension_of_the_old_protocol_is_refused(server):
    with connect(f"ws://127.0.0.1:{server.port}") as ws:
        ws.send(json.dumps({"type": "hello", "version": 1, "extension": "old"}))
        with pytest.raises(ConnectionClosed):
            ws.recv(timeout=5)


def test_capturing_without_an_extension_times_out():
    with CaptureServer(port=0, connect_timeout_s=0.2) as server, pytest.raises(CaptureError, match="no capture"):
        server.capture("pano", Shot(10, 0, 40, 800, 800))


def test_a_failed_capture_is_retried_once(server):
    tiles = FakeTiles(geometry())
    answers = iter([lambda r: {"type": "error", "id": r["id"], "code": "timeout", "message": "grey"}])
    extension = FakeExtension(server.port, tiles, lambda r: next(answers, lambda r: extension.render(r))(r))

    BrowserViews(server).photo("pano", 10, 40, 0, 400, 400)

    assert len(extension.requests) == 2


def test_a_view_the_captures_do_not_cover_is_captured_again(server, monkeypatch):
    from cotral_maintenance.browser import views as views_module
    extension = FakeExtension(server.port, FakeTiles(geometry()))
    real, failures = views_module.compose, iter([True])

    def flaky(target, captures):
        if next(failures, False):
            raise ValueError("not covered")
        return real(target, captures)

    monkeypatch.setattr(views_module, "compose", flaky)

    BrowserViews(server).photo("pano", 10, 40, 0, 400, 400)

    assert len(extension.requests) == 2


def test_a_view_never_covered_is_a_capture_error(server, monkeypatch):
    from cotral_maintenance.browser import views as views_module
    FakeExtension(server.port, FakeTiles(geometry()))
    monkeypatch.setattr(views_module, "compose", lambda target, captures: (_ for _ in ()).throw(ValueError("gap")))

    with pytest.raises(CaptureError, match="do not cover"):
        BrowserViews(server).photo("pano", 10, 40, 0, 400, 400)


def test_the_capture_server_keeps_the_display_awake_while_it_runs(monkeypatch):
    from cotral_maintenance.browser import server as server_module
    started = []

    class Awake:
        def __init__(self, command):
            started.append(command)
            self.stopped = False

        def terminate(self):
            started.append("terminated")

        def wait(self, timeout=None):
            return 0

    monkeypatch.setattr(server_module.shutil, "which", lambda name: "/usr/bin/caffeinate")
    monkeypatch.setattr(server_module.subprocess, "Popen", Awake)
    with CaptureServer(port=0):
        assert started[0][:2] == ["caffeinate", "-d"]
    assert started[-1] == "terminated"
