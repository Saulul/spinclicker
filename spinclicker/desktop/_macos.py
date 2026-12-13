"""macOS backend: mouse input, window geometry, global hotkeys, permissions and sounds.

Coordinates are global display points (origin top-left of the main display),
which Quartz events, Qt and the screen capture all share.

Uses the system frameworks through ctypes: Quartz events for the mouse,
Carbon's RegisterEventHotKey for F6/F7 (needs no permission), and the
TCC preflight calls to check Screen Recording and Accessibility access.
"""

from __future__ import annotations

import ctypes
import time
from typing import Callable

from ..vision import Point, Rect

_FRAMEWORKS = "/System/Library/Frameworks"
_cg = ctypes.CDLL(f"{_FRAMEWORKS}/CoreGraphics.framework/CoreGraphics")
_cf = ctypes.CDLL(f"{_FRAMEWORKS}/CoreFoundation.framework/CoreFoundation")
_carbon = ctypes.CDLL(f"{_FRAMEWORKS}/Carbon.framework/Carbon")
_appkit = ctypes.CDLL(f"{_FRAMEWORKS}/AppKit.framework/AppKit")
try:
    _hiservices = ctypes.CDLL(f"{_FRAMEWORKS}/ApplicationServices.framework/Frameworks/HIServices.framework/HIServices")
except OSError:
    _hiservices = ctypes.CDLL(f"{_FRAMEWORKS}/ApplicationServices.framework/ApplicationServices")


class _CGPoint(ctypes.Structure):
    _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]


# ---- Quartz events (mouse) ----

_kCGEventLeftMouseDown = 1
_kCGEventLeftMouseUp = 2
_kCGEventMouseMoved = 5
_kCGMouseButtonLeft = 0
_kCGHIDEventTap = 0
_kCGMouseEventClickState = 1

_cg.CGEventCreate.argtypes = [ctypes.c_void_p]
_cg.CGEventCreate.restype = ctypes.c_void_p
_cg.CGEventGetLocation.argtypes = [ctypes.c_void_p]
_cg.CGEventGetLocation.restype = _CGPoint
_cg.CGEventCreateMouseEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint32, _CGPoint, ctypes.c_uint32]
_cg.CGEventCreateMouseEvent.restype = ctypes.c_void_p
_cg.CGEventSetIntegerValueField.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int64]
_cg.CGEventSetIntegerValueField.restype = None
_cg.CGEventPost.argtypes = [ctypes.c_uint32, ctypes.c_void_p]
_cg.CGEventPost.restype = None
_cg.CGPreflightScreenCaptureAccess.argtypes = []
_cg.CGPreflightScreenCaptureAccess.restype = ctypes.c_bool
_cg.CGRequestScreenCaptureAccess.argtypes = []
_cg.CGRequestScreenCaptureAccess.restype = ctypes.c_bool
_cf.CFRelease.argtypes = [ctypes.c_void_p]
_cf.CFRelease.restype = None


def cursor_pos() -> Point:
    event = _cg.CGEventCreate(None)
    try:
        loc = _cg.CGEventGetLocation(event)
    finally:
        _cf.CFRelease(event)
    return Point(round(loc.x), round(loc.y))


def _post_mouse(kind: int, p: Point, click_state: int = 0) -> None:
    event = _cg.CGEventCreateMouseEvent(None, kind, _CGPoint(p.x, p.y), _kCGMouseButtonLeft)
    if not event:
        raise OSError("CGEventCreateMouseEvent failed")
    try:
        if click_state:
            _cg.CGEventSetIntegerValueField(event, _kCGMouseEventClickState, click_state)
        _cg.CGEventPost(_kCGHIDEventTap, event)
    finally:
        _cf.CFRelease(event)


def set_cursor_pos(p: Point) -> None:
    _post_mouse(_kCGEventMouseMoved, p)


def left_click(p: Point, hold_s: float = 0.05) -> None:
    _post_mouse(_kCGEventMouseMoved, p)
    time.sleep(0.03)  # let the target see the cursor arrive before the press
    _post_mouse(_kCGEventLeftMouseDown, p, click_state=1)
    time.sleep(hold_s)
    _post_mouse(_kCGEventLeftMouseUp, p, click_state=1)


def window_rect(widget) -> Rect:
    """A top-level Qt widget's frame in global points."""
    g = widget.frameGeometry()
    return Rect(g.x(), g.y(), g.width(), g.height())


# ---- Carbon hotkeys ----


def _fourcc(code: bytes) -> int:
    return int.from_bytes(code, "big")


class _EventHotKeyID(ctypes.Structure):
    _fields_ = [("signature", ctypes.c_uint32), ("id", ctypes.c_uint32)]


class _EventTypeSpec(ctypes.Structure):
    _fields_ = [("eventClass", ctypes.c_uint32), ("eventKind", ctypes.c_uint32)]


_EventHandlerProc = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)

_kEventClassKeyboard = _fourcc(b"keyb")
_kEventHotKeyPressed = 5
_kEventParamDirectObject = _fourcc(b"----")
_typeEventHotKeyID = _fourcc(b"hkid")
_SIGNATURE = _fourcc(b"SpCk")
HOTKEY_CODES = {"F6": 0x61, "F7": 0x62}  # kVK_F6, kVK_F7

