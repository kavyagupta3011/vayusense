#!/usr/bin/env bash
# Sends heavy /batch-forecast requests to the API from inside the cluster,
# so the HPA has a reason to add pods (FR-K4).
# Usage: ./k8s/load_test.sh [workers] [seconds]    (default: 4 workers for 180 seconds)
# Watch:  kubectl get hpa api -w
set -euo pipefail
NS=vayusense
WORKERS=${1:-4}
RUN_FOR=${2:-180}

kubectl -n "$NS" delete pod load-test --ignore-not-found --wait
kubectl -n "$NS" run load-test --image=busybox:1.37 --restart=Never --command -- sh -c "
  end=\$((\$(date +%s) + $RUN_FOR))
  for w in \$(seq $WORKERS); do
    while [ \$(date +%s) -lt \$end ]; do
      wget -q -O /dev/null http://api:8000/batch-forecast || true
    done &
  done
  wait
  echo load finished"
echo "Load test started: $WORKERS workers for ${RUN_FOR}s"
echo "Watch it with: kubectl -n $NS get hpa api -w"
