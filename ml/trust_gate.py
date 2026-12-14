import json
import os
import sqlite3
import sys
from datetime import datetime, timezone

import numpy as np
import pandas as pd

DB_PATH = os.getenv("DB_PATH", "data/vayusense.db")
SENSORS_FILE = os.getenv("SENSORS_FILE", "data_tools/selected_sensors.csv")
STATION_DIR = os.getenv("STATION_DIR", "data/stations")
THRESHOLDS_FILE = os.getenv("THRESHOLDS_FILE", "config/thresholds.json")
REPORT_FILE = os.getenv("REPORT_FILE", "artifacts/trust_report.json")


def log(event, **fields):
    print(json.dumps({"event": event, **fields}, default=str), flush=True)


def load_thresholds():
    with open(THRESHOLDS_FILE) as f:
        return json.load(f)


def load_readings():
    db = sqlite3.connect(DB_PATH)
    # Only these columns. The mode column is never read (FR-T7)
    data = pd.read_sql("SELECT sensor_id, ts, pm25_a, pm25_b FROM readings", db)
    db.close()
    data["ts"] = pd.to_datetime(data["ts"], utc=True).dt.tz_convert("Asia/Kolkata")
    data["pm25"] = (data["pm25_a"] + data["pm25_b"]) / 2
    return data


def load_stations(sensors):
    stations = {}
    for name in sensors["station"].unique():
        file = f"{STATION_DIR}/{name.lower().replace(' ', '_')}.csv"
        data = pd.read_csv(file)
        data["ts"] = pd.to_datetime(data["ts"], utc=True).dt.tz_convert("Asia/Kolkata")
        stations[name] = data.set_index("ts")["pm25"]
    return stations


def bad_hours(w, t):
    # Hours that break the range or channel rule
    a, b = w["pm25_a"], w["pm25_b"]
    out_of_range = a.isna() | b.isna() | (a < 0) | (b < 0) | (a >= t["max_valid"]) | (b >= t["max_valid"])
    diff = (a - b).abs()
    disagree = (diff > t["channel_abs"]) & (diff / ((a + b) / 2) > t["channel_rel"])
    return out_of_range | disagree


def range_check(w, t):
    a, b = w["pm25_a"], w["pm25_b"]
    bad = a.isna() | b.isna() | (a < 0) | (b < 0) | (a >= t["max_valid"]) | (b >= t["max_valid"])
    return bool(bad.any())


def channel_check(w, t):
    # Same rule as the fault labels (FR-D6 a)
    a, b = w["pm25_a"], w["pm25_b"]
    diff = (a - b).abs()
    return bool(((diff > t["channel_abs"]) & (diff / ((a + b) / 2) > t["channel_rel"])).any())


def time_check(w, t):
    pm = w["pm25"].dropna()
    stuck = len(pm) >= t["stuck_hours"] and pm.nunique() == 1
    jump = bool((pm.diff().abs() > t["max_jump"]).any())
    return stuck or jump


def neighbour_residual(sensor_pm, refs):
    # Log difference from the median of the neighbours, so a 40% drop looks
    # the same at 10 or at 100 µg/m³. +1 keeps zero values from breaking it
    ref = pd.concat(refs, axis=1, sort=True).median(axis=1)
    resid = (np.log1p(sensor_pm.clip(lower=0)) - np.log1p(ref.clip(lower=0))).dropna()
    return float(resid.median()) if len(resid) else None


def neighbour_check(resid, history, t):
    # Compare with how this sensor usually differs from its neighbours
    if resid is None or len(history) < t["min_baseline_windows"]:
        return False
    recent = np.array(history[-t["baseline_windows"]:])
    usual = np.median(recent)
    mad = np.median(np.abs(recent - usual))
    return abs(resid - usual) > t["neighbour_k"] * 1.4826 * max(mad, t["neighbour_min_mad"])


def new_state():
    return {"status": "trusted", "failing_check": None, "consecutive_failures": 0,
            "passes": 0, "since": None, "history": []}


