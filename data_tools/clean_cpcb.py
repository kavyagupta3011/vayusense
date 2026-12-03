import glob
import os

import pandas as pd

STATIONS_FILE = "data_tools/selected_stations.csv"
RAW_DIR = "data/cpcb_raw"
OUTPUT_DIR = "data/stations"
PM25_COLUMN = "PM2.5 (µg/m³)"

stations = pd.read_csv(STATIONS_FILE)
os.makedirs(OUTPUT_DIR, exist_ok=True)

for _, station in stations.iterrows():
    matches = glob.glob(f"{RAW_DIR}/Raw_Data_*_site_{station['cpcb_site']}_*.csv")
    if len(matches) != 1:
        raise SystemExit(f"Expected 1 file for {station['station']}, found {len(matches)}")

    raw = pd.read_csv(matches[0])
    clean = pd.DataFrame({
        "ts": pd.to_datetime(raw["Timestamp"]).dt.tz_localize("Asia/Kolkata"),
        "pm25": pd.to_numeric(raw[PM25_COLUMN], errors="coerce"),
    })

    name = station["station"].lower().replace(" ", "_")
    path = f"{OUTPUT_DIR}/{name}.csv"
    clean.to_csv(path, index=False)

    filled = clean["pm25"].notna().mean()
    print(f"{station['station']}: {len(clean)} hours, PM2.5 in {filled:.0%} -> {path}")
