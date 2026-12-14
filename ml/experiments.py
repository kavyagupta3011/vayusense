"""Offline experiments for the SRS evaluation (FR-E1 to FR-E3).

They run on the downloaded 2022 files in data/, with the same trust gate code as the
pipeline, so the results are repeatable and do not need Minikube or the live database.

    python ml/experiments.py accuracy     # FR-E1: trust gate against the fault labels
"""

import argparse
import contextlib
import io
import json
import os

import pandas as pd

from trust_gate import load_stations, load_thresholds, run_gate

SENSORS_FILE = os.getenv("SENSORS_FILE", "data_tools/selected_sensors.csv")
HISTORY_DIR = os.getenv("HISTORY_DIR", "data/sensors")
LABEL_DIR = os.getenv("LABEL_DIR", "data/labelled")
RESULTS_DIR = os.getenv("RESULTS_DIR", "docs/results")
YEAR = 2022

# Fault label rules (data_tools/label_faults.py) and the gate checks that match them
LABEL_RULES = ["impossible", "channel", "stuck", "station"]
GATE_CHECKS = ["range", "channel", "time", "neighbour"]


def to_ist(ts):
    return pd.to_datetime(ts, utc=True).dt.tz_convert("Asia/Kolkata")


def load_sensor_files(sensors):
    # All 2022 readings of the sensors, with the same hour alignment as the replay
    frames = []
    for sensor_id in sensors["sensor_index"]:
        data = pd.read_csv(f"{HISTORY_DIR}/{sensor_id}.csv")
        data["ts"] = to_ist(data["ts"]).dt.ceil("h")
        data["sensor_id"] = sensor_id
        frames.append(data[data["ts"].dt.year == YEAR])
    readings = pd.concat(frames, ignore_index=True)
    readings["pm25"] = (readings["pm25_a"] + readings["pm25_b"]) / 2
    return readings


def load_labels(sensors):
    frames = []
    for sensor_id in sensors["sensor_index"]:
        data = pd.read_csv(f"{LABEL_DIR}/{sensor_id}.csv")
        data["ts"] = to_ist(data["ts"])
        data["sensor_id"] = sensor_id
        frames.append(data)
    labels = pd.concat(frames, ignore_index=True)
    labels["fault_type"] = labels["fault_type"].fillna("")
    return labels


def gate_windows(readings, sensors, stations, t):
    # Run the unchanged gate and keep its result for every sensor and window.
    # Its log lines are hidden, there would be hundreds of them
    record = []
    with contextlib.redirect_stdout(io.StringIO()):
        states, _ = run_gate(readings, sensors, stations, t, record=record)
    return states, pd.DataFrame(record)


def window_labels(labels, window_hours):
    # A window is faulty when at least one of its hours has a fault label
    labels = labels.assign(window=labels["ts"].dt.floor(f"{window_hours}h"))
    for rule in LABEL_RULES:
        labels[rule] = labels["fault_type"].str.split("+").apply(lambda types, r=rule: r in types)
    return (labels.groupby(["sensor_id", "window"])[["is_fault", *LABEL_RULES]].any()
            .reset_index().rename(columns={"is_fault": "fault"}))


def scores(truth, predicted):
    truth, predicted = pd.Series(truth, dtype=bool), pd.Series(predicted, dtype=bool)
    tp = int((truth & predicted).sum())
    fp = int((~truth & predicted).sum())
    fn = int((truth & ~predicted).sum())
    tn = int((~truth & ~predicted).sum())
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": round(precision, 3), "recall": round(recall, 3), "f1": round(f1, 3)}


def compare(windows, labelled):
    # One row per sensor and window that both the gate and the labels have
    both = windows.merge(labelled, on=["sensor_id", "window"])
    flagged = both["failed"].str.len() > 0
    not_trusted = both["status"] == "not_trusted"
    result = {
        "windows": len(both),
        "faulty_windows": int(both["fault"].sum()),
        # Did any check fail in this window?
        "any_check": scores(both["fault"], flagged),
        # Was the sensor not trusted in this window (after 3 failures in a row)?
        "not_trusted": scores(both["fault"], not_trusted),
        "per_check": {c: scores(both["fault"], both["failed"].apply(lambda f, c=c: c in f))
                      for c in GATE_CHECKS},
        # Share of the windows with each kind of labelled fault that the gate flagged
        "caught_per_label": {r: {"windows": int(both[r].sum()),
                                 "flagged": round(float(flagged[both[r]].mean()), 3) if both[r].any() else None}
                             for r in LABEL_RULES},
        "per_sensor": {str(s): scores(g["fault"], g["failed"].str.len() > 0)
                       for s, g in both.groupby("sensor_id")},
    }
    return result


def save(name, result):
    os.makedirs(RESULTS_DIR, exist_ok=True)
    path = f"{RESULTS_DIR}/{name}.json"
    with open(path, "w") as f:
        json.dump(result, f, indent=2, default=str)
    return path


def accuracy():
    t = load_thresholds()
    sensors = pd.read_csv(SENSORS_FILE)
    readings = load_sensor_files(sensors)
    _, windows = gate_windows(readings, sensors, load_stations(sensors), t)
    result = compare(windows, window_labels(load_labels(sensors), t["window_hours"]))
    path = save("gate_accuracy", result)

    print(f"Windows compared: {result['windows']}, with a labelled fault: {result['faulty_windows']}")
    print(f"{'':14}{'precision':>10}{'recall':>8}{'F1':>7}")
    for name, s in [("any check", result["any_check"]), ("not trusted", result["not_trusted"]),
                    *[(f"  {c}", s) for c, s in result["per_check"].items()]]:
        print(f"{name:14}{s['precision']:>10}{s['recall']:>8}{s['f1']:>7}")
    print("Flagged share of labelled faults:",
          {r: v["flagged"] for r, v in result["caught_per_label"].items()})
    print(f"Saved {path}")


COMMANDS = {"accuracy": accuracy}

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="VayuSense offline experiments")
    parser.add_argument("experiment", choices=COMMANDS)
    COMMANDS[parser.parse_args().experiment]()
