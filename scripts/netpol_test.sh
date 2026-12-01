#!/usr/bin/env bash
# NetworkPolicy test (Guide §9.3): only the M5 tool layer may reach the internet.
# Expected: every pod except tools prints BLOCKED; tools prints REACHED; internal calls still work.
set -uo pipefail
NS=idea-validator
TEST='import urllib.request
try:
    r = urllib.request.urlopen("https://hn.algolia.com/api/v1/search?query=x&hitsPerPage=1", timeout=8)
    print("REACHED internet, HTTP", r.status)
except Exception as e:
    print("BLOCKED:", type(e).__name__, str(e)[:80])'
for d in $(kubectl -n $NS get deploy -o jsonpath='{.items[*].metadata.name}'); do
  kubectl -n $NS exec "deploy/$d" -- python -c "import sys" >/dev/null 2>&1 || continue  # skip non-python pods
  printf "%-12s -> " "$d"
  kubectl -n $NS exec "deploy/$d" -- python -c "$TEST" 2>&1 | tail -1
done
printf "scouts -> tools (internal) -> "
kubectl -n $NS exec deploy/scouts -- python -c \
  'import urllib.request; print(urllib.request.urlopen("http://tools:8000/health", timeout=5).read().decode())'
