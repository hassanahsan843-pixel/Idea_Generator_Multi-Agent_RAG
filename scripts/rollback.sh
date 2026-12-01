#!/usr/bin/env bash
# Roll every module Deployment back to its previous ReplicaSet (Jenkins runs this after a failed deploy/smoke).
set -uo pipefail
NS=${NS:-idea-validator}
for d in $(kubectl -n "$NS" get deploy -l module -o jsonpath='{.items[*].metadata.name}'); do
  if [ "$(kubectl -n "$NS" rollout history "deploy/$d" 2>/dev/null | grep -c '^[0-9]')" -gt 1 ]; then
    kubectl -n "$NS" rollout undo "deploy/$d"
  fi
done
for d in $(kubectl -n "$NS" get deploy -l module -o jsonpath='{.items[*].metadata.name}'); do
  kubectl -n "$NS" rollout status "deploy/$d" --timeout=300s || true
done
echo "rolled back"
