#!/usr/bin/env bash
# Create the app Secret from your local .env (the .env file is never committed).
# JENKINS_* settings belong to the local Jenkins only and are left out.
set -euo pipefail
kubectl create namespace idea-validator --dry-run=client -o yaml | kubectl apply -f -
TMP=$(mktemp)
trap 'rm -f "$TMP"' EXIT
grep -v '^JENKINS_' .env > "$TMP"
kubectl -n idea-validator create secret generic app-secrets --from-env-file="$TMP" \
  --dry-run=client -o yaml | kubectl apply -f -
