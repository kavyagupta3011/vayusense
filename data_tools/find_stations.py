import os

import requests
from dotenv import load_dotenv

LOCATIONS_URL = "https://api.openaq.org/v3/locations"

# Same box as for PurpleAir: min longitude, min latitude, max longitude, max latitude
BBOX = "77.35,12.75,77.85,13.20"
PM25 = 2

load_dotenv()
API_KEY = os.getenv("OPENAQ_API_KEY")
if not API_KEY:
    raise SystemExit("OPENAQ_API_KEY is missing. Add it to .env")

params = {"bbox": BBOX, "parameters_id": PM25, "limit": 1000}
response = requests.get(LOCATIONS_URL, headers={"X-API-Key": API_KEY}, params=params, timeout=30)
response.raise_for_status()
locations = response.json()["results"]

print("Locations with PM2.5:", len(locations))
for loc in locations:
    pm25_sensor = next(s["id"] for s in loc["sensors"] if s["parameter"]["id"] == PM25)
    first = (loc.get("datetimeFirst") or {}).get("local", "")[:10]
    last = (loc.get("datetimeLast") or {}).get("local", "")[:10]
    print(loc["id"], "|", loc["name"], "|", "monitor" if loc["isMonitor"] else "low-cost",
          "|", loc["provider"]["name"], "| PM2.5 sensor", pm25_sensor, "|", first, "to", last)


DAYS_URL = "https://api.openaq.org/v3/sensors/{sensor_id}/days"
YEAR = 2022


def count_days_with_data(sensor_id, year):
    params = {"date_from": f"{year}-01-01", "date_to": f"{year + 1}-01-01", "limit": 1000}
    url = DAYS_URL.format(sensor_id=sensor_id)
    response = requests.get(url, headers={"X-API-Key": API_KEY}, params=params, timeout=30)
    response.raise_for_status()
    days = [d for d in response.json()["results"] if d["value"] is not None]
    return len(days)


print(f"\nOfficial monitors covering all of {YEAR}:")
for loc in locations:
    first = (loc.get("datetimeFirst") or {}).get("local", "")[:10]
    last = (loc.get("datetimeLast") or {}).get("local", "")[:10]
    if loc["isMonitor"] and first <= f"{YEAR}-01-01" and last >= f"{YEAR}-12-31":
        pm25_sensor = next(s["id"] for s in loc["sensors"] if s["parameter"]["id"] == PM25)
        days = count_days_with_data(pm25_sensor, YEAR)
        lat, lon = loc["coordinates"]["latitude"], loc["coordinates"]["longitude"]
        print(loc["id"], "|", loc["name"], "| sensor", pm25_sensor, "|", days, "days |", lat, lon)
