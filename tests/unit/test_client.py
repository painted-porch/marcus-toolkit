"""Unit tests for marcus_toolkit.client."""

import io
import json

import pytest

from marcus_toolkit.client import (
    MarcusClientError,
    MarcusMCPClient,
    parse_mcp_tool_result,
)

pytestmark = pytest.mark.unit

SSE = (
    b"event: message\n"
    b'data: {"jsonrpc":"2.0","id":2,"result":{"content":[{"type":"text","text":"x"}],'
    b'"structuredContent":{"result":{"success":true,"project_id":"p1"}}}}\n\n'
)


def test_parse_returns_the_structured_result():
    """The tool's own return value sits at result.structuredContent.result."""
    assert parse_mcp_tool_result(SSE) == {"success": True, "project_id": "p1"}


def test_parse_returns_none_without_a_structured_result():
    """A body with no data line, or a non-dict result, parses to None."""
    assert parse_mcp_tool_result(b"nothing here") is None
    assert (
        parse_mcp_tool_result(
            b'data: {"jsonrpc":"2.0","result":{"structuredContent":{"result":[1]}}}\n'
        )
        is None
    )


def test_url_gets_a_trailing_slash():
    """A POST to /mcp without the slash is redirected and lost; the client forces it."""
    assert (
        MarcusMCPClient("http://127.0.0.1:4777/mcp").url == "http://127.0.0.1:4777/mcp/"
    )


def test_call_tool_is_none_and_call_raises_when_not_connected():
    """Without a session nothing is sent."""
    client = MarcusMCPClient("http://127.0.0.1:1/mcp")
    assert client.call_tool("get_project_status") is None
    with pytest.raises(MarcusClientError, match="not connected"):
        client.call("get_project_status")


def test_call_returns_the_reply_body_and_raises_on_an_unreadable_one(monkeypatch):
    """call() reads the body back; an empty reply is an error naming the tool."""
    client = MarcusMCPClient("http://127.0.0.1:1/mcp")
    client._session_id = "s"
    monkeypatch.setattr(client, "_post", lambda payload: SSE)
    assert client.call("create_project", {"x": 1})["project_id"] == "p1"
    monkeypatch.setattr(client, "_post", lambda payload: b"")
    with pytest.raises(MarcusClientError, match="create_project"):
        client.call("create_project")


class _Resp:
    """A fake urlopen response: headers, a body, a context manager."""

    def __init__(self, body, session="s1"):
        self._body = body
        self.headers = {"mcp-session-id": session} if session else {}

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


INIT_OK = (
    b'data: {"jsonrpc":"2.0","id":1,"result":{"protocolVersion":"2025-06-18",'
    b'"capabilities":{},"serverInfo":{"name":"marcus"}}}\n'
)
INIT_REFUSED = (
    b'data: {"jsonrpc":"2.0","id":1,"error":{"code":-32602,'
    b'"message":"Unsupported protocol version"}}\n'
)


def test_connect_stores_the_session_and_the_servers_protocol_version(monkeypatch):
    """The server's protocolVersion goes back as a header on every later request."""
    import marcus_toolkit.client as mod

    sent = []

    def fake_urlopen(req, timeout=None):
        sent.append(req)
        return _Resp(INIT_OK if b"initialize" in req.data else b"")

    monkeypatch.setattr(mod.urllib.request, "urlopen", fake_urlopen)
    client = MarcusMCPClient("http://127.0.0.1:1/mcp")
    assert client.connect() is True
    assert client.connected
    assert client.protocol_version == "2025-06-18"
    assert sent[1].get_header("Mcp-protocol-version") == "2025-06-18"
    assert sent[1].get_header("Mcp-session-id") == "s1"
    assert json.loads(sent[0].data)["params"]["protocolVersion"] == "2025-03-26"


def test_connect_reports_why_it_failed(monkeypatch):
    """A refused initialize, a missing session header and an HTTP error each say so."""
    import marcus_toolkit.client as mod

    monkeypatch.setattr(
        mod.urllib.request, "urlopen", lambda req, timeout=None: _Resp(INIT_REFUSED)
    )
    client = MarcusMCPClient("http://127.0.0.1:1/mcp")
    assert client.connect() is False
    assert "Unsupported protocol version" in client.last_error

    monkeypatch.setattr(
        mod.urllib.request, "urlopen", lambda req, timeout=None: _Resp(INIT_OK, "")
    )
    assert client.connect() is False
    assert "mcp-session-id" in client.last_error

    def boom(req, timeout=None):
        raise mod.urllib.error.HTTPError(
            req.full_url, 406, "Not Acceptable", {}, io.BytesIO(b"needs event-stream")
        )

    monkeypatch.setattr(mod.urllib.request, "urlopen", boom)
    assert client.connect() is False
    assert "HTTP 406" in client.last_error
    assert "event-stream" in client.last_error


