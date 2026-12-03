# Build from the project folder: docker build -f ml/Dockerfile -t vayusense-ml .
# By default it runs the retraining steps in order: trust gate, training, quality gate.
# Each step can also be run on its own, e.g. docker run ... vayusense-ml python ml/train.py
FROM python:3.10-slim

# Show logs straight away, do not write .pyc files, and let apt run without asking
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
ARG DEBIAN_FRONTEND=noninteractive

WORKDIR /app

# LightGBM needs the OpenMP library, which the slim image does not have
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# Packages first, so this slow step is reused when only the code changes.
# Long timeout and retries, because slow Wi-Fi made pip give up
COPY ml/requirements.txt ml/requirements.txt
RUN pip install --no-cache-dir --timeout 120 --retries 5 -r ml/requirements.txt

COPY ml/trust_gate.py ml/features.py ml/train.py ml/quality_gate.py ml/
COPY config/thresholds.json config/thresholds.json
COPY data_tools/selected_sensors.csv data_tools/selected_sensors.csv

# Not root. Same user id as on the laptop, so mounted files can be shared
RUN useradd --uid 1000 --create-home vayu
USER vayu

# Data is read from /data, results are written to /artifacts (both mounted)
ENV DB_PATH=/data/vayusense.db \
    HISTORY_DIR=/data/sensors \
    STATION_DIR=/data/stations \
    MODELS_DIR=/artifacts/models \
    TRUST_REPORT=/artifacts/trust_report.json \
    REPORT_FILE=/artifacts/trust_report.json \
    QUALITY_REPORT=/artifacts/quality_report.json

# Stops at the first step that fails, e.g. too few trusted sensors (FR-T8)
CMD ["sh", "-c", "python ml/trust_gate.py && python ml/train.py && python ml/quality_gate.py"]
