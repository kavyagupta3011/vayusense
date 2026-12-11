import json
import os
import sys
from datetime import datetime, timezone

import lightgbm as lgb
import pandas as pd

from features import SENSORS_FILE, build_daily, load_readings
from train import MODELS_DIR, evaluate, log, split, trusted_sensors

CURRENT_FILE = os.getenv("CURRENT_FILE", f"{MODELS_DIR}/current.json")
REPORT_FILE = os.getenv("QUALITY_REPORT", "artifacts/quality_report.json")
MAX_WORSE = float(os.getenv("MAX_WORSE", "0.05"))  # new MAE may be at most 5% higher (FR-M5)


def newest_version():
    numbers = [int(d[1:]) for d in os.listdir(MODELS_DIR) if d.startswith("v") and d[1:].isdigit()]
    return f"v{max(numbers)}"


def current_version():
    if not os.path.exists(CURRENT_FILE):
        return None
    with open(CURRENT_FILE) as f:
        return json.load(f)["version"]


def passes(new_mae, current_mae, max_worse=MAX_WORSE):
    # The new model may be at most max_worse worse than the current one (FR-M5)
    return new_mae <= round(current_mae * (1 + max_worse), 3)


def load_model(version):
    return lgb.Booster(model_file=f"{MODELS_DIR}/{version}/model.txt")


def promote(version):
    with open(CURRENT_FILE, "w") as f:
        json.dump({"version": version, "promoted_at": datetime.now(timezone.utc).isoformat()}, f, indent=2)


if __name__ == "__main__":
    new = os.getenv("NEW_VERSION") or newest_version()
    current = current_version()

    # Both models are scored on the same recent days, which neither has trained on
    all_sensors = pd.read_csv(SENSORS_FILE)
    sensors = trusted_sensors(all_sensors)
    _, test_rows = split(build_daily(load_readings(sensors), all_sensors))
    new_metrics = evaluate(load_model(new), test_rows)

    if current is None or current == new:
        current_metrics, limit, passed = None, None, True
    else:
        current_metrics = evaluate(load_model(current), test_rows)
        limit = round(current_metrics["mae"] * (1 + MAX_WORSE), 3)
        passed = passes(new_metrics["mae"], current_metrics["mae"])

    report = {"new_version": new, "current_version": current, "new": new_metrics,
              "current": current_metrics, "mae_limit": limit, "passed": passed,
              "test_from": str(test_rows["date"].min().date()),
              "test_to": str(test_rows["date"].max().date())}
    os.makedirs(os.path.dirname(REPORT_FILE) or ".", exist_ok=True)
    with open(REPORT_FILE, "w") as f:
        json.dump(report, f, indent=2)
    log("quality_gate", **report)

    if not passed:
        # The current model keeps running (FR-M6)
        log("quality_gate_failed", kept=current)
        sys.exit(1)
    promote(new)
    log("model_promoted", version=new)
