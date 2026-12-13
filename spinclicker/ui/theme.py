"""Dark theme: palette, stylesheet and the app icon (drawn in code, no asset files)."""

from __future__ import annotations

import math
import struct
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPalette, QPen, QPixmap
from PySide6.QtWidgets import QApplication

BG = "#0E1014"
SURFACE = "#161A21"
SURFACE_2 = "#1E232C"
BORDER = "#2A303B"
TEXT = "#E7E9EE"
MUTED = "#8B93A5"
DISABLED = "#555C6B"
ACCENT = "#FF8A3D"
ACCENT_HOVER = "#FF9D5C"
ACCENT_PRESSED = "#E5762C"
ON_ACCENT = "#1A0E05"
GREEN = "#34D399"
AMBER = "#FBBF24"
RED = "#F87171"

STYLESHEET = f"""
QFrame#card {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 12px;
}}
QLabel#appTitle {{ font-size: 17px; font-weight: 600; }}
QLabel#sectionTitle {{ color: {MUTED}; font-size: 11px; font-weight: 600; letter-spacing: 1px; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#small {{ color: {MUTED}; font-size: 11px; }}
QLabel#bigCount {{ font-size: 40px; font-weight: 600; }}
QLabel#stepBadge {{
    background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 11px;
    color: {MUTED}; font-size: 11px; font-weight: 600;
}}
QLabel#stepBadge[done="true"] {{ background: {ACCENT}; border-color: {ACCENT}; color: {ON_ACCENT}; }}

QPushButton {{
    background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 8px;
    padding: 5px 12px; color: {TEXT};
}}
QPushButton:hover {{ background: #252B36; border-color: #3A4150; }}
QPushButton:pressed {{ background: #1A1E26; }}
QPushButton:disabled {{ color: {DISABLED}; border-color: #23282F; }}
QPushButton#primary {{
    background: {ACCENT}; color: {ON_ACCENT}; border: none; font-weight: 600;
    padding: 10px 14px; font-size: 14px;
}}
QPushButton#primary:hover {{ background: {ACCENT_HOVER}; }}
QPushButton#primary:pressed {{ background: {ACCENT_PRESSED}; }}
QPushButton#primary:disabled {{ background: #4A3426; color: #8E7766; }}
QPushButton#stop {{ padding: 10px 14px; font-size: 14px; }}
QPushButton#clear {{ padding: 5px 7px; color: {MUTED}; }}

QProgressBar {{ background: {SURFACE_2}; border: none; border-radius: 4px; max-height: 8px; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 4px; }}

QSpinBox, QDoubleSpinBox, QComboBox {{
    background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 6px; padding: 3px 6px;
    selection-background-color: {ACCENT}; selection-color: {ON_ACCENT};
}}
QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border-color: {ACCENT}; }}
QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled {{ color: {DISABLED}; }}
QSpinBox#targetSpin {{ font-size: 17px; font-weight: 600; padding: 2px 6px; }}
QComboBox QAbstractItemView {{ background: {SURFACE_2}; border: 1px solid {BORDER}; }}

QSlider::groove:horizontal {{ height: 4px; background: {SURFACE_2}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::handle:horizontal {{
    background: {TEXT}; width: 14px; height: 14px; margin: -5px 0; border-radius: 7px;
}}
QSlider::handle:horizontal:disabled {{ background: {DISABLED}; }}

QTabWidget::pane {{ border: none; }}
QTabBar::tab {{
    background: transparent; color: {MUTED}; padding: 6px 14px; margin-right: 4px;
    border: none; border-bottom: 2px solid transparent;
}}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom-color: {ACCENT}; }}
QTabBar::tab:hover {{ color: {TEXT}; }}

QPlainTextEdit#log {{
    background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 10px; padding: 4px;
    color: {MUTED}; font-family: "Cascadia Mono", Consolas, Menlo, monospace; font-size: 11px;
}}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 3px; min-height: 20px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QToolTip {{ background: {SURFACE_2}; color: {TEXT}; border: 1px solid {BORDER}; padding: 4px; }}
"""


def apply(app: QApplication) -> None:
    app.setStyle("Fusion")
    pal = QPalette()
    for role, color in {
        QPalette.ColorRole.Window: BG,
        QPalette.ColorRole.WindowText: TEXT,
        QPalette.ColorRole.Base: SURFACE_2,
        QPalette.ColorRole.AlternateBase: SURFACE,
        QPalette.ColorRole.Text: TEXT,
        QPalette.ColorRole.Button: SURFACE_2,
        QPalette.ColorRole.ButtonText: TEXT,
        QPalette.ColorRole.Highlight: ACCENT,
        QPalette.ColorRole.HighlightedText: ON_ACCENT,
        QPalette.ColorRole.ToolTipBase: SURFACE_2,
        QPalette.ColorRole.ToolTipText: TEXT,
        QPalette.ColorRole.PlaceholderText: MUTED,
    }.items():
        pal.setColor(role, QColor(color))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText, QPalette.ColorRole.WindowText):
        pal.setColor(QPalette.ColorGroup.Disabled, role, QColor(DISABLED))
    app.setPalette(pal)
    app.setStyleSheet(STYLESHEET)


def icon_pixmap(size: int) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    s = float(size)
    tile = QRectF(0, 0, s, s).adjusted(s * 0.04, s * 0.04, -s * 0.04, -s * 0.04)
    grad = QLinearGradient(tile.topLeft(), tile.bottomRight())
    grad.setColorAt(0.0, QColor("#FFAE62"))
    grad.setColorAt(1.0, QColor("#FF5A36"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(grad)
    p.drawRoundedRect(tile, s * 0.22, s * 0.22)

    # circular "spin" arrow
    ring = tile.adjusted(s * 0.22, s * 0.22, -s * 0.22, -s * 0.22)
    c, r = ring.center(), ring.width() / 2
    start_deg, span_deg = 60.0, 270.0
    p.setPen(QPen(QColor("white"), s * 0.085, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawArc(ring, int(start_deg * 16), int(span_deg * 16))
    end = math.radians(start_deg + span_deg)
    tip_base = QPointF(c.x() + r * math.cos(end), c.y() - r * math.sin(end))
    tangent = QPointF(-math.sin(end), -math.cos(end))  # direction of travel (counter-clockwise)
    normal = QPointF(math.cos(end), -math.sin(end))
    head = s * 0.13
    arrow = QPainterPath(tip_base + tangent * head)
    arrow.lineTo(tip_base + normal * head * 0.85)
    arrow.lineTo(tip_base - normal * head * 0.85)
    arrow.closeSubpath()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("white"))
    p.drawPath(arrow)
    p.drawEllipse(c, s * 0.075, s * 0.075)
    p.end()
    return pm


def app_icon() -> QIcon:
    icon = QIcon()
    for size in (16, 20, 24, 32, 40, 48, 64, 128, 256):
        icon.addPixmap(icon_pixmap(size))
    return icon


def write_ico(path: Path, sizes=(16, 20, 24, 32, 40, 48, 64, 128, 256)) -> None:
    """Write a multi-size .ico with PNG entries (used for the .exe icon)."""
    images = []
    for size in sizes:
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        icon_pixmap(size).save(buf, "PNG")
        images.append((size, bytes(buf.data())))
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = len(header) + 16 * len(images)
    entries, blobs = b"", b""
    for size, png in images:
        dim = 0 if size >= 256 else size  # 0 means 256 in the ICO format
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(png), offset + len(blobs))
        blobs += png
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(header + entries + blobs)
