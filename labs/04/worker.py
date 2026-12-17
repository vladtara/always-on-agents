"""Process one explicit alwayson request from Xray and publish its AX result."""

import argparse
import asyncio
from base64 import b64decode
import json
from pathlib import Path
import secrets
import sys

import report

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "03"))
from memory import connect


def identity(tenant):
    namespace = {"alwayson": "alwayson", "alwayson-ate": "ax-system"}[tenant]
    encoded = report.call("kubectl", "--context", report.CONTEXT, "-n", namespace,
                          "get", "secret", tenant + "-xray", "-o",
                          "jsonpath={.data.MCP_XRAY_TOKEN}")
    return f"http://127.0.0.1:18099/mcp/t/{tenant}", b64decode(encoded).decode()


async def request(identity, command):
    report.delay(command)
    async with connect(*identity) as call:
        title = "ax-request-" + secrets.token_hex(4)
        await call("remember", title=title, text=command, ttl="2h")
        return title


async def process(identity, title):
    async with connect(*identity) as call:
        notes = (await call("recall", limit=100))["notes"]
        matches = [n for n in notes if n["title"] == title]
        if not title.startswith("ax-request-") or len(matches) != 1:
            raise ValueError("Expected one ax-request- note")
        note = matches[0]
        report.delay(note["text"])
        await call("forget", qn=note["qn"])
    result = report.run(note["text"])
    async with connect(*identity) as call:
        key = title.replace("ax-request-", "ax-result-")
        await call("remember", title=key, text=result["report"], ttl="1h")
        notes = (await call("recall", limit=100))["notes"]
        if not any(n["title"] == key and n["text"] == result["report"] for n in notes):
            raise RuntimeError("Missing result in Xray")
        result["xray"] = {"request": title, "result": key, "verified": True}
    return result


async def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--command")
    group.add_argument("--title")
    args = parser.parse_args()
    account = identity("alwayson")
    title = args.title or await request(account, args.command)
    print(json.dumps(await process(account, title), indent=2))


if __name__ == "__main__":
    asyncio.run(main())
