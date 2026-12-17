"""Deterministic orchestration. The activity owns all external I/O."""
from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy


def verdict(before: dict, after: dict) -> str:
    opened = {i["issue_id"] for i in before["issues"] if i["status"] == "open"}
    closed = {i["issue_id"] for i in after["issues"] if i["status"] == "closed"}
    if not after["ready"] or any(i["status"] == "open" for i in after["issues"]):
        return "attention"
    if opened:
        return "recovered" if opened <= closed else "unconfirmed"
    return "healthy"


@workflow.defn
class DemoWebStatus:
    @workflow.run
    async def run(self, minutes: int) -> dict:
        async def read():
            return await workflow.execute_activity(
                "read_status", result_type=dict,
                start_to_close_timeout=timedelta(seconds=30),
                retry_policy=RetryPolicy(initial_interval=timedelta(seconds=2), maximum_attempts=3),
            )

        before = await read()
        await workflow.sleep(timedelta(minutes=minutes), summary="Recheck demo-web")
        after = await read()
        return {"before": before, "after": after, "verdict": verdict(before, after)}
