import logging
from typing import Protocol

from ..explorer.tileviews import TileViews
from ..render import to_jpeg
from ..tiles import PanoGeometry
from .compose import Capture, Shot, Target, compose, plan
from .server import CaptureError, Captured

logger = logging.getLogger(__name__)

NOMINAL_SIZE = (16384, 8192)
NOMINAL_TILE = 512


class Capturer(Protocol):
    def capture(self, pano_id: str, shot: Shot) -> Captured: ...


class BrowserViews(TileViews):
    def __init__(self, capturer: Capturer) -> None:
        super().__init__(client=None)
        self.capturer = capturer
        self.dates: dict[str, str] = {}

    @property
    def fetched(self) -> int:
        return 0

    def geometry(self, pano_id: str) -> PanoGeometry:
        return PanoGeometry(pano_id, *NOMINAL_SIZE, NOMINAL_TILE, NOMINAL_TILE, 0.0, 90.0, 0.0)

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
