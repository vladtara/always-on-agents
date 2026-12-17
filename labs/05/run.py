"""Start a Temporal timer, stop the first worker, then resume with another."""
import argparse
import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import re
import sys

from temporalio.api.enums.v1 import EventType
from temporalio.client import Client
from temporalio.worker import Worker

from activity import read_status
from workflow import DemoWebStatus

QUEUE = "lab05-demo-web"


def parse(command):
    match = re.fullmatch(r"status in ([1-9]|[1-5][0-9]|60) minutes?", command.strip())
    if not match:
        raise ValueError("Expected status in N minute(s), 1–60")
    return int(match[1])


def events(history):
    for event in history.events:
        name = EventType.Name(event.event_type).removeprefix("EVENT_TYPE_")
        if name.startswith("WORKFLOW_TASK_") and name != "WORKFLOW_TASK_STARTED":
            continue
        row = {"id": event.event_id, "event": name, "time": event.event_time.ToJsonString()}
        if name == "TIMER_STARTED":
            row["seconds"] = event.timer_started_event_attributes.start_to_fire_timeout.seconds
        if name == "WORKFLOW_TASK_STARTED":
            row["worker"] = event.workflow_task_started_event_attributes.identity
        yield row


async def main(action, workflow_id, command):
    client = await Client.connect("127.0.0.1:7233", identity="lab05-" + action)
    with ThreadPoolExecutor(max_workers=2) as pool:
        async with Worker(client, task_queue=QUEUE, workflows=[DemoWebStatus],
                          activities=[read_status], activity_executor=pool):
            if action == "start":
                handle = await client.start_workflow(
                    DemoWebStatus.run, parse(command), id=workflow_id, task_queue=QUEUE,
                    execution_timeout=timedelta(minutes=70))
                for _ in range(90):
                    if any(e["event"] == "TIMER_STARTED" for e in events(await handle.fetch_history())):
                        print(f"{workflow_id}: timer persisted", file=sys.stderr)
                        return
                    await asyncio.sleep(1)
                raise TimeoutError("Timer not scheduled")
            handle = client.get_workflow_handle(workflow_id)
            async with asyncio.timeout(180):
                result = await handle.result()
            print(f"{workflow_id}: {result['verdict']}", file=sys.stderr)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["start", "finish"])
    parser.add_argument("workflow_id")
    parser.add_argument("--command", default="status in 5 minute")
    asyncio.run(main(**vars(parser.parse_args())))
