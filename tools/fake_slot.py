"""A fake slot machine to practise SpinClicker on. No real money involved.

    python tools/fake_slot.py [--spin-time 1.5] [--bonus-every 12] [--bonus-seconds 25]

The spin button greys out while the reels turn, the balance changes on every
spin, and every few spins a bonus round covers the button until it times out
or you click Collect (a good dismiss point).

--report prints JSON lines with physical screen coordinates and spin events;
tools/e2e_smoke.py uses it.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import random
import sys
from ctypes import wintypes

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

SYMBOLS = ["7", "★", "♥", "♦", "♣", "BAR"]
STAKE = 1.00


class _BonusPanel(QFrame):
    """Covers the spin button; a click anywhere on it collects."""

    def __init__(self, parent: QWidget, on_click):
        super().__init__(parent)
        self._on_click = on_click

    def mousePressEvent(self, _event) -> None:
        self._on_click()


class FakeSlot(QWidget):
    def __init__(self, args: argparse.Namespace):
        super().__init__()
        self.args = args
        self.balance = 1000.00
        self.spins = 0
        self.spinning = False
        self.setWindowTitle("Fake Slot · SpinClicker practice")
        self.setFixedSize(360, 430)
        if args.on_top:
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
        self.setStyleSheet(
            "QWidget { background: #14281d; color: #f3f6f4; font-family: 'Segoe UI'; }"
            "QLabel#balance { color: #ffd24a; font-size: 22pt; font-weight: 700; }"
            "QLabel#reel { background: #0b1711; border: 2px solid #2b4a37; border-radius: 10px;"
            " font-size: 26pt; font-weight: 700; }"
            "QPushButton#spin { background: #2fbf5a; color: #062611; border: 4px solid #1d8a3d;"
            " border-radius: 48px; font-size: 15pt; font-weight: 800; }"
            "QPushButton#spin:disabled { background: #4b5650; color: #8b958f; border-color: #3a423e; }"
            "QFrame#bonus { background: #7a2bd1; border: 3px solid #c58bff; border-radius: 14px; }"
            "QPushButton#collect { background: #ffd24a; color: #2a1a00; border: none; border-radius: 8px;"
            " padding: 8px 22px; font-weight: 700; }"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        caption = QLabel("BALANCE")
        caption.setStyleSheet("color: #8fb39d; font-size: 8pt; font-weight: 600;")
        layout.addWidget(caption, 0, Qt.AlignmentFlag.AlignHCenter)
        self.balance_label = QLabel()
        self.balance_label.setObjectName("balance")
        self.balance_label.setFixedWidth(220)
        self.balance_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.balance_label, 0, Qt.AlignmentFlag.AlignHCenter)
        reels = QHBoxLayout()
        self.reels = []
        for _ in range(3):
            reel = QLabel(random.choice(SYMBOLS))
            reel.setObjectName("reel")
            reel.setFixedSize(92, 110)
            reel.setAlignment(Qt.AlignmentFlag.AlignCenter)
            reels.addWidget(reel)
            self.reels.append(reel)
        layout.addSpacing(10)
        layout.addLayout(reels)
        layout.addStretch(1)
        self.spin_button = QPushButton("SPIN")
        self.spin_button.setObjectName("spin")
        self.spin_button.setFixedSize(96, 96)
        self.spin_button.clicked.connect(self.spin)
        layout.addWidget(self.spin_button, 0, Qt.AlignmentFlag.AlignHCenter)
        self.info = QLabel()
        self.info.setStyleSheet("color: #8fb39d;")
        layout.addWidget(self.info, 0, Qt.AlignmentFlag.AlignHCenter)

        self.bonus = _BonusPanel(self, lambda: self.end_bonus(collected=True))
        self.bonus.setObjectName("bonus")
        bonus_layout = QVBoxLayout(self.bonus)
        title = QLabel("BONUS ROUND!")
        title.setFont(QFont("Segoe UI", 18, QFont.Weight.Black))
        title.setStyleSheet("background: transparent;")
        bonus_layout.addWidget(title, 0, Qt.AlignmentFlag.AlignHCenter)
        self.collect_button = QPushButton("Collect")
        self.collect_button.setObjectName("collect")
        self.collect_button.clicked.connect(lambda: self.end_bonus(collected=True))
        bonus_layout.addWidget(self.collect_button, 0, Qt.AlignmentFlag.AlignHCenter)
        self.bonus.setGeometry(30, 230, 300, 170)  # covers the spin button
        self.bonus.hide()
        self.bonus_timer = QTimer(self, singleShot=True, timeout=self.end_bonus)
        self.anim = QTimer(self, interval=70, timeout=self._animate)
        self._refresh()

    def spin(self) -> None:
        if self.spinning or self.bonus.isVisible():
            return
        self.spinning = True
        self.spins += 1
        self.balance -= STAKE
        self.spin_button.setEnabled(False)
        self.anim.start()
        self._refresh()
        self.report(event="spin", spins=self.spins)
        QTimer.singleShot(int(self.args.spin_time * 1000), self._stop_reels)

    def _animate(self) -> None:
        for reel in self.reels:
            reel.setText(random.choice(SYMBOLS))

    def _stop_reels(self) -> None:
        self.anim.stop()
        symbols = [random.choice(SYMBOLS) for _ in self.reels]
        for reel, s in zip(self.reels, symbols):
            reel.setText(s)
        distinct = len(set(symbols))
        self.balance += {1: 25.0, 2: 2.0}.get(distinct, 0.0)
        self.spinning = False
        self.spin_button.setEnabled(True)
        self._refresh()
        if self.args.bonus_every and self.spins % self.args.bonus_every == 0:
            self.bonus.show()
            self.bonus.raise_()
            self.bonus_timer.start(int(self.args.bonus_seconds * 1000))
            self.report(event="bonus")

    def end_bonus(self, collected: bool = False) -> None:
        if not self.bonus.isVisible():
            return
        self.bonus_timer.stop()
        self.bonus.hide()
        self.balance += 15.0
        self._refresh()
        self.report(event="bonus_end", collected=collected)

    def _refresh(self) -> None:
        self.balance_label.setText(f"£{self.balance:,.2f}")
        self.info.setText(f"Spins: {self.spins}   ·   stake £{STAKE:.2f}")

    # ---- reporting for the end-to-end test ----

    def report(self, **event) -> None:
        if self.args.report:
            print(json.dumps(event), flush=True)

    def report_layout(self) -> None:
        self.report(
            event="ready",
            button=self._physical_center(self.spin_button),
            balance=self._physical_rect(self.balance_label),
            collect=self._physical(self.bonus.geometry().center().x(), self.bonus.geometry().center().y()),
        )

    def _physical(self, x: float, y: float) -> list[int]:
        dpr = self.devicePixelRatioF()
        pt = wintypes.POINT(round(x * dpr), round(y * dpr))
        ctypes.windll.user32.ClientToScreen(wintypes.HWND(int(self.winId())), ctypes.byref(pt))
        return [pt.x, pt.y]

    def _physical_center(self, w: QWidget) -> list[int]:
        c = w.mapTo(self, w.rect().center())
        return self._physical(c.x(), c.y())

    def _physical_rect(self, w: QWidget) -> list[int]:
        tl = w.mapTo(self, w.rect().topLeft())
        x0, y0 = self._physical(tl.x(), tl.y())
        x1, y1 = self._physical(tl.x() + w.width(), tl.y() + w.height())
        return [x0, y0, x1 - x0, y1 - y0]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--spin-time", type=float, default=1.5, help="seconds the reels turn (default 1.5)")
    parser.add_argument("--bonus-every", type=int, default=12, help="bonus round every N spins, 0 = never")
    parser.add_argument("--bonus-seconds", type=float, default=25.0, help="bonus length unless collected")
    parser.add_argument("--pos", type=int, nargs=2, metavar=("X", "Y"), help="window position")
    parser.add_argument("--on-top", action="store_true", help="keep the window above others")
    parser.add_argument("--report", action="store_true", help="print JSON events (for tools/e2e_smoke.py)")
    args = parser.parse_args()

    app = QApplication(sys.argv)
    slot = FakeSlot(args)
    if args.pos:
        slot.move(*args.pos)
    slot.show()
    QTimer.singleShot(400, slot.report_layout)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
