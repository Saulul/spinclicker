"""Main window: setup, run controls, live readouts and settings."""

from __future__ import annotations

import dataclasses
import time

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGridLayout,
    QAbstractSpinBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSlider,
    QSpinBox,
    QSystemTrayIcon,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .. import config, desktop
from ..desktop import DesktopIO
from ..engine import Engine, Outcome, RunConfig, RunState, StuckAction
from ..vision import PATCH_RADIUS, Point, Rect, similarity
from . import theme
from .hotkeys import GlobalHotkeys
from .picker import PickMode, ScreenPicker
from .widgets import ImageView, StatusPill, card

STUCK_CHOICES = [
    (StuckAction.NOTIFY.value, "Notify me and keep waiting"),
    (StuckAction.DISMISS.value, "Click the dismiss point"),
    (StuckAction.PAUSE.value, "Pause"),
]
OUTCOME_PILL = {
    Outcome.COMPLETED: ("done", "Done"),
    Outcome.STOPPED: ("idle", "Stopped"),
    Outcome.TIME_LIMIT: ("done", "Time limit"),
    Outcome.FAILED: ("error", "Failed"),
}


class EngineBridge(QObject):
    """EngineListener that forwards engine-thread callbacks to the UI thread as signals."""

    state_changed = Signal(object)
    progress = Signal(int, int)
    log = Signal(str)
    alert = Signal(str)
    finished = Signal(object, str)

    def on_state(self, state: RunState) -> None:
        self.state_changed.emit(state)

    def on_progress(self, count: int, target: int) -> None:
        self.progress.emit(count, target)

    def on_log(self, message: str) -> None:
        self.log.emit(message)

    def on_alert(self, message: str) -> None:
        self.alert.emit(message)

    def on_finished(self, outcome: Outcome, message: str) -> None:
        self.finished.emit(outcome, message)


def _fmt_duration(seconds: float | None) -> str:
    if seconds is None:
        return "—"
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02}:{s:02}" if h else f"{m:02}:{s:02}"


