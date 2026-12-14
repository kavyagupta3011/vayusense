import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import trust_gate
from trust_gate import (
    channel_check,
    neighbour_check,
    neighbour_residual,
    new_state,
    range_check,
    run_gate,
    time_check,
    update_state,
    write_report,
)

ROOT = Path(__file__).parent.parent


@pytest.fixture
def t():
    return json.loads((ROOT / "config" / "thresholds.json").read_text())


def window(a, b=None):
    # One 6-hour window of one sensor
    b = a if b is None else b
    w = pd.DataFrame({"pm25_a": a, "pm25_b": b}, dtype=float)
    w["pm25"] = (w["pm25_a"] + w["pm25_b"]) / 2
    return w


CLEAN = [10, 11, 12, 11, 10, 9]


# Range check (FR-T1)

def test_range_passes_clean_data(t):
    assert not range_check(window(CLEAN), t)


@pytest.mark.parametrize("bad", [-3, 999, 3272, np.nan])
def test_range_fails_bad_value(t, bad):
    assert range_check(window([10, bad, 12, 11, 10, 9], CLEAN), t)


# Channel check (FR-T2)

def test_channel_fails_when_a_and_b_disagree(t):
    assert channel_check(window([30, 31, 29, 30, 32, 30], [2, 3, 2, 2, 3, 2]), t)


def test_channel_passes_small_difference_at_low_values(t):
    # 70% apart but only 2 µg/m³, which is normal noise in clean air
    assert not channel_check(window([1, 1, 1, 1, 1, 1], [3, 3, 3, 3, 3, 3]), t)


def test_channel_passes_clean_data(t):
    assert not channel_check(window(CLEAN), t)


# Time check (FR-T4)

def test_time_fails_when_stuck_for_6_hours(t):
    assert time_check(window([15] * 6), t)


def test_time_passes_when_same_value_for_less_than_6_hours(t):
    assert not time_check(window([15] * 5), t)


def test_time_fails_on_big_jump(t):
    assert time_check(window([10, 12, 400, 11, 10, 9]), t)


def test_time_passes_clean_data(t):
    assert not time_check(window(CLEAN), t)


# Neighbour check (FR-T3)

PEER1 = pd.Series([20, 22, 25, 24, 21, 19.0])
PEER2 = pd.Series([21, 23, 24, 25, 22, 20.0])
STATION = pd.Series([12, 13, 15, 14, 12, 11.0])
MINE = pd.Series([20, 23, 25, 24, 22, 19.0])
HISTORY = [0.01, -0.02, 0.03, 0.0, -0.01, 0.02, 0.01, -0.03, 0.0, 0.02]


def test_neighbour_passes_normal_sensor(t):
    resid = neighbour_residual(MINE, [PEER1, PEER2, STATION])
    assert not neighbour_check(resid, HISTORY, t)


def test_neighbour_fails_spoofed_sensor(t):
    resid = neighbour_residual(MINE * 0.6, [PEER1, PEER2, STATION])
    assert neighbour_check(resid, HISTORY, t)


def test_neighbour_does_not_judge_without_history(t):
    resid = neighbour_residual(MINE * 0.6, [PEER1, PEER2, STATION])
    assert not neighbour_check(resid, [], t)


def test_neighbour_min_mad_stops_tiny_wobbles_failing(t):
    # A very steady history has MAD 0. Without the floor, any change would fail
    assert not neighbour_check(0.05, [0.0] * 10, t)


def test_neighbour_residual_is_none_without_overlap():
    assert neighbour_residual(pd.Series([10.0], index=[0]), [pd.Series([10.0], index=[1])]) is None


# State machine (FR-T5)

def run_windows(results, t):
    state = new_state()
    for i, failed in enumerate(results):
        update_state(state, 1, f"w{i}", failed, t)
    return state


def test_two_fails_keep_sensor_trusted(t):
    assert run_windows([["range"], ["range"]], t)["status"] == "trusted"


