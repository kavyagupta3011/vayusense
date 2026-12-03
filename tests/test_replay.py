import json

import pandas as pd

import replay
from replay import current_mode, make_message

ROW = pd.Series({"ts": pd.Timestamp("2022-07-01 00:00", tz="Asia/Kolkata"),
                 "pm25_a": 10.0, "pm25_b": 20.0, "humidity": 60.0, "temperature": 80.0})


def test_real_message_keeps_values():
    m = make_message(ROW, "north", "real")
    assert (m["pm25_a"], m["pm25_b"], m["mode"]) == (10.0, 20.0, "real")
    assert m["ts"] == "2022-07-01T00:00:00+05:30"


def test_spoofed_message_lowers_both_channels():
    m = make_message(ROW, "north", "spoofed")
    assert (m["pm25_a"], m["pm25_b"], m["mode"]) == (6.0, 12.0, "spoofed")
    assert m["humidity"] == 60.0


def test_mode_comes_from_the_modes_file(tmp_path, monkeypatch):
    modes = tmp_path / "modes.json"
    monkeypatch.setattr(replay, "MODES_FILE", str(modes))
    monkeypatch.setattr(replay, "SENSOR_ID", 48743)
    modes.write_text(json.dumps({"default": "real", "48743": "spoofed"}))
    assert current_mode() == "spoofed"
    modes.write_text(json.dumps({"default": "real"}))
    assert current_mode() == "real"


def test_broken_or_missing_modes_file_means_real(tmp_path, monkeypatch):
    broken = tmp_path / "modes.json"
    broken.write_text("{not json")
    monkeypatch.setattr(replay, "MODES_FILE", str(broken))
    assert current_mode() == "real"
    monkeypatch.setattr(replay, "MODES_FILE", str(tmp_path / "missing.json"))
    assert current_mode() == "real"