def update_state(state, sensor_id, window, failed, t):
    if failed:
        state["consecutive_failures"] += 1
        state["passes"] = 0
        state["failing_check"] = "+".join(failed)
    else:
        state["passes"] += 1
        state["consecutive_failures"] = 0
        if state["status"] == "trusted":
            state["failing_check"] = None

    # Three windows in a row to change state (FR-T5)
    if state["status"] == "trusted" and state["consecutive_failures"] >= t["fail_windows"]:
        state["status"], state["since"] = "not_trusted", window
        log("sensor_not_trusted", sensor_id=sensor_id, window=window, failing_check=state["failing_check"])
    elif state["status"] == "not_trusted" and state["passes"] >= t["pass_windows"]:
        state["status"], state["since"], state["failing_check"] = "trusted", window, None
        log("sensor_trusted_again", sensor_id=sensor_id, window=window)


def run_gate(readings, sensors, stations, t, record=None):
    area = sensors.set_index("sensor_index")["area"].to_dict()
    station_of = sensors.set_index("sensor_index")["station"].to_dict()
    states = {s: new_state() for s in sensors["sensor_index"]}
    readings = readings.sort_values("ts").copy()
    readings["window"] = readings["ts"].dt.floor(f"{t['window_hours']}h")
    size = pd.Timedelta(hours=t["window_hours"])

    for window, rows in readings.groupby("window"):
        by_sensor = {s: w.set_index("ts") for s, w in rows.groupby("sensor_id")}

        failed = {}
        for s, w in by_sensor.items():
            failed[s] = [name for name, check in
                         [("range", range_check), ("channel", channel_check), ("time", time_check)]
                         if check(w, t)]

        for s, w in by_sensor.items():
            # Neighbours: the other sensors in the area (without their broken hours)
            # and the nearest station
            peers = [p for p in by_sensor if p != s and area[p] == area[s]]
            station = stations[station_of[s]]
            refs = [by_sensor[p]["pm25"].mask(bad_hours(by_sensor[p], t)) for p in peers]
            refs.append(station[(station.index >= window) & (station.index < window + size)])
            resid = neighbour_residual(w["pm25"], refs)
            if neighbour_check(resid, states[s]["history"], t):
                failed[s].append("neighbour")

            state = states[s]
            update_state(state, s, window, failed[s], t)
            if record is not None:
                # Only the offline experiments pass a list, to see every window's result
                record.append({"window": window, "sensor_id": s, "failed": list(failed[s]),
                               "status": state["status"]})
            # Learn what is normal only from calm windows of a trusted sensor
            if (not failed[s] and state["status"] == "trusted"
                    and state["passes"] >= t["pass_windows"] and resid is not None):
                state["history"].append(resid)

    return states, readings["window"].max()


def write_report(states, last_window):
    sensors = [{"sensor_id": int(s), "status": st["status"], "failing_check": st["failing_check"],
                "consecutive_failures": st["consecutive_failures"], "since": st["since"]}
               for s, st in states.items()]
    report = {"generated_at": datetime.now(timezone.utc).isoformat(),
              "last_window": last_window,
              "trusted_count": sum(x["status"] == "trusted" for x in sensors),
              "sensors": sensors}
    os.makedirs(os.path.dirname(REPORT_FILE) or ".", exist_ok=True)
    with open(REPORT_FILE, "w") as f:
        json.dump(report, f, indent=2, default=str)
    return report


if __name__ == "__main__":
    t = load_thresholds()
    sensors = pd.read_csv(SENSORS_FILE)
    readings = load_readings()
    stations = load_stations(sensors)
    log("gate_started", readings=len(readings), sensors=readings["sensor_id"].nunique())

    states, last_window = run_gate(readings, sensors, stations, t)
    report = write_report(states, last_window)
    for x in report["sensors"]:
        log("sensor_status", **x)
    log("gate_finished", trusted=report["trusted_count"], report=REPORT_FILE)

    # Not enough trusted sensors: stop the pipeline (FR-T8)
    if report["trusted_count"] < t["min_trusted"]:
        log("gate_failed", trusted=report["trusted_count"], needed=t["min_trusted"])
        sys.exit(1)
