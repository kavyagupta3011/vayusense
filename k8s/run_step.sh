#!/usr/bin/env bash
# Runs one ML step as a Kubernetes Job and waits for it. Used by the Jenkins RETRAIN stages.
# The data and models stay on the PVCs in the cluster, so the step goes to the data.
# Usage: bash k8s/run_step.sh trust-gate python ml/trust_gate.py
# The exit code is the Job's result, so a failed gate fails the Jenkins stage.
set -euo pipefail
NS=vayusense
NAME=$1
shift
IMAGE=${ML_IMAGE:-kavyagupta3011/vayusense-ml:latest}
JOB="$NAME-${BUILD_NUMBER:-manual}"

# The command as a YAML list, e.g. ["python","ml/train.py"]
CMD=$(printf '"%s",' "$@")
CMD="[${CMD%,}]"

kubectl -n "$NS" delete job "$JOB" --ignore-not-found
cat <<EOF | kubectl apply -f -
apiVersion: batch/v1
kind: Job
metadata:
  name: $JOB
  namespace: $NS
  labels: {app: ml-step, step: $NAME}
spec:
  backoffLimit: 0
  ttlSecondsAfterFinished: 3600
  template:
    metadata:
      labels: {app: ml-step, step: $NAME}
    spec:
      restartPolicy: Never
      securityContext: {runAsNonRoot: true, runAsUser: 1000}
      containers:
        - name: step
          image: $IMAGE
          imagePullPolicy: Always
          command: $CMD
          env:
            - {name: THRESHOLDS_FILE, value: /config/thresholds.json}
          volumeMounts:
            - {name: data, mountPath: /data}
            - {name: artifacts, mountPath: /artifacts}
            - {name: thresholds, mountPath: /config, readOnly: true}
          resources:
            requests: {cpu: 250m, memory: 512Mi}
            limits: {cpu: "2", memory: 1536Mi}
      volumes:
        - {name: data, persistentVolumeClaim: {claimName: vayusense-data}}
        - {name: artifacts, persistentVolumeClaim: {claimName: vayusense-artifacts}}
        - {name: thresholds, configMap: {name: thresholds}}
EOF

# Wait up to 15 minutes for the Job to succeed or fail
succeeded=""
failed=""
for _ in $(seq 1 180); do
  succeeded=$(kubectl -n "$NS" get job "$JOB" -o jsonpath='{.status.succeeded}')
  failed=$(kubectl -n "$NS" get job "$JOB" -o jsonpath='{.status.failed}')
  if [[ "$succeeded" == "1" || "$failed" == "1" ]]; then
    break
  fi
  sleep 5
done

# Show what the step printed in the Jenkins console
kubectl -n "$NS" logs "job/$JOB" || true

if [[ "$succeeded" == "1" ]]; then
  echo "Step $NAME passed"
else
  echo "Step $NAME failed"
  exit 1
fi
