"""Full-screen overlays for picking a point or dragging out an area.

One overlay per monitor shows a frozen screenshot. Positions come from the OS
(physical pixels on Windows, points on macOS), so results are exact on mixed-DPI
setups; Qt's logical coordinates are only used for drawing.
"""

from __future__ import annotations

import sys
from enum import Enum

import numpy as np
from PySide6.QtCore import QObject, QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QWidget

from .. import desktop, vision
from ..vision import PATCH_RADIUS, Point, Rect
from . import theme
from .widgets import to_qimage

LOUPE_ZOOM = 8
WINDOWS = sys.platform == "win32"


class PickMode(Enum):
    POINT = "point"
    RECT = "rect"


class ScreenPicker(QObject):
    picked = Signal(object)  # Point or Rect, in the OS's screen coordinates
    cancelled = Signal()

    def __init__(self, mode: PickMode, prompt: str, parent: QObject | None = None):
        super().__init__(parent)
        self.mode = mode
        self.prompt = prompt
        self.snapshot = np.zeros((1, 1, 3), np.uint8)
        self.origin = Point(0, 0)
        self._overlays: list[_Overlay] = []
        self._done = False

    def start(self) -> None:
        self.snapshot, self.origin = desktop.grab_virtual_screen()
        under_cursor = QGuiApplication.screenAt(QCursor.pos())
        for screen in QGuiApplication.screens():
            overlay = _Overlay(self, screen)
            self._overlays.append(overlay)
            if WINDOWS:
                overlay.showFullScreen()
            else:  # on macOS full screen would open a separate Space
                overlay.show()
            if screen is under_cursor:
                overlay.raise_()
                overlay.activateWindow()
                overlay.setFocus()

    @property
    def overlay_count(self) -> int:
        return len(self._overlays)

    def crop(self, rect: Rect) -> np.ndarray:
        return vision.crop(self.snapshot, self.origin, rect)

    def finish(self, result: Point | Rect | None) -> None:
        if self._done:
            return
        self._done = True
        for overlay in self._overlays:
            overlay.close()
        self._overlays.clear()
        if result is None:
            self.cancelled.emit()
        else:
            self.picked.emit(result)


class _Overlay(QWidget):
    def __init__(self, picker: ScreenPicker, screen):
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        if WINDOWS:  # no taskbar entry; on macOS a tool window hides when the app loses focus
            flags |= Qt.WindowType.Tool
        super().__init__(None, flags)
        self._picker = picker
        self._screen = screen
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setMouseTracking(True)
        self.winId()  # create the native window so it can be placed on its screen
        self.windowHandle().setScreen(screen)
        self.setGeometry(screen.geometry())
        self._image = None  # this monitor's slice of the snapshot
        self._phys: Rect | None = None
        self._mouse: QPointF | None = None
        self._drag_from: QPointF | None = None
        self._drag_from_phys: Point | None = None

    # ---- coordinate helpers ----

    def _ensure_image(self) -> None:
        phys = desktop.window_rect(self)
        if self._image is None or phys != self._phys:  # (re)cut if the window moved or resized
            self._phys = phys
            self._image = to_qimage(self._picker.crop(phys))

    def _to_image(self, rect: QRectF) -> QRectF:
        sx = self._image.width() / max(self.width(), 1)
        sy = self._image.height() / max(self.height(), 1)
        return QRectF(rect.x() * sx, rect.y() * sy, rect.width() * sx, rect.height() * sy)

    # ---- events ----

    def mouseMoveEvent(self, event) -> None:
        self._mouse = event.position()
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            self._picker.finish(None)
        elif event.button() == Qt.MouseButton.LeftButton:
            self._drag_from = event.position()
            self._drag_from_phys = desktop.cursor_pos()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton or self._drag_from_phys is None:
            return
        here = desktop.cursor_pos()
        if self._picker.mode is PickMode.POINT:
            self._picker.finish(here)
            return
        rect = Rect.from_corners(self._drag_from_phys, here)
        if rect.width < 4 or rect.height < 4:  # a click, not a drag
            self._drag_from = self._drag_from_phys = None
            self.update()
            return
        self._picker.finish(rect)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self._picker.finish(None)

    def closeEvent(self, event) -> None:
        self._picker.finish(None)  # no-op once finished; covers Alt+F4
        super().closeEvent(event)

    # ---- painting ----

    def paintEvent(self, _event) -> None:
        self._ensure_image()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        full = QRectF(self.rect())
        p.drawImage(full, self._image)
        p.fillRect(full, QColor(0, 0, 0, 120 if self._picker.mode is PickMode.RECT else 70))

        if self._picker.mode is PickMode.RECT and self._drag_from is not None and self._mouse is not None:
            sel = QRectF(self._drag_from, self._mouse).normalized()
            p.drawImage(sel, self._image, self._to_image(sel))
            p.setPen(QPen(QColor(theme.ACCENT), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(sel)
            phys = Rect.from_corners(self._drag_from_phys, desktop.cursor_pos())
            self._tag(p, QPointF(sel.left(), sel.bottom() + 6), f"{phys.width} × {phys.height}")
        elif self._picker.mode is PickMode.POINT and self._mouse is not None:
            self._draw_loupe(p, self._mouse)

        self._draw_prompt(p)
        p.end()

    def _draw_loupe(self, p: QPainter, at: QPointF) -> None:
        side = 2 * PATCH_RADIUS + 1
        size = side * LOUPE_ZOOM
        src_center = self._to_image(QRectF(at.x(), at.y(), 0, 0)).topLeft()
        src = QRect(int(src_center.x()) - PATCH_RADIUS, int(src_center.y()) - PATCH_RADIUS, side, side)
        box = QRectF(at.x() + 24, at.y() + 24, size, size)
        if box.right() > self.width() - 8:
            box.moveRight(at.x() - 24)
        if box.bottom() > self.height() - 40:
            box.moveBottom(at.y() - 24)
        p.save()
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        p.fillRect(box, QColor(theme.SURFACE))
        p.drawImage(box, self._image, QRectF(src))
        p.setPen(QPen(QColor(255, 255, 255, 200), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        centre = QRectF(box.x() + PATCH_RADIUS * LOUPE_ZOOM, box.y() + PATCH_RADIUS * LOUPE_ZOOM, LOUPE_ZOOM, LOUPE_ZOOM)
        p.drawRect(centre)
        p.setPen(QPen(QColor(theme.ACCENT), 2))
        p.drawRoundedRect(box, 4, 4)
        p.restore()
        self._tag(p, QPointF(box.left(), box.bottom() + 6), "Area matched as “ready”")

    def _draw_prompt(self, p: QPainter) -> None:
        font = QFont(self.font())
        font.setPixelSize(15)
        p.setFont(font)
        text = f"{self._picker.prompt}     Esc or right-click to cancel"
        width = p.fontMetrics().horizontalAdvance(text) + 36
        menu_bar = self._screen.availableGeometry().top() - self._screen.geometry().top()  # macOS menu bar
        box = QRectF((self.width() - width) / 2, max(menu_bar, 0) + 28, width, 40)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(22, 26, 33, 235))
        p.drawRoundedRect(box, 10, 10)
        p.setPen(QColor(theme.TEXT))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)

    def _tag(self, p: QPainter, at: QPointF, text: str) -> None:
        font = QFont(self.font())
        font.setPixelSize(12)
        p.setFont(font)
        width = p.fontMetrics().horizontalAdvance(text) + 16
        box = QRectF(at.x(), at.y(), width, 22)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(22, 26, 33, 230))
        p.drawRoundedRect(box, 6, 6)
        p.setPen(QColor(theme.TEXT))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
