"""Test scaffolding for server.py.

Ensures the repo root is on sys.path (so `import server` works from tests/) and
resets `server`'s module-level state between tests so `configure()` calls from
one test don't bleed into the next. Also supplies the stand-ins for the
per-request context the SDK hands handlers, which tests would otherwise each
rebuild.
"""
import sys
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import pytest
from mcp.types import CallToolRequestParams

import server


_DISCOVERY_NAMES = {"list_endpoints", "get_schema"}


@pytest.fixture(autouse=True)
def reset_server_state():
    """Drop grants and generated tools between tests. Discovery tools stay put."""
    yield
    server.ALLOWED_GRANTS = set()
    server.SCOPE_ACTIONS = ()
    server.DISALLOWED = set()
    server.ENDPOINT_DENIES = set()
    server.MODE = "stdio"
    server.GENERATED_TOOLS.clear()
    server.TOOLS_BY_NAME.clear()
    server._TOOLS[:] = [t for t in server._TOOLS if t.name in _DISCOVERY_NAMES]
    server._http_client = None
    server._credentials_resolver = None


def fake_request(**headers: str) -> SimpleNamespace:
    """A stand-in for the transport's HTTP request. Only headers are ever read."""
    return SimpleNamespace(headers=dict(headers))


def client_params(name: str) -> SimpleNamespace:
    """A stand-in for the session's client info, as stdio sessions carry it."""
    return SimpleNamespace(clientInfo=SimpleNamespace(name=name))


def fake_ctx(*, request=None, session_client_params=None) -> SimpleNamespace:
    """A stand-in for the ServerRequestContext a handler receives.

    Carries only what server.py reads off it: the HTTP request the transport
    attached, and the session's client info.
    """
    return SimpleNamespace(
        request=request,
        session=SimpleNamespace(client_params=session_client_params),
    )


@contextmanager
def request_ctx(ctx):
    """Bind `ctx` as the in-flight request for the body of the block.

    Handlers do this themselves; tests that exercise the helpers reading it
    need it bound without going through a handler.
    """
    token = server._request_ctx.set(ctx)
    try:
        yield
    finally:
        server._request_ctx.reset(token)


async def invoke_tool(
    name: str, arguments: dict[str, Any] | None = None, *, ctx=None
):
    """Call the tools/call handler the way the server runner does."""
    return await server.call_tool(
        ctx if ctx is not None else fake_ctx(),
        CallToolRequestParams(name=name, arguments=arguments or {}),
    )