def test_a_redirect_is_followed_with_the_same_post_and_kept(monkeypatch):
    """Newer servers send /mcp/ to /mcp with a 307; urllib will not replay a POST."""
    import marcus_toolkit.client as mod

    seen = []

    def fake_urlopen(req, timeout=None):
        seen.append(req.full_url)
        if req.full_url.endswith("/mcp/"):
            raise mod.urllib.error.HTTPError(
                req.full_url,
                307,
                "Temporary Redirect",
                {"Location": "http://127.0.0.1:1/mcp"},
                io.BytesIO(b""),
            )
        return _Resp(INIT_OK if b"initialize" in req.data else b"")

    monkeypatch.setattr(mod.urllib.request, "urlopen", fake_urlopen)
    client = MarcusMCPClient("http://127.0.0.1:1/mcp")
    assert client.connect() is True
    assert client.url == "http://127.0.0.1:1/mcp"
    assert seen[:2] == ["http://127.0.0.1:1/mcp/", "http://127.0.0.1:1/mcp"]
    assert not seen[2].endswith("/mcp/")


TOOLS = (
    b"event: message\n"
    b'data: {"jsonrpc":"2.0","id":3,"result":{"tools":[{"name":"ping"},'
    b'{"name":"report_cost"},{"description":"no name"}]}}\n\n'
)


def test_tool_names_lists_what_the_server_offers(monkeypatch):
    """tools/list, read back as a set of names."""
    client = MarcusMCPClient("http://127.0.0.1:1/mcp")
    client._session_id = "s"
    sent = []
    monkeypatch.setattr(client, "_post", lambda payload: sent.append(payload) or TOOLS)

    assert client.tool_names() == {"ping", "report_cost"}
    assert sent[0]["method"] == "tools/list"


def test_tool_names_is_none_when_the_server_cannot_be_asked(monkeypatch):
    """Not connected, or a reply with no tool list: the caller cannot tell."""
    client = MarcusMCPClient("http://127.0.0.1:1/mcp")
    assert client.tool_names() is None
    client._session_id = "s"
    monkeypatch.setattr(client, "_post", lambda payload: b"nothing here")
    assert client.tool_names() is None
    assert "tools/list" in client.last_error


TOOLS_WITH_SCHEMAS = (
    b"event: message\n"
    b'data: {"jsonrpc":"2.0","id":3,"result":{"tools":[{"name":"report_task_progress",'
    b'"inputSchema":{"type":"object","properties":{"agent_id":{},"status":{},"why":{}}}},'
    b'{"name":"ping"}]}}\n\n'
)


def test_tool_arguments_lists_a_tools_argument_names(monkeypatch):
    """The names in a tool's input schema, so a caller can tell a kernel that takes why."""
    client = MarcusMCPClient("http://127.0.0.1:1/mcp")
    client._session_id = "s"
    monkeypatch.setattr(client, "_post", lambda payload: TOOLS_WITH_SCHEMAS)
    assert client.tool_arguments("report_task_progress") == {
        "agent_id",
        "status",
        "why",
    }


def test_tool_arguments_of_a_tool_without_a_schema_is_empty(monkeypatch):
    """A tool the server lists with no input schema takes no named arguments."""
    client = MarcusMCPClient("http://127.0.0.1:1/mcp")
    client._session_id = "s"
    monkeypatch.setattr(client, "_post", lambda payload: TOOLS_WITH_SCHEMAS)
    assert client.tool_arguments("ping") == set()


def test_tool_arguments_is_none_for_a_missing_tool_or_an_unanswered_list(monkeypatch):
    """A tool the server does not offer, or no tool list at all: the caller cannot tell."""
    client = MarcusMCPClient("http://127.0.0.1:1/mcp")
    assert client.tool_arguments("ping") is None
    client._session_id = "s"
    monkeypatch.setattr(client, "_post", lambda payload: TOOLS_WITH_SCHEMAS)
    assert client.tool_arguments("no_such_tool") is None
