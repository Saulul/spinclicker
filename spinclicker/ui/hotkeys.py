"""Global hotkeys, delivered to handlers on the Qt main thread.

Windows: RegisterHotKey posts WM_HOTKEY to the main thread, caught by a native event filter.
macOS: Carbon's RegisterEventHotKey calls back on the main thread during event dispatch.
"""

from __future__ import annotations

import sys
from typing import Callable

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication, QTimer

from .. import desktop


class GlobalHotkeys:
    def __init__(self, app: QCoreApplication):
        self._app = app
        self._handlers: dict[int, Callable[[], None]] = {}
        self._filter = None
        if sys.platform == "win32":
            self._filter = _WindowsHotkeyFilter(self._dispatch)
            app.installNativeEventFilter(self._filter)
        else:
            desktop.set_hotkey_callback(self._dispatch)

    def register(self, key: str, handler: Callable[[], None]) -> bool:
        hotkey_id = len(self._handlers) + 1
        if not desktop.register_hotkey(hotkey_id, key):
            return False
        self._handlers[hotkey_id] = handler
        return True

    def unregister_all(self) -> None:
        for hotkey_id in self._handlers:
            desktop.unregister_hotkey(hotkey_id)
        self._handlers.clear()
        if self._filter is not None:
            self._app.removeNativeEventFilter(self._filter)
            self._filter = None

    def _dispatch(self, hotkey_id: int) -> bool:
        handler = self._handlers.get(hotkey_id)
        if handler is None:
            return False
        QTimer.singleShot(0, handler)
        return True


class _WindowsHotkeyFilter(QAbstractNativeEventFilter):
    def __init__(self, dispatch: Callable[[int], bool]):
        super().__init__()
        self._dispatch = dispatch

    def nativeEventFilter(self, event_type, message):
        if bytes(event_type) == b"windows_generic_MSG":
            from ctypes import wintypes

            msg = wintypes.MSG.from_address(int(message))
            if msg.message == desktop.WM_HOTKEY and self._dispatch(int(msg.wParam)):
                return True, 0
        return False, 0
