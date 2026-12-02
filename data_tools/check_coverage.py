import os
import time

import pandas as pd
import requests
from dotenv import load_dotenv

HISTORY_URL = "https://api.purpleair.com/v1/sensors/{sensor_index}/history"
SENSORS_FILE = "data/bengaluru_sensors.csv"
OUTPUT_FILE = "data/coverage.csv"
YEARS = [2021, 2022]
MIN_DAYS = 292  # 80% of 365

load_dotenv()
API_KEY = os.getenv("PURPLEAIR_API_KEY")
if not API_KEY:
    raise SystemExit("PURPLEAIR_API_KEY is missing. Add it to .env")


def count_days_with_data(sensor_index, year):
    start = pd.Timestamp(f"{year}-01-01", tz="Asia/Kolkata")
    end = pd.Timestamp(f"{year + 1}-01-01", tz="Asia/Kolkata")
    params = {
        "fields": "pm2.5_atm",
        "average": 1440,
        "start_timestamp": int(start.timestamp()),
        "end_timestamp": int(end.timestamp()),
    }
    url = HISTORY_URL.format(sensor_index=sensor_index)
    response = requests.get(url, headers={"X-API-Key": API_KEY}, params=params, timeout=30)
    response.raise_for_status()
    rows = response.json()["data"]
    days = [row for row in rows if row[1] is not None]
    return len(days)


def registered_for_year(sensor, year):
    start = pd.Timestamp(f"{year}-01-01", tz="Asia/Kolkata")
    end = pd.Timestamp(f"{year}-12-31 23:59", tz="Asia/Kolkata")
    return sensor["date_created"] <= start and sensor["last_seen"] >= end


if __name__ == "__main__":
    sensors = pd.read_csv(SENSORS_FILE, parse_dates=["date_created", "last_seen"])
    candidates = sensors[
        sensors.apply(lambda s: any(registered_for_year(s, y) for y in YEARS), axis=1)
    ]
    print(f"Checking {len(candidates)} sensors for {YEARS}")

    results = []
    for i, (_, sensor) in enumerate(candidates.iterrows(), start=1):
        row = {
            "sensor_index": sensor["sensor_index"],
            "name": sensor["name"],
            "latitude": sensor["latitude"],
            "longitude": sensor["longitude"],
        }
        for year in YEARS:
            try:
                row[f"days_{year}"] = count_days_with_data(sensor["sensor_index"], year)
            except requests.RequestException as error:
                print(f"  sensor {sensor['sensor_index']} {year}: {error}")
                row[f"days_{year}"] = None
            time.sleep(1)
        print(f"{i}/{len(candidates)} {row['name']}: "
              + ", ".join(f"{y}={row[f'days_{y}']}" for y in YEARS))
        results.append(row)

    coverage = pd.DataFrame(results)
    coverage.to_csv(OUTPUT_FILE, index=False)
    print(f"Saved {OUTPUT_FILE}")

    for year in YEARS:
        good = coverage[coverage[f"days_{year}"] >= MIN_DAYS]
        print(f"Sensors with at least {MIN_DAYS} days in {year}: {len(good)}")
