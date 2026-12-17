"""Provision only the lab leader. Keep credentials off disk and command lines."""
import asyncio
import json
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "03"))
from memory import connect


async def provision(port):
    kube = ["kubectl", "--context", "kind-aoa-lab05"]
    logs = subprocess.check_output([*kube, "-n", "xray", "logs", "deploy/xray", "-c", "xray"],
                                   text=True)
    admin = re.search(r"(?m)^\s*(xat_[\w-]+)\s*$", logs)
    if not admin:
        raise RuntimeError("Expected a fresh Xray installation")
    async with connect(f"http://127.0.0.1:{port}/mcp/admin", admin[1]) as call:
        await call("tenant_create", tenant="alwayson")
        result = await call("agent_create", agent="alwayson", tenants="alwayson", ttl="2h")
    secret = {"apiVersion": "v1", "kind": "Secret",
              "metadata": {"name": "alwayson-xray", "namespace": "alwayson"},
              "stringData": {"MCP_XRAY_TOKEN": result["token"]}}
    subprocess.run([*kube, "create", "-f", "-"], input=json.dumps(secret), text=True, check=True)


if __name__ == "__main__":
    asyncio.run(provision(int(sys.argv[1])))
