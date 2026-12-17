#!/usr/bin/env bash
# Run once on an isolated, newly seeded abox. Re-running rotates both keys.
set -euo pipefail
[[ $(kubectl config current-context) == kind-abox ]] || exit 1
python3 -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 18099))'
script="${1:?Path to abox checkout}/scripts/alwayson-xray.py"
grep -Fq '"tenants": [name]' "$script"
export XRAY_ADMIN_TOKEN
XRAY_ADMIN_TOKEN=$(kubectl -n xray logs deploy/xray -c xray |
  awk '/^[[:space:]]*xat_/ && !found {print $1; found=1}')
: "${XRAY_ADMIN_TOKEN:?Missing first-start admin token}"
sed 's/"tenants": \[name\]/"tenants": name/' "$script" | python3 -
unset XRAY_ADMIN_TOKEN
kubectl -n alwayson rollout restart deploy/alwayson
kubectl -n alwayson rollout status deploy/alwayson --timeout=3m

# Recreate only the seeded lab actor, so its gateway uses the new credential.
helm template alwayson "$1/alwayson/chart" -n alwayson --show-only templates/task.yaml |
  kubectl create -f -
kubectl -n alwayson wait --for=condition=complete job/alwayson-task --timeout=5m
