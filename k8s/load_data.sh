#!/usr/bin/env bash
# Copies the sensor files, station files and current models onto the PVCs.
# The readings database is not copied: the cluster starts with an empty one.
# Run from the project folder, after: kubectl apply -f k8s/storage.yaml
set -euo pipefail
NS=vayusense

kubectl -n "$NS" apply -f k8s/data-loader.yaml
kubectl -n "$NS" wait --for=condition=Ready pod/data-loader --timeout=180s

# Pack on the laptop, unpack inside the pod
tar cf - -C data sensors stations | kubectl -n "$NS" exec -i data-loader -- tar xf - -C /data
tar cf - -C artifacts models trust_report.json | kubectl -n "$NS" exec -i data-loader -- tar xf - -C /artifacts

# The app containers run as user 1000
kubectl -n "$NS" exec data-loader -- chown -R 1000:1000 /data /artifacts
kubectl -n "$NS" exec data-loader -- du -sh /data/sensors /data/stations /artifacts/models

kubectl -n "$NS" delete pod data-loader
echo "Data loaded."
