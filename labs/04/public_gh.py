"""Public GitHub MCP for the lab pod. Only read pinned course files."""

import hashlib
from urllib.request import urlopen

from mcp.server.fastmcp import FastMCP

server = FastMCP("public-github", host="127.0.0.1", port=8787, stateless_http=True)
REV = "e5ee3968ec8513e5c064afd7fb1c461a049d31c3"


@server.tool()
def get_file_contents(path: str) -> dict:
    """Read README.md or releases/alwayson.yaml from den-vasyliev/abox."""
    if path not in {"README.md", "releases/alwayson.yaml"}:
        raise ValueError("File outside course scope")
    url = f"https://raw.githubusercontent.com/den-vasyliev/abox/{REV}/{path}"
    with urlopen(url, timeout=15) as response:
        data = response.read()
    return {"url": url, "sha256": hashlib.sha256(data).hexdigest(), "text": data.decode()}


if __name__ == "__main__":
    server.run(transport="streamable-http")
