#!/usr/bin/env bash
# A fresh, private kind cluster per run. Never reuse a user's cluster.
set -euo pipefail
cd "$(dirname "$0")"
umask 077
for tool in kubectl docker helm python3 curl; do
    command -v "$tool" >/dev/null || { echo "Install $tool" >&2; exit 1; }
done
docker info --format '{{.ServerVersion}}' >/dev/null
if command -v uv >/dev/null; then
    [[ -x .venv/bin/python ]] || uv venv --python python3 .venv
    uv pip install --python .venv/bin/python -r requirements.txt
else
    [[ -x .venv/bin/python ]] || python3 -m venv .venv
    .venv/bin/python -m pip install -q -r requirements.txt
fi

work=$(mktemp -d)
export KUBECONFIG="$work/config"
cluster=aoa-lab03
created=false
forward=""
cleanup() {
    if [[ -n "$forward" ]]; then
        kill "$forward" 2>/dev/null || true
        wait "$forward" 2>/dev/null || true
    fi
    if [[ "$created" == true ]]; then
        kind delete cluster --name "$cluster" --kubeconfig "$KUBECONFIG"
    fi
    rm -rf -- "$work"
}
trap cleanup EXIT
if ! command -v kind >/dev/null; then
    [[ $(uname -sm) == "Linux x86_64" ]] || { echo "Install kind for this platform"; exit 1; }
    curl -fsSL https://github.com/kubernetes-sigs/kind/releases/download/v0.30.0/kind-linux-amd64 -o "$work/kind"
    echo "517ab7fc89ddeed5fa65abf71530d90648d9638ef0c4cde22c2c11f8097b8889  $work/kind" | sha256sum -c -
    chmod 700 "$work/kind"
    export PATH="$work:$PATH"
fi
clusters=$(kind get clusters)
if grep -Fxq "$cluster" <<<"$clusters"; then
    echo "Cluster $cluster already exists. Aborting without modifying it." >&2
    exit 1
fi
helm pull oci://ghcr.io/triageagent-dev/charts/xray --version 2.12.0 -d "$work"
chart="$work/xray-2.12.0.tgz"
echo "b9a7c323ac70227e656d52b2888544e0d92feaa1649f90671d910e465b5883e3  $chart" | sha256sum -c -
tar -xOf "$chart" xray/examples/values-snapshots-cells.yaml > "$work/values.yaml"

kind create cluster --name "$cluster" --kubeconfig "$KUBECONFIG" --wait 120s
created=true
helm install xray "$chart" --namespace xray --create-namespace \
    --kube-context "kind-$cluster" -f "$work/values.yaml" >/dev/null
kube=(kubectl --context "kind-$cluster" -n xray)
"${kube[@]}" rollout status deploy/xray --timeout=5m
"${kube[@]}" port-forward --address 127.0.0.1 svc/xray :80 > "$work/port" &
forward=$!
for attempt in {1..60}; do
    kill -0 "$forward"
    port=$(sed -n 's/^Forwarding from 127\.0\.0\.1:\([0-9]*\) .*/\1/p' "$work/port")
    if [[ -n "$port" ]]; then break; fi
    sleep 0.5
done
[[ "$port" =~ ^[0-9]+$ ]] || { echo "Port forward failed" >&2; exit 1; }
.venv/bin/python demo.py "$port" | tee .venv/report.json
