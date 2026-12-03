import json
import os
import time

import pandas as pd
import paho.mqtt.client as mqtt

SENSOR_ID = int(os.getenv("SENSOR_ID", "48743"))
SENSORS_FILE = os.getenv("SENSORS_FILE", "data_tools/selected_sensors.csv")
DATA_DIR = os.getenv("DATA_DIR", "data/sensors")
START_AT = pd.Timestamp(os.getenv("START_AT", "2022-07-01"), tz="Asia/Kolkata")
SPEED_SECONDS = float(os.getenv("SPEED_SECONDS", "2"))
MQTT_HOST = os.getenv("MQTT_HOST", "localhost")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
MODES_FILE = os.getenv("MODES_FILE", "config/sensor_modes.json")
SPOOF_FACTOR = float(os.getenv("SPOOF_FACTOR", "0.6"))


def find_area(sensor_id):
    sensors = pd.read_csv(SENSORS_FILE).set_index("sensor_index")
    return sensors.loc[sensor_id, "area"]


def load_readings(sensor_id):
    data = pd.read_csv(f"{DATA_DIR}/{sensor_id}.csv", parse_dates=["ts"])
    # Same time alignment as label_faults.py: PurpleAir hours move to the next full hour
    data["ts"] = data["ts"].dt.ceil("h")
    return data[data["ts"] >= START_AT].reset_index(drop=True)


def current_mode():
    # Read the modes file every time, so a change takes effect on the next message
    try:
        with open(MODES_FILE) as f:
            modes = json.load(f)
    except (OSError, json.JSONDecodeError):
        return "real"
    return modes.get(str(SENSOR_ID), modes.get("default", "real"))


def make_message(row, area, mode):
    factor = SPOOF_FACTOR if mode == "spoofed" else 1.0
    return {
        "sensor_id": SENSOR_ID,
        "area": area,
        "ts": row["ts"].isoformat(),
        "pm25_a": round(float(row["pm25_a"]) * factor, 2),
        "pm25_b": round(float(row["pm25_b"]) * factor, 2),
        "humidity": float(row["humidity"]),
        "temperature": float(row["temperature"]),
        "mode": mode,
    }


def connect():
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"sensor-{SENSOR_ID}")
    client.connect(MQTT_HOST, MQTT_PORT)
    client.loop_start()
    return client


if __name__ == "__main__":
    area = find_area(SENSOR_ID)
    readings = load_readings(SENSOR_ID)
    topic = f"vayusense/bengaluru/{area}/{SENSOR_ID}"
    print(f"Sensor {SENSOR_ID} ({area}): {len(readings)} readings, publishing to {topic}", flush=True)

    client = connect()
    previous_ts = None
    previous_mode = None
    info = None
    try:
        for _, row in readings.iterrows():
            if previous_ts is not None:
                # Gaps in the real data become silence of the same (scaled) length
                hours = (row["ts"] - previous_ts) / pd.Timedelta("1h")
                time.sleep(hours * SPEED_SECONDS)
            mode = current_mode()
            if mode != previous_mode:
                print(json.dumps({"event": "mode_changed", "sensor_id": SENSOR_ID, "mode": mode}), flush=True)
                previous_mode = mode
            message = make_message(row, area, mode)
            info = client.publish(topic, json.dumps(message), qos=1)
            print(json.dumps({"event": "published", "topic": topic, **message}), flush=True)
            previous_ts = row["ts"]
        # Wait until the last message has really been sent before closing
        if info is not None:
            info.wait_for_publish(timeout=60)
        print(json.dumps({"event": "finished", "sensor_id": SENSOR_ID}), flush=True)
    except KeyboardInterrupt:
        print(json.dumps({"event": "stopped", "sensor_id": SENSOR_ID}), flush=True)
    finally:
        client.loop_stop()
        client.disconnect()
