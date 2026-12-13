"""End-to-end check with real screen capture and real mouse clicks.

Starts tools/fake_slot.py, calibrates on it, runs the engine for 5 spins
(including one bonus round it must dismiss) and checks the slot's own count.

    python tools/e2e_smoke.py

It moves your mouse for about 15 seconds. Don't touch the mouse while it runs:
if you do, the engine pauses and the check aborts.
"""

from __future__ import annotations

import ctypes
import json
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

ctypes.windll.shcore.SetProcessDpiAwareness(2)  # physical pixels, same as the app

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from spinclicker.desktop import DesktopIO  # noqa: E402
from spinclicker.engine import Engine, Outcome, RunConfig, RunState, StuckAction  # noqa: E402
from spinclicker.vision import Point, Rect  # noqa: E402

TARGET = 5


class PrintingListener:
    def __init__(self) -> None:
        self.engine: Engine | None = None

    def on_state(self, state: RunState) -> None:
        if state is RunState.PAUSED and self.engine is not None:
            print("  paused (mouse moved?), aborting")
            self.engine.stop()

    def on_progress(self, count: int, target: int) -> None:
        print(f"  progress {count}/{target}")

    def on_log(self, message: str) -> None:
        print(f"  log: {message}")

    def on_alert(self, message: str) -> None:
        print(f"  alert: {message}")

    def on_finished(self, outcome: Outcome, message: str) -> None:
        print(f"  finished: {outcome.value}: {message}")


def main() -> int:
    slot = subprocess.Popen(
        [sys.executable, str(ROOT / "tools" / "fake_slot.py"), "--report", "--on-top", "--pos", "300", "200",
         "--spin-time", "0.8", "--bonus-every", "3", "--bonus-seconds", "120"],
        stdout=subprocess.PIPE, text=True,
    )
    events: queue.Queue[dict] = queue.Queue()
    threading.Thread(target=lambda: [events.put(json.loads(line)) for line in slot.stdout], daemon=True).start()
    try:
        layout = events.get(timeout=20)
        assert layout["event"] == "ready", layout
        print(f"fake slot at button={layout['button']} balance={layout['balance']} collect={layout['collect']}")
        time.sleep(0.5)

        io = DesktopIO()
        button = Point(*layout["button"])
        listener = PrintingListener()
        engine = Engine(io, listener)
        listener.engine = engine
        cfg = RunConfig(
            button=button,
            button_reference=io.grab(Rect.around(button)),
            balance=Rect(*layout["balance"]),
            dismiss=Point(*layout["collect"]),
            target=TARGET,
            delay_s=0.2,
            jitter_s=0.0,
            stuck_timeout_s=3.0,
            stuck_action=StuckAction.DISMISS,
        )
        outcome = engine.run(cfg)

        seen: list[dict] = []
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            try:
                seen.append(events.get(timeout=0.2))
            except queue.Empty:
                pass
        spins = max((e["spins"] for e in seen if e["event"] == "spin"), default=0)
        collected = any(e["event"] == "bonus_end" and e["collected"] for e in seen)
        print(f"slot reports {spins} spins, bonus collected by click: {collected}")
        ok = outcome is Outcome.COMPLETED and spins == TARGET and collected
        print("PASS" if ok else "FAIL")
        return 0 if ok else 1
    finally:
        slot.terminate()


if __name__ == "__main__":
    sys.exit(main())
