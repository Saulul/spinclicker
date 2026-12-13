"""Desktop access: screen capture, mouse input, window geometry, global hotkeys and sounds.

Coordinates are the OS's own mouse coordinates: physical pixels on Windows,
points on macOS. Captures are scaled to one pixel per coordinate unit, so a
Retina capture lines up with the same click coordinates as everywhere else.
"""

from __future__ import annotations

import sys
import threading
import time

import mss
import numpy as np
from mss.exception import ScreenShotError

from ..vision import Point, Rect

if sys.platform == "win32":
    from ._windows import (
        WM_HOTKEY,
        beep,
        cursor_pos,
        left_click,
        missing_permissions,
        register_hotkey,
        request_permissions,
        set_cursor_pos,
        unregister_hotkey,
        window_rect,
    )
elif sys.platform == "darwin":
    from ._macos import (
        SETTINGS_URLS,
        beep,
        cursor_pos,
        left_click,
        missing_permissions,
        register_hotkey,
        request_permissions,
        set_cursor_pos,
        set_hotkey_callback,
        unregister_hotkey,
        window_rect,
    )
else:
    raise ImportError("SpinClicker runs on Windows and macOS.")


class CaptureError(RuntimeError):
    """The screen can't be read, e.g. the workstation is locked or a UAC prompt is up."""


def grab_virtual_screen() -> tuple[np.ndarray, Point]:
    """Capture every monitor at once. Returns (BGR image, its top-left in screen coords)."""
    with mss.MSS() as sct:
        mon = sct.monitors[0]
        rect = Rect(mon["left"], mon["top"], mon["width"], mon["height"])
        return _grab(sct, rect), Point(rect.left, rect.top)


def _grab(sct: mss.MSS, rect: Rect) -> np.ndarray:
    try:
        shot = sct.grab({"left": rect.left, "top": rect.top, "width": rect.width, "height": rect.height})
    except ScreenShotError as exc:
        raise CaptureError("Can't read the screen (is it locked?)") from exc
    return to_unit_scale(np.asarray(shot, dtype=np.uint8)[:, :, :3], rect.width, rect.height)


def to_unit_scale(img: np.ndarray, width: int, height: int) -> np.ndarray:
    """Resize a capture to width x height: one pixel per coordinate unit (Retina comes back at 2x)."""
    h, w = img.shape[:2]
    if (w, h) == (width, height):
        return np.ascontiguousarray(img)
    kx, ky = w / width, h / height
    if kx == ky and kx.is_integer():
        k = int(kx)
        blocks = img[: height * k, : width * k].reshape(height, k, width, k, img.shape[2])
        return blocks.mean(axis=(1, 3)).round().astype(np.uint8)
    ys = np.minimum((np.arange(height) * ky).astype(int), h - 1)
    xs = np.minimum((np.arange(width) * kx).astype(int), w - 1)
    return np.ascontiguousarray(img[ys][:, xs])


class DesktopIO:
    """The real `engine.Desktop`. Safe to share between threads."""

    def __init__(self) -> None:
        self._local = threading.local()

    def _sct(self) -> mss.MSS:
        sct = getattr(self._local, "sct", None)
        if sct is None:
            sct = self._local.sct = mss.MSS()
        return sct

    def now(self) -> float:
        return time.monotonic()

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)

    def grab(self, rect: Rect) -> np.ndarray:
        return _grab(self._sct(), rect)

    def cursor_pos(self) -> Point:
        return cursor_pos()

    def move_cursor(self, p: Point) -> None:
        set_cursor_pos(p)

    def click(self, p: Point) -> None:
        left_click(p)
