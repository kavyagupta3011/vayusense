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


@pytest.mark.parametrize("name", ["accuracy"])
def test_every_experiment_has_a_command(name):
    assert name in experiments.COMMANDS
