#!/usr/bin/env bash
# Run each service's tests in its own process (every service has its own `src` package).
set -euo pipefail
export DISABLE_SQLALCHEMY_CEXT_RUNTIME=1
fail=0
for d in libs/common/ services/*/ jobs/*/; do
  if [ -d "$d/tests" ]; then
    echo "== $d"
    (cd "$d" && python -m pytest -q) || fail=1
  fi
done
exit $fail
