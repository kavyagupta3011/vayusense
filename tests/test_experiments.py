import pandas as pd
import pytest

import experiments
from experiments import compare, load_sensor_files, scores, window_labels


def ist(text):
    return pd.Timestamp(text, tz="Asia/Kolkata")


def test_scores_counts_and_f1():
    s = scores([True, True, False, False], [True, False, True, False])
    assert (s["tp"], s["fp"], s["fn"], s["tn"]) == (1, 1, 1, 1)
    assert (s["precision"], s["recall"], s["f1"]) == (0.5, 0.5, 0.5)


def test_scores_with_nothing_predicted_is_zero_not_an_error():
    assert scores([True, False], [False, False])["precision"] == 0.0


def test_window_is_faulty_when_one_hour_is():
    labels = pd.DataFrame({
        "sensor_id": 1,
        "ts": [ist("2022-07-01 00:00"), ist("2022-07-01 01:00"), ist("2022-07-01 06:00")],
        "is_fault": [False, True, False],
        "fault_type": ["", "channel+station", ""],
    })
    w = window_labels(labels, 6).set_index("window")
    assert bool(w.loc[ist("2022-07-01 00:00"), "fault"]) is True
    assert bool(w.loc[ist("2022-07-01 00:00"), "channel"]) is True
    assert bool(w.loc[ist("2022-07-01 00:00"), "station"]) is True
    assert bool(w.loc[ist("2022-07-01 00:00"), "stuck"]) is False
    assert bool(w.loc[ist("2022-07-01 06:00"), "fault"]) is False


def test_compare_scores_the_gate_against_the_labels():
    windows = pd.DataFrame({
        "sensor_id": [1, 1, 1, 1],
        "window": [ist("2022-07-01 00:00"), ist("2022-07-01 06:00"),
                   ist("2022-07-01 12:00"), ist("2022-07-01 18:00")],
        "failed": [["channel"], [], ["neighbour"], []],
        "status": ["trusted", "trusted", "trusted", "trusted"],
    })
    labelled = windows[["sensor_id", "window"]].assign(
        fault=[True, True, False, False], impossible=False,
        channel=[True, False, False, False], stuck=False, station=[False, True, False, False])
    result = compare(windows, labelled)
    assert result["windows"] == 4 and result["faulty_windows"] == 2
    assert (result["any_check"]["tp"], result["any_check"]["fp"], result["any_check"]["fn"]) == (1, 1, 1)
    assert result["per_check"]["channel"]["precision"] == 1.0
    assert result["caught_per_label"]["channel"]["flagged"] == 1.0
    assert result["caught_per_label"]["station"]["flagged"] == 0.0
    assert result["caught_per_label"]["stuck"]["flagged"] is None


def test_sensor_files_get_the_replay_hour_alignment(tmp_path, monkeypatch):
    (tmp_path / "7.csv").write_text(
        "ts,pm25_a,pm25_b,humidity,temperature\n"
        "2021-12-31 23:30:00+05:30,1,3,50,70\n"
        "2022-01-01 00:30:00+05:30,10,20,50,70\n")
    monkeypatch.setattr(experiments, "HISTORY_DIR", str(tmp_path))
    readings = load_sensor_files(pd.DataFrame({"sensor_index": [7]}))
    # 23:30 moves to midnight, which is already 2022; 00:30 moves to 01:00
    assert list(readings["ts"]) == [ist("2022-01-01 00:00"), ist("2022-01-01 01:00")]
    assert list(readings["pm25"]) == [2.0, 15.0]


@pytest.mark.parametrize("name", ["accuracy", "mae", "sweep", "season"])
def test_every_experiment_has_a_command(name):
    assert name in experiments.COMMANDS


# FR-E2: spoofing and forecast error

def test_spoof_lowers_only_the_chosen_sensors_from_the_start():
    readings = pd.DataFrame({
        "sensor_id": [1, 1, 2, 2],
        "ts": [ist("2022-10-01 00:00"), ist("2022-10-02 00:00")] * 2,
        "pm25_a": [10.0, 10.0, 10.0, 10.0], "pm25_b": [20.0, 20.0, 20.0, 20.0], "pm25": [15.0] * 4,
    })
    out = experiments.spoof(readings, [1], "2022-10-02", factor=0.6)
    assert list(out["pm25_a"]) == [10.0, 6.0, 10.0, 10.0]
    assert list(out["pm25_b"]) == [20.0, 12.0, 20.0, 20.0]
    assert out.loc[1, "pm25"] == pytest.approx(9.0)
    # The input is not changed
    assert readings.loc[1, "pm25_a"] == 10.0


