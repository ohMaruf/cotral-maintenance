import math
from dataclasses import dataclass

import numpy as np
from PIL import Image

from ..render import view_directions

MIN_VFOV = 15.0
MAX_VFOV = 90.0
MAX_VIEWPORT = (1400, 800)
MIN_VIEWPORT_HEIGHT = 240
SPACINGS = (0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.85)
COVERAGE_GRID = 48
MARGIN = 1.04


@dataclass(frozen=True)
class Target:
    heading: float
    pitch: float
    fov: float
    width: int
    height: int

    @property
    def vfov(self) -> float:
        return vertical_fov(self.fov, self.width, self.height)


@dataclass(frozen=True)
class Shot:
    heading: float
    pitch: float
    vfov: float
    width: int
    height: int

    @property
    def hfov(self) -> float:
        return math.degrees(2 * math.atan(math.tan(math.radians(self.vfov) / 2) * self.width / self.height))


@dataclass(frozen=True)
class Capture:
    shot: Shot
    image: Image.Image


def vertical_fov(hfov: float, width: int, height: int) -> float:
    return math.degrees(2 * math.atan(math.tan(math.radians(hfov) / 2) * height / width))


def widen(fov: float) -> float:
    return math.degrees(2 * math.atan(math.tan(math.radians(fov) / 2) * MARGIN))


def viewport_for(aspect: float, max_viewport: tuple[int, int] = MAX_VIEWPORT) -> tuple[int, int]:
    max_w, max_h = max_viewport
    width, height = max_w, round(max_w / aspect)
    if height > max_h:
        width, height = round(max_h * aspect), max_h
    if height < MIN_VIEWPORT_HEIGHT:
        width, height = max_w, MIN_VIEWPORT_HEIGHT
    return width, height


def project(shot: Shot, yaw: np.ndarray, elevation: np.ndarray, image_size: tuple[int, int]
            ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    img_w, img_h = image_size
    yaw_r = np.radians(yaw - shot.heading)
    el_r = np.radians(elevation)
    x = np.cos(el_r) * np.sin(yaw_r)
    up = np.sin(el_r)
    forward = np.cos(el_r) * np.cos(yaw_r)
    p = math.radians(shot.pitch)
    cam_y = up * math.cos(p) - forward * math.sin(p)
    cam_z = up * math.sin(p) + forward * math.cos(p)
    focal = (img_h / 2) / math.tan(math.radians(shot.vfov) / 2)
    with np.errstate(divide="ignore", invalid="ignore"):
        u = img_w / 2 + focal * x / cam_z - 0.5
        v = img_h / 2 - focal * cam_y / cam_z - 0.5
    inside = (cam_z > 0) & (u >= -0.5) & (u <= img_w - 0.5) & (v >= -0.5) & (v <= img_h - 0.5)
    return u, v, inside


def _covers(shots: list[Shot], target: Target) -> bool:
    n = COVERAGE_GRID
    w, h = (n, max(2, round(n * target.height / target.width))) if target.width >= target.height else \
        (max(2, round(n * target.width / target.height)), n)
    fov = widen(target.fov)
    yaw, elevation = view_directions(target.heading, target.pitch, fov, w, h)
    covered = np.zeros(yaw.shape, dtype=bool)
    for shot in shots:
        covered |= project(shot, yaw, elevation, (shot.width, shot.height))[2]
    return bool(covered.all())


def _grid(target: Target, vfov: float, viewport: tuple[int, int], columns: int, rows: int,
          spacing: float) -> list[Shot]:
    probe = Shot(target.heading, target.pitch, vfov, *viewport)
    step_h, step_v = probe.hfov * spacing, vfov * spacing
    return [Shot((target.heading + (c - (columns - 1) / 2) * step_h) % 360,
                 target.pitch + (r - (rows - 1) / 2) * step_v, vfov, *viewport)
            for r in range(rows) for c in range(columns)]


def plan(target: Target, max_viewport: tuple[int, int] = MAX_VIEWPORT) -> list[Shot]:
    viewport = viewport_for(target.width / target.height, max_viewport)
    vfov = min(max(widen(vertical_fov(target.fov, *viewport)), MIN_VFOV), MAX_VFOV)
    single = Shot(target.heading, target.pitch, vfov, *viewport)
    if _covers([single], target):
        return [single]
    for total in range(2, 13):
        for rows in (r for r in range(1, total + 1) if total % r == 0):
            for port in dict.fromkeys((viewport, max_viewport)):
                shot_vfov = MAX_VFOV if rows > 1 else min(max(widen(vertical_fov(target.fov, *port)), MIN_VFOV), MAX_VFOV)
                for spacing in SPACINGS:
                    shots = _grid(target, shot_vfov, port, total // rows, rows, spacing)
                    if _covers(shots, target):
                        return shots
    raise ValueError(f"no capture plan covers {target}")


def compose(target: Target, captures: list[Capture]) -> Image.Image:
    yaw, elevation = view_directions(target.heading, target.pitch, target.fov, target.width, target.height)
    out = np.zeros((target.height, target.width, 3), dtype=np.float64)
    best = np.full(yaw.shape, -np.inf)
    for capture in captures:
        pixels = np.asarray(capture.image.convert("RGB"), dtype=np.float64)
        img_h, img_w = pixels.shape[:2]
        u, v, inside = project(capture.shot, yaw, elevation, (img_w, img_h))
        centrality = -np.hypot(u / img_w - 0.5, v / img_h - 0.5)
        take = inside & (centrality > best)
        if not take.any():
            continue
        uu, vv = np.clip(u[take], 0, img_w - 1), np.clip(v[take], 0, img_h - 1)
        x0, y0 = np.floor(uu).astype(int), np.floor(vv).astype(int)
        x1, y1 = np.minimum(x0 + 1, img_w - 1), np.minimum(y0 + 1, img_h - 1)
        fx, fy = (uu - x0)[:, None], (vv - y0)[:, None]
        out[take] = (pixels[y0, x0] * (1 - fx) * (1 - fy) + pixels[y0, x1] * fx * (1 - fy)
                     + pixels[y1, x0] * (1 - fx) * fy + pixels[y1, x1] * fx * fy)
        best[take] = centrality[take]
    if np.isinf(best).any():
        raise ValueError("the captures do not cover the requested view")
    return Image.fromarray(np.clip(out + 0.5, 0, 255).astype(np.uint8))
