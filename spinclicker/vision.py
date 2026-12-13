"""Screen geometry and image comparison. Pure numpy, no platform dependencies.

Images are HxWx3 uint8 arrays in BGR order, as produced by the capture layer.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

PATCH_RADIUS = 7  # reference patch is (2r+1) x (2r+1) = 15x15 physical pixels


@dataclass(frozen=True)
class Point:
    x: int
    y: int

    def distance_to(self, other: Point) -> float:
        return float(np.hypot(self.x - other.x, self.y - other.y))


@dataclass(frozen=True)
class Rect:
    left: int
    top: int
    width: int
    height: int

    @staticmethod
    def from_corners(a: Point, b: Point) -> Rect:
        left, right = sorted((a.x, b.x))
        top, bottom = sorted((a.y, b.y))
        return Rect(left, top, right - left, bottom - top)

    @staticmethod
    def around(p: Point, radius: int = PATCH_RADIUS) -> Rect:
        return Rect(p.x - radius, p.y - radius, 2 * radius + 1, 2 * radius + 1)

    @property
    def is_empty(self) -> bool:
        return self.width <= 0 or self.height <= 0

    @property
    def center(self) -> Point:
        return Point(self.left + self.width // 2, self.top + self.height // 2)


def similarity(a: np.ndarray, b: np.ndarray) -> float:
    """1.0 for identical images, 0.0 for maximally different ones."""
    if a.shape != b.shape:
        return 0.0
    diff = np.abs(a.astype(np.int16) - b.astype(np.int16))
    return 1.0 - float(diff.mean()) / 255.0


def changed_fraction(before: np.ndarray, after: np.ndarray, pixel_threshold: int = 32) -> float:
    """Fraction of pixels whose strongest channel moved by more than pixel_threshold.

    Ignores faint noise (compression, subpixel shimmer) while still catching a
    single digit of text changing.
    """
    if before.shape != after.shape:
        return 1.0
    diff = np.abs(before.astype(np.int16) - after.astype(np.int16)).max(axis=2)
    return float((diff > pixel_threshold).mean())


def region_changed(before: np.ndarray, after: np.ndarray, min_fraction: float = 0.003) -> bool:
    return changed_fraction(before, after) >= min_fraction


def crop(image: np.ndarray, origin: Point, rect: Rect) -> np.ndarray:
    """Cut `rect` (absolute screen coords) out of `image` whose top-left sits at `origin`.

    Areas outside the image are clamped, so the result can be smaller than rect.
    """
    h, w = image.shape[:2]
    x0 = max(rect.left - origin.x, 0)
    y0 = max(rect.top - origin.y, 0)
    x1 = min(rect.left + rect.width - origin.x, w)
    y1 = min(rect.top + rect.height - origin.y, h)
    return image[y0:max(y0, y1), x0:max(x0, x1)].copy()
