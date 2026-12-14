"""Offline experiments for the SRS evaluation (FR-E1 to FR-E3).

They run on the downloaded 2022 files in data/, with the same trust gate code as the
pipeline, so the results are repeatable and do not need Minikube or the live database.

    python ml/experiments.py accuracy     # FR-E1: trust gate against the fault labels
    python ml/experiments.py mae          # FR-E2: forecast error with and without the gate
    python ml/experiments.py sweep        # FR-E3, NFR-P4, NFR-SE3: 1, 2, 3, 4 and 6 spoofed sensors
    python ml/experiments.py season       # the live demo's attack in July and in November
"""

import argparse
import contextlib
import io
import json
import os

import numpy as np
import pandas as pd

from features import FEATURES, PLAYBACK_START, build_daily
from train import split, train
from trust_gate import load_stations, load_thresholds, run_gate

SENSORS_FILE = os.getenv("SENSORS_FILE", "data_tools/selected_sensors.csv")
HISTORY_DIR = os.getenv("HISTORY_DIR", "data/sensors")
LABEL_DIR = os.getenv("LABEL_DIR", "data/labelled")
RESULTS_DIR = os.getenv("RESULTS_DIR", "docs/results")
YEAR = 2022

# Spoofing, as in sensors/replay.py: both channels times 0.6
SPOOF_FACTOR = float(os.getenv("SPOOF_FACTOR", "0.6"))
# One trusted sensor in each of 3 areas (north, west, south_central)
SPOOFED_3 = [48743, 32289, 48855]
# A long attack (two months before the test days) and a recent one (one week before)
ATTACK_STARTS = ["2022-10-01", "2022-11-24"]

# Sweep (FR-E3): how many sensors are spoofed, and how many different choices for each count
SWEEP_COUNTS = [1, 2, 3, 4, 6]
SWEEP_REPEATS = int(os.getenv("SWEEP_REPEATS", "3"))
SWEEP_START = os.getenv("SWEEP_START", "2022-11-24")
MAX_DETECTION_WINDOWS = 3   # NFR-P4
MAX_MAE_INCREASE = 0.10     # NFR-SE3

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


def spoof(readings, sensor_ids, start, factor=SPOOF_FACTOR):
    # Lower both channels of the chosen sensors from the start time on
    readings = readings.copy()
    hit = readings["sensor_id"].isin(sensor_ids) & (readings["ts"] >= pd.Timestamp(start, tz="Asia/Kolkata"))
    for column in ["pm25_a", "pm25_b", "pm25"]:
        readings.loc[hit, column] = readings.loc[hit, column] * factor
    return readings


def gate_trusted(readings, sensors, stations, t):
    # The pipeline runs the gate on the streamed readings, which start at PLAYBACK_START
    streamed = readings[readings["ts"] >= PLAYBACK_START]
    states, windows = gate_windows(streamed, sensors, stations, t)
    trusted = [s for s, st in states.items() if st["status"] == "trusted"]
    return trusted, states, windows


def forecast_error(readings, sensors, use):
    # Train on the sensors in use and score on the last 30 days, as train.py does.
    # Every area keeps its rows, because the station value is always there
    daily = build_daily(readings[readings["sensor_id"].isin(use)], sensors)
    train_rows, test_rows = split(daily)
    model = train(train_rows)
    error = np.abs(model.predict(test_rows[FEATURES]) - test_rows["target"])
    return {**error_summary(error, test_rows["area"]),
            "test_from": str(test_rows["date"].min().date()),
            "test_to": str(test_rows["date"].max().date())}


def error_summary(error, area):
    # Mean absolute error overall and for each area
    error = pd.Series(np.asarray(error, dtype=float))
    by_area = error.groupby(np.asarray(area, dtype=str)).mean()
    return {"mae": round(float(error.mean()), 3), "by_area": {a: round(float(v), 3) for a, v in by_area.items()}}


def persistence_error(readings, sensors):
    # Baseline: tomorrow at the station will be the same as today
    _, test_rows = split(build_daily(readings, sensors))
    rows = test_rows.dropna(subset=["station_pm25"])
    return error_summary((rows["station_pm25"] - rows["target"]).abs(), rows["area"])


