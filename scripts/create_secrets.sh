#!/usr/bin/env bash
# Create the app Secret from your local .env (the .env file is never committed).
set -euo pipefail
kubectl create namespace idea-validator --dry-run=client -o yaml | kubectl apply -f -
kubectl -n idea-validator create secret generic app-secrets --from-env-file=.env \
  --dry-run=client -o yaml | kubectl apply -f -
