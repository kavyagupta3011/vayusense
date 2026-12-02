import math

import pandas as pd

COVERAGE_FILE = "data/coverage.csv"
SENSORS_OUT = "data_tools/selected_sensors.csv"
STATIONS_OUT = "data_tools/selected_stations.csv"
YEAR = 2022
MIN_DAYS = 292

# Official stations with good hourly PM2.5 in 2022 (checked in the CPCB data repository).
# Coordinates from OpenAQ (see find_stations.py). cpcb_site is the id in the CPCB file names.
STATIONS = {
    "Hebbal": {"cpcb_site": 1554, "latitude": 13.029152, "longitude": 77.585901},
    "Bapuji Nagar": {"cpcb_site": 1553, "latitude": 12.951913, "longitude": 77.539784},
    "Hombegowda Nagar": {"cpcb_site": 1555, "latitude": 12.938539, "longitude": 77.590100},
}

# Chosen areas: 3 sensors that are close to each other, and the station used for that area
AREAS = {
    "north": {"station": "Hebbal", "sensors": [48743, 48951, 42325]},
    "west": {"station": "Bapuji Nagar", "sensors": [32289, 42347, 48927]},
    "central": {"station": "Hebbal", "sensors": [35653, 42727, 48691]},
    "south_central": {"station": "Hombegowda Nagar", "sensors": [48955, 48855, 49097]},
}


def distance_km(lat1, lon1, lat2, lon2):
    # Haversine formula: distance between two points on Earth
    r = 6371
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


coverage = pd.read_csv(COVERAGE_FILE).set_index("sensor_index")

rows = []
for area, info in AREAS.items():
    station = STATIONS[info["station"]]
    for sensor_id in info["sensors"]:
        sensor = coverage.loc[sensor_id]
        days = int(sensor[f"days_{YEAR}"])
        if days < MIN_DAYS:
            raise SystemExit(f"Sensor {sensor_id} has only {days} days in {YEAR}")
        rows.append({
            "sensor_index": sensor_id,
            "name": sensor["name"],
            "area": area,
            "latitude": sensor["latitude"],
            "longitude": sensor["longitude"],
            f"days_{YEAR}": days,
            "station": info["station"],
            "station_distance_km": round(distance_km(
                sensor["latitude"], sensor["longitude"],
                station["latitude"], station["longitude"]), 1),
        })

selected = pd.DataFrame(rows)
selected.to_csv(SENSORS_OUT, index=False)
print(selected.to_string(index=False))
print(f"\nSaved {len(selected)} sensors to {SENSORS_OUT}")

stations = pd.DataFrame([{"station": name, **info} for name, info in STATIONS.items()])
stations.to_csv(STATIONS_OUT, index=False)
print(f"Saved {len(stations)} stations to {STATIONS_OUT}")
