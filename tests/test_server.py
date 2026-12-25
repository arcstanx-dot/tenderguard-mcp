"""Protocol-level tests: handshake, tools/list, dispatch, errors."""

import io
import json

from tenderguard_mcp.server import handle_message, main, serve


INIT = {"capabilities": {}, "clientInfo": {"name": "test", "version": "0"}}


def rpc(method, params=None, req_id=1):
    msg = {"jsonrpc": "2.0", "id": req_id, "method": method}
    if params is not None:
        msg["params"] = params
    return handle_message(msg)


def test_initialize_echoes_supported_protocol():
    resp = rpc("initialize", {"protocolVersion": "2024-11-05", **INIT})
    result = resp["result"]
    assert result["protocolVersion"] == "2024-11-05"
    assert result["serverInfo"]["name"] == "tenderguard-mcp"
    assert "tools" in result["capabilities"]


def test_initialize_falls_back_for_unknown_protocol():
    resp = rpc("initialize", {"protocolVersion": "1999-01-01", **INIT})
    assert resp["result"]["protocolVersion"] == "2024-11-05"


def test_notification_gets_no_reply():
    assert handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None


def test_ping():
    assert rpc("ping")["result"] == {}


def test_tools_list_shape():
    tools = rpc("tools/list")["result"]["tools"]
    names = [t["name"] for t in tools]
    assert names == ["check_document", "compare_documents", "diff_revisions",
                     "extract_key_fields", "demo"]
    for tool in tools:
        assert tool["description"]
        assert tool["inputSchema"]["type"] == "object"


def test_unknown_method_is_method_not_found():
    resp = rpc("resources/list")
    assert resp["error"]["code"] == -32601


def test_invalid_request():
    resp = handle_message({"hello": "world"})
    assert resp["error"]["code"] == -32600


def test_tools_call_requires_name():
    resp = rpc("tools/call", {"arguments": {}})
    assert resp["error"]["code"] == -32602


def test_unknown_tool_is_protocol_error_not_crash():
    resp = rpc("tools/call", {"name": "nope", "arguments": {}})
    assert resp["error"]["code"] == -32602


def test_serve_roundtrip_over_stdio():
    frames = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2025-03-26", **INIT}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        "not json at all",
    ]
    stdin = io.StringIO("\n".join(
        f if isinstance(f, str) else json.dumps(f) for f in frames) + "\n")
    stdout = io.StringIO()
    assert serve(stdin, stdout) == 0
    lines = [json.loads(line) for line in stdout.getvalue().splitlines()]
    assert [line.get("id") for line in lines] == [1, 2, None]
    assert lines[0]["result"]["protocolVersion"] == "2025-03-26"
    assert lines[2]["error"]["code"] == -32700


def test_cli_version_and_help(capsys):
    assert main(["--version"]) == 0
    assert "tenderguard-mcp" in capsys.readouterr().out
    assert main(["--help"]) == 0
    assert main(["--bogus"]) == 2
