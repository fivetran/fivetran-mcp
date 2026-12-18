"""Serving the catalog over MCP: the extension's three methods plus the
resource reads skill content travels on.

The handler tests pin the result shapes. The wire tests drive the real
Starlette app and assert on raw JSON-RPC, because the shapes here are a
protocol contract rather than an internal interface: a host rejects a skill
whose bytes do not match the manifest it was given, so the bytes are the test.

Requests in the 2026-07-28 era carry a per-request `_meta` envelope and an
`mcp-method` header. The SDK's ClientSession has no skills methods yet, so
these are hand-built frames.
"""
import contextlib
import hashlib
import json
from pathlib import Path

import httpx2
import pytest
from mcp.shared.exceptions import MCPError
from mcp.server import Server
from mcp.types import INVALID_PARAMS, ReadResourceRequestParams

import server
import skills_catalog
from conftest import fake_ctx

MCP_URL = "http://testserver/mcp"
PROTOCOL_VERSION = "2026-07-28"
SKILL_URI = skills_catalog.skill_uri("fivetran-mdls-aws", "SKILL.md")


@pytest.fixture(autouse=True)
def _no_shared_key(monkeypatch):
    monkeypatch.delenv("FIVETRAN_API_KEY", raising=False)
    monkeypatch.delenv("FIVETRAN_API_SECRET", raising=False)
    monkeypatch.delenv("MCP_ALLOWED_ORIGINS", raising=False)
    monkeypatch.delenv("MCP_ALLOWED_HOSTS", raising=False)


# --- handlers --------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_skills_carries_entries_and_cache_fields():
    result = await server.list_skills(fake_ctx(), None)

    assert result["resultType"] == "complete"
    assert result["ttlMs"] == server._SKILL_TTL_MS
    assert result["cacheScope"] == server._SKILL_CACHE_SCOPE
    assert any(s["uri"] == SKILL_URI for s in result["skills"])


@pytest.mark.asyncio
async def test_list_skills_entries_carry_frontmatter_and_a_manifest():
    result = await server.list_skills(fake_ctx(), None)
    entry = next(s for s in result["skills"] if s["uri"] == SKILL_URI)

    assert entry["frontmatter"]["name"] == "fivetran-mdls-aws"
    assert entry["frontmatter"]["description"]
    assert all({"uri", "digest", "size"} <= set(r) for r in entry["resources"])
    assert any(r["uri"] == SKILL_URI for r in entry["resources"])


@pytest.mark.asyncio
async def test_get_skill_matches_the_listing_entry():
    listed = await server.list_skills(fake_ctx(), None)
    entry = next(s for s in listed["skills"] if s["uri"] == SKILL_URI)

    fetched = await server.get_skill(fake_ctx(), server.GetSkillParams(uri=SKILL_URI))
    assert fetched["skill"] == entry


@pytest.mark.asyncio
async def test_get_skill_rejects_an_unknown_uri():
    with pytest.raises(MCPError) as exc_info:
        await server.get_skill(fake_ctx(), server.GetSkillParams(uri="skill://nope/SKILL.md"))
    assert exc_info.value.error.code == INVALID_PARAMS


@pytest.mark.asyncio
async def test_read_resource_returns_the_file_with_cache_fields():
    result = await server.read_resource(
        fake_ctx(), ReadResourceRequestParams(uri=SKILL_URI)
    )
    contents = result.contents[0]

    assert contents.mime_type == "text/markdown"
    assert contents.text.startswith("---")
    assert result.ttl_ms == server._SKILL_TTL_MS


@pytest.mark.asyncio
async def test_read_resource_rejects_an_unknown_uri():
    with pytest.raises(MCPError) as exc_info:
        await server.read_resource(
            fake_ctx(), ReadResourceRequestParams(uri="skill://nope/SKILL.md")
        )
    assert exc_info.value.error.code == INVALID_PARAMS


@pytest.mark.asyncio
async def test_read_directory_rejects_an_unknown_uri():
    with pytest.raises(MCPError) as exc_info:
        await server.read_directory(
            fake_ctx(), ReadResourceRequestParams(uri="skill://nope/scripts")
        )
    assert exc_info.value.error.code == INVALID_PARAMS


@pytest.mark.asyncio
async def test_list_resources_covers_every_manifest_file():
    listed = await server.list_resources(fake_ctx(), None)
    uris = {str(r.uri) for r in listed.resources}

    assert uris == set(server.SKILLS_CATALOG.resource_uris())