_carbon.GetEventDispatcherTarget.argtypes = []
_carbon.GetEventDispatcherTarget.restype = ctypes.c_void_p
_carbon.InstallEventHandler.argtypes = [
    ctypes.c_void_p, _EventHandlerProc, ctypes.c_ulong, ctypes.POINTER(_EventTypeSpec),
    ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p),
]
_carbon.InstallEventHandler.restype = ctypes.c_int32
_carbon.RegisterEventHotKey.argtypes = [
    ctypes.c_uint32, ctypes.c_uint32, _EventHotKeyID, ctypes.c_void_p, ctypes.c_uint32,
    ctypes.POINTER(ctypes.c_void_p),
]
_carbon.RegisterEventHotKey.restype = ctypes.c_int32
_carbon.UnregisterEventHotKey.argtypes = [ctypes.c_void_p]
_carbon.UnregisterEventHotKey.restype = ctypes.c_int32
_carbon.GetEventParameter.argtypes = [
    ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_ulong,
    ctypes.c_void_p, ctypes.c_void_p,
]
_carbon.GetEventParameter.restype = ctypes.c_int32

_hotkey_refs: dict[int, ctypes.c_void_p] = {}
_hotkey_callback: Callable[[int], None] | None = None
_handler_installed = False


def _on_hotkey(_call_ref, event, _user_data) -> int:
    hotkey = _EventHotKeyID()
    status = _carbon.GetEventParameter(
        event, _kEventParamDirectObject, _typeEventHotKeyID, None,
        ctypes.sizeof(hotkey), None, ctypes.byref(hotkey),
    )
    if status == 0 and hotkey.signature == _SIGNATURE and _hotkey_callback is not None:
        _hotkey_callback(hotkey.id)
    return 0


_on_hotkey_proc = _EventHandlerProc(_on_hotkey)  # kept alive for as long as the module is loaded


def set_hotkey_callback(callback: Callable[[int], None]) -> None:
    """Called on the main thread with the hotkey id when a registered hotkey is pressed."""
    global _hotkey_callback
    _hotkey_callback = callback


def register_hotkey(hotkey_id: int, key: str) -> bool:
    global _handler_installed
    target = _carbon.GetEventDispatcherTarget()
    if not _handler_installed:
        spec = _EventTypeSpec(_kEventClassKeyboard, _kEventHotKeyPressed)
        if _carbon.InstallEventHandler(target, _on_hotkey_proc, 1, ctypes.byref(spec), None, None) != 0:
            return False
        _handler_installed = True
    ref = ctypes.c_void_p()
    status = _carbon.RegisterEventHotKey(
        HOTKEY_CODES[key], 0, _EventHotKeyID(_SIGNATURE, hotkey_id), target, 0, ctypes.byref(ref)
    )
    if status != 0:
        return False
    _hotkey_refs[hotkey_id] = ref
    return True


def unregister_hotkey(hotkey_id: int) -> None:
    ref = _hotkey_refs.pop(hotkey_id, None)
    if ref is not None:
        _carbon.UnregisterEventHotKey(ref)


# ---- permissions ----

_hiservices.AXIsProcessTrusted.argtypes = []
_hiservices.AXIsProcessTrusted.restype = ctypes.c_bool
_hiservices.AXIsProcessTrustedWithOptions.argtypes = [ctypes.c_void_p]
_hiservices.AXIsProcessTrustedWithOptions.restype = ctypes.c_bool
_cf.CFDictionaryCreate.argtypes = [
    ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_void_p), ctypes.c_long,
    ctypes.c_void_p, ctypes.c_void_p,
]
_cf.CFDictionaryCreate.restype = ctypes.c_void_p

SCREEN_RECORDING = "Screen Recording"
ACCESSIBILITY = "Accessibility"
SETTINGS_URLS = {
    SCREEN_RECORDING: "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture",
    ACCESSIBILITY: "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility",
}


def missing_permissions() -> list[str]:
    """Screen Recording (to see the game) and Accessibility (to click it)."""
    missing = []
    if not _cg.CGPreflightScreenCaptureAccess():
        missing.append(SCREEN_RECORDING)
    if not _hiservices.AXIsProcessTrusted():
        missing.append(ACCESSIBILITY)
    return missing


def request_permissions() -> None:
    """Show the system prompts, which also add SpinClicker to the lists in System Settings."""
    if not _cg.CGPreflightScreenCaptureAccess():
        _cg.CGRequestScreenCaptureAccess()
    if not _hiservices.AXIsProcessTrusted():
        key = ctypes.c_void_p.in_dll(_hiservices, "kAXTrustedCheckOptionPrompt")
        value = ctypes.c_void_p.in_dll(_cf, "kCFBooleanTrue")
        keys, values = (ctypes.c_void_p * 1)(key.value), (ctypes.c_void_p * 1)(value.value)
        options = _cf.CFDictionaryCreate(
            None, keys, values, 1,
            ctypes.addressof(ctypes.c_char.in_dll(_cf, "kCFTypeDictionaryKeyCallBacks")),
            ctypes.addressof(ctypes.c_char.in_dll(_cf, "kCFTypeDictionaryValueCallBacks")),
        )
        try:
            _hiservices.AXIsProcessTrustedWithOptions(options)
        finally:
            _cf.CFRelease(options)


_appkit.NSBeep.argtypes = []
_appkit.NSBeep.restype = None


def beep(kind: str = "info") -> None:
    _appkit.NSBeep()
