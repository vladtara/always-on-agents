#!/usr/bin/env bash
# Run from a GitHub Codespace (Linux/amd64). All writes target the disposable cluster.
set -euo pipefail
cd "$(dirname "$0")"
export KUBECONFIG="$PWD/.venv/kubeconfig"
export PATH="$PWD/.venv/bin:$PATH"
cluster=aoa-lab02
kube=(kubectl --context "kind-$cluster" -n ate-system)

if [[ ${1:-} == down ]]; then
    kind delete cluster --name "$cluster" --kubeconfig "$KUBECONFIG"
    exit
fi

for tool in docker helm kubectl python3 curl; do
    command -v "$tool" >/dev/null || { echo "Missing $tool" >&2; exit 1; }
done
docker info --format '{{.ServerVersion}}'
if [[ ! -x .venv/bin/python ]]; then
    python3 -m venv .venv
fi
if ! cmp -s requirements.txt .venv/installed.txt; then
    .venv/bin/python -m pip install -r requirements.txt
    cp requirements.txt .venv/installed.txt
fi
if ! command -v kind >/dev/null; then
    [[ $(uname -sm) == "Linux x86_64" ]] || { echo "Install kind for this platform"; exit 1; }
    curl -fsSL https://github.com/kubernetes-sigs/kind/releases/download/v0.30.0/kind-linux-amd64 -o .venv/kind
    echo '517ab7fc89ddeed5fa65abf71530d90648d9638ef0c4cde22c2c11f8097b8889  .venv/kind' | sha256sum -c -
    install -m 755 .venv/kind .venv/bin/kind
fi
if kind get clusters | grep -Fxq "$cluster"; then
    kind export kubeconfig --name "$cluster" --kubeconfig "$KUBECONFIG"
else
    kind create cluster --name "$cluster" --kubeconfig "$KUBECONFIG" --wait 120s
fi
kubectl --context "kind-$cluster" apply -f demo.yaml
"${kube[@]}" wait --for=create pod -l app=ate-controller --timeout=90s
"${kube[@]}" wait --for=jsonpath='{.status.containerStatuses[0].state.waiting.reason}'=ImagePullBackOff \
    pod -l app=ate-controller --timeout=120s
.venv/bin/python agent.py | tee .venv/report.json

# Only execute the reviewed probe if its image exactly matches the verified result.
.venv/bin/python - <<'PY'
import json
import yaml
from pathlib import Path
report = json.loads(Path(".venv/report.json").read_text())
image = yaml.safe_load(Path("probe.yaml").read_text())["spec"]["containers"][0]["image"]
if report["verdict"] != "manifest_unknown" or image != report["github"]["image"]:
    raise SystemExit("Unexpected result. Check report.json before testing the image.")
PY
"${kube[@]}" apply -f probe.yaml
"${kube[@]}" wait --for=jsonpath='{.status.phase}'=Succeeded pod/ate-image-check --timeout=120s
"${kube[@]}" get pod ate-image-check -o json | .venv/bin/python -c '
import json, sys
from pathlib import Path
pod = json.load(sys.stdin)
container = pod["status"]["containerStatuses"][0]
report = json.loads(Path(".venv/report.json").read_text())
image = report["github"]["image"]
result = {"image": pod["spec"]["containers"][0]["image"], "imageID": container["imageID"],
          "phase": pod["status"]["phase"], "exitCode": container["state"]["terminated"]["exitCode"]}
if (result["image"] != image or result["exitCode"] != 0
        or not result["imageID"].endswith(report["ghcr"][image]["digest"])):
    raise SystemExit("Image check failed")
print(json.dumps(result, indent=2))
' | tee .venv/probe.json
