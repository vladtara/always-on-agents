"""Small Xray MCP client. One initialized session per connection."""

import json
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


@asynccontextmanager
async def connect(url, token):
    target = urlsplit(url)
    local = target.hostname in {"127.0.0.1", "localhost", "::1"}
    if not token or not target.hostname or not (
        target.scheme == "https" or (target.scheme == "http" and local)
    ):
        raise ValueError("Provide a token and an HTTPS or loopback MCP endpoint")
    async with httpx.AsyncClient(
        headers={"Authorization": "Bearer " + token}, timeout=30, trust_env=False
    ) as http:
        async with streamable_http_client(url, http_client=http) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()

                async def call(tool, **arguments):
                    reply = await session.call_tool(tool, arguments)
                    if reply.isError:
                        raise RuntimeError(f"Xray rejected {tool}")
                    return json.loads(reply.content[0].text)

                yield call
