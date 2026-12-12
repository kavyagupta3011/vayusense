#!/usr/bin/env bash
# Checks the API's /health once a second and counts the answers, to show that a
# deploy or rollback causes no failed requests (NFR-R1, NFR-R2).
# Stop with Ctrl+C to see the totals. 000 means no answer within 3 seconds.
# Usage: ./k8s/watch_health.sh [url]
URL=${1:-http://$(minikube -p vayusense ip):30080/health}
declare -A count
total=0

summary() {
  echo
  echo "Checked $URL $total times:"
  for code in "${!count[@]}"; do
    echo "  HTTP $code: ${count[$code]}"
  done
  exit 0
}
trap summary INT

echo "Checking $URL every second (Ctrl+C to stop)"
while true; do
  code=$(curl -s -o /dev/null -m 3 -w '%{http_code}' "$URL")
  count[$code]=$(( ${count[$code]:-0} + 1 ))
  total=$(( total + 1 ))
  echo "$(date +%H:%M:%S) $code"
  sleep 1
done
