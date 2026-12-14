# Data tools

Scripts that create the project's data. Run them once, in this order, from the project folder with the venv active. The data files are saved in `data/`, which is not in Git.

## Sources

- **PurpleAir API**: 12 low-cost sensors in Bengaluru, hourly, 2022. Needs the PurpleAir key (see API keys below).
- **CPCB Data Repository** (airquality.cpcb.gov.in/ccr → Data → CAAQMS Data Repository): 3 official stations, hourly, 2022. Downloaded by hand.
- **OpenAQ API**: only used to find the official stations and their locations. Needs the OpenAQ key (see API keys below).

## API keys

The keys are kept in Vault at `secret/vayusense/data-apis` (`purpleair_api_key`, `openaq_api_key`).
The scripts read them through `vault_keys.py` with a short token that may only read this path (policy `data-tools`):

```bash
read -s -p "Vault root token: " VT; echo
export VAULT_TOKEN=$(docker exec -e VAULT_TOKEN="$VT" vault vault token create -policy=data-tools -ttl=1h -field=token)
unset VT
python data_tools/find_stations.py     # prints "OPENAQ_API_KEY read from Vault"
```

Without `VAULT_TOKEN`, or if Vault can't be reached, the scripts fall back to `PURPLEAIR_API_KEY` / `OPENAQ_API_KEY` in `.env` (see `.env.example`).

## Scripts

| Order | Script | What it does | Output |
|---|---|---|---|
| 1 | `list_sensors.py` | Lists outdoor PurpleAir sensors in a box around Bengaluru | `data/bengaluru_sensors.csv` |
| 2 | `check_coverage.py` | Counts days with data in 2021 and 2022 per sensor | `data/coverage.csv` |
| 3 | `find_stations.py` | Lists official PM2.5 stations on OpenAQ | printed only |
| 4 | `choose_sensors.py` | Records the chosen 12 sensors in 4 areas and 3 stations | `selected_sensors.csv`, `selected_stations.csv` (in this folder, in Git) |
| 5 | `download_purpleair.py` | Downloads hourly data for the 12 sensors | `data/sensors/<sensor_id>.csv` |
| - | (by hand) | Download 2022 hourly files for Hebbal, Bapuji Nagar and Hombegowda Nagar from the CPCB Data Repository | `data/cpcb_raw/` |
| 6 | `clean_cpcb.py` | Keeps time and PM2.5 from the CPCB files | `data/stations/<station>.csv` |
| 7 | `label_faults.py` | Marks faulty sensor hours with 4 rules | `data/labelled/<sensor_id>.csv` |

## Data files

| File | Columns |
|---|---|
| `data/sensors/<sensor_id>.csv` | ts, pm25_a, pm25_b, humidity, temperature |
| `data/stations/<station>.csv` | ts, pm25 |
| `data/labelled/<sensor_id>.csv` | ts, pm25_a, pm25_b, humidity, temperature, is_fault, fault_type |

- All times are hourly, in Indian time (+05:30).
- PM2.5 is in µg/m³. Temperature is in °F and humidity in % (as sent by PurpleAir).
- PurpleAir hours are moved to the next full hour in `label_faults.py`, so they match CPCB hours.
- The fault labels are only used to check the trust gate. The gate itself never reads them.

## Notes

- 2022 was chosen because 31 sensors had data on at least 80% of days, against 17 in 2021.
- OpenAQ's 2022 station data was incomplete (November and December missing), so station data comes from CPCB.
- City Railway Station was not used: it has no PM2.5 in 2022.
- The full PurpleAir download costs about 600,000 points. The download script skips sensors that are already saved.
