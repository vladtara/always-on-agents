"""Read-only Kubernetes MCP server for one controller, scoped to a chosen context."""

import json
import os
import subprocess

from mcp.server.fastmcp import FastMCP

server = FastMCP("k8s", log_level="WARNING")
NAMESPACE = "ate-system"
NAME = "ate-controller"


def get(kind, *args):
    command = [
        "kubectl", "--context", os.environ["LAB_CONTEXT"], "-n", NAMESPACE,
        "--request-timeout=10s", "get", kind, *args, "-o", "json",
    ]
    return json.loads(subprocess.check_output(command, timeout=15))


def belongs_to(obj, uids):
    return any(ref["uid"] in uids and ref.get("controller")
               for ref in obj["metadata"].get("ownerReferences", []))


@server.tool()
def inspect_controller() -> dict:
    """Find the Deployment image, its current pods and their Warning event reasons."""
    deploy = get("deployment", NAME)
    containers = deploy["spec"]["template"]["spec"]["containers"]
    image = next(c["image"] for c in containers if c["name"] == NAME)
    owners = {rs["metadata"]["uid"] for rs in get("replicasets")["items"]
              if belongs_to(rs, {deploy["metadata"]["uid"]})}
    pods = []
    for pod in get("pods")["items"]:
        meta = pod["metadata"]
        if meta.get("deletionTimestamp") or not belongs_to(pod, owners):
            continue
        if not any(c["name"] == NAME and c["image"] == image for c in pod["spec"]["containers"]):
            continue
        statuses = pod.get("status", {}).get("containerStatuses", [])
        state = next((c["state"] for c in statuses if c["name"] == NAME), {})
        events = get("events", "--field-selector", f"involvedObject.uid={meta['uid']},type=Warning")
        pods.append({"name": meta["name"], "waiting": state.get("waiting", {}).get("reason"),
                     "warnings": sorted({e["reason"] for e in events["items"]})})
    return {"context": os.environ["LAB_CONTEXT"], "namespace": NAMESPACE,
            "deployment": NAME, "image": image, "pods": pods}


if __name__ == "__main__":
    server.run(transport="stdio")
