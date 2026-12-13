"""Windows desktop access: screen capture, mouse input, global hotkeys and sounds.

All coordinates are physical screen pixels. Qt makes the process per-monitor
DPI aware, so GetCursorPos/SetCursorPos and mss agree on every monitor.
"""

from __future__ import annotations

import ctypes
import threading
import time
import winsound
from ctypes import wintypes

import mss
import numpy as np
from mss.exception import ScreenShotError

from .vision import Point, Rect

user32 = ctypes.WinDLL("user32", use_last_error=True)

INPUT_MOUSE = 0
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004

WM_HOTKEY = 0x0312
MOD_NOREPEAT = 0x4000
VK_F6 = 0x75
VK_F7 = 0x76


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT), ("hi", _HARDWAREINPUT)]


class _INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int)
user32.SendInput.restype = wintypes.UINT
user32.SetCursorPos.argtypes = (ctypes.c_int, ctypes.c_int)
user32.SetCursorPos.restype = wintypes.BOOL
user32.GetCursorPos.argtypes = (ctypes.POINTER(wintypes.POINT),)
user32.GetCursorPos.restype = wintypes.BOOL
user32.GetWindowRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
user32.GetWindowRect.restype = wintypes.BOOL
user32.RegisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT)
user32.RegisterHotKey.restype = wintypes.BOOL
user32.UnregisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int)
user32.UnregisterHotKey.restype = wintypes.BOOL


def cursor_pos() -> Point:
    pt = wintypes.POINT()
    if not user32.GetCursorPos(ctypes.byref(pt)):
        raise ctypes.WinError(ctypes.get_last_error())
    return Point(pt.x, pt.y)


def set_cursor_pos(p: Point) -> None:
    if not user32.SetCursorPos(p.x, p.y):
        raise ctypes.WinError(ctypes.get_last_error())


def _send_mouse(flags: int) -> None:
    event = _INPUT(type=INPUT_MOUSE)
    event.mi.dwFlags = flags
    if user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(_INPUT)) != 1:
        raise ctypes.WinError(ctypes.get_last_error())


def left_click(p: Point, hold_s: float = 0.05) -> None:
    set_cursor_pos(p)
    time.sleep(0.03)  # let the target see the cursor arrive before the press
    _send_mouse(MOUSEEVENTF_LEFTDOWN)
    time.sleep(hold_s)
    _send_mouse(MOUSEEVENTF_LEFTUP)


def window_rect(hwnd: int) -> Rect:
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return Rect(r.left, r.top, r.right - r.left, r.bottom - r.top)


class CaptureError(RuntimeError):
    """The screen can't be read, e.g. the workstation is locked or a UAC prompt is up."""


def grab_virtual_screen() -> tuple[np.ndarray, Point]:
    """Capture every monitor at once. Returns (BGR image, its top-left in screen coords)."""
    with mss.MSS() as sct:
        mon = sct.monitors[0]
        return _grab(sct, mon), Point(mon["left"], mon["top"])


def _grab(sct: mss.MSS, region: dict) -> np.ndarray:
    try:
        shot = sct.grab(region)
    except ScreenShotError as exc:
        raise CaptureError("Can't read the screen (is it locked?)") from exc
    return np.asarray(shot, dtype=np.uint8)[:, :, :3].copy()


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
        return _grab(self._sct(), {"left": rect.left, "top": rect.top, "width": rect.width, "height": rect.height})

    def cursor_pos(self) -> Point:
        return cursor_pos()

    def move_cursor(self, p: Point) -> None:
        set_cursor_pos(p)

    def click(self, p: Point) -> None:
        left_click(p)


def register_hotkey(hotkey_id: int, vk: int, modifiers: int = 0) -> bool:
    """Deliver WM_HOTKEY to this thread's message queue (the Qt main thread)."""
    return bool(user32.RegisterHotKey(None, hotkey_id, modifiers | MOD_NOREPEAT, vk))


def unregister_hotkey(hotkey_id: int) -> None:
    user32.UnregisterHotKey(None, hotkey_id)


def beep(kind: str = "info") -> None:
    sound = winsound.MB_ICONEXCLAMATION if kind == "warning" else winsound.MB_ICONASTERISK
    winsound.MessageBeep(sound)
