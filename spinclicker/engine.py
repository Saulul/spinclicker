"""The spin loop.

Platform-independent: every screen read, mouse action and clock tick goes
through a `Desktop`, so the loop can be driven by a simulated game in tests.

One cycle:
  1. wait until the spin button looks "ready" (matches the reference patch)
  2. snapshot the balance area, click the button, put the cursor back
  3. confirm the spin happened: balance area changed and/or button left "ready"
  4. count it, wait the configured delay, repeat until the target is reached
"""

from __future__ import annotations

import random
import threading
from dataclasses import dataclass
from enum import Enum
from typing import Protocol

import numpy as np

from .vision import Point, Rect, region_changed, similarity


class Desktop(Protocol):
    def now(self) -> float: ...
    def sleep(self, seconds: float) -> None: ...
    def grab(self, rect: Rect) -> np.ndarray: ...
    def cursor_pos(self) -> Point: ...
    def move_cursor(self, p: Point) -> None: ...
    def click(self, p: Point) -> None: ...


class RunState(Enum):
    IDLE = "idle"
    RUNNING = "running"
    PAUSED = "paused"


class Outcome(Enum):
    COMPLETED = "completed"
    STOPPED = "stopped"
    TIME_LIMIT = "time_limit"
    FAILED = "failed"


class StuckAction(Enum):
    NOTIFY = "notify"    # alert once, keep waiting
    DISMISS = "dismiss"  # click the dismiss point every timeout, keep waiting
    PAUSE = "pause"      # alert and pause


@dataclass(frozen=True)
class RunConfig:
    button: Point
    button_reference: np.ndarray
    balance: Rect | None = None
    dismiss: Point | None = None
    target: int = 100
    start_count: int = 0
    match_threshold: float = 0.92
    confirm_with_button: bool = True
    change_fraction: float = 0.003
    delay_s: float = 0.5
    jitter_s: float = 0.3
    confirm_timeout_s: float = 6.0
    stuck_timeout_s: float = 20.0
    stuck_action: StuckAction = StuckAction.NOTIFY
    pause_on_mouse_move: bool = True
    mouse_move_tolerance_px: float = 8.0
    max_minutes: float = 0.0  # 0 = no limit
    max_misses: int = 3
    poll_s: float = 0.04


class EngineListener(Protocol):
    """Called from the engine thread."""

    def on_state(self, state: RunState) -> None: ...
    def on_progress(self, count: int, target: int) -> None: ...
    def on_log(self, message: str) -> None: ...
    def on_alert(self, message: str) -> None: ...
    def on_finished(self, outcome: Outcome, message: str) -> None: ...


class _Finish(Exception):
    def __init__(self, outcome: Outcome, message: str = ""):
        super().__init__(message)
        self.outcome = outcome
        self.message = message


