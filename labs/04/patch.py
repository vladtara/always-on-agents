"""Add CA roots and a loopback-only public GitHub MCP to the lab Deployment."""

import json
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent


def kubectl(*args, data=None):
    return subprocess.run(["kubectl", "--context", "kind-abox", "-n", "alwayson", *args],
                          input=data, text=True, check=True, stdout=subprocess.PIPE).stdout


def install():
    manifest = kubectl("create", "configmap", "lab04", "--dry-run=client", "-o", "json",
                       f"--from-file={HERE / 'public_gh.py'}",
                       "--from-file=/etc/ssl/certs/ca-certificates.crt")
    kubectl("apply", "-f", "-", data=manifest)
    deploy = json.loads(kubectl("get", "deploy/alwayson", "-o", "json"))
    main = next(c for c in deploy["spec"]["template"]["spec"]["containers"]
                if c["name"] == "alwayson")
    args = [arg for arg in main["args"] if not arg.startswith("--mcp-server=gh=")]
    args.append("--mcp-server=gh=http://127.0.0.1:8787/mcp")
    sidecar = {
        "name": "public-gh", "restartPolicy": "Always",
        "image": "python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b",
        "command": ["sh", "-ec", "pip install --no-cache-dir -q -t /tmp/lib mcp==1.30.0 && "
                    "PYTHONPATH=/tmp/lib exec python /lab/public_gh.py"],
        "securityContext": main["securityContext"],
        "volumeMounts": [{"name": "lab04", "mountPath": "/lab", "readOnly": True},
                         {"name": "gh-tmp", "mountPath": "/tmp"}],
        "startupProbe": {"exec": {"command": ["python", "-c", "import socket; "
                          "socket.create_connection(('127.0.0.1', 8787), 1)"]},
                         "periodSeconds": 3, "failureThreshold": 60},
    }
    pod = {"initContainers": [sidecar],
           "containers": [{"name": "alwayson", "args": args,
                           "volumeMounts": [{"name": "lab04", "mountPath": "/etc/ssl/certs",
                                             "readOnly": True}]}],
           "volumes": [{"name": "lab04", "configMap": {"name": "lab04"}},
                       {"name": "gh-tmp", "emptyDir": {}}]}
    kubectl("patch", "deploy/alwayson", "--type=strategic", "--patch-file=/dev/stdin",
            data=json.dumps({"spec": {"template": {"spec": pod}}}))
    print(kubectl("rollout", "status", "deploy/alwayson", "--timeout=5m"))


if __name__ == "__main__":
    install()
