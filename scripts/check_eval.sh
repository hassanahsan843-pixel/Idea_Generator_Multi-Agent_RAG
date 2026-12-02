#!/usr/bin/env bash
# Nightly evaluation (Jenkins timer build): run the retrieval evaluation as a Kubernetes Job against the live KB
# and compare with the stored baseline. Fails if hybrid_rerank drops more than TOLERANCE.
# Runs as its own Job: exec-ing it inside the serving kb pod OOM-killed the KB server (models loaded twice).
# TODO (Hussain, M13): add the verdict evaluation Job here when the harness exists.
set -euo pipefail
export MSYS_NO_PATHCONV=1  # Git Bash on Windows would rewrite /eval paths; no effect on Linux
NS=${NS:-idea-validator}
TOLERANCE=${TOLERANCE:-0.02}
IMAGE=$(kubectl -n "$NS" get deploy kb -o jsonpath='{.spec.template.spec.containers[0].image}')

kubectl -n "$NS" create configmap retrieval-eval \
  --from-file=eval/retrieval/queries.yaml --from-file=eval/retrieval/run_eval.py \
  --from-file=eval/retrieval/baseline.json --dry-run=client -o yaml | kubectl apply -f - >/dev/null
kubectl -n "$NS" delete job retrieval-eval --ignore-not-found >/dev/null

cat <<EOF | kubectl apply -f - >/dev/null
apiVersion: batch/v1
kind: Job
metadata: { name: retrieval-eval, namespace: $NS, labels: { module: m6 } }
spec:
  backoffLimit: 0
  ttlSecondsAfterFinished: 86400
  template:
    metadata: { labels: { app: retrieval-eval } }
    spec:
      restartPolicy: Never
      securityContext: { runAsNonRoot: true, runAsUser: 10001 }
      containers:
        - name: eval
          image: $IMAGE
          envFrom:
            - configMapRef: { name: app-config }
            - secretRef: { name: app-secrets }
          env:
            - { name: PYTHONPATH, value: /app }
            - { name: OMP_NUM_THREADS, value: "2" }
            - { name: TOLERANCE, value: "$TOLERANCE" }
          command: ["sh", "-c"]
          args:
            - |
              mkdir -p /tmp/eval/retrieval /tmp/eval/results && cp /cfg/* /tmp/eval/retrieval/ &&
              python /tmp/eval/retrieval/run_eval.py --modes hybrid hybrid_rerank &&
              python -c "
              import json, os, sys
              tol = float(os.environ['TOLERANCE'])
              now = json.load(open('/tmp/eval/results/retrieval.json'))['modes']['hybrid_rerank']['mean']
              base = json.load(open('/tmp/eval/retrieval/baseline.json'))['hybrid_rerank']
              for m in ('recall@10', 'ndcg@10', 'mrr@10'):
                  print(f'{m}: now {now[m]:.3f}  baseline {base[m]:.3f}')
              bad = [m for m in ('recall@10', 'ndcg@10') if now[m] < base[m] - tol]
              sys.exit('REGRESSION in ' + ', '.join(bad) if bad else 0)
              "
          volumeMounts: [{ name: cfg, mountPath: /cfg }]
          resources:
            requests: { cpu: 500m, memory: 512Mi }
            limits: { cpu: "2", memory: 1Gi }  # measured peak 669 MiB (rerank batch 8)
      volumes:
        - name: cfg
          configMap: { name: retrieval-eval }
EOF

# wait for success or failure, whichever comes first
for _ in $(seq 1 120); do
  s=$(kubectl -n "$NS" get job retrieval-eval -o jsonpath='{.status.succeeded}{"/"}{.status.failed}')
  [[ "$s" == 1/* || "$s" == */1 ]] && break
  sleep 5
done
kubectl -n "$NS" logs job/retrieval-eval 2>/dev/null | grep -vi "warn" | tail -12 || true  # no output must not abort (pipefail)
[[ "$(kubectl -n "$NS" get job retrieval-eval -o jsonpath='{.status.succeeded}')" == "1" ]] || {
  echo "nightly evaluation FAILED"; exit 1; }
echo "nightly evaluation passed"
