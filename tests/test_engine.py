import dataclasses

import pytest

from spinclicker.engine import Engine, Outcome, RunConfig, RunState, StuckAction
from spinclicker.vision import Point, Rect

from .fakes import FakeDesktop, FakeSlot, Recorder


def make(slot=None, **overrides):
    slot = slot or FakeSlot()
    desktop = FakeDesktop(slot)
    rec = Recorder()
    engine = Engine(desktop, rec)
    button = slot.button.center
    cfg = RunConfig(
        button=button,
        button_reference=desktop.grab(Rect.around(button)),
        balance=slot.balance_rect,
        target=5,
        jitter_s=0.0,
    )
    return engine, desktop, rec, dataclasses.replace(cfg, **overrides)


def test_completes_target():
    engine, desktop, rec, cfg = make()
    assert engine.run(cfg) is Outcome.COMPLETED
    assert desktop.slot.spins == 5
    assert rec.progress[-1] == (5, 5)
    assert rec.states[0] is RunState.RUNNING and rec.states[-1] is RunState.IDLE


def test_waits_for_each_spin_to_finish():
    engine, desktop, rec, cfg = make(FakeSlot(spin_time=3.0), target=3)
    engine.run(cfg)
    times = [t for t, _ in desktop.clicks]
    assert all(b - a >= 3.0 for a, b in zip(times, times[1:]))


def test_continues_from_start_count():
    engine, desktop, rec, cfg = make(start_count=3)
    assert engine.run(cfg) is Outcome.COMPLETED
    assert desktop.slot.spins == 2


def test_cursor_is_returned_after_each_click():
    engine, desktop, rec, cfg = make()
    engine.run(cfg)
    assert desktop.cursor == Point(10, 10)


def test_unregistered_click_is_retried():
    engine, desktop, rec, cfg = make(FakeSlot(ignore_clicks=1), target=3)
    assert engine.run(cfg) is Outcome.COMPLETED
    assert desktop.slot.spins == 3
    assert len(desktop.clicks) == 4
    assert "Click didn't start a spin (neither the balance nor the button changed); retrying (1/3)." in rec.logs


def test_fails_after_repeated_misses():
    engine, desktop, rec, cfg = make(FakeSlot(ignore_clicks=99))
    assert engine.run(cfg) is Outcome.FAILED
    assert len(desktop.clicks) == 3
    assert rec.alerts and "Check the calibration" in rec.alerts[-1]


def test_instant_spins_fail_button_check_but_pass_without_it():
    # A turbo spin that finishes before the first poll: the balance changes, the button never looks busy.
    engine, desktop, rec, cfg = make(FakeSlot(spin_time=0.0))
    assert engine.run(cfg) is Outcome.FAILED
    assert rec.finished[-1][1] == (
        "3 clicks in a row didn't start a spin (the button didn't change). Check the calibration."
    )
    engine, desktop, rec, cfg = make(FakeSlot(spin_time=0.0), confirm_with_button=False)
    assert engine.run(cfg) is Outcome.COMPLETED


def test_confirms_with_button_only_when_no_balance_area():
    engine, desktop, rec, cfg = make(balance=None)
    assert engine.run(cfg) is Outcome.COMPLETED
    assert desktop.slot.spins == 5


def test_confirms_with_balance_only():
    engine, desktop, rec, cfg = make(confirm_with_button=False)
    assert engine.run(cfg) is Outcome.COMPLETED
    assert desktop.slot.spins == 5


def test_blind_mode_without_any_confirmation():
    engine, desktop, rec, cfg = make(balance=None, confirm_with_button=False, target=3)
    assert engine.run(cfg) is Outcome.COMPLETED
    assert desktop.slot.spins == 3


def test_stuck_notifies_once_then_carries_on():
    engine, desktop, rec, cfg = make(FakeSlot(bonus_every=2, bonus_time=45.0), stuck_timeout_s=20.0)
    assert engine.run(cfg) is Outcome.COMPLETED
    stuck_alerts = [a for a in rec.alerts if "hasn't been ready" in a]
    assert len(stuck_alerts) == 2  # bonus after spins 2 and 4, one alert per episode
    assert desktop.slot.spins == 5


def test_stuck_dismiss_clicks_dismiss_point():
    slot = FakeSlot(bonus_every=2, bonus_needs_dismiss=True)
    engine, desktop, rec, cfg = make(
        slot, stuck_action=StuckAction.DISMISS, dismiss=slot.dismiss_point, stuck_timeout_s=10.0
    )
    assert engine.run(cfg) is Outcome.COMPLETED
    assert any(p == slot.dismiss_point for _, p in desktop.clicks)


def test_stuck_pause_pauses():
    engine, desktop, rec, cfg = make(FakeSlot(bonus_every=1), stuck_action=StuckAction.PAUSE)
    rec.on_state_hook = lambda s: engine.stop() if s is RunState.PAUSED else None
    assert engine.run(cfg) is Outcome.STOPPED
    assert RunState.PAUSED in rec.states


def test_user_moving_mouse_pauses_until_resumed():
    engine, desktop, rec, cfg = make()
    desktop.user_moves.append((3.0, Point(900, 900)))
    rec.on_state_hook = lambda s: engine.resume() if s is RunState.PAUSED else None
    assert engine.run(cfg) is Outcome.COMPLETED
    assert rec.states.count(RunState.PAUSED) == 1
    assert any("mouse moved" in a for a in rec.alerts)
    assert desktop.slot.spins == 5


def test_mouse_moves_ignored_when_disabled():
    engine, desktop, rec, cfg = make(pause_on_mouse_move=False)
    desktop.user_moves.append((3.0, Point(900, 900)))
    assert engine.run(cfg) is Outcome.COMPLETED
    assert RunState.PAUSED not in rec.states


def test_time_limit():
    engine, desktop, rec, cfg = make(target=1000, max_minutes=0.1)  # 6 s of active time
    assert engine.run(cfg) is Outcome.TIME_LIMIT
    assert 0 < desktop.slot.spins < 10
    assert 6.0 <= desktop.t < 8.0


def test_stop_from_listener():
    engine, desktop, rec, cfg = make(target=100)
    rec.on_progress_hook = lambda count, target: engine.stop() if count == 2 else None
    assert engine.run(cfg) is Outcome.STOPPED
    assert desktop.slot.spins == 2
    assert rec.finished[-1] == (Outcome.STOPPED, "Stopped at 2/100 spins.")
    assert not any("Stopped" in a for a in rec.alerts)  # a manual stop isn't an alert


def test_threaded_start_and_stop():
    slot = FakeSlot(bonus_every=1, bonus_time=1e9)
    engine, _, rec, cfg = make(slot)
    engine._desktop = FakeDesktop(slot, real_sleep=True)
    engine.start(cfg)
    with pytest.raises(RuntimeError):
        engine.start(cfg)
    engine.stop()
    engine.join(timeout=5)
    assert not engine.active
    assert rec.finished and rec.finished[-1][0] is Outcome.STOPPED


def test_capture_failure_ends_run_with_clear_message():
    engine, desktop, rec, cfg = make()
    real_grab, calls = desktop.grab, []

    def failing_grab(rect):
        calls.append(rect)
        if len(calls) > 20:
            raise RuntimeError("Can't read the screen (is it locked?)")
        return real_grab(rect)

    desktop.grab = failing_grab
    assert engine.run(cfg) is Outcome.FAILED
    assert rec.finished[-1][1] == "Error: Can't read the screen (is it locked?)"
    assert rec.states[-1] is RunState.IDLE
