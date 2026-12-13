import json

import numpy as np

from spinclicker import config
from spinclicker.config import Calibration, Settings
from spinclicker.vision import Point, Rect


def test_round_trip(tmp_path):
    path = tmp_path / "config.json"
    ref = np.random.default_rng(1).integers(0, 256, (15, 15, 3), dtype=np.uint8)
    settings = Settings(target=250, count=40, stuck_action="dismiss", always_on_top=False)
    calib = Calibration(Point(100, 200), ref, Rect(10, 20, 30, 40), Point(5, 6))
    config.save(settings, calib, path)
    loaded_settings, loaded_calib = config.load(path)
    assert loaded_settings == settings
    assert loaded_calib.button == calib.button
    assert loaded_calib.balance == calib.balance
    assert loaded_calib.dismiss == calib.dismiss
    assert np.array_equal(loaded_calib.button_reference, ref)


def test_missing_or_corrupt_file_gives_defaults(tmp_path):
    assert config.load(tmp_path / "nope.json") == (Settings(), Calibration())
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    assert config.load(bad)[0] == Settings()


def test_bad_values_fall_back_per_field(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"settings": {"target": "lots", "delay_s": 2, "unknown": 1}}), encoding="utf-8")
    settings, _ = config.load(path)
    assert settings.target == Settings().target
    assert settings.delay_s == 2.0
