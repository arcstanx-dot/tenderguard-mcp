"""MCP stdio server: newline-delimited JSON-RPC 2.0, stdlib only.

Implements the subset of the Model Context Protocol an agent host needs
to discover and call tools: initialize, ping, tools/list, tools/call.
Notifications (no id) never get a reply. Stdout carries protocol frames
only; diagnostics go to stderr.
"""

from __future__ import annotations

import json
import sys

from . import __version__
from .tools import TOOLS, ToolError, call_tool

SUPPORTED_PROTOCOLS = ["2025-03-26", "2024-11-05"]
DEFAULT_PROTOCOL = "2024-11-05"

# JSON-RPC 2.0 error codes
PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603


def _result(req_id, result: dict) -> dict:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _error(req_id, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def handle_message(message) -> dict | None:
    """Handle one decoded JSON-RPC message; None means no reply."""
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        return _error(None, INVALID_REQUEST, "Invalid Request: expected JSON-RPC 2.0 object")
    method = message.get("method")
    req_id = message.get("id")
    is_notification = "id" not in message
    params = message.get("params") or {}
    if not isinstance(params, dict):
        return None if is_notification else _error(req_id, INVALID_PARAMS, "params must be an object")

    if method == "initialize":
        requested = params.get("protocolVersion")
        protocol = requested if requested in SUPPORTED_PROTOCOLS else DEFAULT_PROTOCOL
        return _result(req_id, {
            "protocolVersion": protocol,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "tenderguard-mcp", "version": __version__},
            "instructions": (
                "Offline, deterministic checks for Chinese tender/bid "
                "documents. Prefer compare_documents when both tender and "
                "bid are available. Not-detected never means missing; "
                "not-extracted/not-checked items are not passes; partial "
                "coverage must be reported as incomplete, never as passed."
            ),
        })
    if is_notification:
        return None  # notifications/initialized and friends
    if method == "ping":
        return _result(req_id, {})
    if method == "tools/list":
        return _result(req_id, {"tools": TOOLS})
    if method == "tools/call":
        name = params.get("name")
        if not isinstance(name, str):
            return _error(req_id, INVALID_PARAMS, "tools/call requires a tool name")
        try:
            structured, markdown = call_tool(name, params.get("arguments") or {})
        except ToolError as exc:
            return _result(req_id, {
                "content": [{"type": "text", "text": f"错误：{exc}"}],
                "isError": True,
            })
        except Exception as exc:  # engine bug: surface, never crash the server
            print(f"tenderguard-mcp: tool {name} failed: {exc!r}", file=sys.stderr)
            return _result(req_id, {
                "content": [{"type": "text", "text": f"内部错误：{exc}"}],
                "isError": True,
            })
        return _result(req_id, {
            "content": [{"type": "text", "text": markdown}],
            "structuredContent": structured,
            "isError": False,
        })
    return _error(req_id, METHOD_NOT_FOUND, f"Method not found: {method}")


def serve(stdin=None, stdout=None) -> int:
    """Read newline-delimited JSON-RPC from stdin until EOF."""
    stdin = stdin if stdin is not None else sys.stdin
    stdout = stdout if stdout is not None else sys.stdout
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            response = _error(None, PARSE_ERROR, "Parse error")
        else:
            response = handle_message(message)
        if response is not None:
            stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            stdout.flush()
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv in (["--version"], ["-V"]):
        print(f"tenderguard-mcp {__version__}")
        return 0
    if argv in (["--help"], ["-h"]):
        print(
            "tenderguard-mcp — MCP stdio server for TenderGuard-CN\n"
            "Usage: tenderguard-mcp [--version|--help]\n"
            "With no arguments it speaks MCP (JSON-RPC 2.0) over stdio.\n"
            "Tools: check_document, compare_documents, demo. Fully offline."
        )
        return 0
    if argv:
        print(f"未知参数：{' '.join(argv)}（--help 查看用法）", file=sys.stderr)
        return 2
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass
    return serve()


if __name__ == "__main__":
    sys.exit(main())
