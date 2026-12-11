import json

import lightgbm as lgb
import numpy as np
import pandas as pd
import pytest

import features
import quality_gate
import train
from features import FEATURES, build_daily
from quality_gate import current_version, passes, promote
from train import aqi_category, evaluate, next_version, split, trusted_sensors

SENSORS = pd.DataFrame({"sensor_index": [1, 2, 3, 4], "area": ["north", "north", "west", "west"],
                        "station": ["Hebbal", "Hebbal", "Bapuji Nagar", "Bapuji Nagar"]})


# AQI categories (CPCB PM2.5 cut-offs)

@pytest.mark.parametrize("pm25, category", [
    (0, "Good"), (30, "Good"), (30.1, "Satisfactory"), (60, "Satisfactory"), (61, "Moderate"),
    (90, "Moderate"), (91, "Poor"), (120, "Poor"), (121, "Very Poor"), (250, "Very Poor"), (251, "Severe")])
def test_aqi_category_cut_offs(pm25, category):
    assert aqi_category([pm25])[0] == category


# Daily features

@pytest.fixture
def stations(tmp_path, monkeypatch):
    monkeypatch.setattr(features, "STATION_DIR", str(tmp_path))
    hours = pd.date_range("2022-07-01", periods=5 * 24, freq="h", tz="Asia/Kolkata")
    for name, level in [("hebbal", 20.0), ("bapuji_nagar", 40.0)]:
        day = np.arange(len(hours)) // 24  # station value goes up by 1 each day
        pd.DataFrame({"ts": hours, "pm25": level + day}).to_csv(tmp_path / f"{name}.csv", index=False)


def readings(days=5, hours_per_day=24):
    rows = []
    for d in range(days):
        for h in range(hours_per_day):
            ts = pd.Timestamp("2022-07-01", tz="Asia/Kolkata") + pd.Timedelta(days=d, hours=h)
            for sensor_id, value in [(1, 30.0), (2, 34.0), (3, 50.0), (4, 54.0)]:
                rows.append({"sensor_id": sensor_id, "ts": ts, "pm25_a": value, "pm25_b": value,
                             "humidity": 60.0, "temperature": 80.0})
    return pd.DataFrame(rows)


def test_daily_has_one_row_per_area_per_day(stations):
    daily = build_daily(readings(), SENSORS)
    assert len(daily) == 2 * 5
    assert set(FEATURES) <= set(daily.columns)


def test_area_value_is_average_of_its_sensors(stations):
    daily = build_daily(readings(), SENSORS)
    assert daily[daily["area"] == "north"]["area_pm25"].iloc[0] == 32.0
    assert daily[daily["area"] == "west"]["area_pm25"].iloc[0] == 52.0


def test_target_is_tomorrows_station_value(stations):
    north = build_daily(readings(), SENSORS).query("area == 'north'").reset_index()
    assert north.loc[0, "station_pm25"] == 20.0
    assert north.loc[0, "target"] == 21.0
    assert pd.isna(north.loc[4, "target"])  # no tomorrow for the last day


def test_day_with_too_few_hours_is_not_counted(stations):
    data = readings()
    data = data[~((data["ts"].dt.day == 3) & (data["ts"].dt.hour >= 6))]  # only 6 hours on 3 July
    north = build_daily(data, SENSORS).query("area == 'north'").set_index("date")
    assert pd.isna(north.loc["2022-07-03", "area_pm25"])
    assert not pd.isna(north.loc["2022-07-04", "area_pm25"])


def test_broken_hours_are_dropped_before_averaging(stations):
    data = readings()
    data.loc[data["sensor_id"] == 2, "pm25_b"] = 0.0  # sensor 2 has a dead channel B
    north = build_daily(data, SENSORS).query("area == 'north'")
    assert north["area_pm25"].iloc[0] == 30.0  # only sensor 1 is left


def test_area_with_no_trusted_sensors_still_gets_rows(stations):
    # All west sensors left out: west still has its station value, so it still gets a forecast
    data = readings()
    north_only = data[data["sensor_id"].isin([1, 2])]
    west = build_daily(north_only, SENSORS).query("area == 'west'")
    assert len(west) == 5
    assert west["area_pm25"].isna().all()
    assert west["station_pm25"].iloc[0] == 40.0


# Trusted sensors (FR-M3)

