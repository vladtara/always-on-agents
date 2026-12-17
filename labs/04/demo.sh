#!/usr/bin/env bash
# Run against a fresh lab cluster, after make run in the pinned abox checkout.
set -euo pipefail
abox=$(realpath "${1:?Path to abox checkout}")
[[ $(git -C "$abox" rev-parse HEAD) == e5ee3968ec8513e5c064afd7fb1c461a049d31c3 ]]
[[ $(kubectl config current-context) == kind-abox ]]
cd "$(dirname "$0")"
export PATH="$HOME/.ax/bin:$PATH"
unset AX_SERVER
umask 077
if command -v uv >/dev/null; then
  [[ -x .venv/bin/python ]] || uv venv --python python3 .venv
  uv pip install --python .venv/bin/python -r ../03/requirements.txt
else
  python3 -m venv .venv
  .venv/bin/python -m pip install -r ../03/requirements.txt
fi
curl -fsS http://127.0.0.1:8080/healthz
kubectl -n ate-system wait --for=condition=Ready helmrelease/substrate --timeout=15m
if ! kubectl -n default rollout status deploy/ax-pool --timeout=90s; then
  kubectl -n default rollout restart deploy/ax-pool
  kubectl -n default rollout status deploy/ax-pool --timeout=3m
fi
for name in xray alwayson; do
  kubectl -n "$name" wait --for=condition=Ready "helmrelease/$name" --timeout=15m
done
curl -fsSL https://raw.githubusercontent.com/google/ax/f334d29fed443e32c99cc85ca35a554907f40c17/examples/simple.yaml -o .venv/simple.yaml
echo "7658600aaf35a87bce8f6db0a9fb02d69926df4cc61f6361eedb7e88b68646b6  .venv/simple.yaml" | sha256sum -c -
bash xray.sh "$abox"
python3 patch.py
ax --context kind-abox apply -f .venv/simple.yaml
ax --context kind-abox resume task simple-task

pids=()
cleanup() {
  for pid in "${pids[@]}"; do kill "$pid" 2>/dev/null || true; done
}
trap cleanup EXIT
kubectl -n xray port-forward --address 127.0.0.1 svc/xray 18099:80 >/dev/null &
pids+=($!)
kubectl -n alwayson port-forward --address 127.0.0.1 deploy/alwayson 18787:8787 >/dev/null &
pids+=($!)
sleep 2
for pid in "${pids[@]}"; do kill -0 "$pid"; done
.venv/bin/python verify.py | tee .venv/access.json
.venv/bin/python worker.py --command 'cluster report in 5 min' | tee .venv/report.json
