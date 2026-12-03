# Build from the project folder: docker build -f sensors/Dockerfile -t vayusense-sensor .
FROM python:3.10-slim

# Show logs straight away, and do not write .pyc files
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

# Packages first, so this slow step is reused when only the code changes.
# Long timeout and retries, because slow Wi-Fi made pip give up
COPY sensors/requirements.txt sensors/requirements.txt
RUN pip install --no-cache-dir --timeout 120 --retries 5 -r sensors/requirements.txt

COPY sensors/replay.py sensors/replay.py
COPY data_tools/selected_sensors.csv data_tools/selected_sensors.csv
COPY config/sensor_modes.json config/sensor_modes.json

# Not root. Same user id as on the laptop, so mounted files can be shared
RUN useradd --uid 1000 --create-home vayu
USER vayu

# The sensor data is mounted here from outside the image
ENV DATA_DIR=/data/sensors \
    MQTT_HOST=mosquitto

CMD ["python", "sensors/replay.py"]
