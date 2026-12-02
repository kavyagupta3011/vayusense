import os
import time

import pandas as pd
import requests
from dotenv import load_dotenv

HISTORY_URL = "https://api.purpleair.com/v1/sensors/{sensor_index}/history"
FIELDS = "pm2.5_atm_a,pm2.5_atm_b,humidity,temperature"
SENSORS_FILE = "data_tools/selected_sensors.csv"
OUTPUT_DIR = "data/sensors"
YEAR = 2022

# Hourly data is limited to 180 days per request, so the year is split into quarters
QUARTERS = [("01-01", "04-01"), ("04-01", "07-01"), ("07-01", "10-01"), ("10-01", "01-01")]

load_dotenv()
API_KEY = os.getenv("PURPLEAIR_API_KEY")
if not API_KEY:
    raise SystemExit("PURPLEAIR_API_KEY is missing. Add it to .env")


def download_chunk(sensor_index, start, end):
    params = {
        "fields": FIELDS,
        "average": 60,
        "start_timestamp": int(start.timestamp()),
        "end_timestamp": int(end.timestamp()),
    }
    url = HISTORY_URL.format(sensor_index=sensor_index)
    for attempt in range(1, 6):
        try:
            response = requests.get(url, headers={"X-API-Key": API_KEY}, params=params, timeout=60)
            response.raise_for_status()
            break
        except (requests.ConnectionError, requests.Timeout) as error:
            if attempt == 5:
                raise
            print(f"  network problem ({error.__class__.__name__}), retrying in 15 s...")
            time.sleep(15)
    result = response.json()
    chunk = pd.DataFrame(result["data"], columns=result["fields"])
    chunk["ts"] = pd.to_datetime(chunk["time_stamp"], unit="s", utc=True).dt.tz_convert("Asia/Kolkata")
    return chunk.drop(columns="time_stamp")


def download_year(sensor_index):
    chunks = []
    for start_md, end_md in QUARTERS:
        end_year = YEAR + 1 if end_md == "01-01" else YEAR
        start = pd.Timestamp(f"{YEAR}-{start_md}", tz="Asia/Kolkata")
        end = pd.Timestamp(f"{end_year}-{end_md}", tz="Asia/Kolkata")
        chunks.append(download_chunk(sensor_index, start, end))
        time.sleep(1)
    chunks = [c for c in chunks if not c.empty]
    data = pd.concat(chunks).drop_duplicates("ts").sort_values("ts")
    data = data.rename(columns={"pm2.5_atm_a": "pm25_a", "pm2.5_atm_b": "pm25_b"})
    return data[["ts", "pm25_a", "pm25_b", "humidity", "temperature"]]


if __name__ == "__main__":
    sensors = pd.read_csv(SENSORS_FILE)
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    for _, sensor in sensors.iterrows():
        path = f"{OUTPUT_DIR}/{sensor['sensor_index']}.csv"
        if os.path.exists(path):
            print(f"{sensor['sensor_index']} {sensor['name']}: already downloaded, skipping")
            continue
        data = download_year(sensor["sensor_index"])
        data.to_csv(path, index=False)
        print(f"{sensor['sensor_index']} {sensor['name']} ({sensor['area']}): {len(data)} rows saved")
