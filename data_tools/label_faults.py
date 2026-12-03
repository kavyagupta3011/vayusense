import os

import pandas as pd

SENSORS_FILE = "data_tools/selected_sensors.csv"
SENSOR_DIR = "data/sensors"
STATION_DIR = "data/stations"
OUTPUT_DIR = "data/labelled"

# Rule thresholds (SRS, FR-D6)
CHANNEL_ABS = 5      # µg/m³
CHANNEL_REL = 0.7    # 70%
MAX_VALID = 999      # µg/m³
STUCK_HOURS = 6
STATION_Z = 3
STATION_HOURS = 6


def load_sensor(sensor_id):
    data = pd.read_csv(f"{SENSOR_DIR}/{sensor_id}.csv", parse_dates=["ts"])
    # PurpleAir hours run from :30 to :30 in IST (they are UTC hours).
    # Move each one to the next full hour so it lines up with the CPCB station hours.
    data["ts"] = data["ts"].dt.ceil("h")
    data["pm25"] = (data["pm25_a"] + data["pm25_b"]) / 2
    return data


def impossible_value(data):
    a, b = data["pm25_a"], data["pm25_b"]
    return a.isna() | b.isna() | (a < 0) | (b < 0) | (a >= MAX_VALID) | (b >= MAX_VALID)


def channel_disagree(data):
    a, b = data["pm25_a"], data["pm25_b"]
    diff = (a - b).abs()
    mean = (a + b) / 2
    return (diff > CHANNEL_ABS) & (diff / mean > CHANNEL_REL)


def stuck_value(data):
    # A new run starts when the value changes or when an hour is missing
    changed = data["pm25"] != data["pm25"].shift()
    gap = data["ts"].diff() != pd.Timedelta("1h")
    run_id = (changed | gap).cumsum()
    run_length = data.groupby(run_id)["pm25"].transform("size")
    return run_length >= STUCK_HOURS


def load_station(station_name):
    name = station_name.lower().replace(" ", "_")
    return pd.read_csv(f"{STATION_DIR}/{name}.csv", parse_dates=["ts"])


def far_from_station(data, station):
    merged = data[["ts", "pm25"]].merge(
        station.rename(columns={"pm25": "station_pm25"}), on="ts", how="left")
    diff = merged["pm25"] - merged["station_pm25"]
    # How this sensor usually differs from its station, and how much that difference varies
    usual = diff.median()
    spread = (diff - usual).abs().median() * 1.4826
    far = ((diff - usual).abs() > STATION_Z * spread).fillna(False)
    # Only count it when it lasts STATION_HOURS hours in a row
    changed = far != far.shift()
    gap = merged["ts"].diff() != pd.Timedelta("1h")
    run_id = (changed | gap).cumsum()
    run_length = far.groupby(run_id).transform("size")
    return (far & (run_length >= STATION_HOURS)).to_numpy()


def label_sensor(data, station):
    rules = {
        "impossible": impossible_value(data),
        "channel": channel_disagree(data),
        "stuck": stuck_value(data),
        "station": far_from_station(data, station),
    }
    flags = pd.DataFrame(rules, index=data.index)
    labelled = data[["ts", "pm25_a", "pm25_b", "humidity", "temperature"]].copy()
    labelled["is_fault"] = flags.any(axis=1)
    # Name every rule that fired, e.g. "channel+station"; empty when the hour is fine
    labelled["fault_type"] = flags.apply(lambda row: "+".join(row.index[row]), axis=1)
    return labelled, flags.sum()


if __name__ == "__main__":
    sensors = pd.read_csv(SENSORS_FILE)
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    summary = []
    for _, sensor in sensors.iterrows():
        data = load_sensor(sensor["sensor_index"])
        station = load_station(sensor["station"])
        labelled, counts = label_sensor(data, station)
        labelled.to_csv(f"{OUTPUT_DIR}/{sensor['sensor_index']}.csv", index=False)
        summary.append({
            "sensor": sensor["sensor_index"],
            "area": sensor["area"],
            "hours": len(labelled),
            **counts.to_dict(),
            "fault_hours": int(labelled["is_fault"].sum()),
            "fault_pct": round(100 * labelled["is_fault"].mean(), 1),
        })

    summary = pd.DataFrame(summary)
    print(summary.to_string(index=False))
    total = summary["fault_hours"].sum() / summary["hours"].sum()
    print(f"\nFaulty hours overall: {summary['fault_hours'].sum()} of {summary['hours'].sum()} ({total:.1%})")
    print(f"Saved {len(summary)} labelled files to {OUTPUT_DIR}/")
