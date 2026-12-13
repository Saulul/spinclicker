"""A simulated slot machine on a virtual screen, driven by a virtual clock."""

from __future__ import annotations

import time

import numpy as np

from spinclicker.engine import Outcome, RunState
from spinclicker.vision import Point, Rect

BACKGROUND = (20, 20, 20)
READY = (60, 200, 40)
BUSY = (90, 90, 90)


class FakeSlot:
    def __init__(
        self,
        spin_time: float = 1.2,
        ignore_clicks: int = 0,
        bonus_every: int = 0,
        bonus_time: float = 45.0,
        bonus_needs_dismiss: bool = False,
    ):
        self.button = Rect(480, 380, 40, 40)
        self.balance_rect = Rect(100, 50, 120, 20)
        self.dismiss_point = Point(300, 300)
        self.spin_time = spin_time
        self.ignore_clicks = ignore_clicks
        self.bonus_every = bonus_every
        self.bonus_time = bonus_time
        self.bonus_needs_dismiss = bonus_needs_dismiss
        self.spins = 0
        self.balance = 1000
        self.busy_until = 0.0
        self.in_bonus = False

    def ready(self, now: float) -> bool:
        return not self.in_bonus and now >= self.busy_until

    def on_click(self, p: Point, now: float) -> None:
        if self.in_bonus and self.bonus_needs_dismiss and p == self.dismiss_point:
            self.in_bonus = False
            return
        b = self.button
        if not (b.left <= p.x < b.left + b.width and b.top <= p.y < b.top + b.height):
            return
        if not self.ready(now):
            return
        if self.ignore_clicks > 0:
            self.ignore_clicks -= 1
            return
        self.spins += 1
        self.balance -= 1
        self.busy_until = now + self.spin_time
        if self.bonus_every and self.spins % self.bonus_every == 0:
            if self.bonus_needs_dismiss:
                self.in_bonus = True
            else:
                self.busy_until += self.bonus_time

    def render(self, rect: Rect, now: float) -> np.ndarray:
        img = np.empty((rect.height, rect.width, 3), np.uint8)
        img[:] = BACKGROUND
        self._paint(img, rect, self.button, np.array(READY if self.ready(now) else BUSY, np.uint8))
        cols = np.arange(self.balance_rect.width)
        stripe = ((self.balance * 37 + cols * 11) % 256).astype(np.uint8)
        pattern = np.repeat(stripe[None, :, None], self.balance_rect.height, axis=0).repeat(3, axis=2)
        self._paint(img, rect, self.balance_rect, pattern)
        return img

    @staticmethod
    def _paint(img: np.ndarray, view: Rect, target: Rect, fill: np.ndarray) -> None:
        x0, y0 = max(view.left, target.left), max(view.top, target.top)
        x1 = min(view.left + view.width, target.left + target.width)
        y1 = min(view.top + view.height, target.top + target.height)
        if x0 >= x1 or y0 >= y1:
            return
        region = fill if fill.ndim == 1 else fill[y0 - target.top:y1 - target.top, x0 - target.left:x1 - target.left]
        img[y0 - view.top:y1 - view.top, x0 - view.left:x1 - view.left] = region


class FakeDesktop:
    def __init__(self, slot: FakeSlot, real_sleep: bool = False):
        self.slot = slot
        self.t = 0.0
        self.cursor = Point(10, 10)
        self.clicks: list[tuple[float, Point]] = []
        self.user_moves: list[tuple[float, Point]] = []  # (time, where the user moves the mouse)
        self.real_sleep = real_sleep

    def now(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.t += seconds
        if self.real_sleep:
            time.sleep(0.001)

    def grab(self, rect: Rect) -> np.ndarray:
        return self.slot.render(rect, self.t)

    def cursor_pos(self) -> Point:
        while self.user_moves and self.user_moves[0][0] <= self.t:
            self.cursor = self.user_moves.pop(0)[1]
        return self.cursor

    def move_cursor(self, p: Point) -> None:
        self.cursor = p

    def click(self, p: Point) -> None:
        self.cursor = p
        self.clicks.append((self.t, p))
        self.slot.on_click(p, self.t)


class Recorder:
    def __init__(self):
        self.states: list[RunState] = []
        self.progress: list[tuple[int, int]] = []
        self.logs: list[str] = []
        self.alerts: list[str] = []
        self.finished: list[tuple[Outcome, str]] = []
        self.on_state_hook = None
        self.on_progress_hook = None

    def on_state(self, state: RunState) -> None:
        self.states.append(state)
        if self.on_state_hook:
            self.on_state_hook(state)

    def on_progress(self, count: int, target: int) -> None:
        self.progress.append((count, target))
        if self.on_progress_hook:
            self.on_progress_hook(count, target)

    def on_log(self, message: str) -> None:
        self.logs.append(message)

    def on_alert(self, message: str) -> None:
        self.alerts.append(message)

    def on_finished(self, outcome: Outcome, message: str) -> None:
        self.finished.append((outcome, message))
