#!/usr/bin/env bash
# Creates or updates the ConfigMaps from the files in config/ (FR-K3).
# config/ stays the one place where these settings are written.
# Running it again resets every sensor to what config/sensor_modes.json says.
set -euo pipefail
NS=vayusense

kubectl -n "$NS" create configmap sensor-modes \
  --from-file=config/sensor_modes.json --dry-run=client -o yaml | kubectl apply -f -
kubectl -n "$NS" create configmap thresholds \
  --from-file=config/thresholds.json --dry-run=client -o yaml | kubectl apply -f -

kubectl -n "$NS" get configmap sensor-modes thresholds
