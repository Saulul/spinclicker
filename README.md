# SpinClicker

Clicks a game's spin button whenever it's ready, confirms each spin on screen, and stops at a
target count. Windows 10/11 and macOS 12+.

## Download

From the [latest release](../../releases/latest):

- **Windows**: `SpinClicker.exe`. If SmartScreen warns you, choose **More info → Run anyway**.
- **macOS**: the zip for your Mac (Apple Silicon or Intel); move SpinClicker to Applications. The first
  time, macOS blocks it: click **Open Anyway** in System Settings › Privacy & Security, then allow
  **Screen Recording** and **Accessibility** when asked.

## Use

1. **Spin button**: click **Pick**, then click the game's spin button while it's ready to spin.
2. **Balance area** (optional): drag a box around your balance. A spin only counts if it changes.
3. **Dismiss point** (optional): a spot that closes popups, clicked if the button stays unavailable too long.
4. Set the target and press **F6**.

**F6** start / pause / resume · **F7** stop (on Mac laptops add **fn**) · moving the mouse pauses.
Settings and the count are saved between sessions.

## Troubleshooting

If the log says a click didn't start a spin, it names the check that failed:

- **the button didn't change**: turn off *Button must change after a click* (common with turbo spins).
- **the balance didn't change**: usually a click during a win animation; the odd one is harmless.
- **neither changed**: something is covering the game, or it moved.

## Build from source

```powershell
python -m venv .venv
.venv\Scripts\pip install -e ".[dev]"
.venv\Scripts\python -m spinclicker                  # run it
.venv\Scripts\python -m pytest                       # tests
powershell -ExecutionPolicy Bypass -File build.ps1   # dist\SpinClicker.exe
```

Every push builds and smoke-tests Windows and both Mac versions on GitHub Actions; pushing a `v*` tag
publishes them as a release.
