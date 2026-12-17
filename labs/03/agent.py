"""Read-only incident analysis using Xray as the only memory between runs."""

import argparse
import asyncio
import json
import os
import sys

from memory import connect


def analyze(notes):
    records = {}
    for note in notes:
        try:
            fact = json.loads(note.get("text", ""))
        except (json.JSONDecodeError, TypeError):
            continue
        if isinstance(fact, dict) and fact.get("incident") == "lab02-atecontroller":
            if fact.get("kind") in ("failure", "probe"):
                records.setdefault(fact["kind"], []).append(fact)
    if any(len(records.get(key, [])) != 1 for key in ("failure", "probe")):
        return {"verdict": "insufficient_evidence"}
    failure, probe = records["failure"][0], records["probe"][0]
    bad, good = failure.get("image"), probe.get("image")
    if (isinstance(bad, str) and isinstance(good, str) and ":" in bad
            and failure.get("error") == "MANIFEST_UNKNOWN" and failure.get("http") == 404
            and probe.get("http") == 200 and probe.get("exit_code") == 0
            and bad.rpartition(":")[0] == good.rpartition(":")[0]
            and "v" + bad.rpartition(":")[2] == good.rpartition(":")[2]):
        return {"verdict": "missing_v_prefix", "failed": bad, "verified": good}
    return {"verdict": "inconclusive"}


async def run(action, payload):
    url, token = os.environ["XRAY_MCP_URL"], os.environ["MCP_XRAY_TOKEN"]
    async with connect(url, token) as call:
        if action == "remember":
            saved = {}
            for title, text in payload.items():
                result = await call("remember", title=title, text=text, ttl="1h")
                saved[title] = result["qn"]
            return saved
        if action == "forget":
            result = await call("forget", qn=payload["qn"])
            return {"removed": result["qn"], "remaining": result["notes"]}
        if action == "recall":
            return await call("recall", limit=20, **payload)
        query = "atecontroller Kubernetes image pull failure and verified container image"
        response = await call("recall", query=query, limit=20)
        return {"query": query, "ranked": [n["title"] for n in response["notes"]],
                **analyze(response["notes"])}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("remember", "recall", "analyze", "forget"))
    action = parser.parse_args().action
    arguments = {} if action == "analyze" else json.load(sys.stdin)
    print(json.dumps(asyncio.run(run(action, arguments)), ensure_ascii=False))
