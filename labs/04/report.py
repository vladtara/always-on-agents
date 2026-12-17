"""Run a delayed cluster report in a new AX sandbox on kind-abox."""

import argparse
from datetime import datetime, timezone
import json
import re
import secrets
import subprocess
import sys
import time

CONTEXT = "kind-abox"
RUNNER = "alpine:3.21@sha256:bc21487101ae47172509130ee1092cc273a831968d64b617776d1f69c81e42ab"


def delay(command):
    match = re.fullmatch(r"cluster report in ([1-9][0-9]?) min", command.strip())
    if not match or int(match[1]) > 60:
        raise ValueError("Expected: cluster report in N min (1-60)")
    return int(match[1]) * 60


def call(*args, data=None, timeout=60):
    return subprocess.run(args, input=data, text=True, stdout=subprocess.PIPE,
                          check=True, timeout=timeout).stdout.strip()


def ax(*args, **kwargs):
    return call("ax", "--context", CONTEXT, *args, **kwargs)


def state(name):
    for row in ax("get", "tasks").splitlines():
        fields = row.split()
        if len(fields) >= 3 and fields[:2] == [name, "default"]:
            return fields[2]
    return None


def wait_for(name, expected, timeout=240):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        current = state(name)
        if current == expected:
            return
        if current in ("Crashed", "Failed", "Terminating"):
            raise RuntimeError(f"{name}: {current}")
        time.sleep(3)
    raise TimeoutError(f"{name} did not reach {expected}, last state: {current}")


def snapshot():
    # Only phases/counts cross into the sandbox. No pod definitions or kubeconfig.
    def get(resource, path):
        return call("kubectl", "--context", CONTEXT, "get", resource, "-A",
                    "-o", "jsonpath=" + path).split()

    nodes = get("nodes", '{.items[*].status.conditions[?(@.type=="Ready")].status}')
    pods = get("pods", "{.items[*].status.phase}")
    if not nodes or not pods:
        raise RuntimeError("Empty cluster snapshot")
    return [len(nodes), nodes.count("True"), len(pods), pods.count("Running"),
            pods.count("Pending"), pods.count("Failed"), pods.count("Succeeded")]


def render(name, counts):
    script = ('printf "nodes=%s ready=%s pods=%s running=%s pending=%s failed=%s succeeded=%s\\n" '
              '"$@" | tee /workspace/cluster-report.txt')
    return ax("ssh", name, "--", "sh", "-c", script, "report", *map(str, counts))


def stamp(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat(timespec="seconds")


def run(command):
    seconds = delay(command)
    name = "lab04-" + secrets.token_hex(4)
    task = {"apiVersion": "ax.io/v1alpha1", "kind": "Task",
            "metadata": {"name": name, "atespace": "default"},
            "spec": {"profile": {"image": RUNNER}, "debug": True,
                     "commands": ["sh", "-c", "echo report-worker"]}}
    start, deadline = time.time(), time.monotonic() + seconds
    output = {"command": command, "task": name, "scheduled": stamp(start),
              "due": stamp(start + seconds), "states": []}
    ax("apply", "-f", "-", data=json.dumps(task))
    wait_for(name, "Suspended")
    output["states"].append("Suspended")
    print(f"{name} scheduled for {output['due']}", file=sys.stderr, flush=True)
    time.sleep(max(0, deadline - time.monotonic()))
    output["triggered"] = stamp(time.time())
    try:
        ax("resume", "task", name)
        wait_for(name, "Running")
        output["states"].append("Running")
        counts = snapshot()
        output["observed"] = stamp(time.time())
        output["report"] = render(name, counts)
        if "nodes=" not in output["report"]:
            raise RuntimeError("AX worker returned no report")
    finally:
        ax("suspend", "task", name)
        wait_for(name, "Suspended")
        output["states"].append("Suspended")
    output["finished"] = stamp(time.time())
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command")
    print(json.dumps(run(parser.parse_args().command), indent=2))
