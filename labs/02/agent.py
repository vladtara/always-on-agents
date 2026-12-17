"""Execute the igi diagnosis skill through two MCP stdio sessions."""

import argparse
import asyncio
import json
import os
from pathlib import Path
import sys
from contextlib import AsyncExitStack

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def connect(stack, name, context):
    env = {"PATH": os.environ["PATH"], "HOME": os.environ["HOME"]}
    if name == "k8s":
        env["LAB_CONTEXT"] = context
        if "KUBECONFIG" in os.environ:
            env["KUBECONFIG"] = os.environ["KUBECONFIG"]
    script = Path(__file__).with_name(name + ".py")
    params = StdioServerParameters(command=sys.executable, args=[str(script)], env=env)
    streams = await stack.enter_async_context(stdio_client(params))
    session = await stack.enter_async_context(ClientSession(*streams))
    await session.initialize()
    tools = {tool.name for tool in (await session.list_tools()).tools}

    async def call(tool, **args):
        if tool not in tools:
            raise RuntimeError(f"Missing MCP tool {name}.{tool}")
        result = await session.call_tool(tool, args)
        if result.isError:
            raise RuntimeError(result.content[0].text)
        return json.loads(result.content[0].text)

    return call


async def diagnose(observed, github):
    course = await github("course_image")
    current, expected = observed["image"], course["image"]
    checks = {image: await github("check_manifest", image=image)
              for image in dict.fromkeys([expected, current])}
    target = checks[expected]
    if target["http"] != 200:
        verdict = "expected_image_unverified"
    elif current == expected or checks[current].get("digest") == target["digest"]:
        verdict = "matches_course_image"
    elif checks[current]["http"] == 404:
        verdict = "manifest_unknown"
    else:
        verdict = "different_existing_image"
    return {"k8s": observed, "github": course, "ghcr": checks, "verdict": verdict}


async def main(args):
    async with AsyncExitStack() as stack:
        k8s = await connect(stack, "k8s", args.context)
        github = await connect(stack, "gh", args.context)
        previous = None
        while True:
            state = await k8s("inspect_controller")
            if state != previous:
                report = await diagnose(state, github)
                print(json.dumps(report, indent=2), flush=True)
                previous = state
            if not args.watch:
                return
            await asyncio.sleep(10)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--context", default="kind-aoa-lab02")
    parser.add_argument("--watch", action="store_true", help="poll every 10s and diagnose changes")
    asyncio.run(main(parser.parse_args()))
