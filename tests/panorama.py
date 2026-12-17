import io

import numpy as np
from PIL import Image

from cotral_maintenance.render import PanoGeometry, _sampling

TILE = 512


def geometry(heading: float = 0.0, tilt: float = 90.0, roll: float = 0.0) -> PanoGeometry:
    return PanoGeometry("pano", 16384, 8192, TILE, TILE, heading, tilt, roll)


class FakeTiles:
    def __init__(self, geometry: PanoGeometry) -> None:
        self.geometry = geometry
        self.requested: set[tuple[int, int, int]] = set()

    def get_tile(self, pano_id: str, zoom: int, x: int, y: int) -> bytes:
        self.requested.add((zoom, x, y))
        width, height = self.geometry.size_at(zoom)
        cols = (np.arange(TILE) + x * TILE + 0.5) / width
        rows = (np.arange(TILE) + y * TILE + 0.5) / height
        tile = np.zeros((TILE, TILE, 3), dtype=np.uint8)
        tile[..., 0] = (cols * 255)[None, :]
        tile[..., 1] = (rows * 255)[:, None]
        buffer = io.BytesIO()
        Image.fromarray(tile).save(buffer, format="PNG")
        return buffer.getvalue()


def render_view(
    source,
    geometry: PanoGeometry,
    heading: float,
    pitch: float,
    fov: float,
    width: int,
    height: int,
) -> Image.Image:
    s = _sampling(geometry, heading, pitch, fov, width, height)
    zoom, x0, y0, x1, y1, fx, fy = s.zoom, s.x0, s.y0, s.x1, s.y1, s.fx, s.fy
    row_first, row_last, columns = s.row_first, s.row_last, s.columns
    pano_w, _ = geometry.size_at(zoom)
    tile_w, tile_h = geometry.tile_width, geometry.tile_height
    band_top = row_first * tile_h
    band = np.zeros(((row_last - row_first + 1) * tile_h, pano_w, 3), dtype=np.uint8)
    for row in range(row_first, row_last + 1):
        for col in columns:
            tile = np.asarray(Image.open(io.BytesIO(
                source.get_tile(geometry.pano_id, zoom, int(col), int(row))
            )).convert("RGB"))
            h = min(tile.shape[0], band.shape[0] - (row - row_first) * tile_h)
            w = min(tile.shape[1], pano_w - col * tile_w)
            top = (row - row_first) * tile_h
            band[top:top + h, col * tile_w:col * tile_w + w] = tile[:h, :w]

    y0, y1 = y0 - band_top, y1 - band_top
    pixels = (
        band[y0, x0] * (1 - fx) * (1 - fy)
        + band[y0, x1] * fx * (1 - fy)
        + band[y1, x0] * (1 - fx) * fy
        + band[y1, x1] * fx * fy
    )
    return Image.fromarray(np.clip(pixels + 0.5, 0, 255).astype(np.uint8))
