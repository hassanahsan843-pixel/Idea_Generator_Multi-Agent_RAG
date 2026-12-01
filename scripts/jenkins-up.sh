#!/usr/bin/env bash
# Start the local Jenkins (http://localhost:8090, user admin, password = JENKINS_ADMIN_PASSWORD in .env).
#  - writes the kind kubeconfig with the cluster's *internal* address to ~/.idea-jenkins (outside the repo)
#  - builds the Jenkins image and starts it on the `kind` Docker network
# Optional: JENKINS_BRANCH='*/feat/jenkins' ./scripts/jenkins-up.sh   (default */main)
set -euo pipefail
cd "$(dirname "$0")/.."
CLUSTER=${CLUSTER:-idea}
DIR="$HOME/.idea-jenkins"
mkdir -p "$DIR"
kind get kubeconfig --internal --name "$CLUSTER" > "$DIR/kubeconfig"
chmod 600 "$DIR/kubeconfig"
KCFG="$DIR/kubeconfig"
command -v cygpath >/dev/null && KCFG=$(cygpath -w "$KCFG")   # Docker Desktop on Windows wants a Windows path
grep -q '^JENKINS_ADMIN_PASSWORD=.\+' .env || { echo "set JENKINS_ADMIN_PASSWORD in .env"; exit 1; }
export JENKINS_KUBECONFIG="$KCFG"
[ -n "${JENKINS_BRANCH:-}" ] && export JENKINS_BRANCH
docker compose -f jenkins/docker-compose.yml --env-file .env up -d --build
echo "Jenkins: http://localhost:8090  (user: admin, password: JENKINS_ADMIN_PASSWORD from .env)"
