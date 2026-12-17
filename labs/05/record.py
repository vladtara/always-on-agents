"""Record the timer or its result in the leader's Xray tenant and verify recall."""
import asyncio
from base64 import b64decode
from datetime import datetime, timedelta
import json
from pathlib import Path
import subprocess
import sys

from provision import connect


def note(report):
    if "timer" in report:
        timer = report["timer"]
        due = datetime.fromisoformat(timer["time"]) + timedelta(seconds=timer["seconds"])
        return "scheduled", {"service": "demo-web", "due": due.isoformat(),
                             "delay_seconds": timer["seconds"]}
    return "result", {"service": "demo-web", "verdict": report["verdict"],
                      "status": report["after"]}


async def record(report, port):
    token = subprocess.check_output(["kubectl", "--context", "kind-aoa-lab05", "-n", "alwayson",
                                     "get", "secret", "alwayson-xray", "-o",
                                     "jsonpath={.data.MCP_XRAY_TOKEN}"])
    stage, body = note(report)
    title = f"lab05-{report['run_id']}-{stage}"
    text = json.dumps(body, sort_keys=True)
    url = f"http://127.0.0.1:{port}/mcp/t/alwayson"
    async with connect(url, b64decode(token).decode()) as call:
        await call("remember", title=title, text=text, ttl="2h")
        notes = (await call("recall", limit=100))["notes"]
        if not any(n["title"] == title and n["text"] == text for n in notes):
            raise RuntimeError("Xray verification failed")
    return {"title": title, "recalled": True, **body}


if __name__ == "__main__":
    data = json.loads(Path(sys.argv[1]).read_text())
    print(json.dumps(asyncio.run(record(data, int(sys.argv[2]))), indent=2))
