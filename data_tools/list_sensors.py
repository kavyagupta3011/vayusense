import os

import pandas as pd
import requests
from dotenv import load_dotenv

URL = "https://api.purpleair.com/v1/sensors"
OUTPUT_FILE = "data/bengaluru_sensors.csv"

# Outdoor sensors of any age inside a box around Bengaluru
PARAMS = {
    "fields": "name,latitude,longitude,date_created,last_seen",
    "location_type": 0,
    "max_age": 0,
    "nwlat": 13.20,
    "nwlng": 77.35,
    "selat": 12.75,
    "selng": 77.85,
}

load_dotenv()
API_KEY = os.getenv("PURPLEAIR_API_KEY")
if not API_KEY:
    raise SystemExit("PURPLEAIR_API_KEY is missing. Add it to .env")

response = requests.get(URL, headers={"X-API-Key": API_KEY}, params=PARAMS, timeout=30)
response.raise_for_status()
result = response.json()

sensors = pd.DataFrame(result["data"], columns=result["fields"])

for col in ["date_created", "last_seen"]:
    sensors[col] = pd.to_datetime(sensors[col], unit="s", utc=True).dt.tz_convert("Asia/Kolkata")

sensors = sensors.sort_values("sensor_index")
os.makedirs("data", exist_ok=True)
sensors.to_csv(OUTPUT_FILE, index=False)
print(f"Saved {len(sensors)} sensors to {OUTPUT_FILE}")

for year in [2021, 2022]:
    start = pd.Timestamp(f"{year}-01-01", tz="Asia/Kolkata")
    end = pd.Timestamp(f"{year}-12-31 23:59", tz="Asia/Kolkata")
    full_year = sensors[(sensors["date_created"] <= start) & (sensors["last_seen"] >= end)]
    print(f"Registered for all of {year}: {len(full_year)}")
