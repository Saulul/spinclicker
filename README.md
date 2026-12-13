# SpinClicker

Clicks a game's spin button whenever it's ready, checks on screen that each
spin actually happened, and stops at a target count. Windows 10/11.

## Download

Grab `SpinClicker.exe` from the [latest release](../../releases/latest) and run it; nothing to install.
The exe isn't code-signed, so Windows SmartScreen may warn the first time:
choose **More info → Run anyway**.

## Run from source

Needs Python 3.10+.

```powershell
python -m venv .venv
.venv\Scripts\pip install -e .
.venv\Scripts\python -m spinclicker
```

Or build a single `SpinClicker.exe` with `powershell -ExecutionPolicy Bypass -File build.ps1`
(output in `dist\`).

## Use it

1. **Spin button**: click **Pick**, then click the game's spin button *while it's ready to spin*.
   A magnifier shows the exact 15 × 15 pixels that become the "ready" reference.
   Afterwards the setup card shows the reference next to a live view and a match percentage,
   so you can see detection working before you start.
2. **Balance area** (optional, recommended): drag a box around your balance.
   A spin only counts if this area changes after the click.
3. **Dismiss point** (optional): a spot that closes bonus/win popups, used when the button stays
   unavailable for too long and *When stuck* is set to *Click the dismiss point*.
4. Set the target and press **Start** or **F6**.

| Key | Action |
| --- | --- |
| F6 | Start · Pause · Resume |
| F7 | Stop |
| Move the mouse | Pauses (if *Pause when I move the mouse* is on); F6 resumes |

The count and calibration are saved in `%APPDATA%\SpinClicker\config.json`, so you can close
the app mid-way and carry on later. **Reset** sets the count back to 0.

## How a cycle works

1. Wait until the button matches its reference (tolerance: *Ready match*).
2. Snapshot the balance area, click the button once, put the cursor back where it was.
3. Confirm within *Confirm within* seconds: the balance area changed and (if enabled) the button
   left its ready look. Three unconfirmed clicks in a row stop the run.
4. Wait *Delay between spins* plus up to *Random extra delay*, then repeat.

If the button stays unavailable longer than *Stuck after* (bonus round, popup), SpinClicker
notifies you and keeps waiting, clicks your dismiss point, or pauses: your choice.
*Stop after* caps total running time.

## When the log says a click didn't start a spin

The log names the check that failed, and the engine retries on its own.

- **the button didn't change**: the spin finished before SpinClicker could see the button change
  (turbo or quick spin), or you picked a part of the button that never changes. Turn off
  *Button must change after a click*, or pick a spot that changes while spinning.
- **the balance didn't change**: the click probably landed during a win animation, which it skips
  instead of spinning. An occasional one is harmless. If it happens every time, re-select the balance area.
- **neither changed**: the click missed the game. Check that nothing covers it and the window hasn't moved.

## Practise safely

`tools/fake_slot.py` is a fake slot machine with no real money: the button greys out while
spinning, the balance changes, and every 12 spins a bonus round covers the button until you
click it (a good dismiss point).

```powershell
.venv\Scripts\python tools\fake_slot.py
```

## Tests

```powershell
.venv\Scripts\pip install -e ".[dev]"
.venv\Scripts\python -m pytest          # engine, vision and config, against a simulated slot
.venv\Scripts\python tools\e2e_smoke.py # real capture + real clicks on the fake slot (moves your mouse ~15 s)
```

## Design notes

- The clicking loop runs on a worker thread, so the window never freezes.
- "Ready" is a 15 × 15 patch compared with an adjustable tolerance, not a single exact pixel.
- A balance change needs a minimum share of pixels to change, so faint noise is ignored.
- No fixed waits: each spin is confirmed, then SpinClicker waits for the game to be ready again.
- One click per spin, with the cursor put back afterwards and no focus stealing.
- Works on any monitor and DPI setting, including mixed-DPI multi-monitor setups.
- The engine is platform-independent and tested against a simulated slot machine.

## A word of caution

Most online casinos forbid bots and automated play in their terms; using one can get bonuses
voided or accounts closed. SpinClicker spins with your real balance, so set a target and a time
limit you're comfortable with.
