#!/usr/bin/env bash
# Local Kubernetes for the project:
#   kind (default CNI disabled) + Calico (enforces NetworkPolicy) + local registry (localhost:5001)
#   + ingress-nginx + metrics-server (for `kubectl top` and the gateway HPA).
set -euo pipefail
CLUSTER=${CLUSTER:-idea}
REG_NAME=kind-registry
REG_PORT=5001
CALICO_VERSION=v3.28.2
INGRESS_VERSION=controller-v1.11.3
METRICS_VERSION=v0.7.2

# 1. local registry
if [ "$(docker inspect -f '{{.State.Running}}' "$REG_NAME" 2>/dev/null || true)" != "true" ]; then
  docker run -d --restart=always -p "127.0.0.1:${REG_PORT}:5000" --network bridge --name "$REG_NAME" registry:2.8.3
fi

# 2. cluster without kindnet (kindnet does not enforce NetworkPolicy)
if ! kind get clusters | grep -qx "$CLUSTER"; then
  kind create cluster --name "$CLUSTER" --config "$(dirname "$0")/kind-config.yaml"
fi

# 3. let the nodes pull from localhost:5001
for node in $(kind get nodes --name "$CLUSTER"); do
  docker exec "$node" mkdir -p "/etc/containerd/certs.d/localhost:${REG_PORT}"
  printf '[host."http://%s:5000"]\n' "$REG_NAME" | \
    docker exec -i "$node" cp /dev/stdin "/etc/containerd/certs.d/localhost:${REG_PORT}/hosts.toml"
done
docker network connect kind "$REG_NAME" 2>/dev/null || true

# 4. Calico
kubectl apply -f "https://raw.githubusercontent.com/projectcalico/calico/${CALICO_VERSION}/manifests/calico.yaml"
kubectl -n kube-system rollout status ds/calico-node --timeout=300s

# 5. ingress-nginx + metrics-server
kubectl apply -f "https://raw.githubusercontent.com/kubernetes/ingress-nginx/${INGRESS_VERSION}/deploy/static/provider/kind/deploy.yaml"
kubectl apply -f "https://github.com/kubernetes-sigs/metrics-server/releases/download/${METRICS_VERSION}/components.yaml"
kubectl -n kube-system patch deploy metrics-server --type=json \
  -p='[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]' || true

echo "Cluster '$CLUSTER' ready. Registry: localhost:${REG_PORT}. Ingress: http://localhost:8081"
