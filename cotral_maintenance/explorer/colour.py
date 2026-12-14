from typing import NamedTuple

import numpy as np
from PIL import Image

NAVY_HUE = (200.0, 250.0)
NAVY_MIN_SATURATION = 0.3
NAVY_VALUE = (0.12, 0.75)
CELL_PX = 6
CELL_SHARE = 0.4
MIN_CELLS = 3
SHAPE = (0.5, 4.0)
FILL = 0.4
MAX_HEIGHT_SHARE = 0.4
NEAR_PX = 45
NEAR_SHARE = 0.01


class Spot(NamedTuple):
    x: float
    y: float
    cells: int
    top: float


def navy_mask(image: Image.Image) -> np.ndarray:
    hsv = np.asarray(image.convert("RGB").convert("HSV"), dtype=np.float32) / 255
    hue, sat, val = hsv[..., 0] * 360, hsv[..., 1], hsv[..., 2]
    return ((hue >= NAVY_HUE[0]) & (hue <= NAVY_HUE[1]) & (sat >= NAVY_MIN_SATURATION)
            & (val >= NAVY_VALUE[0]) & (val <= NAVY_VALUE[1]))


def navy_spots(image: Image.Image) -> list[Spot]:
    mask = navy_mask(image)
    rows, cols = mask.shape[0] // CELL_PX, mask.shape[1] // CELL_PX
    cells = mask[:rows * CELL_PX, :cols * CELL_PX].reshape(rows, CELL_PX, cols, CELL_PX).mean(axis=(1, 3)) >= CELL_SHARE
    seen = np.zeros_like(cells)
    spots = []
    for y, x in zip(*np.nonzero(cells)):
        if seen[y, x]:
            continue
        seen[y, x] = True
        stack, part = [(int(y), int(x))], []
        while stack:
            cy, cx = stack.pop()
            part.append((cy, cx))
            for ny, nx in ((cy + 1, cx), (cy - 1, cx), (cy, cx + 1), (cy, cx - 1)):
                if 0 <= ny < rows and 0 <= nx < cols and cells[ny, nx] and not seen[ny, nx]:
                    seen[ny, nx] = True
                    stack.append((ny, nx))
        ys, xs = [p[0] for p in part], [p[1] for p in part]
        height, width = max(ys) - min(ys) + 1, max(xs) - min(xs) + 1
        if (len(part) >= MIN_CELLS and SHAPE[0] <= height / width <= SHAPE[1] and len(part) / (height * width) >= FILL
                and height * CELL_PX <= mask.shape[0] * MAX_HEIGHT_SHARE):
            spots.append(Spot((min(xs) + max(xs) + 1) * CELL_PX / 2, (min(ys) + max(ys) + 1) * CELL_PX / 2, len(part),
                              float(min(ys) * CELL_PX)))
    return sorted(spots, key=lambda s: -s.cells)


def has_navy_near(image: Image.Image, x: float, y: float) -> bool:
    box = (max(0, int(x) - NEAR_PX), max(0, int(y) - NEAR_PX),
           min(image.width, int(x) + NEAR_PX), min(image.height, int(y) + NEAR_PX))
    if box[2] <= box[0] or box[3] <= box[1]:
        return False
    return float(navy_mask(image.crop(box)).mean()) >= NEAR_SHARE
