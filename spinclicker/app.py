"""Entry point: `python -m spinclicker` or the `spinclicker` script."""

from __future__ import annotations

import sys


def main() -> int:
    if sys.platform != "win32":
        print("SpinClicker runs on Windows only.", file=sys.stderr)
        return 1

    import ctypes

    from PySide6.QtCore import QDir, QLockFile
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QApplication, QMessageBox

    from .ui import theme
    from .ui.main_window import MainWindow

    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("SpinClicker")  # own taskbar icon
    app = QApplication(sys.argv)
    app.setApplicationName("SpinClicker")
    app.setFont(QFont("Segoe UI", 10))
    theme.apply(app)
    app.setWindowIcon(theme.app_icon())

    lock = QLockFile(QDir.temp().filePath("spinclicker.lock"))
    if not lock.tryLock(100):
        QMessageBox.information(None, "SpinClicker", "SpinClicker is already running.")
        return 0

    window = MainWindow()
    window.show()
    return app.exec()
