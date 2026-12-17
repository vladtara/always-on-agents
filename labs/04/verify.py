"""Export only selected fields from local Studio and actual MCP calls."""

import asyncio
import hashlib
import json
import os
import secrets

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client

import report
from worker import connect, identity


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def studio():
    with httpx.Client(base_url="http://127.0.0.1:8080", trust_env=False, timeout=30) as api:
        api.get("/api/bootstrap").raise_for_status()
        params = {"context": report.CONTEXT, "atespace": "default"}
        tasks = api.get("/api/tasks", params=params).raise_for_status().json()["tasks"]
        states = {t["metadata"]["name"]: t["status"]["state"] for t in tasks}
        actor = next(t["status"]["actorUid"] for t in tasks if t["metadata"]["name"] == "alwayson")
        worker_logs = report.call("kubectl", "--context", report.CONTEXT, "-n", "default",
                                  "logs", "-l", "ate.dev/worker-pool=ax-pool", "--tail=-1")
        tools = {}
        for line in worker_logs.splitlines():
            if actor in line and line.startswith("{"):
                entry = json.loads(line)
                if (entry.get("labels", {}).get("ate.actor.uid") == actor
                        and entry.get("message") == "mcp server connected"):
                    tools[entry["server"]] = len(entry["tools"])
        require(tools.keys() >= {"xray", "gh", "k8s"}, "Missing actor MCP connection")
        logs = api.get("/api/tasks/logs", params={**params, "name": "simple-task"})
        seen = any(line["src"] == "agent" and line["text"].strip() == "test"
                   for line in logs.raise_for_status().json()["lines"])
        require(seen and states.get("simple-task") == "TASK_STATE_RUNNING", "Sample failed")
        return {"states": states, "simple-task stdout": "test", "actor_tools": tools}


def checkpoint():
    name = "simple-task"
    report.wait_for(name, "Running")
    marker = secrets.token_hex(8)
    report.ax("ssh", name, "--", "sh", "-c", 'echo "$1" > /workspace/lab04-$1', "sh", marker)
    report.ax("suspend", "task", name)
    report.wait_for(name, "Suspended")
    report.ax("resume", "task", name)
    report.wait_for(name, "Running")
    require(report.ax("ssh", name, "--", "cat", "/workspace/lab04-" + marker) == marker,
            "Marker was not restored")
    return {"states": ["Running", "Suspended", "Running"], "marker_restored": True}


async def github():
    async with streamable_http_client("http://127.0.0.1:18787/mcp") as (read, write, _):
        async with ClientSession(read, write) as client:
            await client.initialize()
            result = await client.call_tool("get_file_contents", {"path": "releases/alwayson.yaml"})
            require(not result.isError, "GitHub read failed")
            data = result.structuredContent or json.loads(result.content[0].text)
            digest = hashlib.sha256(data["text"].encode()).hexdigest()
            require(digest == "cf3d9a1cdc1185d65a519c2c77e2dfb021f8075eb21faa224e42306426d072a8",
                    "GitHub file differs from the pinned checkout")
            return {"url": data["url"], "sha256": digest}


async def kubernetes():
    params = StdioServerParameters(command="kubectl", args=[
        "--context", report.CONTEXT, "-n", "alwayson", "exec", "-i", "deploy/alwayson",
        "-c", "alwayson", "--", "kubernetes-mcp-server", "--config", "/etc/alwayson/k8s-mcp.toml"],
        env={k: os.environ[k] for k in ("PATH", "HOME", "KUBECONFIG") if k in os.environ})
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        result = await client.call_tool("namespaces_list", {})
        expected = ["alwayson", "ax-system", "ate-system", "xray"]
        require(not result.isError and all(n in result.content[0].text.split() for n in expected),
                "Required namespaces missing")
        return expected


async def memory(tenant):
    async with connect(*identity(tenant)) as call:
        title = "check-" + secrets.token_hex(4)
        note = await call("remember", title=title, text="AX sandbox", ttl="1h")
        try:
            notes = (await call("recall", limit=100))["notes"]
            require(any(n["title"] == title for n in notes), "Cannot recall marker")
        finally:
            deleted = await call("forget", qn=note["qn"])
        require(deleted["qn"] == note["qn"], "Wrong marker deleted")
        return ["remember", "recall", "forget"]


async def main():
    logs = report.call("kubectl", "--context", report.CONTEXT, "-n", "alwayson", "logs",
                       "deploy/alwayson", "-c", "alwayson")
    connected = {}
    for line in logs.splitlines():
        if line.startswith("{"):
            event = json.loads(line)
            if event.get("message") == "mcp server connected":
                connected[event["server"]] = len(event["tools"])
    require(connected.keys() >= {"xray", "gh", "k8s"}, "Missing server")
    result = {"checkpoint": checkpoint(), "studio": studio(), "deployment_tools": connected,
              "namespaces_list": await kubernetes(), "get_file_contents": await github(),
              "memory": {t: await memory(t) for t in ("alwayson", "alwayson-ate")}}
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
