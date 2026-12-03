import json

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

import api
import quality_gate
import train
from features import AREAS, FEATURES
from quality_gate import promote

AREA_NAMES = ["central", "north", "south_central", "west"]


def small_model():
    rng = np.random.default_rng(0)
    rows = pd.DataFrame({col: rng.uniform(10, 80, 200) for col in FEATURES if col != "area"})
    rows["area"] = pd.Categorical(rng.choice(AREAS, 200), categories=AREAS)
    rows["target"] = rows["station_pm25"]
    return train.train(rows)


def latest_rows():
    # One made-up day for the four areas, instead of reading the real data
    rows = pd.DataFrame({col: [20.0, 40.0, 70.0, 100.0] for col in FEATURES if col != "area"})
    rows["area"] = pd.Categorical(AREA_NAMES, categories=AREAS)
    rows["date"] = pd.Timestamp("2022-12-31")
    return rows


@pytest.fixture
def setup(tmp_path, monkeypatch):
    models = tmp_path / "models"
    monkeypatch.setattr(quality_gate, "MODELS_DIR", str(models))
    monkeypatch.setattr(quality_gate, "CURRENT_FILE", str(models / "current.json"))
    monkeypatch.setattr(api, "TRUST_REPORT", str(tmp_path / "trust_report.json"))
    monkeypatch.setattr(api, "BUILD_NUMBER", "42")
    calls = {"latest_rows": 0}

    def counted_latest_rows():
        calls["latest_rows"] += 1
        return latest_rows()

    monkeypatch.setattr(api, "latest_rows", counted_latest_rows)
    monkeypatch.setattr(api, "cache", {"model": None, "version": None, "forecast": None, "rows": None,
                                       "made_at": 0.0})
    return {"tmp": tmp_path, "models": models, "calls": calls, "client": TestClient(api.app)}


def add_model(setup, version):
    folder = setup["models"] / version
    folder.mkdir(parents=True)
    small_model().booster_.save_model(str(folder / "model.txt"))
    promote(version)


# No model yet

@pytest.mark.parametrize("path", ["/health", "/forecast", "/", "/batch-forecast"])
def test_every_endpoint_says_503_without_a_model(setup, path):
    assert setup["client"].get(path).status_code == 503


# Health (FR-A1)

def test_health_is_ok_with_a_model(setup):
    add_model(setup, "v5")
    r = setup["client"].get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "model_version": "v5"}


def test_new_model_is_picked_up_without_restart(setup):
    add_model(setup, "v5")
    setup["client"].get("/health")
    add_model(setup, "v6")
    assert setup["client"].get("/health").json()["model_version"] == "v6"


# Forecast (FR-A2)

def test_forecast_has_all_four_areas(setup):
    add_model(setup, "v5")
    f = setup["client"].get("/forecast").json()
    assert f["model_version"] == "v5"
    assert f["build"] == "42"
    assert f["forecast_date"] == "2023-01-01"
    assert [a["area"] for a in f["areas"]] == AREA_NAMES
    for a in f["areas"]:
        assert isinstance(a["pm25"], float)
        assert a["aqi_category"] in ["Good", "Satisfactory", "Moderate", "Poor", "Very Poor", "Severe"]


def test_forecast_is_cached(setup):
    add_model(setup, "v5")
    setup["client"].get("/forecast")
    setup["client"].get("/forecast")
    assert setup["calls"]["latest_rows"] == 1


# Dashboard (FR-A3)

def test_dashboard_shows_areas_model_and_build(setup):
    add_model(setup, "v5")
    r = setup["client"].get("/")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]
    for text in ["North", "South Central", "Model v5", "Build 42", "2023-01-01"]:
        assert text in r.text


# Trust report (FR-A4)

def test_trust_is_404_without_a_report(setup):
    assert setup["client"].get("/trust").status_code == 404


def test_trust_returns_the_report(setup):
    report = {"trusted_count": 9, "sensors": [{"sensor_id": 35653, "status": "not_trusted"}]}
    (setup["tmp"] / "trust_report.json").write_text(json.dumps(report))
    assert setup["client"].get("/trust").json() == report


# Batch forecast (FR-A5)

def test_batch_forecast_predicts_many_rows(setup):
    add_model(setup, "v5")
    r = setup["client"].get("/batch-forecast", params={"rows": 1000})
    assert r.status_code == 200
    assert r.json()["rows"] == 1000


# Request logs (FR-A6)

def test_every_request_is_logged_as_json(setup, capsys):
    setup["client"].get("/trust")
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines() if '"request"' in line]
    assert lines[-1]["path"] == "/trust"
    assert lines[-1]["status"] == 404
    assert lines[-1]["duration_ms"] >= 0