# --- capability declaration ------------------------------------------------


def test_extension_is_declared():
    assert server.mcp_server.extensions[server.SKILLS_EXTENSION] == {"directoryRead": True}


def test_no_skills_means_no_extension_and_no_handlers(monkeypatch, tmp_path: Path):
    """A deployment with nothing to serve should not claim the extension.

    A client that sees the declaration is entitled to call skills/list; claiming
    it and then answering empty is worse than not claiming it.
    """
    bare = Server("fivetran-test")
    monkeypatch.setattr(server, "mcp_server", bare)
    monkeypatch.setattr(server, "SKILLS_CATALOG", skills_catalog.load_catalog(tmp_path))

    server._register_handlers()

    assert bare.extensions == {}
    assert bare.get_request_handler("skills/list") is None
    assert bare.get_request_handler("tools/call") is not None


# --- the wire --------------------------------------------------------------


@contextlib.asynccontextmanager
async def _running_app():
    app = server.build_http_app()
    async with app.router.lifespan_context(app):
        transport = httpx2.ASGITransport(app=app)
        async with httpx2.AsyncClient(
            transport=transport, follow_redirects=True
        ) as client:
            yield client


async def _rpc(client, method: str, params: dict | None = None) -> dict:
    """One modern-era JSON-RPC request, returning the parsed response body.

    This revision mirrors the method, and a `uri` parameter, into headers the
    transport validates against the body before dispatch.
    """
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "MCP-Protocol-Version": PROTOCOL_VERSION,
        "mcp-method": method,
    }
    if params and "uri" in params:
        headers["mcp-name"] = params["uri"]
    response = await client.post(
        MCP_URL,
        headers=headers,
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": method,
            "params": {
                **(params or {}),
                "_meta": {
                    "io.modelcontextprotocol/protocolVersion": PROTOCOL_VERSION,
                    "io.modelcontextprotocol/clientCapabilities": {},
                },
            },
        },
    )
    body = response.text
    if body.startswith("event:"):
        body = body.split("data: ", 1)[1].split("\n")[0]
    return json.loads(body)


@pytest.mark.asyncio
async def test_discover_declares_the_skills_extension():
    async with _running_app() as client:
        result = (await _rpc(client, "server/discover"))["result"]

    extensions = result["capabilities"]["extensions"]
    assert extensions[server.SKILLS_EXTENSION] == {"directoryRead": True}
    # The extension requires base Resources support alongside it.
    assert "resources" in result["capabilities"]


@pytest.mark.asyncio
async def test_skills_list_over_the_wire():
    async with _running_app() as client:
        result = (await _rpc(client, "skills/list"))["result"]

    assert result["resultType"] == "complete"
    entry = next(s for s in result["skills"] if s["uri"] == SKILL_URI)
    assert entry["frontmatter"]["name"] == "fivetran-mdls-aws"


@pytest.mark.asyncio
async def test_served_bytes_verify_against_the_manifest():
    """What a host checks before loading: every file matches its digest and size.

    A mismatch here is what revokes a user's approval of the skill, so this is
    the property the whole catalog exists to hold.
    """
    async with _running_app() as client:
        listed = (await _rpc(client, "skills/list"))["result"]
        entry = next(s for s in listed["skills"] if s["uri"] == SKILL_URI)

        for resource in entry["resources"]:
            read = (await _rpc(client, "resources/read", {"uri": resource["uri"]}))["result"]
            contents = read["contents"][0]
            raw = contents["text"].encode("utf-8")

            assert len(raw) == resource["size"], resource["uri"]
            assert f"sha256:{hashlib.sha256(raw).hexdigest()}" == resource["digest"], resource["uri"]


@pytest.mark.asyncio
async def test_unknown_skill_uri_is_invalid_params_over_the_wire():
    async with _running_app() as client:
        body = await _rpc(client, "skills/get", {"uri": "skill://nope/SKILL.md"})

    assert body["error"]["code"] == INVALID_PARAMS


@pytest.mark.asyncio
async def test_frontmatter_matches_the_served_skill_md():
    """Hosts compare the entry's frontmatter field-by-field against the file."""
    async with _running_app() as client:
        entry = (await _rpc(client, "skills/get", {"uri": SKILL_URI}))["result"]["skill"]
        read = (await _rpc(client, "resources/read", {"uri": SKILL_URI}))["result"]

    import yaml

    text = read["contents"][0]["text"]
    parsed = yaml.safe_load(text.split("---", 2)[1])
    assert parsed == entry["frontmatter"]
