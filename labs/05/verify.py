"""Verify recovery against the durable history and replay it without Kubernetes."""
import argparse
import asyncio
from datetime import datetime
import json
from pathlib import Path
import subprocess

from temporalio.client import Client
from temporalio.worker import Replayer

from run import events
from workflow import DemoWebStatus


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def pod():
    return subprocess.check_output(
        ["kubectl", "--context", "kind-aoa-lab05", "-n", "temporal", "get", "pods",
         "-l", "app=temporal", "-o", "jsonpath={.items[0].metadata.name}"], text=True, timeout=10)


def only(rows, name):
    matches = [row for row in rows if row["event"] == name]
    require(len(matches) == 1, f"Expected one {name}")
    return matches[0]


def check(result, baseline):
    rows = result["history"]
    timer = only(rows, "TIMER_STARTED")
    fired = only(rows, "TIMER_FIRED")
    require(baseline["run_id"] == result["run_id"] and timer == baseline["timer"],
            "Run or timer changed after restart")
    elapsed = (datetime.fromisoformat(fired["time"]) - datetime.fromisoformat(timer["time"]))
    require(elapsed.total_seconds() >= timer["seconds"], "Timer fired early")
    workers = [row["worker"] for row in rows if row["event"] == "WORKFLOW_TASK_STARTED"]
    require(workers[0] == "lab05-start" and workers[-1] == "lab05-finish", "Worker did not change")
    require(sum(r["event"] == "ACTIVITY_TASK_COMPLETED" for r in rows) == 2, "Missing sample")
    only(rows, "WORKFLOW_EXECUTION_COMPLETED")
    before, after = result["before"], result["after"]
    require(before["image"] == "nginx:no-such-tag" and not before["ready"]
            and set(before["waiting"]) & {"ImagePullBackOff", "ErrImagePull"}, "Missing failure")
    require(after["image"] == "nginx:1.27" and after["ready_replicas"] == 1
            and after["ready"], "Deployment not ready")
    opened = {i["issue_id"] for i in before["issues"] if i["status"] == "open"}
    closed = {i["issue_id"] for i in after["issues"] if i["status"] == "closed"}
    require(opened and opened <= closed, "Original incident not closed")
    outstanding = any(i["status"] == "open" for i in after["issues"])
    expected = "attention" if outstanding else "recovered"
    require(result["verdict"] == expected, "Verdict inconsistent with open issues")
    return round(elapsed.total_seconds(), 3)


async def main(action, workflow_id, baseline):
    client = await Client.connect("127.0.0.1:7233")
    handle = client.get_workflow_handle(workflow_id)
    history = await handle.fetch_history()
    rows = list(events(history))
    if action == "save":
        print(json.dumps({"pod": pod(), "run_id": history.run_id,
                          "timer": only(rows, "TIMER_STARTED")}, indent=2))
        return
    saved = json.loads(Path(baseline).read_text())
    require(saved["pod"] != pod(), "Temporal Pod unchanged")
    require(saved["run_id"] == history.run_id and saved["timer"] == only(rows, "TIMER_STARTED"),
            "Workflow missing after restart")
    if action == "wait":
        # No worker polls the queue here. Temporal itself must fire the timer.
        async with asyncio.timeout(saved["timer"]["seconds"] + 90):
            while not any(e["event"] == "TIMER_FIRED" for e in rows):
                await asyncio.sleep(1)
                rows = list(events(await handle.fetch_history()))
        return
    result = {"workflow_id": workflow_id, "run_id": history.run_id, "history": rows,
              **await handle.result()}
    seconds = check(result, saved)
    await Replayer(workflows=[DemoWebStatus]).replay_workflow(history)
    result["verification"] = {"server_pods": [saved["pod"], pod()], "same_run": True,
                              "timer_elapsed_seconds": seconds, "replay": "passed"}
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["save", "wait", "check"])
    parser.add_argument("workflow_id")
    parser.add_argument("baseline", nargs="?")
    asyncio.run(main(**vars(parser.parse_args())))
