import io
import math
from dataclasses import dataclass

import numpy as np
from PIL import Image

JPEG_QUALITY = 92
MAX_ZOOM = 5


@dataclass(frozen=True)
class PanoGeometry:
    pano_id: str
    image_width: int
    image_height: int
    tile_width: int
    tile_height: int
    heading: float
    tilt: float
    roll: float

    def size_at(self, zoom: int) -> tuple[int, int]:
        shift = MAX_ZOOM - zoom
        return self.image_width >> shift, self.image_height >> shift


def choose_zoom(geometry: PanoGeometry, pixels_per_degree: float) -> int:
    for zoom in range(1, MAX_ZOOM + 1):
        if geometry.size_at(zoom)[0] / 360 >= pixels_per_degree:
            return zoom
    return MAX_ZOOM


def view_directions(
    heading: float, pitch: float, fov: float, width: int, height: int
) -> tuple[np.ndarray, np.ndarray]:
    focal = (width / 2) / math.tan(math.radians(fov) / 2)
    x, y = np.meshgrid(
        np.arange(width) + 0.5 - width / 2,
        height / 2 - (np.arange(height) + 0.5),
    )
    p = math.radians(pitch)
    up = y * math.cos(p) + focal * math.sin(p)
    forward = -y * math.sin(p) + focal * math.cos(p)
    yaw = heading + np.degrees(np.arctan2(x, forward))
    elevation = np.degrees(np.arctan2(up, np.hypot(x, forward)))
    return yaw, elevation


def level_to_panorama(
    yaw: np.ndarray, elevation: np.ndarray, geometry: PanoGeometry
) -> tuple[np.ndarray, np.ndarray]:
    yaw_r, el_r = np.radians(yaw), np.radians(elevation)
    x = np.cos(el_r) * np.sin(yaw_r)
    y = np.sin(el_r)
    z = np.cos(el_r) * np.cos(yaw_r)
    t = math.radians(90 - geometry.tilt)
    y, z = y * math.cos(t) + z * math.sin(t), -y * math.sin(t) + z * math.cos(t)
    r = math.radians(geometry.roll)
    x, y = x * math.cos(r) - y * math.sin(r), x * math.sin(r) + y * math.cos(r)
    return np.degrees(np.arctan2(x, z)), np.degrees(np.arcsin(np.clip(y, -1, 1)))


@dataclass(frozen=True)
class _Sampling:
    zoom: int
    x0: np.ndarray
    y0: np.ndarray
    x1: np.ndarray
    y1: np.ndarray
    fx: np.ndarray
    fy: np.ndarray
    row_first: int
    row_last: int
    columns: np.ndarray


def _sampling(geometry: PanoGeometry, heading: float, pitch: float, fov: float, width: int,
              height: int) -> _Sampling:
    zoom = choose_zoom(geometry, width / fov)
    pano_w, pano_h = geometry.size_at(zoom)
    yaw, elevation = view_directions(heading, pitch, fov, width, height)
    rel_yaw, rel_elevation = level_to_panorama(yaw - geometry.heading, elevation, geometry)
    px = ((rel_yaw / 360 + 0.5) % 1.0) * pano_w - 0.5
    py = np.clip((90 - rel_elevation) / 180 * pano_h - 0.5, 0, pano_h - 1)
    x0 = np.floor(px).astype(int)
    y0 = np.floor(py).astype(int)
    fx, fy = (px - x0)[..., None], (py - y0)[..., None]
    x0 %= pano_w
    x1 = (x0 + 1) % pano_w
    y1 = np.minimum(y0 + 1, pano_h - 1)
    row_first, row_last = int(y0.min() // geometry.tile_height), int(y1.max() // geometry.tile_height)
    columns = np.unique(np.concatenate([x0.ravel(), x1.ravel()]) // geometry.tile_width)
    return _Sampling(zoom, x0, y0, x1, y1, fx, fy, row_first, row_last, columns)


def tiles_for_view(geometry: PanoGeometry, heading: float, pitch: float, fov: float, width: int,
                   height: int) -> set[tuple[int, int, int]]:
    s = _sampling(geometry, heading, pitch, fov, width, height)
    return {(s.zoom, int(col), row) for row in range(s.row_first, s.row_last + 1) for col in s.columns}


def to_jpeg(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=JPEG_QUALITY)
    return buffer.getvalue()
