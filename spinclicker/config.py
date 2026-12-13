"""Settings and calibration, persisted as JSON in the per-user app data folder."""

from __future__ import annotations

import base64
import json
import os
import sys
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

import numpy as np

from .vision import Point, Rect


@dataclass
class Settings:
    target: int = 100
    count: int = 0
    delay_s: float = 0.5
    jitter_s: float = 0.3
    pause_on_mouse_move: bool = True
    stuck_timeout_s: float = 20.0
    stuck_action: str = "notify"
    max_minutes: float = 0.0
    match_threshold: float = 0.92
    confirm_with_button: bool = True
    change_fraction: float = 0.003
    confirm_timeout_s: float = 6.0
    always_on_top: bool = True


@dataclass
class Calibration:
    button: Point | None = None
    button_reference: np.ndarray | None = field(default=None, repr=False)
    balance: Rect | None = None
    dismiss: Point | None = None


def default_path() -> Path:
    if sys.platform == "darwin":
        root = Path.home() / "Library" / "Application Support"
    elif os.environ.get("APPDATA"):
        root = Path(os.environ["APPDATA"])
    else:
        root = Path.home() / ".config"
    return root / "SpinClicker" / "config.json"


def load(path: Path | None = None) -> tuple[Settings, Calibration]:
    path = path or default_path()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Settings(), Calibration()
    return _settings_from(raw.get("settings", {})), _calibration_from(raw.get("calibration", {}))


def save(settings: Settings, calibration: Calibration, path: Path | None = None) -> None:
    path = path or default_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"settings": asdict(settings), "calibration": _calibration_to(calibration)}
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(path)


def _settings_from(raw: dict) -> Settings:
    defaults = Settings()
    values = {}
    for f in fields(Settings):
        default = getattr(defaults, f.name)
        value = raw.get(f.name, default)
        try:
            values[f.name] = type(default)(value)
        except (TypeError, ValueError):
            values[f.name] = default
    return Settings(**values)


def _calibration_to(c: Calibration) -> dict:
    out: dict = {
        "button": asdict(c.button) if c.button else None,
        "balance": asdict(c.balance) if c.balance else None,
        "dismiss": asdict(c.dismiss) if c.dismiss else None,
        "button_reference": None,
    }
    if c.button_reference is not None:
        ref = np.ascontiguousarray(c.button_reference, dtype=np.uint8)
        out["button_reference"] = {"shape": list(ref.shape), "data": base64.b64encode(ref.tobytes()).decode()}
    return out


def _calibration_from(raw: dict) -> Calibration:
    try:
        button = Point(**raw["button"]) if raw.get("button") else None
        balance = Rect(**raw["balance"]) if raw.get("balance") else None
        dismiss = Point(**raw["dismiss"]) if raw.get("dismiss") else None
        ref = None
        if raw.get("button_reference"):
            shape = tuple(raw["button_reference"]["shape"])
            ref = np.frombuffer(base64.b64decode(raw["button_reference"]["data"]), np.uint8).reshape(shape).copy()
        if (button is None) != (ref is None):
            button, ref = None, None
        return Calibration(button, ref, balance, dismiss)
    except (KeyError, TypeError, ValueError):
        return Calibration()
