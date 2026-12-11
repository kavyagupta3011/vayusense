import os
import sqlite3

import pandas as pd

DB_PATH = os.getenv("DB_PATH", "data/vayusense.db")
SENSORS_FILE = os.getenv("SENSORS_FILE", "data_tools/selected_sensors.csv")
HISTORY_DIR = os.getenv("HISTORY_DIR", "data/sensors")
STATION_DIR = os.getenv("STATION_DIR", "data/stations")
# Readings before this come from the downloaded files, after it from the database (DR3)
PLAYBACK_START = pd.Timestamp(os.getenv("PLAYBACK_START", "2022-07-01"), tz="Asia/Kolkata")
MIN_HOURS = 12  # a day needs at least this many hours to count

AREAS = ["central", "north", "south_central", "west"]
FEATURES = ["area_pm25", "area_pm25_yesterday", "area_pm25_3day", "station_pm25",
            "humidity", "temperature", "day_of_week", "month", "area"]
COLUMNS = ["sensor_id", "ts", "pm25_a", "pm25_b", "humidity", "temperature"]


def to_ist(ts):
    return pd.to_datetime(ts, utc=True).dt.tz_convert("Asia/Kolkata")


def load_history(sensors):
    frames = []
    for sensor_id in sensors["sensor_index"]:
        data = pd.read_csv(f"{HISTORY_DIR}/{sensor_id}.csv")
        # Same time alignment as the replay and the fault labels
        data["ts"] = to_ist(data["ts"]).dt.ceil("h")
        data["sensor_id"] = sensor_id
        frames.append(data[data["ts"] < PLAYBACK_START])
    return pd.concat(frames)[COLUMNS]


def load_streamed():
    if not os.path.exists(DB_PATH):
        return None
    db = sqlite3.connect(DB_PATH)
    # The mode column is never read
    data = pd.read_sql(f"SELECT {', '.join(COLUMNS)} FROM readings", db)
    db.close()
    data["ts"] = to_ist(data["ts"])
    return data


def drop_bad_hours(data):
    # Same range and channel rules as the trust gate
    a, b = data["pm25_a"].astype(float), data["pm25_b"].astype(float)
    diff = (a - b).abs()
    bad = (a.isna() | b.isna() | (a < 0) | (b < 0) | (a >= 999) | (b >= 999)
           | ((diff > 5) & (diff / ((a + b) / 2) > 0.7)))
    return data[~bad]


def load_station_days(name):
    data = pd.read_csv(f"{STATION_DIR}/{name.lower().replace(' ', '_')}.csv")
    data["date"] = to_ist(data["ts"]).dt.tz_localize(None).dt.normalize()
    days = data.groupby("date")["pm25"].agg(["mean", "count"])
    return days["mean"].where(days["count"] >= MIN_HOURS)


def load_readings(sensors):
    # Downloaded history plus everything streamed so far, for the given sensors only
    frames = [load_history(sensors), load_streamed()]
    readings = pd.concat([f for f in frames if f is not None and len(f)], ignore_index=True)
    return readings[readings["sensor_id"].isin(sensors["sensor_index"])]


def build_daily(readings, sensors):
    # One row per area per day, with the features and tomorrow's station PM2.5 as the target.
    # sensors is the full sensor list, so every area gets rows even when none of its
    # sensors are trusted: the station value is still there (readings hold trusted sensors only)
    data = drop_bad_hours(readings).copy()
    data["pm25"] = (data["pm25_a"] + data["pm25_b"]) / 2
    data["date"] = data["ts"].dt.tz_localize(None).dt.normalize()
    data = data.merge(sensors[["sensor_index", "area"]], left_on="sensor_id", right_on="sensor_index")

    sensor_days = (data.groupby(["area", "sensor_id", "date"])
                   .agg(pm25=("pm25", "mean"), hours=("pm25", "size"),
                        humidity=("humidity", "mean"), temperature=("temperature", "mean"))
                   .reset_index())
    sensor_days = sensor_days[sensor_days["hours"] >= MIN_HOURS]
    area_days = (sensor_days.groupby(["area", "date"])
                 .agg(area_pm25=("pm25", "mean"), humidity=("humidity", "mean"),
                      temperature=("temperature", "mean"))
                 .reset_index())

    station_of = sensors.groupby("area")["station"].first().to_dict()
    # Same days for every area, so an area with missing sensor data still gets a row
    all_days = pd.date_range(area_days["date"].min(), area_days["date"].max(), name="date")
    frames = []
    for area in sorted(station_of):
        days = area_days[area_days["area"] == area].set_index("date").reindex(all_days)
        days["area"] = area
        station = load_station_days(station_of[area]).reindex(all_days)
        days["station_pm25"] = station.values
        days["area_pm25_yesterday"] = days["area_pm25"].shift(1)
        days["area_pm25_3day"] = days["area_pm25"].rolling(3, min_periods=2).mean()
        days["target"] = station.shift(-1).values
        frames.append(days.reset_index())

    daily = pd.concat(frames, ignore_index=True)
    daily["day_of_week"] = daily["date"].dt.dayofweek
    daily["month"] = daily["date"].dt.month
    daily["area"] = pd.Categorical(daily["area"], categories=AREAS)
    return daily
