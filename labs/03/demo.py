"""Provision two isolated tenants and invoke each agent in fresh processes."""

import asyncio
import json
from pathlib import Path
import re
import secrets
import subprocess
import sys

import httpx

from memory import connect

HERE = Path(__file__).resolve().parent


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def incident_notes():
    evidence = HERE.parent / "02" / "evidence"
    report = json.loads((evidence / "report.json").read_text())
    probe = json.loads((evidence / "probe.json").read_text())
    bad, good = report["k8s"]["image"], probe["image"]
    require(probe["imageID"].endswith(report["ghcr"][good]["digest"]), "Digest mismatch")
    return {
        "pull-failure": json.dumps({
            "incident": "lab02-atecontroller", "kind": "failure", "image": bad,
            "waiting": report["k8s"]["pods"][0]["waiting"], **report["ghcr"][bad],
        }),
        "image-probe": json.dumps({
            "incident": "lab02-atecontroller", "kind": "probe", "image": good,
            "exit_code": probe["exitCode"], "http": report["ghcr"][good]["http"],
        }),
        "calendar": "The next team planning meeting is on Monday.",
    }


async def provision(base, admin_token, names):
    agents = []
    async with connect(base + "/mcp/admin", admin_token) as call:
        for name in names:
            await call("tenant_create", tenant=name)
            result = await call("agent_create", agent="agent-" + name, tenants=name, ttl="1h")
            agents.append((base + "/mcp/t/" + name, result["token"]))
    return agents


def agent(identity, action, data=None):
    url, token = identity
    # Agent processes receive neither the bootstrap token nor a kubeconfig.
    result = subprocess.run(
        [sys.executable, str(HERE / "agent.py"), action],
        env={"XRAY_MCP_URL": url, "MCP_XRAY_TOKEN": token},
        input=json.dumps(data or {}), text=True, stdout=subprocess.PIPE,
        check=True, timeout=90,
    )
    return json.loads(result.stdout)


def denied(url, token=None):
    headers = {"Accept": "application/json, text/event-stream"}
    if token:
        headers["Authorization"] = "Bearer " + token
    response = httpx.post(url, headers=headers, trust_env=False, timeout=10, json={
        "jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                   "clientInfo": {"name": "isolation-check", "version": "1"}},
    })
    require(response.status_code in (401, 403), "Unexpected authorization result")
    return response.status_code


def titles(identity):
    return sorted(n["title"] for n in agent(identity, "recall")["notes"])


def exercise(a, b):
    notes = incident_notes()
    saved = agent(a, "remember", notes)
    other = agent(b, "remember", {"private": "Tenant B only. Budget review on Friday."})
    before, separate = titles(a), titles(b)
    require(before == sorted(notes) and separate == ["private"], "Tenant isolation failed")
    access = {"anonymous": denied(a[0]), "A_to_B": denied(b[0], a[1]),
              "B_to_A": denied(a[0], b[1]), "agent_to_admin": denied(a[0].split("/t/")[0] + "/admin", a[1])}
    result = agent(a, "analyze")
    require(result["verdict"] == "missing_v_prefix", "Unexpected diagnosis")
    deleted = agent(a, "forget", {"qn": saved["pull-failure"]})
    after = titles(a)
    require(deleted["removed"] == saved["pull-failure"] and after == ["calendar", "image-probe"],
            "Targeted deletion failed")
    require(titles(b) == separate, "Another tenant was affected")
    retry = agent(a, "analyze")
    require(retry["verdict"] == "insufficient_evidence", "Stale evidence used")
    for name in after:
        agent(a, "forget", {"qn": saved[name]})
    agent(b, "forget", {"qn": other["private"]})
    require(not titles(a) and not titles(b), "Cleanup failed")
    return {"admin_tools_per_tenant": ["tenant_create", "agent_create"],
            "http_status": access, "before": {"A": before, "B": separate},
            "analysis": result, "after_forget": {"A": after, "B": separate},
            "repeat_analysis": retry, "final_note_count": {"A": 0, "B": 0}}


if __name__ == "__main__":
    # Read the one-time bootstrap credential from the dedicated cluster only.
    logs = subprocess.check_output(
        ["kubectl", "--context", "kind-aoa-lab03", "-n", "xray", "logs", "deploy/xray", "-c", "xray"],
        text=True,
    )
    match = re.search(r"(?m)^\s*(xat_[A-Za-z0-9_-]+)\s*$", logs)
    require(match, "No bootstrap token in the new Xray pod")
    run_id = secrets.token_hex(4)
    base = "http://127.0.0.1:" + str(int(sys.argv[1]))
    identities = asyncio.run(provision(base, match[1], ["ops-" + run_id, "audit-" + run_id]))
    print(json.dumps(exercise(*identities), indent=2))
