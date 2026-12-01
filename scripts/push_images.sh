#!/usr/bin/env bash
# Build every module image, tag it with the commit SHA, push it to the registry.
#   ./scripts/push_images.sh [TAG] [REGISTRY]     defaults: short git SHA, localhost:5001
set -euo pipefail
TAG=${1:-$(git rev-parse --short=7 HEAD)}
REGISTRY=${2:-${REGISTRY:-localhost:5001}}
ONLY=${ONLY:-}   # optional: space-separated image names to build
cd "$(dirname "$0")/.."
grep -v '^\s*#' scripts/images.txt | grep -v '^\s*$' | while IFS='|' read -r name dockerfile context; do
  name=$(echo "$name" | xargs); dockerfile=$(echo "$dockerfile" | xargs); context=$(echo "$context" | xargs)
  if [ -n "$ONLY" ] && ! grep -qw "$name" <<<"$ONLY"; then continue; fi
  echo "==> $name:$TAG"
  docker build -q -f "$dockerfile" -t "$REGISTRY/$name:$TAG" "$context" >/dev/null
  docker push -q "$REGISTRY/$name:$TAG" >/dev/null
done
echo "pushed tag $TAG to $REGISTRY"
