#!/usr/bin/env bash
# Run only against a fresh, single-node k3d cluster with the CI image loaded.
set -Eeuo pipefail
trap 'echo "::error file=scripts/k3s_smoke.sh,line=$LINENO::K3s smoke check failed at line $LINENO"' ERR
umask 077
cd "$(dirname "$0")/.."
[[ "$(kubectl config current-context)" == k3d-thnm-ci ]] || { echo "Expected k3d-thnm-ci"; exit 1; }
ns=thnm-ci
kubectl create namespace "$ns"
kubectl label namespace "$ns" pod-security.kubernetes.io/enforce=restricted
k() { kubectl -n "$ns" "$@"; }
work=$(mktemp -d)
cleanup() {
  if [[ -n "${forward:-}" ]]; then kill "$forward" 2>/dev/null || true; fi
  rm -f "$work"/{tls.crt,tls.key,db-password,runtime,forward.log}
  rmdir "$work"
}
trap cleanup EXIT
openssl rand -hex 24 | tr -d '\n' > "$work/db-password"
{
  printf 'DATABASE_URL=postgresql+psycopg://thnm:%s@db/thnm\n' "$(cat "$work/db-password")"
  for key in ADMIN_PASSWORD SESSION_SECRET METRICS_TOKEN; do
    printf '%s=%s\n' "$key" "$(openssl rand -hex 32)"
  done
} > "$work/runtime"
k create secret generic ci-postgres --from-file=password="$work/db-password"
k create secret generic thnm-runtime --from-env-file="$work/runtime"
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=thnm.test \
  -addext subjectAltName=DNS:thnm.test -keyout "$work/tls.key" -out "$work/tls.crt" 2>/dev/null
k create secret tls thnm-tls --cert="$work/tls.crt" --key="$work/tls.key"
k apply -f deploy/ci/dependencies.yaml
k rollout status deployment/db --timeout=180s

args=(thnm deploy/helm --namespace "$ns" -f deploy/ci/values.yaml)
helm template "${args[@]}" | k apply --dry-run=server -f -
helm upgrade --install "${args[@]}" --wait --timeout 5m
helm test thnm -n "$ns" --timeout 2m
# Exercise the pre-upgrade migration and an actual rolling update.
helm upgrade "${args[@]}" --set interval=6 --wait --timeout 5m
k rollout status deployment/thnm-web --timeout=120s
k rollout status deployment/thnm-worker --timeout=120s
helm test thnm -n "$ns" --timeout 2m
k wait --for=condition=ScalingActive hpa/thnm-web --timeout=180s
k wait --for=condition=DisruptionAllowed pdb/thnm-web --timeout=90s
k wait --for=jsonpath='{.status.readyReplicas}'=2 deployment/thnm-web --timeout=120s
# Check actual sharing between web replicas, not just the claim status.
mapfile -t pods < <(k get pods -l app.kubernetes.io/component=web --field-selector=status.phase=Running -o name)
test "${#pods[@]}" -ge 2
k exec "${pods[0]}" -- python -c 'from pathlib import Path; Path("/data/check").write_text("ok")'
k exec "${pods[1]}" -- python -c 'from pathlib import Path; assert Path("/data/check").read_text()=="ok"'
k exec deployment/thnm-worker -- ping -c 1 -W 2 127.0.0.1
k exec deployment/thnm-worker -- python -c '
import socket
ip = socket.gethostbyname("thnm-web")
with socket.socket() as sock:
    sock.settimeout(4)
    if sock.connect_ex((ip, 80)) == 0:
        raise SystemExit("Unexpected worker access to web service")
'
k exec deployment/thnm-worker -- python -c '
from monitor.worker import read_monitor_status
assert read_monitor_status().get("last_success", 0) > 0
'
kubectl -n kube-system rollout status deployment/traefik --timeout=120s
kubectl -n kube-system port-forward svc/traefik 18443:443 >"$work/forward.log" 2>&1 &
forward=$!
https() {
  curl --noproxy '*' --resolve thnm.test:18443:127.0.0.1 --cacert "$work/tls.crt" \
    --max-time 10 -sS -o /dev/null -w '%{http_code}' "https://thnm.test:18443$1"
}
for _ in {1..30}; do
  if [[ "$(https /login)" == 200 ]]; then break; fi
  sleep 2
done
[[ "$(https /login)" == 200 ]]
[[ "$(https /)" == 303 ]]
[[ "$(https /static/mark.svg)" == 200 ]]
for private in /metrics /health/live /health/ready /docs /openapi.json; do
  [[ "$(https "$private")" == 404 ]] || { echo "Unexpected ingress route $private"; exit 1; }
done
k get deployments,pvc,hpa,pdb,ingress,networkpolicies
echo "K3s smoke checks passed"