def mae():
    t = load_thresholds()
    sensors = pd.read_csv(SENSORS_FILE)
    stations = load_stations(sensors)
    clean = load_sensor_files(sensors)
    every_sensor = list(sensors["sensor_index"])

    scenarios = [("no attack", clean, [])]
    for start in ATTACK_STARTS:
        scenarios.append((f"3 spoofed from {start}", spoof(clean, SPOOFED_3, start), SPOOFED_3))

    result = {"spoof_factor": SPOOF_FACTOR, "spoofed": SPOOFED_3,
              "persistence": persistence_error(clean, sensors), "runs": []}
    for name, readings, spoofed in scenarios:
        trusted, _, _ = gate_trusted(readings, sensors, stations, t)
        run = {"scenario": name,
               "not_trusted": [int(s) for s in every_sensor if s not in trusted],
               "spoofed_left_out": [int(s) for s in spoofed if s not in trusted],
               "without_gate": forecast_error(readings, sensors, every_sensor),
               "with_gate": forecast_error(readings, sensors, trusted)}
        result["runs"].append(run)
        print(f"{name}: not trusted at the end {run['not_trusted']}")
    path = save("mae_by_area", result)

    areas = sorted(result["persistence"]["by_area"])
    print(f"\n{'':34}{'all':>7}" + "".join(f"{a:>15}" for a in areas))
    rows = [("persistence baseline", result["persistence"])]
    for run in result["runs"]:
        rows += [(f"{run['scenario']}, no gate", run["without_gate"]),
                 (f"{run['scenario']}, gate", run["with_gate"])]
    for name, r in rows:
        print(f"{name:34}{r['mae']:>7}" + "".join(f"{r['by_area'][a]:>15}" for a in areas))
    print(f"Saved {path}")


