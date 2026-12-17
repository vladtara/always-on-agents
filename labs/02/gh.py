"""GitHub and GHCR MCP tools. Only public course artifacts are accessible."""

import hashlib
import json
import re
import subprocess
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import yaml
from mcp.server.fastmcp import FastMCP

server = FastMCP("gh", log_level="WARNING")
REVISION = "b29cb3beda905af1594107a5eadd5c197cf3ea29"
SOURCE = f"https://raw.githubusercontent.com/den-vasyliev/abox/{REVISION}/releases/substrate.yaml"
CHART = "oci://ghcr.io/kagent-dev/substrate/helm/substrate"
PACKAGE = "kagent-dev/substrate/atecontroller"
IMAGE = f"ghcr.io/{PACKAGE}"
ACCEPT = ", ".join(["application/vnd.oci.image.index.v1+json",
                    "application/vnd.oci.image.manifest.v1+json",
                    "application/vnd.docker.distribution.manifest.list.v2+json",
                    "application/vnd.docker.distribution.manifest.v2+json"])


def select(documents, kind, name):
    matches = [doc for doc in documents if doc and doc["kind"] == kind
               and doc["metadata"]["name"] == name]
    if len(matches) != 1:
        raise ValueError(f"Expected one {kind}/{name}")
    return matches[0]["spec"]


@server.tool()
def course_image() -> dict:
    """Resolve abox's pinned Flux source on GitHub and render the actual Helm template."""
    with urlopen(SOURCE, timeout=20) as response:
        docs = list(yaml.safe_load_all(response.read()))
    release = select(docs, "HelmRelease", "substrate")
    repo = select(docs, "OCIRepository", release["chartRef"]["name"])
    version = repo["ref"]["tag"]
    if repo["url"] != CHART or not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("Unexpected Substrate chart reference")
    rendered = subprocess.check_output(
        ["helm", "template", "substrate", CHART, "--version", version,
         "--namespace", "ate-system", "--show-only", "templates/ate-controller.yaml",
         "--values", "-"], input=yaml.safe_dump(release.get("values", {})), text=True, timeout=90)
    deploy = select(yaml.safe_load_all(rendered), "Deployment", "ate-controller")
    containers = deploy["template"]["spec"]["containers"]
    image = next(c["image"] for c in containers if c["name"] == "ate-controller")
    return {"source": SOURCE, "chart": CHART, "version": version, "image": image}


def manifest_info(body, digest):
    calculated = "sha256:" + hashlib.sha256(body).hexdigest()
    if calculated != digest:
        raise ValueError("GHCR digest mismatch")
    manifest = json.loads(body)
    platforms = [f"{p['os']}/{p['architecture']}" for m in manifest.get("manifests", [])
                 if (p := m.get("platform")) and p.get("os") == "linux"]
    return {"http": 200, "digest": digest, "platforms": platforms}


@server.tool()
def check_manifest(image: str) -> dict:
    """Check the public atecontroller tag or SHA256 digest, distinguishing 404 from auth errors."""
    if not re.fullmatch(re.escape(IMAGE) + r"(:[\w][\w.-]{0,127}|@sha256:[a-f0-9]{64})", image, re.ASCII):
        raise ValueError("Expected an atecontroller image with a tag or digest")
    ref = image[len(IMAGE) + 1:]
    with urlopen(f"https://ghcr.io/token?service=ghcr.io&scope=repository:{PACKAGE}:pull",
                 timeout=15) as response:
        token = json.load(response)["token"]
    request = Request(f"https://ghcr.io/v2/{PACKAGE}/manifests/{ref}",
                      headers={"Accept": ACCEPT, "Authorization": f"Bearer {token}"})
    try:
        with urlopen(request, timeout=20) as response:
            return manifest_info(response.read(), response.headers["Docker-Content-Digest"])
    except HTTPError as exc:
        if exc.code == 404 and any(e.get("code") == "MANIFEST_UNKNOWN"
                                   for e in json.load(exc).get("errors", [])):
            return {"http": 404, "error": "MANIFEST_UNKNOWN"}
        raise


if __name__ == "__main__":
    server.run(transport="stdio")
