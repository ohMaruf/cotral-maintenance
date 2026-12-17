import itertools
import logging
from collections.abc import Iterable
from typing import Protocol

from ..render import PanoGeometry, tiles_for_view, to_jpeg
from .compose import Capture, Shot, Target, compose, plan
from .server import CaptureError, Captured

logger = logging.getLogger(__name__)

NOMINAL_SIZE = (16384, 8192)
NOMINAL_TILE = 512
NUDGES = (0.0, 1.5, -1.5, 3.0, -3.0)
MAX_NUDGE_SHARE = 0.3

Tile = tuple[str, int, int, int]


class Capturer(Protocol):
    def capture(self, pano_id: str, shot: Shot) -> Captured: ...


class BrowserViews:
    def __init__(self, capturer: Capturer) -> None:
        self.capturer = capturer
        self.dates: dict[str, str] = {}

    def geometry(self, pano_id: str) -> PanoGeometry:
        return PanoGeometry(pano_id, *NOMINAL_SIZE, NOMINAL_TILE, NOMINAL_TILE, 0.0, 90.0, 0.0)

    def tiles(self, pano_id: str, heading: float, pitch: float, fov: float, width: int, height: int) -> set[Tile]:
        return {(pano_id, *t) for t in tiles_for_view(self.geometry(pano_id), heading, pitch, fov, width, height)}

    def plan(self, pano_id: str, heading: float, pitch: float, fov: float, width: int, height: int,
             paid: Iterable[Tile]) -> tuple[float, float, set[Tile]]:
        paid = set(paid)
        limit = fov / 2 * MAX_NUDGE_SHARE
        best = None
        for dh, dp in itertools.product(NUDGES, NUDGES):
            if abs(dh) > limit or abs(dp) > limit:
                continue
            new = self.tiles(pano_id, heading + dh, pitch + dp, fov, width, height) - paid
            key = (len(new), abs(dh) + abs(dp))
            if best is None or key < best[0]:
                best = (key, heading + dh, pitch + dp, new)
        return best[1], best[2], best[3]

    def _capture(self, pano_id: str, shot: Shot) -> Capture:
        try:
            captured = self.capturer.capture(pano_id, shot)
        except CaptureError as error:
            logger.warning("%s: capture failed (%s), retrying once", pano_id, error)
            captured = self.capturer.capture(pano_id, shot)
        if captured.capture_date:
            self.dates[pano_id] = captured.capture_date
        return Capture(captured.shot, captured.image)

    def render(self, pano_id: str, heading: float, pitch: float, fov: float, width: int, height: int) -> bytes:
        target = Target(heading, pitch, fov, width, height)
        for attempt in (1, 2):
            captures = [self._capture(pano_id, shot) for shot in plan(target)]
            try:
                image = compose(target, captures)
            except ValueError:
                logger.error("%s: %s not covered by %s (attempt %d)", pano_id, target,
                             [(c.shot, c.image.size) for c in captures], attempt)
                if attempt == 2:
                    raise CaptureError(f"the website's views of {pano_id} do not cover {target}") from None
                continue
            logger.debug("%s %.1f/%.1f fov %.1f %dx%d from %d captures", pano_id, heading, pitch, fov, width,
                         height, len(captures))
            return to_jpeg(image)
        raise AssertionError

    def photo(self, pano_id: str, heading: float, fov: float, pitch: float, width: int, height: int) -> bytes:
        return self.render(pano_id, heading, pitch, fov, width, height)
