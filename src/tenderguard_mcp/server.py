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

MAX_FRAME_BYTES = 64 * 1024 * 1024  # one stdio line; documents are text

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


def _valid_id(req_id) -> bool:
    # MCP request IDs are strings or integers; null and bool are not.
    return isinstance(req_id, str) or (
        isinstance(req_id, int) and not isinstance(req_id, bool))


def handle_message(message) -> dict | list | None:
    """Handle one decoded JSON-RPC message; None means no reply.

    A list is a JSON-RPC batch (allowed by the protocol versions this
    server negotiates): each entry is handled, notifications produce
    no entry, and an all-notification batch produces no reply.
    """
    if isinstance(message, list):
        if not message:
            return _error(None, INVALID_REQUEST, "Invalid Request: empty batch")
        replies = [r for r in (handle_message(m) for m in message) if r is not None]
        return replies or None
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        return _error(None, INVALID_REQUEST, "Invalid Request: expected JSON-RPC 2.0 object")
    is_notification = "id" not in message
    req_id = message.get("id")
    if not is_notification and not _valid_id(req_id):
        return _error(None, INVALID_REQUEST, "Invalid Request: id must be a string or integer")
    method = message.get("method")
    if not isinstance(method, str):
        return None if is_notification else _error(
            req_id, INVALID_REQUEST, "Invalid Request: method must be a string")
    if "params" in message and not isinstance(message["params"], dict):
        return None if is_notification else _error(
            req_id, INVALID_PARAMS, "params must be an object")
    params = message.get("params") or {}
    if is_notification:
        return None  # notifications never get a reply, initialize included

    if method == "initialize":
        requested = params.get("protocolVersion")
        client = params.get("clientInfo")
        if not isinstance(requested, str) \
                or not isinstance(params.get("capabilities"), dict) \
                or not isinstance(client, dict) \
                or not isinstance(client.get("name"), str) \
                or not isinstance(client.get("version"), str):
            return _error(req_id, INVALID_PARAMS,
                          "initialize requires protocolVersion, capabilities "
                          "and clientInfo {name, version}")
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
    if method == "ping":
        return _result(req_id, {})
    if method == "tools/list":
        return _result(req_id, {"tools": TOOLS})
    if method == "tools/call":
        name = params.get("name")
        if not isinstance(name, str):
            return _error(req_id, INVALID_PARAMS, "tools/call requires a tool name")
        if name not in {t["name"] for t in TOOLS}:
            return _error(req_id, INVALID_PARAMS, f"Unknown tool: {name}")
        if "arguments" in params and not isinstance(params["arguments"], dict):
            return _error(req_id, INVALID_PARAMS, "arguments must be an object")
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
                "content": [{"type": "text",
                             "text": "内部错误：工具执行失败，详情见服务器 stderr 日志"}],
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
    while True:
        line = stdin.readline(MAX_FRAME_BYTES + 1)
        if not line:
            return 0
        if len(line) > MAX_FRAME_BYTES and not line.endswith("\n"):
            # Oversized frame: drain to the newline, fail this frame
            # only, and keep serving the next one.
            while line and not line.endswith("\n"):
                line = stdin.readline(MAX_FRAME_BYTES + 1)
            response = _error(None, PARSE_ERROR, "Parse error: frame too large")
        else:
            line = line.strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except (json.JSONDecodeError, RecursionError, ValueError):
                # Deeply nested JSON and over-long integers must fail
                # one frame, not kill the server.
                response = _error(None, PARSE_ERROR, "Parse error")
            else:
                response = handle_message(message)
        if response is not None:
            try:
                stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
                stdout.flush()
            except (BrokenPipeError, OSError):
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
            f"Tools: {', '.join(t['name'] for t in TOOLS)}. Fully offline."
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