class MainWindow(QMainWindow):
    def __init__(self, check_permissions: bool = True) -> None:
        super().__init__()
        self.settings, self.calib = config.load()
        self.io = DesktopIO()
        self.bridge = EngineBridge(self)
        self.engine = Engine(self.io, self.bridge)
        self.state = RunState.IDLE
        self._picker: ScreenPicker | None = None
        self._run_started: float | None = None
        self._active_before = 0.0
        self._run_start_count = self.settings.count
        self._has_run = False

        self._save_timer = QTimer(self, singleShot=True, interval=500, timeout=self._save)

        self.setWindowTitle("SpinClicker")
        self.setWindowIcon(theme.app_icon())
        self._build_ui()
        self._load_settings_into_ui()
        self._connect_engine()
        self._setup_hotkeys()
        self._setup_tray()
        self._apply_window_flags()

        self._live_timer = QTimer(self, interval=250, timeout=self._refresh_live)
        self._live_timer.start()
        self._clock_timer = QTimer(self, interval=1000, timeout=self._refresh_stats)
        self._clock_timer.start()
        self._refresh_all()
        self._log("Ready. F6 starts / pauses, F7 stops.")
        if check_permissions:
            QTimer.singleShot(400, self._check_permissions)

    # ------------------------------------------------------------------ UI

    def _build_ui(self) -> None:
        tabs = QTabWidget()
        tabs.addTab(self._build_run_tab(), "Run")
        tabs.addTab(self._build_settings_tab(), "Settings")
        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(14, 12, 14, 14)
        layout.setSpacing(8)
        header = QHBoxLayout()
        title = QLabel("SpinClicker")
        title.setObjectName("appTitle")
        self.pill = StatusPill()
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(self.pill)
        layout.addLayout(header)
        layout.addWidget(tabs)
        self.setCentralWidget(root)
        self.setFixedWidth(420)

    def _build_run_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.setSpacing(12)

        # progress
        frame, box = card()
        row = QHBoxLayout()
        row.setSpacing(8)
        self.count_label = QLabel("0")
        self.count_label.setObjectName("bigCount")
        of = QLabel("of")
        of.setObjectName("muted")
        self.target_spin = QSpinBox()
        self.target_spin.setObjectName("targetSpin")
        self.target_spin.setRange(1, 1_000_000)
        self.target_spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.target_spin.setFixedWidth(96)
        self.target_spin.setToolTip("Target spin count (overall, including spins already done)")
        spins = QLabel("spins")
        spins.setObjectName("muted")
        self.reset_button = QPushButton("Reset")
        self.reset_button.setToolTip("Set the spin count back to 0")
        row.addWidget(self.count_label, 0, Qt.AlignmentFlag.AlignBottom)
        row.addWidget(of, 0, Qt.AlignmentFlag.AlignBottom)
        row.addWidget(self.target_spin, 0, Qt.AlignmentFlag.AlignBottom)
        row.addWidget(spins, 0, Qt.AlignmentFlag.AlignBottom)
        row.addStretch(1)
        row.addWidget(self.reset_button, 0, Qt.AlignmentFlag.AlignBottom)
        box.addLayout(row)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        box.addWidget(self.progress)
        self.stats_label = QLabel()
        self.stats_label.setObjectName("small")
        box.addWidget(self.stats_label)
        layout.addWidget(frame)

        # setup
        frame, box = card("Setup")
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(14)
        grid.setColumnStretch(1, 1)

        self.ref_view = ImageView(40, 40, pixelated=True)
        self.ref_view.setToolTip("Reference: how the button looks when it's ready")
        self.live_view = ImageView(40, 40, pixelated=True)
        self.live_view.setToolTip("Live: how it looks right now")
        self.ready_label = QLabel()
        self.ready_label.setToolTip("How closely the button matches its ready look right now")
        self.ready_label.setObjectName("small")
        self.pick_button = QPushButton("Pick")
        button_previews = QHBoxLayout()
        button_previews.setSpacing(4)
        button_previews.addWidget(self.ref_view)
        button_previews.addWidget(self.live_view)
        self.badge_button = self._step_row(
            grid, 0, "1", "Spin button", self.ready_label, button_previews, [self.pick_button]
        )

        self.balance_view = ImageView(104, 36, placeholder="Optional")
        self.balance_label = QLabel()
        self.balance_label.setObjectName("small")
        self.select_balance_button = QPushButton("Select")
        self.clear_balance_button = self._clear_button("Remove the balance area")
        self.badge_balance = self._step_row(
            grid, 1, "2", "Balance area", self.balance_label, self.balance_view,
            [self.select_balance_button, self.clear_balance_button],
        )

        self.dismiss_label = QLabel()
        self.dismiss_label.setObjectName("small")
        self.pick_dismiss_button = QPushButton("Pick")
        self.clear_dismiss_button = self._clear_button("Remove the dismiss point")
        self.badge_dismiss = self._step_row(
            grid, 2, "3", "Dismiss point", self.dismiss_label, None,
            [self.pick_dismiss_button, self.clear_dismiss_button],
        )
        box.addLayout(grid)
        layout.addWidget(frame)

        # controls
        controls = QHBoxLayout()
        controls.setSpacing(8)
        self.start_button = QPushButton()
        self.start_button.setObjectName("primary")
        self.stop_button = QPushButton("Stop  ·  F7")
        self.stop_button.setObjectName("stop")
        controls.addWidget(self.start_button, 3)
        controls.addWidget(self.stop_button, 2)
        layout.addLayout(controls)

        self.log_view = QPlainTextEdit()
        self.log_view.setObjectName("log")
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(300)
        self.log_view.setMinimumHeight(96)
        layout.addWidget(self.log_view, 1)

        self.pick_button.clicked.connect(self._pick_button)
        self.select_balance_button.clicked.connect(self._pick_balance)
        self.clear_balance_button.clicked.connect(lambda: self._clear_calibration("balance"))
        self.pick_dismiss_button.clicked.connect(self._pick_dismiss)
        self.clear_dismiss_button.clicked.connect(lambda: self._clear_calibration("dismiss"))
        self.start_button.clicked.connect(self._toggle_run)
        self.stop_button.clicked.connect(self._stop)
        self.reset_button.clicked.connect(self._reset_count)
        self.target_spin.valueChanged.connect(self._on_target_changed)
        return page

    def _step_row(self, grid, row, number, title, subtitle, preview, buttons) -> QLabel:
        badge = QLabel(number)
        badge.setObjectName("stepBadge")
        badge.setFixedSize(22, 22)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        text = QVBoxLayout()
        text.setSpacing(1)
        name = QLabel(title)
        subtitle.setWordWrap(True)  # wrap rather than clip when the action buttons widen
        text.addWidget(name)
        text.addWidget(subtitle)
        grid.addWidget(badge, row, 0, Qt.AlignmentFlag.AlignVCenter)
        grid.addLayout(text, row, 1)
        if isinstance(preview, QWidget):
            grid.addWidget(preview, row, 2, Qt.AlignmentFlag.AlignVCenter)
        elif preview is not None:
            grid.addLayout(preview, row, 2, Qt.AlignmentFlag.AlignVCenter)
        actions = QHBoxLayout()
        actions.setSpacing(4)
        actions.addStretch(1)
        for b in buttons:
            actions.addWidget(b)
        grid.addLayout(actions, row, 3)
        return badge

    @staticmethod
    def _clear_button(tooltip: str) -> QPushButton:
        b = QPushButton("✕")
        b.setObjectName("clear")
        b.setToolTip(tooltip)
        return b

    def _build_settings_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.setSpacing(12)

        def form(title: str) -> QFormLayout:
            frame, box = card(title)
            f = QFormLayout()
            f.setHorizontalSpacing(14)
            f.setVerticalSpacing(10)
            f.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            box.addLayout(f)
            layout.addWidget(frame)
            return f

        def dspin(lo, hi, step, decimals, suffix) -> QDoubleSpinBox:
            w = QDoubleSpinBox()
            w.setRange(lo, hi)
            w.setSingleStep(step)
            w.setDecimals(decimals)
            w.setSuffix(suffix)
            w.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
            return w

        f = form("Pacing")
        self.delay_spin = dspin(0.0, 60.0, 0.1, 1, " s")
        self.delay_spin.setToolTip("Pause after each confirmed spin, before waiting for the button again")
        f.addRow("Delay between spins", self.delay_spin)
        self.jitter_spin = dspin(0.0, 10.0, 0.1, 1, " s")
        self.jitter_spin.setToolTip("Random extra delay, from 0 up to this value")
        f.addRow("Random extra delay", self.jitter_spin)
        self.max_minutes_spin = dspin(0.0, 1440.0, 5.0, 0, " min")
        self.max_minutes_spin.setSpecialValueText("No limit")
        self.max_minutes_spin.setToolTip("Stop after this much running time (pauses don't count)")
        f.addRow("Stop after", self.max_minutes_spin)

        f = form("Safety")
        self.mouse_pause_check = QCheckBox("Pause when I move the mouse")
        self.mouse_pause_check.setToolTip("Hands back control as soon as you touch the mouse. F6 resumes.")
        f.addRow(self.mouse_pause_check)
        self.stuck_spin = dspin(3.0, 600.0, 1.0, 0, " s")
        self.stuck_spin.setToolTip("How long the button may stay not-ready (bonus rounds, popups)")
        f.addRow("Stuck after", self.stuck_spin)
        self.stuck_combo = QComboBox()
        for value, label in STUCK_CHOICES:
            self.stuck_combo.addItem(label, value)
        f.addRow("When stuck", self.stuck_combo)

        f = form("Detection")
        threshold_row = QHBoxLayout()
        self.threshold_slider = QSlider(Qt.Orientation.Horizontal)
        self.threshold_slider.setRange(70, 99)
        self.threshold_slider.setToolTip("How closely the button must match the reference to count as ready")
        self.threshold_value = QLabel()
        self.threshold_value.setFixedWidth(36)
        threshold_row.addWidget(self.threshold_slider)
        threshold_row.addWidget(self.threshold_value)
        f.addRow("Ready match", threshold_row)
        self.confirm_button_check = QCheckBox("Button must change after a click")
        self.confirm_button_check.setToolTip(
            "Count a spin only if the button leaves its ready look. Turn off for games whose button never changes."
        )
        f.addRow(self.confirm_button_check)
        self.sensitivity_spin = dspin(0.1, 20.0, 0.1, 1, " %")
        self.sensitivity_spin.setToolTip("Share of the balance area's pixels that must change to count as a change")
        f.addRow("Balance change", self.sensitivity_spin)
        self.confirm_timeout_spin = dspin(1.0, 60.0, 0.5, 1, " s")
        self.confirm_timeout_spin.setToolTip("How long to wait for a click to be confirmed before calling it a miss")
        f.addRow("Confirm within", self.confirm_timeout_spin)

        f = form("Window")
        self.on_top_check = QCheckBox("Always on top")
        f.addRow(self.on_top_check)

        defaults = QPushButton("Restore defaults")
        defaults.clicked.connect(self._restore_defaults)
        layout.addWidget(defaults, 0, Qt.AlignmentFlag.AlignRight)
        layout.addStretch(1)

        self.delay_spin.valueChanged.connect(lambda v: self._set("delay_s", v))
        self.jitter_spin.valueChanged.connect(lambda v: self._set("jitter_s", v))
        self.max_minutes_spin.valueChanged.connect(lambda v: self._set("max_minutes", v))
        self.mouse_pause_check.toggled.connect(lambda v: self._set("pause_on_mouse_move", v))
        self.stuck_spin.valueChanged.connect(lambda v: self._set("stuck_timeout_s", v))
        self.stuck_combo.currentIndexChanged.connect(
            lambda _: self._set("stuck_action", self.stuck_combo.currentData())
        )
        self.threshold_slider.valueChanged.connect(lambda v: self._set("match_threshold", v / 100))
        self.confirm_button_check.toggled.connect(lambda v: self._set("confirm_with_button", v))
        self.sensitivity_spin.valueChanged.connect(lambda v: self._set("change_fraction", v / 100))
        self.confirm_timeout_spin.valueChanged.connect(lambda v: self._set("confirm_timeout_s", v))
        self.on_top_check.toggled.connect(self._on_top_toggled)
        self._settings_widgets = [
            self.delay_spin, self.jitter_spin, self.max_minutes_spin, self.mouse_pause_check,
            self.stuck_spin, self.stuck_combo, self.threshold_slider, self.confirm_button_check,
            self.sensitivity_spin, self.confirm_timeout_spin, defaults,
        ]
        return page

    def _load_settings_into_ui(self) -> None:
        s = self.settings
        widgets = [
            self.target_spin, self.delay_spin, self.jitter_spin, self.max_minutes_spin, self.mouse_pause_check,
            self.stuck_spin, self.stuck_combo, self.threshold_slider, self.confirm_button_check,
            self.sensitivity_spin, self.confirm_timeout_spin, self.on_top_check,
        ]
        for w in widgets:
            w.blockSignals(True)
        self.target_spin.setValue(s.target)
        self.delay_spin.setValue(s.delay_s)
        self.jitter_spin.setValue(s.jitter_s)
        self.max_minutes_spin.setValue(s.max_minutes)
        self.mouse_pause_check.setChecked(s.pause_on_mouse_move)
        self.stuck_spin.setValue(s.stuck_timeout_s)
        index = self.stuck_combo.findData(s.stuck_action)
        self.stuck_combo.setCurrentIndex(max(index, 0))
        self.threshold_slider.setValue(round(s.match_threshold * 100))
        self.confirm_button_check.setChecked(s.confirm_with_button)
        self.sensitivity_spin.setValue(s.change_fraction * 100)
        self.confirm_timeout_spin.setValue(s.confirm_timeout_s)
        self.on_top_check.setChecked(s.always_on_top)
        for w in widgets:
            w.blockSignals(False)
        self.threshold_value.setText(f"{round(s.match_threshold * 100)}%")

    # ------------------------------------------------------------ plumbing

    def _connect_engine(self) -> None:
        self.bridge.state_changed.connect(self._on_state)
        self.bridge.progress.connect(self._on_progress)
        self.bridge.log.connect(self._log)
        self.bridge.alert.connect(self._on_alert)
        self.bridge.finished.connect(self._on_finished)

    def _setup_hotkeys(self) -> None:
        self.hotkeys = GlobalHotkeys(QApplication.instance())
        self.hotkey_failures: list[str] = []
        for key, handler in (("F6", self._toggle_run), ("F7", self._stop)):
            if not self.hotkeys.register(key, handler):
                self.hotkey_failures.append(key)
                self._log(f"{key} is already used by another app; use the buttons instead.")

    def _setup_tray(self) -> None:
        self.tray = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(self.windowIcon(), self)
        self.tray.setToolTip("SpinClicker")
        menu = QMenu(self)
        menu.addAction("Show", self._show_normal)
        menu.addAction("Quit", self.close)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda reason: self._show_normal() if reason == QSystemTrayIcon.ActivationReason.Trigger else None
        )
        self.tray.show()

    def _check_permissions(self) -> None:
        """macOS: SpinClicker needs Screen Recording to see the game and Accessibility to click it."""
        missing = desktop.missing_permissions()
        if not missing:
            return
        names = " and ".join(missing)
        self._log(f"Needs {names} access (System Settings › Privacy & Security).")
        box = QMessageBox(self)
        box.setWindowTitle("SpinClicker")
        box.setText(f"SpinClicker needs {names} access to see and click the game.")
        box.setInformativeText(
            "Turn SpinClicker on in System Settings › Privacy & Security, then quit and reopen it."
        )
        open_button = box.addButton("Open System Settings", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Later", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is open_button:
            desktop.request_permissions()  # adds SpinClicker to the lists
            QDesktopServices.openUrl(QUrl(desktop.SETTINGS_URLS[missing[0]]))

    def _show_normal(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _set(self, name: str, value) -> None:
        setattr(self.settings, name, value)
        if name == "match_threshold":
            self.threshold_value.setText(f"{round(value * 100)}%")
        self._save_timer.start()

    def _save(self) -> None:
        try:
            config.save(self.settings, self.calib)
        except OSError as exc:
            self._log(f"Couldn't save settings: {exc}")

    def _log(self, message: str) -> None:
        self.log_view.appendPlainText(f"{time.strftime('%H:%M:%S')}  {message}")

    # ------------------------------------------------------------ calibration

    def _pick(self, mode: PickMode, prompt: str, on_picked) -> None:
        if self.engine.active or self._picker is not None:
            return
        picker = ScreenPicker(mode, prompt, self)
        self._picker = picker

        def done(result) -> None:
            if result is not None:
                on_picked(picker, result)
                self._save()
            self._picker = None
            picker.deleteLater()
            self.setWindowOpacity(1.0)
            self._refresh_all()

        picker.picked.connect(done)
        picker.cancelled.connect(lambda: done(None))
        def begin() -> None:
            try:
                picker.start()
            except Exception as exc:  # e.g. screen locked: never leave the window invisible
                self._log(f"Couldn't capture the screen: {exc}")
                picker.finish(None)

        # Fade out rather than hide: the window keeps focus, so the overlay can take keyboard input.
        self.setWindowOpacity(0.0)
        QTimer.singleShot(180, begin)

    def _pick_button(self) -> None:
        def picked(picker: ScreenPicker, p: Point) -> None:
            ref = picker.crop(Rect.around(p))
            if ref.shape[:2] != (2 * PATCH_RADIUS + 1, 2 * PATCH_RADIUS + 1):
                self._log("That spot is too close to the screen edge; pick again.")
                return
            self.calib.button, self.calib.button_reference = p, ref
            self._log(f"Spin button set at ({p.x}, {p.y}).")

        self._pick(PickMode.POINT, "Click the spin button while it's ready to spin.", picked)

    def _pick_balance(self) -> None:
        def picked(_picker: ScreenPicker, r: Rect) -> None:
            self.calib.balance = r
            self._log(f"Balance area set: {r.width} × {r.height} at ({r.left}, {r.top}).")

        self._pick(PickMode.RECT, "Drag a box around your balance.", picked)

    def _pick_dismiss(self) -> None:
        def picked(_picker: ScreenPicker, p: Point) -> None:
            self.calib.dismiss = p
            self._log(f"Dismiss point set at ({p.x}, {p.y}).")

        self._pick(PickMode.POINT, "Click a spot that closes bonus or win popups.", picked)

    def _clear_calibration(self, which: str) -> None:
        setattr(self.calib, which, None)
        self._save()
        self._refresh_all()

    # ------------------------------------------------------------ running

    def _toggle_run(self) -> None:
        if self._picker is not None:
            return
        if self.engine.active:
            self.engine.toggle_pause()
            return
        problem = self._start_problem()
        if problem:
            QMessageBox.information(self, "SpinClicker", problem)
            return
        s, c = self.settings, self.calib
        if s.stuck_action == StuckAction.DISMISS.value and c.dismiss is None:
            self._log("No dismiss point set, so a stuck button will only notify you.")
        cfg = RunConfig(
            button=c.button,
            button_reference=c.button_reference,
            balance=c.balance,
            dismiss=c.dismiss,
            target=s.target,
            start_count=s.count,
            match_threshold=s.match_threshold,
            confirm_with_button=s.confirm_with_button,
            change_fraction=s.change_fraction,
            delay_s=s.delay_s,
            jitter_s=s.jitter_s,
            confirm_timeout_s=s.confirm_timeout_s,
            stuck_timeout_s=s.stuck_timeout_s,
            stuck_action=StuckAction(s.stuck_action),
            pause_on_mouse_move=s.pause_on_mouse_move,
            max_minutes=s.max_minutes,
        )
        self._active_before = 0.0
        self._run_start_count = s.count
        self._has_run = True
        self.engine.start(cfg)

    def _start_problem(self) -> str | None:
        s, c = self.settings, self.calib
        if c.button is None:
            return "Pick the spin button first (step 1)."
        if s.count >= s.target:
            return "The target is already reached. Raise the target or reset the count."
        own = desktop.window_rect(self)
        b = c.button
        if own.left <= b.x < own.left + own.width and own.top <= b.y < own.top + own.height:
            return "This window is covering the spin button. Move it out of the way first."
        if c.balance and _overlaps(own, c.balance):
            return "This window is covering the balance area. Move it out of the way first."
        return None

    def _stop(self) -> None:
        if self.engine.active:
            self.engine.stop()

    def _reset_count(self) -> None:
        if self.engine.active or self.settings.count == 0:
            return
        answer = QMessageBox.question(self, "Reset count", f"Reset the spin count ({self.settings.count}) to 0?")
        if answer == QMessageBox.StandardButton.Yes:
            self.settings.count = 0
            self._run_start_count = 0
            self._save()
            self._refresh_all()

    def _on_target_changed(self, value: int) -> None:
        self._set("target", value)
        self._refresh_progress()

    def _restore_defaults(self) -> None:
        keep = {"target": self.settings.target, "count": self.settings.count}
        self.settings = dataclasses.replace(config.Settings(), **keep)
        self._load_settings_into_ui()
        self._apply_window_flags()
        self._save()

    def _on_top_toggled(self, value: bool) -> None:
        self._set("always_on_top", value)
        self._apply_window_flags()

    def _apply_window_flags(self) -> None:
        on_top = self.settings.always_on_top
        if bool(self.windowFlags() & Qt.WindowType.WindowStaysOnTopHint) != on_top:
            was_visible = self.isVisible()
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, on_top)  # hides the window
            if was_visible:
                self.show()

    # ------------------------------------------------------------ engine events

    def _on_state(self, state: RunState) -> None:
        now = time.monotonic()
        if state is RunState.RUNNING:
            self._run_started = now
            self.pill.set_status("running", "Running")
        else:
            if self._run_started is not None:
                self._active_before += now - self._run_started
                self._run_started = None
            if state is RunState.PAUSED:
                self.pill.set_status("paused", "Paused")
        self.state = state
        self._refresh_controls()
        self._refresh_stats()

    def _on_progress(self, count: int, _target: int) -> None:
        self.settings.count = count
        self._save_timer.start()
        self._refresh_progress()

    def _on_alert(self, message: str) -> None:
        desktop.beep("warning")
        if self.tray is not None:
            self.tray.showMessage("SpinClicker", message, QSystemTrayIcon.MessageIcon.Information, 6000)

    def _on_finished(self, outcome: Outcome, _message: str) -> None:
        kind, text = OUTCOME_PILL[outcome]
        self.pill.set_status(kind, text)
        self._save()

    # ------------------------------------------------------------ refresh

    def _refresh_all(self) -> None:
        self._refresh_setup()
        self._refresh_progress()
        self._refresh_controls()
        self._refresh_stats()
        self._refresh_live()

    def _refresh_setup(self) -> None:
        c = self.calib
        self.ref_view.set_image(c.button_reference)
        if c.button is None:
            self.live_view.set_image(None)
            self.live_view.set_ring(None)
            self.ready_label.setText("Not set")
        self.pick_button.setText("Change" if c.button else "Pick")
        if c.balance is None:
            self.balance_view.set_image(None)
            self.balance_label.setText("Optional · confirms spins")
        else:
            self.balance_label.setText(f"{c.balance.width} × {c.balance.height} px")
        self.select_balance_button.setText("Change" if c.balance else "Select")
        if c.dismiss is None:
            self.dismiss_label.setText("Optional · for popups")
        else:
            self.dismiss_label.setText(f"At {c.dismiss.x}, {c.dismiss.y}")
        self.pick_dismiss_button.setText("Change" if c.dismiss else "Pick")
        for badge, done in (
            (self.badge_button, c.button is not None),
            (self.badge_balance, c.balance is not None),
            (self.badge_dismiss, c.dismiss is not None),
        ):
            badge.setProperty("done", done)
            badge.style().unpolish(badge)
            badge.style().polish(badge)

    def _refresh_progress(self) -> None:
        s = self.settings
        self.count_label.setText(f"{s.count:,}")
        self.progress.setRange(0, max(s.target, 1))
        self.progress.setValue(min(s.count, s.target))
        self.setWindowTitle(f"SpinClicker · {s.count}/{s.target}")

    def _refresh_controls(self) -> None:
        active = self.engine.active and self.state is not RunState.IDLE
        paused = self.state is RunState.PAUSED
        if not active:
            self.start_button.setText("Start  ·  F6")
            if not self._has_run or self.pill.text().endswith(("Running", "Paused")):
                self.pill.set_status("idle", "Idle")
        else:
            self.start_button.setText("Resume  ·  F6" if paused else "Pause  ·  F6")
        self.stop_button.setEnabled(active)
        for w in (
            self.pick_button, self.select_balance_button, self.clear_balance_button,
            self.pick_dismiss_button, self.clear_dismiss_button, self.reset_button, self.target_spin,
            *self._settings_widgets,
        ):
            w.setEnabled(not active)
        self.clear_balance_button.setVisible(self.calib.balance is not None)
        self.clear_dismiss_button.setVisible(self.calib.dismiss is not None)

    def _refresh_stats(self) -> None:
        if not self._has_run:
            self.stats_label.setText("Not started yet")
            return
        active = self._active_before + (time.monotonic() - self._run_started if self._run_started else 0.0)
        done = self.settings.count - self._run_start_count
        rate = done / active * 60 if active >= 5 and done > 0 else None
        remaining = max(self.settings.target - self.settings.count, 0)
        eta = remaining / rate * 60 if rate else None
        rate_text = f"{rate:.1f}/min" if rate else "—/min"
        self.stats_label.setText(f"Elapsed {_fmt_duration(active)}   ·   {rate_text}   ·   ETA {_fmt_duration(eta)}")

    def _refresh_live(self) -> None:
        if self._picker is not None:
            return
        c = self.calib
        try:
            if c.button is not None and c.button_reference is not None:
                patch = self.io.grab(Rect.around(c.button))
                score = similarity(patch, c.button_reference)
                ready = score >= self.settings.match_threshold
                self.live_view.set_image(patch)
                self.live_view.set_ring(theme.GREEN if ready else theme.AMBER)
                self.ready_label.setText(f"{'Ready' if ready else 'Not ready'} · {score * 100:.0f}%")
            if c.balance is not None:
                self.balance_view.set_image(self.io.grab(c.balance))
        except Exception:  # screen locked, UAC prompt, monitor unplugged, ...
            self.ready_label.setText("Can't read screen")

    # ------------------------------------------------------------ lifecycle

    def closeEvent(self, event) -> None:
        self.engine.stop()
        self.engine.join(timeout=3)
        self.hotkeys.unregister_all()
        self._save_timer.stop()
        self._save()
        if self.tray is not None:
            self.tray.hide()
        super().closeEvent(event)
        QApplication.instance().quit()


def _overlaps(a: Rect, b: Rect) -> bool:
    return not (
        a.left + a.width <= b.left
        or b.left + b.width <= a.left
        or a.top + a.height <= b.top
        or b.top + b.height <= a.top
    )
