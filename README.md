# VayuSense

Next-day PM2.5 forecasting for 4 areas of Bengaluru using 12 PurpleAir low-cost sensors and 3 official CPCB stations.

Before every retraining, a trust gate checks each sensor and leaves out the ones that are broken or spoofed. A quality gate then makes sure the new model is not worse than the current one.

CSE 816 Software Production Engineering, final project.

## Tech stack

- Python, LightGBM, FastAPI, MQTT (Mosquitto)
- Git, GitHub, GitHub Actions
- Jenkins
- Docker, Docker Compose, Docker Hub
- Kubernetes (Minikube)
- Ansible
- HashiCorp Vault
- ELK (Elasticsearch, Logstash, Kibana) with Filebeat

## Planned structure

    data_tools/   download and fault labelling scripts
    sensors/      sensor replay
    ingest/       ingest service (MQTT to SQLite)
    app/          forecast API
    ml/           trust gate, training, quality gate
    tests/        unit tests
    k8s/          Kubernetes manifests
    ansible/      Ansible roles
    elk/          ELK setup
    vault/        Vault setup
    docs/         SRS and report

## Documents

- [Software Requirements Specification](docs/SRS/Vayusense_Srs.pdf)

## Running locally

Start the MQTT broker (Mosquitto) with Docker:

    docker run -d --name mosquitto -p 1883:1883 eclipse-mosquitto:2 mosquitto -c /mosquitto-no-auth.conf

Stop and start it later with `docker stop mosquitto` and `docker start mosquitto`.

Install the Python packages (inside the venv):

    pip install -r requirements.txt

Start the ingest service. It saves readings to `data/vayusense.db`:

    python ingest/ingest.py

In another terminal, replay one sensor (any id from `data_tools/selected_sensors.csv`):

    SENSOR_ID=48743 python sensors/replay.py

To spoof a sensor while it runs, change its value to `"spoofed"` in `config/sensor_modes.json`.

## Running with Docker Compose

This starts Mosquitto, the ingest service, the API and all 12 sensors. The images contain only code: `data/`, `artifacts/` and `config/` are mounted from this folder.

    docker compose up -d --build

- Dashboard: http://localhost:8000 (if port 8000 is taken, start with `API_PORT=8001 docker compose up -d --build`)
- Faster replay: `SPEED_SECONDS=0.5 docker compose up -d`
- Follow the logs of one service: `docker compose logs -f ingest`
- Spoof a sensor while it runs: change its value to `"spoofed"` in `config/sensor_modes.json`
- Retrain (trust gate, training, quality gate): `docker compose run --rm retrain`

Stop everything:

    docker compose down
