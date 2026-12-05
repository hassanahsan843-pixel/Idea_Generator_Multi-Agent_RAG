#!/usr/bin/env bash
# Verdict evaluation (M13) as a Kubernetes Job: labelled ideas -> gateway -> agreement and behaviour checks.
# Fails if a check fails or the result is worse than eval/verdict/baseline.json.
set -euo pipefail
export MSYS_NO_PATHCONV=1
NS=${NS:-idea-validator}
IMAGE=$(kubectl -n "$NS" get deploy gateway -o jsonpath='{.spec.template.spec.containers[0].image}')
files=()
for f in jobs/evaluation/{cases,metrics,run_eval}.py eval/verdict/*.yaml eval/verdict/*.json; do
  [[ -f "$f" && "$f" != */results.json ]] && files+=(--from-file="$f")
done
kubectl -n "$NS" create configmap verdict-eval "${files[@]}" --dry-run=client -o yaml | kubectl apply -f - >/dev/null
kubectl -n "$NS" delete job verdict-eval --ignore-not-found >/dev/null

cat <<EOF | kubectl apply -f - >/dev/null
apiVersion: batch/v1
kind: Job
metadata: { name: verdict-eval, namespace: $NS, labels: { module: m13 } }
spec:
  backoffLimit: 0
  ttlSecondsAfterFinished: 86400
  template:
    metadata: { labels: { app: verdict-eval } }
    spec:
      restartPolicy: Never
      securityContext: { runAsNonRoot: true, runAsUser: 10001 }
      containers:
        - name: eval
          image: $IMAGE
          workingDir: /cfg
          command: ["python", "/cfg/run_eval.py", "--api", "http://gateway:8000"]
          env:
            - { name: EVAL_DIR, value: /cfg }
            - { name: JWT_SECRET, valueFrom: { secretKeyRef: { name: app-secrets, key: JWT_SECRET } } }
          volumeMounts: [{ name: cfg, mountPath: /cfg }]
          resources:
            requests: { cpu: 50m, memory: 96Mi }
            limits: { cpu: 500m, memory: 256Mi }
          securityContext: { allowPrivilegeEscalation: false }
      volumes:
        - name: cfg
          configMap: { name: verdict-eval }
EOF

for _ in $(seq 1 360); do
  s=$(kubectl -n "$NS" get job verdict-eval -o jsonpath='{.status.succeeded}{"/"}{.status.failed}')
  [[ "$s" == 1/* || "$s" == */1 ]] && break
  sleep 10
done
kubectl -n "$NS" logs job/verdict-eval 2>/dev/null | tail -60 || true
[[ "$(kubectl -n "$NS" get job verdict-eval -o jsonpath='{.status.succeeded}')" == "1" ]] || {
  echo "verdict evaluation FAILED"; exit 1; }
echo "verdict evaluation passed"
