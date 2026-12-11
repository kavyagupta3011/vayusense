#!/usr/bin/env bash
# Sets sensors to real or spoofed by changing the sensor-modes ConfigMap (FR-S5).
# The sensor pods see the change within about a minute, without a restart.
# Usage: ./k8s/spoof.sh spoofed 48951 48691 49097
#        ./k8s/spoof.sh real 48951
# To set every sensor back to real: ./k8s/configmaps.sh
set -euo pipefail
NS=vayusense

mode=${1:-}
if [[ "$mode" != "real" && "$mode" != "spoofed" ]] || [[ $# -lt 2 ]]; then
  echo "Usage: $0 real|spoofed SENSOR_ID [SENSOR_ID ...]"
  exit 1
fi
shift

modes=$(kubectl -n "$NS" get configmap sensor-modes -o jsonpath='{.data.sensor_modes\.json}')
for id in "$@"; do
  modes=$(echo "$modes" | sed "s/\"$id\": \"[a-z]*\"/\"$id\": \"$mode\"/")
done

echo "$modes" | kubectl -n "$NS" create configmap sensor-modes \
  --from-file=sensor_modes.json=/dev/stdin --dry-run=client -o yaml | kubectl apply -f -
echo "$modes"