def test_untrusted_sensors_are_left_out(tmp_path, monkeypatch):
    report = tmp_path / "trust_report.json"
    report.write_text(json.dumps({"sensors": [{"sensor_id": 1, "status": "trusted"},
                                              {"sensor_id": 2, "status": "not_trusted"}]}))
    monkeypatch.setattr(train, "TRUST_REPORT", str(report))
    assert list(trusted_sensors(SENSORS)["sensor_index"]) == [1, 3, 4]


def test_all_sensors_used_when_there_is_no_report(tmp_path, monkeypatch):
    monkeypatch.setattr(train, "TRUST_REPORT", str(tmp_path / "missing.json"))
    assert len(trusted_sensors(SENSORS)) == 4


# Split and metrics (FR-M4)

def make_daily(days=60):
    dates = pd.date_range("2022-01-01", periods=days)
    daily = pd.DataFrame({"date": dates, "target": np.arange(days, dtype=float)})
    daily.loc[5, "target"] = np.nan
    return daily


def test_split_keeps_last_30_days_for_testing():
    train_rows, test_rows = split(make_daily())
    assert len(test_rows) == 30
    assert train_rows["date"].max() < test_rows["date"].min()
    assert test_rows["date"].max() == pd.Timestamp("2022-03-01")


def test_split_drops_days_without_target():
    train_rows, _ = split(make_daily())
    assert train_rows["target"].notna().all()


class FixedModel:
    # Always gives the same answers, so the metrics are easy to work out by hand
    def __init__(self, answers):
        self.answers = np.array(answers)

    def predict(self, rows):
        return self.answers


def test_metrics():
    test_rows = pd.DataFrame({col: 0 for col in FEATURES}, index=range(3))
    test_rows["target"] = [10.0, 40.0, 100.0]
    metrics = evaluate(FixedModel([12.0, 42.0, 102.0]), test_rows)
    assert metrics["mae"] == 2.0
    assert metrics["rmse"] == 2.0
    assert metrics["aqi_accuracy"] == 1.0  # Good, Satisfactory, Poor all right


def test_aqi_accuracy_counts_wrong_categories():
    test_rows = pd.DataFrame({col: 0 for col in FEATURES}, index=range(3))
    test_rows["target"] = [10.0, 40.0, 100.0]
    # 35 is Satisfactory (should be Good), 65 is Moderate (should be Satisfactory)
    assert evaluate(FixedModel([35.0, 65.0, 100.0]), test_rows)["aqi_accuracy"] == 0.333


def test_model_trains_and_saved_model_gives_same_answers(tmp_path):
    rng = np.random.default_rng(0)
    n = 300
    rows = pd.DataFrame({col: rng.uniform(10, 80, n) for col in FEATURES if col != "area"})
    rows["area"] = pd.Categorical(rng.choice(features.AREAS, n), categories=features.AREAS)
    rows["target"] = rows["station_pm25"] * 0.9 + rng.normal(0, 2, n)
    model = train.train(rows)
    model.booster_.save_model(str(tmp_path / "model.txt"))
    loaded = lgb.Booster(model_file=str(tmp_path / "model.txt"))
    assert np.allclose(model.predict(rows[FEATURES]), loaded.predict(rows[FEATURES]))
    assert evaluate(model, rows)["mae"] < 5


# Versions

def test_version_comes_from_jenkins_build_number(monkeypatch):
    monkeypatch.setenv("BUILD_NUMBER", "42")
    assert next_version() == "v42"


def test_version_counts_up_without_jenkins(tmp_path, monkeypatch):
    monkeypatch.delenv("BUILD_NUMBER", raising=False)
    monkeypatch.setattr(train, "MODELS_DIR", str(tmp_path))
    assert next_version() == "v1"
    (tmp_path / "v1").mkdir()
    (tmp_path / "v7").mkdir()
    assert next_version() == "v8"


# Quality gate (FR-M5, FR-M6)

def test_quality_gate_passes_within_5_percent():
    assert passes(10.0, 10.0)
    assert passes(10.5, 10.0)
    assert passes(8.0, 10.0)


def test_quality_gate_fails_more_than_5_percent_worse():
    assert not passes(10.6, 10.0)


def test_quality_gate_limit_can_be_changed():
    assert passes(10.9, 10.0, max_worse=0.10)
    assert not passes(10.9, 10.0, max_worse=0.05)


def test_promote_and_read_current_version(tmp_path, monkeypatch):
    monkeypatch.setattr(quality_gate, "CURRENT_FILE", str(tmp_path / "current.json"))
    assert current_version() is None
    promote("v3")
    assert current_version() == "v3"