def detection_windows(windows, sensor_id, start, window_hours):
    # Windows from the attack start until the sensor is first not trusted (the start window is 1).
    # None when it is never caught
    start_window = pd.Timestamp(start, tz="Asia/Kolkata").floor(f"{window_hours}h")
    rows = windows[(windows["sensor_id"] == sensor_id) & (windows["window"] >= start_window)]
    caught = rows[rows["status"] == "not_trusted"]
    if caught.empty:
        return None
    hours = (pd.Timestamp(caught["window"].min()) - start_window).total_seconds() / 3600
    return int(hours // window_hours) + 1


def pick_sensors(candidates, count, seed):
    # A fixed random choice, so every run of the sweep spoofs the same sensors
    rng = np.random.default_rng(seed)
    return sorted(int(s) for s in rng.choice(candidates, size=count, replace=False))


def sweep():
    t = load_thresholds()
    sensors = pd.read_csv(SENSORS_FILE)
    stations = load_stations(sensors)
    clean = load_sensor_files(sensors)
    every_sensor = list(sensors["sensor_index"])
    start = pd.Timestamp(SWEEP_START, tz="Asia/Kolkata")

    # Without an attack: which sensors the gate trusts, and the forecast error to compare with
    trusted, _, windows = gate_trusted(clean, sensors, stations, t)
    no_attack_mae = forecast_error(clean, sensors, trusted)["mae"]
    # Only sensors that are trusted when the attack starts and at the end can be spoofed,
    # so a real fault is never counted as a caught attack
    at_start = windows[(windows["window"] == start.floor(f"{t['window_hours']}h"))
                       & (windows["status"] == "trusted")]["sensor_id"]
    candidates = sorted(int(s) for s in set(at_start) & set(trusted))
    print(f"No attack: MAE {no_attack_mae}, trusted at the end {trusted}, can be spoofed {candidates}")

    runs = []
    for count in SWEEP_COUNTS:
        for repeat in range(SWEEP_REPEATS):
            spoofed = pick_sensors(candidates, count, seed=100 * count + repeat)
            readings = spoof(clean, spoofed, SWEEP_START)
            now_trusted, _, windows = gate_trusted(readings, sensors, stations, t)
            delays = {s: detection_windows(windows, s, SWEEP_START, t["window_hours"]) for s in spoofed}
            run = {
                "count": count, "spoofed": spoofed,
                "caught": sum(d is not None for d in delays.values()),
                "detection_windows": delays,
                "left_out_at_end": sum(s not in now_trusted for s in spoofed),
                # Clean sensors that the gate trusted without an attack but not now
                "false_alarms": [int(s) for s in trusted if s not in spoofed and s not in now_trusted],
                "trusted_at_end": len(now_trusted),
                "gate_stops_pipeline": len(now_trusted) < t["min_trusted"],
                "mae_without_gate": forecast_error(readings, sensors, every_sensor)["mae"],
                "mae_with_gate": forecast_error(readings, sensors, now_trusted)["mae"],
            }
            runs.append(run)
            print(f"{count} spoofed {spoofed}: caught {run['caught']}, windows {list(delays.values())}, "
                  f"MAE {run['mae_without_gate']} without gate, {run['mae_with_gate']} with gate")

    summary = summarise_sweep(runs, no_attack_mae)
    by_area = detection_by_area(runs, sensors.set_index("sensor_index")["area"].to_dict())
    result = {"attack_start": SWEEP_START, "spoof_factor": SPOOF_FACTOR, "no_attack_mae": no_attack_mae,
              "candidates": candidates, "summary": summary, "by_area": by_area, "runs": runs}
    path = save("spoof_sweep", result)
    print_sweep(summary, no_attack_mae)
    for name, g in by_area.items():
        print(f"Spoofed sensor {name}: {g['sensors']} sensors, within 3 windows {g['within_3']}, "
              f"within 6 {g['within_6']}, never caught {g['never']}")
    print(f"Saved {path} and {draw_sweep(summary, no_attack_mae)}")


def detection_by_area(runs, area_of):
    # The neighbour check compares a sensor with the others in its area, so split the results
    # by whether the spoofed sensor was the only spoofed one in its area
    groups = {"alone in its area": [], "with another spoofed sensor in its area": []}
    for run in runs:
        spoofed_areas = [area_of[s] for s in run["spoofed"]]
        for sensor, delay in run["detection_windows"].items():
            alone = spoofed_areas.count(area_of[int(sensor)]) == 1
            groups["alone in its area" if alone else "with another spoofed sensor in its area"].append(delay)
    return {name: {"sensors": len(d),
                   "within_3": sum(x is not None and x <= 3 for x in d),
                   "within_6": sum(x is not None and x <= 6 for x in d),
                   "never": sum(x is None for x in d),
                   "detection_windows": sorted(x for x in d if x is not None)}
            for name, d in groups.items()}


def summarise_sweep(runs, no_attack_mae):
    summary = []
    for count in SWEEP_COUNTS:
        group = [r for r in runs if r["count"] == count]
        spoofed = sum(r["count"] for r in group)
        delays = [d for r in group for d in r["detection_windows"].values() if d is not None]
        with_gate = float(np.mean([r["mae_with_gate"] for r in group]))
        summary.append({
            "count": count,
            "detection_rate": round(sum(r["caught"] for r in group) / spoofed, 3),
            "left_out_at_end": round(sum(r["left_out_at_end"] for r in group) / spoofed, 3),
            "median_detection_windows": float(np.median(delays)) if delays else None,
            "max_detection_windows": max(delays) if delays else None,
            "caught_within_3": round(sum(d <= MAX_DETECTION_WINDOWS for d in delays) / spoofed, 3),
            "false_alarms": round(float(np.mean([len(r["false_alarms"]) for r in group])), 2),
            "gate_stops_pipeline": sum(r["gate_stops_pipeline"] for r in group),
            "mae_without_gate": round(float(np.mean([r["mae_without_gate"] for r in group])), 3),
            "mae_with_gate": round(with_gate, 3),
            "mae_increase": round(with_gate / no_attack_mae - 1, 3),
            "within_10_percent": with_gate <= no_attack_mae * (1 + MAX_MAE_INCREASE),
        })
    return summary


def print_sweep(summary, no_attack_mae):
    print(f"\nNo attack MAE: {no_attack_mae}")
    print(f"{'spoofed':>8}{'caught':>8}{'left out':>10}{'median win':>12}{'<=3 win':>9}{'false al.':>10}"
          f"{'MAE no gate':>13}{'MAE gate':>10}{'change':>8}")
    for s in summary:
        print(f"{s['count']:>8}{s['detection_rate']:>8}{s['left_out_at_end']:>10}"
              f"{str(s['median_detection_windows']):>12}{s['caught_within_3']:>9}{s['false_alarms']:>10}"
              f"{s['mae_without_gate']:>13}{s['mae_with_gate']:>10}{s['mae_increase']:>+8.1%}")
    three = next(s for s in summary if s["count"] == 3)
    print(f"NFR-P4 (caught within 3 windows): {three['caught_within_3']:.0%} of the 3-sensor attacks")
    print(f"NFR-SE3 (3 spoofed, MAE within 10%): {'PASS' if three['within_10_percent'] else 'FAIL'} "
          f"({three['mae_increase']:+.1%})")


def draw_sweep(summary, no_attack_mae):
    # Imported here, so the pipeline images and the tests do not need matplotlib
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    counts = [s["count"] for s in summary]
    fig, (left, right) = plt.subplots(1, 2, figsize=(11, 4))
    left.plot(counts, [s["detection_rate"] for s in summary], "o-", label="caught at some point")
    left.plot(counts, [s["caught_within_3"] for s in summary], "s-", label="caught within 3 windows")
    left.plot(counts, [s["left_out_at_end"] for s in summary], "^-", label="still left out at the end")
    left.set(xlabel="Spoofed sensors", ylabel="Share of spoofed sensors", ylim=(-0.05, 1.05),
             title="Detection", xticks=counts)
    left.legend()
    right.plot(counts, [s["mae_without_gate"] for s in summary], "o-", label="without gate")
    right.plot(counts, [s["mae_with_gate"] for s in summary], "s-", label="with gate")
    right.axhline(no_attack_mae, color="grey", linestyle="--", label="no attack")
    right.axhline(no_attack_mae * (1 + MAX_MAE_INCREASE), color="red", linestyle=":", label="no attack + 10%")
    right.set(xlabel="Spoofed sensors", ylabel="MAE (µg/m³)", title="Forecast error", xticks=counts)
    right.legend()
    fig.tight_layout()
    path = f"{RESULTS_DIR}/spoof_sweep.png"
    fig.savefig(path, dpi=120)
    plt.close(fig)
    return path


# The live demo's attack (README, UC-3): the gate starts on the first day, the attack on the 10th
SEASONS = {"July": ("2022-07-01", "2022-07-20", "2022-07-10 09:00"),
           "November": ("2022-11-01", "2022-11-20", "2022-11-10 09:00")}


def season():
    t = load_thresholds()
    sensors = pd.read_csv(SENSORS_FILE)
    stations = load_stations(sensors)
    clean = load_sensor_files(sensors)
    area_of = sensors.set_index("sensor_index")["area"].to_dict()

    result = {}
    for name, (first, last, start) in SEASONS.items():
        days = clean[(clean["ts"] >= pd.Timestamp(first, tz="Asia/Kolkata"))
                     & (clean["ts"] < pd.Timestamp(last, tz="Asia/Kolkata"))]
        result[name] = {}
        for sensor_id in sensors["sensor_index"]:
            # One sensor spoofed at a time, so each result is about that sensor alone
            _, windows = gate_windows(spoof(days, [sensor_id], start), sensors, stations, t)
            result[name][str(sensor_id)] = {"area": area_of[sensor_id],
                                            "windows": detection_windows(windows, sensor_id, start,
                                                                         t["window_hours"])}
    path = save("season", result)
    print(f"{'sensor':>8}{'area':>15}" + "".join(f"{n:>10}" for n in SEASONS))
    for sensor_id in sensors["sensor_index"]:
        cells = [str(result[n][str(sensor_id)]["windows"]) for n in SEASONS]
        print(f"{sensor_id:>8}{area_of[sensor_id]:>15}" + "".join(f"{c:>10}" for c in cells))
    print("Windows to detection (None: never caught).")
    print(f"Saved {path}")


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


COMMANDS = {"accuracy": accuracy, "mae": mae, "sweep": sweep, "season": season}

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="VayuSense offline experiments")
    parser.add_argument("experiment", choices=COMMANDS)
    COMMANDS[parser.parse_args().experiment]()
