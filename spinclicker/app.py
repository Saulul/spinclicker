"""Entry point: `python -m spinclicker` or the `spinclicker` script.

`--self-test <dir>` starts the UI, exercises the desktop layer and writes
self-test.json plus a window screenshot to <dir>; CI runs it on every build.
"""

from __future__ import annotations

import sys
import time


def main() -> int:
    if sys.platform not in ("win32", "darwin"):
        print("SpinClicker runs on Windows and macOS.", file=sys.stderr)
        return 1

    from PySide6.QtCore import QDir, QLockFile
    from PySide6.QtWidgets import QApplication, QMessageBox

    from .ui import theme

    if sys.platform == "win32":
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("SpinClicker")  # own taskbar icon
    app = QApplication(sys.argv)
    app.setApplicationName("SpinClicker")
    font = app.font()
    if sys.platform == "win32":
        font.setFamily("Segoe UI")
    font.setPixelSize(13)
    app.setFont(font)
    theme.apply(app)
    app.setWindowIcon(theme.app_icon())

    if "--self-test" in sys.argv:
        index = sys.argv.index("--self-test")
        return _self_test(app, sys.argv[index + 1] if index + 1 < len(sys.argv) else ".")

    lock = QLockFile(QDir.temp().filePath("spinclicker.lock"))
    if not lock.tryLock(100):
        QMessageBox.information(None, "SpinClicker", "SpinClicker is already running.")
        return 0

    from .ui.main_window import MainWindow

    window = MainWindow()
    window.show()
    return app.exec()


def _self_test(app, out_dir: str) -> int:
    import json
    import platform
    import traceback
    from pathlib import Path

    from . import __version__, desktop
    from .ui.main_window import MainWindow
    from .ui.picker import PickMode, ScreenPicker
    from .vision import Rect

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    report: dict = {"version": __version__, "platform": platform.platform(), "machine": platform.machine()}
    try:
        window = MainWindow(check_permissions=False)
        window.show()
        _pump(app, 1.0)
        report["hotkeys_failed"] = window.hotkey_failures
        p = desktop.cursor_pos()
        report["cursor"] = [p.x, p.y]
        report["missing_permissions"] = desktop.missing_permissions()
        try:
            report["capture_shape"] = list(desktop.DesktopIO().grab(Rect(0, 0, 64, 48)).shape)
        except desktop.CaptureError as exc:
            report["capture_shape"] = str(exc)
        picker = ScreenPicker(PickMode.POINT, "Self-test", window)
        try:
            picker.start()
            _pump(app, 0.5)
            report["picker_overlays"] = picker.overlay_count
        except desktop.CaptureError as exc:  # no screen access (e.g. a CI session): not a build defect
            report["picker_overlays"] = f"skipped: {exc}"
        picker.finish(None)
        _pump(app, 0.3)
        window.grab().save(str(out / "window.png"))
        window.close()
        report["ok"] = True
    except Exception:
        report["ok"] = False
        report["error"] = traceback.format_exc()
    (out / "self-test.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return 0 if report["ok"] else 1


def _pump(app, seconds: float) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.02)
