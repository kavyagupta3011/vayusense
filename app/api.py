import json
import os
import sys
import time

import numpy as np
import pandas as pd
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "ml"))
from features import FEATURES, SENSORS_FILE, build_daily, load_readings  # noqa: E402
from quality_gate import current_version, load_model  # noqa: E402
from train import TRUST_REPORT, aqi_category, trusted_sensors  # noqa: E402

BUILD_NUMBER = os.getenv("BUILD_NUMBER", "local")
CACHE_SECONDS = int(os.getenv("CACHE_SECONDS", "60"))
# CPCB colours for each AQI category
COLOURS = {"Good": "#00b050", "Satisfactory": "#92d050", "Moderate": "#ffff00",
           "Poor": "#ff9900", "Very Poor": "#ff0000", "Severe": "#c00000"}

app = FastAPI(title="VayuSense")
cache = {"model": None, "version": None, "forecast": None, "rows": None, "made_at": 0.0}


def log(event, **fields):
    print(json.dumps({"event": event, **fields}, default=str), flush=True)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    # One JSON line per request (FR-A6)
    start = time.perf_counter()
    response = await call_next(request)
    log("request", method=request.method, path=request.url.path, status=response.status_code,
        duration_ms=round((time.perf_counter() - start) * 1000, 1))
    return response


def get_model():
    # Load the current model, and load it again if the quality gate promoted a new one
    version = current_version()
    if version and version != cache["version"]:
        cache["model"], cache["version"], cache["forecast"] = load_model(version), version, None
        log("model_loaded", version=version)
    return cache["model"]


def latest_rows():
    # Daily features from the trusted sensors
    all_sensors = pd.read_csv(SENSORS_FILE)
    sensors = trusted_sensors(all_sensors)
    # All sensors for the areas, trusted ones for the readings
    daily = build_daily(load_readings(sensors), all_sensors)
    # The newest day for every area. LightGBM can still predict if some sensor values are missing
    rows = daily[daily["date"] == daily["date"].max()]
    return rows.sort_values("area")


def make_forecast():
    model = get_model()
    if cache["forecast"] and time.time() - cache["made_at"] < CACHE_SECONDS:
        return cache["forecast"]
    rows = latest_rows()
    cache["rows"] = rows
    pm25 = model.predict(rows[FEATURES])
    forecast = {
        "model_version": cache["version"],
        "build": BUILD_NUMBER,
        "forecast_date": str((rows["date"].max() + pd.Timedelta(days=1)).date()),
        "areas": [{"area": a, "pm25": round(float(p), 1), "aqi_category": c}
                  for a, p, c in zip(rows["area"].astype(str), pm25, aqi_category(pm25))],
    }
    cache["forecast"], cache["made_at"] = forecast, time.time()
    return forecast


@app.get("/health")
def health():
    # Ready only when a model is loaded (FR-A1)
    if get_model() is None:
        return JSONResponse({"status": "no model"}, status_code=503)
    return {"status": "ok", "model_version": cache["version"]}


@app.get("/forecast")
def forecast():
    if get_model() is None:
        return JSONResponse({"error": "no model yet"}, status_code=503)
    return make_forecast()


@app.get("/trust")
def trust():
    if not os.path.exists(TRUST_REPORT):
        return JSONResponse({"error": "no trust report yet"}, status_code=404)
    with open(TRUST_REPORT) as f:
        return json.load(f)


@app.get("/batch-forecast")
def batch_forecast(rows: int = 200000):
    # Heavy on purpose, so a load test can make the HPA add pods (FR-A5)
    model = get_model()
    if model is None:
        return JSONResponse({"error": "no model yet"}, status_code=503)
    make_forecast()
    base = cache["rows"]
    batch = base.loc[base.index.repeat(max(1, rows // len(base)))].copy()
    noise = np.random.default_rng().normal(1, 0.1, len(batch))
    for col in ["area_pm25", "area_pm25_yesterday", "area_pm25_3day", "station_pm25"]:
        batch[col] = batch[col] * noise
    pm25 = model.predict(batch[FEATURES])
    return {"rows": len(batch), "mean_pm25": round(float(pm25.mean()), 1)}


@app.get("/", response_class=HTMLResponse)
def dashboard():
    if get_model() is None:
        return HTMLResponse("<h1>VayuSense</h1><p>No model yet.</p>", status_code=503)
    f = make_forecast()
    cards = "".join(
        f'<div class="card" style="border-top: 8px solid {COLOURS[a["aqi_category"]]}">'
        f'<h2>{a["area"].replace("_", " ").title()}</h2>'
        f'<p class="pm">{a["pm25"]} <span>µg/m³</span></p>'
        f'<p>{a["aqi_category"]}</p></div>'
        for a in f["areas"])
    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>VayuSense</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
body {{ font-family: sans-serif; margin: 2rem; background: #f5f5f5; color: #222; }}
.cards {{ display: flex; gap: 1rem; flex-wrap: wrap; }}
.card {{ background: white; padding: 1rem 1.5rem; border-radius: 8px; min-width: 180px; }}
.pm {{ font-size: 2rem; font-weight: bold; margin: 0.5rem 0; }}
.pm span {{ font-size: 1rem; font-weight: normal; }}
footer {{ margin-top: 2rem; color: #666; }}
</style></head>
<body>
<h1>VayuSense: PM2.5 forecast for {f["forecast_date"]}</h1>
<div class="cards">{cards}</div>
<footer>Model {f["model_version"]} · Build {f["build"]}</footer>
</body></html>"""
