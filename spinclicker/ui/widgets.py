"""Small reusable widgets."""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget

from . import theme


def to_qimage(img: np.ndarray) -> QImage:
    """BGR uint8 array -> QImage (deep copy)."""
    img = np.ascontiguousarray(img)
    h, w = img.shape[:2]
    return QImage(img.data, w, h, img.strides[0], QImage.Format.Format_BGR888).copy()


class ImageView(QWidget):
    """Shows a screen capture in a rounded box.

    pixelated=True scales with nearest-neighbour and stretches to fill (for the
    tiny button patch); otherwise the image is fitted smoothly.
    """

    def __init__(self, width: int, height: int, pixelated: bool = False, placeholder: str = "—", parent=None):
        super().__init__(parent)
        self.setFixedSize(width, height)
        self._image: QImage | None = None
        self._pixelated = pixelated
        self._placeholder = placeholder
        self._ring: QColor | None = None

    def set_image(self, img: np.ndarray | None) -> None:
        self._image = to_qimage(img) if img is not None and img.size else None
        self.update()

    def set_ring(self, color: str | None) -> None:
        self._ring = QColor(color) if color else None
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        clip = QPainterPath()
        clip.addRoundedRect(box, 6, 6)
        p.fillPath(clip, QColor(theme.SURFACE_2))
        if self._image is not None:
            p.save()
            p.setClipPath(clip)
            if self._pixelated:
                target = box
            else:
                size = self._image.size().scaled(box.size().toSize(), Qt.AspectRatioMode.KeepAspectRatio)
                target = QRectF(0, 0, size.width(), size.height())
                target.moveCenter(box.center())
                p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawImage(target, self._image)
            p.restore()
        else:
            p.setPen(QColor(theme.MUTED))
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, self._placeholder)
        p.setPen(QPen(self._ring or QColor(theme.BORDER), 2 if self._ring else 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(box, 6, 6)
        p.end()


class StatusPill(QLabel):
    COLORS = {
        "idle": theme.MUTED,
        "running": theme.GREEN,
        "paused": theme.AMBER,
        "done": theme.GREEN,
        "error": theme.RED,
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.set_status("idle", "Idle")

    def set_status(self, kind: str, text: str) -> None:
        color = QColor(self.COLORS.get(kind, theme.MUTED))
        self.setText(f"●  {text}")
        self.setStyleSheet(
            f"QLabel {{ color: {color.name()}; background: rgba({color.red()}, {color.green()}, {color.blue()}, 30);"
            f" border: 1px solid rgba({color.red()}, {color.green()}, {color.blue()}, 90);"
            " border-radius: 11px; padding: 2px 10px; font-size: 8.5pt; font-weight: 600; }"
        )


def card(title: str | None = None) -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(14, 12, 14, 14)
    layout.setSpacing(10)
    if title:
        label = QLabel(title.upper())
        label.setObjectName("sectionTitle")
        layout.addWidget(label)
    return frame, layout
