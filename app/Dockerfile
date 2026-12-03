# Build from the project folder: docker build -f app/Dockerfile -t vayusense-app .
# One image for two services:
#   API (default):  uvicorn on port 8000
#   Ingest:         docker run ... vayusense-app python ingest/ingest.py
FROM python:3.10-slim

# Show logs straight away, and do not write .pyc files
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

# LightGBM needs the OpenMP library, which the slim image does not have
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# Packages first, so this slow step is reused when only the code changes.
# Long timeout and retries, because slow Wi-Fi made pip give up
COPY app/requirements.txt app/requirements.txt
RUN pip install --no-cache-dir --timeout 120 --retries 5 -r app/requirements.txt

# The API uses features.py, train.py and quality_gate.py from ml/
COPY ingest/ingest.py ingest/ingest.py
COPY app/api.py app/api.py
COPY ml/features.py ml/train.py ml/quality_gate.py ml/
COPY data_tools/selected_sensors.csv data_tools/selected_sensors.csv

# Not root. Same user id as on the laptop, so mounted files can be shared
RUN useradd --uid 1000 --create-home vayu
USER vayu

# Data and models are mounted here from outside the image
ENV DB_PATH=/data/vayusense.db \
    HISTORY_DIR=/data/sensors \
    STATION_DIR=/data/stations \
    MODELS_DIR=/artifacts/models \
    TRUST_REPORT=/artifacts/trust_report.json \
    MQTT_HOST=mosquitto

EXPOSE 8000
CMD ["uvicorn", "app.api:app", "--host", "0.0.0.0", "--port", "8000"]
