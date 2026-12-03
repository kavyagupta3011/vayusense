import json
import math
import os
import sqlite3
from datetime import datetime, timezone

import paho.mqtt.client as mqtt

MQTT_HOST = os.getenv("MQTT_HOST", "localhost")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
TOPIC = os.getenv("MQTT_TOPIC", "vayusense/bengaluru/+/+")
DB_PATH = os.getenv("DB_PATH", "data/vayusense.db")
NUMBER_FIELDS = ["pm25_a", "pm25_b", "humidity", "temperature"]

def log(event, **fields):
    print(json.dumps({"event": event, **fields}), flush=True)

def open_db():
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    db = sqlite3.connect(DB_PATH)
    # WAL makes each save much faster, and lets the trust gate read while we write
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA synchronous=NORMAL")
    # One row per sensor per hour, so a repeated message is ignored
    db.execute("""
        CREATE TABLE IF NOT EXISTS readings (
            sensor_id   INTEGER NOT NULL,
            area        TEXT NOT NULL,
            ts          TEXT NOT NULL,
            pm25_a      REAL,
            pm25_b      REAL,
            humidity    REAL,
            temperature REAL,
            mode        TEXT,
            received_at TEXT NOT NULL,
            PRIMARY KEY (sensor_id, ts)
        )
    """)
    db.commit()
    return db

def parse_message(topic, payload):
    # Only checks the message is well formed. Odd values are left for the trust gate
    try:
        data = json.loads(payload)
    except ValueError:
        raise ValueError("not valid JSON") from None
    if not isinstance(data, dict):
        raise ValueError("not a JSON object")

    missing = [k for k in ["sensor_id", "area", "ts", *NUMBER_FIELDS] if k not in data]
    if missing:
        raise ValueError(f"missing fields: {', '.join(missing)}")

    # The topic must match the message, so a sensor can't post as another one
    _, _, area, sensor_id = topic.split("/")
    if not sensor_id.isdigit() or str(data["sensor_id"]) != sensor_id or data["area"] != area:
        raise ValueError("topic does not match message")

    try:
        ts = datetime.fromisoformat(data["ts"])
    except (TypeError, ValueError):
        raise ValueError("bad timestamp") from None
    if ts.tzinfo is None:
        raise ValueError("timestamp has no timezone")

    values = {}
    for field in NUMBER_FIELDS:
        value = data[field]
        if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float))):
            raise ValueError(f"{field} is not a number")
        # Missing readings (NaN) are stored as NULL
        values[field] = float(value) if value is not None and math.isfinite(value) else None

    return {"sensor_id": int(sensor_id), "area": area, "ts": ts.isoformat(),
            **values, "mode": data.get("mode")}

def on_connect(client, db, flags, reason_code, properties):
    log("connected", host=MQTT_HOST, topic=TOPIC, reason=str(reason_code))
    # Subscribe here so it happens again after a reconnect
    client.subscribe(TOPIC, qos=1)

def on_message(client, db, msg):
    try:
        r = parse_message(msg.topic, msg.payload)
    except ValueError as e:
        log("rejected", topic=msg.topic, reason=str(e))
        return
    row = (r["sensor_id"], r["area"], r["ts"], r["pm25_a"], r["pm25_b"],
           r["humidity"], r["temperature"], r["mode"],
           datetime.now(timezone.utc).isoformat())
    try:
        cur = db.execute("INSERT OR IGNORE INTO readings VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", row)
        db.commit()
    except sqlite3.Error as e:
        log("db_error", topic=msg.topic, reason=str(e))
        return
    event = "saved" if cur.rowcount == 1 else "duplicate"
    log(event, sensor_id=r["sensor_id"], ts=r["ts"])

if __name__ == "__main__":
    db = open_db()
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="ingest", userdata=db)
    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(MQTT_HOST, MQTT_PORT)
    try:
        client.loop_forever()
    except KeyboardInterrupt:
        log("stopped")
    finally:
        db.close()
