"""Read only the lab workload and its alwayson issues."""
from datetime import datetime, timezone
import json
import subprocess
from urllib.request import ProxyHandler, build_opener

from temporalio import activity


def get(resource):
    return json.loads(subprocess.check_output(
        ["kubectl", "--context", "kind-aoa-lab05", "-n", "default", "get",
         resource, "-o", "json"], timeout=6))


@activity.defn
def read_status() -> dict:
    app = get("application.app.k8s.io/demo-web")
    condition = next(c for c in app["status"]["conditions"] if c["type"] == "Ready")
    deploy = get("deployment/demo-web")
    image = next(c["image"] for c in deploy["spec"]["template"]["spec"]["containers"]
                 if c["name"] == "nginx")
    pods = get("pods")["items"]
    waits = sorted({c["state"]["waiting"]["reason"]
                    for pod in pods if pod["metadata"].get("labels", {}).get("app") == "demo-web"
                    for c in pod["status"].get("containerStatuses", [])
                    if "waiting" in c["state"]})
    url = "http://127.0.0.1:8090/api/issues?service=demo-web&status=open&status=closed"
    with build_opener(ProxyHandler({})).open(url, timeout=5) as response:
        issues = json.load(response)["issues"]
    keys = ("issue_id", "severity", "status", "blast_radius", "first_seen", "closed_at")
    return {"observed": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "image": image, "waiting": waits,
            "ready": condition["status"] == "True", "reason": condition["reason"],
            "ready_replicas": deploy["status"].get("readyReplicas", 0),
            "issues": [{k: issue[k] for k in keys if k in issue}
                       for issue in issues if issue["service"] == "demo-web"]}


if __name__ == "__main__":
    import time

    # The Application controller and the event watcher reconcile independently.
    for _ in range(90):
        status = read_status()
        if (not status["ready"] and set(status["waiting"]) & {"ErrImagePull", "ImagePullBackOff"}
                and any(i["status"] == "open" for i in status["issues"])):
            break
        time.sleep(2)
    else:
        raise TimeoutError("alwayson did not open the demo-web issue")