def test_error_summary_gives_overall_and_per_area_mae():
    s = experiments.error_summary([1.0, 3.0, 10.0, 20.0], ["north", "north", "west", "west"])
    assert s["mae"] == 8.5
    assert s["by_area"] == {"north": 2.0, "west": 15.0}


def test_gate_trusted_leaves_out_a_spoofed_sensor(monkeypatch):
    import json
    from pathlib import Path

    import numpy as np

    t = json.loads((Path(__file__).parent.parent / "config" / "thresholds.json").read_text())
    hours = pd.date_range("2022-06-25", periods=12 * 24, freq="h", tz="Asia/Kolkata")
    level = 30 + 10 * np.sin(np.arange(len(hours)) / 5)
    rng = np.random.default_rng(1)
    rows = [pd.DataFrame({"sensor_id": s, "ts": hours, "pm25_a": level * rng.normal(1, 0.03, len(hours))})
            for s in [1, 2, 3]]
    readings = pd.concat(rows, ignore_index=True)
    readings["pm25_b"] = readings["pm25_a"]
    readings["pm25"] = readings["pm25_a"]
    readings = experiments.spoof(readings, [3], "2022-07-04")
    sensors = pd.DataFrame({"sensor_index": [1, 2, 3], "area": "north", "station": "Hebbal"})
    stations = {"Hebbal": pd.Series(level * 0.8, index=hours)}
    trusted, states, windows = experiments.gate_trusted(readings, sensors, stations, t)
    assert trusted == [1, 2]
    # The gate only sees readings from the playback start on, like the pipeline
    assert windows["window"].min() >= experiments.PLAYBACK_START


# FR-E3: spoofing sweep

def test_detection_windows_counts_from_the_attack_start():
    windows = pd.DataFrame({
        "sensor_id": 5,
        "window": [ist("2022-11-23 18:00"), ist("2022-11-24 00:00"), ist("2022-11-24 06:00"),
                   ist("2022-11-24 12:00"), ist("2022-11-24 18:00")],
        "status": ["not_trusted", "trusted", "trusted", "not_trusted", "not_trusted"],
    })
    # A not-trusted window before the attack does not count; the start window is number 1
    assert experiments.detection_windows(windows, 5, "2022-11-24", 6) == 3


def test_detection_windows_is_none_when_never_caught():
    windows = pd.DataFrame({"sensor_id": 5, "window": [ist("2022-11-24 00:00")], "status": ["trusted"]})
    assert experiments.detection_windows(windows, 5, "2022-11-24", 6) is None


def test_pick_sensors_is_repeatable_and_has_no_doubles():
    first = experiments.pick_sensors([1, 2, 3, 4, 5, 6], 4, seed=7)
    assert first == experiments.pick_sensors([1, 2, 3, 4, 5, 6], 4, seed=7)
    assert len(set(first)) == 4


def test_sweep_summary_checks_nfr_p4_and_nfr_se3(monkeypatch):
    monkeypatch.setattr(experiments, "SWEEP_COUNTS", [3])
    runs = [{"count": 3, "caught": 3, "detection_windows": {1: 3, 2: 3, 3: 5}, "left_out_at_end": 3,
             "false_alarms": [], "gate_stops_pipeline": False, "mae_without_gate": 17.0, "mae_with_gate": 15.0},
            {"count": 3, "caught": 2, "detection_windows": {4: 2, 5: 3, 6: None}, "left_out_at_end": 2,
             "false_alarms": [9], "gate_stops_pipeline": False, "mae_without_gate": 17.0, "mae_with_gate": 17.0}]
    s = experiments.summarise_sweep(runs, no_attack_mae=15.0)[0]
    assert s["detection_rate"] == round(5 / 6, 3)
    assert s["caught_within_3"] == round(4 / 6, 3)
    assert s["median_detection_windows"] == 3.0
    assert s["false_alarms"] == 0.5
    assert s["mae_with_gate"] == 16.0
    assert s["mae_increase"] == round(16 / 15 - 1, 3)
    assert s["within_10_percent"] is True


def test_detection_by_area_splits_lone_and_shared_spoofed_sensors():
    runs = [{"spoofed": [1, 2, 3], "detection_windows": {"1": 3, "2": None, "3": 5}}]
    area_of = {1: "west", 2: "north", 3: "north"}
    groups = experiments.detection_by_area(runs, area_of)
    assert groups["alone in its area"] == {"sensors": 1, "within_3": 1, "within_6": 1, "never": 0,
                                           "detection_windows": [3]}
    shared = groups["with another spoofed sensor in its area"]
    assert (shared["sensors"], shared["within_6"], shared["never"]) == (2, 1, 1)
