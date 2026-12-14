#!/usr/bin/env bash
# Shows how far the replay has got, and which sensors have sent spoofed readings.
# The mode column is only shown here for the demo; the trust gate never reads it (FR-T7).
set -euo pipefail
NS=vayusense

kubectl -n "$NS" exec deploy/ingest -- python -c "
import sqlite3
db = sqlite3.connect('/data/vayusense.db')
count, first, last = db.execute('SELECT COUNT(*), MIN(ts), MAX(ts) FROM readings').fetchone()
print(f'Readings: {count}, from {first} to {last}')
rows = db.execute(\"SELECT sensor_id, COUNT(*), MIN(ts) FROM readings WHERE mode = 'spoofed' GROUP BY sensor_id\").fetchall()
for sensor_id, n, since in rows:
    print(f'Sensor {sensor_id}: {n} spoofed readings since {since}')
if not rows:
    print('No spoofed readings yet')
"