def test_three_fails_in_a_row_make_sensor_not_trusted(t):
    state = run_windows([["range"], ["channel"], ["neighbour"]], t)
    assert state["status"] == "not_trusted"
    assert state["failing_check"] == "neighbour"
    assert state["since"] == "w2"


def test_a_pass_in_between_resets_the_count(t):
    assert run_windows([["range"], ["range"], [], ["range"], ["range"]], t)["status"] == "trusted"


def test_three_passes_make_sensor_trusted_again(t):
    state = run_windows([["range"]] * 3 + [[], []], t)
    assert state["status"] == "not_trusted"
    state = run_windows([["range"]] * 3 + [[], [], []], t)
    assert state["status"] == "trusted"
    assert state["failing_check"] is None


# Whole gate on a small made-up area

def make_area(spoof_from=None, days=6):
    hours = pd.date_range("2022-07-01", periods=days * 24, freq="h", tz="Asia/Kolkata")
    rng = np.random.default_rng(1)
    level = 30 + 10 * np.sin(np.arange(len(hours)) / 5)
    rows = []
    for sensor_id in [1, 2, 3]:
        pm = level * rng.normal(1, 0.03, len(hours))
        if sensor_id == 3 and spoof_from is not None:
            pm = np.where(hours >= pd.Timestamp(spoof_from, tz="Asia/Kolkata"), pm * 0.6, pm)
        rows.append(pd.DataFrame({"sensor_id": sensor_id, "ts": hours, "pm25_a": pm, "pm25_b": pm}))
    readings = pd.concat(rows, ignore_index=True)
    readings["pm25"] = (readings["pm25_a"] + readings["pm25_b"]) / 2
    sensors = pd.DataFrame({"sensor_index": [1, 2, 3], "area": "north", "station": "Hebbal"})
    stations = {"Hebbal": pd.Series(level * 0.8, index=hours)}
    return readings, sensors, stations


def test_gate_keeps_all_good_sensors_trusted(t):
    states, _ = run_gate(*make_area(), t)
    assert all(s["status"] == "trusted" for s in states.values())


def test_gate_catches_spoofed_sensor(t):
    states, _ = run_gate(*make_area(spoof_from="2022-07-04"), t)
    assert states[3]["status"] == "not_trusted"
    assert states[3]["failing_check"] == "neighbour"
    assert states[1]["status"] == "trusted"
    assert states[2]["status"] == "trusted"


def test_gate_never_reads_mode_column(t):
    # FR-T7: a mode column, even one that says spoofed, must change nothing
    readings, sensors, stations = make_area()
    readings["mode"] = "spoofed"
    states, _ = run_gate(readings, sensors, stations, t)
    assert all(s["status"] == "trusted" for s in states.values())


def test_report_has_srs_fields(t, tmp_path, monkeypatch):
    monkeypatch.setattr(trust_gate, "REPORT_FILE", str(tmp_path / "trust_report.json"))
    states, last = run_gate(*make_area(spoof_from="2022-07-04"), t)
    report = write_report(states, last)
    saved = json.loads((tmp_path / "trust_report.json").read_text())
    assert saved["trusted_count"] == report["trusted_count"] == 2
    for key in ["sensor_id", "status", "failing_check", "consecutive_failures", "since"]:
        assert key in saved["sensors"][0]


def test_record_keeps_every_sensor_window(t):
    # The offline experiments pass a list to see each window's result
    record = []
    readings, sensors, stations = make_area(spoof_from="2022-07-04")
    run_gate(readings, sensors, stations, t, record=record)
    windows = readings["ts"].dt.floor("6h").nunique()
    assert len(record) == 3 * windows
    spoofed = [r for r in record if r["sensor_id"] == 3 and "neighbour" in r["failed"]]
    assert spoofed and spoofed[-1]["status"] == "not_trusted"
