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

## Links

- Docker images: [vayusense-app](https://hub.docker.com/r/kavyagupta3011/vayusense-app),
  [vayusense-sensor](https://hub.docker.com/r/kavyagupta3011/vayusense-sensor),
  [vayusense-ml](https://hub.docker.com/r/kavyagupta3011/vayusense-ml)

## Repository structure

    data_tools/   download, cleaning and fault labelling scripts (run once)
    sensors/      sensor replay
    ingest/       ingest service (MQTT to SQLite)
    app/          forecast API and dashboard
    ml/           trust gate, training, quality gate, offline experiments
    config/       sensor modes (spoof switch) and trust gate thresholds
    tests/        unit tests (pytest)
    k8s/          Kubernetes manifests and helper scripts
    ansible/      site.yml and the roles vault_secrets, deploy_k8s, setup_elk, cleanup
    elk/          Elasticsearch, Logstash and Kibana (Compose), Logstash pipeline, Kibana dashboard
    vault/        Vault setup and policies
    docs/         SRS (versions 1.0 and 1.1), experiment results and screenshots
    Jenkinsfile   the CI/CD pipeline

## Documents

- [Software Requirements Specification, version 1.1](docs/SRS/Vayusense_Srs_v1.1.pdf): the current version, matching the finished project (see its revision history)
- [Software Requirements Specification, version 1.0](docs/SRS/Vayusense_Srs.pdf): the first version, written before development
- [Final project report](docs/report/DeployDev.pdf)
- [Experiment results](docs/results.md)
- [Screenshots](docs/screenshots/): screenshots from every phase, named by phase (p0 to p10)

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

## Running on Kubernetes (Minikube)

Start a cluster just for this project (first time only), then make `vayusense` the default namespace:

    minikube start -p vayusense --driver=docker --cpus=4 --memory=6g --kubernetes-version=v1.35.11
    minikube profile vayusense
    kubectl apply -f k8s/namespace.yaml
    kubectl config set-context --current --namespace=vayusense
    minikube addons enable metrics-server -p vayusense   # CPU numbers for the API autoscaler

Create the storage, copy the sensor files, station files and current model onto it, and create the ConfigMaps:

    kubectl apply -f k8s/storage.yaml
    ./k8s/load_data.sh
    ./k8s/configmaps.sh

Start Mosquitto, the ingest service, the 12 sensors and the API:

    kubectl apply -f k8s/mosquitto.yaml -f k8s/ingest.yaml -f k8s/sensors.yaml -f k8s/api.yaml -f k8s/hpa.yaml
    kubectl get pods

- Dashboard: `minikube service api --url`
- Spoof sensors: `./k8s/spoof.sh spoofed 48951` (back with `./k8s/spoof.sh real 48951` or `./k8s/configmaps.sh`)
- Autoscaling: `./k8s/load_test.sh` sends heavy requests for 3 minutes; watch `kubectl get hpa api -w` go from 2 pods up to 6 and back (use `./k8s/load_test.sh 6 300` for more load)
- Scheduled retrain: the `retrain` CronJob starts the Jenkins job with RETRAIN=true every 10 minutes. It is suspended by default;
  switch it on with `kubectl patch cronjob retrain -p '{"spec":{"suspend":false}}'` and off with `"suspend":true`
  (a deploy switches it off again). Run it once now with `kubectl create job --from=cronjob/retrain retrain-now`
- Retrain once: `kubectl delete job retrain --ignore-not-found && kubectl apply -f k8s/retrain-job.yaml`, then `kubectl logs -f job/retrain`

### Rollout and rollback demo

`./k8s/watch_health.sh` checks `/health` once a second; Ctrl+C prints how many answers were 200 and how many failed.
Keep it running in a second terminal during each demo:

1. Normal rollout: start a Jenkins build. The API pods are replaced one at a time; every answer stays 200.
2. Automatic rollback: `cd ansible && ansible-playbook site.yml --tags deploy -e image_tag=broken -e rollout_timeout=90`.
   The new pods cannot start, Ansible puts the previous tag back, and the old API pods keep answering.
3. Manual rollback: `kubectl rollout history deployment/api` lists the builds; `kubectl rollout undo deployment/api` goes back one.
   Afterwards deploy the current build again with Ansible, so the cluster matches Jenkins.

Stop the cluster with `minikube stop` (data is kept) and start it again with `minikube start`. After every `minikube start`, run the `kubectl config set-context` line again, because it sets the namespace back to default.

### Live spoofing demo (UC-3)

The sensors replay 2022 at 2 seconds per hour, so one 6-hour trust gate window takes 12 seconds
and a day takes 48 seconds. The demo replays November: in July (monsoon) PM2.5 is so low and
jumpy that a 40% drop is often not caught (see section 4 of [docs/results.md](docs/results.md)).
Each step says how long to wait.

1. **Start from an empty readings database**, replaying from 1 November. Restarted sensors replay
   hours that are already stored and ingest ignores repeats, so the demo always starts clean:

       ./k8s/reset_demo.sh
       ./k8s/stream_status.sh        # how far the replay has got

2. **Let the gate learn what is normal.** Wait about 5 minutes (6 days of data, 24 windows).

3. **Attack: spoof one sensor in each of three areas.** Their readings drop by 40% on both channels:

       ./k8s/spoof.sh spoofed 48951 48855 48927
       ./k8s/stream_status.sh        # after about a minute: "Sensor ...: N spoofed readings since ..."

4. **Run the trust gate** (the same Job as the Jenkins Trust gate stage). Wait about 2 minutes, then:

       ML_IMAGE=kavyagupta3011/vayusense-ml:latest BUILD_NUMBER=demo bash k8s/run_step.sh trust-gate python ml/trust_gate.py

   Its log shows `sensor_not_trusted` for 48951, 48855 and 48927 with `failing_check: neighbour`.
   The "Trust gate: sensor status" panel in Kibana and `/trust` on the API show the same.
   A sensor with a real fault in these days is not trusted too (35653 has broken channels from
   mid-November, UC-4).

5. **Retrain** (the same Job as the Jenkins Train stage). It reads the trust report and leaves
   the not-trusted sensors out:

       ML_IMAGE=kavyagupta3011/vayusense-ml:latest BUILD_NUMBER=demo bash k8s/run_step.sh train python ml/train.py

   Its log shows `untrusted_sensors_left_out` with the spoofed sensors. The new model is saved but
   not promoted, because only the quality gate promotes a model.

6. **End the attack**, wait about 1 minute, and run step 4's command again. After 3 good windows in
   a row the sensors are trusted again:

       ./k8s/spoof.sh real 48951 48855 48927

7. **Go back to the normal replay** from the playback start when the demo is over:

       ./k8s/reset_demo.sh 2022-07-01

## CI/CD with Jenkins

The pipeline is the `Jenkinsfile` in this repository. A merge into `main` reaches Jenkins through a GitHub
webhook (ngrok forwards a fixed domain to Jenkins on port 8080), and Jenkins runs:

1. Checkout, then ruff and pytest in a `python:3.10` container
2. With `RETRAIN=true` only: trust gate, training and quality gate, each as a Job in the cluster (`k8s/run_step.sh`)
3. Build the three images, tagged with the build number and `latest`
4. Push them to Docker Hub (`site.yml --tags push`) and deploy them (`site.yml --tags deploy`)
5. Afterwards: an email when a build fails or is fixed, and the cleanup role

GitHub Actions (`.github/workflows/tests.yml`) runs the same ruff and pytest on every pull request; `main` is protected,
so a PR can only be merged when that check passes.

## Starting everything after a reboot

    cd ~/Documents/Spe_Project_Vayusense && source .venv/bin/activate
    minikube start -p vayusense
    kubectl config set-context --current --namespace=vayusense
    docker start vault elasticsearch logstash kibana
    docker exec -it vault vault operator unseal          # if `vault status` says Sealed true
    ngrok http --url=<your ngrok domain> 8080            # in its own terminal, for the webhook

## Deploying with Ansible and Vault

Jenkins deploys through Ansible. Every credential (Docker Hub, Gmail, GitHub token and webhook secret, the Jenkins
trigger token, the PurpleAir and OpenAQ keys, the ELK passwords) is kept in Vault; see `vault/README.md`.

Install Ansible once for every user on the laptop (my user and jenkins):

    sudo bash ansible/install.sh

Start Vault and unseal it after every restart (details in `vault/README.md`):

    docker compose -f vault/docker-compose.yml up -d
    docker exec -it vault vault operator unseal

Deploy a version by hand (the same playbook Jenkins runs):

    cd ansible
    ansible-playbook ping.yml                      # Ansible and the cluster work
    ansible-playbook site.yml --tags deploy -e image_tag=16    # applies k8s/ with tag 16 and waits

| Role | What it does |
|------|--------------|
| `vault_secrets` | Logs in to Vault with the AppRole; logs Docker in to Docker Hub, and fills the `jenkins-trigger` Secret for the retrain CronJob |
| `deploy_k8s` | Applies `k8s/` with the new tag, waits for every rollout, and goes back to the previous tag if one fails |
| `setup_elk` | Starts Elasticsearch, Logstash and Kibana with passwords from Vault, creates the Logstash writer user, loads the dashboard |
| `cleanup` | Removes old image tags (keeps the newest 3 and the deployed one) and Jobs that finished successfully |

Everything runs through one playbook, `ansible/site.yml`, which calls the roles `vault_secrets`, `deploy_k8s`, `setup_elk` and `cleanup`.
Pick a part with `--tags push`, `deploy`, `cleanup` or `elk` (elk only runs when asked for).
The push and deploy parts need `VAULT_ROLE_ID` and `VAULT_SECRET_ID` in the environment; Jenkins sets them from its credentials.
A deploy never resets the `sensor-modes` ConfigMap, so a spoofed sensor stays spoofed.

## Logs with ELK

Filebeat (a DaemonSet in Minikube) → Logstash → Elasticsearch → Kibana. Elasticsearch, Logstash and Kibana
run in Docker on the laptop (`elk/docker-compose.yml`), with security on. Their passwords are made inside
Vault (`secret/vayusense/elk`) and the `setup_elk` role passes them to the containers, so they are never written to a file.

    cd ansible
    read -s VAULT_TOKEN && export VAULT_TOKEN    # the Vault root token
    ansible-playbook site.yml --tags elk         # starts ELK, creates the logstash_writer user, loads the dashboard
    unset VAULT_TOKEN

- Kibana: http://localhost:5601, user `elastic`
  (password: `docker exec vault vault kv get -field=elastic_password secret/vayusense/elk` while logged in to Vault).
  The dashboard **VayuSense overview** (`elk/kibana/dashboard.ndjson`) is loaded by `setup_elk`;
  after changing it in Kibana, export it again (Saved Objects → Export, with related objects) over that file
- Filebeat (`k8s/filebeat.yaml`) reads every vayusense pod's log and adds the pod's Kubernetes details
- Logstash (`elk/logstash/pipeline/vayusense.conf`) unpacks our JSON log lines into `vayu.*`
  (for example `vayu.event`, `vayu.sensor_id`; the API's HTTP status is `vayu.status_code`) and writes them to `filebeat-*`
- `logstash_writer` has the `vayusense_log_writer` role: it can only write to `filebeat-*` indices
- Elasticsearch and Kibana listen only on 127.0.0.1; Logstash only on the laptop's Minikube address, never on Wi-Fi
