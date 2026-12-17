#!/usr/bin/env bash
# A private kind cluster, the course's demo-web and a real Temporal server.
set -euo pipefail
cd "$(dirname "$0")"
umask 077
command_text=${1:-status in 5 minute}
for tool in python3 git curl docker kubectl helm make; do
  command -v "$tool" >/dev/null || { echo "Missing $tool" >&2; exit 1; }
done
docker info >/dev/null
if command -v uv >/dev/null; then
  [[ -x .venv/bin/python ]] || uv venv --python python3 .venv
  uv pip install --python .venv/bin/python -r requirements.txt
else
  python3 -m venv .venv
  .venv/bin/python -m pip install -r requirements.txt
fi
py=.venv/bin/python
"$py" -c 'import sys, run; run.parse(sys.argv[1])' "$command_text"
work=$(mktemp -d)
export KUBECONFIG="$work/config"
cluster=aoa-lab05
created=false
pids=()
cleanup() {
  for pid in "${pids[@]}"; do kill "$pid" 2>/dev/null || true; done
  if [[ "$created" == true ]]; then
    kind delete cluster --name "$cluster" --kubeconfig "$KUBECONFIG"
  fi
  rm -r -- "$work"
}
trap cleanup EXIT
if [[ $(uname -sm) == "Linux x86_64" ]]; then
  curl -fsSL https://github.com/kubernetes-sigs/kind/releases/download/v0.33.0/kind-linux-amd64 -o "$work/kind"
  echo "aee6151561422756b764a4ae28e7f44cda5af5a9eead3cc9985112b1de8d8e0d  $work/kind" | sha256sum -c -
  chmod 700 "$work/kind"
  export PATH="$work:$PATH"
fi
clusters=$(kind get clusters)
if grep -Fxq "$cluster" <<<"$clusters"; then
  echo "$cluster already exists. Refusing to reuse it." >&2
  exit 1
fi
checkout() {
  git -c advice.detachedHead=false clone -q --depth 1 --branch "$2" \
    "https://github.com/den-vasyliev/$1.git" "$work/$1"
  [[ $(git -C "$work/$1" rev-parse HEAD) == "$3" ]]
}
checkout abox v1.9.1 f3f1b575691de4d167172928ace295c81c315dd8
checkout application v1.4.6 da0edced7694be0e4a512a6731cbee0e6bf3c1b2
abox="$work/abox"
helm pull oci://ghcr.io/triageagent-dev/charts/xray --version 2.12.0 -d "$work"
chart="$work/xray-2.12.0.tgz"
echo "b9a7c323ac70227e656d52b2888544e0d92feaa1649f90671d910e465b5883e3  $chart" | sha256sum -c -
tar -xOf "$chart" xray/examples/values-snapshots-cells.yaml > "$work/values.yaml"

kind create cluster --name "$cluster" --image kindest/node:v1.37.0 --kubeconfig "$KUBECONFIG" --wait 2m
created=true
[[ $(kubectl config current-context) == "kind-$cluster" ]]
# The dev server, PVC and ClusterIP are enough. No external gateway.
sed '/^# gRPC paths only/,$d' "$abox/releases/temporal.yaml" | kubectl apply -f -
helm install app-controller "$work/application/charts/app-controller" -n application \
  --create-namespace --set image.repository=ghcr.io/den-vasyliev/application \
  --set-string image.tag=1.4.6 --set stabilizationPeriod=10 --set syncPeriod=60 >/dev/null
helm install xray "$chart" -n xray --create-namespace -f "$work/values.yaml" >/dev/null
kubectl create namespace alwayson
helm template alwayson "$abox/alwayson/chart" -n alwayson --show-only templates/data.yaml | kubectl apply -f -
sed '/^# The Task/,$d' "$abox/alwayson/chart/templates/rbac.yaml" | kubectl apply -f -
kubectl -n xray rollout status deploy/xray --timeout=5m

forward() {
  local log="$work/$1.log"
  kubectl -n "$1" port-forward --address 127.0.0.1 "${@:2}" >"$log" &
  last_pid=$!
  pids+=("$last_pid")
  for _ in {1..30}; do
    kill -0 "$last_pid" || return 1
    if grep -q 'Forwarding from' "$log"; then return; fi
    sleep 1
  done
  return 1
}
forward xray svc/xray 18099:80
"$py" provision.py 18099
kubectl apply -f alwayson.yaml
kubectl -n alwayson rollout status deploy/alwayson --timeout=5m
kubectl -n application rollout status deploy/app-controller --timeout=3m
kubectl -n temporal rollout status deploy/temporal --timeout=3m
forward alwayson deploy/alwayson 8090
forward temporal svc/temporal 7233 8233
workflow_id=demo-web-lab05
make -C "$abox" demo
"$py" activity.py
"$py" run.py start "$workflow_id" --command "$command_text"
"$py" verify.py save "$workflow_id" > "$work/timer.json"
"$py" record.py "$work/timer.json" 18099 > .venv/scheduled.json

# The operator fixes the image while the first worker is offline.
make -C "$abox" demo-fix
kubectl -n default rollout status deploy/demo-web --timeout=3m
kubectl -n default wait application.app.k8s.io/demo-web --for=condition=Ready --timeout=2m
kill "$last_pid"
wait "$last_pid" || true
unset 'pids[-1]'
kubectl -n temporal rollout restart deploy/temporal
kubectl -n temporal rollout status deploy/temporal --timeout=3m
forward temporal svc/temporal 7233 8233
echo "Temporal UI on private port 8233. Waiting for TimerFired."
"$py" verify.py wait "$workflow_id" "$work/timer.json"
"$py" run.py finish "$workflow_id"
"$py" verify.py check "$workflow_id" "$work/timer.json" | tee .venv/report.json
"$py" record.py .venv/report.json 18099 > .venv/result.json
if [[ ${PAUSE_FOR_UI:-0} == 1 ]]; then
  read -r -p "Press Enter to remove the lab cluster. "
fi
