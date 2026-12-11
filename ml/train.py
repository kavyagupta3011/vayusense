import json
import os
from datetime import datetime, timezone

import lightgbm as lgb
import numpy as np
import pandas as pd

from features import FEATURES, SENSORS_FILE, build_daily, load_readings

TRUST_REPORT = os.getenv("TRUST_REPORT", "artifacts/trust_report.json")
MODELS_DIR = os.getenv("MODELS_DIR", "artifacts/models")
TEST_DAYS = int(os.getenv("TEST_DAYS", "30"))

# CPCB AQI categories for PM2.5 (µg/m³)
AQI_BREAKS = [-np.inf, 30, 60, 90, 120, 250, np.inf]
AQI_NAMES = ["Good", "Satisfactory", "Moderate", "Poor", "Very Poor", "Severe"]


def log(event, **fields):
    print(json.dumps({"event": event, **fields}, default=str), flush=True)


def aqi_category(pm25):
    return pd.cut(pd.Series(pm25), AQI_BREAKS, labels=AQI_NAMES).astype(str).to_numpy()


def trusted_sensors(sensors):
    # Only official stations and trusted sensors are used (FR-M3)
    if not os.path.exists(TRUST_REPORT):
        log("no_trust_report", note="using all sensors")
        return sensors
    with open(TRUST_REPORT) as f:
        report = json.load(f)
    untrusted = [x["sensor_id"] for x in report["sensors"] if x["status"] != "trusted"]
    log("untrusted_sensors_left_out", sensors=untrusted)
    return sensors[~sensors["sensor_index"].isin(untrusted)]


def split(daily):
    # The last TEST_DAYS days are kept for testing. The model never sees them
    daily = daily.dropna(subset=["target"])
    test_start = daily["date"].max() - pd.Timedelta(days=TEST_DAYS - 1)
    return daily[daily["date"] < test_start], daily[daily["date"] >= test_start]


def evaluate(model, test):
    pred = model.predict(test[FEATURES])
    error = pred - test["target"].to_numpy()
    return {
        "mae": round(float(np.mean(np.abs(error))), 3),
        "rmse": round(float(np.sqrt(np.mean(error ** 2))), 3),
        "aqi_accuracy": round(float(np.mean(aqi_category(pred) == aqi_category(test["target"]))), 3),
    }


def next_version():
    # Jenkins gives a build number. Run by hand, just count up
    if os.getenv("BUILD_NUMBER"):
        return f"v{os.getenv('BUILD_NUMBER')}"
    os.makedirs(MODELS_DIR, exist_ok=True)
    numbers = [int(d[1:]) for d in os.listdir(MODELS_DIR) if d.startswith("v") and d[1:].isdigit()]
    return f"v{max(numbers, default=0) + 1}"


def train(train_rows):
    # Small trees, because there are only a few hundred days of data
    model = lgb.LGBMRegressor(n_estimators=300, learning_rate=0.03, num_leaves=8,
                              min_child_samples=10, subsample=0.8, subsample_freq=1,
                              colsample_bytree=0.8, random_state=42, verbose=-1)
    model.fit(train_rows[FEATURES], train_rows["target"])
    return model


if __name__ == "__main__":
    all_sensors = pd.read_csv(SENSORS_FILE)
    sensors = trusted_sensors(all_sensors)
    readings = load_readings(sensors)
    daily = build_daily(readings, all_sensors)
    train_rows, test_rows = split(daily)
    log("training_started", sensors=len(sensors), train_days=len(train_rows), test_days=len(test_rows),
        test_from=test_rows["date"].min(), test_to=test_rows["date"].max())

    model = train(train_rows)
    metrics = evaluate(model, test_rows)
    # Simple baseline: tomorrow will be the same as today at the station
    persistence = test_rows.dropna(subset=["station_pm25"])
    metrics["persistence_mae"] = round(float(np.mean(np.abs(persistence["station_pm25"] - persistence["target"]))), 3)

    version = next_version()
    folder = f"{MODELS_DIR}/{version}"
    os.makedirs(folder, exist_ok=True)
    model.booster_.save_model(f"{folder}/model.txt")
    metrics.update({
        "version": version,
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "sensors_used": [int(s) for s in sensors["sensor_index"]],
        "train_rows": len(train_rows),
        "test_from": str(test_rows["date"].min().date()),
        "test_to": str(test_rows["date"].max().date()),
    })
    with open(f"{folder}/metrics.json", "w") as f:
        json.dump(metrics, f, indent=2)
    log("training_finished", **metrics)