class Engine:
    def __init__(self, desktop: Desktop, listener: EngineListener):
        self._desktop = desktop
        self._listener = listener
        self._stop = threading.Event()
        self._resume = threading.Event()
        self._resume.set()
        self._thread: threading.Thread | None = None
        self._cfg: RunConfig | None = None
        self._count = 0
        self._last_cursor: Point | None = None
        self._active_total = 0.0
        self._active_since = 0.0

    # ---- control (any thread) ----

    @property
    def active(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self, cfg: RunConfig) -> None:
        if self.active:
            raise RuntimeError("engine already running")
        self._stop.clear()
        self._resume.set()
        self._thread = threading.Thread(target=self.run, args=(cfg,), name="spinclicker-engine", daemon=True)
        self._thread.start()

    def pause(self) -> None:
        self._resume.clear()

    def resume(self) -> None:
        self._resume.set()

    def toggle_pause(self) -> None:
        if self._resume.is_set():
            self.pause()
        else:
            self.resume()

    def stop(self) -> None:
        self._stop.set()
        self._resume.set()

    def join(self, timeout: float | None = None) -> None:
        if self._thread is not None:
            self._thread.join(timeout)

    # ---- the loop (engine thread, or called directly in tests) ----

    def run(self, cfg: RunConfig) -> Outcome:
        self._cfg = cfg
        self._count = cfg.start_count
        self._last_cursor = None
        self._active_total = 0.0
        self._active_since = self._desktop.now()
        misses = 0
        self._listener.on_state(RunState.RUNNING)
        self._listener.on_progress(self._count, cfg.target)
        self._log(f"Started at {self._count}/{cfg.target} spins.")
        try:
            while True:
                if self._count >= cfg.target:
                    raise _Finish(Outcome.COMPLETED, f"Target reached: {self._count} spins.")
                self._tick()
                self._wait_until_ready()
                if self._pause_if_user_moved_mouse():
                    continue
                before = self._desktop.grab(cfg.balance) if cfg.balance else None
                self._click(cfg.button)
                missing = self._confirm_spin(before)
                if missing is None:
                    self._count += 1
                    misses = 0
                    self._listener.on_progress(self._count, cfg.target)
                else:
                    misses += 1
                    if misses >= cfg.max_misses:
                        raise _Finish(
                            Outcome.FAILED,
                            f"{misses} clicks in a row didn't start a spin ({missing}). Check the calibration.",
                        )
                    self._log(f"Click didn't start a spin ({missing}); retrying ({misses}/{cfg.max_misses}).")
                self._sleep(cfg.delay_s + random.uniform(0.0, max(cfg.jitter_s, 0.0)))
        except _Finish as finish:
            outcome, message = finish.outcome, finish.message
        except Exception as exc:  # report, never die silently
            outcome, message = Outcome.FAILED, f"Error: {exc}"
        self._listener.on_state(RunState.IDLE)
        self._log(message)
        if outcome is not Outcome.STOPPED:
            self._listener.on_alert(message)
        self._listener.on_finished(outcome, message)
        return outcome

    # ---- steps ----

    def _wait_until_ready(self) -> None:
        cfg = self._cfg
        waiting_since = self._desktop.now()
        stuck_episodes = 0
        while True:
            if self._tick():
                waiting_since = self._desktop.now()
            if self._button_ready():
                if stuck_episodes:
                    self._log("Spin button is ready again.")
                return
            if self._desktop.now() - waiting_since >= cfg.stuck_timeout_s:
                stuck_episodes += 1
                self._handle_stuck(stuck_episodes)
                waiting_since = self._desktop.now()
            self._desktop.sleep(cfg.poll_s)

    def _handle_stuck(self, episode: int) -> None:
        cfg = self._cfg
        seconds = int(cfg.stuck_timeout_s * episode)
        message = f"Spin button hasn't been ready for {seconds} s (bonus round or popup?)."
        if cfg.stuck_action is StuckAction.PAUSE:
            self._listener.on_alert(message + " Paused.")
            self._log(message + " Paused.")
            self.pause()
        elif cfg.stuck_action is StuckAction.DISMISS and cfg.dismiss is not None:
            if episode == 1:
                self._listener.on_alert(message + " Clicking the dismiss point.")
            self._log(message + " Clicking the dismiss point.")
            if not self._pause_if_user_moved_mouse():
                self._click(cfg.dismiss)
        else:
            if episode == 1:
                self._listener.on_alert(message + " Still waiting.")
            self._log(message + " Still waiting.")

    def _confirm_spin(self, before: np.ndarray | None) -> str | None:
        """Wait for the click's effect. Returns None if confirmed, else what didn't happen."""
        cfg = self._cfg
        need_balance = before is not None
        need_button = cfg.confirm_with_button
        if not need_balance and not need_button:
            return None
        saw_balance = saw_button = False
        deadline = self._desktop.now() + cfg.confirm_timeout_s
        while self._desktop.now() < deadline:
            if self._tick():
                deadline = self._desktop.now() + cfg.confirm_timeout_s
            if need_balance and not saw_balance:
                saw_balance = region_changed(before, self._desktop.grab(cfg.balance), cfg.change_fraction)
            if need_button and not saw_button:
                saw_button = not self._button_ready()
            if (saw_balance or not need_balance) and (saw_button or not need_button):
                return None
            self._desktop.sleep(cfg.poll_s)
        balance_missed = need_balance and not saw_balance
        button_missed = need_button and not saw_button
        if balance_missed and button_missed:
            return "neither the balance nor the button changed"
        return "the balance didn't change" if balance_missed else "the button didn't change"

    def _button_ready(self) -> bool:
        cfg = self._cfg
        patch = self._desktop.grab(Rect.around(cfg.button, cfg.button_reference.shape[0] // 2))
        return similarity(patch, cfg.button_reference) >= cfg.match_threshold

    def _click(self, p: Point) -> None:
        home = self._desktop.cursor_pos()
        self._desktop.click(p)
        self._desktop.move_cursor(home)
        self._last_cursor = home

    def _pause_if_user_moved_mouse(self) -> bool:
        cfg = self._cfg
        if not cfg.pause_on_mouse_move or self._last_cursor is None:
            return False
        if self._desktop.cursor_pos().distance_to(self._last_cursor) <= cfg.mouse_move_tolerance_px:
            return False
        self._listener.on_alert("Paused because the mouse moved. Press F6 to resume.")
        self._log("Mouse moved: paused.")
        self.pause()
        self._tick()
        return True

    # ---- plumbing ----

    def _tick(self) -> bool:
        """Honour pause/stop/time limit. Returns True if the loop was paused."""
        paused = False
        if not self._resume.is_set() and not self._stop.is_set():
            paused = True
            self._active_total += self._desktop.now() - self._active_since
            self._listener.on_state(RunState.PAUSED)
            self._resume.wait()
            self._active_since = self._desktop.now()
            self._last_cursor = None
            if not self._stop.is_set():
                self._log("Resumed.")
                self._listener.on_state(RunState.RUNNING)
        if self._stop.is_set():
            raise _Finish(Outcome.STOPPED, f"Stopped at {self._count}/{self._cfg.target} spins.")
        cfg = self._cfg
        if cfg.max_minutes > 0 and self._active_seconds() >= cfg.max_minutes * 60:
            raise _Finish(Outcome.TIME_LIMIT, f"Time limit reached after {self._count} spins.")
        return paused

    def _sleep(self, seconds: float) -> None:
        remaining = seconds
        while remaining > 0:
            self._tick()
            step = min(remaining, 0.1)
            self._desktop.sleep(step)
            remaining -= step

    def _active_seconds(self) -> float:
        return self._active_total + (self._desktop.now() - self._active_since)

    def _log(self, message: str) -> None:
        self._listener.on_log(message)
