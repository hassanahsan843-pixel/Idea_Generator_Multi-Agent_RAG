#!/usr/bin/env bash
# Render the manifests with every module image pinned to TAG, apply them, and wait for each rollout.
#   ./scripts/deploy.sh [TAG] [REGISTRY]
# A failing rollout exits non-zero (Jenkins stops). Roll back with: kubectl -n idea-validator rollout undo deploy/<name>
set -euo pipefail
TAG=${1:-$(git rev-parse --short=7 HEAD)}
REGISTRY=${2:-${REGISTRY:-localhost:5001}}
NS=idea-validator
cd "$(dirname "$0")/.."
names=$(grep -v '^\s*#' scripts/images.txt | grep -v '^\s*$' | cut -d'|' -f1 | xargs | tr ' ' '|')
kubectl kustomize . \
  | sed -E "s#localhost:5001/(${names}):[A-Za-z0-9._-]+#${REGISTRY}/\1:${TAG}#g" \
  | kubectl apply -f - >/dev/null
for d in $(kubectl -n "$NS" get deploy -o jsonpath='{.items[*].metadata.name}'); do
  kubectl -n "$NS" rollout status "deploy/$d" --timeout=300s
done
echo "deployed $TAG"
