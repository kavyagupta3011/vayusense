#!/usr/bin/env bash
# Starts the live spoofing demo (UC-3) from an empty readings database.
# Without this, restarted sensors replay hours that are already stored, and ingest
# ignores them as repeats, so a spoofed reading would never reach the database.
# Usage: ./k8s/reset_demo.sh [START_DATE]
#   START_DATE is where the replay starts, 2022-11-01 by default. November works well for the
#   demo; in July (monsoon) PM2.5 is so low and jumpy that a 40% drop is often not caught.
#   ./k8s/reset_demo.sh 2022-07-01 goes back to the normal replay from the playback start.
# Run from the project folder. Afterwards: ./k8s/stream_status.sh and ./k8s/spoof.sh
set -euo pipefail
NS=vayusense
START=${1:-2022-11-01}

echo "1. Stop the sensors and ingest"
kubectl -n "$NS" scale deployment -l app=sensor --replicas=0
kubectl -n "$NS" scale deployment ingest --replicas=0
kubectl -n "$NS" wait --for=delete pod -l 'app in (sensor,ingest)' --timeout=180s || true

echo "2. Set every sensor back to real"
kubectl -n "$NS" create configmap sensor-modes \
  --from-file=config/sensor_modes.json --dry-run=client -o yaml | kubectl apply -f -

echo "3. Empty the readings database"
kubectl -n "$NS" apply -f k8s/data-loader.yaml
kubectl -n "$NS" wait --for=condition=Ready pod/data-loader --timeout=180s
kubectl -n "$NS" exec data-loader -- rm -f /data/vayusense.db /data/vayusense.db-wal /data/vayusense.db-shm
kubectl -n "$NS" delete pod data-loader

echo "4. Start ingest, then the sensors (they replay from $START, 2 seconds per hour)"
kubectl -n "$NS" scale deployment ingest --replicas=1
kubectl -n "$NS" rollout status deployment/ingest --timeout=180s
kubectl -n "$NS" set env deployment -l app=sensor START_AT="$START"
kubectl -n "$NS" scale deployment -l app=sensor --replicas=1
kubectl -n "$NS" wait --for=condition=Available deployment -l app=sensor --timeout=300s

echo "Demo reset. Readings are streaming into an empty database."
