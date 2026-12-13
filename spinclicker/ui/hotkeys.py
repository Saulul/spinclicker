"""Global hotkeys: RegisterHotKey + a Qt native event filter on the main thread."""

from __future__ import annotations

from ctypes import wintypes
from typing import Callable

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication, QTimer

from .. import desktop


class GlobalHotkeys(QAbstractNativeEventFilter):
    def __init__(self, app: QCoreApplication):
        super().__init__()
        self._app = app
        self._handlers: dict[int, Callable[[], None]] = {}
        app.installNativeEventFilter(self)

    def register(self, vk: int, handler: Callable[[], None]) -> bool:
        hotkey_id = len(self._handlers) + 1
        if not desktop.register_hotkey(hotkey_id, vk):
            return False
        self._handlers[hotkey_id] = handler
        return True

    def unregister_all(self) -> None:
        for hotkey_id in self._handlers:
            desktop.unregister_hotkey(hotkey_id)
        self._handlers.clear()
        self._app.removeNativeEventFilter(self)

    def nativeEventFilter(self, event_type, message):
        if bytes(event_type) == b"windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == desktop.WM_HOTKEY and msg.wParam in self._handlers:
                QTimer.singleShot(0, self._handlers[msg.wParam])
                return True, 0
        return False, 0
