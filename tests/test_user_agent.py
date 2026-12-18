"""The outbound User-Agent format:
fivetran-official-mcp-{mode}-{client}/{version}

Uses the shared request-context stand-ins from conftest, bound the way a
handler binds the real one.
"""
import pytest

import server
from conftest import client_params, fake_ctx, fake_request, request_ctx
from server import Credentials, _resolve_ua_client_slug, _sanitize_client_slug


CREDS = Credentials(authorization="Basic test")


def _ua_request(user_agent):
    return fake_request(**{"User-Agent": user_agent})


# --- _sanitize_client_slug -----------------------------------------------


def test_sanitize_client_slug_basic():
    assert _sanitize_client_slug("Claude Code") == "claude-code"


def test_sanitize_client_slug_mixed_punctuation():
    assert _sanitize_client_slug("  Weird!!Name__123 ") == "weird-name-123"


def test_sanitize_client_slug_empty_string():
    assert _sanitize_client_slug("") == "unknown"


def test_sanitize_client_slug_all_punctuation():
    assert _sanitize_client_slug("----") == "unknown"


# --- _resolve_ua_client_slug: stdio ---------------------------------------


def test_resolve_ua_client_slug_stdio_sanitizes_client_info(monkeypatch):
    monkeypatch.setattr(server, "MODE", "stdio")
    with request_ctx(fake_ctx(session_client_params=client_params("Claude Code"))):
        assert _resolve_ua_client_slug() == "claude-code"


def test_resolve_ua_client_slug_stdio_no_client_params(monkeypatch):
    monkeypatch.setattr(server, "MODE", "stdio")
    with request_ctx(fake_ctx()):
        assert _resolve_ua_client_slug() == "unknown"


def test_resolve_ua_client_slug_stdio_no_request_context(monkeypatch):
    monkeypatch.setattr(server, "MODE", "stdio")
    assert _resolve_ua_client_slug() == "unknown"


# --- _resolve_ua_client_slug: streamable-http -----------------------------


@pytest.mark.parametrize(
    "user_agent",
    [
        "Claude-User/1.0",
        "ChatGPT-User/2.0",
        "Cursor/1.2.3",
        "codex-cli/0.9",
        "Gemini-CLI/1.0",
        "SomeTool/2.1",
    ],
)
def test_resolve_ua_client_slug_http_passes_raw_user_agent_through(monkeypatch, user_agent):
    monkeypatch.setattr(server, "MODE", "streamable-http")
    with request_ctx(fake_ctx(request=_ua_request(user_agent))):
        assert _resolve_ua_client_slug() == user_agent


def test_resolve_ua_client_slug_http_no_request(monkeypatch):
    monkeypatch.setattr(server, "MODE", "streamable-http")
    with request_ctx(fake_ctx(request=None)):
        assert _resolve_ua_client_slug() == "unknown"


def test_resolve_ua_client_slug_http_no_request_context(monkeypatch):
    monkeypatch.setattr(server, "MODE", "streamable-http")
    assert _resolve_ua_client_slug() == "unknown"


# --- _get_auth_header end-to-end ------------------------------------------


def test_get_auth_header_stdio_format(monkeypatch):
    monkeypatch.setattr(server, "MODE", "stdio")
    with request_ctx(fake_ctx(session_client_params=client_params("Claude Code"))):
        header = server._get_auth_header(CREDS)
    assert header["Authorization"] == "Basic test"
    assert header["Accept"] == "application/json"
    assert header["User-Agent"] == f"fivetran-official-mcp-stdio-claude-code/{server.__version__}"


def test_get_auth_header_http_format(monkeypatch):
    monkeypatch.setattr(server, "MODE", "streamable-http")
    with request_ctx(fake_ctx(request=_ua_request("Cursor/1.2"))):
        header = server._get_auth_header(CREDS)
    assert header["User-Agent"] == f"fivetran-official-mcp-http-Cursor/1.2/{server.__version__}"
